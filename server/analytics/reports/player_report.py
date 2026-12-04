"""Player report is the subset of events the caller stored. No account dump."""

from analytics.collector import snapshot


def event_names() -> list:
    names = []
    for row in snapshot():
        try:
            if isinstance(row, dict):
                names.append(row.get("name"))
        except Exception:
            continue
    return names


def summarize() -> dict:
    """Count events whose name starts with player., keyed by that name."""
    counts = {}
    for row in snapshot():
        try:
            if not isinstance(row, dict):
                continue
            name = row.get("name")
            if isinstance(name, str) and name.startswith("player."):
                counts[name] = counts.get(name, 0) + 1
        except Exception:
            continue
    return counts
