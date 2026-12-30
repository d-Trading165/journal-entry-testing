"""Working-day calendar for England and Wales, 2025 and 2026."""
from __future__ import annotations

from datetime import date

BANK_HOLIDAYS = {
    date(2025, 1, 1): "New Year's Day",
    date(2025, 4, 18): "Good Friday",
    date(2025, 4, 21): "Easter Monday",
    date(2025, 5, 5): "Early May bank holiday",
    date(2025, 5, 26): "Spring bank holiday",
    date(2025, 8, 25): "Summer bank holiday",
    date(2025, 12, 25): "Christmas Day",
    date(2025, 12, 26): "Boxing Day",
    date(2026, 1, 1): "New Year's Day",
    date(2026, 4, 3): "Good Friday",
    date(2026, 4, 6): "Easter Monday",
    date(2026, 5, 4): "Early May bank holiday",
    date(2026, 5, 25): "Spring bank holiday",
    date(2026, 8, 31): "Summer bank holiday",
    date(2026, 12, 25): "Christmas Day",
    date(2026, 12, 28): "Boxing Day (substitute day)",
}

_WEEKEND = {5: "Saturday", 6: "Sunday"}


def non_working_reason(day: date) -> str:
    """Return why ``day`` is not a working day, or "" if it is one."""
    if day.weekday() in _WEEKEND:
        return _WEEKEND[day.weekday()]
    if day in BANK_HOLIDAYS:
        return "Bank holiday: " + BANK_HOLIDAYS[day]
    return ""


def is_working_day(day: date) -> bool:
    return not non_working_reason(day)
