"""Check stored event fields. Does not print field values."""

from analytics.collector import snapshot
from analytics.schemas import FORBIDDEN

_SCALARS = (str, int, float, bool)


def _scalar(value) -> bool:
    return value is None or isinstance(value, _SCALARS)


def audit() -> dict:
    """Return ok plus problems for forbidden names or non-scalar stored fields."""
    problems = []
    try:
        rows = snapshot()
    except Exception:
        return {"ok": False, "problems": [{"problem": "snapshot_failed"}]}
    for index, row in enumerate(rows):
        try:
            if not isinstance(row, dict):
                problems.append({"index": index, "problem": "row_not_mapping"})
                continue
            fields = row.get("fields")
            if fields is None:
                continue
            if not isinstance(fields, dict):
                problems.append({"index": index, "problem": "fields_not_mapping"})
                continue
            for name, value in fields.items():
                raw = str(name)
                if raw.lower() in FORBIDDEN:
                    problems.append({
                        "index": index,
                        "field": raw[:64],
                        "problem": "forbidden",
                    })
                if not _scalar(value):
                    problems.append({
                        "index": index,
                        "field": raw[:64],
                        "problem": "non_scalar",
                    })
        except Exception:
            problems.append({"index": index, "problem": "unreadable"})
    return {"ok": not problems, "problems": problems}
