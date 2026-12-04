"""In-match client → server cell-method decoder (RO-060).

Loads names from ``server/extract/battle_cell_exposed.json`` (RO-057). Framing matches
``athlete_requests.decode`` style for the lobby: msgid ``0x80|k`` (var16 length),
payload = entity id u32 LE + optional extended sub-byte + args.

Rules from RO-057 review:

- ``0xBC`` / ``0xBD`` are BattleGroundAvatar **extended cell-method** ids (eff=60),
  not a dedicated position channel.
- Position uses ClientInterface message 3; **layout is unknown** — do not invent.
- Apply ``EXPOSED_SHIFT=2`` for Avatar wire indices ``>= 60``.
- ``requestGetOffPlane`` may carry trailing ``ffffffff`` despite an empty .def
  signature; keep those bytes as observed args (length quirk).

Unknown ids, truncated frames, and oversized lengths never raise: one log line
each (unknown ids once per key). This is a private-gateway decode helper, not
original Rules of Survival compatibility evidence.
"""

from __future__ import annotations

import json
import os
import re
import struct
from typing import Callable, NamedTuple, Optional

from core.paths import EXTRACT_DIR

_EXTRACT = os.path.join(os.fspath(EXTRACT_DIR), "battle_cell_exposed.json")

# Framing / bounds (untrusted input).
MSGID_MIN = 0x80
MSGID_MAX = 0xBF
BASE_MSGID_MIN = 0xC0
BASE_MSGID_MAX = 0xFE
BASE_DIRECT = 61  # Verified live: 0xFD 0x7B = 61+123 = 184 (requestLeaveDynamicSpace)
MAX_VAR16_LEN = 0xFFFF
MAX_ENTITY_ID = 0xFFFFFFFF
MAX_LOG_HEX = 64

# Entity id ranges used by this gateway (same as battle.session / battle_flow).
SPACE_ENTITY_ID = int(os.environ.get("SPACE_ENTITY_ID", "20001"))
PLANE_ENTITY_ID = int(os.environ.get("PLANE_ENTITY_ID", "20002"))
AVATAR_ENTITY_ID = int(os.environ.get("AVATAR_ID", "20003"))
PROP_ID_BASE = int(os.environ.get("PROP_ENTITY_ID_BASE", "30000"))

# Avatar client table vs raw .def (LOBBY_FINDINGS / RO-057).
# One shift rule for every decoder: battle_flow holds it with the evidence.
from battle.wire import EXPOSED_SHIFT, EXPOSED_SHIFT_FROM  # noqa: E402
import protocol.codecs.bwdefs as bwdefs  # noqa: E402

# Suspected client position path; layout not verified for this task.
CLIENT_INTERFACE_POSITION_MSG = 3
POSITION_LAYOUT_STATUS = "unknown"

LogFn = Callable[..., None]

_tables = None
_base_methods = None
_unknown_logged: set[str] = set()
_position_logged = False


class CellCall(NamedTuple):
    """One decoded in-match cell-method call."""

    entity_id: int
    entity: str
    method: str
    args: bytes
    verified: bool = False


def _load():
    """Cache per-entity method lists and framing metadata from the RO-057 extract."""
    global _tables
    if _tables is not None:
        return _tables
    with open(_EXTRACT, encoding="utf-8") as f:
        raw = json.load(f)
    tables = {}
    for name, block in raw.get("entities", {}).items():
        methods = list(block.get("methods") or [])
        by_index = {int(m["index"]): m for m in methods}
        tables[name] = {
            "eff": int(block.get("eff", 62)),
            "exposed_count": int(block.get("exposed_count", len(methods))),
            "methods": methods,
            "by_index": by_index,
        }
    _tables = tables
    return _tables


def reset_log_state():
    """Clear once-only log keys (tests)."""
    _unknown_logged.clear()
    global _position_logged
    _position_logged = False


def entity_type_of(entity_id: int) -> str:
    """Map a target entity id to the extract entity class used for the method table."""
    eid = int(entity_id) & MAX_ENTITY_ID
    if eid == SPACE_ENTITY_ID:
        return "BattleGroundSpace"
    if eid == PLANE_ENTITY_ID:
        return "Plane"
    if eid >= PROP_ID_BASE:
        return "DtsProp"
    return "BattleGroundAvatar"


