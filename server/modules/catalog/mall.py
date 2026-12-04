"""Mall goods and hall-prop prices, with optional operator listings."""
import json
import os

from .constants import GP, YUANBAO
from ._paths import _EXTRACT

# Operator store listings (RoS_Server /api/v1/gateway/store/listings, today lobby themes):
# [{"item_id", "goods_id", "on_sale", "currency": "diamond"|"coin", "price"}]. ros_server sets
# the source to account_link.store_listings; no source or no rows = the client's own table.
_LISTING_CURRENCY = {"diamond": YUANBAO, "coin": GP}
_listing_source = None
_prices = None
_mall = None


def set_listing_source(fn):
    global _listing_source
    _listing_source = fn


def _listings():
    """({goods_id: listing}, {item_id: listing}); empty when RoS_Server has none or is down."""
    try:
        rows = (_listing_source() if _listing_source else None) or []
    except Exception as e:      # a broken source must never break the store
        print(f"      [STORE] listings unavailable ({e}); using client prices")
        rows = []
    by_good, by_item = {}, {}
    for r in rows:
        if r.get("currency") not in _LISTING_CURRENCY:
            continue
        if r.get("goods_id") is not None:
            by_good[int(r["goods_id"])] = r
        if r.get("item_id") is not None:
            by_item[int(r["item_id"])] = r
    return by_good, by_item


def _listed(goods):
    """Copy of a goods dict with the operator listings applied: off-sale goods removed,
    overridden goods at their operator currency and price (DISCOUNT 100)."""
    by_good = _listings()[0]
    if not by_good:
        return dict(goods)
    out = {}
    for gid, g in goods.items():
        r = by_good.get(int(gid))
        if r is None:
            out[gid] = g
        elif r.get("on_sale"):
            out[gid] = {**g, "CURRENCY_ID": _LISTING_CURRENCY[r["currency"]], "PRICE": int(r["price"]), "DISCOUNT": 100}
    return out


def item_off_sale(pid):
    """True when an operator took hall prop `pid` off sale."""
    r = _listings()[1].get(int(pid))
    return r is not None and not r.get("on_sale")


def hallprop_price(pid):
    """(currency id, price) to buy hall prop `pid` (client mall_utils), or None if not for sale."""
    global _prices
    r = _listings()[1].get(int(pid))
    if r is not None:
        return (_LISTING_CURRENCY[r["currency"]], int(r["price"])) if r.get("on_sale") else None
    if _prices is None:
        with open(os.path.join(_EXTRACT, "hallprop_prices.json"), encoding="utf-8") as f:
            _prices = {int(k): tuple(v) for k, v in json.load(f)["prices"].items()}
    return _prices.get(int(pid))


def _mall_table():
    """extract/mall_goods.json: the client's own mall_utils tables (createMallGoodsInfo of the
    available goods, per-location id lists, mall good -> hall prop id)."""
    global _mall
    if _mall is None:
        with open(os.path.join(_EXTRACT, "mall_goods.json"), encoding="utf-8") as f:
            raw = json.load(f)
        _mall = {"info": {int(k): v for k, v in raw["info"].items()},
                 "appearance": {int(k): v for k, v in raw["appearance_info"].items()},
                 "by_type": {int(k): set(v) for k, v in raw["ids_by_type"].items()},
                 "props": {int(k): int(v) for k, v in raw["props"].items()}}
    return _mall


def mall_goods(types=0):
    """onQueryAvailableMallGoods* dict {mallGoodID: {NAME, CURRENCY_ID, PRICE, DISCOUNT, BUY_TIMES}}
    for a GoodsLocationType bit mask (0 = ALL; bits without a display field also get all)."""
    t = _mall_table()
    if not types:
        return _listed(t["info"])
    ids, known = set(), False
    for bit, members in t["by_type"].items():
        if types & bit:
            ids |= members
            known = True
    if not known:
        return _listed(t["info"])
    return _listed({k: v for k, v in t["info"].items() if k in ids})


def appearance_mall_goods():
    return _listed(_mall_table()["appearance"])


def mall_good_price(gid, num=1):
    """(currency id, total price after the good's DISCOUNT %) or None if not for sale.
    An operator listing replaces the client's price, or makes the good unbuyable."""
    t = _mall_table()
    g = t["info"].get(int(gid)) or t["appearance"].get(int(gid))
    if not g:
        return None
    g = _listed({int(gid): g}).get(int(gid))
    if not g:
        return None
    return int(g["CURRENCY_ID"]), int(g["PRICE"]) * int(g.get("DISCOUNT", 100)) // 100 * max(int(num), 1)


def mall_good_prop(gid):
    """Hall prop the mall good gives (None for suit goods)."""
    return _mall_table()["props"].get(int(gid))
