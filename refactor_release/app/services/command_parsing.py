from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

from app.constants import VEHICLE_CATEGORY

COMPACT_ALIASES = {
    "\u9884\u7b97\u8bbe\u7f6e": "\u9884\u7b97 \u8bbe\u7f6e",
    "\u9884\u7b97\u8f66\u8f86\u8bbe\u7f6e": "\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e",
    "\u9884\u7b97\u8f66\u7528\u8bbe\u7f6e": "\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e",
    "\u9884\u7b97\u67e5\u8be2": "\u9884\u7b97 \u67e5\u8be2",
    "\u7edf\u8ba1\u5468": "\u7edf\u8ba1 \u5468",
    "\u7edf\u8ba1\u6708": "\u7edf\u8ba1 \u6708",
    "\u7edf\u8ba1\u5b63": "\u7edf\u8ba1 \u5b63",
    "\u7edf\u8ba1\u5e74": "\u7edf\u8ba1 \u5e74",
}

COMMAND_ALIASES = {
    "/\u8bb0\u8d26": "/add",
    "/\u8bb0\u5e10": "/add",
    "/\u6536\u5165": "/income",
    "/\u7edf\u8ba1": "/stat",
    "/\u9884\u7b97 \u8bbe\u7f6e": "/budget set",
    "/\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e": "/budget vehicle set",
    "/\u9884\u7b97 \u8f66\u7528 \u8bbe\u7f6e": "/budget vehicle set",
    "/\u7ba1\u7406 \u6e05\u7406": "/admin cleanup",
    "/\u7ba1\u7406 \u6e05\u7a7a \u786e\u8ba4": "/admin purge CONFIRM",
    "/\u7ba1\u7406 \u5065\u5eb7": "/admin ping",
    "/\u7ba1\u7406 \u6211\u662f\u8c01": "/admin whoami",
    "/\u7ba1\u7406 \u5e2e\u52a9": "/admin help",
    "\u8bb0\u8d26": "/add",
    "\u8bb0\u5e10": "/add",
    "\u6536\u5165": "/income",
    "\u7edf\u8ba1": "/stat",
    "\u9884\u7b97 \u8bbe\u7f6e": "/budget set",
    "\u9884\u7b97 \u8f66\u8f86 \u8bbe\u7f6e": "/budget vehicle set",
    "\u9884\u7b97 \u8f66\u7528 \u8bbe\u7f6e": "/budget vehicle set",
    "\u67e5\u8be2": "/query",
    "\u9884\u7b97 \u67e5\u8be2": "/query",
    "\u72b6\u6001": "/query",
    "\u770b\u677f": "/query",
    "\u7ba1\u7406 \u6e05\u7406": "/admin cleanup",
    "\u7ba1\u7406 \u6e05\u7a7a \u786e\u8ba4": "/admin purge CONFIRM",
    "\u7ba1\u7406 \u5065\u5eb7": "/admin ping",
    "\u7ba1\u7406 \u6211\u662f\u8c01": "/admin whoami",
    "\u7ba1\u7406 \u5e2e\u52a9": "/admin help",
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
    "\u6211\u662f\u8c01": "whoami",
}


def extract_text_from_message_content(content: str) -> str:
    try:
        data = json.loads(content)
        return data.get("text", "")
    except Exception:
        return content


def strip_leading_mention(text: str) -> str:
    t = text.replace("\u2005", " ").strip()
    t = re.sub(r"^\s*<at[^>]*>.*?</at>\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^\s*@\S+\s*", "", t)
    return t.strip()


def normalize_alias(text: str) -> str:
    t = text.strip().replace("\u3000", " ")
    for k, v in COMPACT_ALIASES.items():
        if t.startswith(k):
            t = t.replace(k, v, 1)
            break
    for k, v in COMMAND_ALIASES.items():
        if t.startswith(k):
            return t.replace(k, v, 1)
    return t


def parse_stat_args(text: str) -> Tuple[str, Optional[str]]:
    parts = text.split()
    period = "week"
    category = None
    if len(parts) >= 2 and parts[1] in {"week", "month", "quarter", "year"}:
        period = parts[1]
    if len(parts) >= 2 and parts[1] in {"\u5468", "\u6708", "\u5b63", "\u5b63\u5ea6", "\u5e74"}:
        mapping = {
            "\u5468": "week",
            "\u6708": "month",
            "\u5b63": "quarter",
            "\u5b63\u5ea6": "quarter",
            "\u5e74": "year",
        }
        period = mapping[parts[1]]
    if len(parts) >= 3:
        category = parts[2]
        if category in {"\u8f66\u7528"}:
            category = VEHICLE_CATEGORY
    return period, category


def parse_amount_with_unit(token: str) -> Optional[Decimal]:
    t = token.strip().replace(",", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([\u4e07\u5343\u767ewWkKmM]?)", t)
    if not m:
        return None
    num_s, unit = m.group(1), (m.group(2) or "")
    try:
        value = Decimal(num_s)
    except InvalidOperation:
        return None
    multipliers = {
        "": Decimal("1"),
        "\u767e": Decimal("100"),
        "\u5343": Decimal("1000"),
        "k": Decimal("1000"),
        "K": Decimal("1000"),
        "\u4e07": Decimal("10000"),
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


def parse_amount_note(raw: str) -> Tuple[Optional[Decimal], str]:
    parts = raw.strip().split(maxsplit=1)
    if not parts:
        return None, ""
    amount = parse_amount_with_unit(parts[0])
    note = parts[1].strip() if len(parts) > 1 else ""
    return amount, note


def ensure_yuan_unit(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?)\s*([\u4e07\u5343\u767ewWkKmM\u5143\u5757\uffe5\u00a5]?)", text)
    if not m:
        return text
    unit = m.group(2) or ""
    if unit:
        return text
    insert_at = m.end(1)
    return text[:insert_at] + "\u5143" + text[insert_at:]