def _clamp_eid(raw: int) -> int:
    return int(raw) & MAX_ENTITY_ID


def _bound_len(n: int) -> int:
    if n < 0:
        return 0
    return min(int(n), MAX_VAR16_LEN)


def _hex_preview(data: bytes) -> str:
    if len(data) <= MAX_LOG_HEX:
        return data.hex()
    return data[:MAX_LOG_HEX].hex() + "…"


def _log_once(key: str, message: str, log: LogFn) -> None:
    if key in _unknown_logged:
        return
    _unknown_logged.add(key)
    log(message)


def split_frame(data: bytes) -> Optional[tuple[int, bytes, str]]:
    """Split ``msgid | var16_le | payload``.

    Returns ``(msgid, payload, None)`` on success, or ``(None, b"", reason)`` when
    the frame is truncated / oversized / empty. Never raises.
    """
    if not data:
        return None, b"", "empty"
    if len(data) < 3:
        return None, b"", "truncated"
    msgid = data[0]
    length = struct.unpack_from("<H", data, 1)[0]
    length = _bound_len(length)
    if length > MAX_VAR16_LEN:
        return None, b"", "oversized"
    need = 3 + length
    if len(data) < need:
        return None, b"", "truncated"
    # Extra trailing bytes beyond the declared length are ignored (not an error).
    return msgid, data[3:need], None


def decode(msgid: int, payload: bytes, *, log: Optional[LogFn] = None) -> Optional[CellCall]:
    """Decode one cell-method call.

    Returns ``CellCall(entity_id, entity, method, args, verified)`` or ``None``
    when the msgid is out of range, the payload is truncated, or the method index
    is unknown. Never raises. Unknown / bad frames produce at most one log line
    per distinct key when ``log`` is set.
    """
    log = log or (lambda *_a, **_k: None)
    try:
        if payload is None:
            payload = b""
        if not isinstance(payload, (bytes, bytearray)):
            payload = bytes(payload)
        msgid = int(msgid) & 0xFF
        if not (MSGID_MIN <= msgid <= MSGID_MAX):
            _log_once(
                f"msgid:{msgid:02x}",
                f"      [BATTLE] ignore unknown msgid=0x{msgid:02x} payload={_hex_preview(payload)}",
                log,
            )
            return None
        if len(payload) > MAX_VAR16_LEN:
            _log_once(
                f"over:{msgid:02x}:{len(payload)}",
                f"      [BATTLE] ignore oversized msgid=0x{msgid:02x} len={len(payload)}",
                log,
            )
            return None
        if len(payload) < 4:
            _log_once(
                f"trunc:{msgid:02x}:{len(payload)}",
                f"      [BATTLE] ignore truncated msgid=0x{msgid:02x} payload={_hex_preview(payload)}",
                log,
            )
            return None

        eid = _clamp_eid(struct.unpack_from("<I", payload, 0)[0])
        entity = entity_type_of(eid)
        tables = _load()
        block = tables.get(entity)
        if block is None:
            _log_once(
                f"entity:{entity}",
                f"      [BATTLE] ignore unknown entity class {entity} eid={eid} "
                f"msgid=0x{msgid:02x} payload={_hex_preview(payload)}",
                log,
            )
            return None

        tab = block["methods"]
        eff = int(block["eff"])
        # Prefer extract eff; fall back to the shared formula when missing.
        if eff <= 0:
            n = max(int(block["exposed_count"]), len(tab))
            eff = 62 - (n + 192) // 255

        j = msgid - MSGID_MIN
        args = bytes(payload[4:])
        if j < eff:
            k = j
        else:
            if not args:
                _log_once(
                    f"exttrunc:{msgid:02x}:{eid}",
                    f"      [BATTLE] ignore truncated extended msgid=0x{msgid:02x} "
                    f"eid={eid} payload={_hex_preview(payload)}",
                    log,
                )
                return None
            k = eff + ((j - eff) << 8) + args[0]
            args = args[1:]

        if entity == "BattleGroundAvatar" and k >= EXPOSED_SHIFT_FROM:
            k -= EXPOSED_SHIFT

        if k < 0 or k >= len(tab):
            _log_once(
                f"idx:{entity}:{k}",
                f"      [BATTLE] ignore unknown {entity} exposed#{k} "
                f"msgid=0x{msgid:02x} eid={eid} payload={_hex_preview(payload)}",
                log,
            )
            return None

        meta = tab[k]
        name = str(meta.get("name") or f"exposed#{k}")
        verified = bool(meta.get("verified"))
        # Length quirk: empty .def signatures may still carry observed trailing
        # bytes (requestGetOffPlane → ffffffff). Keep args as on the wire.
        return CellCall(eid, entity, name, args, verified)
    except Exception as exc:  # noqa: BLE001 — untrusted bytes must never escape
        _log_once(
            f"err:{type(exc).__name__}",
            f"      [BATTLE] ignore decode error {type(exc).__name__}: {exc}",
            log,
        )
        return None


