from __future__ import annotations

from decimal import Decimal


def help_text() -> str:
    return (
        "\u8d26\u672c\u673a\u5668\u4eba\u5e2e\u52a9\n"
        "1) \u8bb0\u8d26\uff08\u81ea\u7136\u8bed\u53e5\uff0c\u65e0\u9700\u547d\u4ee4\uff09\uff1a\u5348\u996d 35\uff0c\u52a0\u6cb9 260\uff0c\u9000\u6b3e 80\n"
        "2) \u6536\u5165\uff1a\u6536\u5165 120 \u9000\u6b3e\n"
        "3) \u603b\u9884\u7b97\uff1a\u9884\u7b97 \u8bbe\u7f6e 800\n"
        "4) \u8f66\u8f86\u9884\u7b97\uff1a\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e 300\n"
        "5) \u67e5\u8be2\uff1a\u67e5\u8be2 | \u9884\u7b97 \u67e5\u8be2 | \u72b6\u6001 | \u770b\u677f\n"
        "6) \u7edf\u8ba1\uff1a\u7edf\u8ba1 \u5468 | \u7edf\u8ba1 \u6708 | \u7edf\u8ba1 \u5b63 | \u7edf\u8ba1 \u5e74 | \u7edf\u8ba1 \u6708 \u8f66\u8f86\n"
        "7) \u7ba1\u7406\uff08\u4ec5\u7ba1\u7406\u5458\uff09\uff1a\u7ba1\u7406 \u5e2e\u52a9 | \u7ba1\u7406 \u5065\u5eb7 | \u7ba1\u7406 \u6211\u662f\u8c01 | \u7ba1\u7406 \u6e05\u7406 2026-01-01 | \u7ba1\u7406 \u6e05\u7a7a \u786e\u8ba4\n"
        "8) \u5e2e\u52a9\uff1a\u5e2e\u52a9"
    )


def admin_help_text() -> str:
    return (
        "\U0001f6e0 \u7ba1\u7406\u5458\u5e2e\u52a9\n"
        "- \u7ba1\u7406 \u5e2e\u52a9\uff1a\u67e5\u770b\u7ba1\u7406\u547d\u4ee4\n"
        "- \u7ba1\u7406 \u5065\u5eb7\uff1a\u68c0\u67e5\u7ba1\u7406\u80fd\u529b\n"
        "- \u7ba1\u7406 \u6211\u662f\u8c01\uff1a\u67e5\u770b user_id/open_id/union_id\n"
        "- \u7ba1\u7406 \u6e05\u7406 YYYY-MM-DD\uff1a\u6e05\u7406\u8be5\u65e5\u671f\u4e4b\u524d\u6d41\u6c34\n"
        "- \u7ba1\u7406 \u6e05\u7a7a \u786e\u8ba4\uff1a\u6e05\u7a7a\u5168\u90e8\u6d41\u6c34\uff08\u9ad8\u5371\uff09"
    )


def whoami_text(user_id: str, open_id: str, union_id: str, user_name: str) -> str:
    return (
        "\U0001f4cc \u4f60\u7684\u8eab\u4efd\u4fe1\u606f\n"
        f"- \u540d\u5b57\uff1a{user_name or 'unknown'}\n"
        f"- user_id\uff1a{user_id or 'N/A'}\n"
        f"- open_id\uff1a{open_id or 'N/A'}\n"
        f"- union_id\uff1a{union_id or 'N/A'}"
    )


def build_progress_line(spent: Decimal, budget_total: Decimal, width: int = 18) -> str:
    if budget_total <= 0:
        return "[------------------] 0.0% (0.00/0.00)"
    ratio = float(spent / budget_total)
    ratio = max(0.0, min(1.0, ratio))
    filled = int(round(ratio * width))
    bar = ("#" * filled) + ("-" * (width - filled))
    return f"[{bar}] {ratio * 100:.1f}% ({spent:.2f}/{budget_total:.2f})"


