"""Network samples recorded by the caller, not by the socket loop."""

from analytics.collector import snapshot


def _as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _rows():
    try:
        return snapshot()
    except Exception:
        return []


def network_count() -> int:
    total = 0
    for row in _rows():
        try:
            if isinstance(row, dict) and str(row.get("name", "")).startswith("network."):
                total += 1
        except Exception:
            continue
    return total


def byte_totals() -> dict:
    """Sum numeric fields.nbytes for server.handler and network.* events, by event name."""
    totals = {}
    for row in _rows():
        try:
            if not isinstance(row, dict):
                continue
            name = row.get("name")
            if name != "server.handler" and not (isinstance(name, str) and name.startswith("network.")):
                continue
            fields = row.get("fields")
            if not isinstance(fields, dict):
                continue
            nbytes = _as_number(fields.get("nbytes"))
            if nbytes is None:
                continue
            totals[name] = totals.get(name, 0) + nbytes
        except Exception:
            continue
    return totals
