"""Economy report from in-memory events."""

from analytics.processors.economy import currency_totals, settle_count


def summarize() -> dict:
    return {
        "settle_events": settle_count(),
        "currency_totals": currency_totals(),
    }