def render_query_status(total, vehicle) -> str:
    total_base = Decimal(total.base_budget)
    total_carry = Decimal(total.carry_in)
    total_spent = Decimal(total.spent)
    total_income = Decimal(total.income)
    total_remaining = Decimal(total.remaining)
    total_budget_total = total_base + total_carry + total_income
    total_progress = build_progress_line(total_spent, total_budget_total)

    vehicle_base = Decimal(vehicle.base_budget)
    vehicle_carry = Decimal(vehicle.carry_in)
    vehicle_spent = Decimal(vehicle.spent)
    vehicle_income = Decimal(vehicle.income)
    vehicle_remaining = Decimal(vehicle.remaining)
    vehicle_budget_total = vehicle_base + vehicle_carry + vehicle_income
    vehicle_progress = build_progress_line(vehicle_spent, vehicle_budget_total)

    return (
        "\U0001f4ca \u672c\u5468\u8d22\u52a1\u770b\u677f\n"
        "\n"
        "\U0001f4b0 \u603b\u9884\u7b97\n"
        f"\u2022 \u57fa\u7840\u9884\u7b97\uff1a{total_base:.2f}\n"
        f"\u2022 \u4e0a\u5468\u7ed3\u8f6c\uff1a{total_carry:.2f}\n"
        f"\u2022 \u672c\u5468\u6536\u5165\uff1a{total_income:.2f}\n"
        f"\u2022 \u672c\u5468\u82b1\u8d39\uff1a{total_spent:.2f}\n"
        f"\u2022 \u672c\u5468\u5269\u4f59\uff1a{total_remaining:.2f}\n"
        f"\u2022 \u82b1\u8d39\u8fdb\u5ea6\uff1a{total_progress}\n"
        "\n"
        "\U0001f697 \u8f66\u8f86\u9884\u7b97\n"
        f"\u2022 \u57fa\u7840\u9884\u7b97\uff1a{vehicle_base:.2f}\n"
        f"\u2022 \u4e0a\u5468\u7ed3\u8f6c\uff1a{vehicle_carry:.2f}\n"
        f"\u2022 \u672c\u5468\u6536\u5165\uff1a{vehicle_income:.2f}\n"
        f"\u2022 \u672c\u5468\u82b1\u8d39\uff1a{vehicle_spent:.2f}\n"
        f"\u2022 \u672c\u5468\u5269\u4f59\uff1a{vehicle_remaining:.2f}\n"
        f"\u2022 \u82b1\u8d39\u8fdb\u5ea6\uff1a{vehicle_progress}"
    )


def render_bill_reply(title: str, snapshot, vehicle_snapshot, recorder: str) -> str:
    spent = Decimal(snapshot.spent)
    income = Decimal(snapshot.income)
    remaining = Decimal(snapshot.remaining)
    budget_total = Decimal(snapshot.base_budget) + Decimal(snapshot.carry_in) + income
    progress_line = build_progress_line(spent, budget_total)

    vehicle_spent = Decimal(vehicle_snapshot.spent)
    vehicle_income = Decimal(vehicle_snapshot.income)
    vehicle_remaining = Decimal(vehicle_snapshot.remaining)
    vehicle_budget_total = Decimal(vehicle_snapshot.base_budget) + Decimal(vehicle_snapshot.carry_in) + vehicle_income
    vehicle_progress = build_progress_line(vehicle_spent, vehicle_budget_total)

    return (
        f"\u2705 {title}\n"
        f"\U0001f464 \u8bb0\u5f55\u4eba\uff1a{recorder or 'unknown'}\n"
        "\n"
        "\U0001f4b0 \u672c\u5468\u603b\u9884\u7b97\n"
        f"\u2022 \u5269\u4f59\uff1a{remaining:.2f}\n"
        f"\u2022 \u82b1\u8d39\uff1a{spent:.2f}\n"
        f"\u2022 \u6536\u5165\uff1a{income:.2f}\n"
        f"\u2022 \u82b1\u8d39\u8fdb\u5ea6\uff1a{progress_line}\n"
        "\n"
        "\U0001f697 \u672c\u5468\u8f66\u8f86\u9884\u7b97\n"
        f"\u2022 \u5269\u4f59\uff1a{vehicle_remaining:.2f}\n"
        f"\u2022 \u82b1\u8d39\uff1a{vehicle_spent:.2f}\n"
        f"\u2022 \u6536\u5165\uff1a{vehicle_income:.2f}\n"
        f"\u2022 \u82b1\u8d39\u8fdb\u5ea6\uff1a{vehicle_progress}"
    )
