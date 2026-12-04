"""Active login swapped into module globals.

The Mercury socket and the BaseApp socket of one client use different UDP
ports. Packet handlers still read the current login from these names.
``GateUDP`` calls ``_activate`` before it handles that client's packet or timer.
"""

import time

import infrastructure.api.account_link as account_link

CURRENT_BF_KEY = None
CURRENT_SESSION_U32 = None
LOGIN_STATE = None
_ACTIVE = None
_SESSIONS = []


def _stash():
    """Copy the globals back into the active session and leave no session active."""
    global _ACTIVE
    if _ACTIVE is not None:
        _ACTIVE["link"] = account_link._current
        _ACTIVE["login_uid"] = account_link._login_uid
        _ACTIVE["state"] = LOGIN_STATE
        _ACTIVE = None


def _activate(sess):
    global _ACTIVE, CURRENT_BF_KEY, CURRENT_SESSION_U32, LOGIN_STATE
    if sess is None or sess is _ACTIVE:
        return
    _stash()
    CURRENT_BF_KEY = sess["bf"]
    CURRENT_SESSION_U32 = sess["u32"]
    LOGIN_STATE = sess["state"]
    account_link._current = sess["link"]
    account_link._login_uid = sess["login_uid"]
    _ACTIVE = sess


def _new_session(bf, u32, login_addr=None):
    """Register the login that just completed (globals hold its account_link state).
    `login_addr` is the LoginApp socket's address; the client's BaseApp socket is another port."""
    global _ACTIVE, LOGIN_STATE
    sess = {"bf": bf, "u32": u32, "link": account_link._current, "login_uid": account_link._login_uid,
            "state": None, "addr": None, "confirmed": False, "tried": set(), "t": time.time(),
            "login_addr": tuple(login_addr) if login_addr else None}
    LOGIN_STATE = None
    _ACTIVE = sess
    _SESSIONS.append(sess)
    del _SESSIONS[:-16]
    return sess


def _session_for_baseapp_login(addr, data):
    """The login a BaseApp login request belongs to, when it can be known instead of guessed.

    1. The request echoes LoginReplyRecord.sessionKey. With SESSION_U32_MODE=unique every login
       has its own key, so the sessions whose key is in the request are that one login (a resent
       login packet makes copies with the same key and Blowfish key; any copy will do). With the
       fixed default every session matches, the Blowfish keys differ, and this rule decides nothing.
    2. A free login whose LoginApp socket is the same host, one port below (LDPlayer opens its
       BaseApp socket at the login port + 1 in the 2026-12-01 logs; a phone behind gnirehtet does
       not, and is left to the caller).

    None: the caller keeps its newest-free-login guess, and the decrypt check corrects it."""
    body = bytes(data[5:])
    hits = [s for s in _SESSIONS
            if s["u32"] and len(s["u32"]) == 4 and s["u32"] != bytes(4) and s["u32"] in body]
    if hits and len({(bytes(s["u32"]), bytes(s["bf"] or b"")) for s in hits}) == 1:
        return hits[-1]
    below = (addr[0], addr[1] - 1)
    paired = [s for s in _SESSIONS if s["addr"] is None and s.get("login_addr") == below
              and addr not in s["tried"]]
    return paired[-1] if paired else None
