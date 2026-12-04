"""Mall goods catalogue."""

from __future__ import annotations

from modules import catalog


def mall_goods(types=0):
    return catalog.mall_goods(types)


def appearance_mall_goods():
    return catalog.appearance_mall_goods()


def mall_good_price(gid, num=1):
    return catalog.mall_good_price(gid, num)


def mall_good_prop(gid):
    return catalog.mall_good_prop(gid)


def hallprop_price(pid):
    return catalog.hallprop_price(pid)


def item_off_sale(pid):
    return catalog.item_off_sale(pid)


def set_listing_source(fn):
    return catalog.set_listing_source(fn)
