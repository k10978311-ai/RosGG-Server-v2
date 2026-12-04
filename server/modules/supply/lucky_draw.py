"""Supply draw RNG and pricing.

Odds policy (development defaults): uniform ``random.choice`` over the extracted
``supplement_props`` pool. Official NetEase weights / pity are NOT extracted — do
not present these rates as original RoS probabilities (see docs/LUCKY_DRAW_RULES.md).
"""

from __future__ import annotations

import random

import modules.supply.cache as supply_cache
from modules import catalog


def box_on_sale(sid) -> bool:
    """True when extract/supplement_info marks the box IS_IN_SALE (missing = treat as on sale)."""
    info = catalog.supplement_info().get(int(sid))
    if info is None:
        return False
    return bool(info.get("IS_IN_SALE", True))


def draw(sid, count, rng=random):
    """Development-default uniform draw from the extracted prize pool."""
    # Supply handler tests replace athlete_requests.draw; look it up on each call.
    import protocol.athlete.requests as athlete_requests
    return athlete_requests.draw(sid, count, rng=rng)


def draw_cached(sid, count, rng=random):
    return supply_cache.draw(sid, count, rng=rng)


def draw_price(sid, currency, multi=False):
    return catalog.draw_price(sid, currency, multi=multi)


def multi_count(sid):
    return catalog.multi_count(sid)
