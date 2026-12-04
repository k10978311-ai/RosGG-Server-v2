"""Copy the in-memory buffer. Callers decide whether to write a file."""

import json

from analytics.collector import snapshot


def export_events() -> list:
    return snapshot()


def export_json() -> str:
    """JSON text of the current snapshot. Does not write a file."""
    try:
        rows = snapshot()
    except Exception:
        return "[]"
    safe = []
    for row in rows:
        try:
            json.dumps(row, ensure_ascii=True)
        except (TypeError, ValueError):
            continue
        safe.append(row)
    try:
        return json.dumps(safe, ensure_ascii=True)
    except (TypeError, ValueError):
        return "[]"
