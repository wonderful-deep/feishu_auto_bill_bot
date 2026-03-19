from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from app.config import get_settings


def now_local() -> datetime:
    settings = get_settings()
    return datetime.now(ZoneInfo(settings.timezone))


def week_start_for(dt: datetime) -> date:
    d = dt.date()
    return d - timedelta(days=d.weekday())


def period_bounds(period: str, ref: Optional[datetime] = None) -> Tuple[datetime, datetime]:
    ref = ref or now_local()
    tz = ref.tzinfo
    if period == "week":
        start_date = week_start_for(ref)
        start = datetime.combine(start_date, datetime.min.time(), tzinfo=tz)
        end = start + timedelta(days=7)
        return start, end
    if period == "month":
        start = datetime(ref.year, ref.month, 1, tzinfo=tz)
        if ref.month == 12:
            end = datetime(ref.year + 1, 1, 1, tzinfo=tz)
        else:
            end = datetime(ref.year, ref.month + 1, 1, tzinfo=tz)
        return start, end
    if period == "quarter":
        q = ((ref.month - 1) // 3) * 3 + 1
        start = datetime(ref.year, q, 1, tzinfo=tz)
        if q == 10:
            end = datetime(ref.year + 1, 1, 1, tzinfo=tz)
        else:
            end = datetime(ref.year, q + 3, 1, tzinfo=tz)
        return start, end
    if period == "year":
        start = datetime(ref.year, 1, 1, tzinfo=tz)
        end = datetime(ref.year + 1, 1, 1, tzinfo=tz)
        return start, end
    raise ValueError(f"Unsupported period: {period}")
