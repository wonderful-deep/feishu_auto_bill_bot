from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.constants import INCOME_CATEGORY
from app.models import BudgetScope, Transaction, TxDirection
from app.services.budget_service import BudgetService
from app.services.command_parsing import (
    ensure_yuan_unit,
    extract_text_from_message_content as parse_text_content,
    normalize_alias,
    parse_amount_note,
    parse_amount_with_unit,
    parse_stat_args,
    strip_leading_mention,
)
from app.services.command_rendering import (
    admin_help_text,
    build_progress_line,
    help_text,
    render_bill_reply,
    render_query_status,
    whoami_text,
)
from app.services.glm_client import GLMClassifier
from app.services.ledger_service import LedgerService
from app.services.stats_service import StatsService


class CommandService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.budget = BudgetService(db)
        self.ledger = LedgerService(db)
        self.stats = StatsService(db)
        self.classifier = GLMClassifier()

    def handle_text(
        self,
        chat_id: str,
        user_id: str,
        user_name: str,
        msg_id: str,
        text: str,
        open_id: str = "",
        union_id: str = "",
    ) -> str:
        stripped = text.strip()
        if not stripped:
            return "\u5ffd\u7565\u7a7a\u6d88\u606f\u3002"

        stripped = strip_leading_mention(stripped)
        stripped = normalize_alias(stripped)

        if stripped in {"help", "\u5e2e\u52a9", "\u83dc\u5355"} or stripped.startswith("help ") or stripped.startswith(
            "\u5e2e\u52a9 "
        ):
            return help_text()

        if stripped in {"\u6211\u662f\u8c01", "whoami"}:
            return whoami_text(user_id=user_id, open_id=open_id, union_id=union_id, user_name=user_name)

        if stripped.startswith("/query"):
            return self._query_status(chat_id)

        if stripped.startswith("/admin"):
            return self._handle_admin(
                chat_id=chat_id,
                user_id=user_id,
                text=stripped,
                open_id=open_id,
                union_id=union_id,
                user_name=user_name,
            )

        if stripped.startswith("/budget vehicle set"):
            return self._handle_budget_set(chat_id=chat_id, text=stripped, scope=BudgetScope.VEHICLE)

        if stripped.startswith("/budget set"):
            return self._handle_budget_set(chat_id=chat_id, text=stripped, scope=BudgetScope.TOTAL)

        if stripped.startswith("/stat"):
            period, category = parse_stat_args(stripped)
            result = self.stats.summarize(chat_id=chat_id, period=period, category=category)
            return self.stats.render_text(result)

        if stripped.startswith("/income"):
            amount, note = parse_amount_note(stripped.replace("/income", "", 1))
            if amount is None:
                return "\u7528\u6cd5\uff1a\u6536\u5165 120 \u9000\u6b3e"
            tx = self.ledger.add_transaction(
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                amount=amount,
                direction=TxDirection.INCOME,
                category=INCOME_CATEGORY,
                note=note or INCOME_CATEGORY,
                source_msg_id=msg_id,
            )
            return self._render_snapshot_reply(
                chat_id=chat_id,
                title=f"\u5df2\u8bb0\u5f55\u6536\u5165\uff1a{tx.amount:.2f}\uff08{tx.note}\uff09",
                recorder=user_name,
            )

        if stripped.startswith("/add"):
            content = stripped.replace("/add", "", 1).strip()
            return self._handle_nl_ledger(
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                msg_id=msg_id,
                source_text=content or stripped,
                parse_text=ensure_yuan_unit(content or stripped),
                parse_error_hint=(
                    "\u8bf7\u786e\u8ba4 GLM key \u548c BOT_MASTER_KEY \u5df2\u6b63\u786e\u914d\u7f6e\uff0c\u518d\u91cd\u8bd5\u3002"
                    "\u4f8b\u5982\uff1a\u6211\u4eca\u5929\u5348\u996d\u82b1\u4e86 35 \u5143"
                ),
            )

        return self._handle_nl_ledger(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            msg_id=msg_id,
            source_text=stripped,
            parse_text=ensure_yuan_unit(stripped),
            parse_error_hint=(
                "\u8bf7\u786e\u8ba4 GLM key \u548c BOT_MASTER_KEY \u5df2\u6b63\u786e\u914d\u7f6e\uff0c\u518d\u63cf\u8ff0\u66f4\u5177\u4f53\u3002"
                "\u4f8b\u5982\uff1a\u4eca\u5929\u52a0\u6cb9\u82b1\u4e86 260 \u5143\u3002\u5982\u9700\u6307\u4ee4\u8bf7\u53d1\uff1a\u5e2e\u52a9"
            ),
        )

    def _handle_nl_ledger(
        self,
        chat_id: str,
        user_id: str,
        user_name: str,
        msg_id: str,
        source_text: str,
        parse_text: str,
        parse_error_hint: str,
    ) -> str:
        parsed = self.classifier.parse_transaction(parse_text)
        if not parsed.ok or parsed.amount is None:
            detail = parsed.error or "unknown"
            return f"\u8bb0\u8d26\u89e3\u6790\u5931\u8d25\uff08GLM\uff09\uff1a{detail}\u3002{parse_error_hint}"

        direction = TxDirection.INCOME if parsed.is_income else TxDirection.EXPENSE
        tx = self.ledger.add_transaction(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            amount=parsed.amount,
            direction=direction,
            category=parsed.category,
            note=source_text,
            source_msg_id=msg_id,
        )
        kind = "\u6536\u5165" if tx.direction == TxDirection.INCOME else "\u652f\u51fa"
        return self._render_snapshot_reply(
            chat_id=chat_id,
            title=f"\u5df2\u8bb0\u5f55{kind}\uff1a{tx.amount:.2f}\uff0c\u5206\u7c7b\uff1a{tx.category}\uff08GLM\uff09",
            recorder=user_name,
        )

    def _handle_budget_set(self, chat_id: str, text: str, scope: BudgetScope) -> str:
        parts = text.split()
        target_idx = 3 if scope == BudgetScope.VEHICLE else 2
        usage = (
            "\u7528\u6cd5\uff1a\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e 300"
            if scope == BudgetScope.VEHICLE
            else "\u7528\u6cd5\uff1a\u9884\u7b97 \u8bbe\u7f6e 800"
        )
        if len(parts) <= target_idx:
            return usage
        amount = parse_amount_with_unit(parts[target_idx])
        if amount is None:
            return "\u9884\u7b97\u91d1\u989d\u683c\u5f0f\u9519\u8bef\u3002"
        self.budget.set_weekly_budget(chat_id, amount, scope)
        snap = self.budget.get_current_snapshot(chat_id, scope)
        if scope == BudgetScope.VEHICLE:
            return f"\u8f66\u8f86\u5468\u9884\u7b97\u5df2\u8bbe\u7f6e\u4e3a {amount:.2f}\uff0c\u672c\u5468\u8f66\u8f86\u7ed3\u4f59\uff1a{Decimal(snap.remaining):.2f}"
        return f"\u603b\u5468\u9884\u7b97\u5df2\u8bbe\u7f6e\u4e3a {amount:.2f}\uff0c\u672c\u5468\u603b\u7ed3\u4f59\uff1a{Decimal(snap.remaining):.2f}"

    def _render_snapshot_reply(self, chat_id: str, title: str, recorder: str) -> str:
        total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
        vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
        return render_bill_reply(title=title, snapshot=total, vehicle_snapshot=vehicle, recorder=recorder)

    def _handle_admin(
        self,
        chat_id: str,
        user_id: str,
        text: str,
        open_id: str = "",
        union_id: str = "",
        user_name: str = "",
    ) -> str:
        parts = text.split()
        if len(parts) >= 2 and parts[1] == "whoami":
            return whoami_text(user_id=user_id, open_id=open_id, union_id=union_id, user_name=user_name)
        if len(parts) >= 2 and parts[1] == "help":
            return admin_help_text()
        if user_id not in set(self.settings.admin_user_ids):
            return "\u65e0\u6743\u9650\uff1a\u4ec5\u7ba1\u7406\u5458\u53ef\u7528\u3002"
        if len(parts) < 2:
            return admin_help_text()
        if parts[1] == "ping":
            return "admin ok"
        if parts[1] == "cleanup":
            if len(parts) < 3:
                return "\u7528\u6cd5\uff1a\u7ba1\u7406 \u6e05\u7406 2026-01-01"
            try:
                before_dt = datetime.fromisoformat(parts[2] + "T00:00:00")
            except ValueError:
                return "\u65e5\u671f\u683c\u5f0f\u9519\u8bef\uff0c\u5e94\u4e3a YYYY-MM-DD"
            deleted = self.db.execute(
                delete(Transaction).where(Transaction.chat_id == chat_id, Transaction.created_at < before_dt)
            )
            self.budget.rebuild_chat_weeks(
                chat_id=chat_id,
                include_vehicle_income=self.settings.include_vehicle_income,
            )
            self.db.flush()
            return f"\u6e05\u7406\u5b8c\u6210\uff0c\u5220\u9664\u884c\u6570\uff1a{deleted.rowcount or 0}"
        if parts[1] == "purge":
            if len(parts) < 3 or parts[2] != "CONFIRM":
                return "\u9ad8\u5371\u64cd\u4f5c\uff0c\u8bf7\u4f7f\u7528\uff1a\u7ba1\u7406 \u6e05\u7a7a \u786e\u8ba4"
            self.db.execute(delete(Transaction).where(Transaction.chat_id == chat_id))
            self.budget.rebuild_chat_weeks(
                chat_id=chat_id,
                include_vehicle_income=self.settings.include_vehicle_income,
            )
            self.db.flush()
            return "\u5df2\u6e05\u7a7a\u5168\u90e8\u6d41\u6c34\u3002"
        return "\u672a\u77e5\u7ba1\u7406\u547d\u4ee4\u3002"

    def _query_status(self, chat_id: str) -> str:
        total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
        vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
        return render_query_status(total=total, vehicle=vehicle)

    @staticmethod
    def extract_text_from_message_content(content: str) -> str:
        return parse_text_content(content)

    @staticmethod
    def _parse_amount(s: str) -> Optional[Decimal]:
        return parse_amount_with_unit(s)

    @staticmethod
    def _normalize_zh_alias(text: str) -> str:
        return normalize_alias(text)

    @staticmethod
    def _parse_stat_args(text: str):
        return parse_stat_args(text)

    @staticmethod
    def _help_text() -> str:
        return help_text()

    @staticmethod
    def _admin_help_text() -> str:
        return admin_help_text()

    @staticmethod
    def _whoami_text(user_id: str, open_id: str, union_id: str, user_name: str) -> str:
        return whoami_text(user_id=user_id, open_id=open_id, union_id=union_id, user_name=user_name)

    @staticmethod
    def _build_progress_line(spent: Decimal, budget_total: Decimal, width: int = 18) -> str:
        return build_progress_line(spent=spent, budget_total=budget_total, width=width)

    @staticmethod
    def _strip_leading_mention(text: str) -> str:
        return strip_leading_mention(text)

    @staticmethod
    def _ensure_yuan_unit(text: str) -> str:
        return ensure_yuan_unit(text)

    @staticmethod
    def _parse_amount_note(raw: str):
        return parse_amount_note(raw)

    @staticmethod
    def _format_bill_reply(title: str, snapshot, vehicle_snapshot, recorder: str) -> str:
        return render_bill_reply(title=title, snapshot=snapshot, vehicle_snapshot=vehicle_snapshot, recorder=recorder)
