"""Lobby and account helpers used by the UDP gate.

Importing this module warms the Supply catalogue and does not bind a socket.
"""

import asyncio
import json
import os
import struct
import threading
import time
import protocol.athlete.requests as athlete_requests  # client->server Athlete calls by name (server/athlete_requests.py)
import infrastructure.api.account_link as account_link  # RoS_Server account link (/api/v1/gateway); off when GATEWAY_API_KEY is empty
import protocol.codecs.bwdefs as bwdefs   # BigWorld .def parser (server/bwdefs.py)
import lobby.profile_screens as profile_screens  # My Page / Stats / Credit replies (server/profile_screens.py)
import lobby.hero_rules as hero_rules  # normal male/female hero only (server/hero_rules.py)
import modules.mail.mailbox as lobby_mail  # mailbox replies (server/lobby_mail.py)
import modules.ranking.service as lobby_rank  # leaderboard replies (server/lobby_rank.py)
import modules.payments.payment_repository as lobby_topup  # Top-Up packs -> diamonds (shim -> modules.payments)
import modules.vip.service as lobby_vip  # VIP Privilege (shim -> modules.events)
import pickle
import protocol.codecs.client_pickle as client_pickle  # safe decode of client PYTHON args (server/client_pickle.py)
import network.registry as server_registry  # heartbeat + server-select list from RoS_Server (server/server_registry.py)
import infrastructure.monitoring.perf_monitor as perf_monitor  # in-memory per-request latency/bytes (server/perf_monitor.py)
import modules.supply.cache as supply_cache  # pre-pickled Supply catalogue (server/supply_cache.py)
import infrastructure.persistence.local_store as local_store  # cached, atomic saved_accounts.json store (server/local_store.py)
import infrastructure.persistence.accounts as _accounts
from infrastructure.persistence.accounts import (
    load_accounts,
    save_account,
    local_state,
    save_local_state,
    _portrait_key,
    _inventory_key,
    _vip_key,
    _signin_key,
    _activity_key,
    _gender_key,
    _meet_key,
    _local_head_frame_key,
    _local_identify_tag_key,
    _local_nameplate_key,
    _local_chat_bubble_key,
    _nationality_key,
)
import modules.social.service as social  # friends (server/social.py)
import modules.teams.service as teams  # hall squads (server/teams.py)
import modules.payments.sandbox_provider as pay_goods  # private IAP bid -> diamonds (shim -> modules.payments)
import modules.season._training_impl as training_event  # Brave Book / Spec Train (shim -> modules.season)
from modules.economy import wallet_service as economy_wallet
from modules.economy import transaction as economy_tx
from modules.inventory import depot_service, item_catalog
from modules.payments import payment_service, sandbox_provider
from modules.shop import purchase_service as shop_purchase
import protocol.athlete.handlers.season as season_protocol
from modules.supply import supply_service
from core.paths import ACCOUNTS_FILE as _ACCOUNTS_PATH
from core.paths import BF_KEY_FILE, CERTS_DIR, DATA_DIR, EXTRACT_DIR, PORTRAITS_DIR, SERVER_ROOT, TCP_CAPTURE_FILE
from core.paths import control_path
import sessions.state as session_state

_SERVER_DIR = os.fspath(SERVER_ROOT)
athlete_requests.set_listing_source(account_link.store_listings)
supply_cache.warm()
CERT_DIR = os.fspath(CERTS_DIR)
HTTPS_PORT = 443
HOST_IP = "0.0.0.0"          # Listen on all interfaces
LOCAL_SERVER_IP = os.environ.get("ROS_PC_IP", "192.168.1.18").strip()  # match real/server_list_ad.local.txt
print(f"[*] ROS_PC_IP={LOCAL_SERVER_IP!r} STARTER_WEAR_MALE={os.environ.get('STARTER_WEAR_MALE')!r} "
      f"STARTER_WEAR_FEMALE={os.environ.get('STARTER_WEAR_FEMALE')!r}")
HTTP_PORT = 80
GATE_TCP_PORT = 20001
def _env_on(name):
    return os.environ.get(name, "").strip().lower() in ("1", "on", "yes", "true")
GATE_CAPTURE = os.environ.get("GATE_CAPTURE", "off") == "on"   # raw packet capture files
LOG_RAW = os.environ.get("LOG_RAW", "off") == "on"              # raw hex line per received packet
STALE_STRIKES = int(os.environ.get("STALE_STRIKES", "3"))      # undecryptable packets before a channel is dead
PEER_TIMEOUT = float(os.environ.get("PEER_TIMEOUT", "60"))     # silent seconds before a client is gone (0 = never)
def _bf_plain_ok(pt):
    """A BaseApp packet decrypted with the right key ends in a wastage byte 1..8 and has small flags."""
    return len(pt) >= 3 and 1 <= pt[-1] <= 8 and struct.unpack("<H", pt[:2])[0] < 0x0200
def _int_array(ids):
    """BigWorld ARRAY <of> INT32: u32 count + int32 items."""
    return struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", int(i)) for i in ids)
def _string_array(items):
    """BigWorld ARRAY <of> STRING: u32 count + each STRING blob."""
    parts = [struct.pack("<I", len(items))]
    for item in items:
        text = item if isinstance(item, bytes) else str(item).encode()
        parts.append(_bw_blob(text))
    return b"".join(parts)
def _private_topup_on():
    """When on, Top-up IAP completes on the gateway without a real payment SDK."""
    return sandbox_provider.private_topup_on()
def _bw_blob(b):
    """BigWorld STRING/BLOB: packed length (u8, or 0xFF + u24 LE) + bytes."""
    if isinstance(b, str):
        b = b.encode()
    if len(b) < 255:
        return bytes([len(b)]) + b
    return b"\xff" + struct.pack("<I", len(b))[:3] + b
def build_base_player_props(kind):
    """BASE_AND_CLIENT property stream for createBasePlayer, in .def order
    (Implements first, then own Properties). Derived from extract/entities_out defs:
      iProxy (269): playerUUID BLOB, playerName BLOB, bindedPlayerName BLOB,
                    identifierName BLOB, baseNickname BLOB, gid UINT64
      Account (158): isMobileAccount BOOL
    Override with CBP_PROPS_HEX for experiments."""
    hx = os.environ.get("CBP_PROPS_HEX")
    if hx is not None:
        return bytes.fromhex(hx)
    name = os.environ.get("CBP_NAME", "GuestLocal")
    gid = account_link.current_gid()
    iproxy = (_bw_blob(bytes(range(16))) + _bw_blob(name) + _bw_blob(b"") +
              _bw_blob(name) + _bw_blob(name) + struct.pack("<Q", gid))
    if kind == "account":
        return iproxy + b"\x00"                     # isMobileAccount = False
    if kind == "iproxy":
        return iproxy
    return b""
_BASEAPP_EXT_MSGS = {
    0x00: None, 0x01: 4, 0x02: 24, 0x03: 32, 0x04: 24, 0x05: 32,
    0x06: 0, 0x07: None, 0x08: 8, 0x09: 8, 0x0A: 8, 0x0B: 4,
    0x0C: None, 0x0D: None, 0x0E: None, 0x0F: 1, 0x10: 1, 0x11: None,
}
_BASEAPP_EXT_MSGS.update({i: None for i in range(0x80, 0x100)})   # 0x80-0xBF: cell-method calls (var16)
def client_method_ex(index, n_methods, entity_id, args):
    """Like client_method, for entity types with many client methods. The client's exposed
    lookup (libclient+0x9d46f8) uses efficient = 62 - (n+192)//255; indices beyond it are
    sent as msg 0xC0 + efficient + (k >> 8) plus one sub-index byte (k & 0xff) after the
    entity id, where k = index - efficient. (Athlete: n = 1438 -> efficient 56.)"""
    if os.environ.get("METHOD_EXT", "subindex") == "bits":
        # Decoder libclient+0x9a4600: idx <= 60 is used directly; idx 61 (msg 0xFD, var16)
        # is followed by a bit stream (MSB first): the method index in ceil(log2(n)) bits,
        # then a 1-bit "nested" flag (0). Args start at the next whole byte.
        if index <= 60:
            return client_method(index, entity_id, args)
        nbits = max(1, (n_methods - 1).bit_length())
        val = (index << 1) | 0                      # index bits + 1 stop bit
        total = nbits + 1
        nbytes = (total + 7) // 8
        packed = (val << (nbytes * 8 - total)).to_bytes(nbytes, "big")
        return _entity_msg(int(os.environ.get("METHOD_BASE", "0x80"), 0) | 61, struct.pack("<I", entity_id) + packed + args)
    eff = 62 - (n_methods + 192) // 255
    if index < eff:
        return client_method(index, entity_id, args)
    k = index - eff
    payload = struct.pack("<I", entity_id) + bytes([k & 0xFF]) + args
    return _entity_msg(int(os.environ.get("METHOD_BASE", "0x80"), 0) | (eff + (k >> 8)), payload)
