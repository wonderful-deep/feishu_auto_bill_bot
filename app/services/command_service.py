from __future__ import annotations

import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.constants import INCOME_CATEGORY, VEHICLE_CATEGORY
from app.models import BudgetScope, Transaction, TxDirection
from app.services.budget_service import BudgetService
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
            return "忽略空消息。"

        stripped = self._strip_leading_mention(stripped)
        stripped = self._normalize_zh_alias(stripped)

        if stripped in {"help", "帮助", "菜单"} or stripped.startswith("help ") or stripped.startswith("帮助 "):
            return self._help_text()

        if stripped in {"我是谁", "whoami"}:
            return self._whoami_text(user_id=user_id, open_id=open_id, union_id=union_id, user_name=user_name)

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
            parts = stripped.split()
            if len(parts) < 4:
                return "用法：预算 车辆 设置 300"
            amount = self._parse_amount(parts[3])
            if amount is None:
                return "预算金额格式错误。"
            self.budget.set_weekly_budget(chat_id, amount, BudgetScope.VEHICLE)
            snap = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
            return f"车辆周预算已设置为 {amount:.2f}，本周车辆结余：{Decimal(snap.remaining):.2f}"

        if stripped.startswith("/budget set"):
            parts = stripped.split()
            if len(parts) < 3:
                return "用法：预算 设置 800"
            amount = self._parse_amount(parts[2])
            if amount is None:
                return "预算金额格式错误。"
            self.budget.set_weekly_budget(chat_id, amount, BudgetScope.TOTAL)
            snap = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
            return f"总周预算已设置为 {amount:.2f}，本周总结余：{Decimal(snap.remaining):.2f}"

        if stripped.startswith("/stat"):
            period, category = self._parse_stat_args(stripped)
            result = self.stats.summarize(chat_id=chat_id, period=period, category=category)
            return self.stats.render_text(result)

        if stripped.startswith("/income"):
            amount, note = self._parse_amount_note(stripped.replace("/income", "", 1))
            if amount is None:
                return "用法：收入 120 退款"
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
            total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
            vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
            return self._format_bill_reply(
                title=f"已记录收入：{tx.amount:.2f}（{tx.note}）",
                snapshot=total,
                vehicle_snapshot=vehicle,
                recorder=user_name,
            )

        if stripped.startswith("/add"):
            content = stripped.replace("/add", "", 1).strip()
            parsed_input = self._ensure_yuan_unit(content or stripped)
            parsed = self.classifier.parse_transaction(parsed_input)
            if not parsed.ok or parsed.amount is None:
                detail = parsed.error or "unknown"
                return (
                    f"记账解析失败（GLM）：{detail}。"
                    "请确认 GLM key 和 BOT_MASTER_KEY 已正确配置，再重试。"
                    "例如：我今天午饭花了 35 元"
                )
            direction = TxDirection.INCOME if parsed.is_income else TxDirection.EXPENSE
            tx = self.ledger.add_transaction(
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                amount=parsed.amount,
                direction=direction,
                category=parsed.category,
                note=content or stripped,
                source_msg_id=msg_id,
            )
            kind = "收入" if tx.direction == TxDirection.INCOME else "支出"
            total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
            vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
            return self._format_bill_reply(
                title=f"已记录{kind}：{tx.amount:.2f}，分类：{tx.category}（GLM）",
                snapshot=total,
                vehicle_snapshot=vehicle,
                recorder=user_name,
            )

        parsed_input = self._ensure_yuan_unit(stripped)
        parsed = self.classifier.parse_transaction(parsed_input)
        if not parsed.ok or parsed.amount is None:
            detail = parsed.error or "unknown"
            return (
                f"记账解析失败（GLM）：{detail}。"
                "请确认 GLM key 和 BOT_MASTER_KEY 已正确配置，再描述更具体。"
                "例如：今天加油花了 260 元。"
                "如需指令请发：帮助"
            )
        direction = TxDirection.INCOME if parsed.is_income else TxDirection.EXPENSE
        tx = self.ledger.add_transaction(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            amount=parsed.amount,
            direction=direction,
            category=parsed.category,
            note=stripped,
            source_msg_id=msg_id,
        )
        kind = "收入" if tx.direction == TxDirection.INCOME else "支出"
        total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
        vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)
        return self._format_bill_reply(
            title=f"已记录{kind}：{tx.amount:.2f}，分类：{tx.category}（GLM）",
            snapshot=total,
            vehicle_snapshot=vehicle,
            recorder=user_name,
        )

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
            return self._whoami_text(user_id=user_id, open_id=open_id, union_id=union_id, user_name=user_name)
        if len(parts) >= 2 and parts[1] == "help":
            return self._admin_help_text()
        if user_id not in set(self.settings.admin_user_ids):
            return "无权限：仅管理员可用。"
        if len(parts) < 2:
            return self._admin_help_text()
        if parts[1] == "ping":
            return "admin ok"
        if parts[1] == "cleanup":
            if len(parts) < 3:
                return "用法：管理 清理 2026-01-01"
            try:
                before_dt = datetime.fromisoformat(parts[2] + "T00:00:00")
            except ValueError:
                return "日期格式错误，应为 YYYY-MM-DD"
            deleted = self.db.execute(
                delete(Transaction).where(Transaction.chat_id == chat_id, Transaction.created_at < before_dt)
            )
            self.budget.rebuild_chat_weeks(
                chat_id=chat_id,
                include_vehicle_income=self.settings.include_vehicle_income,
            )
            self.db.flush()
            return f"清理完成，删除行数：{deleted.rowcount or 0}"
        if parts[1] == "purge":
            if len(parts) < 3 or parts[2] != "CONFIRM":
                return "高危操作，请使用：管理 清空 确认"
            self.db.execute(delete(Transaction).where(Transaction.chat_id == chat_id))
            self.budget.rebuild_chat_weeks(
                chat_id=chat_id,
                include_vehicle_income=self.settings.include_vehicle_income,
            )
            self.db.flush()
            return "已清空全部流水。"
        return "未知管理命令。"

    @staticmethod
    def extract_text_from_message_content(content: str) -> str:
        try:
            data = json.loads(content)
            return data.get("text", "")
        except Exception:
            return content

    @staticmethod
    def _parse_amount(s: str) -> Optional[Decimal]:
        return CommandService._parse_amount_with_unit(s)

    def _parse_amount_note(self, raw: str) -> Tuple[Optional[Decimal], str]:
        parts = raw.strip().split(maxsplit=1)
        if not parts:
            return None, ""
        amount = self._parse_amount(parts[0])
        note = parts[1].strip() if len(parts) > 1 else ""
        return amount, note

    @staticmethod
    def _parse_stat_args(text: str) -> Tuple[str, Optional[str]]:
        parts = text.split()
        period = "week"
        category = None
        if len(parts) >= 2 and parts[1] in {"week", "month", "quarter", "year"}:
            period = parts[1]
        if len(parts) >= 2 and parts[1] in {"周", "月", "季", "季度", "年"}:
            mapping = {"周": "week", "月": "month", "季": "quarter", "季度": "quarter", "年": "year"}
            period = mapping[parts[1]]
        if len(parts) >= 3:
            category = parts[2]
            if category in {"车用"}:
                category = VEHICLE_CATEGORY
        return period, category

    @staticmethod
    def _normalize_zh_alias(text: str) -> str:
        t = text.strip().replace("\u3000", " ")
        compact = {
            "预算设置": "预算 设置",
            "预算车辆设置": "预算 车辆 设置",
            "预算车用设置": "预算 车辆 设置",
            "预算查询": "预算 查询",
            "统计周": "统计 周",
            "统计月": "统计 月",
            "统计季": "统计 季",
            "统计年": "统计 年",
        }
        for k, v in compact.items():
            if t.startswith(k):
                t = t.replace(k, v, 1)
                break
        alias = {
            "/记账": "/add",
            "/记帐": "/add",
            "/收入": "/income",
            "/统计": "/stat",
            "/预算 设置": "/budget set",
            "/预算 车辆 设置": "/budget vehicle set",
            "/预算 车用 设置": "/budget vehicle set",
            "/管理 清理": "/admin cleanup",
            "/管理 清空 确认": "/admin purge CONFIRM",
            "/管理 健康": "/admin ping",
            "/管理 我是谁": "/admin whoami",
            "/管理 帮助": "/admin help",
            "记账": "/add",
            "记帐": "/add",
            "收入": "/income",
            "统计": "/stat",
            "预算 设置": "/budget set",
            "预算 车辆 设置": "/budget vehicle set",
            "预算 车用 设置": "/budget vehicle set",
            "查询": "/query",
            "预算 查询": "/query",
            "状态": "/query",
            "看板": "/query",
            "管理 清理": "/admin cleanup",
            "管理 清空 确认": "/admin purge CONFIRM",
            "管理 健康": "/admin ping",
            "管理 我是谁": "/admin whoami",
            "管理 帮助": "/admin help",
            "budget set": "/budget set",
            "budget vehicle set": "/budget vehicle set",
            "query": "/query",
            "status": "/query",
            "stat": "/stat",
            "income": "/income",
            "admin cleanup": "/admin cleanup",
            "admin purge CONFIRM": "/admin purge CONFIRM",
            "admin ping": "/admin ping",
            "admin whoami": "/admin whoami",
            "admin help": "/admin help",
            "我是谁": "whoami",
        }
        for k, v in alias.items():
            if t.startswith(k):
                return t.replace(k, v, 1)
        return t

    @staticmethod
    def _help_text() -> str:
        return (
            "账本机器人帮助\n"
            "1) 记账（自然语句，无需命令）：午饭 35，加油 260，退款 80\n"
            "2) 收入：收入 120 退款\n"
            "3) 总预算：预算 设置 800\n"
            "4) 车辆预算：预算 车辆 设置 300\n"
            "5) 查询：查询 | 预算 查询 | 状态 | 看板\n"
            "6) 统计：统计 周 | 统计 月 | 统计 季 | 统计 年 | 统计 月 车辆\n"
            "7) 管理（仅管理员）：管理 帮助 | 管理 健康 | 管理 我是谁 | 管理 清理 2026-01-01 | 管理 清空 确认\n"
            "8) 帮助：帮助"
        )

    def _query_status(self, chat_id: str) -> str:
        total = self.budget.get_current_snapshot(chat_id, BudgetScope.TOTAL)
        vehicle = self.budget.get_current_snapshot(chat_id, BudgetScope.VEHICLE)

        total_base = Decimal(total.base_budget)
        total_carry = Decimal(total.carry_in)
        total_spent = Decimal(total.spent)
        total_income = Decimal(total.income)
        total_remaining = Decimal(total.remaining)
        total_budget_total = total_base + total_carry + total_income
        total_progress = self._build_progress_line(total_spent, total_budget_total)

        vehicle_base = Decimal(vehicle.base_budget)
        vehicle_carry = Decimal(vehicle.carry_in)
        vehicle_spent = Decimal(vehicle.spent)
        vehicle_income = Decimal(vehicle.income)
        vehicle_remaining = Decimal(vehicle.remaining)
        vehicle_budget_total = vehicle_base + vehicle_carry + vehicle_income
        vehicle_progress = self._build_progress_line(vehicle_spent, vehicle_budget_total)

        return (
            "📊 本周财务看板\n"
            "\n"
            "💰 总预算\n"
            f"• 基础预算：{total_base:.2f}\n"
            f"• 上周结转：{total_carry:.2f}\n"
            f"• 本周收入：{total_income:.2f}\n"
            f"• 本周花费：{total_spent:.2f}\n"
            f"• 本周剩余：{total_remaining:.2f}\n"
            f"• 花费进度：{total_progress}\n"
            "\n"
            "🚗 车辆预算\n"
            f"• 基础预算：{vehicle_base:.2f}\n"
            f"• 上周结转：{vehicle_carry:.2f}\n"
            f"• 本周收入：{vehicle_income:.2f}\n"
            f"• 本周花费：{vehicle_spent:.2f}\n"
            f"• 本周剩余：{vehicle_remaining:.2f}\n"
            f"• 花费进度：{vehicle_progress}"
        )

    @staticmethod
    def _strip_leading_mention(text: str) -> str:
        t = text.replace("\u2005", " ").strip()
        t = re.sub(r"^\s*<at[^>]*>.*?</at>\s*", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^\s*@\S+\s*", "", t)
        return t.strip()

    @staticmethod
    def _format_bill_reply(title: str, snapshot, vehicle_snapshot, recorder: str) -> str:
        spent = Decimal(snapshot.spent)
        income = Decimal(snapshot.income)
        remaining = Decimal(snapshot.remaining)
        budget_total = Decimal(snapshot.base_budget) + Decimal(snapshot.carry_in) + income
        progress_line = CommandService._build_progress_line(spent, budget_total)

        vehicle_spent = Decimal(vehicle_snapshot.spent)
        vehicle_income = Decimal(vehicle_snapshot.income)
        vehicle_remaining = Decimal(vehicle_snapshot.remaining)
        vehicle_budget_total = Decimal(vehicle_snapshot.base_budget) + Decimal(vehicle_snapshot.carry_in) + vehicle_income
        vehicle_progress = CommandService._build_progress_line(vehicle_spent, vehicle_budget_total)

        return (
            f"✅ {title}\n"
            f"👤 记录人：{recorder or 'unknown'}\n"
            "\n"
            "💰 本周总预算\n"
            f"• 剩余：{remaining:.2f}\n"
            f"• 花费：{spent:.2f}\n"
            f"• 收入：{income:.2f}\n"
            f"• 花费进度：{progress_line}\n"
            "\n"
            "🚗 本周车辆预算\n"
            f"• 剩余：{vehicle_remaining:.2f}\n"
            f"• 花费：{vehicle_spent:.2f}\n"
            f"• 收入：{vehicle_income:.2f}\n"
            f"• 花费进度：{vehicle_progress}"
        )

    @staticmethod
    def _build_progress_line(spent: Decimal, budget_total: Decimal, width: int = 18) -> str:
        if budget_total <= 0:
            return "[------------------] 0.0% (0.00/0.00)"
        ratio = float(spent / budget_total)
        ratio = max(0.0, min(1.0, ratio))
        filled = int(round(ratio * width))
        bar = ("#" * filled) + ("-" * (width - filled))
        return f"[{bar}] {ratio * 100:.1f}% ({spent:.2f}/{budget_total:.2f})"

    @staticmethod
    def _whoami_text(user_id: str, open_id: str, union_id: str, user_name: str) -> str:
        return (
            "📌 你的身份信息\n"
            f"- 名字：{user_name or 'unknown'}\n"
            f"- user_id：{user_id or 'N/A'}\n"
            f"- open_id：{open_id or 'N/A'}\n"
            f"- union_id：{union_id or 'N/A'}"
        )

    @staticmethod
    def _admin_help_text() -> str:
        return (
            "🛠 管理员帮助\n"
            "- 管理 帮助：查看管理命令\n"
            "- 管理 健康：检查管理能力\n"
            "- 管理 我是谁：查看 user_id/open_id/union_id\n"
            "- 管理 清理 YYYY-MM-DD：清理该日期之前流水\n"
            "- 管理 清空 确认：清空全部流水（高危）"
        )

    @staticmethod
    def _parse_amount_with_unit(token: str) -> Optional[Decimal]:
        t = token.strip().replace(",", "")
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([万千百wWkKmM]?)", t)
        if not m:
            return None
        num_s, unit = m.group(1), (m.group(2) or "")
        try:
            value = Decimal(num_s)
        except InvalidOperation:
            return None
        multipliers = {
            "": Decimal("1"),
            "百": Decimal("100"),
            "千": Decimal("1000"),
            "k": Decimal("1000"),
            "K": Decimal("1000"),
            "万": Decimal("10000"),
            "w": Decimal("10000"),
            "W": Decimal("10000"),
            "m": Decimal("1000000"),
            "M": Decimal("1000000"),
        }
        mul = multipliers.get(unit)
        if mul is None:
            return None
        amount = value * mul
        if amount <= 0:
            return None
        return amount.quantize(Decimal("0.01"))

    @staticmethod
    def _ensure_yuan_unit(text: str) -> str:
        """
        If the first detected amount has no explicit unit, append '元' after it.
        Example: '洗车20' -> '洗车20元'
        """
        m = re.search(r"(\d+(?:\.\d+)?)\s*([万千百wWkKmM元块￥¥]?)", text)
        if not m:
            return text
        unit = m.group(2) or ""
        if unit:
            return text
        insert_at = m.end(1)
        return text[:insert_at] + "元" + text[insert_at:]
