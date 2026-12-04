"""iPay Top-up method sets."""

from __future__ import annotations

PAY_METHODS = frozenset({
    "checkPurchaseLimitAndTime",
    "requestRealNameAuthenCheckBeforeRequsetingPayGoods",
    "queryPayExtDayFirstFlags",
    "querySumCash",
    "queryAvailblePayRebateAwards",
    "queryAvailbleMonthPayRebateAwards",
    "getPayRebateAward",
    "getMonthPayRebateAward",
    "getFirstPayedAwards",
    "getNewFirstPayedAwards",
    "getNewFirstPayedAccumulateAwards",
})

__all__ = ["PAY_METHODS"]
