"""saved_accounts.json helpers used by the gateway.

``PATH`` is the default accounts file. ``ros_server`` sets it and also keeps
``ACCOUNTS_FILE``, which tests assign after import. Load and save take an
optional path and otherwise read ``ros_server.ACCOUNTS_FILE`` on each call when
that module is already loaded (no import cycle). ``PATH`` is the fallback when
``ros_server`` is not loaded.

``local_state`` and ``save_local_state`` call the names currently bound on
``ros_server`` for ``load_accounts``, ``save_account`` and ``_inventory_key``
when a test or tool has replaced those functions.
"""

import os
import sys

import infrastructure.api.account_link as account_link
import infrastructure.persistence.local_store as local_store
from core.paths import ACCOUNTS_FILE

PATH = os.fspath(ACCOUNTS_FILE)
RECENT_GOT_LIMIT = 20


def _runtime_module():
    """Lobby runtime, or the old ros_server module when a tool still loaded it."""
    return sys.modules.get("lobby.runtime") or sys.modules.get("ros_server")


def _accounts_path(path=None):
    if path is not None:
        return path
    rs = _runtime_module()
    if rs is not None and hasattr(rs, "ACCOUNTS_FILE"):
        return rs.ACCOUNTS_FILE
    return PATH


def _on_server(name, local):
    """Runtime ``load_accounts`` / ``save_account`` when a caller replaced them."""
    rs = _runtime_module()
    fn = getattr(rs, name, None) if rs is not None else None
    if fn is None or fn is local:
        return local
    return fn


def _recent_limit():
    rs = _runtime_module()
    if rs is not None and hasattr(rs, "RECENT_GOT_LIMIT"):
        return rs.RECENT_GOT_LIMIT
    return RECENT_GOT_LIMIT


def _current_gid():
    """Player gid from the account_link module ros_server is using.

    These helpers used to live in ros_server and looked up that global on each
    call. Tests drop account_link from sys.modules and import a fresh one, so a
    module-level import here would keep the previous _login_uid.
    """
    rs = _runtime_module()
    link = getattr(rs, "account_link", None) if rs is not None else None
    if link is None:
        link = sys.modules.get("infrastructure.api.account_link") or account_link
    return link.current_gid()


def load_accounts(path=None):
    """saved_accounts.json as a dict (a fresh copy; {} when missing or unreadable). Cached by
    local_store and re-read when the file changes. ACCOUNTS_FILE is read per call, so tests and
    tools/startup_trace.py can point it elsewhere or replace ros_server.load_accounts."""
    return local_store.load(_accounts_path(path))


def save_account(key, data, path=None):
    """Set one key in saved_accounts.json (locked read-modify-write, atomic replace)."""
    local_store.save(_accounts_path(path), key, data)


def _portrait_key():
    return "portrait:" + str(_current_gid())


def _inventory_key():
    return "inventory:" + str(_current_gid())


def local_state():
    """Owned appearance items, equipped outfit (all lists + lobby theme) and diamonds saved on
    this server (saved_accounts.json), same shape as account_link.get_state():
    {"yuanbao", "items": [{"prop_id"}], "outfit": {body, wear, weapon, vehicle, theme},
    "recent_got": [prop_id, ...], "currencies": {id: balance}}."""
    load = _on_server("load_accounts", load_accounts)
    inv = _on_server("_inventory_key", _inventory_key)
    v = load().get(inv()) or {}
    curs = {str(int(k)): int(n) for k, n in (v.get("currencies") or {}).items()}
    limit = _recent_limit()
    return {"yuanbao": int(v.get("yuanbao", int(os.environ.get("ATHLETE_FREE_YUANBAO", "0"))
                                     + int(os.environ.get("ATHLETE_PAY_YUANBAO", "0")))),
            "items": [{"prop_id": int(i)} for i in v.get("items", [])],
            "outfit": dict(v.get("outfit") or {}),
            "recent_got": [int(x) for x in v.get("recent_got", [])[:limit]],
            "currencies": curs}


def save_local_state(yuanbao=None, add_items=(), outfit=None, recent_got=None, currencies=None):
    load = _on_server("load_accounts", load_accounts)
    save = _on_server("save_account", save_account)
    inv = _on_server("_inventory_key", _inventory_key)
    v = load().get(inv()) or {}
    if yuanbao is not None:
        v["yuanbao"] = int(yuanbao)
    if add_items:
        owned = [int(i) for i in v.get("items", [])]
        for i in add_items:
            if int(i) not in owned:
                owned.append(int(i))
        v["items"] = owned
    if outfit is not None:
        v["outfit"] = outfit
    if recent_got is not None:
        v["recent_got"] = list(recent_got)[:_recent_limit()]
    if currencies is not None:
        merged = dict(v.get("currencies") or {})
        for k, n in currencies.items():
            merged[str(int(k))] = int(n)
        v["currencies"] = merged
    save(inv(), v)


def _vip_key():
    return "vip:" + str(_current_gid())


def _signin_key():
    """Per-account daily sign-in state (lobby_events.signin_claim)."""
    return "signin:" + str(_current_gid())


def _activity_key():
    """Per-account Activity Points state (lobby_events.activity_state)."""
    return "activity:" + str(_current_gid())


def _gender_key():
    return "gender:" + str(_current_gid())


def _meet_key():
    return "meet:" + str(_current_gid())


def _local_head_frame_key():
    return "head_frame:" + str(_current_gid())


def _local_identify_tag_key():
    return "identify_tag:" + str(_current_gid())


def _local_nameplate_key():
    return "nameplate:" + str(_current_gid())


def _local_chat_bubble_key():
    return "chat_bubble:" + str(_current_gid())


def _nationality_key():
    return "nationality:" + str(_current_gid())
