from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.constants import VEHICLE_CATEGORY
from app.database import Base
from app.models import BudgetScope, TxDirection
from app.services.budget_service import BudgetService
from app.services.ledger_service import LedgerService


def test_vehicle_budget_isolated():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db: Session = SessionLocal()

    budget = BudgetService(db)
    ledger = LedgerService(db)

    budget.set_weekly_budget("chat_1", Decimal("800"), BudgetScope.TOTAL)
    budget.set_weekly_budget("chat_1", Decimal("300"), BudgetScope.VEHICLE)
    ledger.add_transaction("chat_1", "u1", "A", Decimal("100"), TxDirection.EXPENSE, "\u9910\u996e", "lunch")
    ledger.add_transaction("chat_1", "u1", "A", Decimal("50"), TxDirection.EXPENSE, VEHICLE_CATEGORY, "fuel")
    db.commit()

    total = budget.get_current_snapshot("chat_1", BudgetScope.TOTAL)
    vehicle = budget.get_current_snapshot("chat_1", BudgetScope.VEHICLE)
    assert total.spent == Decimal("150.00")
    assert vehicle.spent == Decimal("50.00")
    assert total.remaining == Decimal("650.00")
    assert vehicle.remaining == Decimal("250.00")

    created = budget.rollover_all_chats(target_week=total.week_start + timedelta(days=7))
    assert created >= 2
