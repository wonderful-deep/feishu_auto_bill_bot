from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import SessionLocal
from app.models import BudgetScope
from app.services.budget_service import BudgetService
from app.utils.time import now_local, week_start_for


def dec(v: str) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"))


def fmt(d: Decimal) -> str:
    return f"{d:.2f}"


def print_scope(title: str, snap) -> None:
    base = Decimal(snap.base_budget)
    carry = Decimal(snap.carry_in)
    spent = Decimal(snap.spent)
    income = Decimal(snap.income)
    remaining = Decimal(snap.remaining)
    print(f"{title}")
    print(f"  week_start: {snap.week_start}")
    print(f"  base_budget: {fmt(base)}")
    print(f"  carry_in:    {fmt(carry)}")
    print(f"  spent:       {fmt(spent)}")
    print(f"  income:      {fmt(income)}")
    print(f"  remaining:   {fmt(remaining)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Test cross-week rollover for a specific chat.")
    parser.add_argument("--chat-id", required=True, help="Use a dedicated test chat id, e.g. test_cross_week_001")
    parser.add_argument("--total-budget", default="800", help="Total weekly base budget")
    parser.add_argument("--vehicle-budget", default="300", help="Vehicle weekly base budget")
    parser.add_argument("--total-spent", default="0", help="Current week total spent")
    parser.add_argument("--total-income", default="0", help="Current week total income")
    parser.add_argument("--vehicle-spent", default="0", help="Current week vehicle spent")
    parser.add_argument("--vehicle-income", default="0", help="Current week vehicle income")
    args = parser.parse_args()

    chat_id = args.chat_id
    current_week = week_start_for(now_local())
    next_week = current_week + timedelta(days=7)

    with SessionLocal() as db:
        svc = BudgetService(db)

        svc.set_weekly_budget(chat_id, dec(args.total_budget), BudgetScope.TOTAL)
        svc.set_weekly_budget(chat_id, dec(args.vehicle_budget), BudgetScope.VEHICLE)

        total_week = svc.ensure_week(chat_id, BudgetScope.TOTAL, current_week)
        total_week.spent = dec(args.total_spent)
        total_week.income = dec(args.total_income)
        svc._recompute(total_week)  # noqa: SLF001

        vehicle_week = svc.ensure_week(chat_id, BudgetScope.VEHICLE, current_week)
        vehicle_week.spent = dec(args.vehicle_spent)
        vehicle_week.income = dec(args.vehicle_income)
        svc._recompute(vehicle_week)  # noqa: SLF001

        db.commit()

        print("=== Current Week (before rollover) ===")
        print_scope("TOTAL", svc.get_current_snapshot(chat_id, BudgetScope.TOTAL))
        print_scope("VEHICLE", svc.get_current_snapshot(chat_id, BudgetScope.VEHICLE))

        created = svc.rollover_all_chats(target_week=next_week)
        db.commit()

        total_next = svc.ensure_week(chat_id, BudgetScope.TOTAL, next_week)
        vehicle_next = svc.ensure_week(chat_id, BudgetScope.VEHICLE, next_week)

        print("")
        print("=== Next Week (after rollover) ===")
        print(f"rollover_created_records: {created}")
        print_scope(
            "TOTAL",
            type("S", (), {
                "week_start": total_next.week_start,
                "base_budget": total_next.base_budget,
                "carry_in": total_next.carry_in,
                "spent": total_next.spent,
                "income": total_next.income,
                "remaining": total_next.remaining,
            })(),
        )
        print_scope(
            "VEHICLE",
            type("S", (), {
                "week_start": vehicle_next.week_start,
                "base_budget": vehicle_next.base_budget,
                "carry_in": vehicle_next.carry_in,
                "spent": vehicle_next.spent,
                "income": vehicle_next.income,
                "remaining": vehicle_next.remaining,
            })(),
        )
        print("")
        print("Rule check:")
        print("  next.remaining = base_budget + carry_in + income - spent")
        print("  carry_in should equal previous week remaining (can be negative).")


if __name__ == "__main__":
    main()

