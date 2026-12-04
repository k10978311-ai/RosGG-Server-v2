"""Bridge the client's own position reports into PlayerRuntimeState and zone (evidenced layouts).

Two BaseAppExt messages carry the player's position:

- msg 3 ``avatarUpdateExplicit``: 8-byte header + 3×float32, the same xyz offset as
  ``battle_flow.Match.on_position``. RO-057 still marks it as formally unknown; this path mirrors
  the historical parser used for landing detection.
- msg 2 ``avatarUpdateImplicit``: 24 bytes, xyz as 3×float32 at offset 0 (no entity header).
  The client sends only this one from the warm-up island until the jump's ``forcedPosition``
  switches it to msg 3 (device runs 2026-11-28 run 3 and 2026-11-30: 540 of 542 implicit reports
  at (0, -620, 0), the island; no msg 3 before the drop). Without it the plane module never saw
  the client in the world and never sent ``planeID``, so the player was not boarded.
"""

from __future__ import annotations

import struct

IMPLICIT_MSG = 2
EXPLICIT_MSG = 3
IMPLICIT_SIZE = 24


def _height_band(y):
    if y >= 5000.0:
        return "air"
    if y >= 0.0:
        return "high"
    return "ground"


def _note_move(session, x, y, z, src):
    prev = getattr(session, "_debug_pos", None)
    prev_src = getattr(session, "_debug_pos_src", None)
    session._debug_pos = (float(x), float(y), float(z))
    session._debug_pos_src = src
    if hasattr(session, "_now"):
        session._debug_pos_at = session._now()
    band = _height_band(float(y))
    prev_band = None if prev is None else _height_band(prev[1])
    if prev is not None and prev_src == src and prev_band == band:
        return
    change = "first" if prev is None else "%s->%s" % (prev_band, band)
    if prev_src not in (None, src):
        change = "%s %s->%s" % (change, prev_src, src)
    log = getattr(session, "_log", None)
    if callable(log):
        log("      [DEBUG] pos %s (%.0f, %.0f, %.0f) via %s" % (change, x, y, z, src))


def _apply(session, x, y, z, *, may_start=True, yaw=None, src="msg"):
    player = getattr(session, "player", None)
    if player is not None:
        player.sync_position(x, y, z)
        if yaw is not None:
            player.rotation = float(yaw)
    zone = getattr(session, "zone_module", None)
    if zone is not None and hasattr(zone, "track_position"):
        zone.track_position(x, z)
    start = getattr(session, "on_client_position", None)
    if may_start and callable(start):
        start(x, y, z)                 # first report in the world starts the match
    _note_position(session, x, y, z)
    _note_move(session, x, y, z, src)
    return (float(x), float(y), float(z))


def _yaw_from(payload: bytes, offset: int):
    """Direction triple used by the room relay: (roll, pitch, yaw) as 3 float32."""
    if len(payload) < offset + 12:
        return None
    try:
        _roll, _pitch, yaw = struct.unpack_from("<3f", payload, offset)
    except struct.error:
        return None
    if yaw != yaw or abs(yaw) > 1e4:
        return None
    return float(yaw)


def try_sync_xyz(session, payload: bytes) -> tuple[float, float, float] | None:
    """Update session.player and zone_module from a msg-3 payload. Returns xyz or None."""
    if session is None or len(payload) < 20:
        return None
    try:
        x, y, z = struct.unpack_from("<3f", payload, 8)
    except struct.error:
        return None
    return _apply(session, x, y, z, yaw=_yaw_from(payload, 20), src="msg3")


def _note_position(session, x, y, z):
    diag = getattr(session, "diagnostics", None)
    if diag is None:
        return
    try:
        diag.on_position(x, y, z)
    except Exception:
        pass


def try_sync_implicit(session, payload: bytes) -> tuple[float, float, float] | None:
    """Update session.player and zone_module from a msg-2 (avatarUpdateImplicit) payload.

    The client sends msg 2 from the moment the avatar exists, also during the loading screen, at the
    spawn point. Those reports must not start the match or board the plane (LOBBY_FINDINGS update 21:
    planeID during loading hangs the client), so they count only once the match has started on an
    in-world request (session.client_ready), and they never start it themselves."""
    # The warm-up report is 24 bytes (xyz + direction). Longer reports still carry xyz at 0;
    # rejecting them left the server without a position, so landing and ground control never ran.
    if session is None or len(payload) < IMPLICIT_SIZE:
        return None
    if not getattr(session, "client_ready", True):
        return None
    x, y, z = struct.unpack_from("<3f", payload, 0)
    if any(v != v or abs(v) > 1e6 for v in (x, y, z)):     # NaN or not a map coordinate
        return None
    return _apply(session, x, y, z, may_start=False, yaw=_yaw_from(payload, 12), src="msg2")


def sync_position_message(session, msgid: int, payload: bytes):
    """Dispatch one client message: msg 3 explicit, msg 2 implicit, anything else None."""
    if msgid == EXPLICIT_MSG:
        return try_sync_xyz(session, payload)
    if msgid == IMPLICIT_MSG:
        return try_sync_implicit(session, payload)
    return None