def _entity_msg(msgid, payload):
    """Length width per id (registration loop @+0x93d150): 0xC0-0xFC use the
    shortEntityMessage template (var8); 0x80-0xBF and 0xFD-0xFF use longEntityMessage (var16)."""
    if 0xC0 <= msgid <= 0xFC:
        if len(payload) > 255:
            raise ValueError("entity message too long for var8")
        return bytes([msgid, len(payload)]) + payload
    return bytes([msgid]) + struct.pack("<H", len(payload)) + payload
_ATHLETE_METHODS = None
def athlete_method(name, args, quiet=False):
    """Athlete client-method call by name (index from the raw .def parse order, 1438 entries
    = the client's own 'client method count')."""
    global _ATHLETE_METHODS
    if _ATHLETE_METHODS is None:
        tab = bwdefs.shared().methods("Athlete", "ClientMethods")
        _ATHLETE_METHODS = ({m[0]: i for i, m in reversed(list(enumerate(tab)))}, len(tab))
    idx, n = _ATHLETE_METHODS
    eid = int(os.environ.get("ATHLETE_ID", "10002"))
    if not quiet:
        print(f"      [BASEAPP] -> Athlete.{name} (client idx {idx[name]}/{n})")
    return client_method_ex(idx[name], n, eid, args)
def client_method(index, entity_id, args):
    """Server->client entity method call (EntityMessageHandler, libclient+0x94bbf0):
    msg id 0xC0 | index (index < 0x3f), **var8** length (confirmed: a var16 length desyncs the
    bundle), then entity id u32 (no entity pre-selected), then args."""
    payload = struct.pack("<I", entity_id) + args
    return _entity_msg(int(os.environ.get("METHOD_BASE", "0x80"), 0) | index, payload)
def parse_client_bundle(pkt):
    """Split a decrypted client packet into [(msg_id, payload)] (stops at unknown ids).
    Footer layout: [seq u32 if 0x40][acks u32 * n][nAcks u8 if 0x04]."""
    if len(pkt) < 2:
        return []
    flags = struct.unpack("<H", pkt[:2])[0]
    end = len(pkt)
    if flags & 0x0004:
        end -= 1 + 4 * pkt[-1]
    if flags & 0x0040:
        end -= 4
    i, out = 2, []
    while i < end:
        mid = pkt[i]
        i += 1
        if mid not in _BASEAPP_EXT_MSGS:
            out.append((mid, pkt[i:end]))
            break
        ln = _BASEAPP_EXT_MSGS[mid]
        if ln is None:
            ln = struct.unpack_from("<H", pkt, i)[0]
            i += 2
        out.append((mid, pkt[i:i + ln]))
        i += ln
    return out
def avatar_create_messages(map_id=None, char_type=None, name=None, entity=None, outfit=None, pos=None):
    """Tutorial route: hand the client to a battle Avatar (client type 43).
    PlayerAvatar.onBecomePlayer -> MapLoader.onHandshake -> loadMap(currentMapID) loads the map
    itself (const.DTS_TUTORIAL_MAP = 701); PlayerAvatar.prerequisites only needs a scene, so the
    player can enter once the map is up. Returns createBasePlayer + createCellPlayer messages."""
    import pickle as _pk
    D = bwdefs.Defs()
    name = (name or os.environ.get("CBP_NAME", "GuestLocal")).encode()
    gid = account_link.current_gid()
    map_id = int(map_id or os.environ.get("AVATAR_MAP", "701"))
    char_type = int(char_type or os.environ.get("AVATAR_CHAR", "30001"))
    ov = {
        "playerUUID": bwdefs.blob(bytes(range(16))),
        "playerName": bwdefs.blob(name), "identifierName": bwdefs.blob(name),
        "baseNickname": bwdefs.blob(name), "gid": struct.pack("<Q", gid),
        "currentMapID": struct.pack("<i", map_id),
        # characterType: 0 -> characterInfo None (GENDER); 10001 has no dts_model_path on BG maps;
        # 20001 (dataosha_male) loads 35-80s on LDPlayer > 40s inactivity; 30001 bot_base loads in 1.4s
        "baseCharacterType": struct.pack("<I", char_type),
        "msHttpAP": bwdefs.blob(_pk.dumps((LOCAL_SERVER_IP, 443, 80), protocol=2)),
    }
    if outfit is not None:     # base prop; the .def default (2, female) mismatched a male character
        ov["dtsAppearanceGender"] = struct.pack("<i", current_gender())
    log_b, log_c = [], []
    ent = entity or os.environ.get("AVATAR_ENTITY", "Avatar")
    import json as _json
    types_ = _json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "client_entity_types.json")))
    base = bwdefs.stream_for(D, ent, ov, log_b)
    # campType FIXED_DICT(camp u8, legionGID u64, teamID u64, campWarID u8); camp 0 is invalid
    # (camp_utils.isEnemy KeyError 0). CampType.AvatarSolo = 30.
    camp = int(os.environ.get("AVATAR_CAMP", "30"))
    cell_ov = {"mapID": struct.pack("<i", map_id), "characterType": struct.pack("<I", char_type),
               "gender": struct.pack("<i", hero_rules.hero_gender(char_type)),
               "campType": struct.pack("<BQQB", camp, 0, int(os.environ.get("AVATAR_TEAM", "1")), 0)}
    if ent == "BattleGroundAvatar":
        # Full health from creation: hp/maxHp were only sent on landing (zone._on_play), so the HUD
        # health bar was empty on the island, on the plane and in the fall (2026-11-30).
        try:
            from battle.zone.safe_zone import _load_zone_config
            hp = int(_load_zone_config()["player_hp"])
        except Exception:
            hp = 100
        cell_ov["hp"] = struct.pack("<i", hp)
        cell_ov["maxHp"] = struct.pack("<i", hp)
    # iAirWar equipment: the client tests `x is not None` then indexes ['itemID'] / ['active'],
    # so "nothing equipped" must be None, not the PYTHON fallback {} (UIPanelAirWar KeyErrors).
    # NOTE: currEquipDtsParagliding uses len(), so it stays {} (the default).
    _none = bwdefs.blob(_pk.dumps(None, protocol=2))
    for _p in ("curJetBag", "curJetBagCooler", "curJetBagStabilizer", "curRocketShose",
               "jumpRobotCombinationInfo"):
        cell_ov.setdefault(_p, _none)
    # Spawn with no weapon selected. Fist 1301 selects the first-person hand
    # mesh during onPlayerInitFinish. That mesh is not in the phone preload
    # (dlcfps/weapon/component/fp/hand/hand.gim), doChangeColdWeapon raises,
    # and the process then dies on a bad sequence length.
    if "hp" in cell_ov:
        cell_ov.setdefault("actualHP", cell_ov["hp"])
    cell_ov.setdefault("dtsWeapon3", struct.pack("<i", 0))
    cell_ov.setdefault("dtsWeapon5", struct.pack("<i", 0))
    cell_ov.setdefault("dtsCurWeapon", struct.pack("<i", 0))
    # BattleGroundAvatar.fpsMode (ALL_CLIENTS BOOL): client high-FPS path in match.
    if os.environ.get("MATCH_FPS_MODE", "on") != "off":
        cell_ov["fpsMode"] = b"\x01"
    # Equipped lobby outfit in the match: the same ARRAY<INT32> lists as the Athlete (ALL_CLIENTS
    # cell props on BattleGroundAvatar). OUTFIT_IN_MATCH=off sends the .def defaults (no outfit).
    if outfit is not None and os.environ.get("OUTFIT_IN_MATCH", "on") != "off":
        for kind, prop in (("body", "dtsBodyAppearanceList"), ("wear", "dtsWearableAppearanceList")):
            # Weapon, vehicle and item skin lists stay empty on the match avatar.
            # refreshGunID2AppearanceIDDict / refreshBattlegroundPropID2AppearanceIDDict
            # call .get on those arrays, the client raises AttributeError, and boarding
            # the plane then fails because enterWorld never finished.
            ids = [int(i) for i in getattr(outfit, kind, []) or []]
            if ids:
                cell_ov[prop] = struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", i) for i in ids)
        if int(getattr(outfit, "aircraft", 0) or 0):     # show aircraft skin (ALL_CLIENTS cell prop)
            cell_ov["dtsShowAircraftAppearanceID"] = struct.pack("<i", int(outfit.aircraft))
        if int(getattr(outfit, "jetwings", 0) or 0):     # glider (BattleGroundAvatar.lastJetWingsID)
            cell_ov["lastJetWingsID"] = struct.pack("<i", int(outfit.jetwings))
        # The match model is dressed from the equipment slots, not the lists above:
        # iDtsEquip.curr_equip_parts = equip_utils.getCurrentEquipPartsFromEquips(
        #   [dtsHelmet, dtsVest, dtsPackage, cloth0, cloth1, cloth3..6], ...). A clothing skin is its
        # own battle prop (hall PROP_TYPE.PROP_ITEM_ID == item id, e.g. 111900), so each worn item goes
        # into its slot (extract/appearance_slots.json: item -> ["wear", "cloth0", gender]).
        slots = json.load(open(os.path.join(os.fspath(EXTRACT_DIR),
                                            "appearance_slots.json"), encoding="utf-8"))["items"]
        for i in getattr(outfit, "wear", []) or []:
            rule = slots.get(str(int(i)))
            if rule and rule[0] == "wear" and str(rule[1]).startswith("cloth"):
                cell_ov[rule[1]] = struct.pack("<i", int(i))
    cell = bwdefs.stream_for(D, ent, cell_ov, log_c, props=D.cell_own_client_props(ent))
    eid = int(os.environ.get("AVATAR_ID", "10003"))
    cbp = struct.pack("<IH", eid, types_.index(ent)) + base
    x, y, z = pos if pos is not None else (float(v) for v in os.environ.get("AVATAR_POS", "0,0,0").split(","))
    ccp = struct.pack("<II", int(os.environ.get("CCP_SPACE", "1")), 0) + struct.pack("<3f", x, y, z) \
        + struct.pack("<3f", 0.0, 0.0, 0.0) + cell
    print(f"[*] {ent} (type {types_.index(ent)}) streams: base {len(log_b)} props {len(base)}B, cell {len(log_c)} props {len(cell)}B, map {map_id}")
    return (b"\x05" + struct.pack("<H", len(cbp)) + cbp,
            b"\x06" + struct.pack("<H", len(ccp)) + ccp)
