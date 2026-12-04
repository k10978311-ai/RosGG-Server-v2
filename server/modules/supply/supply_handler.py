"""Athlete supply method names handled by the supply protocol layer."""

from __future__ import annotations

QUERY_METHODS = frozenset({
    "queryAvailableSupplement",
})

FREE_DRAW_METHODS = frozenset({
    "requestFreeLottery",
})

PAID_DRAW_METHODS = frozenset({
    "requestBuySupplement",
    "requestBuyMultiSupplement",
})

SUPPLY_METHODS = QUERY_METHODS | FREE_DRAW_METHODS | PAID_DRAW_METHODS
