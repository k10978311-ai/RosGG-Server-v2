"""Supply box catalogue (client supplement tables)."""

from __future__ import annotations

import modules.supply.cache as supply_cache
from modules import catalog


def supplement_info():
    return catalog.supplement_info()


def supplement_info_client():
    return catalog.supplement_info_client()


def supplement_info_blob():
    return supply_cache.supplement_info_blob()


def this_week_supply_id():
    return catalog.this_week_supply_id()


def current_looks_supply_id():
    return catalog.current_looks_supply_id()


def supply_ticket_currencies():
    return catalog.supply_ticket_currencies()


def box_currencies(sid):
    return catalog.box_currencies(sid)