def decode_frame(data: bytes, *, log: Optional[LogFn] = None) -> Optional[CellCall]:
    """Decode a full ``msgid|var16|payload`` frame. Never raises."""
    log = log or (lambda *_a, **_k: None)
    try:
        if data is None:
            data = b""
        if not isinstance(data, (bytes, bytearray)):
            data = bytes(data)
        msgid, payload, reason = split_frame(data)
        if reason == "truncated":
            _log_once(
                f"frame:trunc:{_hex_preview(data)}",
                f"      [BATTLE] ignore truncated frame hex={_hex_preview(data)}",
                log,
            )
            return None
        if reason == "oversized":
            _log_once(
                f"frame:over:{_hex_preview(data[:8])}",
                f"      [BATTLE] ignore oversized frame hex={_hex_preview(data)}",
                log,
            )
            return None
        if reason or msgid is None:
            _log_once(
                f"frame:bad:{reason}",
                f"      [BATTLE] ignore bad frame ({reason}) hex={_hex_preview(data)}",
                log,
            )
            return None
        return decode(msgid, payload, log=log)
    except Exception as exc:  # noqa: BLE001
        _log_once(
            f"frameerr:{type(exc).__name__}",
            f"      [BATTLE] ignore frame error {type(exc).__name__}: {exc}",
            log,
        )
        return None


def encode_call(entity: str, method: str, entity_id: int, args: bytes = b"") -> bytes:
    """Build a framed cell call from extract indices (tests / fixtures).

    Uses **client** sub-bytes for Avatar methods with ``client_sub_byte`` set so the
    wire matches live captures after ``EXPOSED_SHIFT`` on decode. Space / DtsProp
    use the raw exposed index (no shift).
    """
    tables = _load()
    block = tables[entity]
    meta = next(m for m in block["methods"] if m["name"] == method)
    idx = int(meta["index"])
    eid = _clamp_eid(entity_id)
    args = bytes(args or b"")
    if len(args) > MAX_VAR16_LEN - 5:
        args = args[: MAX_VAR16_LEN - 5]

    if entity == "BattleGroundAvatar" and idx >= EXPOSED_SHIFT_FROM:
        # Live client index is raw + EXPOSED_SHIFT (see extract client_sub_byte).
        wire_k = idx + EXPOSED_SHIFT
    else:
        wire_k = idx

    eff = int(block["eff"])
    if wire_k < eff:
        msgid = MSGID_MIN | wire_k
        payload = struct.pack("<I", eid) + args
    else:
        k = wire_k - eff
        msgid = MSGID_MIN | (eff + (k >> 8))
        payload = struct.pack("<I", eid) + bytes([k & 0xFF]) + args

    length = _bound_len(len(payload))
    payload = payload[:length]
    return bytes([msgid]) + struct.pack("<H", length) + payload


