"""Performance samples already recorded by the caller."""

from analytics.collector import snapshot
from analytics.stats import percentile


def _as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _named(name: str) -> list:
    rows = []
    for row in snapshot():
        try:
            if isinstance(row, dict) and row.get("name") == name:
                rows.append(row)
        except Exception:
            continue
    return rows


def tick_samples() -> list:
    return _named("server.tick")


def handler_samples() -> list:
    return _named("server.handler")


def summarize_samples(rows, value_key="ms") -> dict:
    """count, min, p50, p95, p99, max of numeric fields[value_key]."""
    empty = {"count": 0, "min": None, "p50": None, "p95": None, "p99": None, "max": None}
    values = []
    try:
        sequence = list(rows)
    except TypeError:
        return dict(empty)
    for row in sequence:
        try:
            if not isinstance(row, dict):
                continue
            fields = row.get("fields")
            if not isinstance(fields, dict):
                continue
            value = _as_number(fields.get(value_key))
            if value is not None:
                values.append(value)
        except Exception:
            continue
    if not values:
        return dict(empty)
    try:
        values.sort()
    except TypeError:
        return dict(empty)
    return {
        "count": len(values),
        "min": values[0],
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
        "max": values[-1],
    }
