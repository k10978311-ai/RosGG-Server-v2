"""Per-session wallet and diamond credit (linked API or local save)."""

from __future__ import annotations

import os
from typing import Any, Callable, Optional

from .currency import GP, YUANBAO


def _account_link():
    import infrastructure.api.account_link as account_link
    return account_link


class Wallet:
    """Per-session currency balances {currency id: amount}."""

    def __init__(self, balances):
        self.balances = dict(balances)

    def pay(self, currency, price):
        """Deduct `price`; False (and nothing deducted) if the balance is too low."""
        have = self.balances.get(currency, 0)
        if price > have:
            return False
        self.balances[currency] = have - price
        return True

    def get(self, currency, default=0):
        return self.balances.get(currency, default)


def seed_currency_spec() -> str:
    from core.config import seed_currency_spec as spec

    return spec()


def seed_ticket_count() -> int:
    from core.config import seed_ticket_count as count

    return count()


def seed_currencies():
    """ATHLETE_SEED_CURRENCY ("1:10000") -> [(currency id, amount)].

    Unset uses gold only. A diamond amount is applied only when the operator sets it.
    """
    out = []
    for part in seed_currency_spec().split(","):
        if ":" in part:
            cid, n = part.split(":", 1)
            out.append((int(cid), int(n)))
    return out


def login_yuanbao(login_state: Optional[dict]) -> int:
    if login_state is not None:
        return int(login_state.get("yuanbao", 0))
    return int(os.environ.get("ATHLETE_FREE_YUANBAO", "0")) + int(os.environ.get("ATHLETE_PAY_YUANBAO", "0"))


def login_gold(login_state: Optional[dict]) -> int:
    cur = (login_state or {}).get("currencies") or {}
    if str(GP) in cur or GP in cur:
        return int(cur.get(str(GP), cur.get(GP)) or 0)
    return dict(seed_currencies()).get(GP, 0)


def credit_yuanbao(
    wallet: Wallet,
    amount: int,
    reference: str,
    reason: str,
    *,
    login_state: Optional[dict],
    save_local: Callable[..., Any],
) -> tuple[bool, Optional[dict]]:
    """Add diamonds locally or on RoS_Server.

    Returns (ok, updated_login_state). When linked and the API refuses, ok is False.
    """
    amount = int(amount)
    account_link = _account_link()
    if account_link.current():
        result = account_link.topup(amount, reference, reason)
        if not result:
            print(f"      [ACC-LINK] topup {reference}: RoS_Server unreachable")
            return False, login_state
        if "_error" in result:
            print(f"      [ACC-LINK] topup {reference}: refused ({result.get('_error')})")
            return False, login_state
        balance = int(result["yuanbao"])
        wallet.balances[YUANBAO] = balance
        if login_state is not None:
            login_state = dict(login_state)
            login_state["yuanbao"] = balance
        return True, login_state
    wallet.balances[YUANBAO] = wallet.balances.get(YUANBAO, 0) + amount
    save_local(yuanbao=wallet.balances[YUANBAO])
    return True, login_state
