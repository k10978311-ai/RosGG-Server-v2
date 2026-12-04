"""Charge diamonds/gold and grant props (linked API or local inventory)."""

from __future__ import annotations

import threading
import uuid
from typing import Any, Callable, Iterable, Optional

from .currency import GP, YUANBAO
from .wallet_service import Wallet

# Local (unlinked) settlements. The same request_id must not charge or grant twice.
_LOCAL_LOCK = threading.Lock()
_LOCAL_REPLAY: dict[str, Optional[list]] = {}
_LOCAL_MAX = 512
# Diamond buys taken from the session wallet while RoS_Server was down. Replayed once it answers,
# with the same request_id, so the ledger catches up without a second charge.
_PENDING_LINK: list[dict] = []


def _account_link():
    """Resolve account_link at call time (tests reload that module between cases)."""
    import infrastructure.api.account_link as account_link
    return account_link


def item_counts(items: Iterable) -> dict[int, int]:
    """{prop id: count} from state items [{"prop_id", "number"?}]; missing number is 1."""
    counts: dict[int, int] = {}
    for it in items or []:
        if isinstance(it, dict):
            pid = int(it["prop_id"])
            n = it.get("number", 1)
            n = 1 if n is None else int(n)
        else:
            pid, n = int(it), 1
        counts[pid] = counts.get(pid, 0) + n
    return {pid: n for pid, n in counts.items() if n > 0}


def _queue_link_replay(request_id: str, diamonds: int, props: list, reason: str) -> None:
    with _LOCAL_LOCK:
        if any(row["request_id"] == request_id for row in _PENDING_LINK):
            return
        _PENDING_LINK.append({
            "request_id": request_id,
            "diamonds": int(diamonds),
            "props": [int(p) for p in props],
            "reason": reason,
        })


def _flush_link_replay(account_link, wallet: Wallet) -> bool:
    """Send queued offline diamond buys. Returns False when the API is still down."""
    with _LOCAL_LOCK:
        pending = list(_PENDING_LINK)
    if not pending:
        return True
    kept: list[dict] = []
    for row in pending:
        result = account_link.purchase(
            row["diamonds"], row["props"], row["reason"], request_id=row["request_id"])
        if not result:
            kept.append(row)
            kept.extend(pending[pending.index(row) + 1:])
            break
        if "_error" in result:
            print(
                f"      [ACC-LINK] {row['reason']}: offline draw not replayed "
                f"({result.get('_error')}, request_id={row['request_id']})"
            )
            continue
        wallet.balances[YUANBAO] = int(result["yuanbao"])
        print(
            f"      [ACC-LINK] {row['reason']}: offline draw replayed "
            f"(request_id={row['request_id']})"
        )
    with _LOCAL_LOCK:
        done = {row["request_id"] for row in pending}
        _PENDING_LINK[:] = kept + [row for row in _PENDING_LINK if row["request_id"] not in done]
    return not kept


def _settle_local(
    wallet: Wallet,
    diamonds: int,
    gold: int,
    props: list,
    *,
    owned: set,
    counts: dict,
    recent_got: Optional[list],
    load_inventory: Optional[Callable[[], dict]],
    save_local: Optional[Callable[..., Any]],
    request_id: Optional[str],
) -> tuple[bool, Optional[list]]:
    saved = (load_inventory() if load_inventory else {}) or {}
    if isinstance(saved, dict) and "yuanbao" in saved:
        wallet.balances[YUANBAO] = int(saved["yuanbao"])
    if request_id:
        with _LOCAL_LOCK:
            cached = _LOCAL_REPLAY.get(str(request_id))
            if cached is not None or str(request_id) in _LOCAL_REPLAY:
                return True, cached
    if wallet.balances.get(YUANBAO, 0) < diamonds or wallet.balances.get(GP, 0) < gold:
        return False, recent_got
    if diamonds:
        wallet.pay(YUANBAO, diamonds)
    if gold:
        wallet.pay(GP, gold)
    owned.update(int(p) for p in props)
    for p in props:
        counts[int(p)] = counts.get(int(p), 0) + 1
    if save_local:
        save_local(yuanbao=wallet.balances.get(YUANBAO, 0), add_items=props)
    if request_id:
        with _LOCAL_LOCK:
            if len(_LOCAL_REPLAY) >= _LOCAL_MAX:
                _LOCAL_REPLAY.pop(next(iter(_LOCAL_REPLAY)))
            _LOCAL_REPLAY[str(request_id)] = list(recent_got) if isinstance(recent_got, list) else recent_got
    return True, recent_got