_ATHLETE_STREAM = None
def _encode_pkg_items(bwdefs, items, capacity, with_weight=False):
    """Wire-encode DTS_ROS2_*_PACKAGE3 / appearance package itemList FIXED_DICT."""
    import pickle as _pk
    def _item(it):
        uid = it.get("uuid") or bytes([it["itemID"] & 0xFF]) + os.urandom(15)
        info = it.get("info", {})
        return (bwdefs.blob(uid) + struct.pack("<ii", int(it["itemID"]), int(it.get("number", 1)))
                + bwdefs.blob(_pk.dumps(info, protocol=2)))
    body = struct.pack("<I", len(items)) + b"".join(_item(i) for i in items)
    body += bwdefs.blob(_pk.dumps({}, protocol=2))  # layoutInfo
    body += struct.pack("<I", int(capacity))
    if with_weight:
        body += struct.pack("<I", 0)
    return body
def _all_appearance_ids():
    """Every appearance/skin prop id of the client's hall-prop table (extract/hall_props.json)."""
    return item_catalog.all_appearance_ids()
def _all_emoji_ids():
    try:
        d = json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "hall_props.json")))
        return list(d.get("by_type", {}).get("EmojiType", []))
    except Exception:
        return []
def _all_action_ids():
    try:
        d = json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "hall_props.json")))
        by_type = d.get("by_type", {})
        suit_ids = list(by_type.get("InGameActionSuitAppearanceType", [])) if _env_on("UNLOCK_ACTION_SUITS") else []
        return list(by_type.get("InGameActionAppearanceType", [])), suit_ids
    except Exception:
        return [], []
def _encode_appearance_pkg(bwdefs, ids, capacity):
    """DTS_APPEARANCE_PACKAGE3: itemList, itemsList(PYTHON array), layoutInfo, _packageCapacity.
    itemList elements are ITEM_DATA3 {uuid BLOB, itemID INT32, number INT32, info PY_DICT}
    (extract/entities_out/640_ea6b2959.bin). `ids` holds prop ids (count 1) or (prop id, count)
    pairs; an item with count <= 0 is not sent."""
    import pickle as _pk
    pairs = [(int(i[0]), int(i[1])) if isinstance(i, (tuple, list)) else (int(i), 1) for i in ids]
    pairs = [(i, n) for i, n in pairs if n > 0]
    items = b"".join(
        bwdefs.blob(os.urandom(16)) + struct.pack("<ii", i, n) + bwdefs.blob(_pk.dumps({"ex_tm": 0}, protocol=2))
        for i, n in pairs)
    return (struct.pack("<I", len(pairs)) + items + struct.pack("<I", 0)
            + bwdefs.blob(_pk.dumps({}, protocol=2)) + struct.pack("<I", int(capacity)))
def _item_counts(items):
    """{prop id: count} from state items [{"prop_id", "number"?}]; a missing number is 1
    (this server's local state keeps ids only), rows of the same prop add up, 0 is dropped."""
    return economy_tx.item_counts(items)
def _parse_seed_items(env_key):
    """ATHLETE_SEED_ITEMS=itemId[:count][,itemId[:count]...] -> [{itemID, number}, ...]"""
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return []
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            iid, n = part.split(":", 1)
            out.append({"itemID": int(iid), "number": int(n)})
        else:
            out.append({"itemID": int(part), "number": 1})
    return out
ACCOUNTS_FILE = os.fspath(_ACCOUNTS_PATH)
_accounts.PATH = ACCOUNTS_FILE
MALL_MAX_NUM = 99
def is_new_account():
    if os.environ.get("FORCE_NEW_ACCOUNT", "0") == "1":
        return True
    linked = account_link.current()
    if linked:                                     # RoS_Server account is the source of truth
        return bool(linked["is_new"])
    if os.environ.get("TEST_ACCOUNT_NAME"):        # fixed test account: always existing
        return False
    accs = load_accounts()
    acc = accs.get("default")
    if not acc or not acc.get("name"):
        return True
    return False
def get_account_portrait():
    """FilePicker file id of the player's uploaded avatar ("" = built-in by character type)."""
    linked = account_link.current()
    if linked and linked.get("portrait") is not None:
        return linked["portrait"]
    v = load_accounts().get(_portrait_key())
    return v if isinstance(v, str) else ""
