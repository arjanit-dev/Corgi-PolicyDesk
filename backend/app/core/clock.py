"""Single source of "now" so tests and the seed script can control time.

System events are recorded as UTC timestamps. Insurance coverage uses calendar dates.
"""

from __future__ import annotations

from datetime import date, datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today_utc() -> date:
    return utcnow().date()
