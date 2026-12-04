"""Re-export supply method sets for Athlete dispatch."""

from __future__ import annotations

from protocol.athlete.handlers.supply import (
    FREE_DRAW_METHODS,
    PAID_DRAW_METHODS,
    QUERY_METHODS,
    SUPPLY_METHODS,
)

__all__ = ["QUERY_METHODS", "FREE_DRAW_METHODS", "PAID_DRAW_METHODS", "SUPPLY_METHODS"]