def portrait_file_id():
    """Portrait file id for UIMain's profile avatar. This build has no built-in portrait images
    ('""' loads ui/images/avatar/portrait/<char>_on.png, which is missing: ImageView stays 0x0), '' makes
    the client look the photo up by gid, '0' is ignored. An id of 16+ characters is downloaded through
    FilePicker (/file/<id>, served by RoSHTTPHandler from server/portraits/) and cached on the device."""
    p = (get_account_portrait() or "").strip()
    if not p or p in ("0", "None", "null"):
        return os.environ.get("PORTRAIT_BUILTIN", "rosdefaultportrait01")   # -> portraits/default.png
    return p
def avatar_image(fid):
    """(content_type, bytes, source) for a FilePicker /file/<fid> download. Only ids are stored;
    the image comes from, in order: an upload saved in server/portraits/<fid>.png|.jpg; the
    RoS_Server asset library, kind "avatar", key <fid> (the default placeholder id looks up the
    built-in avatar of the character type, key <char_type>); else server/portraits/default.png."""
    pdir = os.fspath(PORTRAITS_DIR)
    for ext, ctype in ((".png", "image/png"), (".jpg", "image/jpeg")):
        path = os.path.join(pdir, fid + ext)
        if fid and os.path.isfile(path):
            with open(path, "rb") as f:
                return ctype, f.read(), os.path.basename(path)
    default_id = os.environ.get("PORTRAIT_BUILTIN", "rosdefaultportrait01")
    key = str(get_account_char()) if fid == default_id else fid
    found = account_link.asset_image("avatar", key)
    if found:
        return found[0], found[1], f"asset avatar/{key}"
    with open(os.path.join(pdir, "default.png"), "rb") as f:
        return "image/png", f.read(), "default.png"
def _portrait_sync_call():
    """Client Athlete.onSetPortrait(STRING fileID); must run after PlayerAthlete exists."""
    if os.environ.get("PORTRAIT_SYNC", "on") == "off":
        return b""
    return athlete_method("onSetPortrait", _bw_blob(portrait_file_id().encode()))
_LEVEL_EXP = None
_EXP_GRANT_DONE = False
def account_level():
    """(level, exp inside that level) of the lobby badge and exp bar. RoS_Server's profile level when
    linked, else saved_accounts.json "level:<gid>" ({"level", "exp"}, created with ATHLETE_LEVEL / 0 so it
    can be edited). The client keeps dtsLevel / dtsExp in childBaseClientPropertyList, which the gateway
    cannot send (stream bug), so they are set after enterHall with onAddDtsExp. The exp bar is
    dtsExp / ExpLevelTable[level].levelExp (extract/level_exp.json, levels 1..300)."""
    global _LEVEL_EXP
    if _LEVEL_EXP is None:
        here = _SERVER_DIR
        _LEVEL_EXP = {int(k): v for k, v in json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "level_exp.json"))).items()}
    key = "level:" + str(account_link.current_gid())
    v = load_accounts().get(key)
    if not isinstance(v, dict):
        v = {"level": int(os.environ.get("ATHLETE_LEVEL", "1")), "exp": 0}
        save_account(key, v)
    level, exp = int(v.get("level", 1)), int(v.get("exp", 0))
    profile = account_link.get_profile() if account_link.current() else None
    if profile and profile.get("level"):
        level = int(profile["level"])
    level = min(max(level, 1), max(_LEVEL_EXP))
    return level, min(max(exp, 0), _LEVEL_EXP[level] - 1)
def _level_sync_call():
    """Client Athlete.onAddDtsExp(INT32 dtsExp, INT32 dtsLevel, BOOL newLevelup): sets the level badge
    and exp bar (iDtsLevelSystem.onAddDtsExp -> UIMain.updateLevel). Match exp queued in
    profile_screens.PENDING_EXP is added first; newLevelup is True when it crossed a level (popup)."""
    level, exp = account_level()
    gained = profile_screens.PENDING_EXP.pop(str(account_link.current_gid()), 0)
    global _EXP_GRANT_DONE
    if not _EXP_GRANT_DONE and int(os.environ.get("EXP_GRANT", "0")) > 0:
        _EXP_GRANT_DONE = True                       # test knob: one grant per gateway start
        gained += int(os.environ["EXP_GRANT"])
    up = False
    if gained:
        level, exp, up = profile_screens.add_exp(level, exp, gained, _LEVEL_EXP)
        save_account("level:" + str(account_link.current_gid()), {"level": level, "exp": exp})
        print(f"      [BASEAPP] match exp +{gained} -> level {level} exp {exp} levelup={up}")
    return athlete_method("onAddDtsExp", struct.pack("<iib", exp, level, 1 if up else 0))
RECENT_GOT_LIMIT = 20
def _merge_recent_got(existing, props):
    seen, merged = set(), []
    for prop_id in list(props) + list(existing or []):
        pid = int(prop_id)
        if pid in seen:
            continue
        seen.add(pid)
        merged.append(pid)
        if len(merged) >= RECENT_GOT_LIMIT:
            break
    return merged
def _resolve_recent_got(state):
    """recentGotPropIDList for Depot > Recent: saved list, else newest owned appearance items."""
    if not state:
        return []
    appearance = set(_all_appearance_ids())
    recent = [int(x) for x in (state.get("recent_got") or []) if int(x) in appearance]
    if not recent:
        outfit = state.get("outfit") or {}
        if isinstance(outfit, dict):
            recent = [int(x) for x in (outfit.get("recent_got") or []) if int(x) in appearance]
    if recent:
        return recent[:RECENT_GOT_LIMIT]
    seen, out = set(), []
    for row in reversed(state.get("items") or []):
        pid = int(row["prop_id"] if isinstance(row, dict) else row)
        if pid in seen or pid not in appearance:
            continue
        seen.add(pid)
        out.append(pid)
        if len(out) >= RECENT_GOT_LIMIT:
            break
    return out
def _ticket_balances_from_state(state):
    """Map ticket currency id -> balance from LOGIN_STATE / local_state currencies dict."""
    out = {}
    for k, n in ((state or {}).get("currencies") or {}).items():
        try:
            out[int(k)] = int(n)
        except (TypeError, ValueError):
            continue
    return out
def vip_claimed():
    """{type: set(levels)} of VIP rewards this account has claimed (saved_accounts.json)."""
    v = load_accounts().get(_vip_key()) or {}
    return {int(t): {int(lv) for lv in lvs} for t, lvs in (v.get("claimed") or {}).items()}
def save_vip_claimed(claimed):
    save_account(_vip_key(), {"claimed": {str(t): sorted(lvs) for t, lvs in claimed.items()}})
def get_account_gender():
    """Hall appearance gender (dtsAppearanceGender: 1 male, 2 female) and the body parts
    (face/hair...) remembered for each gender: (gender, {"1": [...], "2": [...]})."""
    v = load_accounts().get(_gender_key()) or {}
    g = int(v.get("gender", os.environ.get("ATHLETE_GENDER", "1")))
    return (g if g in (1, 2) else 1), dict(v.get("body") or {})
def set_account_gender(gender, body_by_gender):
    save_account(_gender_key(), {"gender": int(gender), "body": body_by_gender})
def get_meet():
    """What the player saved on My Page (signature, tags, photos, gender) in saved_accounts.json."""
    v = load_accounts().get(_meet_key())
    return v if isinstance(v, dict) else {}
def meet_info_for(gid):
    """TanTanService/requestMyInfo Data. Only the logged-in player's card is known here; any other
    gid gets GID 0, which the client shows as a player without a Seek card (processNoTanTan)."""
    own = account_link.current_gid()
    try:
        gid = int(gid)
    except (TypeError, ValueError):
        gid = own
    if own is None or gid != int(own):
        return profile_screens.meet_user_info(0, "", hero_rules.MALE_HERO, 1, "")
    frame = int((session_state.LOGIN_STATE or {}).get("head_frame") or get_local_head_frame() or 0)
    return profile_screens.meet_user_info(gid, get_account_name(), get_account_char(), current_gender(),
                                          portrait_file_id(), frame, get_meet())
