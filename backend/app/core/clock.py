"""Single source of "now" so tests and the seed script can control time.

System events are recorded as UTC timestamps. Insurance coverage uses calendar dates.
"""

from __future__ import annotations

from datetime import UTC, date, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def today_utc() -> date:
    return utcnow().date()
