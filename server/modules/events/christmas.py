"""Local Christmas season.

The client already has the Xmas Lobby 2020 theme, the holiday wardrobe, the
lobby countdown teaser, and the tree / bell notices. ``CHRISTMAS_SEASON=off``
skips all of this. The game clock stays on ``GAME_DATE``.
"""

from __future__ import annotations

import os

XMAS_THEME_ID = 279011  # catalog name: Xmas Lobby 2020
# Owned and listed in Depot. Nothing here replaces the clothes the player has on.
COSMETICS = (
    279011,
    1110306, 1111306, 1112306,  # Xmas Man 2020
    110063, 111027, 112030,     # Christmas Hat, Christmas Outfit, Reindeer Pants
    104011,                     # Merry Christmas parachute
    120398,                     # M4A1 - White Xmas
    292211,                     # Xmas avatar frame
    142048,                     # Portable Bicycle - Xmas Elk
)
# EnableG89Xmas2019 shows panel_countdown_xmas, the lobby teaser.
# EnableChristmas2020 must stay off: with it on, the battle HUD (UIBattlegroundsInGame.createGO)
# builds BattlegroundsChristmas2020Comp, a class build 1227927 does not have. The NameError stops
# the HUD half-built (no countdown, "120 LEFT", stray Gift / Reviving / Wingman panels) and the
# player is never put on the plane. Seen on LDPlayer 2026-12-04.
SWITCHES_ON = ("EnableG89Xmas2019",)
_MARKER = "christmas"
# Loose file on the device: res/ui/images/banner/christmas_board.png
# 1024x512. The client caches a texture by this path.
BANNER_IMAGE = b"ui/images/banner/christmas_board.png"
BANNER_ID = 1


def enabled() -> bool:
    return os.environ.get("CHRISTMAS_SEASON", "on") != "off"


def plan(items, outfit, lobby_set, known):
    """New cosmetic ids, the outfit dict, and whether the lobby theme changed.

    The theme is equipped once. A later choice in Lobby Theme is left alone.
    """
    owned = set()
    for it in items or []:
        if isinstance(it, dict) and "prop_id" in it:
            owned.add(int(it["prop_id"]))
        elif isinstance(it, int):
            owned.add(int(it))
    missing = [pid for pid in COSMETICS if pid in known and pid not in owned]
    outfit = dict(outfit or {})
    changed = False
    if not lobby_set and int(outfit.get("theme") or 0) != XMAS_THEME_ID:
        outfit["theme"] = XMAS_THEME_ID
        changed = True
    return missing, outfit, changed


def catalog_ids():
    from modules.inventory.item_catalog import appearance_type

    return {pid for pid in COSMETICS if appearance_type(pid)}


def apply(state):
    """Add the cosmetics and, once, equip Xmas Lobby 2020. Returns new prop ids."""
    if not enabled() or not isinstance(state, dict):
        return []
    from infrastructure.persistence.accounts import load_accounts, save_account, save_local_state
    import infrastructure.api.account_link as account_link

    marker = load_accounts().get(_MARKER) or {}
    lobby_set = int(marker.get("lobby") or 0) == XMAS_THEME_ID
    missing, outfit, changed = plan(
        state.get("items"), state.get("outfit"), lobby_set, catalog_ids())
    if missing:
        items = list(state.get("items") or [])
        for pid in missing:
            items.append({"prop_id": int(pid), "number": 1})
        state["items"] = items
        save_local_state(add_items=missing)
        if account_link.current():
            if not account_link.dev_grant([(pid, 1) for pid in missing], []):
                print("      [BASEAPP] christmas cosmetics are on this session; the account grant was not stored")
    if changed:
        state["outfit"] = outfit
        save_local_state(outfit=outfit)
        stored = True
        if account_link.current():
            stored = bool(account_link.set_outfit(outfit))
        if stored:
            save_account(_MARKER, {"lobby": XMAS_THEME_ID})
            print(f"      [BASEAPP] christmas lobby theme {XMAS_THEME_ID}")
        else:
            print("      [BASEAPP] christmas lobby theme was not stored on the account")
    if missing:
        print(f"      [BASEAPP] christmas cosmetics {missing}")
    return missing


def advertisements():
    """One lobby banner. Keys are bytes so the Python 2 client can subscript them.

    open_way 9999 is the client's no-op click. 990 and 977 are filtered out of
    the banner strip. openVipLevel is left unset: None skips the vip lookup.
    """
    if not enabled():
        return {}
    ad = {
        b"sortKey": 1,
        b"isIosShow": True,
        b"isNeteaseShow": True,
        b"isOtherShow": True,
        b"isPCShow": True,
        b"isBannerShow": True,
        b"isPopShow": False,
        b"isCenterShow": False,
        b"thumbnail": BANNER_IMAGE,
        b"imgPath": BANNER_IMAGE,
        b"open_way": 9999,
        b"host": b"",
        b"port": 0,
        b"path": b"",
        b"engineVer": 0,
        b"ID": BANNER_ID,
    }
    return {BANNER_ID: ad}


def notice_calls():
    """Lobby teaser, tree notice, and the 2021 bell."""
    if not enabled():
        return b""
    import lobby.runtime as runtime

    calls = b""
    for name in SWITCHES_ON:
        raw = runtime._bw_blob(name.encode()) + b"\x01"
        calls += runtime.athlete_method("onSyncSwitches", raw, quiet=True)
        calls += runtime.athlete_method("onSetSwitches", raw, quiet=True)
    calls += runtime.athlete_method("onSetXmasTreeButtonBright", b"\x01", quiet=True)
    calls += runtime.athlete_method("onUpdateChristmas2021GetNewBellState", b"\x01", quiet=True)
    return calls
