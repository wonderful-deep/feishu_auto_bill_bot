from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Transaction, TxDirection
from app.services.budget_service import BudgetService
from app.utils.time import now_local, week_start_for


class LedgerService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.budgets = BudgetService(db)

    def add_transaction(
        self,
        chat_id: str,
        user_id: str,
        user_name: str,
        amount: Decimal,
        direction: TxDirection,
        category: str,
        note: str,
        source_msg_id: str = "",
    ) -> Transaction:
        tx = Transaction(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            amount=amount,
            direction=direction,
            category=category,
            note=note,
            source_msg_id=source_msg_id,
            created_at=now_local(),
        )
        self.db.add(tx)
        week_start = week_start_for(now_local())
        self.budgets.touch_transaction(
            chat_id=chat_id,
            week_start=week_start,
            direction=direction.value,
            amount=amount,
            category=category,
            include_vehicle_income=self.settings.include_vehicle_income,
        )
        self.db.flush()
        return tx

