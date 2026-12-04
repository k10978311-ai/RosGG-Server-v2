"""Prize pools for supply boxes."""

from __future__ import annotations

import modules.supply.cache as supply_cache
from modules import catalog


def prizes(sid):
    return catalog.supplement_prizes(sid)


def prize_pool(sid):
    return supply_cache.prize_pool(sid)