def set_account_portrait(file_id):
    save_account(_portrait_key(), file_id)         # local copy (works without RoS_Server)
    linked = account_link.current()
    if linked and not account_link.set_portrait(file_id):
        print(f"      [ACC-LINK] portrait '{file_id}' not saved to RoS_Server")
        # get_account_portrait() prefers the cached link: without this the old avatar came back.
        linked["portrait"] = file_id
def _child_props_with_portrait(D, portrait):
    """childBaseClientPropertyList (ARRAY of one FIXED_DICT): defaults + portrait + game-clock
    times. signAwardTime = now means "signed in today": iDtsSignin.onCheckEnterSignInUI opens
    the sign-in popup (UIDtsSign) when checkDtsSigninNotSameDay() and signAwardLevel < max,
    and with no sign-in data served that popup is an empty mask that blocks the lobby."""
    now = int(athlete_requests.game_now())
    times = {"signAwardTime": struct.pack("<q", now), "signAwardRefreshTime": struct.pack("<q", now + 86400),
             "luckySeasonEndTime": struct.pack("<i", now + 30 * 86400),
             "luckyRoundRefreshTime": struct.pack("<i", now + 21600),
             "luckyRoundCloseTime": struct.pack("<i", now + 172800)}
    for prop, ttext, _flags, _owner in D.base_client_props("Athlete"):
        if prop == "childBaseClientPropertyList":
            t = D.resolve(ttext)
            fields = t[1][1]
            elem = b"".join(bwdefs.blob(portrait.encode()) if name == "portrait"
                            else times.get(name) or bwdefs.encode_default(sub, fdef) for name, sub, fdef in fields)
            # ARRAY <size> 1: a fixed-size sequence has no count on the wire (bwdefs.default_value).
            # The old u32 count shifted every later property by 4 bytes: EOFError in the client's
            # base stream, missing Athlete attributes and a lobby that never loads once a player
            # has an uploaded avatar.
            fixed = len(t) > 2 and t[2]
            return (b"" if fixed else struct.pack("<I", 1)) + elem
    return None
def _month_supply_shown_flag():
    """INT32 for childClientPropertyList2.hasAlreadyShowMonthSupply.

    Client treats non-zero as "monthly Supreme push already shown". We persist True via
    setHasAlreadyShowMonthSupply and echo 1 at next login (probe: flag, not month id).
    """
    return 1 if (load_accounts().get("supply_month_push") or {}).get("shown") else 0
def _encode_child_client_property_list2(D, *, month_shown=0):
    """childClientPropertyList2 ARRAY[1] FIXED_DICT with hasAlreadyShowMonthSupply overridden."""
    for prop, ttext, _flags, _owner in D.base_client_props("Athlete"):
        if prop != "childClientPropertyList2":
            continue
        t = D.resolve(ttext)
        fields = t[1][1]
        parts = []
        for name, sub, fdef in fields:
            if name == "hasAlreadyShowMonthSupply":
                parts.append(struct.pack("<i", int(month_shown)))
            else:
                parts.append(bwdefs.encode_default(sub, fdef))
        # ARRAY <size> 1 is fixed-size: no u32 count on the wire (same as childBaseClientPropertyList).
        # A count here shifts every later Athlete property by 4 bytes; the client then drops them
        # (christmas2021NewBell, baseLevel, ...) and enterHall fails back to the PLAY screen.
        fixed = len(t) > 2 and t[2]
        return (b"" if fixed else struct.pack("<I", 1)) + b"".join(parts)
    return None
SIGNIN_AWARDS = [200027, 203011, 200012, 203012, 291210]
def _first_login_today():
    """enterHall(BOOL firstLoginToday): True makes UIMgr.enterHallUI run the login popups
    (daily sign-in UIDtsSign, recruit/recall, weekly supply push, ...). The sign-in popup needs
    childBaseClientPropertyList, which cannot be sent yet, and then blocks the lobby as an
    empty mask. HALL_POPUPS: off (default) / daily (first login per game day) / on."""
    mode = os.environ.get("HALL_POPUPS", "off")
    if mode == "on":
        return b"\x01"
    if mode == "daily":
        import time as _t
        day = _t.strftime("%Y-%m-%d", _t.gmtime(athlete_requests.game_now()))
        if (load_accounts().get("login_day") or {}).get("day") != day:
            save_account("login_day", {"day": day})
            return b"\x01"
    return b"\x00"
PROFILE_REQUESTS = {"requireRecordData", "requireBaseInfo", "queryPersonalInfo", "queryPersonalSpaceLikeCnt",
                    "queryCreditStatus", "queryCreditScore", "requireCreditReward"}
MAIL_REQUESTS = {"requestMails", "requestMailDetail", "getAwardFromMail", "deleteMail", "delMails"}
RANK_REQUESTS = {"requireRankList", "requireRankInfo", "updatePlayerLBSData", "requestLBSRankList",
                 "requestLBSPlayerRank"}
def get_account_name():
    linked = account_link.current()
    if linked and not linked["is_new"]:
        return linked["nickname"]
    if os.environ.get("TEST_ACCOUNT_NAME"):
        return os.environ["TEST_ACCOUNT_NAME"]
    accs = load_accounts()
    acc = accs.get("default", {})
    return acc.get("name", os.environ.get("CBP_NAME", "GuestLocal"))
def _local_bans():
    """uids banned without the RoS_Server backend: one per line in server/banned_uids.txt (# comments)."""
    try:
        with open(control_path("banned_uids.txt"), encoding="utf-8") as f:
            return {ln.split("#", 1)[0].strip() for ln in f} - {""}
    except OSError:
        return set()
_LOGIN_UID_FILE = DATA_DIR / "latest_login_uid.txt"


