"""Depot > Workshop (vehicle skin chains).

Data is read from the client by client/frida/payloads/cultivate_rule_fields.py
into server/extract/appearance_cultivate.json.
"""

import json
import os

from core.paths import EXTRACT_DIR

_EXTRACT = os.fspath(EXTRACT_DIR)

GP = 1        # const.MallCurrencyType.GP (coins; Workshop costs use currency 1)

CULTIVATE_USE_APPEARANCE = 0    # const.CultivateCompoundWay.USE_APPEARANCE (the only way served)

# Failure tips sent in onAppearanceCultivateCompoundFailed. The client's own string keys for
# these cases are not in any extract, so these are plain-English texts (the client shows them).
CULTIVATE_TIPS = {
    "unknown": "This upgrade is not available.",
    "compound_type": "This upgrade method is not supported.",
    "not_craftable": "This skin cannot be crafted in the Workshop.",
    "completed": "You already own this upgrade.",
    "preceding": "Complete the previous level first.",
    "unlock": "Upgrade requirements not met.",
    "props": "Not enough materials.",
    "currency": "Not enough coins.",
    "busy": "An upgrade is already in progress.",
    "server": "Upgrade failed. Please try again later.",
}

_cultivate = None


def _cultivate_table():
    """{cultivateID: {"name", "rules": [...]}} with int keys (cached)."""
    global _cultivate
    if _cultivate is None:
        with open(os.path.join(_EXTRACT, "appearance_cultivate.json"), encoding="utf-8") as f:
            raw = json.load(f)
        _cultivate = {int(k): v for k, v in raw.get("chains", {}).items()}
    return _cultivate


def cultivate_chain(cultivate_id):
    return _cultivate_table().get(int(cultivate_id))


def _cultivate_fail(key, currency_type=0, price=0):
    return {"ok": False, "reason": key, "tips": CULTIVATE_TIPS[key],
            "currency_type": int(currency_type), "price": int(price)}


def plan_cultivate_compound(cultivate_id, rule_id, compound_type, counts, gold):
    """Server-side check of Athlete.appearanceCultivateCompound, in the client's order:
    chain and rule exist -> compound way -> rule not yet completed (target owned) -> every
    earlier rule of the chain completed -> unlock conditions -> prop consumptions -> currency.
    counts: {prop_id: owned count}; gold: currency 1 balance.

    Returns {"ok": True, "target", "require", "consume", "consume_currency", "add"} where
    require/consume/add are [(prop_id, num)] and consume_currency [(currency_id, amount)], or
    {"ok": False, "reason", "tips", "currency_type", "price"}.

    Limits: only compoundType 0 (USE_APPEARANCE) is served; SECOND_CONSUMPTION is not used.
    A rule with no consumption and no unlock condition (every chain's Lv.1 base skin) is
    refused: the base skin comes from supply boxes or the store, never free from the Workshop.
    Only currency 1 (coins) is known as a Workshop cost; another currency id is checked
    against 0 and so refused."""
    have = lambda pid: int(counts.get(int(pid), 0) or 0)
    chain = cultivate_chain(cultivate_id)
    if not chain:
        return _cultivate_fail("unknown")
    rules = chain["rules"]
    idx = next((i for i, r in enumerate(rules) if int(r["rule_id"]) == int(rule_id)), None)
    if idx is None:
        return _cultivate_fail("unknown")
    if int(compound_type) != CULTIVATE_USE_APPEARANCE:
        return _cultivate_fail("compound_type")
    rule = rules[idx]
    if not rule["consume"] and not rule["unlock"]:
        return _cultivate_fail("not_craftable")
    target = int(rule["target"])
    if have(target) > 0:                                       # isDtsAppearanceCultivateRuleCompletedServer
        return _cultivate_fail("completed")
    require = []
    for earlier in rules[:idx]:                                # checkIfPrecedingRuleCompletedServer
        if have(earlier["target"]) <= 0:
            return _cultivate_fail("preceding")
        require.append((int(earlier["target"]), 1))
    for cond in rule["unlock"]:                                # UNLOCK_CONDITION_LIST
        if have(cond["appearance_id"]) < int(cond["num"]):
            return _cultivate_fail("unlock")
        require.append((int(cond["appearance_id"]), int(cond["num"])))
    consume, consume_currency = [], []
    for c in rule["consume"]:
        if "prop_id" in c:
            consume.append((int(c["prop_id"]), int(c["num"])))
        else:
            consume_currency.append((int(c["currency_id"]), int(c["num"])))
    need = {}
    for pid, n in consume:                                     # checkIfMeetAppearanceCultivateRuleConsumptions
        need[pid] = need.get(pid, 0) + n
    for pid, n in need.items():
        if have(pid) < n:
            return _cultivate_fail("props")
    for cid, amount in consume_currency:
        balance = int(gold) if cid == GP else 0
        if balance < amount:
            return _cultivate_fail("currency", cid, amount)
    # Each condition is "own at least N": one prop named by two conditions (an earlier level
    # and an unlock count) needs the larger N, not the sum. RoS_Server sums repeated ids.
    most = {}
    for pid, n in require:
        most[pid] = max(most.get(pid, 0), n)
    require = sorted(most.items())
    return {"ok": True, "target": target, "require": require, "consume": consume,
            "consume_currency": consume_currency, "add": [(target, 1)]}


__all__ = [
    "CULTIVATE_USE_APPEARANCE",
    "CULTIVATE_TIPS",
    "cultivate_chain",
    "plan_cultivate_compound",
]
