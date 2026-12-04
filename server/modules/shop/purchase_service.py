"""Resolve mall buy (goods id + count) -> diamonds/gold + props."""

from __future__ import annotations

from modules.economy.currency import GP, YUANBAO

from . import discounts, purchase_limits, shop_catalog


def plan_buy(good, num=1):
    """Return dict with ok, diamonds, gold, props, currency, amount — or ok False."""
    num = int(num)
    if not purchase_limits.within_limit(good, num):
        return {"ok": False, "reason": "limit"}
    price = shop_catalog.mall_good_price(good, num)
    prop = shop_catalog.mall_good_prop(good)
    if price is None or prop is None:
        return {"ok": False, "reason": "unknown"}
    cur, amount = int(price[0]), discounts.apply_discount(int(price[1]), good)
    if cur not in (YUANBAO, GP):
        return {"ok": False, "reason": "currency", "currency": cur, "amount": amount}
    diamonds = amount if cur == YUANBAO else 0
    gold = amount if cur == GP else 0
    props = [int(prop)] * num
    return {
        "ok": True,
        "currency": cur,
        "amount": amount,
        "diamonds": diamonds,
        "gold": gold,
        "props": props,
    }


def plan_multi(goods, nums):
    """Plan buyMultipleMallGood. Returns ok, diamonds, gold, props, bad."""
    nums = list(nums) + [1] * (len(goods) - len(nums))
    total = gold = 0
    props, bad = [], []
    for good, num in zip(goods, nums):
        plan = plan_buy(good, num)
        if not plan.get("ok"):
            bad.append(good)
            continue
        total += plan["diamonds"]
        gold += plan["gold"]
        props += plan["props"]
    if bad or not props:
        return {"ok": False, "bad": bad, "diamonds": total, "gold": gold, "props": props}
    return {"ok": True, "bad": bad, "diamonds": total, "gold": gold, "props": props}