def remember_login_uid(uid):
    """Keep the Mercury uid next to the runtime data so a restarted gateway can resume the lobby."""
    uid = str(uid or "").strip()
    if not uid.isdigit():
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _LOGIN_UID_FILE.write_text(uid + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[ACC-LINK] could not remember login uid ({exc})")


_SERVER_SEQ_FILE = DATA_DIR / "server_seq.txt"


def remember_server_seq(seq):
    """Next reliable BaseApp sequence. A restarted gateway must not start again at 0:
    the client already ran those numbers and drops them without applying the call."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _SERVER_SEQ_FILE.write_text(str(int(seq)) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"[BASEAPP] could not remember server seq ({exc})")


def saved_server_seq():
    try:
        raw = _SERVER_SEQ_FILE.read_text(encoding="utf-8").strip()
        seq = int(raw)
    except (OSError, ValueError):
        return None
    return seq if seq >= 0 else None


def saved_login_uid():
    try:
        uid = _LOGIN_UID_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return uid if uid.isdigit() else None


def bind_login_state():
    """Load the linked or local account into LOGIN_STATE (same merge as createBasePlayer)."""
    session_state.LOGIN_STATE = account_link.get_state() if account_link.current() else None
    local = local_state()
    if session_state.LOGIN_STATE is None:
        session_state.LOGIN_STATE = local
        session_state.LOGIN_STATE["head_frame"] = get_local_head_frame()
        session_state.LOGIN_STATE["identify_tag"] = int(load_accounts().get(_local_identify_tag_key()) or 0)
        session_state.LOGIN_STATE["nameplate"] = int(load_accounts().get(_local_nameplate_key()) or 0)
        session_state.LOGIN_STATE["chat_bubble"] = int(load_accounts().get(_local_chat_bubble_key()) or 0)
    elif local.get("outfit"):
        # Linked API outfit wins for wear/body (empty lists clear stale starter clothes that hang
        # hall ModelDisplay). Skin lists must NOT be wiped by empty API fields — that dropped
        # gun/vehicle/item skins and spawned LandCar as characterType=1 (2026-12-01).
        session_state.LOGIN_STATE["outfit"] = _merge_linked_outfit(local.get("outfit") or {},
                                                     session_state.LOGIN_STATE.get("outfit") or {})
    if session_state.LOGIN_STATE is not None:
        if not session_state.LOGIN_STATE.get("identify_tag"):
            session_state.LOGIN_STATE["identify_tag"] = int(load_accounts().get(_local_identify_tag_key()) or 0)
        if not session_state.LOGIN_STATE.get("nameplate"):
            session_state.LOGIN_STATE["nameplate"] = int(load_accounts().get(_local_nameplate_key()) or 0)
        if not session_state.LOGIN_STATE.get("chat_bubble"):
            session_state.LOGIN_STATE["chat_bubble"] = int(load_accounts().get(_local_chat_bubble_key()) or 0)
        if local.get("recent_got") and not session_state.LOGIN_STATE.get("recent_got"):
            session_state.LOGIN_STATE["recent_got"] = local["recent_got"]
        session_state.LOGIN_STATE["recent_got"] = _resolve_recent_got(session_state.LOGIN_STATE)
    return session_state.LOGIN_STATE


def resume_linked_login():
    """Restore the last Mercury account after this process starts under an already-open client.

    The BaseApp channel survives a gateway restart (the Blowfish key is on disk) but the
    Athlete was created by the previous process. Without this, equip, unload, gender and
    suit calls are decrypted and then ignored.
    """
    uid = saved_login_uid()
    if not uid:
        return False
    if str(account_link.login_gid() or "") != uid:
        account_link.note_login(uid)
        if account_link.enabled() and account_link.current() is None:
            account_link.resolve(uid)
    if session_state.LOGIN_STATE is None:
        bind_login_state()
    return session_state.LOGIN_STATE is not None


def link_login(username, ip_address):
    """Resolve the RoS_Server account for a Mercury login. Returns False if the account may not play."""
    uid = account_link.note_login(username)
    remember_login_uid(uid)
    if uid and uid in _local_bans():
        print(f"[ACC-LINK] uid={uid} is in banned_uids.txt: login refused")
        return False
    if not account_link.enabled():
        return True
    linked = account_link.resolve(uid, ip_address)
    if not linked:
        return True                                # API down: keep playing on local accounts
    if not linked["can_play"]:
        print(f"[ACC-LINK] {linked['username']} is {linked['status']}: login refused")
        return False
    account_link.touch(uid)
    test_name = os.environ.get("TEST_ACCOUNT_NAME")
    if linked["is_new"] and test_name:
        # Fixed test account: skip the in-game character screen, as before the link existed.
        char = hero_rules.normalize_hero(os.environ.get("ATHLETE_CHAR", str(hero_rules.MALE_HERO)))
        if not account_link.set_character(test_name, char):
            account_link.set_character(f"{test_name}_{uid[-4:]}", char)
    return True
def get_account_char():
    linked = account_link.current()
    if linked and linked.get("char_type") is not None:
        char = linked["char_type"]
    else:
        acc = load_accounts().get("default", {})
        char = acc.get("char_type", os.environ.get("ATHLETE_CHAR", str(hero_rules.MALE_HERO)))
    # Only the normal male/female heroes are player bodies. Saved 10001/10002 (no hall model),
    # 30001 (bot_base robot) or any unknown type becomes the hero of the saved gender.
    return hero_rules.normalize_hero(char, get_account_gender()[0])
GENDER_CHAR = hero_rules.GENDER_HERO
def current_gender():
    """dtsAppearanceGender: the gender of the normal hero the account plays."""
    return hero_rules.hero_gender(get_account_char())
def set_account_char(char_type):
    """Store the (normal hero) character type locally and on RoS_Server (keeps the nickname)."""
    char_type = hero_rules.normalize_hero(char_type, get_account_gender()[0])
    acc = load_accounts().get("default") or {}
    acc["char_type"] = int(char_type)
    save_account("default", acc)
    if account_link.current() and not account_link.set_character(get_account_name(), int(char_type)):
        print(f"      [ACC-LINK] character type {char_type} not saved to RoS_Server")
def build_custom_room_info(room_name, creator_name, gid, map_id=1, team_size=4):
    import pickle
    b = bwdefs.blob(room_name.encode())
    b += bwdefs.blob(creator_name.encode())
    b += bwdefs.blob(b"US")
    b += struct.pack("<Q", gid)
    b += b"\x00"
    b += struct.pack("<i", 1001)
    b += struct.pack("<i", team_size)
    b += struct.pack("<i", 1)
    member_b = bwdefs.blob(creator_name.encode()) + struct.pack("<Q", gid) + bwdefs.blob(b"US")
    b += struct.pack("<I", 1) + member_b
    b += bwdefs.blob(pickle.dumps({}, protocol=2))
    b += b"\x00"
    b += struct.pack("<I", 0)
    b += struct.pack("<i", map_id)
    b += b"\x00"
    return b
HALL_TEAM_MAP_GROUP = 1   # const.DtsMapBaseType.MAP_4K (client default, map 700)
def hall_theme_id(saved=None):
    """Lobby theme (hall background) prop id for the player logging in: the saved one, else
    const.DEFAULT_HALL_THEME_ID 270000 (env HALL_THEME_ID). 0 must never be sent (no theme data)."""
    if saved is None:
        saved = ((session_state.LOGIN_STATE or {}).get("outfit") or {}).get("theme")
    return int(saved or 0) or int(os.environ.get("HALL_THEME_ID", "270000"))
def login_yuanbao():
    return economy_wallet.login_yuanbao(session_state.LOGIN_STATE)
def _seed_currencies():
    """ATHLETE_SEED_CURRENCY ("1:10000") -> [(currency id, amount)]."""
    return economy_wallet.seed_currencies()
def _seed_ticket_count():
    """Supply tickets for an account with no saved ticket balance. Default 0."""
    return economy_wallet.seed_ticket_count()
def login_gold():
    """Coins (currency 1): RoS_Server balance ("currencies": {"1": n}) when the login state
    carries it, else the ATHLETE_SEED_CURRENCY value (0 if not seeded)."""
    return economy_wallet.login_gold(session_state.LOGIN_STATE)
LIST_PROPS = {"body": ("dtsBodyAppearanceList", "dtsShowBodyAppearanceList"),
              "wear": ("dtsWearableAppearanceList", "dtsShowWearableAppearanceList"),
              "weapon": ("dtsWeaponAppearanceList", "dtsShowWeaponAppearanceList"),
              "vehicle": ("dtsVehicleAppearanceList", "dtsShowVehicleAppearanceList"),
              "bgprop": ("dtsBattlegroundPropAppearanceList", "dtsShowBattlegroundPropAppearanceList")}
LIST_METHODS = {"body": ("onUpdateDtsBodyAppearanceList", "onUpdateDtsShowBodyAppearanceList"),
                "wear": ("onUpdateDtsWearableAppearanceList", "onUpdateDtsShowWearableAppearanceList"),
                "weapon": ("onUpdateDtsWeaponAppearanceList", "onUpdateDtsShowWeaponAppearanceList"),
                "vehicle": ("onUpdateVehicleAppearanceList", "onUpdateDtsShowVehicleAppearanceList"),
                "bgprop": ("onUpdateBattlegroundPropAppearanceList", "onUpdateDtsShowBattlegroundPropAppearanceList")}
SINGLE_PROPS = {"jetwings": "dtsJetWingsAppearanceID", "aircraft": "dtsShowAircraftAppearanceID"}
SINGLE_METHODS = {"jetwings": "onUpdateDtsJetWingsAppearanceID", "aircraft": "onUpdateDtsShowAircraftAppearanceID"}
_OUTFIT_KEEP_LOCAL_IF_API_EMPTY = (
    "weapon", "vehicle", "bgprop", "hall_vehicle", "out_weapon",
    "show_weapon", "show_vehicle", "show_bgprop", "aircraft", "jetwings", "theme",
)
def _outfit_field_empty(value):
    if value is None:
        return True
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    if isinstance(value, (int, float)):
        return int(value) == 0
    if isinstance(value, str):
        return not value.strip()
    return False
def _merge_linked_outfit(local_outfit, api_outfit):
    """API wins overall; keep local gun/vehicle/item skins when API sends empty lists."""
    local_outfit = dict(local_outfit or {})
    api_outfit = dict(api_outfit or {})
    merged = {**local_outfit, **api_outfit}
    for key in _OUTFIT_KEEP_LOCAL_IF_API_EMPTY:
        if key not in local_outfit:
            continue
        if _outfit_field_empty(api_outfit.get(key)) and not _outfit_field_empty(local_outfit.get(key)):
            merged[key] = local_outfit[key]
    return merged
def athlete_create_message():
    """createBasePlayer for the hall player: Athlete (client type 56), all 720 BASE_AND_CLIENT
    props in .def parse order (bwdefs.py), defaults + identity overrides."""

    D = bwdefs.shared()    # .def parse + default encodings once per process; overrides are per call
    bind_login_state()
    try:
        import modules.events.christmas as christmas
        christmas.apply(session_state.LOGIN_STATE)
    except Exception as exc:
        print(f"      [BASEAPP] christmas login skipped: {exc!r}")
    new_user = is_new_account()
    raw_name = "" if new_user else get_account_name()
    name = raw_name.encode() if raw_name else b""
    gid = account_link.current_gid()
    seed = _parse_seed_items("ATHLETE_SEED_ITEMS")
    cap = int(os.environ.get("ATHLETE_PKG_CAPACITY", "64"))
    char_type = get_account_char()
    ov = {
        "playerUUID": bwdefs.blob(bytes(range(16))),
        "playerName": bwdefs.blob(name), "identifierName": bwdefs.blob(name),
        "baseNickname": bwdefs.blob(name), "gid": struct.pack("<Q", gid),
        "baseLevel": struct.pack("<i", account_level()[0]),
        "hostID": struct.pack("<i", 10001),
        "msHttpAP": bwdefs.blob(__import__("pickle").dumps((LOCAL_SERVER_IP, 443, 80), protocol=2)),
        "canCreateRoom": struct.pack("<b", int(os.environ.get("ATHLETE_CAN_CREATE_ROOM", "1"))),
        "needNormalRoomTip": struct.pack("<b", 0),
        "needOBRoomTip": struct.pack("<b", 0),
        "baseCharacterType": struct.pack("<I", char_type),
        "dtsAppearanceGender": struct.pack("<i", current_gender()),
        "freeYuanbao": struct.pack("<q", login_yuanbao() if session_state.LOGIN_STATE is not None
                                   else int(os.environ.get("ATHLETE_FREE_YUANBAO", "0"))),
        "payYuanbao": struct.pack("<q", 0 if session_state.LOGIN_STATE is not None
                                  else int(os.environ.get("ATHLETE_PAY_YUANBAO", "0"))),
        **({"dtsAppearancePackage": _encode_appearance_pkg(bwdefs, _all_appearance_ids(), 20000)}
           if os.environ.get("UNLOCK_ALL", __import__("core.config", fromlist=["unlock_all"]).unlock_all()) == "stream" else {}),
        "dtsRos2RepertoryPackage": _encode_pkg_items(bwdefs, seed, cap),
        "dtsRos2BattleItemPackage": _encode_pkg_items(bwdefs, seed, cap, with_weight=True),
        "dtsRos2EquipBarPackage": _encode_pkg_items(bwdefs, seed[:7], 7),
        "dtsRos2DfdBattleItemPackage": _encode_pkg_items(bwdefs, [], cap, with_weight=True),
    }
    # High-FPS match queue (client Settings / Match FPS Mode). Default on for mobile 60–120.
    if os.environ.get("MATCH_FPS_MODE", "on") != "off":
        ov["canMatchFPSMode"] = b"\x01"
    # iChristmas2021.enterHall reads this flag and raises the lobby bell notice.
    if os.environ.get("CHRISTMAS_SEASON", "on") != "off":
        ov["christmas2021NewBell"] = b"\x01"
    if session_state.LOGIN_STATE is not None:                    # owned items and worn outfit from RoS_Server
        owned = depot_service.owned_pairs_from_state(session_state.LOGIN_STATE.get("items", []))
        # Cap login package: thousands of skins freeze Depot/inventory on open.
        seed_owned = depot_service.login_appearance_seed(session_state.LOGIN_STATE.get("items", []))
        if seed_owned:
            ov["dtsAppearancePackage"] = _encode_appearance_pkg(bwdefs, seed_owned, 20000)
        arr = lambda ids: struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", int(i)) for i in ids)
        saved = athlete_requests.Outfit.from_dict(session_state.LOGIN_STATE.get("outfit") or {})
        if saved.prepare_for_client(current_gender()):
            session_state.LOGIN_STATE["outfit"] = saved.to_dict()
            save_local_state(outfit=saved.to_dict())
            if account_link.current() and not account_link.set_outfit(saved.to_dict()):
                print("      [ACC-LINK] repaired outfit not saved to RoS_Server")
        for kind, (equipped, shown) in LIST_PROPS.items():
            ids = getattr(saved, kind)
            if ids:
                ov[equipped] = arr(ids)
                ov[shown] = arr(saved.shown(kind))
        # VIP medallion, avatar frame, nameplate, chat bubble. The depot tick reads the
        # tag lists. The lobby portrait reads headFrameTag.
        tags = []
        for key, prop in (("head_frame", "headFrameTag"), ("identify_tag", "identifyTagID"),
                          ("nameplate", "dtsNameplateAppearance"), ("chat_bubble", "chatBubbleTag")):
            pid = int(session_state.LOGIN_STATE.get(key) or 0)
            if pid > 0:
                ov[prop] = struct.pack("<i", pid)
                tags.append(pid)
        if tags:
            tag_list = arr(tags)     # keep `arr` callable: dtsHallVehicleAppearanceList uses it below
            ov["dtsTagAppearanceList"] = tag_list
            ov["dtsShowTagAppearanceList"] = tag_list
        if saved.theme:
            ov["dtsHallThemeID"] = struct.pack("<i", int(saved.theme))
        if saved.hall_vehicle:             # Depot > Vehicles > Display
            ov["dtsHallVehicleAppearanceList"] = arr(saved.hall_vehicle)
        for g, suffix in ((1, "Male"), (2, "Female")):     # Depot > Firearms > Display Firearm
            weapon, pose = saved.get_out_weapon(g)
            if weapon:
                ov["dtsOutGameWeapon" + suffix] = struct.pack("<i", weapon)
                ov["dtsOutGameWeaponPos" + suffix] = struct.pack("<b", pose)
        weapon, pose = saved.get_out_weapon(current_gender())
        if weapon:
            ov["dtsOutGameWeapon"] = struct.pack("<i", weapon)
            ov["dtsOutGameWeaponPos"] = struct.pack("<b", pose)
        recent = _resolve_recent_got(session_state.LOGIN_STATE)
        session_state.LOGIN_STATE["recent_got"] = recent
        ov["recentGotPropIDList"] = _int_array(recent)
        for key, prop in SINGLE_PROPS.items():     # glider / show aircraft
            if int(getattr(saved, key, 0) or 0):
                ov[prop] = struct.pack("<i", int(getattr(saved, key)))
        print(f"[*] account state: {session_state.LOGIN_STATE.get('yuanbao')} diamonds, {len(owned)} items, outfit={saved.to_dict()}")
    # childBaseClientPropertyList is sent only with a portrait (else the .def default element).
    # It is a fixed-size ARRAY (<size> 1, no count on the wire); see _child_props_with_portrait.
    nationality = nationality_info()
    if nationality:                                # country flag (iNationality.getNationalFlag)
        ov["nationalityInfo"] = _nationality_prop(nationality)
    portrait = get_account_portrait()
    child = _child_props_with_portrait(D, portrait) if portrait else None
    if child:
        ov["childBaseClientPropertyList"] = child
    # Weekly / monthly Supply push state on the Athlete property stream (not only method echoes).
    shown_week = int((load_accounts().get("supply_push") or {}).get("id") or 0)
    if shown_week:
        ov["hasAlreadyShowSupplyID"] = struct.pack("<i", shown_week)
    month_shown = _month_supply_shown_flag()
    child2 = _encode_child_client_property_list2(D, month_shown=month_shown)
    if child2:
        ov["childClientPropertyList2"] = child2
    cur_raw = economy_wallet.seed_currency_spec()
    if cur_raw:
        curs = []
        for cid, n in _seed_currencies():
            if cid == athlete_requests.GP:         # coins: RoS_Server balance when linked
                n = login_gold()
            elif cid == athlete_requests.YUANBAO and session_state.LOGIN_STATE is not None:
                n = login_yuanbao()
            curs.append(struct.pack("<iq", int(cid), int(n)))
        if athlete_requests.GP not in dict(_seed_currencies()) and \
                str(athlete_requests.GP) in ((session_state.LOGIN_STATE or {}).get("currencies") or {}):
            curs.append(struct.pack("<iq", athlete_requests.GP, login_gold()))
        if session_state.LOGIN_STATE is not None and athlete_requests.YUANBAO not in {c for c, _ in _seed_currencies()}:
            curs.append(struct.pack("<iq", athlete_requests.YUANBAO, login_yuanbao()))
        # Supply boxes can be paid in tickets (e.g. Looks Supply: currency 91, Supreme: 214/202).
        # Prefer persisted ticket balances (local inventory / LOGIN_STATE.currencies); else seed.
        seeded = {struct.unpack("<iq", c)[0] for c in curs}
        saved_curs = _ticket_balances_from_state(session_state.LOGIN_STATE) if session_state.LOGIN_STATE is not None else {}
        local_curs = _ticket_balances_from_state(local_state())
        n_tickets = economy_wallet.seed_ticket_count()
        for cid in athlete_requests.supply_ticket_currencies():
            if cid in seeded or cid == athlete_requests.YUANBAO:
                continue
            bal = saved_curs.get(cid, local_curs.get(cid, n_tickets if n_tickets > 0 else 0))
            curs.append(struct.pack("<iq", cid, int(bal)))
            seeded.add(cid)
        # Clothing chips (4) and honor chips (10) are the depot counters. Send them even
        # at 0 so a later onCurrencyUpdated is applied. Colour diamonds and treasure maps
        # are sent once a convert has stored a balance.
        for cid in athlete_requests.STORED_CONVERT_CURRENCIES:
            if cid in seeded:
                continue
            if cid not in saved_curs and cid not in local_curs and cid not in (
                athlete_requests.CLOTHING_CHIPS, athlete_requests.HONOR_CHIPS,
            ):
                continue
            curs.append(struct.pack("<iq", cid, int(saved_curs.get(cid, local_curs.get(cid, 0)))))
            seeded.add(cid)
        ov["currencyList"] = struct.pack("<I", len(curs)) + b"".join(curs)
    log = []
    stream = bwdefs.stream_for(D, "Athlete", ov, log)
    if len(stream) + 6 > 65535 and "dtsAppearancePackage" in ov:
        print("[!] Warning: Athlete stream exceeded 64KB! Removing stream appearance items to prevent overflow...")
        del ov["dtsAppearancePackage"]
        log = []
        stream = bwdefs.stream_for(D, "Athlete", ov, log)
    print(f"[*] Athlete base stream: {len(log)} props, {len(stream)} bytes "
          f"(name='{raw_name}' new_user={new_user} char={char_type} cap={cap} canCreateRoom=1)")
    eid = int(os.environ.get("ATHLETE_ID", "10002"))
    payload = struct.pack("<IH", eid, int(os.environ.get("ATHLETE_TYPE", "56"))) + stream
    if len(payload) > 65535:
        raise ValueError(f"Athlete createBasePlayer payload exceeds 65535 bytes: {len(payload)}")
    return b"\x05" + struct.pack("<H", len(payload)) + payload
MAIL_PROPS_MAX = 6   # UISystemMail.onLoadMailDetail reads prop_1..prop_6 (xrange(1, 7))
HEAD_FRAME_TYPE = "HeadFrameAppearanceType"   # avatar frames (extract/hall_props.json by_type)
# (state key, client method, Athlete property). The depot checkbox is dtsTagAppearanceList.
TAG_SLOTS = {
    "HeadFrameAppearanceType": ("head_frame", "onUpdateHeadFrameTag", "headFrameTag"),
    "HeadAppearanceType": ("identify_tag", "setIdentifyTagID", "identifyTagID"),
    "NameplateAppearanceType": ("nameplate", "onUpdateDtsNameplateAppearance", "dtsNameplateAppearance"),
    "BubbleAppearanceType": ("chat_bubble", "onUpdateChatBubbleTag", "chatBubbleTag"),
}
def _mail_text(v):
    return str(v or "")
def mail_list_entry(m):
    """account_link mail dict -> the dict iChat.onMailUpdate / UISystemMail.refreshMailList read."""
    return {"mailID": int(m["mail_id"]), "type": int(m.get("type") or 0), "unread": bool(m.get("unread")),
            "title": _mail_text(m.get("title")), "when": int(m.get("sent_at") or 0),
            "deadline": int(m.get("deadline") or 0), "mail_abstract": _mail_text(m.get("abstract")),
            "sender": _mail_text(m.get("sender"))}
def mail_props(attachments):
    """extraInfo["props"]. UNVERIFIED shape: a list of [propID, cnt] pairs (the client's locals
    are propID, cnt; it reads at most 6). Change only this function after the in-game check."""
    return [[int(a["prop_id"]), int(a.get("number") or 1)] for a in attachments or []][:MAIL_PROPS_MAX]
def mail_extra_info(detail):
    """extraInfo for onLoadMailDetail. Claimed mails list no props (nothing left to take)."""
    return {"props": [] if detail.get("claimed") else mail_props(detail.get("attachments")), "unread": False}
def mail_content(detail):
    """Mail body; coins are a currency, not a prop, so an unclaimed gold attachment is named here."""
    content = _mail_text(detail.get("content"))
    gold = int(detail.get("gold") or 0)
    if gold > 0 and not detail.get("claimed"):
        content += ("\n\n" if content else "") + f"Gold x{gold}"
    return content
def mail_award_ids(props):
    """onGetAwardFromMail list: each prop id repeated once per copy."""
    return [int(p["prop_id"]) for p in props or [] for _ in range(max(0, int(p.get("number") or 0)))]
def get_local_head_frame():
    v = load_accounts().get(_local_head_frame_key())
    return int(v) if isinstance(v, int) else 0
def nationality_info():
    """Athlete.nationalityInfo for the logged-in player (newest entry last)."""
    v = load_accounts().get(_nationality_key())
    if isinstance(v, list) and v:
        return [e for e in v if isinstance(e, dict) and e.get("flag")]
    flag = str((account_link.current() or {}).get("national_flag") or "")
    return [{"flag": flag, "setTime": 0}] if flag else []
def get_national_flag():
    info = nationality_info()
    return str(info[-1]["flag"]) if info else ""
def set_national_flag(flag):
    """Save a new flag locally and to RoS_Server; returns (nationalityInfo, saved_to_server)."""
    import time as _t
    info = (nationality_info() + [{"flag": flag, "setTime": int(_t.time())}])[-5:]
    save_account(_nationality_key(), info)
    linked = account_link.current()
    saved = bool(linked) and bool(account_link.set_national_flag(flag))
    if linked and not saved:
        linked["national_flag"] = flag        # keep this session's cached link consistent
    return info, saved
def _nationality_prop(info):
    return struct.pack("<I", len(info)) + b"".join(athlete_requests.py(e) for e in info)
if __name__ == "__main__":
    main()
