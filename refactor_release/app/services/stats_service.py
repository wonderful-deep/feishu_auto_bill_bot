from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models import BudgetScope, Transaction, TxDirection
from app.services.budget_service import BudgetService
from app.utils.time import period_bounds


@dataclass
class StatsResult:
    period: str
    income: Decimal
    expense: Decimal
    by_category: list[tuple[str, Decimal]]
    by_user: list[tuple[str, Decimal]]
    total_budget_remaining: Decimal
    vehicle_budget_remaining: Decimal


class StatsService:
    def __init__(self, db: Session):
        self.db = db
        self.budgets = BudgetService(db)

    def summarize(
        self, chat_id: str, period: str, user_id: Optional[str] = None, category: Optional[str] = None
    ) -> StatsResult:
        start, end = period_bounds(period)
        filters = [Transaction.chat_id == chat_id, Transaction.created_at >= start, Transaction.created_at < end]
        if user_id:
            filters.append(Transaction.user_id == user_id)
        if category:
            filters.append(Transaction.category == category)

        income_expr = func.coalesce(
            func.sum(case((Transaction.direction == TxDirection.INCOME, Transaction.amount), else_=0)), 0
        )
        expense_expr = func.coalesce(
            func.sum(case((Transaction.direction == TxDirection.EXPENSE, Transaction.amount), else_=0)), 0
        )

        income, expense = self.db.execute(select(income_expr, expense_expr).where(and_(*filters))).one()

        category_rows = self.db.execute(
            select(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0))
            .where(and_(*filters), Transaction.direction == TxDirection.EXPENSE)
            .group_by(Transaction.category)
            .order_by(func.sum(Transaction.amount).desc())
        ).all()
        user_rows = self.db.execute(
            select(Transaction.user_name, func.coalesce(func.sum(Transaction.amount), 0))
            .where(and_(*filters), Transaction.direction == TxDirection.EXPENSE)
            .group_by(Transaction.user_name)
            .order_by(func.sum(Transaction.amount).desc())
        ).all()

        total_snapshot = self.budgets.get_current_snapshot(chat_id, BudgetScope.TOTAL)
        vehicle_snapshot = self.budgets.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
        return StatsResult(
            period=period,
            income=Decimal(income),
            expense=Decimal(expense),
            by_category=[(r[0], Decimal(r[1])) for r in category_rows],
            by_user=[(r[0], Decimal(r[1])) for r in user_rows],
            total_budget_remaining=Decimal(total_snapshot.remaining),
            vehicle_budget_remaining=Decimal(vehicle_snapshot.remaining),
        )

    @staticmethod
    def render_text(result: StatsResult) -> str:
        lines = [
            f"Period: {result.period}",
            f"Income: {result.income:.2f}",
            f"Expense: {result.expense:.2f}",
            f"Net: {(result.income - result.expense):.2f}",
            "",
            f"Current total weekly remaining: {result.total_budget_remaining:.2f}",
            f"Current vehicle weekly remaining: {result.vehicle_budget_remaining:.2f}",
            "",
            "Expense by category:",
        ]
        if not result.by_category:
            lines.append("- none")
        else:
            lines.extend([f"- {name}: {amount:.2f}" for name, amount in result.by_category])
        lines.append("")
        lines.append("Expense by user:")
        if not result.by_user:
            lines.append("- none")
        else:
            lines.extend([f"- {name}: {amount:.2f}" for name, amount in result.by_user])
        return "\n".join(lines)
