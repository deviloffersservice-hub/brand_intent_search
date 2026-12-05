"""Date parsing and the freshness window."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime


def parse_date(value) -> date | None:
    """ISO strings, RFC 822 strings (RSS) and epoch milliseconds/seconds -> date (UTC); None if unknown."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 10_000_000_000 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).date() if parsed.tzinfo else parsed.date()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text).astimezone(timezone.utc).date()
    except (TypeError, ValueError, IndexError):
        pass
    try:  # "2026-03-02 22:02:20 UTC" and similar: the leading ISO date is enough
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def cutoff_for(today: date, max_age_days: int) -> date:
    return today - timedelta(days=max_age_days)


def is_fresh(day: date | None, cutoff: date, today: date) -> bool:
    """Dated on/after the cutoff (and not in the future by more than a day). Undated is never fresh."""
    return day is not None and cutoff <= day <= today + timedelta(days=1)
