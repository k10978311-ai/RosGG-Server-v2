"""Athlete mall / shop method routing helpers."""

from __future__ import annotations

MALL_QUERY = frozenset({
    "queryAvailableMallGoodsByType",
    "queryAvailableMallGoods",
    "queryAvailableMallGoodsForAppearanceMall",
})

MALL_BUY = frozenset({
    "buyMallGood",
    "buyMallGoodInAppearanceMall",
    "buyMultipleMallGood",
})

MALL_METHODS = MALL_QUERY | MALL_BUY

__all__ = ["MALL_QUERY", "MALL_BUY", "MALL_METHODS"]
