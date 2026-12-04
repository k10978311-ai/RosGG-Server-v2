"""Stage list from collected match.stage events."""

from analytics.processors.gameplay import elimination_count, stage_counts


def summarize() -> dict:
    counts = stage_counts()
    return {
        "stages": counts,
        "transitions": sum(counts.values()),
        "eliminations": elimination_count(),
    }
