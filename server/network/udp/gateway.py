"""UDP gate controller.

Datagram parsing, session selection, keepalive, and packet sending stay here.
Athlete request bodies live on ``AthleteHandlers`` and are looked up through
``__getattr__`` so ``datagram_received`` still calls ``self._dispatch_athlete``.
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
from core.paths import BF_KEY_FILE, CERTS_DIR, EXTRACT_DIR, PORTRAITS_DIR, SERVER_ROOT, TCP_CAPTURE_FILE
from core.paths import capture_path, control_path
import lobby.runtime as runtime
import network.tcp.gate as tcp_gate
import sessions.state as session_state
from protocol.athlete.handlers.requests import AthleteHandlers

account_link = runtime.account_link
server_registry = runtime.server_registry
HOST_IP = runtime.HOST_IP
HTTP_PORT = runtime.HTTP_PORT
HTTPS_PORT = runtime.HTTPS_PORT
GATE_TCP_PORT = runtime.GATE_TCP_PORT
CERT_DIR = runtime.CERT_DIR
LOCAL_SERVER_IP = runtime.LOCAL_SERVER_IP


# Dev trigger files (trigger_hall.txt, trigger_enter_hall.txt, trigger_battle.txt) were looked up
# with control_path() (two exists checks and a mkdir) plus os.path.exists on every BaseApp packet,
# and the battle wire hot reload read file mtimes on every in-match packet: about 30 us per stat on
# Windows, most of a hall packet (tools/bench/gateway_hot_paths.py). They are polled at most every
# TRIGGER_POLL seconds now (0 = every packet, the old behaviour); a trigger still fires on the next
# packet after that.
TRIGGER_POLL = float(os.environ.get("TRIGGER_POLL", "0.25"))
_trigger_checked = {}


def _poll_due(key, interval=None):
    """True when `key` was last polled at least `interval` (default TRIGGER_POLL) seconds ago."""
    interval = TRIGGER_POLL if interval is None else interval
    if interval <= 0:
        return True
    now = time.monotonic()
    if now - _trigger_checked.get(key, float("-inf")) < interval:
        return False
    _trigger_checked[key] = now
    return True


def _trigger_file(name):
    """Path of dev trigger file `name` when it exists (checked at most every TRIGGER_POLL s), else None."""
    if not _poll_due(name):
        return None
    path = control_path(name)
    return path if os.path.exists(path) else None


GNIREHTET_PORT = 31416             # the gnirehtet relay's listening port on this PC
_relay_seen = (float("-inf"), False)


def _gnirehtet_running():
    """True when a gnirehtet relay listens on this PC. Checked at most every 10 s."""
    global _relay_seen
    checked, up = _relay_seen
    now = time.monotonic()
    if now - checked < 10.0:
        return up
    import socket
    try:
        with socket.create_connection(("127.0.0.1", GNIREHTET_PORT), timeout=0.2):
            up = True
    except OSError:
        up = False
    _relay_seen = (now, up)
    return up


def _advertise_ip(addr):
    """IP to put in the login reply.

    A client that reaches this PC from its own LAN address came through a relay. Gnirehtet
    delivers the phone's UDP that way, and the phone cannot finish the BaseApp flow back to
    the LAN address: 10.0.2.2 is the address the relay maps to the host. LDPlayer arrives the
    same way through its NAT, but 10.0.2.2 is not the host there, so the LAN address is used
    unless a gnirehtet relay is running. BASEAPP_ADVERTISE_IP overrides both.
    """
    if addr and addr[0] == runtime.LOCAL_SERVER_IP:
        forced = os.environ.get("BASEAPP_ADVERTISE_IP", "").strip()
        if forced:
            return forced
        return "10.0.2.2" if _gnirehtet_running() else runtime.LOCAL_SERVER_IP
    return runtime.LOCAL_SERVER_IP


class GateUDP(asyncio.DatagramProtocol):
    def __init__(self, port):
        self.port = port
        self._login_replied = {}   # addr -> True, to track post-login packets
        self._seq = {}              # addr -> next server reliable sequence number
        self._sess = {}             # BaseApp addr -> session dict (see _SESSIONS)
        self._player_created = {}  # addr -> True once createBasePlayer sent on this channel
        self._last_client_seq = {}  # addr -> latest reliable client seq (for keepalive re-ACKs)
        self._unacked_packets = {}  # addr -> {seq: {'fl', 'body', 'footer_prefix', 'time'}}
        self._handshake_done = {}   # addr -> True once Account.handshake was answered
        self._athlete_sent = {}     # addr -> True once Athlete transition sent
        self._hall_entered = {}     # addr -> True once Athlete hall entry calls sent
        self._last_recv = {}        # addr -> time of the last BaseApp packet from the client
        self._last_sent_ka = {}     # addr -> time of last sent keepalive ACK
        self._ka_gens = {}          # addr -> bumped per BaseApp login; stale keepalive timers stop
        self._supply = {}           # addr -> athlete_requests.SupplyState
        self._wallet = {}           # addr -> athlete_requests.Wallet
        self._supply_wallet_synced = set()  # addrs that already lifted YB/GP from LOGIN_STATE (guest)
        self._outfit = {}           # addr -> athlete_requests.Outfit
        self._owned_items = {}      # addr -> set of owned appearance prop ids
        self._appearance_sent = {}  # addr -> prop ids already in the client's appearance package
        self._owned_counts = {}     # addr -> {prop id: count} (Workshop "Own N")
        self._recent_got = {}       # addr -> recentGotPropIDList (Depot > Recent), newest first
        self._cultivate_busy = set()  # addrs with a Workshop compound in flight
        self._item_convert_times = {}   # addr -> {convertItemID: times already converted this session}
        self._item_convert_remind = {}  # addr -> {convertItemID: bool} for updateItemConvertRemind
        self._team = {}             # addr -> hall team mode (createHallTeam)
        self._map_choice = {}       # addr -> client map id (only verified ids stick)
        self._custom_match = {}     # addr -> True when this battle is a custom room
        self._handoff_bf = {}       # addr -> BF key pinned at matchBattleGround (delayed _enter_battle)
        from battle.session import HallMatchSession
        self._hall_match = HallMatchSession(self)
        self._match_sessions = {}   # addr -> battle.session.MatchSession (in-match seam; RO-058)
        self._in_battle = {}        # addr -> handed to the battle Avatar (Athlete decoding off)
        self._last_bf = {}          # addr -> BF key of the latest packet (for delayed sends)
        self._pay_history = {}      # addr -> lifetime diamonds credited via private IAP
        self._training = {}         # addr -> training_event.TrainingState
        self._athlete_handlers = AthleteHandlers(self)
    def connection_made(self, transport):
        self.transport = transport
    def _drop_stale_channel(self, addr, data):
        """No known session key decrypts this BaseApp packet: the client still talks on a channel
        this gateway no longer has (gateway restarted, or a second login replaced the key). Parsing
        it gave garbage and the keepalive ACKs kept the client from ever timing out, so it hung on
        the menu/lobby. Drop it, stop this address's keepalive and battle state, and let the client
        time the dead channel out and log in again."""
        stale = self.__dict__.setdefault("_stale_addrs", {})
        now = time.time()
        for old in [a for a, (_n, at) in stale.items() if now - at > 600]:
            del stale[old]                                        # pruned: idle addresses
        count = stale.get(addr, (0, now))[0] + 1
        stale[addr] = (count, now)
        if count == runtime.STALE_STRIKES:
            print(f"      [SESSION] {addr}: {count} packets match no session key -> stale channel; "
                  f"dropped, keepalive stopped (client must log in again)")
            self._ka_gens[addr] = self._ka_gens.get(addr, 0) + 1     # stale keepalive timers stop
            self.__dict__.get("_keepalive_started", set()).discard(addr)
            self._unacked_packets.pop(addr, None)
            if self._in_battle.get(addr):
                self._abandon_match(addr, "stale channel")
        elif count % 50 == 0:
            print(f"      [SESSION] {addr}: {count} stale-channel packets dropped")
    def _drop_dead_peer(self, addr, silent):
        """The client sent nothing for PEER_TIMEOUT seconds (emulator crash, app killed, network
        gone). Without this the keepalive resent every unacked packet every 0.5 s forever (2026-11-28:
        40 764 resends over an hour to a crashed LDPlayer). Stop the keepalive and resends, and end
        its match once; a later login starts a fresh channel. The unacked packets are kept: a client
        that was only stalled (hall scene loading can block over a minute) speaks again, the
        keepalive restarts and resends them, or it would wait for the missing packets forever."""
        print(f"      [SESSION] {addr}: no packet for {silent:.0f}s -> client gone; keepalive stopped, "
              f"{len(self._unacked_packets.get(addr, {}))} unacked kept")
        self._ka_gens[addr] = self._ka_gens.get(addr, 0) + 1
        self.__dict__.get("_keepalive_started", set()).discard(addr)
        self._last_recv.pop(addr, None)
        if self._in_battle.get(addr):
            self._abandon_match(addr, "client gone")
    def _abandon_match(self, addr, reason):
        """The client left the match without the result screen (re-login, dead channel): record the
        result once as a quit, end the match session and leave the battle state."""
        session = self._match_session(addr)
        results = getattr(session, "results_module", None) if session is not None else None
        if results is not None:
            results.record_quit()
        print(f"      [BATTLE] match abandoned ({reason}) for {addr}")
        self.__dict__.get("_matches", {}).pop(addr, None)
        self._end_match_session(addr)
        self._in_battle[addr] = False
    def datagram_received(self, data, addr):
        import time as _t
        is_login = data[:4] == b"\x01\x00\x00\x84"

        if is_login:
            print(f"[UDP GATE:{self.port}] LOGIN from {addr} {len(data)}B seq={data[5:7].hex()}")
        elif runtime.LOG_RAW:
            print(f"[UDP GATE:{self.port}] NON-LOGIN from {addr} {len(data)}B: {data.hex()}")

        # Raw capture for protocol work only (GATE_CAPTURE=on): two file appends per packet on the
        # event loop grew these files past 14 MB and slowed every packet.
        if runtime.GATE_CAPTURE:
            with open(capture_path("gate_capture.bin"), "ab") as f:
                f.write(data)

        # --- Login reply handler ---
        reply_variant_env = os.environ.get("REPLY_VARIANT", "24")
        if self.port == 25000 and is_login and reply_variant_env != "off":
            try:
                import auth.loginapp as loginapp, importlib
                importlib.reload(loginapp)
                if reply_variant_env != "sweep":
                    msgid = int(reply_variant_env)
                else:
                    sf = control_path("sweep_msgid.txt")
                    try:
                        msgid = int(open(sf).read().strip())
                    except Exception:
                        msgid = 0
                    with open(sf, "w") as fh:
                        fh.write(str((msgid + 1) & 0xFF))
                res = loginapp.build_reply(data, _advertise_ip(addr), 25000, msgid)
                if res:
                    pkt, params, bf = res
                    session_state._stash()                # park the previous player's globals; this login owns them now
                    u32 = loginapp.extract_session_u32(params)
                    banned = not runtime.link_login(params.get("username"), addr[0])
                    if banned and os.environ.get("BAN_MODE", "kick") != "kick":
                        return              # BAN_MODE=silent: no login reply (old behaviour)
                    # Banned/suspended: log in, then Athlete.onKickOff + loggedOff at hall entry.
                    session_state._new_session(bf, u32, addr)["banned"] = banned
                    account_link.touch()
                    sk = u32.hex()
                    print(f"  [{_t.strftime('%H:%M:%S')}] [LOGIN] TRY msgid={msgid} (0x{msgid:02x}) -> {len(pkt)}B: {pkt.hex()}")
                    print(f"      user={params.get('username')} session_u32={sk} rest={params.get('rest',b'').hex()} bf={bf.hex() if bf else None}")
                    self.transport.sendto(pkt, addr)
                    self._login_replied[addr] = True
            except Exception as e:
                import traceback
                print(f"  [REPLY ERROR] {e}\n{traceback.format_exc()}")
            return

        # --- BaseApp Mercury channel handler ---
        if self.port == 25000 and not is_login:
            ts = _t.strftime('%H:%M:%S')
            if runtime.GATE_CAPTURE:
              with open(capture_path("baseapp_capture.bin"), "ab") as f:
                f.write(len(data).to_bytes(2, 'little') + data)

            try:
                import auth.loginapp as loginapp
                self._select_session(addr, data)
                account_link.touch()          # presence lease for this player (no I/O on this path)
                server_registry.note(addr, bool(self._in_battle.get(addr)))   # player counts for the heartbeat
                bf_key = session_state.CURRENT_BF_KEY
                if not bf_key:
                    try:
                        with open(os.fspath(BF_KEY_FILE), "rb") as f:
                            bf_key = f.read()[:4]
                    except Exception:
                        bf_key = bytes.fromhex("aa6a4a51")

                # Legacy CBC handler for baseAppLogin (0x0b is the msg length, not a magic).
                # Opt-in only: client logs "EncryptionFilter::recv: illegal wastage count" for
                # CBC replies — its filter uses the custom PFB mode (handled below).
                if data[:4] == b"\x01\x00\x00\x0b" and os.environ.get("BASEAPP_PROBE_HANDLER") == "cbc":
                    var = os.environ.get("BASEAPP_REPLY_VARIANT", "1")
                    try:
                        variant = int(var)
                    except ValueError:
                        variant = 1
                    probe_bf = bf_key if os.environ.get("BASEAPP_PROBE_BF", "off") == "on" else None
                    pkt = loginapp.build_baseapp_reply(data, variant, probe_bf)
                    if pkt:
                        self.transport.sendto(pkt, addr)
                        print(
                            f"  [{ts}] [BASEAPP PROBE 0x0b] variant={variant} -> {len(pkt)}B: {pkt.hex()}"
                        )
                    return
                
                # Check if this is a BaseApp login request:
                # flags=0x0001 (HAS_REQUESTS), msg_id=0 (baseAppLogin)
                if data[:3] == b"\x01\x00\x00":
                    req_id_5 = data[5:9]
                    req_id_7 = data[7:11]
                    if session_state.CURRENT_SESSION_U32 and len(session_state.CURRENT_SESSION_U32) == 4:
                        session_key = session_state.CURRENT_SESSION_U32
                    else:
                        session_key = data[11:15] if len(data) >= 15 else struct.pack("<I", 0x11223344)
                    print(f"  [{ts}] [BASEAPP LOGIN REQ] from {addr} req5={req_id_5.hex()} req7={req_id_7.hex()} sess={session_key.hex()} bf={bf_key.hex() if bf_key else None}")
                    # New BaseApp session: reset per-channel state
                    self.__dict__.get("_stale_addrs", {}).pop(addr, None)
                    if self._in_battle.get(addr):          # reconnect mid-match: end the old match once
                        self._abandon_match(addr, "re-login")
                    self._player_created.pop(addr, None)
                    self._last_client_seq.pop(addr, None)
                    self.__dict__.get("_seen_client_seq", {}).pop(addr, None)
                    self._unacked_packets.pop(addr, None)
                    self._handshake_done.pop(addr, None)
                    self._athlete_sent.pop(addr, None)
                    self._hall_entered.pop(addr, None)
                    self._seq[addr] = 0
                    self._ka_gens[addr] = self._ka_gens.get(addr, 0) + 1
                    if os.environ.get("TIMER_KEEPALIVE", "on") == "on":
                        runtime.asyncio.get_event_loop().call_later(
                            1.0, self._keepalive, addr, bytes(bf_key), self._ka_gens.get(addr, 0))
                    
                    # Bundle both candidate reply IDs:
                    reply_msg1 = b"\xff" + struct.pack("<I", 8) + req_id_7 + session_key
                    reply_msg2 = b"\xff" + struct.pack("<I", 8) + req_id_5 + session_key
                    clear_reply = struct.pack("<H", 0x0040) + reply_msg1 + reply_msg2 + struct.pack("<I", 1)
                    
                    # Pad to multiple of 8 with wastage byte for EncryptionFilter
                    pad_len = 8 - (len(clear_reply) % 8)
                    padded = clear_reply + b"\x00" * (pad_len - 1) + bytes([pad_len])
                    enc_reply = loginapp.custom_bf_encrypt(bytes(bf_key), padded)
                    self.transport.sendto(enc_reply, addr)
                    print(f"  [{ts}] [BASEAPP LOGIN REPLY] Sent BF-encrypted reply ({len(enc_reply)}B) to {addr}")
                    return

                # Encrypted BaseApp traffic (channel established)
                if len(data) % 8 == 0:
                    pt = loginapp.custom_bf_decrypt(bytes(bf_key), data)
                    if not runtime._bf_plain_ok(pt):
                        # Wrong key for this address (two players share the same IP): try the
                        # other sessions' keys and remember the one that decodes.
                        for other in reversed(session_state._SESSIONS):
                            if other is self._sess.get(addr) or other["bf"] is None:
                                continue
                            alt = loginapp.custom_bf_decrypt(bytes(other["bf"]), data)
                            if runtime._bf_plain_ok(alt):
                                print(f"      [SESSION] {addr} -> uid {(other['link'] or {}).get('external_uid') or other['login_uid']}")
                                self._bind_session(addr, other)
                                bf_key, pt = other["bf"], alt
                                break
                        if not runtime._bf_plain_ok(pt):
                            self._drop_stale_channel(addr, data)
                            return
                    elif self._sess.get(addr) is not None:
                        self._sess[addr]["confirmed"] = True
                    wastage = pt[-1]
                    if wastage <= 8:
                        pkt = bytes(pt[:-wastage])
                    else:
                        pkt = bytes(pt)
                else:
                    pkt = data
                
                flags = struct.unpack("<H", pkt[:2])[0]
                self._last_recv[addr] = _t.time()
                if not hasattr(self, "_keepalive_started"):
                    self._keepalive_started = set()
                if addr not in self._keepalive_started and os.environ.get("TIMER_KEEPALIVE", "on") == "on":
                    self._keepalive_started.add(addr)
                    runtime.asyncio.get_event_loop().call_later(0.5, self._keepalive, addr, bytes(bf_key), self._ka_gens.get(addr, 0))
                print(f"  [{ts}] [BASEAPP RECV] {len(pkt)}B flags=0x{flags:04x} pt={pkt.hex()}")
                
                # Check for remote ACKs of our sequence numbers (HAS_ACKS = 0x0004)
                if flags & 0x0004 and len(pkt) >= 3:
                    n_acks = pkt[-1]
                    if len(pkt) >= 1 + 4 * n_acks:
                        ack_start = len(pkt) - 1 - 4 * n_acks
                        unacked = self._unacked_packets.get(addr, {})
                        for a_i in range(n_acks):
                            acked_seq = struct.unpack_from("<I", pkt, ack_start + a_i * 4)[0]
                            if acked_seq in unacked:
                                del unacked[acked_seq]
                                print(f"      [BASEAPP] Remote ACKed our seq #{acked_seq}")

                # Client packet sequence (HAS_SEQUENCE = 0x0040)
                client_seq = None
                if flags & 0x0040:
                    end = len(pkt)
                    if flags & 0x0004:                   # strip [acks...][nAcks] first
                        end -= 1 + 4 * pkt[-1]
                    client_seq = struct.unpack("<I", pkt[end - 4:end])[0]
                    self._last_client_seq[addr] = max(self._last_client_seq.get(addr, 0), client_seq)
                    print(f"      [BASEAPP] Client seq #{client_seq}")

                body = b""
                # ClientInterface ids (client log named id 0 "authenticate", so regseq's map is
                # off by one here): 0 authenticate, 1 bandwidthNotification, 2 updateFrequency,
                # 3 setGameTime, 4 resetEntities(fixed 1), 5 createBasePlayer(var16),
                # 6 createCellPlayer(var16). (0x0d summariseVersionPoint is client->server only.)
                # createBasePlayer must wait for the client's enableEntities (BaseAppExt id 8):
                # ServerConnection::createBasePlayer (libclient+0x94c10c) only dispatches to its
                # handler once logOn completed; earlier copies are dropped ("did not consume").
                msgs = runtime.parse_client_bundle(pkt)
                # Lane 2: a resent packet (same client seq; our ACK was late or lost) must not run its
                # calls twice (double draw / buy / top-up). It is still ACKed through _last_client_seq.
                # Only after the handshake: login resends (seq #1, msg 0xC5) are handled on purpose.
                if (client_seq is not None and msgs and addr in self._handshake_done
                        and os.environ.get("DEDUPE_CLIENT_SEQ", "on") != "off"):
                    seen = self.__dict__.setdefault("_seen_client_seq", {}).setdefault(addr, [])
                    if client_seq in seen:
                        print(f"      [BASEAPP] duplicate client seq #{client_seq}: {len(msgs)} msg(s) not run again")
                        msgs = []
                    else:
                        seen.append(client_seq)
                        del seen[:-512]
                if msgs:
                    print(f"      [BASEAPP] client msgs: {[(m, p.hex()) for m, p in msgs]}")
                # NOTE: do NOT reply to BaseAppExt 0x0C identifyVersionPoint with raw 0x0D.
                # On the client wire, 0x0D is ClientInterface enterAoIOnVehicle — echoing it
                # as summariseVersionPoint caused BASEAPP LOGIN every ~3s (2026-12-01 Note10+).

                # External trigger to transition to Hall/Lobby immediately:
                trig = _trigger_file("trigger_hall.txt")
                if trig:
                    try:
                        os.remove(trig)
                    except Exception:
                        pass
                    self._transition_to_athlete(addr, bytes(bf_key))

                trig_hall = _trigger_file("trigger_enter_hall.txt")
                if trig_hall:
                    try:
                        os.remove(trig_hall)
                    except Exception:
                        pass
                    self._hall_entered.pop(addr, None)
                    self._send_enter_hall_calls(addr, bytes(bf_key))

                # In-battle client requests (door open/close, loot pickup): MatchSession modules
                # first (RO-058 seam); when no module handles the message, battle_flow.Match runs.
                if self._in_battle.get(addr):
                    import battle.wire as battle_flow
                    from battle.position_sync import sync_position_message
                    if (os.environ.get("BATTLE_RELOAD", "on") == "on"
                            and _poll_due("battle_wire_reload", max(TRIGGER_POLL, 1.0) if TRIGGER_POLL > 0 else 0)):
                        _mt = battle_flow.wire_mtime()
                        if _mt != getattr(self, "_bf_mtime", _mt):
                            self._bf_mtime = _mt
                            _old = self.__dict__.get("_matches", {}).get(addr)
                            battle_flow.reload_all()
                            if _old is not None:      # keep doors/loot across a code reload
                                _new = self._battle_match(addr)
                                _new.__dict__.update(_old.__dict__)
                        self._bf_mtime = _mt
                    session = self._match_session(addr)
                    for m, p in msgs:
                        if m in (2, 3) and session is not None:
                            sync_position_message(session, m, p)
                        if m == 3 and session is not None:
                            match = self._battle_match(addr)
                            world = getattr(match, "world", None)
                            if world and world.get("vehicles"):
                                try:
                                    import battle.world.service as world_service
                                    world_service.on_vehicle_update(match, p, log=print)
                                except Exception as e:
                                    print(f"      [WORLD] vehicle position failed: {e!r}")
                        # With the module engine (jump.py) the legacy height landing would land the
                        # player a second time; it only runs without a match session's jump module.
                        if (m == 3 and hasattr(battle_flow.Match, "on_position")
                                and getattr(session, "jump_module", None) is None):
                            handled = session.dispatch_inbound(m, p) if session is not None else None
                            if handled is not None:
                                if handled:
                                    session.enqueue(handled)
                                continue
                            try:
                                # via the module's class, not the instance: the match object can predate a
                                # hot reload of battle_flow and would keep running the old method
                                reply = battle_flow.Match.on_position(self._battle_match(addr), p, time.time(), log=print)
                            except Exception as e:
                                reply = b""
                                print(f"      [BATTLE] position failed: {e!r}")
                            if reply:
                                self._send_bundle(addr, reply, self._last_client_seq.get(addr), bytes(bf_key))
                            # Legacy height-based landing also moves the match flow to "ground" (the flow
                            # only moves forward, so the jump module's timed landing cannot repeat it).
                            if session is not None and getattr(self._battle_match(addr), "landed", False):
                                session.flow.enter("ground", "landed (position)")
                        # Legacy Match.on_message auto-board / flight_tick. Skip when battle modules
                        # own the plane (plane.py + jump.py); dual drivers can drop the player as
                        # freefall right after the prep countdown instead of boarding the jet.
                        if (hasattr(battle_flow.Match, "on_message")
                                and getattr(session, "plane_module", None) is None):
                            try:
                                tl = battle_flow.Match.on_message(self._battle_match(addr), m, p, log=print)
                            except Exception as e:
                                tl = b""
                                print(f"      [BATTLE] timeline failed: {e!r}")
                            if tl:
                                self._send_bundle(addr, tl, self._last_client_seq.get(addr), bytes(bf_key))
                        if 0x80 <= m <= 0xBF:
                            handled = session.dispatch_inbound(m, p) if session is not None else None
                            if handled is not None:
                                if handled:
                                    session.enqueue(handled)
                                continue
                            # No module claimed it: battle_flow.Match still owns changePose, fall,
                            # changeFallPhase/changeGlidePhase, doPutGun and the battle_world vehicle and
                            # crate requests (QA 2026-11-27).
                            try:
                                reply = battle_flow.Match.handle(self._battle_match(addr), m, p, log=print)
                            except Exception as e:
                                reply = b""
                                print(f"      [BATTLE] request 0x{m:02x} failed: {e!r}")
                            if reply:
                                self._send_bundle(addr, reply, self._last_client_seq.get(addr), bytes(bf_key))
                        elif 0xC0 <= m <= 0xFF and session is not None:
                            handled = session.dispatch_inbound(m, p)
                            if handled is not None:
                                if handled:
                                    session.enqueue(handled)
                                continue
                    try:
                        import battle.matchmaking.room as match_room; match_room.on_client_msgs(self, addr, msgs)   # lane 6: other players
                    except Exception as e:
                        print(f"      [ROOM] relay failed: {e!r}")
                    match = self.__dict__.get("_matches", {}).get(addr)
                    # Quit Game -> Confirm sends the base method requestLeaveDynamicSpace (raw base index 181,
                    # client index +3): msg 0xFD (var16) with sub byte 0x7B. Measured live 2026-11-20.
                    leave_sub = int(os.environ.get("BATTLE_LEAVE_SUB", "0x7B"), 0)
                    if any(m == 0xFD and p[:1] == bytes([leave_sub]) for m, p in msgs):
                        match = self._battle_match(addr)
                        match.leave = True
                    if match is not None and getattr(match, "leave", False):
                        # Quit Game: back to the lobby (Athlete), like the tutorial SKIP path
                        print("      [BATTLE] player left the match -> lobby")
                        quit_session = self._match_session(addr)
                        results = getattr(quit_session, "results_module", None) if quit_session else None
                        if results is not None:
                            results.record_quit()        # one result writer, also for Quit Game
                        import battle.matchmaking.room as match_room; match_room.leave(self, addr)   # lane 6
                        try:
                            import gameplay.custom_room as custom_room
                            custom_room.on_returned_to_lobby(addr)
                        except Exception as exc:
                            print("      [CUSTOM] lobby return skipped: %r" % (exc,))
                        self._matches.pop(addr, None)
                        self._end_match_session(addr)
                        self._in_battle[addr] = False
                        self._athlete_sent.pop(addr, None)
                        self._hall_entered.pop(addr, None)
                        self._transition_to_athlete(addr, bytes(bf_key))

                # Pre-start space entity: BattleGroundSpace with gameStatus 1 makes the client show the
                # "Starting in N s" countdown, the player count and the safe-zone circle. Sent once, after
                # the map has had time to load (BATTLE_SPACE_DELAY seconds). BATTLE_SPACE=off disables it.
                if (self._in_battle.get(addr) and os.environ.get("BATTLE_SPACE", "off") == "on"
                        and getattr(self._match_session(addr), "space_module", None) is None
                        and not self.__dict__.setdefault("_space_sent", {}).get(addr)
                        and time.time() - self.__dict__.setdefault("_battle_t0", {}).get(addr, float("inf"))
                        >= float(os.environ.get("BATTLE_SPACE_DELAY", "20"))):
                    self._space_sent[addr] = True
                    self.__dict__.setdefault("_flight", {})[addr] = {"t0": time.time(), "step": 0}
                    import battle.wire as battle_flow
                    stage = 1.0 + (time.time() - self._battle_t0[addr])      # BigWorld.serverTime right now
                    space = battle_flow.debug_command(f"spacet {stage:.3f}", int(os.environ.get("BATTLE_MAP", "700")),
                                                      self._battle_match(addr))
                    print(f"      [BATTLE] space entity (pre-start countdown) -> {len(space)}B")
                    self._send_bundle(addr, space, self._last_client_seq.get(addr), bytes(bf_key))

                # Lab-only. Normal play ignores trigger_battle.txt so a leftover file cannot
                # teleport, force a win, or skip the aircraft.
                lab = os.environ.get("ROS_ENV", "normal").strip().lower() in ("development", "testing")
                trig_battle = _trigger_file("trigger_battle.txt") if lab and self._in_battle.get(addr) else None
                if trig_battle:
                    import battle.wire as battle_flow
                    try:
                        battle_flow.reload_all()        # edit battle/wire without a restart
                        lines = open(trig_battle).read().splitlines()
                        os.remove(trig_battle)
                        for line in lines:
                            data = battle_flow.debug_command(line, int(os.environ.get("BATTLE_MAP", "700")), self._battle_match(addr))
                            if data:
                                print(f"      [BATTLE] trigger {line!r} -> {data.hex()}")
                                self._send_bundle(addr, data, self._last_client_seq.get(addr), bytes(bf_key))
                    except Exception as e:
                        print(f"      [BATTLE] trigger failed: {e!r}")

                # Check if client requested skip tutorial / leave dynamic space (SKIP button in HUD)
                if any(m == 0xFD and len(p) >= 1 and p[0] in (0x7D, 0x58, 0x78, 0x71) for m, p in msgs):
                    print("      [BASEAPP] Client requested leave tutorial -> transitioning to Athlete (Lobby)...")
                    self._transition_to_athlete(addr, bytes(bf_key))

                # Gateway restart keeps the client's encrypted channel (key on disk) but this
                # process never created the Athlete. Equip, unload, gender and suit calls are
                # 0xF9+; marking the hall entered here handles them without sending enterHall again.
                if (not self._athlete_sent.get(addr) and not self._in_battle.get(addr)
                        and not self._handshake_done.get(addr)
                        and any(m in (0xF9, 0xFA, 0xFB, 0xFC, 0xFD, 0xD0) for m, _ in msgs)):
                    if runtime.resume_linked_login():
                        self._athlete_sent[addr] = True
                        self._hall_entered[addr] = True
                        self._handshake_done[addr] = True
                        saved_seq = runtime.saved_server_seq()
                        if saved_seq is not None and saved_seq > self._seq.get(addr, 0):
                            self._seq[addr] = saved_seq
                        print(f"      [BASEAPP] resumed lobby session uid={account_link.login_gid()} seq={self._seq.get(addr, 0)}")

                # Check if Athlete has entered and needs hall ready calls
                if self._athlete_sent.get(addr) and addr not in self._hall_entered:
                    if any(m in (0xF9, 0xFA, 0xFB, 0xFC, 0xFD, 0xD0) for m, _ in msgs):
                        self._send_enter_hall_calls(addr, bytes(bf_key))

                self._maybe_seq_sweep(addr, bf_key)
                self._maybe_christmas(addr, bf_key)
                self._maybe_banner(addr, bf_key)

                # Athlete client->server requests (exposed base methods), decoded by name
                # (athlete_requests.py; ids fitted on real traffic).
                if self._athlete_sent.get(addr) and not self._in_battle.get(addr):
                    self._last_bf[addr] = bytes(bf_key)
                    for m, p in msgs:
                        call = athlete_requests.decode(m, p)
                        if call:
                            body += self._dispatch_athlete(addr, call[0], call[1])

                # Account.handshake = exposed base method 5 -> msg 0xC5 (confirmed). Answer with
                # Account client methods (parse order: iProxy 0-10, iQueue 11-12, iActivation 13,
                # iChildCare 14-16, Account: loadSceneAfterReconnect 17, onLogin 18, onChannelLogin 19).
                if (any(m == 0xC5 for m, _ in msgs) and addr not in self._handshake_done
                        and os.environ.get("SWITCH_TO", "athlete") == "athlete"):
                    # Direct route: Account -> Athlete (hall/lobby player, client type 56).
                    # Completely bypasses tutorial / battleground map 701.
                    self._handshake_done[addr] = True
                    body += b"\x04\x00"                              # resetEntities(False)
                    body += runtime.athlete_create_message()
                    print(f"      [BASEAPP] Account.handshake -> resetEntities + createBasePlayer(Athlete)")
                    if os.environ.get("ATHLETE_CELL", "off") == "on":
                        ccp = (struct.pack("<II", int(os.environ.get("CCP_SPACE", "1")), 0) +
                               struct.pack("<3f", 0.0, 0.0, 0.0) + struct.pack("<3f", 0.0, 0.0, 0.0))
                        body += b"\x06" + struct.pack("<H", len(ccp)) + ccp
                        print("      [BASEAPP] + createCellPlayer(Athlete)")
                    self._athlete_sent[addr] = True
                    delay = float(os.environ.get("HALL_DELAY", "2.0"))
                    runtime.asyncio.get_event_loop().call_later(
                        delay, self._send_enter_hall_calls, addr, bytes(bf_key))
                    print(f"      [BASEAPP] Scheduled _send_enter_hall_calls in {delay}s")
                elif (any(m == 0xC5 for m, _ in msgs) and addr not in self._handshake_done
                        and os.environ.get("SWITCH_TO", "athlete") == "avatar"):
                    # Tutorial route: Account -> battle Avatar in a space (loads map 701).
                    self._handshake_done[addr] = True
                    cbp_msg, ccp_msg = runtime.avatar_create_messages()
                    body += b"\x04\x00" + cbp_msg + ccp_msg       # resetEntities + base + cell
                    print("      [BASEAPP] Account.handshake -> resetEntities + createBasePlayer/createCellPlayer(Avatar)")
                    if os.environ.get("AUTO_TRANSITION_HALL", "on") == "on":
                        t_delay = float(os.environ.get("TRANSITION_DELAY", "2.5"))
                        runtime.asyncio.get_event_loop().call_later(
                            t_delay, self._transition_to_athlete, addr, bytes(bf_key))
                        print(f"      [BASEAPP] Scheduled auto-transition to Athlete (Lobby) in {t_delay}s")
                if any(m == 0xC5 for m, _ in msgs) and addr not in self._handshake_done:
                    self._handshake_done[addr] = True
                    eid = int(os.environ.get("CBP_ID", "10001"), 0)
                    sauth = {"uid": str(account_link.current_gid()),
                             "aid": str(account_link.current_gid()),
                             "token": "localguesttoken0001", "login_type": 7}
                    import pickle
                    i_ch = int(os.environ.get("IDX_ONCHANNELLOGIN", "19"))
                    i_lg = int(os.environ.get("IDX_ONLOGIN", "18"))
                    calls = runtime.client_method(i_ch, eid, b"\x00" + runtime._bw_blob(pickle.dumps(sauth, protocol=2)))
                    if os.environ.get("SEND_ONLOGIN", "on") == "on":
                        calls += runtime.client_method(i_lg, eid, struct.pack("<i", 0) + runtime._bw_blob(b""))
                    # The client defers createCellPlayer (~1s, prerequisites); calls that arrive
                    # before the player has entered stay buffered forever, so send them later.
                    delay = float(os.environ.get("METHOD_DELAY", "3.0"))
                    runtime.asyncio.get_event_loop().call_later(delay, self._send_bundle, addr, calls, None, bytes(bf_key))
                    print(f"      [BASEAPP] handshake -> onChannelLogin(idx {i_ch}, OK) + onLogin(idx {i_lg}, OK) in {delay}s")
                if addr not in self._player_created and any(m == 0x08 for m, _ in msgs):   # only after enableEntities (earlier copies are dropped)
                    cbp_type = int(os.environ.get("CBP_TYPE", "41"), 0)
                    cbp_id = int(os.environ.get("CBP_ID", "10001"), 0)
                    cbp_payload = (struct.pack("<I", cbp_id) + struct.pack("<H", cbp_type) +
                                   runtime.build_base_player_props(os.environ.get("CBP_PROPS", "account")))
                    msg_create = b"\x05" + struct.pack("<H", len(cbp_payload)) + cbp_payload
                    body += msg_create
                    # Entity-method calls are only dispatched to entities in ClientApp's "entered"
                    # map (onEntityMethod @+0x91e960 buffers the rest in +0x1088). createCellPlayer
                    # -> onCellPlayerCreate + onEntityEnter(+0x91d214) moves the player in and
                    # replays buffered calls. Payload: spaceID, vehicleID, pos xyz, yaw/pitch/roll.
                    if os.environ.get("SEND_CELL_PLAYER", "off") == "on":
                        ccp = (struct.pack("<II", int(os.environ.get("CCP_SPACE", "1")), 0) +
                               struct.pack("<3f", 0.0, 0.0, 0.0) + struct.pack("<3f", 0.0, 0.0, 0.0))
                        body += b"\x06" + struct.pack("<H", len(ccp)) + ccp
                        print(f"      [BASEAPP] + createCellPlayer(space={os.environ.get('CCP_SPACE', '1')})")
                    self._player_created[addr] = True
                    print(f"      [BASEAPP] enableEntities seen -> createBasePlayer(id={cbp_id}, type={cbp_type}, {len(cbp_payload)}B)")
                
                # Keepalive: the client drops the channel after 10s without inbound traffic
                # (REASON_INACTIVITY), and rejects bare 2-byte packets as "undersize". So when
                # there is nothing else to send, re-ACK the latest reliable client seq
                # (client logs re-acks as "already acked packet (ok)").
                if client_seq is not None:
                    self._last_client_seq[addr] = client_seq
                elif not body:
                    client_seq = self._last_client_seq.get(addr)
                    if client_seq is None:
                        return

                self._send_bundle(addr, body, client_seq, bytes(bf_key))
            except Exception as e:
                import traceback
                print(f"  [{ts}] [BASEAPP ERROR] {e}\n{traceback.format_exc()}")
    def _bind_session(self, addr, sess):
        """Make `sess` the player on BaseApp address `addr` and load it into the globals."""
        for a, s in list(self._sess.items()):
            if s is sess and a != addr:
                del self._sess[a]
        old = self._sess.get(addr)
        if old is not None and old is not sess:
            old["addr"] = None
        self._sess[addr] = sess
        sess["addr"] = addr
        session_state._activate(sess)
    def _select_session(self, addr, data):
        """Pick the player a BaseApp packet belongs to. The login socket and the BaseApp socket
        of a client have different ports (and the session id is the same constant for every
        client), so a BaseApp login request takes a login that has no channel yet; a wrong guess
        is corrected by the decrypt check in the encrypted-traffic branch."""
        if data[:3] == b"\x01\x00\x00":                     # BaseApp login request
            owner = session_state._session_for_baseapp_login(addr, data)
            if owner is not None:
                self._bind_session(addr, owner)             # this login's key, whatever was bound
                return
            cur = self._sess.get(addr)
            if cur is not None:
                if not cur["confirmed"]:
                    cur["tried"].add(addr)                  # its key did not work for this client
                cur["addr"] = None
                del self._sess[addr]
            free = [s for s in session_state._SESSIONS if s["addr"] is None and addr not in s["tried"]]
            if not free:
                free = [s for s in session_state._SESSIONS if s["addr"] is None]
                for s in free:
                    s["tried"].discard(addr)
            if free:
                self._bind_session(addr, free[-1])
            elif cur is not None:
                self._bind_session(addr, cur)
            elif session_state._SESSIONS:
                self._bind_session(addr, session_state._SESSIONS[-1])
            return
        sess = self._sess.get(addr)
        if sess is None and session_state._SESSIONS:
            unbound = [s for s in session_state._SESSIONS if s["addr"] is None]
            sess = (unbound or session_state._SESSIONS)[-1]
            self._bind_session(addr, sess)
        elif sess is not None:
            session_state._activate(sess)
    def _enter_addr(self, addr):
        """Timer callbacks: load the player of `addr` before touching account state."""
        sess = self._sess.get(addr)
        if sess is not None:
            session_state._activate(sess)
    def _keepalive(self, addr, bf_key, gen):
        """Timer keepalive: retransmits unacked reliable packets every 0.3s-0.5s until ACKed,
        and sends keepalive ACKs to prevent channel timeout."""
        self._enter_addr(addr)
        import time as _t, auth.loginapp as loginapp
        if gen != self._ka_gens.get(addr, 0):
            return
        now = _t.time()
        last = self._last_recv.get(addr)
        if runtime.PEER_TIMEOUT > 0 and last is not None and now - last > runtime.PEER_TIMEOUT:
            self._drop_dead_peer(addr, now - last)
            return
        _flag1 = os.path.join(runtime._SERVER_DIR, "harness", "push_now.flag")
        _flag2 = os.path.join(os.path.dirname(runtime._SERVER_DIR), "harness", "push_now.flag")
        _flag = _flag1 if os.path.exists(_flag1) else (_flag2 if os.path.exists(_flag2) else None)
        if _flag:
            try:
                os.remove(_flag)
                self._push_appearance(addr, bytes(bf_key))
            except Exception as e:
                print(f"      [BASEAPP] push_now failed: {e}")
        c_seq = self._last_client_seq.get(addr)

        # Retransmit unacked reliable packets:
        unacked = self._unacked_packets.get(addr, {})
        for s, info in list(unacked.items()):
            if now - info['time'] >= 0.5:
                fl = info['fl']
                body = info['body']
                footer = info['footer_prefix']
                if c_seq is not None:
                    fl |= 0x0004
                    footer = footer + struct.pack("<I", c_seq) + b"\x01"
                else:
                    fl &= ~0x0004
                cleartext = struct.pack("<H", fl) + body + footer
                pad_len = 8 - (len(cleartext) % 8)
                padded = cleartext + b"\x00" * (pad_len - 1) + bytes([pad_len])
                enc = loginapp.custom_bf_encrypt(bf_key, padded)
                self.transport.sendto(enc, addr)
                info['time'] = now
                print(f"  [{_t.strftime('%H:%M:%S')}] [BASEAPP RESEND] seq={s} ack={c_seq} ({len(enc)}B) to {addr}")

        # In the hall the client drops the connection (and re-logs in) when it receives no real
        # game message for ~30 s (GameInit CLIENT_INACTIVE_HALL_TIME); bare acks do not count.
        hb = float(os.environ.get("HALL_HEARTBEAT", "8"))
        if (hb > 0 and self._hall_entered.get(addr) and not unacked and c_seq is not None
                and now - getattr(self, "_last_hb", {}).get(addr, 0) > hb):
            if not hasattr(self, "_last_hb"):
                self._last_hb = {}
            self._last_hb[addr] = now
            try:
                self._send_bundle(addr, runtime.athlete_method(
                    "onSyncSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_FORCE_UPGRADE") + b"\x00", quiet=True),
                    c_seq, bf_key)
            except Exception as e:
                print(f"      [BASEAPP] heartbeat failed: {e}")

        # Game clock. BigWorld.serverTime (ticks / 10 + 1) only moves when the server sends setGameTime
        # (ClientInterface id 3, u32 ticks); the pre-start countdown counts against it. Ticks start at 0
        # when the avatar is created, so serverTime = 1.0 + seconds in the match. BATTLE_GAMETIME=off disables.
        if (self._in_battle.get(addr) and c_seq is not None and not unacked
                and os.environ.get("BATTLE_GAMETIME", "on") == "on"
                and now - self.__dict__.setdefault("_last_gt", {}).get(addr, 0) >= 1.0):
            self._last_gt[addr] = now
            t0 = self.__dict__.setdefault("_battle_t0", {}).get(addr, now)
            try:
                self._send_bundle(addr, b"\x03" + struct.pack("<I", int(max(0.0, now - t0) * 10)), c_seq, bf_key)
            except Exception as e:
                print(f"      [BASEAPP] game time failed: {e}")

        # Flight sequence after the pre-start countdown (battle_flow.FLIGHT_STEPS): plane, BEFORE_FIGHT, in the air.
        # BATTLE_FLIGHT=off disables it; BATTLE_PREPARE is the countdown length in seconds (the client's 79).
        flight = self.__dict__.setdefault("_flight", {}).get(addr)
        if (flight is not None and self._in_battle.get(addr) and c_seq is not None and not unacked
                and os.environ.get("BATTLE_FLIGHT", "off") == "on"):
            import battle.wire as battle_flow
            if flight["step"] < len(battle_flow.FLIGHT_STEPS):
                delay, lines = battle_flow.FLIGHT_STEPS[flight["step"]]
                if now >= flight["t0"] + float(os.environ.get("BATTLE_PREPARE", "79")) + delay:
                    flight["step"] += 1
                    stage = "%.3f" % (1.0 + (now - self.__dict__.setdefault("_battle_t0", {}).get(addr, now)))
                    try:
                        for line in lines:
                            data = battle_flow.debug_command(line.format(stage=stage),
                                                             int(os.environ.get("BATTLE_MAP", "700")), self._battle_match(addr))
                            if data:
                                print(f"      [BATTLE] flight {line.format(stage=stage)!r}")
                                self._send_bundle(addr, data, c_seq, bf_key)
                    except Exception as e:
                        print(f"      [BATTLE] flight step failed: {e!r}")

        # If no unacked packets, send regular keepalive ACK:
        if not unacked and c_seq is not None and now - self._last_sent_ka.get(addr, 0) > 1.0:
            self._last_sent_ka[addr] = now
            self._send_bundle(addr, b"", c_seq, bf_key)

        runtime.asyncio.get_event_loop().call_later(0.3, self._keepalive, addr, bf_key, gen)
    def _maybe_seq_sweep(self, addr, bf_key):
        """Replay one outfit update across a sequence range.

        After a gateway restart the client's next reliable number is unknown. Numbers it
        has already accepted are ignored; the first new number is applied, and the
        following ones in this range apply the same worn-clothes list. ``seq_sweep.txt``
        is two integers, start and end, and is deleted once read.
        """
        path = _trigger_file("seq_sweep.txt")
        if not path:
            return
        try:
            parts = open(path, encoding="utf-8").read().split()
            start, end = int(parts[0]), int(parts[1])
        except (OSError, ValueError, IndexError):
            print("      [BASEAPP] seq_sweep.txt needs two integers: start end")
            return
        try:
            os.remove(path)
        except OSError:
            pass
        if end < start or end - start > 2000:
            print(f"      [BASEAPP] seq sweep {start}..{end} refused")
            return
        if not self._athlete_sent.get(addr):
            if not runtime.resume_linked_login():
                print("      [BASEAPP] seq sweep skipped: no lobby session")
                return
            self._athlete_sent[addr] = True
            self._hall_entered[addr] = True
            self._handshake_done[addr] = True
        outfit = self._session_outfit(addr)
        body = self._outfit_calls(outfit, "wear")
        self._seq[addr] = start
        c_seq = self._last_client_seq.get(addr)
        print(f"      [BASEAPP] seq sweep {start}..{end} wear={list(outfit.wear)}")
        for _ in range(start, end + 1):
            self._send_bundle(addr, body, c_seq, bytes(bf_key), track=False, quiet=True)
        runtime.remember_server_seq(self._seq[addr])
        print(f"      [BASEAPP] seq sweep done, next={self._seq.get(addr, 0)}")

    def _maybe_christmas(self, addr, bf_key):
        """Push the Christmas lobby onto a client that is already in game.

        A fresh login applies the same season from ``athlete_create_message``.
        ``christmas.txt`` is for a gateway restart under that live client, and
        it is deleted once read.
        """
        path = _trigger_file("christmas.txt")
        if not path:
            return
        try:
            os.remove(path)
        except OSError:
            pass
        import modules.events.christmas as christmas
        if not christmas.enabled():
            return
        if not self._athlete_sent.get(addr):
            if not runtime.resume_linked_login():
                print("      [BASEAPP] christmas push skipped: no lobby session")
                return
            self._athlete_sent[addr] = True
            self._hall_entered[addr] = True
            self._handshake_done[addr] = True
            saved_seq = runtime.saved_server_seq()
            if saved_seq is not None and saved_seq > self._seq.get(addr, 0):
                self._seq[addr] = saved_seq
        missing = christmas.apply(session_state.LOGIN_STATE)
        outfit = self._session_outfit(addr)
        body = christmas.notice_calls() + self._outfit_calls(outfit, "theme")
        if missing:
            body += self._grant_props(missing, force=True, addr=addr)
        self._send_bundle(addr, body, self._last_client_seq.get(addr), bytes(bf_key))
        print(f"      [BASEAPP] christmas push theme={outfit.theme} granted={missing} seq={self._seq.get(addr, 0)}")

    def _maybe_banner(self, addr, bf_key):
        """Push the lobby banner onto a client already in the hall.

        ``banner.txt`` is deleted once read. A fresh login answers the same
        payload from queryAvailableAdvertisement.
        """
        path = _trigger_file("banner.txt")
        if not path:
            return
        try:
            os.remove(path)
        except OSError:
            pass
        import modules.events.christmas as christmas
        ads = christmas.advertisements()
        if not ads:
            return
        if not self._athlete_sent.get(addr):
            if not runtime.resume_linked_login():
                print("      [BASEAPP] banner push skipped: no lobby session")
                return
            self._athlete_sent[addr] = True
            self._hall_entered[addr] = True
            self._handshake_done[addr] = True
            saved_seq = runtime.saved_server_seq()
            if saved_seq is not None and saved_seq > self._seq.get(addr, 0):
                self._seq[addr] = saved_seq
        import pickle
        body = runtime.athlete_method(
            "onQueryAvailableAdvertisement",
            runtime._bw_blob(pickle.dumps(ads, protocol=2)))
        self._send_bundle(addr, body, self._last_client_seq.get(addr), bytes(bf_key))
        print(f"      [BASEAPP] banner push {len(ads)} seq={self._seq.get(addr, 0)}")

    def _send_bundle(self, addr, body, client_seq, bf_key, reliable=None, track=True, quiet=False):
        """Build, encrypt and send one on-channel packet.
        Footer layout (confirmed: client ACKs our seqs with this):
          [body] [seq u32 LE, if HAS_SEQUENCE] [ack u32 LE ...] [nAcks u8, if HAS_ACKS]
        reliable=None: reliable when body is non-empty. reliable=True with an empty body is the
        hall_gate probe (the client ACKs it and dispatches nothing)."""
        import time as _t, auth.loginapp as loginapp
        if self._in_battle.get(addr):
            try:
                import battle.matchmaking.room as match_room; match_room.on_reply(self, addr, body)   # lane 6: state seen by others
            except Exception as e:
                print(f"      [ROOM] state relay failed: {e!r}")
        max_body = int(os.environ.get("FRAG_BODY", "1200"))
        if len(body) > max_body:
            # Never split a message header across fragments: the client drops the whole bundle
            # ("Got corrupted message header"). FRAG_SPLIT=blind restores the old fixed cuts.
            import network.mercury.fragment as mercury_frag
            if os.environ.get("FRAG_SPLIT", "messages") == "blind":
                chunks = [body[i:i + max_body] for i in range(0, len(body), max_body)]
                bad = mercury_frag.header_split_points(body, max_body)
                if bad:
                    print(f"      [BASEAPP] FRAG_SPLIT=blind cuts {len(bad)} message header(s) at {bad[:8]}")
            else:
                chunks = mercury_frag.split_bundle(body, max_body)
                bad = mercury_frag.header_split_points(body, max_body)
                if bad:
                    print(f"      [BASEAPP] fragments cut at message boundaries ({len(bad)} header(s) a fixed cut would split)")
            first = self._seq.get(addr, 0)
            last = first + len(chunks) - 1
            for n, chunk in enumerate(chunks):
                seq = self._seq.get(addr, 0)
                self._seq[addr] = seq + 1
                fl = 0x0008 | 0x0010 | 0x0040 | 0x0020
                footer_prefix = struct.pack("<II", first, last) + struct.pack("<I", seq)
                footer = footer_prefix
                if client_seq is not None and n == 0:
                    fl |= 0x0004
                    footer += struct.pack("<I", client_seq) + b"\x01"
                cleartext = struct.pack("<H", fl) + chunk + footer
                pad_len = 8 - (len(cleartext) % 8)
                padded = cleartext + b"\x00" * (pad_len - 1) + bytes([pad_len])
                self.transport.sendto(loginapp.custom_bf_encrypt(bf_key, padded), addr)
                now = _t.time()
                self._unacked_packets.setdefault(addr, {})[seq] = {
                    'fl': fl, 'body': chunk, 'footer_prefix': footer_prefix, 'time': now, 'sent': now
                }
                print(f"  [{_t.strftime('%H:%M:%S')}] [BASEAPP SEND] fragment {n + 1}/{len(chunks)} seq={seq} [{first}..{last}] {len(padded)}B")
            runtime.remember_server_seq(self._seq[addr])
            return
        fl = 0x0008                              # ON_CHANNEL
        footer_prefix = b""
        sent_seq = None
        if (bool(body) if reliable is None else reliable):
            fl |= 0x0010 | 0x0040                # RELIABLE | HAS_SEQUENCE
            sent_seq = self._seq.get(addr, 0)
            footer_prefix = struct.pack("<I", sent_seq)
            self._seq[addr] = sent_seq + 1
            if not quiet:
                runtime.remember_server_seq(self._seq[addr])
        footer = footer_prefix
        if client_seq is not None:
            fl |= 0x0004                         # HAS_ACKS
            footer += struct.pack("<I", client_seq) + b"\x01"
        cleartext = struct.pack("<H", fl) + body + footer
        pad_len = 8 - (len(cleartext) % 8)
        padded = cleartext + b"\x00" * (pad_len - 1) + bytes([pad_len])
        enc = loginapp.custom_bf_encrypt(bf_key, padded)
        self.transport.sendto(enc, addr)
        if sent_seq is not None and track:
            now = _t.time()
            self._unacked_packets.setdefault(addr, {})[sent_seq] = {
                'fl': fl, 'body': body, 'footer_prefix': footer_prefix, 'time': now, 'sent': now
            }
        if not quiet:
            print(f"  [{_t.strftime('%H:%M:%S')}] [BASEAPP SEND] flags=0x{fl:04x} {len(enc)}B seq={sent_seq} ack={client_seq} pt={cleartext.hex()}")
    def __getattr__(self, name):
        if name in {"__init__", "__getattr__", "_athlete_handlers"}:
            raise AttributeError(name)
        handlers = self.__dict__.get("_athlete_handlers")
        if handlers is None:
            from protocol.athlete.handlers.requests import AthleteHandlers
            handlers = AthleteHandlers(self)
            self.__dict__["_athlete_handlers"] = handlers
        if name in type(handlers).__dict__ or name in handlers.__dict__:
            return getattr(handlers, name)
        raise AttributeError(name)


async def start_tcp_gate():
    loop = runtime.asyncio.get_event_loop()
    servers = []
    for port in (runtime.GATE_TCP_PORT, 25000):   # 25000 = game server port from server_list_ad.txt
        servers.append(await runtime.asyncio.start_server(tcp_gate.handle_gate_client, runtime.HOST_IP, port))
        print(f"[*] NeoX TCP Gate Listener started on {runtime.HOST_IP}:{port}")
        await loop.create_datagram_endpoint(lambda p=port: GateUDP(p), local_addr=(runtime.HOST_IP, port))
        print(f"[*] NeoX UDP Gate Listener started on {runtime.HOST_IP}:{port}")
    await runtime.asyncio.gather(*(s.serve_forever() for s in servers))


from network.http.server import (  # noqa: E402
    LoggingTLSServer,
    RoSHTTPHandler,
    Stub8080Handler,
    start_http_server,
    start_https_server,
    start_stub_8080,
)
