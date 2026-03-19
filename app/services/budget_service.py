from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.constants import VEHICLE_CATEGORY
from app.models import BudgetPolicy, BudgetScope, BudgetWeek, Transaction, TxDirection
from app.utils.time import now_local, week_start_for

ZERO = Decimal("0.00")


@dataclass
class BudgetSnapshot:
    chat_id: str
    scope: BudgetScope
    week_start: date
    base_budget: Decimal
    carry_in: Decimal
    spent: Decimal
    income: Decimal
    remaining: Decimal


class BudgetService:
    def __init__(self, db: Session):
        self.db = db

    def set_weekly_budget(self, chat_id: str, amount: Decimal, scope: BudgetScope = BudgetScope.TOTAL) -> BudgetPolicy:
        policy = self.db.scalar(
            select(BudgetPolicy).where(BudgetPolicy.chat_id == chat_id, BudgetPolicy.scope == scope)
        )
        if policy is None:
            policy = BudgetPolicy(chat_id=chat_id, scope=scope, weekly_amount=amount)
            self.db.add(policy)
        else:
            policy.weekly_amount = amount
        self.db.flush()

        current_week = week_start_for(now_local())
        week = self.ensure_week(chat_id, scope, current_week)
        week.base_budget = amount
        self._recompute(week)
        self.db.flush()
        return policy

    def ensure_week(self, chat_id: str, scope: BudgetScope, week_start: date) -> BudgetWeek:
        week = self.db.scalar(
            select(BudgetWeek).where(
                BudgetWeek.chat_id == chat_id, BudgetWeek.scope == scope, BudgetWeek.week_start == week_start
            )
        )
        if week:
            return week
        policy = self.db.scalar(
            select(BudgetPolicy).where(BudgetPolicy.chat_id == chat_id, BudgetPolicy.scope == scope)
        )
        base_budget = policy.weekly_amount if policy else ZERO
        prev_start = week_start - timedelta(days=7)
        prev_week = self.db.scalar(
            select(BudgetWeek).where(
                BudgetWeek.chat_id == chat_id, BudgetWeek.scope == scope, BudgetWeek.week_start == prev_start
            )
        )
        carry_in = Decimal(prev_week.remaining) if prev_week else ZERO
        week = BudgetWeek(
            chat_id=chat_id,
            scope=scope,
            week_start=week_start,
            base_budget=base_budget,
            carry_in=carry_in,
            spent=ZERO,
            income=ZERO,
            remaining=base_budget + carry_in,
        )
        self.db.add(week)
        self.db.flush()
        return week

    def touch_transaction(
        self,
        chat_id: str,
        week_start: date,
        direction: str,
        amount: Decimal,
        category: str,
        include_vehicle_income: bool = False,
    ) -> None:
        total_week = self.ensure_week(chat_id, BudgetScope.TOTAL, week_start)
        if direction == "expense":
            total_week.spent = Decimal(total_week.spent) + amount
        else:
            total_week.income = Decimal(total_week.income) + amount
        self._recompute(total_week)

        is_vehicle = category == VEHICLE_CATEGORY
        if is_vehicle:
            vehicle_week = self.ensure_week(chat_id, BudgetScope.VEHICLE, week_start)
            if direction == "expense":
                vehicle_week.spent = Decimal(vehicle_week.spent) + amount
                self._recompute(vehicle_week)
            elif include_vehicle_income:
                vehicle_week.income = Decimal(vehicle_week.income) + amount
                self._recompute(vehicle_week)
        self.db.flush()

    def get_current_snapshot(self, chat_id: str, scope: BudgetScope) -> BudgetSnapshot:
        week_start = week_start_for(now_local())
        week = self.ensure_week(chat_id, scope, week_start)
        return BudgetSnapshot(
            chat_id=chat_id,
            scope=scope,
            week_start=week.week_start,
            base_budget=Decimal(week.base_budget),
            carry_in=Decimal(week.carry_in),
            spent=Decimal(week.spent),
            income=Decimal(week.income),
            remaining=Decimal(week.remaining),
        )

    def rollover_all_chats(self, target_week: Optional[date] = None) -> int:
        target_week = target_week or week_start_for(now_local())
        policies = self.db.scalars(select(BudgetPolicy)).all()
        created = 0
        for p in policies:
            existing = self.db.scalar(
                select(BudgetWeek).where(
                    BudgetWeek.chat_id == p.chat_id, BudgetWeek.scope == p.scope, BudgetWeek.week_start == target_week
                )
            )
            if existing:
                continue
            self.ensure_week(p.chat_id, p.scope, target_week)
            created += 1
        self.db.flush()
        return created

    def rebuild_chat_weeks(self, chat_id: str, include_vehicle_income: bool = False) -> None:
        """
        Rebuild budget_weeks from current transactions for one chat.
        This is used after cleanup/purge to avoid stale weekly aggregates.
        """
        self.db.execute(delete(BudgetWeek).where(BudgetWeek.chat_id == chat_id))

        policy_map: dict[BudgetScope, Decimal] = {}
        policies = self.db.scalars(select(BudgetPolicy).where(BudgetPolicy.chat_id == chat_id)).all()
        for p in policies:
            policy_map[p.scope] = Decimal(p.weekly_amount)

        current_week = week_start_for(now_local())
        scopes = [BudgetScope.TOTAL, BudgetScope.VEHICLE]
        accum: dict[BudgetScope, dict[date, dict[str, Decimal]]] = {s: {} for s in scopes}

        txs = self.db.scalars(
            select(Transaction).where(Transaction.chat_id == chat_id).order_by(Transaction.created_at.asc())
        ).all()
        for tx in txs:
            ws = week_start_for(tx.created_at)
            total_row = accum[BudgetScope.TOTAL].setdefault(ws, {"spent": ZERO, "income": ZERO})
            if tx.direction == TxDirection.EXPENSE:
                total_row["spent"] += Decimal(tx.amount)
            else:
                total_row["income"] += Decimal(tx.amount)

            if tx.category == VEHICLE_CATEGORY:
                vehicle_row = accum[BudgetScope.VEHICLE].setdefault(ws, {"spent": ZERO, "income": ZERO})
                if tx.direction == TxDirection.EXPENSE:
                    vehicle_row["spent"] += Decimal(tx.amount)
                elif include_vehicle_income:
                    vehicle_row["income"] += Decimal(tx.amount)

        for scope in scopes:
            by_week = accum[scope]
            by_week.setdefault(current_week, {"spent": ZERO, "income": ZERO})
            ordered_weeks = sorted(by_week.keys())
            carry = ZERO
            base = policy_map.get(scope, ZERO)
            for ws in ordered_weeks:
                spent = by_week[ws]["spent"]
                income = by_week[ws]["income"]
                remaining = base + carry + income - spent
                self.db.add(
                    BudgetWeek(
                        chat_id=chat_id,
                        scope=scope,
                        week_start=ws,
                        base_budget=base,
                        carry_in=carry,
                        spent=spent,
                        income=income,
                        remaining=remaining,
                    )
                )
                carry = remaining
        self.db.flush()

    @staticmethod
    def _recompute(week: BudgetWeek) -> None:
        week.remaining = Decimal(week.base_budget) + Decimal(week.carry_in) + Decimal(week.income) - Decimal(week.spent)