def _load_base() -> list[dict]:
    """Build exact BattleGroundAvatar exposed BaseMethods table (self-closing XML aware)."""
    global _base_methods
    if _base_methods is not None:
        return _base_methods
    defs = bwdefs.shared()
    chain: list[str] = []
    seen: set[str] = set()

    def walk(ent: str) -> None:
        if ent in seen:
            return
        seen.add(ent)
        txt = defs.text(ent)
        m = re.search(r"<Parent>\s*(\w+)\s*</Parent>", txt)
        if m:
            walk(m.group(1))
        imp = re.search(r"<Implements>(.*?)</Implements>", txt, re.S)
        if imp:
            for iface in re.findall(r"<Interface>\s*(\w+)\s*</Interface>", imp.group(1)):
                walk(iface)
        chain.append(ent)

    walk("BattleGroundAvatar")
    out: list[dict] = []
    for ent in chain:
        sec = defs.section(defs.text(ent), "BaseMethods")
        if not sec:
            continue
        pos = 0
        while pos < len(sec):
            m = re.search(r"<(\w+)(?:\s*/>|>)", sec[pos:])
            if not m:
                break
            tag = m.group(1)
            if m.group(0).endswith("/>"):
                pos += m.end()
                continue
            end_tag = f"</{tag}>"
            end_i = sec.find(end_tag, pos + m.end())
            if end_i < 0:
                pos += m.end()
                continue
            body = sec[pos + m.end():end_i]
            pos = end_i + len(end_tag)
            if re.search(r"<Exposed\b[^>]*/\s*>", body):
                args = [" ".join(a.split()) for a in re.findall(r"<Arg>\s*(.*?)\s*</Arg>", body, re.S)]
                out.append({"index": len(out), "name": tag, "args": args, "owner": ent})
    _base_methods = out
    return _base_methods


def decode_base(msgid: int, payload: bytes, *, log: Optional[LogFn] = None) -> Optional[CellCall]:
    """Decode one BattleGroundAvatar BaseMethod call (``0xC0..0xFE``). Never raises."""
    log = log or (lambda *_a, **_k: None)
    try:
        if payload is None:
            payload = b""
        elif not isinstance(payload, (bytes, bytearray)):
            payload = bytes(payload)
        msgid = int(msgid) & 0xFF
        if not (BASE_MSGID_MIN <= msgid <= BASE_MSGID_MAX):
            return None
        if len(payload) > MAX_VAR16_LEN:
            return None
        tab = _load_base()
        j = msgid - BASE_MSGID_MIN
        args = bytes(payload)
        if j < BASE_DIRECT:
            k = j
        else:
            if not args:
                _log_once(
                    f"basetrunc:{msgid:02x}",
                    f"      [BATTLE] ignore truncated base msgid=0x{msgid:02x} payload={_hex_preview(payload)}",
                    log,
                )
                return None
            k = BASE_DIRECT + ((j - BASE_DIRECT) << 8) + args[0]
            args = args[1:]
        if k < 0 or k >= len(tab):
            _log_once(
                f"baseidx:{k}",
                f"      [BATTLE] ignore unknown BattleGroundAvatarBase exposed#{k} msgid=0x{msgid:02x}",
                log,
            )
            return None
        meta = tab[k]
        return CellCall(AVATAR_ENTITY_ID, "BattleGroundAvatarBase", meta["name"], args, True)
    except Exception as exc:  # noqa: BLE001
        _log_once(f"baseerr:{type(exc).__name__}", f"      [BATTLE] base decode error: {exc}", log)
        return None


def decode_any(msgid: int, payload: bytes, *, log: Optional[LogFn] = None) -> Optional[CellCall]:
    """Decode either a CellMethod (``0x80..0xBF``) or a BaseMethod (``0xC0..0xFE``)."""
    msgid = int(msgid) & 0xFF
    if MSGID_MIN <= msgid <= MSGID_MAX:
        return decode(msgid, payload, log=log)
    if BASE_MSGID_MIN <= msgid <= BASE_MSGID_MAX:
        return decode_base(msgid, payload, log=log)
    return None


def encode_base_call(method: str, args: bytes = b"") -> tuple[int, bytes]:
    """Build ``(msgid, payload)`` for a BattleGroundAvatar BaseMethod call (tests / helpers)."""
    tab = _load_base()
    idx = next(m["index"] for m in tab if m["name"] == method)
    args = bytes(args or b"")
    if idx < BASE_DIRECT:
        return BASE_MSGID_MIN + idx, args
    k = idx - BASE_DIRECT
    msgid = BASE_MSGID_MIN + BASE_DIRECT + (k >> 8)
    payload = bytes([k & 0xFF]) + args
    return msgid, payload[:MAX_VAR16_LEN]


