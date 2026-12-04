"""Supply box tables, prize pools, and per-session free-draw bookkeeping."""
import json
import os
import random
import sys

from protocol.codecs.athlete import game_now

from .constants import YUANBAO
from ._paths import _EXTRACT

_supp_info = None
_supp_props = None


def supplement_info():
    """{supplementID: {CURRENCY_ID, BUY_TIMES_PRICE, KIND, ...}} the client's supply UIs read."""
    global _supp_info
    if _supp_info is None:
        with open(os.path.join(_EXTRACT, "supplement_info.json"), encoding="utf-8") as f:
            _supp_info = {int(k): v for k, v in json.load(f).items()}
        # The draw result screens read the price of the next draw; prices do not rise here.
        for v in _supp_info.values():
            v.setdefault("NEXT_BUY_TIMES_PRICE", v.get("BUY_TIMES_PRICE"))
    return _supp_info


def _env_on(name):
    return os.environ.get(name, "").strip().lower() in ("1", "on", "yes", "true")


def supplement_info_client():
    """Pickled catalogue for onQueryAvailableSupplement (may differ from supplement_info())."""
    info = supplement_info()
    if os.environ.get("SUPPLY_HIDE_OFF_SALE", "on").strip().lower() not in ("0", "off", "no", "false"):
        # Boxes neither on sale nor archived as previous boxes (Looks 101-105 "Aurora" etc., 39
        # retired Firearms boxes, Supreme 9724 "Insect Warrior" / 9754 "Alchemist" duplicates) are
        # not offered by a live server. Sent anyway, the Looks tab listed Aurora next to this
        # week's box (Helios poster), and the Supreme page bound its poster slot and View button
        # to 9724 instead of the current box 9782 "The Dead" (the monthly page picks 9782 by date
        # from the client's own data, so it does not need the off-sale duplicates).
        info = {sid: v for sid, v in info.items() if v.get("IS_IN_SALE") or v.get("IS_PREVIOUS_BOX")}
    if not _env_on("SUPPLY_CLEAR_WEEKLY_FLAGS"):
        return info
    # IS_THIS_WEEK on KIND 7 monthly boxes (9778/9779) makes the Supply UI prefer Supreme/Helios
    # art even when the Looks tab is selected on first open.
    return {sid: {**v, "IS_THIS_WEEK": False} for sid, v in info.items()}


def current_looks_supply_id():
    """Open Looks (KIND 3) box: in sale, not archived as IS_PREVIOUS_BOX only when possible."""
    cands = [(v.get("SORT_KEY", 0), sid) for sid, v in supplement_info().items()
             if v.get("KIND") == 3 and v.get("IS_IN_SALE") and not v.get("IS_PREVIOUS_BOX")]
    return min(cands)[1] if cands else 0


def supply_ticket_currencies():
    """Sorted non-diamond currency ids any supply box accepts (the ticket currencies)."""
    ids = set()
    for v in supplement_info().values():
        c = v.get("CURRENCY_ID")
        for cid in (c if isinstance(c, list) else [c]):
            if isinstance(cid, int) and cid != YUANBAO:
                ids.add(cid)
    return sorted(ids)


def box_currencies(sid):
    """Currency ids box `sid` accepts (CURRENCY_ID: int or list); [] for an unknown box."""
    info = supplement_info().get(int(sid))
    if info is None:
        return []
    c = info.get("CURRENCY_ID")
    return [cid for cid in (c if isinstance(c, list) else [c]) if isinstance(cid, int)]


def this_week_supply_id():
    """Box id the weekly Supply push (UIMgr.gotoThisWeekSupplyPackage) is stored as shown for.

    Athlete.def declares setHasAlreadyShowSupplyID with no arguments, so the server picks the
    id. Rule: the boxes flagged IS_THIS_WEEK in extract/supplement_info.json (the client's own
    supplement data; today 9778 and 9779, both KIND 7 with the same SORT_KEY 45, ONLINE_TIME
    and OFFLINE_TIME), on sale first, lowest id first; 0 when no box is flagged. Nothing in the
    repo shows which of two flagged boxes the client compares hasAlreadyShowSupplyID with, so
    the lowest id is a deterministic choice that needs device confirmation."""
    flagged = [(not v.get("IS_IN_SALE"), sid) for sid, v in supplement_info().items() if v.get("IS_THIS_WEEK")]
    return min(flagged)[1] if flagged else 0


def supplement_prizes(sid):
    """Prop ids a supply box can award (client's getAllPossiblePropID)."""
    global _supp_props
    if _supp_props is None:
        with open(os.path.join(_EXTRACT, "supplement_props.json"), encoding="utf-8") as f:
            _supp_props = {int(k): v for k, v in json.load(f)["props"].items()}
    return _supp_props.get(int(sid), [])


def draw(sid, count, rng=random):
    """`count` prize prop ids from box `sid` (uniform; the real odds are server-side only)."""
    pool = supplement_prizes(sid)
    return [rng.choice(pool) for _ in range(count)] if pool else []


def _now():
    """Game clock.

    ``note_free`` used to call ``game_now`` in ``athlete_requests``, so a test that
    replaces ``athlete_requests.game_now`` still changes the timestamp stored here.
    """
    mod = sys.modules.get("protocol.athlete.requests")
    fn = getattr(mod, "game_now", None) if mod is not None else None
    if callable(fn):
        return fn()
    return game_now()


class SupplyState:
    """Per-session free-draw bookkeeping: {sid: last free draw ts}, {sid: free draws used}."""

    def __init__(self):
        self.free_ts = {}
        self.free_times = {}

    def note_free(self, sid):
        self.free_ts[sid] = int(_now())
        self.free_times[sid] = self.free_times.get(sid, 0) + 1


def draw_price(sid, currency, multi=False):
    """Price of one draw (or a multi draw) of box `sid` paid in `currency`, from the box info
    (CURRENCY_ID is an int for one-currency boxes, a list for two-currency boxes)."""
    info = supplement_info().get(int(sid), {})
    ids = info.get("CURRENCY_ID")
    prices = info.get("BUY_MULTIPLE_TIMES_PRICE" if multi else "BUY_TIMES_PRICE")
    if not isinstance(ids, list):
        ids, prices = [ids], [prices]
    for cid, price in zip(ids, prices if isinstance(prices, list) else [prices]):
        if cid == currency:
            return int(price or 0)
    return 0


def multi_count(sid):
    """Draws in one multi draw (the client's CONTINUE_LOTTERY_TIMES is 10 for every multi box)."""
    return 10
