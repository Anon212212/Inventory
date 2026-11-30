from __future__ import annotations

from datetime import datetime, timezone


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def days_since(value: str | None, now: datetime) -> int | None:
    dt = parse_dt(value)
    return None if dt is None else (now - dt).days


def money(amount: float | None, currency: str) -> str:
    if amount is None:
        return "n/a"
    symbol = {"USD": "$", "GBP": "£", "EUR": "€"}.get(currency, currency + " ")
    return f"{symbol}{amount:,.0f}"
