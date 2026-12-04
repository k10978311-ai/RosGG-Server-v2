"""Count match.stage and match.elimination events already in the buffer."""

from analytics.collector import snapshot


def stage_counts() -> dict:
    counts = {}
    for row in snapshot():
        try:
            if not isinstance(row, dict) or row.get("name") != "match.stage":
                continue
            fields = row.get("fields") or {}
            if not isinstance(fields, dict):
                continue
            stage = fields.get("stage")
            if stage:
                counts[stage] = counts.get(stage, 0) + 1
        except Exception:
            continue
    return counts


def elimination_count() -> int:
    total = 0
    for row in snapshot():
        try:
            if isinstance(row, dict) and row.get("name") == "match.elimination":
                total += 1
        except Exception:
            continue
    return total
