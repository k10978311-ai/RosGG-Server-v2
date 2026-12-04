"""Performance report from in-memory tick and handler samples."""

from analytics.processors.performance import handler_samples, summarize_samples, tick_samples


def summarize() -> dict:
    return {
        "tick": summarize_samples(tick_samples()),
        "handler": summarize_samples(handler_samples()),
    }