def encode_base_frame(method: str, args: bytes = b"") -> bytes:
    """Build a framed ``msgid|var16|payload`` BaseMethod call."""
    msgid, payload = encode_base_call(method, args)
    return bytes([msgid]) + struct.pack("<H", len(payload)) + payload


class ArgReader:
    """Bounds-checked BigWorld argument cursor shared by battle modules."""

    def __init__(self, data: bytes):
        self.b = bytes(data or b"")
        self.i = 0

    def remaining(self) -> int:
        return max(0, len(self.b) - self.i)

    def _fixed(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.i + size > len(self.b):
            raise ValueError(f"truncated {fmt} at {self.i}/{len(self.b)}")
        v = struct.unpack_from(fmt, self.b, self.i)[0]
        self.i += size
        return v

    def i8(self) -> int:
        return int(self._fixed("<b"))

    def u8(self) -> int:
        return int(self._fixed("<B"))

    def bool(self) -> bool:
        return self.u8() != 0

    def i16(self) -> int:
        return int(self._fixed("<h"))

    def u16(self) -> int:
        return int(self._fixed("<H"))

    def i32(self) -> int:
        return int(self._fixed("<i"))

    def u32(self) -> int:
        return int(self._fixed("<I"))

    def i64(self) -> int:
        return int(self._fixed("<q"))

    def u64(self) -> int:
        return int(self._fixed("<Q"))

    def f32(self) -> float:
        return float(self._fixed("<f"))

    def vec3(self) -> tuple[float, float, float]:
        if self.i + 12 > len(self.b):
            raise ValueError(f"truncated vec3 at {self.i}/{len(self.b)}")
        v = struct.unpack_from("<fff", self.b, self.i)
        self.i += 12
        return (float(v[0]), float(v[1]), float(v[2]))

    def blob(self) -> bytes:
        if self.i >= len(self.b):
            raise ValueError(f"truncated blob len at {self.i}/{len(self.b)}")
        n = self.b[self.i]
        self.i += 1
        if n == 0xFF:
            if self.i + 3 > len(self.b):
                raise ValueError(f"truncated ext blob len at {self.i}/{len(self.b)}")
            n = int.from_bytes(self.b[self.i:self.i + 3], "little")
            self.i += 3
        if self.i + n > len(self.b):
            raise ValueError(f"truncated blob body {n} at {self.i}/{len(self.b)}")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def string(self) -> str:
        return self.blob().decode("utf-8", errors="replace")


class PositionTracker:
    """Session-facing position holder.

    ClientInterface message 3 is the suspected position path, but its field layout
    is **unknown** in RO-057 evidence. This tracker records that status and never
    invents xyz from ``0xBC``/``0xBD`` or from msg 3 bytes.
    """

    def __init__(self):
        self.status = POSITION_LAYOUT_STATUS
        self.last = None  # type: ignore[assignment]
        self.last_raw = None  # type: ignore[assignment]

    def note_client_interface(self, msgid: int, payload: bytes = b"", *, log: Optional[LogFn] = None) -> None:
        """Observe a ClientInterface message. Msg 3 stays ``unknown`` (no parse)."""
        global _position_logged
        log = log or (lambda *_a, **_k: None)
        try:
            msgid = int(msgid) & 0xFF
            payload = bytes(payload or b"")
            if len(payload) > MAX_VAR16_LEN:
                payload = payload[:MAX_VAR16_LEN]
            if msgid != CLIENT_INTERFACE_POSITION_MSG:
                return
            self.status = POSITION_LAYOUT_STATUS
            self.last = None
            self.last_raw = payload
            if not _position_logged:
                _position_logged = True
                log(
                    f"      [BATTLE] position ClientInterface msg "
                    f"{CLIENT_INTERFACE_POSITION_MSG} layout={POSITION_LAYOUT_STATUS} "
                    f"hex={_hex_preview(payload)}"
                )
        except Exception as exc:  # noqa: BLE001
            log(f"      [BATTLE] position note ignored ({type(exc).__name__})")


def decode_position(msgid: int, payload: bytes = b"", *, tracker: Optional[PositionTracker] = None,
                    log: Optional[LogFn] = None) -> None:
    """Position decode entry: always unknown; optionally store raw on ``tracker``."""
    t = tracker or PositionTracker()
    t.note_client_interface(msgid, payload, log=log)
    return None
