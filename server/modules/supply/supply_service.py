"""High-level supply operations used by protocol handlers."""

from __future__ import annotations

from . import draw_history, lucky_draw, reward_pool, supply_catalog


def catalog_blob():
    return supply_catalog.supplement_info_blob()


def free_draw(sid, state: draw_history.SupplyState | None = None):
    """Return prizes or None if box unknown / empty pool / off sale.

    Does not mutate `state`; caller should `state.note_free(sid)` after a successful settle.
    """
    if int(sid) not in supply_catalog.supplement_info():
        return None
    if not lucky_draw.box_on_sale(sid):
        return None
    prizes = lucky_draw.draw(sid, 1)
    if not prizes:
        return None
    return prizes


def paid_draw(sid, currency, multi: bool, *, request_id: str | None = None):
    """Price + prizes for a paid draw.

    Returns ``(price, prizes, request_id, replayed)``. When ``request_id`` hits the ledger,
    returns the original prizes (idempotent replay) without rolling a new RNG result.
    Refuses unknown / off-sale boxes with ``price=0, prizes=[]``.
    """
    rid = request_id or draw_history.new_request_id()
    prior = draw_history.lookup(rid)
    if prior is not None:
        return int(prior["price"]), list(prior["prizes"]), rid, True
    if int(sid) not in supply_catalog.supplement_info() or not lucky_draw.box_on_sale(sid):
        return 0, [], rid, False
    price = lucky_draw.draw_price(sid, currency, multi)
    count = lucky_draw.multi_count(sid) if multi else 1
    prizes = lucky_draw.draw(sid, count)
    if prizes:
        draw_history.remember(rid, sid=sid, currency=currency, multi=multi, price=price, prizes=prizes)
    return price, prizes, rid, False


def warm_cache():
    import modules.supply.cache as supply_cache
    supply_cache.warm()
