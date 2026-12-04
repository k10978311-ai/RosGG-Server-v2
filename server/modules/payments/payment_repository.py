"""Top-up pack table from extract/pay_goods.json."""

from __future__ import annotations

import json
import os

from core.paths import EXTRACT_DIR

_EXTRACT = os.fspath(EXTRACT_DIR)
_PACKS = None
_SDK_PRODUCTS = None  # built once from the cached pay table


def packs() -> dict:
    global _PACKS
    if _PACKS is None:
        with open(os.path.join(_EXTRACT, "pay_goods.json"), encoding="utf-8") as f:
            _PACKS = json.load(f)
    return _PACKS


def grant(goods_id):
    """(base diamonds, bonus diamonds) for a pack id, or None for an unknown id."""
    p = packs().get(goods_id)
    if not p:
        return None
    return int(p.get("AMOUNT") or 0), int(p.get("NORMAL_PRESENT") or 0)


def _sdk_row(goods_id, row):
    money = row.get("ORDER_MONEY")
    price = f"{float(money):.2f}" if isinstance(money, (int, float)) else str(money or "0")
    return {
        "id": goods_id,
        "goods_id": goods_id,
        "name": row.get("NAME") or goods_id,
        "price": price,
        "currency": row.get("CURRENCY") or "USD",
    }


def sdk_products():
    """UniSDK store rows for the common USD packs. Same pay_goods.json the Top-up grant uses.

    Channel-specific rows (Axes, and the null-channel market gifts) stay out: the client
    billing request is the common Google Play list. Price text matches the table, so the
    HTTP store and a completed purchase describe the same pack.
    """
    global _SDK_PRODUCTS
    table = packs()
    if _SDK_PRODUCTS is not None and _SDK_PRODUCTS[0] is table:
        return _SDK_PRODUCTS[1]
    products = [
        _sdk_row(goods_id, row)
        for goods_id, row in table.items()
        if row.get("CHANNEL") == "COMMON" and row.get("CURRENCY") == "USD"
    ]
    products.sort(key=lambda item: (float(item["price"]), item["id"]))
    _SDK_PRODUCTS = (table, products)
    return products