def settle(
    wallet: Wallet,
    diamonds: int,
    props: list,
    reason: str,
    *,
    gold: int = 0,
    owned: Optional[set] = None,
    counts: Optional[dict] = None,
    recent_got: Optional[list] = None,
    load_inventory: Optional[Callable[[], dict]] = None,
    save_local: Optional[Callable[..., Any]] = None,
    request_id: Optional[str] = None,
) -> tuple[bool, Optional[list]]:
    """Charge and grant. Returns (ok, recent_got_or_None).

    `owned` / `counts` are mutated in place when provided (session caches).
    Pass a stable ``request_id`` so linked RoS_Server purchases replay instead of double-charging.
    """
    diamonds, gold = int(diamonds or 0), int(gold or 0)
    props = [int(p) for p in props]
    owned = owned if owned is not None else set()
    counts = counts if counts is not None else {}

    account_link = _account_link()
    if account_link.current():
        request_id = str(request_id or uuid.uuid4().hex)
        if diamonds and gold:
            print(f"      [ACC-LINK] {reason}: diamonds and coins in one buy are not supported when linked, refused")
            return False, recent_got
        if gold:
            result = account_link.workshop_compound(
                request_id, [], [], [(GP, gold)],
                item_counts([{"prop_id": int(p)} for p in props]).items(),
                reason,
            )
        else:
            if not _flush_link_replay(account_link, wallet):
                if not diamonds:
                    print(f"      [ACC-LINK] {reason}: RoS_Server still down, free grant refused (request_id={request_id})")
                    return False, recent_got
                print(f"      [ACC-LINK] {reason}: RoS_Server still down, drawing from the session balance")
                ok, recent_got = _settle_local(
                    wallet, diamonds, gold, props, owned=owned, counts=counts,
                    recent_got=recent_got, load_inventory=None, save_local=None,
                    request_id=request_id,
                )
                if ok:
                    _queue_link_replay(request_id, diamonds, props, reason)
                return ok, recent_got
            result = account_link.purchase(diamonds, props, reason, request_id=request_id)
        if not result:
            # Only diamond buys continue offline: they are queued and replayed. A free reward has
            # nothing queued, so it is refused and stays claimable.
            if gold or not diamonds:
                print(f"      [ACC-LINK] {reason}: RoS_Server unreachable, refused (request_id={request_id})")
                return False, recent_got
            print(f"      [ACC-LINK] {reason}: RoS_Server unreachable, drawing from the session balance")
            ok, recent_got = _settle_local(
                wallet, diamonds, gold, props, owned=owned, counts=counts,
                recent_got=recent_got, load_inventory=None, save_local=None,
                request_id=request_id,
            )
            if ok:
                _queue_link_replay(request_id, diamonds, props, reason)
            return ok, recent_got
        if "_error" in result:
            print(f"      [ACC-LINK] {reason}: refused by RoS_Server ({result.get('_error')})")
            return False, recent_got
        owned.update(int(p) for p in props)
        for p in props:
            counts[int(p)] = counts.get(int(p), 0) + 1
        if gold:
            for it in result.get("items") or []:
                counts[int(it["prop_id"])] = int(it.get("number") or 0)
            for cid, amount in (result.get("currencies") or {}).items():
                wallet.balances[int(cid)] = int(amount)
        else:
            wallet.balances[YUANBAO] = int(result["yuanbao"])
            if result.get("recent_got") is not None:
                recent_got = [int(x) for x in result["recent_got"]]
        if result.get("replayed"):
            print(f"      [ACC-LINK] {reason}: replayed by RoS_Server (request_id={request_id})")
        return True, recent_got

    return _settle_local(
        wallet, diamonds, gold, props, owned=owned, counts=counts, recent_got=recent_got,
        load_inventory=load_inventory, save_local=save_local, request_id=request_id,
    )
