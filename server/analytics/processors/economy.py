"""Economy event counts from the buffer. No ledger writes."""

from analytics.collector import snapshot


def _as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _currency_key(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        return value or None
    if isinstance(value, (int, float)):
        return value
    return None


def settle_count() -> int:
    total = 0
    for row in snapshot():
        try:
            if isinstance(row, dict) and row.get("name") == "economy.settle":
                total += 1
        except Exception:
            continue
    return total


def currency_totals() -> dict:
    """Sum numeric fields.amount on economy.settle events, grouped by fields.currency."""
    totals = {}
    for row in snapshot():
        try:
            if not isinstance(row, dict) or row.get("name") != "economy.settle":
                continue
            fields = row.get("fields")
            if not isinstance(fields, dict):
                continue
            currency = _currency_key(fields.get("currency"))
            amount = _as_number(fields.get("amount"))
            if currency is None or amount is None:
                continue
            totals[currency] = totals.get(currency, 0) + amount
        except Exception:
            continue
    return totals
