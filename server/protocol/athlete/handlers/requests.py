"""Athlete request families.

Methods keep the ``GateUDP`` attribute names. Names that are not defined here
fall through to the UDP controller (session caches, keepalive, ``_send_bundle``).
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
from core.paths import BF_KEY_FILE, CERTS_DIR, EXTRACT_DIR, PORTRAITS_DIR, SERVER_ROOT, TCP_CAPTURE_FILE
import lobby.runtime as runtime
import sessions.state as session_state


class AthleteHandlers:
    def __init__(self, gate):
        self.__dict__["_gate"] = gate

    def __getattribute__(self, name):
        """Gate instance values win, then this class, then GateUDP methods.

        Tests patch ``udp._settle`` and ``udp._mail_busy`` on the gate. When the
        handler and the gate were one object, those assignments shadowed methods.
        """
        if name in ("__dict__", "__class__"):
            return object.__getattribute__(self, name)
        store = object.__getattribute__(self, "__dict__")
        if name == "_gate":
            return store["_gate"]
        gate = store.get("_gate")
        if gate is not None and name in gate.__dict__:
            return gate.__dict__[name]
        try:
            return object.__getattribute__(self, name)
        except AttributeError:
            if gate is None:
                raise
        for cls in type(gate).__mro__:
            if name in cls.__dict__:
                value = cls.__dict__[name]
                getter = getattr(value, "__get__", None)
                return getter(gate, type(gate)) if getter is not None else value
        raise AttributeError(name)

    def _send_enter_hall_calls(self, addr, bf_key):
        self._enter_addr(addr)
        if self._hall_entered.get(addr):
            return
        self._hall_entered[addr] = True
        import pickle
        if session_state._ACTIVE is not None and session_state._ACTIVE.get("banned"):
            # Original kick path: Athlete.onKickOff() sets Globals.showKickOffDes, then
            # ClientInterface.loggedOff (map seq 119 - 21 = wire 0x62, 1-byte reason) drops the
            # connection; UILogin.on_enter shows the kick-off dialog on the login screen.
            print(f"      [BASEAPP] -> banned account: Athlete.onKickOff + loggedOff")
            self._send_bundle(addr, runtime.athlete_method("onKickOff", b"") + b"\x62\x00",
                              self._last_client_seq.get(addr), bytes(bf_key))
            return
        if runtime.is_new_account():
            print(f"      [BASEAPP] -> New account detected! Sending Athlete.showSelectCharacter...")
            calls = (runtime.athlete_method("onLogin", struct.pack("<i", 0) + runtime._bw_blob(b"")) +
                     runtime.athlete_method("showSelectCharacter", struct.pack("<I", 0)))
            cur_seq = self._last_client_seq.get(addr)
            self._send_bundle(addr, calls, cur_seq, bytes(bf_key))
            print(f"      [BASEAPP] Sent Athlete.onLogin + showSelectCharacter")
        else:
            name = runtime.get_account_name()
            print(f"      [BASEAPP] -> Existing account ({name})! Sending onLogin + enterHall(1)...")
            # No-reset transition: the tutorial Avatar is still in the world (it kept
            # Globals.player set so the Athlete could pass prerequisites). Remove it with
            # leaveAoI (ClientInterface 15, var16) while map 701 is still loaded, before
            # enterHall tears the level down (its leaveWorld fails during level destroy).
            pre = b""
            if (os.environ.get("TRANSITION_RESET", "on") != "on"
                    and os.environ.get("LEAVE_OLD_AVATAR", "on") == "on"):
                av = struct.pack("<I", int(os.environ.get("AVATAR_ID", "10003")))
                n_leave = int(os.environ.get("LEAVE_COUNT", "2"))      # client logs enterCount 2
                pre = (b"\x0f" + struct.pack("<H", len(av)) + av) * n_leave
                if os.environ.get("LEAVE_MODE", "aoi") == "reset":
                    pre = b"\x04\x01"        # resetEntities(keepPlayerOnBase=True)
                print(f"      [BASEAPP] -> leaveAoI(old Avatar {os.environ.get('AVATAR_ID', '10003')}) x{n_leave}")
                gap = float(os.environ.get("LEAVE_GAP", "1.5"))
                if gap > 0 and not getattr(self, "_leave_sent", {}).get(addr):
                    # Own packet first; re-enter this method after the gap for the hall calls.
                    self._leave_sent = getattr(self, "_leave_sent", {})
                    self._leave_sent[addr] = True
                    self._hall_entered[addr] = False
                    self._send_bundle(addr, pre, self._last_client_seq.get(addr), bytes(bf_key))
                    runtime.asyncio.get_event_loop().call_later(gap, self._send_enter_hall_calls, addr, bytes(bf_key))
                    return
                if gap > 0:
                    pre = b""
            calls = pre + (
                runtime.athlete_method("onLogin", struct.pack("<i", 0) + runtime._bw_blob(b"")) +
                runtime.athlete_method("onRoleCreateSuc", struct.pack("<i", 1)) +
                runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_FORCE_UPGRADE") + b"\x00") +
                runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_FORCE_UPGRADE") + b"\x00") +
                # iRank.tryGetGeoPos passes getNationalFlag() straight into updatePlayerLBSData.
                # That value is unicode, the method wants a byte string, and the TypeError aborts
                # enterHallUI. The client skips the call when this switch is off.
                runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_LBS_RANK") + b"\x00") +
                runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_LBS_RANK") + b"\x00") +
                self._lobby_data_calls()
            )
            cur_seq = self._last_client_seq.get(addr)
            self._send_bundle(addr, calls, cur_seq, bytes(bf_key))
            print(f"      [BASEAPP] Sent Athlete.onLogin + onRoleCreateSuc + switches + lobby data")
            
            # Send enterHall cleanly in its own bundle to avoid fragmentation corruption.
            hall_call = runtime.athlete_method("enterHall", runtime._first_login_today())
            if os.environ.get("HALL_GATE", "on") == "off":
                runtime.asyncio.get_event_loop().call_later(
                    0.2, self._send_bundle, addr, hall_call, self._last_client_seq.get(addr), bytes(bf_key)
                )
                print(f"      [BASEAPP] Scheduled enterHall in 0.2s")
            else:
                # Hold enterHall until the client's game thread is responsive (hall_gate.py).
                self._start_hall_gate(addr, hall_call, bytes(bf_key))
            if os.environ.get("PORTRAIT_SYNC", "on") != "off":
                runtime.asyncio.get_event_loop().call_later(
                    float(os.environ.get("PORTRAIT_DELAY", "12")),
                    self._sync_lobby_portrait, addr, bytes(bf_key))
            # Hall hero model needs a dress refresh after UIMain exists (loader stays None otherwise).
            if os.environ.get("UNLOCK_ALL", __import__("core.config", fromlist=["unlock_all"]).unlock_all()) == "calls":
                runtime.asyncio.get_event_loop().call_later(float(os.environ.get("UNLOCK_DELAY", "20")),
                                                    self._unlock_all_batch, addr, bytes(bf_key), 0)
            for t in [float(x) for x in os.environ.get("APPEARANCE_PUSH", "").split(",") if x.strip()]:
                runtime.asyncio.get_event_loop().call_later(t, self._push_appearance, addr, bytes(bf_key))
    def _start_hall_gate(self, addr, hall_call, bf_key):
        """Send enterHall once hall_gate.HallGate says the client is responsive."""
        import time as _t, lobby.hall_gate as hall_gate
        gate = hall_gate.HallGate(_t.time(),
                                  settle=float(os.environ.get("HALL_GATE_SETTLE", "1.0")),
                                  busy_after=float(os.environ.get("HALL_GATE_BUSY", "0.25")),
                                  max_wait=float(os.environ.get("HALL_GATE_MAX", "60")),
                                  probe_every=float(os.environ.get("HALL_GATE_PROBE", "2.0")))
        print(f"      [BASEAPP] enterHall held until the client is responsive "
              f"(settle={gate.settle}s busy={gate.busy_after}s max={gate.max_wait}s)")
        runtime.asyncio.get_event_loop().call_later(0.1, self._hall_gate_tick, addr, hall_call, bf_key, gate,
                                            self._ka_gens.get(addr, 0))
    def _hall_gate_tick(self, addr, hall_call, bf_key, gate, gen):
        import time as _t, lobby.hall_gate as hall_gate
        if gen != self._ka_gens.get(addr, 0):            # client logged in again: drop this gate
            return
        self._enter_addr(addr)
        now = _t.time()
        sent = [info.get('sent', info['time']) for info in self._unacked_packets.get(addr, {}).values()]
        unacked_age = now - min(sent) if sent else None
        if (unacked_age is not None and unacked_age > gate.busy_after
                and not getattr(gate, "_logged_block", False)):
            gate._logged_block = True
            print(f"      [DEBUG] hall gate blocked: oldest unacked {unacked_age:.1f}s, "
                  f"{len(sent)} reliable packet(s) still open")
        action = gate.step(now, unacked_age)
        if action == hall_gate.SEND:
            note = "after a client stall" if gate.blocked else "client responsive"
            print(f"      [BASEAPP] -> Athlete.enterHall ({note}, {now - gate.t0:.1f}s after lobby data)")
            self._send_bundle(addr, hall_call, self._last_client_seq.get(addr), bf_key)
            # Phone/Note10: first enterHall can still race Scene registration; one retry helps.
            retry = float(os.environ.get("HALL_ENTER_RETRY", "8"))
            if retry > 0:
                runtime.asyncio.get_event_loop().call_later(
                    retry, self._retry_enter_hall, addr, hall_call, bf_key, gen)
            if os.environ.get("PUSH_APPEARANCE_AFTER_HALL", "on") == "on":
                delay = float(os.environ.get("APPEAR_PUSH_DELAY", "2"))
                runtime.asyncio.get_event_loop().call_later(delay, self._push_appearance, addr, bytes(bf_key))
            return
        if action == hall_gate.PROBE:
            self._send_bundle(addr, b"", self._last_client_seq.get(addr), bf_key, reliable=True)
        runtime.asyncio.get_event_loop().call_later(0.1, self._hall_gate_tick, addr, hall_call, bf_key, gate, gen)
    def _retry_enter_hall(self, addr, hall_call, bf_key, gen):
        """Second enterHall if the client never left the login menu (Scene race on phone)."""
        if gen != self._ka_gens.get(addr, 0):
            return
        if self._in_battle.get(addr):
            return
        # Hall traffic (e.g. createHallTeam / store) means the first enterHall stuck; skip retry.
        # Cheap heuristic: if we already marked hall and the client keeps only msg-12 probes, resend.
        import time as _t
        print(f"      [BASEAPP] -> Athlete.enterHall (retry {os.environ.get('HALL_ENTER_RETRY', '8')}s)")
        self._send_bundle(addr, hall_call, self._last_client_seq.get(addr), bf_key)
    def _dispatch_athlete(self, addr, name, args):
        """_athlete_request with its latency and reply size recorded in perf_monitor.MONITOR
        under "Athlete.<name>" (in memory only; no I/O on this path)."""
        with perf_monitor.MONITOR.measure("Athlete." + name) as m:
            reply = self._athlete_request(addr, name, args)
            m.bytes = len(reply or b"")
        return reply
    def _athlete_request(self, addr, name, args):
        """Reply to one decoded Athlete base call. Unknown names are only logged."""
        import time as _t
        rd = athlete_requests.Reader(args)
        py = athlete_requests.py
        if name not in athlete_requests.QUIET:
            print(f"      [BASEAPP] <- Athlete.{name} args={args.hex()[:80]}")
        try:
            if name == "createCharacter":
                requested_type = rd.i32()
                char_name = rd.string()
                # Whatever the client sends, the account plays the normal male or female hero.
                career_type = hero_rules.normalize_hero(requested_type, runtime.get_account_gender()[0])
                runtime.set_account_gender(hero_rules.hero_gender(career_type), runtime.get_account_gender()[1])
                print(f"      [BASEAPP] Athlete.createCharacter: name='{char_name}', type={requested_type} -> {career_type}")
                runtime.save_account("default", {"name": char_name, "char_type": career_type})
                if account_link.current() and not account_link.set_character(char_name, career_type):
                    print(f"      [ACC-LINK] character '{char_name}' not saved to RoS_Server")
                return (runtime.athlete_method("onCreateCharacter", b"\x01" + runtime._bw_blob(b"")) +
                        runtime.athlete_method("onRoleCreateSuc", struct.pack("<i", 1)) +
                        runtime.athlete_method("updateBaseNickname", runtime._bw_blob(char_name.encode())) +
                        runtime.athlete_method("updateBaseCharacter", struct.pack("<i", career_type)) +
                        runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_FORCE_UPGRADE") + b"\x00") +
                        runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_FORCE_UPGRADE") + b"\x00") +
                        runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_LBS_RANK") + b"\x00") +
                        runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"URGENT_SWITCH_ENABLE_LBS_RANK") + b"\x00") +
                        self._lobby_data_calls() +
                        runtime.athlete_method("enterHall", runtime._first_login_today()))
            if name in ("requestEnterWorldOpenUI", "inviteFriendsJoinFreeParadise",
                        "onInviteEnterOtherFreeParadiseSpace", "onRefusedJoinFreeParadiseSpace"):
                from gameplay.rostopia import handle as paradise
                paradise(name, account_link.current_gid(), args)
                print(f"      [BASEAPP] {name} recorded; FreeParadise world was not started")
                return b""
            if name in ("enterOwnFreeParaidseSpace", "enterOtherFreeParaidseSpace"):
                from gameplay.rostopia import handle as paradise
                paradise(name, account_link.current_gid(), args)
                self._map_choice[addr] = 700
                self.__dict__.setdefault("_battle_tickets", {})[addr] = {
                    "queue": "training", "map_id": 700, "team_size": 1, "grant_ranked": False,
                }
                print(f"      [BASEAPP] {name} -> ROStopia practice on map 700 (no ranked record)")
                self._enter_battle(addr)
                return b""
            from gameplay.custom_room import REQUESTS as _CUSTOM_REQUESTS
            from gameplay.custom_room import handle as _custom_handle
            if name in _CUSTOM_REQUESTS:
                import modules.social.service as social_push

                def _push(target_gid, body, _gate=self):
                    social_push.push(_gate, target_gid, body)

                def _schedule(delay, target_addr, battle_ticket, _gate=self):
                    _gate.__dict__.setdefault("_battle_tickets", {})[target_addr] = battle_ticket
                    runtime.asyncio.get_event_loop().call_later(delay, _gate._enter_battle, target_addr)

                return _custom_handle(
                    name, rd, gid=account_link.current_gid(), nickname=runtime.get_account_name(),
                    addr=addr, call=runtime.athlete_method, push=_push, schedule=_schedule,
                    national_flag=runtime.get_national_flag(),
                )
            if name == "setCurGameEnterMapType":
                requested = rd.i32()
                from gameplay.maps import resolve_playable_map
                chosen = resolve_playable_map(requested)
                self._map_choice[addr] = chosen
                print(f"      [BASEAPP] setCurGameEnterMapType {requested} -> map {chosen}")
                return b""
            if name == "setMatchBigMap":
                flag = rd.i8() if rd.i < len(rd.b) else 0
                print(f"      [BASEAPP] setMatchBigMap {flag} kept on map 700 (Fearless Fiord is lobby theme 270000, not a battle map id)")
                return b""

            # Supply boxes (draws). Free: no currency check or deduction on this private server.
            supply = self._supply.setdefault(addr, athlete_requests.SupplyState())
            if name == "queryAvailableSupplement":
                # Static catalogue, pickled once per process (supply_cache; same bytes as py()).
                self._refresh_session_currencies(addr)
                return (runtime.athlete_method("onQueryAvailableSupplement", supply_service.catalog_blob()) +
                        runtime.athlete_method("onUpdateFreeLotteryTimeStampDict", py(supply.free_ts) + py(supply.free_times)))
            if name == "openSupplyBoxFree":
                sid = rd.i32()
                # Athlete.def has no free-draw failure client method, so a refused free draw
                # (unknown/off-sale box, or RoS_Server refuses the grant) sends nothing and
                # records no free-draw timestamp.
                prizes = supply_service.free_draw(sid)
                if prizes is None:
                    print(f"      [BASEAPP] free draw box {sid}: unknown/off-sale or empty pool, refused")
                    return b""
                from modules.supply import draw_history
                rid = draw_history.new_request_id()
                # Reason stays `free:{sid}` for linked ledger readability; request_id carries uniqueness.
                if not self._settle(addr, 0, prizes, f"free:{sid}", request_id=rid):
                    print(f"      [BASEAPP] free draw box {sid}: refused by RoS_Server, nothing granted")
                    return b""
                supply.note_free(sid)
                self._note_activity_event(addr, "supply_draw", 1)
                print(f"      [BASEAPP] free draw box {sid} -> {prizes}")
                return (runtime.athlete_method("onUpdateFreeLotteryTimeStampDict", py(supply.free_ts) + py(supply.free_times)) +
                        self._grant_props(prizes, addr=addr) +
                        runtime.athlete_method("onOpenFreeSupplyBox", struct.pack("<i", sid) + py(prizes)))
            if name in ("openSupplyBox", "openMultipleSupplyBox"):
                multi = name == "openMultipleSupplyBox"
                self._refresh_session_currencies(addr)
                sid, currency = rd.i32(), rd.i32()           # 2nd arg: chosen currency id
                rd.i32_array()                                # cash coupons (ignored)
                watch_ad = rd.i8() if not multi and rd.i < len(rd.b) else 0
                from modules.supply import supply_catalog, lucky_draw, draw_history
                price = lucky_draw.draw_price(sid, currency, multi)
                failed = lambda: self._supply_draw_failed(addr, sid, currency, price, multi=multi)
                # Unknown / off-sale box, or a currency the box does not list in CURRENCY_ID.
                if currency not in supply_catalog.box_currencies(sid) or not lucky_draw.box_on_sale(sid):
                    print(f"      [BASEAPP] {name} box {sid} currency={currency}: unknown/off-sale or bad currency")
                    return failed()
                YB, GP = athlete_requests.YUANBAO, athlete_requests.GP
                diamonds = price if currency == YB else 0
                gold = price if currency == GP else 0
                ticket = currency not in (YB, GP)
                wallet = self._session_wallet(addr)
                if ticket and not wallet.pay(currency, price):
                    print(f"      [BASEAPP] {name} box {sid}: not enough currency {currency} ({price})")
                    return failed()
                if not ticket and wallet.balances.get(currency, 0) < price:
                    print(f"      [BASEAPP] {name} box {sid}: not enough currency {currency} ({price})")
                    return failed()
                request_id = draw_history.new_request_id()
                _price2, prizes, request_id, replayed = supply_service.paid_draw(
                    sid, currency, multi, request_id=request_id)
                if not prizes:
                    if ticket:
                        wallet.balances[currency] = wallet.balances.get(currency, 0) + price
                    return failed()
                # Reason keeps `draw:{sid}` for logs/tests; request_id makes the linked purchase unique.
                if not self._settle(addr, diamonds, prizes, f"draw:{sid}", gold=gold, request_id=request_id):
                    self._refresh_session_currencies(addr)
                    if ticket:
                        wallet.balances[currency] = wallet.balances.get(currency, 0) + price
                    return failed()
                if ticket and not account_link.current():
                    self._persist_ticket_balances(addr)
                self._note_activity_event(addr, "supply_draw", 10 if multi else 1)
                draw_history.append_account_history(
                    runtime.load_accounts, runtime.save_account, "supply_draw_log:" + str(account_link.current_gid()),
                    {"sid": sid, "currency": currency, "multi": multi, "prizes": prizes,
                     "request_id": request_id, "replayed": replayed},
                )
                print(f"      [BASEAPP] {'multi ' if multi else ''}draw box {sid} currency={currency} "
                      f"price={price} request_id={request_id[:8]}{' replay' if replayed else ''} -> {prizes}")
                if multi:
                    final = lambda: runtime.athlete_method("onMultiOpenSupplyBox", struct.pack("<i", sid) + py(prizes))
                else:
                    final = lambda: runtime.athlete_method("onOpenSupplyBox", struct.pack("<i", sid) + py(prizes) +
                                                   bytes([1 if watch_ad else 0]))

                def _draw_extras():
                    parts = []
                    if diamonds:
                        parts.append(self._diamond_props(addr))
                    if gold:
                        parts.append(self._currency_props(addr, 0, gold))
                    if ticket:
                        parts.append(self._currency_updated(addr, currency))
                    parts.append(self._grant_props(prizes, addr=addr))
                    return b"".join(parts)

                return self._reply_after_settle(f"{name} box {sid}", _draw_extras, final)

            # Store (UIMall & co.): the client only enables BUY for goods listed in its
            # availableMallGoodsDict, which these replies fill (extract/mall_goods.json).
            if name == "queryAvailableMallGoodsByType":
                from modules.shop import shop_catalog
                types = rd.u32()
                goods = shop_catalog.mall_goods(types)
                print(f"      [BASEAPP] mall goods type={types} -> {len(goods)} goods")
                return runtime.athlete_method("onQueryAvailableMallGoodsByType", struct.pack("<I", types) + self._mall_py(goods))
            if name == "queryAvailableMallGoods":
                from modules.shop import shop_catalog
                return runtime.athlete_method("onQueryAvailableMallGoods", self._mall_py(shop_catalog.mall_goods(0)))
            if name == "queryAvailableMallGoodsForAppearanceMall":
                from modules.shop import shop_catalog
                return runtime.athlete_method("onQueryAvailableMallGoodsForAppearanceMall",
                                      py(shop_catalog.appearance_mall_goods()))
            if name in ("buyMallGood", "buyMallGoodInAppearanceMall"):
                good, num = rd.i32(), rd.i32()
                mall_failed = lambda cur=0, amount=0: runtime.athlete_method(
                    "onBuyMallGoodFailed", runtime._bw_blob(b"") + struct.pack("<iiii", good, num, cur, amount)
                    + struct.pack("<I", 0) + runtime._bw_blob(b""))
                plan = shop_purchase.plan_buy(good, num)
                if not plan.get("ok"):
                    cur, amount = int(plan.get("currency") or 0), int(plan.get("amount") or 0)
                    print(f"      [BASEAPP] {name} {good}: plan refused ({plan.get('reason')})")
                    return mall_failed(cur, amount)
                cur, amount = plan["currency"], plan["amount"]
                diamonds, gold, props = plan["diamonds"], plan["gold"], plan["props"]
                import uuid as _uuid
                mall_rid = _uuid.uuid4().hex
                if not self._settle(addr, diamonds, props, f"mall:{good}x{num}", gold=gold, request_id=mall_rid):
                    print(f"      [BASEAPP] {name} {good}: not enough currency {cur} ({amount}) or refused")
                    return mall_failed(cur, amount)
                self._note_activity_event(addr, "shop_buy", 1)
                print(f"      [BASEAPP] {name} {good} x{num} -> props {props}, paid {amount} (currency {cur})")
                final = lambda: runtime.athlete_method("onBuyMallGood", struct.pack("<I", len(props)) +
                                               b"".join(struct.pack("<i", p) for p in props))
                return self._reply_after_settle(
                    f"{name} {good}", lambda: self._currency_props(addr, diamonds, gold) +
                    self._grant_props(props, force=True, addr=addr), final)

            # Store multi-buy (e.g. Lobby Theme "Selected n/4" -> BUY): goods[], nums[], coupons[],
            # logStr. One charge for the total; reply like buyMallGood with every granted prop.
            if name == "buyMultipleMallGood":
                goods, nums, _coupons = rd.i32_array(), rd.i32_array(), rd.i32_array()
                plan = shop_purchase.plan_multi(goods, nums)
                total, gold, props, bad = plan["diamonds"], plan["gold"], plan["props"], plan["bad"]
                if not plan.get("ok") or not self._settle(
                        addr, total, props, "mall-multi:" + "-".join(str(g) for g in goods), gold=gold):
                    print(f"      [BASEAPP] buyMultipleMallGood {goods}: failed (unbuyable {bad}, total {total}, coins {gold})")
                    g0 = goods[0] if goods else 0
                    return runtime.athlete_method("onBuyMallGoodFailed", runtime._bw_blob(b"") + struct.pack("<iiii", g0, 1, athlete_requests.YUANBAO, total)
                                          + struct.pack("<I", 0) + runtime._bw_blob(b""))
                print(f"      [BASEAPP] buyMultipleMallGood {goods} -> props {props}, paid {total}, coins {gold}")
                final = lambda: runtime.athlete_method("onBuyMallGood", struct.pack("<I", len(props)) +
                                               b"".join(struct.pack("<i", p) for p in props))
                return self._reply_after_settle(
                    "buyMultipleMallGood", lambda: self._diamond_props(addr) +
                    self._currency_props(addr, 0, gold) + self._grant_props(props, force=True, addr=addr), final)

            # Wardrobe hall-prop buys, paid in the client's own listed currency and price
            # (extract/hallprop_prices.json); the won item is added for the session.
            if name == "buyDtsHallProp":
                good = rd.i32()
                if athlete_requests.item_off_sale(good):
                    print(f"      [BASEAPP] {name} {good}: taken off sale by an operator")
                    return runtime.athlete_method("onBuyMallGoodFailed", runtime._bw_blob(b"") + struct.pack("<iiii", good, 1, 0, 0)
                                          + struct.pack("<I", 0) + runtime._bw_blob(b""))
                price = athlete_requests.hallprop_price(good)
                if price is None:                  # no client price and no listing: not for sale
                    print(f"      [BASEAPP] {name} {good}: no price, refused")
                    return runtime.athlete_method("onBuyMallGoodFailed", runtime._bw_blob(b"") + struct.pack("<iiii", good, 1, 0, 0)
                                          + struct.pack("<I", 0) + runtime._bw_blob(b""))
                cur, amount = price
                diamonds = amount if cur == athlete_requests.YUANBAO else 0
                gold = amount if cur == athlete_requests.GP else 0
                if cur not in (athlete_requests.YUANBAO, athlete_requests.GP) or not self._settle(
                        addr, diamonds, [good], f"buy:{good}", gold=gold):
                    print(f"      [BASEAPP] {name} {good}: not enough currency {cur} ({amount}) or refused")
                    return runtime.athlete_method("onBuyMallGoodFailed", runtime._bw_blob(b"") + struct.pack("<iiii", good, 1, cur, amount)
                                          + struct.pack("<I", 0) + runtime._bw_blob(b""))
                print(f"      [BASEAPP] {name} {good} price={price}")
                return self._reply_after_settle(
                    f"{name} {good}", lambda: self._currency_props(addr, diamonds, gold) +
                    self._grant_props([good], force=True, addr=addr),
                    lambda: runtime.athlete_method("onBuyMallGood", struct.pack("<Ii", 1, good)))

            # Daily sign-in popup (UIDtsSign) "Claim": the popup stays as a dim mask until this
            # answer arrives. Award per day = client legacyProperties.iterDtsSigninData awardID.
            pay = self._pay_request(addr, name, rd, py)
            if pay is not None:
                return pay

            train = self._training_request(addr, name, rd)
            if train is not None:
                return train

            if name == "requestDtsSigninAward":      # lane 2: server/lobby_events.py
                import modules.events._events_impl as lobby_events
                before = runtime.load_accounts().get(_signin_key())
                st, award, calls = lobby_events.signin_claim(before, athlete_requests.game_now())
                # The award is settled before the day is spent: a refused grant (RoS_Server down or
                # refusing) leaves the claim open and resends only the stored time/level.
                if award and not self._settle(addr, 0, [award], f"signin:{st['level']}"):
                    print(f"      [BASEAPP] sign-in award {award} refused, claim left open")
                    return b"".join(runtime.athlete_method(n, a) for n, a in lobby_events.signin_login_calls(before))
                runtime.save_account(_signin_key(), st)
                out = b"".join(runtime.athlete_method(n, a) for n, a in calls)
                if award:
                    self._note_activity_event(addr, "signin", 1)
                    out += self._grant_props([award], force=True, addr=addr)
                print(f"      [BASEAPP] sign-in claim -> level {st['level']}, award {award or 'none (already claimed today)'}")
                return out

            # Benefits > Activity Points "Get" buttons (ui.UIDailyActivity): one activity, or a
            # daily / weekly tier box. State per account; nothing claimable answers with the state.
            if name in ("getActivityReward", "getDailyActivityReward", "getWeeklyActivityReward"):
                return self._activity_reward(addr, name, rd.i32())

            if name == "setHasAlreadyShowSupplyID":
                # Athlete.def declares no arguments, so the server picks the id: this week's box
                # from the supplement data (athlete_requests.this_week_supply_id: IS_THIS_WEEK,
                # on sale, lowest id). Any payload bytes are ignored, never read as an id.
                if args:
                    print(f"      [BASEAPP] setHasAlreadyShowSupplyID: ignoring {len(args)} unexpected arg bytes")
                sid = athlete_requests.this_week_supply_id()
                runtime.save_account("supply_push", {"id": sid})
                print(f"      [BASEAPP] weekly supply push shown: box {sid}")
                return runtime.athlete_method("onUpdateAlreadyShowSupplyID", struct.pack("<i", sid))

            if name == "setHasAlreadyShowMonthSupply":
                # No args in Athlete.def. Persist and echo on next createBasePlayer via
                # childClientPropertyList2.hasAlreadyShowMonthSupply (=1 when shown).
                runtime.save_account("supply_month_push", {"shown": True})
                print("      [BASEAPP] monthly supply push acknowledged")
                return b""

            # Event / Activity panel (UILimitWelfareController). Opening Season Bounty / Event
            # sends these queries; with no reply the panel stays blurred and Back never binds.
            # Empty catalogues: show the shell (tabs) without inventing 2022 event payloads.
            if name == "queryAvailableActivity":
                print("      [BASEAPP] queryAvailableActivity -> empty")
                return (runtime.athlete_method("onQueryAvailableActivity", py({})) +
                        runtime.athlete_method("onUpdateActivityRedPointInfo", py({})))
            if name == "selectActivity":
                if rd.i + 4 <= len(rd.b):
                    rd.i32()
                if rd.i < len(rd.b):
                    rd.i8()
                return b""
            if name == "queryAssistantRedPoint":
                return runtime.athlete_method("onQueryAssistantRedPoint", struct.pack("<i", 0))
            if name == "selectAssistant":
                aid = rd.i32() if rd.i + 4 <= len(rd.b) else 0
                return runtime.athlete_method("onSelectAssistant", struct.pack("<i", aid))
            if name == "queryAvailableAdvertisement":
                import modules.events.christmas as christmas
                ads = christmas.advertisements()
                print(f"      [BASEAPP] queryAvailableAdvertisement -> {len(ads)} banner(s)")
                return runtime.athlete_method("onQueryAvailableAdvertisement", py(ads))
            if name == "queryAvailableLimitPackage":
                print("      [BASEAPP] queryAvailableLimitPackage -> empty")
                return runtime.athlete_method("onQueryAvailableLimitPackage", py({}) + py({}) + py({}))
            if name == "queryAvailableBattleGift":
                gift_type = rd.i32() if rd.i + 4 <= len(rd.b) else 0
                return runtime.athlete_method(
                    "onQueryAvailableBattleGift",
                    struct.pack("<i", gift_type) + py({}) + py({}) + py({}) + py({}))
            if name == "getBattleGift":
                return runtime.athlete_method("onGetBattleGiftFailed", runtime._bw_blob(b"I_NOT_AVAILABLE"))
            if name == "buyLimitPackageWithCurrency":
                currency = rd.i32() if rd.i + 4 <= len(rd.b) else 0
                pkg = rd.i32() if rd.i + 4 <= len(rd.b) else 0
                return runtime.athlete_method(
                    "onBuyLimitPackageFailed",
                    runtime._bw_blob(b"I_NOT_AVAILABLE") + struct.pack("<iiii", currency, pkg, 0, 0))

            # Squads (server/teams.py); None leaves the request to the solo hall code below.
            if name in teams.REQUESTS and account_link.login_gid():
                reply = teams.handle(self, addr, name, rd, account_link.login_gid(), runtime.get_account_name(),
                                     runtime.athlete_method,
                                     lambda delay, fn, *a: runtime.asyncio.get_event_loop().call_later(delay, fn, *a))
                if reply is not None:
                    return reply
                rd = athlete_requests.Reader(args)

            hall = self._hall_match.handle(
                name, rd, addr, athlete_method=runtime.athlete_method, py=py, hall_team_member=self._hall_team_member)
            if hall is not None:
                return hall

            # Equip (clothes, face/hair/decorations, weapon & vehicle skins, lobby theme, emojis), as the
            # client's DtsAppearance.<type>.equipAppearanceRequestServer does it.
            if name == "equipAppearance":
                pid = rd.i32()
                slot = athlete_requests.appearance_slot(pid)
                if slot and slot[2] not in (0, runtime.current_gender()):
                    return runtime.athlete_method("onNotifyEquipAppearanceFailed", runtime._bw_blob(b"I_DTS_APPEARANCE_GENDER_INVALID"))
                outfit = self._session_outfit(addr)
                kind = outfit.equip(pid)
                if not kind:
                    app_type = athlete_requests.appearance_type(pid)
                    single = outfit.set_single(app_type, pid)
                    if single:     # glider / show aircraft (ITEMS tab): one id, saved with the outfit
                        self._save_outfit(outfit)
                        print(f"      [BASEAPP] equipAppearance {pid} ({single}) -> {outfit.to_dict()}")
                        return (runtime.athlete_method(runtime.SINGLE_METHODS[single], struct.pack("<i", pid)) +
                                runtime.athlete_method("onNotifyEquipedAppearance", struct.pack("<i", pid)))
                    slot = runtime.TAG_SLOTS.get(app_type)  # frame, VIP medallion, nameplate, chat bubble
                    if slot:
                        return (self._set_profile_tag(addr, pid, slot, "equipAppearance") +
                                runtime.athlete_method("onNotifyEquipedAppearance", struct.pack("<i", pid)))
                    print(f"      [BASEAPP] equipAppearance {pid}: type not tracked ({app_type})")
                    if app_type == "EmojiType":
                        return (runtime.athlete_method("onUpdateDtsEmojiID", struct.pack("<i", pid)) +
                                runtime.athlete_method("onNotifyEquipedAppearance", struct.pack("<i", pid)))
                    return runtime.athlete_method("onNotifyEquipedAppearance", struct.pack("<i", pid))
                self._save_outfit(outfit)
                print(f"      [BASEAPP] equipAppearance {pid} ({kind}) -> {outfit.to_dict()}")
                return self._outfit_calls(outfit, kind) + runtime.athlete_method("onNotifyEquipedAppearance", struct.pack("<i", pid))

            # Depot > Workshop vehicle skin upgrade: (INT32 cultivateID, INT32 cultivateRuleID,
            # INT32 compoundType), e.g. 1b230200 19230200 00000000 = (140059, 140057, 0).
            if name == "appearanceCultivateCompound":
                cultivate_id, rule_id, compound_type = rd.i32(), rd.i32(), rd.i32()
                return self._cultivate_compound(addr, cultivate_id, rule_id, compound_type)

            # Depot > Convert repeats (iItemConvert): duplicate appearance items -> shard currencies.
            if name == "queryAvailableConvertItem":
                return self._item_convert_query(addr, rd.i32())
            if name == "convertItem":
                convert_id, times = rd.i32(), rd.i32()
                return self._item_convert_do(addr, convert_id, times)
            if name == "requestDecomposeAppearance":
                return self._decompose_appearances(addr, rd.i32_array())
            if name == "requestDecomposeAllRepeation":
                counts = self._counts(addr)
                return self._decompose_appearances(addr, [pid for pid, n in counts.items() if int(n) > 1])
            if name == "updateItemConvertRemind":
                convert_id, flag = rd.i32(), rd.i8()
                self._item_convert_remind.setdefault(addr, {})[int(convert_id)] = bool(flag)
                return runtime.athlete_method("onUpdateItemConvertRemind",
                                      py(dict(self._item_convert_remind[addr])))

            # System mail (iMail): list, detail, claim attachments, delete. Linked: RoS_Server is the
            # mailbox (operators send mail there). Not linked: the local lobby_mail.json mailbox
            # (server/lobby_mail.py); LOCAL_MAIL=off keeps an empty mailbox instead.
            if name in runtime.MAIL_REQUESTS:
                if account_link.current() or os.environ.get("LOCAL_MAIL", "on") == "off":
                    return self._mail_request(addr, name, rd)
                return self._mail_reply(addr, name, rd)

            # Depot > Vehicles > Display: the vehicle skin shown beside the player in the lobby.
            # Depot > Firearms > Display Firearm: setOutGameWeapon(charType, weapon skin, pose);
            # (0, 0, 0) clears it. The lobby hero holds dtsOutGameWeapon (one per gender).
            if name == "setOutGameWeapon":
                char, weapon, pose = rd.i32(), rd.i32(), rd.i8()
                gender = hero_rules.hero_gender(char) if char else runtime.current_gender()
                outfit = self._session_outfit(addr)
                if not outfit.set_out_weapon(gender, weapon, pose):
                    print(f"      [BASEAPP] setOutGameWeapon {weapon}: not a weapon skin")
                    return b""
                self._save_outfit(outfit)
                print(f"      [BASEAPP] setOutGameWeapon char={char} weapon={weapon} pose={pose} -> {outfit.out_weapon}")
                return runtime.athlete_method("onUpdateOutGameWeapon", struct.pack("<ib", weapon, pose))

            # Match FPS Mode (high frame-rate queue): client Settings toggle.
            # requestChangeMatchFPSModeState(BOOL) / setMatchFPSMode(BOOL) -> onSetMatchFPSMode(BOOL).
            if name in ("requestChangeMatchFPSModeState", "setMatchFPSMode"):
                enabled = True
                if args:
                    enabled = args[0] != 0
                if os.environ.get("MATCH_FPS_MODE", "on") == "off":
                    enabled = False
                print(f"      [BASEAPP] {name} -> MatchFPSMode={int(enabled)}")
                return runtime.athlete_method("onSetMatchFPSMode", struct.pack("<B", 1 if enabled else 0))

            if name in ("setDtsHallVehicleAppearance", "cancelDtsHallVehicleAppearance"):
                pid = rd.i32()
                outfit = self._session_outfit(addr)
                if name == "setDtsHallVehicleAppearance":
                    if not outfit.set_hall_vehicle(pid):
                        print(f"      [BASEAPP] {name} {pid}: not a vehicle skin")
                        return b""
                else:
                    outfit.cancel_hall_vehicle(pid)
                outfit.sync_hall_vehicle_show()
                self._save_outfit(outfit)
                print(f"      [BASEAPP] {name} {pid} -> hall vehicles {outfit.hall_vehicle}")
                return (runtime.athlete_method("onUpdateHallVehicleAppearanceList", runtime._int_array(outfit.hall_vehicle)) +
                        self._show_list_calls("vehicle", outfit.shown("vehicle")))

            if name == "unloadAppearance":
                pid = rd.i32()
                app_type = athlete_requests.appearance_type(pid)
                print(f"      [BASEAPP] unloadAppearance {pid} ({app_type})")
                calls = runtime.athlete_method("onNotifyUnloadAppearance", struct.pack("<i", pid))
                outfit = self._session_outfit(addr)
                # Clothes, body/decoration, weapon and vehicle skins: off the worn and shown lists.
                # Before, only the notice was sent: the Depot toasted "Removed appearance" while the
                # item stayed ticked and on the model.
                kind = outfit.unequip(pid)
                if kind:
                    self._save_outfit(outfit)
                    print(f"      [BASEAPP] unloadAppearance {pid} ({kind}) -> {outfit.to_dict()}")
                    calls = self._outfit_calls(outfit, kind) + calls
                single = athlete_requests.Outfit.SINGLES.get(app_type)
                if single and getattr(outfit, single, 0) == pid:
                    outfit.set_single(app_type, 0)
                    self._save_outfit(outfit)
                    calls = runtime.athlete_method(runtime.SINGLE_METHODS[single], struct.pack("<i", 0)) + calls
                if outfit.kind(pid) == "bgprop" and pid in outfit.bgprop:
                    # BattleGroundPropAppearanceType.unloadAppearanceRequestServer: off both lists
                    outfit.bgprop = [i for i in outfit.bgprop if i != pid]
                    outfit.show_bgprop = None
                    self._save_outfit(outfit)
                    calls = self._outfit_calls(outfit, "bgprop") + calls
                if app_type == "EmojiType":
                    calls += runtime.athlete_method("onUpdateDtsEmojiID", struct.pack("<i", 0))
                slot = runtime.TAG_SLOTS.get(app_type)
                if slot and int((session_state.LOGIN_STATE or {}).get(slot[0]) or 0) in (0, pid):
                    calls = self._set_profile_tag(addr, 0, slot, "unloadAppearance") + calls
                return calls

            # Clothes suits (Depot > SET): put on = show every piece; the pieces you own are worn.
            if name in ("putOnAppearanceClothSuit", "takeOffAppearanceClothSuit"):
                sid = rd.i32()
                suit = athlete_requests.appearance_suit(sid)
                if not suit:
                    print(f"      [BASEAPP] {name} {sid}: unknown suit")
                    return b""
                if suit["gender"] not in (0, runtime.current_gender()):
                    return runtime.athlete_method("onNotifyEquipAppearanceFailed", runtime._bw_blob(b"I_DTS_APPEARANCE_GENDER_INVALID"))
                outfit = self._session_outfit(addr)
                owned = self._owned(addr)
                kinds = set()
                for pid in suit["items"]:
                    if name == "takeOffAppearanceClothSuit":
                        worn = pid in getattr(outfit, outfit.kind(pid) or "body", [])
                        kinds.add(outfit.equip(pid) if worn else outfit.try_off(pid))
                    elif pid in owned:
                        if pid not in getattr(outfit, outfit.kind(pid) or "body", []):
                            kinds.add(outfit.equip(pid))
                    else:
                        kinds.add(outfit.try_on(pid))
                kinds.discard(None)
                if name == "putOnAppearanceClothSuit":
                    # equip() resets the shown list; re-show the pieces only tried on
                    for pid in suit["items"]:
                        if pid not in owned:
                            outfit.try_on(pid)
                self._save_outfit(outfit)
                print(f"      [BASEAPP] {name} {sid} '{suit['name']}' {suit['items']} -> {outfit.to_dict()}")
                checked = b"".join(self._check_one_appearance(addr, pid) for pid in suit["items"])
                return checked + b"".join(self._outfit_calls(outfit, k) for k in kinds)

            # Hall gender switch (♂/♀ under the model; also restored when leaving the action
            # preview). iDtsEquipAppearanceAthlete.onSetDtsAppearanceGender sets
            # dtsAppearanceGender and resets the hall model, so the gender's body parts go first.
            if name == "setDtsAppearanceGender":
                gender = rd.i32()
                if gender not in (1, 2):
                    print(f"      [BASEAPP] setDtsAppearanceGender: bad gender {gender}")
                    return b""
                old, body_by = runtime.get_account_gender()
                outfit = self._session_outfit(addr)
                body_by[str(old)] = list(outfit.body)
                outfit.body = [int(i) for i in body_by.get(str(gender), [])]
                runtime.set_account_gender(gender, body_by)
                outfit.show_body = None
                self._save_outfit(outfit)
                # The hall model is built from baseCharacterType (UIMain.resetMainModel ->
                # player.getCharacterType()), and each type has a fixed GENDER in the client's
                # character table, so the gender flag alone only flips the UI.
                char = runtime.GENDER_CHAR[gender]
                if runtime.get_account_char() != char:
                    runtime.set_account_char(char)
                arr = lambda ids: struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", i) for i in ids)
                print(f"      [BASEAPP] setDtsAppearanceGender {old} -> {gender}, char={char}, body={outfit.body}")
                return (runtime.athlete_method("onUpdateDtsShowBodyAppearanceList", arr(outfit.body)) +
                        runtime.athlete_method("updateBaseCharacter", struct.pack("<i", char)) +
                        runtime.athlete_method("onSetDtsAppearanceGender", struct.pack("<i", gender)))

            # Wardrobe preview (DtsAppearance.tryOnAppearanceRequestServer): swap the item into the
            # shown list only; leaving the wardrobe sends cancelTryOnAllRequest.
            if name == "tryOnAppearance":
                pid = rd.i32()
                slot = athlete_requests.appearance_slot(pid)
                if slot and slot[2] not in (0, runtime.current_gender()):
                    print(f"      [BASEAPP] tryOnAppearance {pid}: other gender ({slot[2]})")
                    return b""
                outfit = self._session_outfit(addr)
                kind = outfit.try_on(pid)
                if not kind or kind == "theme":
                    print(f"      [BASEAPP] tryOnAppearance {pid}: no shown list ({athlete_requests.appearance_type(pid)})")
                    return b""
                shown = outfit.shown(kind)
                print(f"      [BASEAPP] tryOnAppearance {pid} ({kind}) -> shown {shown}")
                if kind in ("weapon", "vehicle"):
                    self._save_outfit(outfit)
                return self._show_list_calls(kind, shown)
            if name == "tryOffAppearance":
                pid = rd.i32()
                outfit = self._session_outfit(addr)
                kind = outfit.try_off(pid)
                if not kind or kind == "theme":
                    return b""
                print(f"      [BASEAPP] tryOffAppearance {pid} ({kind}) -> shown {outfit.shown(kind)}")
                return self._show_list_calls(kind, outfit.shown(kind))
            if name == "cancelTryOnAllRequest":
                outfit = self._session_outfit(addr)
                # Leaving Depot drops clothes preview only; lobby firearm/vehicle display stays.
                outfit.show_body = None
                outfit.show_wear = None
                return (self._show_list_calls("body", outfit.shown("body")) +
                        self._show_list_calls("wear", outfit.shown("wear")))

            # My Page / Stats / Credit screens (server/profile_screens.py), from RoS_Server's profile.
            # Depot item check (iDtsAppearancePackage.checkAppearance): one prop id.
            # Owned character, clothes, frame, VIP avatar, gun skin and aircraft skin
            # rows get onCheckItem, and onAddDtsAppearanceItem when the login package
            # did not already carry that id. A character-set id also checks its pieces.
            if name == "checkAppearance":
                return self._check_appearance(addr, rd.i32())

            # Depot "Data Import" (UIDtsAppearanceOthers.onImportData -> UIDataIntercommunicate):
            # the client waits on "Importing..." for onLoadOtherServerItemList(INT8 code),
            # 1 success / 2 fail / 3 cool-down (iDtsAppearancePackage). Push the owned
            # depot lists, then answer success.
            if name == "requestLoadOtherServerItemList":
                calls = self._load_depot_lists(addr)
                print(f"      [BASEAPP] requestLoadOtherServerItemList -> {len(calls)} B of list checks")
                return calls + runtime.athlete_method("onLoadOtherServerItemList", struct.pack("<b", 1))

            # VIP Privilege rewards (ui.UIVipPrivilege.onClickGet -> getVipReward(type, level)).
            if name in ("getVipReward", "getAllVipReward"):
                claimed = runtime.vip_claimed()
                info = lobby_vip.vip_info(claimed)
                if name == "getVipReward":
                    todo = [(rd.i32(), rd.i32())]
                else:
                    todo = [(t, lv) for t, v in info.items() for lv, st in v["rewardStatus"].items()
                            if st == lobby_vip.AVAILABLE]
                todo = [(t, lv) for t, lv in todo
                        if info.get(t, {}).get("rewardStatus", {}).get(lv) == lobby_vip.AVAILABLE]
                props = [p for t, lv in todo for p in lobby_vip.reward_props(t, lv)]
                print(f"      [BASEAPP] {name} -> {todo} props {props}")
                if not todo:
                    return runtime.athlete_method("syncVipInfo", py(info))
                # Settle first: a refused grant leaves the levels claimable and sends no items.
                if props and not self._settle(addr, 0, props, f"gateway:vip:{todo}"):
                    print(f"      [BASEAPP] {name}: grant refused, rewards left claimable")
                    return runtime.athlete_method("syncVipInfo", py(info))
                for t, lv in todo:
                    claimed.setdefault(t, set()).add(lv)
                runtime.save_vip_claimed(claimed)
                calls = self._grant_props(props, force=True) if props else b""
                calls += runtime.athlete_method("syncVipInfo", py(lobby_vip.vip_info(claimed)))
                if name == "getVipReward":
                    t, lv = todo[0]
                    return calls + runtime.athlete_method("onGetVipReward", struct.pack("<ii", t, lv))
                return calls + runtime.athlete_method("onGetAllVipReward", py({p: 1 for p in props}))

            if name in runtime.PROFILE_REQUESTS:
                return self._profile_reply(addr, name, rd)

            # Name Change dialog and country flag (saved on RoS_Server, so the web profile matches).
            if name == "changeNicknameWithCard":
                new_name = rd.string().strip()
                linked = account_link.current() or {}
                if linked:     # RoS_Server: refused when the name is taken
                    ok = bool(new_name) and bool(account_link.set_character(
                        new_name, linked.get("char_type") or runtime.get_account_char()))
                else:          # local account (saved_accounts.json "default")
                    ok = bool(new_name) and len(new_name) <= 32
                    if ok:
                        acc = runtime.load_accounts().get("default") or {}
                        acc["name"] = new_name
                        acc.setdefault("char_type", int(runtime.get_account_char()))
                        runtime.save_account("default", acc)
                print(f"      [BASEAPP] changeNicknameWithCard '{new_name}' -> {'saved' if ok else 'refused'}")
                if not ok:
                    return runtime.athlete_method("onChangeNickname", b"\x00" + runtime._bw_blob(new_name.encode()))
                return (runtime.athlete_method("onChangeNickname", b"" + runtime._bw_blob(new_name.encode())) +
                        runtime.athlete_method("updateBaseNickname", runtime._bw_blob(new_name.encode())))
            if name == "setNationalFlag":
                flag = rd.string().strip()[:8]
                info, saved = runtime.set_national_flag(flag)
                print(f"      [BASEAPP] setNationalFlag '{flag}' -> local saved, "
                      f"RoS_Server {'saved' if saved else 'not saved'}")
                return runtime.athlete_method("updateNationalityInfo", athlete_requests.py(info))

            # Leaderboard, "data" tab (server/lobby_rank.py).
            if name in runtime.RANK_REQUESTS:
                return self._rank_reply(addr, name, rd)

            # Friends (server/social.py). Without a login uid there is no identity: empty lists.
            if name in social.REQUESTS:
                gid = account_link.login_gid()
                if gid:
                    linked = account_link.current() or {}
                    me = {"gid": gid, "nickname": runtime.get_account_name(),
                          "characterType": int(runtime.get_account_char()),
                          "nationalFlag": runtime.get_national_flag(),
                          "portrait": runtime.get_account_portrait()}
                    return social.handle(self, addr, name, rd, me, runtime.athlete_method)
                if name == "getFriendList":
                    friend_type = rd.i8() & 0xFF
                    return runtime.athlete_method("onGetFriendList",
                                          bytes([friend_type]) + struct.pack("<I", 0) + py({}))

            # Avatar upload: token for the FilePicker upload, then the chosen file id.
            if name == "requestFilePickerToken":
                return runtime.athlete_method("onRequestFilePickerToken", runtime._bw_blob(b"ros-local-filepicker") + struct.pack("<i", 0))
            if name == "setPortrait":
                fid = rd.string()
                runtime.set_account_portrait(fid)
                print(f"      [BASEAPP] setPortrait -> '{fid}'")
                return runtime.athlete_method("onSetPortrait", runtime._bw_blob(fid.encode()))
        except Exception as e:
            print(f"      [BASEAPP] Error handling Athlete.{name}: {e!r}")
        return b""
    @staticmethod
    def _show_list_calls(kind, ids):
        arr = struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", int(i)) for i in ids)
        return runtime.athlete_method(runtime.LIST_METHODS[kind][1], arr)
    @staticmethod
    def _outfit_calls(outfit, kind):
        """Equipped + shown list updates for one outfit list (or the lobby theme id)."""
        if kind == "theme":
            return runtime.athlete_method("onUpdateDtsHallThemeID", struct.pack("<i", outfit.theme))
        ids = getattr(outfit, kind)
        arr = struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", int(i)) for i in ids)
        return runtime.athlete_method(runtime.LIST_METHODS[kind][0], arr) + AthleteHandlers._show_list_calls(kind, outfit.shown(kind))
    @staticmethod
    def _save_outfit(outfit):
        blob = outfit.to_dict()
        save_local_state(outfit=blob)
        if account_link.current() and not account_link.set_outfit(blob):
            print("      [ACC-LINK] outfit not saved to RoS_Server")
    def _owned(self, addr):
        """Appearance items this account owns (saved state at login + bought/won since)."""
        if addr not in self._owned_items:
            self._owned_items[addr] = {int(i["prop_id"]) for i in (session_state.LOGIN_STATE or {}).get("items", [])}
        return self._owned_items[addr]
    def _package_ids(self, addr):
        """Prop ids already written into this client's appearance package."""
        if addr not in self._appearance_sent:
            items = (session_state.LOGIN_STATE or {}).get("items", [])
            self._appearance_sent[addr] = {int(pair[0]) for pair in depot_service.login_appearance_seed(items)}
        return self._appearance_sent[addr]
    def _appearance_add_call(self, pid):
        """onAddDtsAppearanceItem for one owned prop (count 1, permanent)."""
        info = runtime._bw_blob(pickle.dumps({"ex_tm": 0}, protocol=2))
        item = runtime._bw_blob(os.urandom(16)) + struct.pack("<i", 1) + info + struct.pack("<i", 0)
        return runtime.athlete_method(
            "onAddDtsAppearanceItem",
            struct.pack("<iI", int(pid), 1) + item + struct.pack("<ii", 0, 0),
            quiet=True)
    def _check_one_appearance(self, addr, pid):
        """Reply for one owned prop: add it when the package does not have it, then onCheckItem."""
        pid = int(pid)
        if pid not in self._owned(addr):
            return b""
        calls = b""
        sent = self._package_ids(addr)
        if pid not in sent:
            calls += self._appearance_add_call(pid)
            sent.add(pid)
        calls += runtime.athlete_method("onCheckItem", struct.pack("<i", pid))
        return calls
    def _check_targets(self, pid):
        """The prop itself, plus clothes/pieces when `pid` is a character set."""
        pid = int(pid)
        ids = []
        if athlete_requests.appearance_type(pid):
            ids.append(pid)
        suit = athlete_requests.appearance_suit(pid)
        if suit:
            for piece in suit["items"]:
                piece = int(piece)
                if piece not in ids:
                    ids.append(piece)
        if not ids:
            ids.append(pid)
        return ids
    def _check_appearance(self, addr, pid):
        calls = b"".join(self._check_one_appearance(addr, item) for item in self._check_targets(pid))
        print(f"      [BASEAPP] checkAppearance {int(pid)} -> {len(calls)} B")
        return calls
    def _load_depot_lists(self, addr):
        """Check and, if missing from the package, load owned depot-list items."""
        items = (session_state.LOGIN_STATE or {}).get("items", [])
        cap = item_catalog.login_seed_cap()
        calls = b""
        n = 0
        for pid, _count in depot_service.owned_pairs_from_state(items):
            if not depot_service.is_depot_list_item(pid):
                continue
            if n >= cap:
                break
            calls += self._check_one_appearance(addr, pid)
            n += 1
        return calls
    def _counts(self, addr):
        """{prop id: count} this account owns (login state counts + bought/won/crafted since)."""
        if addr not in self._owned_counts:
            self._owned_counts[addr] = runtime._item_counts((session_state.LOGIN_STATE or {}).get("items", []))
        return self._owned_counts[addr]
    def _add_counts(self, addr, props):
        counts = self._counts(addr)
        for p in props:
            counts[int(p)] = counts.get(int(p), 0) + 1
    @staticmethod
    def _mall_py(goods):
        """Pickled goods dict; entity messages are var16 (< 64 KB), so the full catalogue
        (1160 goods) drops NAME, which the client also has in its own mall table."""
        blob = athlete_requests.py(goods)
        if len(blob) > 60000:
            blob = athlete_requests.py({k: {f: v for f, v in g.items() if f != "NAME"} for k, g in goods.items()})
        return blob
    def _profile_reply(self, addr, name, rd):
        """Answer one My Page / Stats / Credit request. Other players' gids get this player's
        own data only when they ask about themselves; anyone else gets an empty profile."""
        py = athlete_requests.py
        own_gid = account_link.current_gid()
        profile = account_link.get_profile()
        u64 = lambda v: struct.pack("<Q", v)
        if name in ("requireBaseInfo", "queryPersonalInfo"):        # same level as the lobby badge
            # Flag and avatar from this gateway's copy: the RoS_Server profile is stale (or missing)
            # when a change could not be saved there.
            profile = dict(profile or {}, level=runtime.account_level()[0], national_flag=runtime.get_national_flag(),
                           portrait=runtime.portrait_file_id())
        if name == "requireRecordData":
            gid, record_type = rd.u64(), rd.i16()
            data = profile_screens.record_data(profile if gid == own_gid else None, record_type)
            print(f"      [BASEAPP] requireRecordData gid={gid} type={record_type} -> {list(data)}")
            return runtime.athlete_method("onGetRecordData", u64(gid) + py(data))
        if name == "requireBaseInfo":
            gid = rd.u64()
            nick, score, level = profile_screens.base_info(profile if gid == own_gid else None, runtime.get_account_name())
            print(f"      [BASEAPP] requireBaseInfo gid={gid} own={gid == own_gid} linked={profile is not None} "
                  f"-> nickname={nick!r} score={score} level={level}")
            return runtime.athlete_method("onGetBaseInfo", u64(gid) + runtime._bw_blob(nick.encode()) + b"\x00" + u64(score)
                                  + struct.pack("<iii", 0, 0, level)
                                  + runtime._bw_blob(profile_screens.national_flag(profile if gid == own_gid else None).encode()))
        if name == "queryPersonalInfo":
            gid = rd.u64()
            linked = account_link.current() or {}
            info = profile_screens.personal_info(profile if gid == own_gid else None, gid, runtime.get_account_name(),
                                                 runtime.get_account_char(), runtime.portrait_file_id())
            return runtime.athlete_method("queryPersonalInfoCB", u64(gid) + py(info))
        if name == "queryPersonalSpaceLikeCnt":
            return runtime.athlete_method("queryPersonalSpaceLikeCntCB", u64(own_gid) +
                                  struct.pack("<i", profile_screens.space_likes(profile)))
        score, status, weeks, gifts, rows = profile_screens.credit(profile)
        sync = runtime.athlete_method("syncCreditStatus", struct.pack("<ii", status, weeks) + py(gifts))
        if name == "queryCreditStatus":
            return runtime.athlete_method("queryCreditStatusCB", struct.pack("<i", status))
        if name == "queryCreditScore":
            return runtime.athlete_method("queryCreditScoreCB", struct.pack("<i", score) + py(rows)) + sync
        if name == "requireCreditReward":
            claimed = account_link.claim_credit_reward() or {"awards": []}
            awards = [int(p) for p in claimed["awards"]]
            print(f"      [BASEAPP] requireCreditReward -> {awards}")
            after = {"credit": claimed.get("credit") or (profile or {}).get("credit")}
            _score, status, weeks, gifts, _rows = profile_screens.credit(after)
            return (self._grant_props(awards, addr=addr) + runtime.athlete_method("requireCreditRewardCB", py(awards)) +
                    runtime.athlete_method("syncCreditStatus", struct.pack("<ii", status, weeks) + py(gifts)))
        return b""
    def _mailbox(self):
        if os.environ.get("MAIL_RELOAD", "on") != "off":     # pick up lobby_mail.py edits without a relog
            __import__("importlib").reload(lobby_mail)
        key = "mail:" + str(account_link.current_gid())
        return lobby_mail.Mailbox(lambda: runtime.load_accounts().get(key), lambda st: runtime.save_account(key, st),
                                  athlete_requests.game_now())
    def _activity_reward(self, addr, name, idx):
        """getActivityReward(idx) / getDailyActivityReward(idx) / getWeeklyActivityReward(idx)
        (Athlete.def INT32) -> lobby_events claim; props are settled on RoS_Server, then granted."""
        import copy
        import modules.events._events_impl as lobby_events
        now = athlete_requests.game_now()
        # Claim on a copy: the stored state is only replaced once the props are settled.
        before = copy.deepcopy(lobby_events.activity_state(runtime.load_accounts().get(_activity_key()), now))
        st = copy.deepcopy(before)
        props = []
        if name == "getActivityReward":
            calls = lobby_events.activity_claim(st, idx)
        else:
            props, calls = lobby_events.tier_claim(st, name == "getWeeklyActivityReward", idx)
        if props and calls and not self._settle(addr, 0, props, f"gateway:activity:{name}:{idx}"):
            print(f"      [BASEAPP] {name}({idx}): grant refused, tier left claimable")
            return b"".join(runtime.athlete_method(n, a) for n, a in lobby_events.activity_sync_calls(before))
        runtime.save_account(_activity_key(), st)
        print(f"      [BASEAPP] {name}({idx}) -> {'claimed' if calls else 'not claimable'}, props {props}")
        if not calls:                    # answer anyway, so the panel does not wait on the button
            return b"".join(runtime.athlete_method(n, a) for n, a in lobby_events.activity_sync_calls(st))
        out = self._grant_props(props, force=True) if props else b""
        return out + b"".join(runtime.athlete_method(n, a) for n, a in calls)
    def _mail_reply(self, addr, name, rd):
        """Mail list / detail / claim / delete (client iChat.py + UISystemMail.py)."""
        py = athlete_requests.py
        box = self._mailbox()
        mail_list = lambda: runtime.athlete_method("onMailUpdate", py(box.mail_list()) + py([]))
        if name == "requestMails":
            return mail_list()
        if name == "requestMailDetail":
            mid = rd.i32()
            found = box.detail(mid)
            if found is None:
                return runtime.athlete_method("onLoadMailDetailFailed", struct.pack("<i", mid))
            content, extra = found
            return runtime.athlete_method("onLoadMailDetail", struct.pack("<i", mid) + runtime._bw_blob(content.encode()) + py(extra))
        if name == "getAwardFromMail":
            mid = rd.i32()
            props = box.claim(mid)
            print(f"      [BASEAPP] mail {mid} claim -> {props}")
            ids = [p for p, _c in props]
            if not ids:       # nothing to show: an empty result screen raises and hides the lobby UI
                return b""
            if not self._settle(addr, 0, ids, f"gateway:mail:{mid}"):
                print(f"      [BASEAPP] mail {mid}: items not saved")
            return self._grant_props(ids, force=True) + runtime.athlete_method("onGetAwardFromMail",
                                                                       py(lobby_mail.award_result(props)))
        if name == "deleteMail":
            box.delete([rd.i32()])
            return mail_list()
        if name == "delMails":
            try:
                ids = client_pickle.int_list(rd.blob())   # never pickle.loads client bytes
            except pickle.UnpicklingError as e:
                print(f"      [BASEAPP] delMails refused: {e}")
                return b""
            box.delete(ids)
            return mail_list()
        return b""
    def _rank_reply(self, addr, name, rd):
        """Rank / Win / Kill lists and the player's own rank (client ui.UIRankPanel)."""
        if os.environ.get("MAIL_RELOAD", "on") != "off":
            __import__("importlib").reload(lobby_rank)
        gid = account_link.current_gid()
        profile = account_link.get_profile()
        nick, _score, _level = profile_screens.base_info(profile, runtime.get_account_name())
        players = [(gid, nick, profile)]
        if name == "requireRankList":
            rank_type, _ver, buf_len, next_batch = rd.i32(), rd.i32(), rd.i32(), rd.i8()
            method = lobby_rank.reply_method(rank_type)
            print(f"      [BASEAPP] requireRankList type={rank_type} next={next_batch} -> {method}")
            if method is None:
                return b""
            return runtime.athlete_method(method, lobby_rank.list_reply_args(rank_type, next_batch, buf_len, players))
        if name == "requireRankInfo":
            rank_type = rd.i32()
            if lobby_rank.kind(rank_type) is None:
                return b""
            return runtime.athlete_method("onGetPlayerBattleGroundRank", struct.pack("<i", rank_type) +
                                  athlete_requests.py(lobby_rank.own_info(rank_type, gid, players)))
        if name == "updatePlayerLBSData":
            admin, sub = rd.string(), rd.string()
            return runtime.athlete_method("onUpdatePlayerLBSData", runtime._bw_blob(admin.encode()) + runtime._bw_blob(sub.encode()))
        if name in ("requestLBSRankList", "requestLBSPlayerRank"):
            return runtime.athlete_method("onGetLBSRank", athlete_requests.py([]))
        return b""
    def _diamond_props(self, addr):
        """iCurrency.onYBUpdated(freeYuanbao, payYuanbao, src) with the session's diamond balance
        (the lobby shows their sum; all of it is reported as free diamonds)."""
        total = self._session_wallet(addr).balances.get(athlete_requests.YUANBAO, 0)
        return runtime.athlete_method("onYBUpdated", struct.pack("<qqi", total, 0, 0))
    def _credit_yuanbao(self, addr, amount, reference, reason):
        """Add diamonds locally or on RoS_Server. Returns False when linked and the API refuses."""

        wallet = self._session_wallet(addr)
        ok, session_state.LOGIN_STATE = economy_wallet.credit_yuanbao(
            wallet, amount, reference, reason,
            login_state=session_state.LOGIN_STATE, save_local=save_local_state,
        )
        return ok
    def _complete_private_pay(self, addr, bid):
        """Simulate a successful IAP: onRequirePayOrder then onConfirmPayOrder + balance updates."""
        import uuid as _uuid
        # Client PayGoods table (AMOUNT, NORMAL_PRESENT) first; the bid heuristic only for unknown ids.
        ingot, bonus = payment_service.diamonds_for_goods(bid)
        total = ingot + bonus
        sn = _uuid.uuid4().hex
        ref = f"iap.{account_link.ledger_reason(bid)[:24]}.{sn[:12]}"
        if not self._credit_yuanbao(addr, total, ref, f"topup:{bid}"):
            return runtime.athlete_method(
                "onConfirmPayOrder",
                b"\x00" + runtime._bw_blob(sn.encode()) + struct.pack("<ii", 0, 0) + runtime._string_array([bid]),
            )
        self._pay_history[addr] = self._pay_history.get(addr, 0) + total
        print(f"      [BASEAPP] private IAP bid={bid!r} +{total} (ingot={ingot} bonus={bonus})")
        return (
            runtime.athlete_method("onRequirePayOrder", runtime._bw_blob(bid.encode()) + runtime._bw_blob(sn.encode()) + runtime._bw_blob(b""))
            + runtime.athlete_method(
                "onConfirmPayOrder",
                b"\x01" + runtime._bw_blob(sn.encode()) + struct.pack("<ii", ingot, bonus) + runtime._string_array([bid]),
            )
            + self._diamond_props(addr)
            + runtime.athlete_method("onAddHistoryPayGoodsIDs", runtime._bw_blob(bid.encode()))
            + runtime.athlete_method("onHistoryPayedYuanbaoUpdated", struct.pack("<i", self._pay_history[addr]))
        )
    def _pay_request(self, addr, name, rd, py):
        """iPay Top-up handlers (General, Special Offer, Lucky Club, Bargain, Timed Offers)."""
        if name == "checkPurchaseLimitAndTime":
            bid = rd.string()
            return runtime.athlete_method("onCheckPurchaseLimitAndTime", runtime._bw_blob(bid.encode()))
        if name == "requestRealNameAuthenCheckBeforeRequsetingPayGoods":
            goods_id = rd.string()
            reply = runtime.athlete_method(
                "onRequestRealNameAuthenCheckBeforeRequsetingPayGoods",
                runtime._bw_blob(goods_id.encode()) + b"\x00",
            )
            if runtime._private_topup_on():
                reply += self._complete_private_pay(addr, goods_id)
            return reply
        if name == "queryPayExtDayFirstFlags":
            return runtime.athlete_method("onPayExtDayFirstFlags", py({}))
        if name == "querySumCash":
            return runtime.athlete_method("onQuerySumCash", struct.pack("<i", 0))
        if name == "queryAvailblePayRebateAwards":
            return runtime.athlete_method("onQueryAvailblePayRebateAwards", py({}) + py({}) + struct.pack("<i", 0))
        if name == "queryAvailbleMonthPayRebateAwards":
            return runtime.athlete_method("onQueryAvailbleMonthPayRebateAwards", py({}) + py({}) + struct.pack("<i", 0))
        if name == "getPayRebateAward":
            rd.i32()
            return runtime.athlete_method("onGetPayRebateAward", runtime._int_array([]))
        if name == "getMonthPayRebateAward":
            rd.i32()
            return runtime.athlete_method("onGetMonthPayRebateAward", runtime._int_array([]))
        if name in ("getFirstPayedAwards", "getNewFirstPayedAwards", "getNewFirstPayedAccumulateAwards"):
            return runtime.athlete_method("onGetPayRebateAward", runtime._int_array([]))
        return None
    def _training_request(self, addr, name, rd):
        """Brave Book + Spec Train (Special Distinction)."""
        if name not in season_protocol.TRAINING_METHODS:
            return None

        def log(msg):
            print(f"      [BASEAPP] {msg}")

        state = self._training_state(addr)

        def settle(diamonds, props, reason):
            return self._settle(addr, int(diamonds), props, reason)

        reply = season_protocol.handle_training(
            name,
            rd,
            state=state,
            athlete_method=runtime.athlete_method,
            settle=settle,
            int_array=runtime._int_array,
            log=log,
        )
        self._save_training_state(addr, state)
        from modules.season import season_config
        if (
            name == "requestBuyingBraveBookPass"
            and reply
            and not season_config.free_brave_book_pass()
            and season_config.brave_book_pass_diamonds()
        ):
            reply = self._diamond_props(addr) + reply
        return reply
    def _training_key(self):
        return "training:" + str(account_link.current_gid())
    def _training_state(self, addr):
        """Load Brave Book / Spec Train state from session cache or saved_accounts."""
        if addr in self._training:
            return self._training[addr]
        st = season_protocol.TrainingState()
        blob = runtime.load_accounts().get(self._training_key()) or {}
        if blob:
            st.season_id = int(blob.get("season_id") or st.season_id)
            st.level = int(blob.get("level") or st.level)
            st.experience = int(blob.get("experience") or 0)
            st.pass_states = {int(k): bool(v) for k, v in (blob.get("pass_states") or st.pass_states).items()}
            st.received_rewards = dict(blob.get("received_rewards") or {})
            st.spec_train_exp = int(blob.get("spec_train_exp") or 0)
            st.task_refresh = int(blob.get("task_refresh") or 0)
            st.viewed_spec_props = set(int(x) for x in (blob.get("viewed_spec_props") or []))
        self._training[addr] = st
        return st
    def _save_training_state(self, addr, state):
        self._training[addr] = state
        runtime.save_account(self._training_key(), {
            "season_id": int(state.season_id),
            "level": int(state.level),
            "experience": int(state.experience),
            "pass_states": {str(k): bool(v) for k, v in state.pass_states.items()},
            "received_rewards": dict(state.received_rewards),
            "spec_train_exp": int(state.spec_train_exp),
            "task_refresh": int(state.task_refresh),
            "viewed_spec_props": sorted(int(x) for x in state.viewed_spec_props),
        })
    def _refresh_session_currencies(self, addr):
        """Re-read yuanbao/coins from LOGIN_STATE before Supply draws.

        The client shows currencyList from createBasePlayer; the session Wallet is created lazily
        and can lag behind RoS_Server after IAP/top-up or a flaky first API touch. Stale local
        balances made the first Supreme Supply draw fail while retry succeeded.
        """

        linked = account_link.current()
        if linked:
            fresh = account_link.get_state()
            if fresh:
                session_state.LOGIN_STATE = fresh
        wallet = self._session_wallet(addr)
        YB, GP = athlete_requests.YUANBAO, athlete_requests.GP
        if linked:
            wallet.balances[YB] = runtime.login_yuanbao()
            wallet.balances[GP] = runtime.login_gold()
        elif addr not in self._supply_wallet_synced:
            wallet.balances[YB] = max(int(wallet.balances.get(YB, 0)), runtime.login_yuanbao())
            wallet.balances[GP] = max(int(wallet.balances.get(GP, 0)), runtime.login_gold())
            self._supply_wallet_synced.add(addr)
        n_tickets = runtime._seed_ticket_count()
        if n_tickets > 0:
            for cid in athlete_requests.supply_ticket_currencies():
                wallet.balances[cid] = max(int(wallet.balances.get(cid, 0)), n_tickets)
    def _supply_draw_failed(self, addr, sid, currency, price, *, multi=False):
        """onOpen*SupplyBoxFailed plus a balance resync so the client does not show have/need drift."""
        failed_call = runtime.athlete_method(
            "onMultiOpenSupplyBoxFailed" if multi else "onOpenSupplyBoxFailed",
            struct.pack("<i", sid) + runtime._bw_blob(b"") + struct.pack("<ii", currency, price) + struct.pack("<I", 0),
        )
        YB, GP = athlete_requests.YUANBAO, athlete_requests.GP
        sync = b""
        if currency == YB:
            sync = self._diamond_props(addr)
        elif currency == GP:
            sync = runtime.athlete_method(
                "onCurrencyUpdated",
                struct.pack("<iqi", GP, self._session_wallet(addr).balances.get(GP, 0), 0),
            )
        else:
            sync = self._currency_updated(addr, currency)
        return failed_call + sync
    def _session_wallet(self, addr):
        """Diamonds and coins (currency 1): RoS_Server balances loaded at login, else the
        ATHLETE_*_YUANBAO / ATHLETE_SEED_CURRENCY defaults. Tickets prefer persisted balances."""
        if addr not in self._wallet:
            bal = dict(runtime._seed_currencies())
            bal[athlete_requests.YUANBAO] = runtime.login_yuanbao()
            bal[athlete_requests.GP] = runtime.login_gold()
            saved = runtime._ticket_balances_from_state(session_state.LOGIN_STATE) if session_state.LOGIN_STATE is not None else {}
            if not saved:
                saved = runtime._ticket_balances_from_state(local_state())
            n_tickets = runtime._seed_ticket_count()
            for cid in athlete_requests.supply_ticket_currencies():
                if cid == athlete_requests.YUANBAO:
                    continue
                if cid in saved:
                    bal[cid] = int(saved[cid])
                elif n_tickets > 0:
                    bal.setdefault(cid, n_tickets)
            for cid in athlete_requests.STORED_CONVERT_CURRENCIES:
                if cid in saved:
                    bal[cid] = int(saved[cid])
            self._wallet[addr] = athlete_requests.Wallet(bal)
        else:
            n_tickets = runtime._seed_ticket_count()
            if n_tickets > 0:
                bal = self._wallet[addr].balances
                for cid in athlete_requests.supply_ticket_currencies():
                    bal.setdefault(cid, n_tickets)
        return self._wallet[addr]
    def _currency_updated(self, addr, currency):
        wallet = self._session_wallet(addr)
        return runtime.athlete_method(
            "onCurrencyUpdated",
            struct.pack("<iqi", int(currency), int(wallet.balances.get(int(currency), 0)), 0))
    def _item_convert_query(self, addr, classify):
        """Athlete.queryAvailableConvertItem -> onQueryAvailableConvertItem."""
        py = athlete_requests.py
        counts = self._counts(addr)
        catalog = athlete_requests.build_classified_convert_catalog(counts, classify)
        times = dict(self._item_convert_times.setdefault(addr, {}))
        remind = dict(self._item_convert_remind.setdefault(addr, {}))
        n = sum(len(v) for v in catalog.values())
        print(f"      [BASEAPP] queryAvailableConvertItem classify={classify} -> {n} convert rows")
        return runtime.athlete_method(
            "onQueryAvailableConvertItem",
            struct.pack("<i", int(classify)) + py(catalog) + py(times) + py(remind))
    def _item_convert_do(self, addr, convert_id, times):
        """Athlete.convertItem -> onConvertItem or onConvertItemFailed."""
        py = athlete_requests.py
        counts = self._counts(addr)
        used = self._item_convert_times.setdefault(addr, {}).get(int(convert_id), 0)
        plan = athlete_requests.plan_item_convert(convert_id, times, counts, used)
        if not plan["ok"]:
            print(f"      [BASEAPP] convertItem {convert_id} x{times} refused ({plan['reason']})")
            return runtime.athlete_method("onConvertItemFailed", runtime._bw_blob(b"convert refused"))
        pid, n = plan["consume"]
        counts[pid] = counts.get(pid, 0) - n
        if counts[pid] <= 0:
            del counts[pid]
            self._owned(addr).discard(pid)
        wallet = self._session_wallet(addr)
        calls = runtime.athlete_method("onDelDtsAppearanceFoldedItem", struct.pack("<ii", pid, n))
        for cid, amount in plan["grants"]:
            wallet.balances[cid] = wallet.balances.get(cid, 0) + amount
            calls += runtime.athlete_method("onCurrencyUpdated", struct.pack("<iqi", cid, wallet.balances[cid], 0))
        self._item_convert_times[addr][int(convert_id)] = plan["used_times"]
        times_blob = dict(self._item_convert_times[addr])
        print(f"      [BASEAPP] convertItem {convert_id} x{n} -> grants {plan['grants']}")
        # onConvertItem(INT32 convertItemID, ARRAY<INT32> propIDs) — one array entry per stack
        # converted (client .def); UINT32 count + one id was wrong and left CONVERT hung.
        return (calls + runtime.athlete_method("onUpdateConvertTimes", py(times_blob)) +
                runtime.athlete_method("onConvertItem", struct.pack("<i", int(convert_id)) + runtime._int_array([pid] * n)))
    def _decompose_appearances(self, addr, ids):
        """Depot Convert Repeats. Keep one copy of each selected appearance and pay shards."""
        import uuid
        counts = self._counts(addr)
        consumes, grants = athlete_requests.plan_decompose(ids, counts)
        if not consumes:
            print(f"      [BASEAPP] decompose {list(ids or [])}: no extra copies")
            return b""
        if account_link.current():
            result = account_link.convert_repeats(
                uuid.uuid4().hex, consumes, grants.items(), "depot.convert")
            if result and "_error" not in result:
                print(f"      [BASEAPP] decompose stored {len(consumes)} item(s) shards {dict(grants)}")
                return self._decompose_reply(addr, consumes, grants, result)
            print(f"      [BASEAPP] decompose store missed ({None if not result else result.get('_error')}); using the session balance")
        self._decompose_apply_local(addr, consumes, grants)
        return self._decompose_reply(addr, consumes, grants, None)
    def _decompose_apply_local(self, addr, consumes, grants):
        counts = self._counts(addr)
        wallet = self._session_wallet(addr)
        for pid, times in consumes:
            left = int(counts.get(pid, 0)) - int(times)
            counts[pid] = left if left > 0 else 0
            if counts[pid] <= 0:
                del counts[pid]
                self._owned(addr).discard(pid)
        for cid, amount in grants.items():
            wallet.balances[int(cid)] = int(wallet.balances.get(int(cid), 0)) + int(amount)
        if session_state.LOGIN_STATE is not None:
            curs = dict(session_state.LOGIN_STATE.get("currencies") or {})
            for cid in grants:
                curs[str(int(cid))] = int(wallet.balances.get(int(cid), 0))
            session_state.LOGIN_STATE["currencies"] = curs
        try:
            from infrastructure.persistence.accounts import save_local_state
            save_local_state(currencies={int(c): int(self._session_wallet(addr).balances.get(int(c), 0)) for c in grants})
        except Exception as exc:
            print(f"      [BASEAPP] decompose local balance not saved ({exc})")
    def _decompose_reply(self, addr, consumes, grants, stored):
        """Tell the client the copies are gone and the stored shard balances."""
        counts = self._counts(addr)
        wallet = self._session_wallet(addr)
        if stored:
            for row in stored.get("items") or []:
                pid, number = int(row["prop_id"]), int(row.get("number") or 0)
                if number > 0:
                    counts[pid] = number
                else:
                    counts.pop(pid, None)
                    self._owned(addr).discard(pid)
            for key, amount in (stored.get("currencies") or {}).items():
                wallet.balances[int(key)] = int(amount)
            if session_state.LOGIN_STATE is not None:
                session_state.LOGIN_STATE["currencies"] = {
                    str(int(k)): int(v) for k, v in (stored.get("currencies") or {}).items()
                }
        calls = b""
        for pid, times in consumes:
            calls += runtime.athlete_method(
                "onDelDtsAppearanceFoldedItem", struct.pack("<ii", int(pid), int(times)))
        gained = []
        for cid, amount in sorted(grants.items()):
            gained.append((int(cid), int(amount)))
            calls += self._currency_updated(addr, cid)
        body = struct.pack("<I", len(gained)) + b"".join(
            struct.pack("<iq", cid, amount) for cid, amount in gained)
        return calls + runtime.athlete_method("showDecomposeChips", body)
    def _session_outfit(self, addr):
        if addr not in self._outfit:
            outfit = athlete_requests.Outfit.from_dict((session_state.LOGIN_STATE or {}).get("outfit"))
            if outfit.prepare_for_client(runtime.current_gender()):
                blob = outfit.to_dict()
                if session_state.LOGIN_STATE is not None:
                    session_state.LOGIN_STATE["outfit"] = blob
                self._save_outfit(outfit)
            self._outfit[addr] = outfit
        return self._outfit[addr]
    def _settle(self, addr, diamonds, props, reason, gold=0, request_id=None):
        """Charge diamonds/gold and grant props via modules.economy.transaction.settle."""
        wallet = self._session_wallet(addr)
        recent = self._recent_got.get(addr)
        ok, recent = economy_tx.settle(
            wallet, diamonds, props, reason, gold=gold,
            owned=self._owned(addr), counts=self._counts(addr), recent_got=recent,
            load_inventory=lambda: runtime.load_accounts().get(_inventory_key()) or {},
            save_local=save_local_state,
            request_id=request_id,
        )
        if recent is not None:
            self._recent_got[addr] = recent
        return ok
    def _persist_ticket_balances(self, addr):
        """Write non-diamond supply ticket balances into local inventory (unlinked accounts)."""
        wallet = self._session_wallet(addr)
        tickets = {
            cid: int(wallet.balances.get(cid, 0))
            for cid in athlete_requests.supply_ticket_currencies()
            if cid != athlete_requests.YUANBAO
        }
        if tickets:
            save_local_state(currencies=tickets)
    def _note_activity_event(self, addr, kind, amount=1):
        """Advance Activity Points missions of ``kind`` (lobby_events.activity_event)."""
        try:
            import modules.events._events_impl as lobby_events
            if os.environ.get("DAILY_ACTIVITY_SYNC", "on") == "off":
                return
            now = athlete_requests.game_now()
            st = lobby_events.activity_state(runtime.load_accounts().get(_activity_key()), now)
            calls = lobby_events.activity_event(st, kind, amount)
            if calls and not account_link.current():
                # Linked buys stay on RoS_Server. saved_accounts.json is the offline store.
                runtime.save_account(_activity_key(), st)
                # Sync is pushed on next claim / login; avoid lobby spam mid-draw.
        except Exception as e:
            print(f"      [BASEAPP] activity_event({kind}) skipped: {e}")
    def _reply_after_settle(self, tag, build, final):
        """Reply bytes after a successful _settle: build() (balance / item / recent-got updates)
        followed by final() (the client's result method). The player has been charged, so an
        error while building the extras is logged and the result method is still sent."""
        try:
            extras = build()
        except Exception as e:
            print(f"      [BASEAPP] {tag}: reply extras failed after settle ({type(e).__name__}: {e}); sending result only")
            extras = b""
        return extras + final()
    def _currency_props(self, addr, diamonds, gold):
        """Balance updates for a settled buy: onYBUpdated for diamonds, onCurrencyUpdated for coins."""
        calls = self._diamond_props(addr) if diamonds else b""
        if gold:
            calls += runtime.athlete_method("onCurrencyUpdated", struct.pack(
                "<iqi", athlete_requests.GP, self._session_wallet(addr).balances.get(athlete_requests.GP, 0), 0))
        return calls
    def _cultivate_compound(self, addr, cultivate_id, rule_id, compound_type):
        """Depot > Workshop upgrade (Athlete.appearanceCultivateCompound). Checks the rule
        against this session's counts and coins (athlete_requests.plan_cultivate_compound), then:
        linked -> account_link.workshop_compound (RoS_Server re-checks and applies it in one
        transaction, idempotent on request_id); not linked -> session state plus
        save_local_state(add_items=[target]). Local-mode limits: saved_accounts.json keeps item
        ids only, so consumed copies and spent coins last for the session only.
        Replies: onDelDtsAppearanceFoldedItem per consumed prop, onAddDtsAppearanceItem for the
        target, onCurrencyUpdated per spent currency, then onAppearanceCultivateCompound(target);
        or onAppearanceCultivateCompoundFailed(tips, cultivateID, ruleID, compoundType,
        currencyType, price)."""
        import uuid as _uuid
        request_id = _uuid.uuid4().hex
        tag = f"cultivate={cultivate_id} rule={rule_id} type={compound_type} request_id={request_id}"

        def failed(key, currency_type=0, price=0, tips=None):
            print(f"      [BASEAPP] appearanceCultivateCompound {tag} result=failed reason={key}")
            return runtime.athlete_method("onAppearanceCultivateCompoundFailed",
                                  runtime._bw_blob((tips or athlete_requests.CULTIVATE_TIPS[key]).encode())
                                  + struct.pack("<iiiii", cultivate_id, rule_id, compound_type,
                                                int(currency_type), int(price)))

        if addr in self._cultivate_busy:           # double tap while the first one is running
            return failed("busy")
        self._cultivate_busy.add(addr)
        try:
            counts = self._counts(addr)
            wallet = self._session_wallet(addr)
            plan = athlete_requests.plan_cultivate_compound(
                cultivate_id, rule_id, compound_type, counts, wallet.balances.get(athlete_requests.GP, 0))
            if not plan["ok"]:
                return failed(plan["reason"], plan["currency_type"], plan["price"], plan["tips"])
            target = plan["target"]
            linked = bool(account_link.current())
            result = None
            if linked:
                compound = getattr(account_link, "workshop_compound", None)
                result = compound(request_id, plan["require"], plan["consume"], plan["consume_currency"],
                                  plan["add"], f"workshop:{cultivate_id}:{rule_id}") if compound else None
                if result and "_error" in result:
                    print(f"      [ACC-LINK] workshop compound refused by RoS_Server ({result.get('_error')})")
                    return failed("props")
                if not result:
                    print(f"      [ACC-LINK] workshop compound: RoS_Server unreachable or not supported, nothing changed")
                    return failed("server")
            for pid, n in plan["consume"]:
                counts[pid] = counts.get(pid, 0) - n
            for cid, amount in plan["consume_currency"]:
                wallet.balances[cid] = wallet.balances.get(cid, 0) - amount
            for pid, n in plan["add"]:
                counts[pid] = counts.get(pid, 0) + n
            if linked:                                 # RoS_Server's numbers win over the local deltas
                for it in result.get("items") or []:   # current counts of the touched props
                    counts[int(it["prop_id"])] = int(it.get("number") or 0)
                for cid, amount in (result.get("currencies") or {}).items():
                    wallet.balances[int(cid)] = int(amount)
                replayed = bool(result.get("replayed"))
            else:
                save_local_state(add_items=[pid for pid, _n in plan["add"]])
                replayed = False
            for pid in [p for p, n in counts.items() if n <= 0]:
                del counts[pid]
            self._owned(addr).add(target)
            for pid, _n in plan["consume"]:
                if pid not in counts:
                    self._owned(addr).discard(pid)
            calls = b""
            for pid, n in plan["consume"]:             # ITEM_ID, ITEM_CNT (folded/stacked copies)
                calls += runtime.athlete_method("onDelDtsAppearanceFoldedItem", struct.pack("<ii", pid, n))
            calls += self._grant_props([target], force=True, addr=addr)
            for cid, _amount in plan["consume_currency"]:   # iCurrency.onCurrencyUpdated(id, new balance, src)
                calls += runtime.athlete_method("onCurrencyUpdated",
                                        struct.pack("<iqi", cid, wallet.balances.get(cid, 0), 0))
            print(f"      [BASEAPP] appearanceCultivateCompound {tag} result=ok target={target} "
                  f"consume={plan['consume']} currency={plan['consume_currency']} replayed={replayed} "
                  f"linked={linked}")
            return calls + runtime.athlete_method("onAppearanceCultivateCompound", struct.pack("<i", target))
        finally:
            self._cultivate_busy.discard(addr)
    @staticmethod
    def _link_call(fn_name, *args):
        """account_link.<fn_name>(*args) when linked and the function exists; None = not linked,
        not supported, or RoS_Server down."""
        fn = getattr(account_link, fn_name, None)
        if not account_link.current() or fn is None:
            return None
        try:
            return fn(*args)
        except Exception as e:
            print(f"      [ACC-LINK] {fn_name} failed: {e!r}")
            return None
    def _mail_update_calls(self, reason):
        """onMailUpdate(PYTHON mails, PYTHON topMails=[]). The client reverses `mails` before
        caching, so they go oldest first (newest ends up on top)."""
        py = athlete_requests.py
        mails = self._link_call("list_mails")
        if mails is None:
            print(f"      [BASEAPP] {reason}: mail list unavailable (not linked or RoS_Server down) -> 0 mails")
            mails = []
        entries = sorted((runtime.mail_list_entry(m) for m in mails), key=lambda e: (e["when"], e["mailID"]))
        # UISystemMail.refreshMailList does not cap the list. Attachments are capped
        # at 6 in lobby.runtime.mail_props (prop_1..prop_6). docs/MAIL_FINDINGS.md.
        print(f"      [BASEAPP] {reason} -> onMailUpdate {len(entries)} mails "
              f"({sum(1 for e in entries if e['unread'])} unread)")
        return runtime.athlete_method("onMailUpdate", py(entries) + py([]))
    def _mail_request(self, addr, name, rd):
        py = athlete_requests.py
        if name == "requestMails":
            return self._mail_update_calls("requestMails")
        if name == "delMails":                # PY_LIST of mail ids, decoded without running code
            try:
                ids = client_pickle.int_list(rd.blob())
            except pickle.UnpicklingError as e:
                print(f"      [BASEAPP] delMails refused: {e}")
                return b""
            deleted = [mid for mid in ids if self._link_call("delete_mail", mid)]
            print(f"      [BASEAPP] delMails {ids} -> deleted {deleted}")
            return self._mail_update_calls("delMails")
        mail_id = rd.i32()
        if name == "requestMailDetail":
            detail = self._link_call("mail_detail", mail_id)
            if not detail or "_error" in detail:
                why = (detail or {}).get("_error", "unavailable")
                print(f"      [BASEAPP] requestMailDetail mail={mail_id} result=failed reason={why}")
                return runtime.athlete_method("onLoadMailDetailFailed", struct.pack("<i", mail_id))
            extra = runtime.mail_extra_info(detail)
            print(f"      [BASEAPP] requestMailDetail mail={mail_id} result=ok props={extra['props']} "
                  f"gold={int(detail.get('gold') or 0)} claimed={bool(detail.get('claimed'))}")
            return runtime.athlete_method("onLoadMailDetail", struct.pack("<i", mail_id)
                                  + runtime._bw_blob(runtime.mail_content(detail).encode()) + py(extra))
        if name == "getAwardFromMail":
            return self._mail_claim(addr, mail_id)
        ok = bool(self._link_call("delete_mail", mail_id))       # deleteMail
        print(f"      [BASEAPP] deleteMail mail={mail_id} result={'deleted' if ok else 'not deleted'}")
        return self._mail_update_calls("deleteMail")
    def _mail_claim(self, addr, mail_id):
        """getAwardFromMail: RoS_Server claims the attachments in one transaction (claim_mail);
        the returned counts and coin balance are applied to this session, the new copies are
        added to the client package, then onGetAwardFromMail(prop ids, one per copy). Refused,
        replayed, busy or down: onGetAwardFromMail([]) and nothing changes here."""
        py = athlete_requests.py
        empty = runtime.athlete_method("onGetAwardFromMail", py([]))
        busy = self.__dict__["_gate"].__dict__.setdefault("_mail_busy", set())
        if addr in busy:                           # double tap while the first claim is running
            print(f"      [BASEAPP] getAwardFromMail mail={mail_id} result=busy")
            return empty
        busy.add(addr)
        try:
            result = self._link_call("claim_mail", mail_id)
            if not result:
                print(f"      [BASEAPP] getAwardFromMail mail={mail_id} result=failed reason=unavailable")
                return empty
            if "_error" in result:
                print(f"      [BASEAPP] getAwardFromMail mail={mail_id} result=refused reason={result['_error']}")
                return empty
            if result.get("replayed"):
                print(f"      [BASEAPP] getAwardFromMail mail={mail_id} result=replayed (already claimed)")
                return empty
            copies = runtime.mail_award_ids(result.get("props"))
            counts = self._counts(addr)
            self._add_counts(addr, copies)
            for it in result.get("items") or []:   # RoS_Server's current counts win
                counts[int(it["prop_id"])] = int(it.get("number") or 0)
            for pid in [p for p, n in counts.items() if n <= 0]:
                del counts[pid]
            self._owned(addr).update(copies)
            wallet = self._session_wallet(addr)
            gp = athlete_requests.GP
            before = int(wallet.balances.get(gp, 0))
            currencies = result.get("currencies") or {}
            if str(gp) in currencies or gp in currencies:
                after = int(currencies.get(str(gp), currencies.get(gp)))
            else:
                after = before + int(result.get("gold") or 0)
            calls = self._grant_props(copies, force=True, addr=addr)
            if after != before:                    # iCurrency.onCurrencyUpdated(id, new balance, src)
                wallet.balances[gp] = after
                calls += runtime.athlete_method("onCurrencyUpdated", struct.pack("<iqi", gp, after, 0))
            print(f"      [BASEAPP] getAwardFromMail mail={mail_id} result=ok props={copies} "
                  f"gold={int(result.get('gold') or 0)} balance={before}->{after}")
            return calls + runtime.athlete_method("onGetAwardFromMail", py(copies))
        finally:
            busy.discard(addr)
    def _worn_tag_ids(self):
        """Equipped frame, VIP medallion, nameplate and chat bubble. Zeros are off."""
        state = session_state.LOGIN_STATE or {}
        ids = []
        for key, _method, _prop in runtime.TAG_SLOTS.values():
            pid = int(state.get(key) or 0)
            if pid > 0 and pid not in ids:
                ids.append(pid)
        return ids
    def _tag_list_calls(self):
        """Depot checkbox for tag rows. Clothes use a worn list; these four types use this one."""
        ids = self._worn_tag_ids()
        arr = struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", i) for i in ids)
        return (runtime.athlete_method("onUpdateDtsTagAppearanceList", arr) +
                runtime.athlete_method("onUpdateDtsShowTagAppearanceList", arr))
    def _set_profile_tag(self, addr, pid, slot, source):
        """Wear one profile tag (0 clears it). Saves the id, sets the Athlete property, then
        the tag list the depot tick reads, then redraws the lobby portrait."""
        key, method, prop = slot
        pid = int(pid)
        saved = None
        if key == "head_frame" and account_link.current():
            saved = self._link_call("set_head_frame", pid)
            if not saved:
                print("      [ACC-LINK] head frame not saved to RoS_Server")
        local_key = {
            "head_frame": _local_head_frame_key,
            "identify_tag": _local_identify_tag_key,
            "nameplate": _local_nameplate_key,
            "chat_bubble": _local_chat_bubble_key,
        }[key]()
        runtime.save_account(local_key, pid)
        if session_state.LOGIN_STATE is not None:
            session_state.LOGIN_STATE[key] = pid
        extra = f" (RoS_Server: {'saved' if saved else 'not saved'})" if key == "head_frame" else ""
        print(f"      [BASEAPP] {source} {key} -> {pid}{extra}")
        raw = struct.pack("<i", pid)
        reply = runtime.athlete_method(method, raw)
        try:
            from battle.wire.codec import prop_update
            eid = int(os.environ.get("ATHLETE_ID", "10002"))
            reply = prop_update("Athlete", eid, prop, raw) + reply
        except Exception as e:
            print(f"      [BASEAPP] {prop} property update skipped: {e!r}")
        return reply + self._tag_list_calls() + runtime._portrait_sync_call()
    def _battle_match(self, addr):
        import battle.wire as battle_flow
        m = self.__dict__.setdefault("_matches", {})
        if addr not in m:
            m[addr] = battle_flow.Match()
        return m[addr]
    def _match_session(self, addr):
        return self._match_sessions.get(addr)
    def _start_match_session(self, addr):
        """Create the in-match MatchSession seam and auto-load battle/modules (RO-058)."""
        from battle.session import MatchSession, load_battle_modules
        self._end_match_session(addr)

        def _send(body, _addr=addr):
            bf = self._last_bf.get(_addr)
            if bf is None:
                return
            self._send_bundle(_addr, body, self._last_client_seq.get(_addr), bytes(bf))

        session = MatchSession(addr, _send)
        session.gate = self
        bf_key = self._last_bf.get(addr)
        session.bf_key = bytes(bf_key) if bf_key is not None else None
        # Gun / vehicle / item skins for match play (avatar lists + LandCar characterType).
        session.outfit = self._session_outfit(addr)
        session.legacy_match = self._battle_match(addr)
        load_battle_modules(session)
        self._match_sessions[addr] = session
        return session
    def _end_match_session(self, addr):
        session = self._match_sessions.pop(addr, None)
        if session is not None:
            session.close()
    def _enter_battle(self, addr):
        self._enter_addr(addr)
        if addr not in self._last_bf and addr in self._handoff_bf:
            self._last_bf[addr] = self._handoff_bf[addr]
        if self._in_battle.get(addr) or addr not in self._last_bf:
            return
        self._in_battle[addr] = True
        self.__dict__.setdefault("_matches", {}).pop(addr, None)     # fresh doors/loot for each match
        self.__dict__.setdefault("_battle_t0", {})[addr] = time.time()
        self.__dict__.setdefault("_space_sent", {}).pop(addr, None)
        self.__dict__.setdefault("_last_gt", {}).pop(addr, None)
        self.__dict__.setdefault("_flight", {}).pop(addr, None)
        map_id = int(self._map_choice.get(addr) or os.environ.get("BATTLE_MAP", "700"))
        char = int(os.environ.get("BATTLE_CHAR", "0")) or runtime.get_account_char()
        # BattleGroundAvatar (Avatar + iDtsEquip/iDtsProp/iDtsPackage/iDtsEquipAppearanceAvatar):
        # plain Avatar lacks dtsBattlegroundPropAppearanceList (PlayerCommonAppear.onInit).
        ent = os.environ.get("BATTLE_ENTITY", "BattleGroundAvatar")
        outfit = self._session_outfit(addr)
        # Hall Display vehicle / firearm → match appearance lists when Depot equip lists are empty.
        if not outfit.vehicle and outfit.hall_vehicle:
            outfit.vehicle = list(outfit.hall_vehicle)
        if not outfit.weapon:
            w, _pose = outfit.get_out_weapon(runtime.current_gender())
            if w:
                outfit.weapon = [int(w)]
        print(
            "      [BASEAPP] -> battle outfit: body %s wear %s weapon %s vehicle %s bgprop %s"
            % (outfit.body, outfit.wear, outfit.weapon, outfit.vehicle, outfit.bgprop)
        )
        from battle.world.space import prepare_island_position
        spawn = prepare_island_position()
        cbp_msg, ccp_msg = runtime.avatar_create_messages(map_id, char, runtime.get_account_name(), ent, outfit=outfit, pos=spawn)
        print("      [BASEAPP] -> battle spawn (prep island) at (%.0f, %.0f, %.0f)" % spawn)
        print(f"      [BASEAPP] -> battle: resetEntities + {ent} (map {map_id}, char {char})")
        self._send_bundle(addr, b"\x04\x00" + cbp_msg + ccp_msg, self._last_client_seq.get(addr), self._last_bf[addr])
        # In-match seam: empty modules/ keeps trigger_battle.txt + battle_flow behaviour unchanged.
        self._start_match_session(addr)
        ticket = self.__dict__.setdefault("_battle_tickets", {}).pop(addr, None)
        if ticket is None:
            ticket = _public_party_ticket()
        try:
            from gameplay.sessions import apply_ticket
            from gameplay.team_state import register as register_team

            session = self._match_sessions.get(addr)
            if session is not None and ticket:
                apply_ticket(session, ticket)
                print("      [BATTLE] ticket queue=%s team_size=%s humans=%s team=%s" % (
                    ticket.get("queue"), ticket.get("team_size"), ticket.get("human_count"), ticket.get("team_key")))
                if ticket.get("team_key") and ticket.get("team_gids"):
                    register_team(ticket["team_key"], ticket["team_gids"])
                if ticket.get("queue") in ("custom", "custom_room"):
                    session.custom_room = True
        except Exception as exc:
            print("      [BATTLE] session ticket skipped: %r" % (exc,))
        try:
            import battle.matchmaking.room as match_room
            match_room.join(
                self, addr, runtime.get_account_name(), account_link.current_gid(), char, outfit,
                queue=(ticket or {}).get("queue", "public"),
                team_id=(ticket or {}).get("team_id"),
                group_key=(ticket or {}).get("group_key"),
            )
        except Exception as e:
            print(f"      [ROOM] join failed: {e!r}")
    def _hall_team_member(self, addr, in_world=True):
        """HALL_TEAM_MEMBER_CLIENT for our own player: .def defaults plus identity and outfit."""
        D = bwdefs.shared()
        outfit = self._session_outfit(addr)
        arr = lambda ids: struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", i) for i in ids)
        ov = {"entID": struct.pack("<i", int(os.environ.get("ATHLETE_ID", "10002"))),
              "gid": struct.pack("<Q", account_link.current_gid()),
              "nickname": bwdefs.blob(runtime.get_account_name().encode()),
              "level": struct.pack("<i", 1),
              "characterType": struct.pack("<i", runtime.get_account_char()),
              # UIMain shows the "GAMING" tag on a squad member whose inWorld > 0
              "inWorld": b"\x01" if in_world else b"\x00",
              # 0 is not a theme prop (iHallTeam.onEnterHallTeam -> getHallThemeScore(0) -> None.PROP_TYPE)
              "hallThemeID": struct.pack("<i", self._hall_theme(addr)[0]),
              "dtsBodyAppearanceList": arr(outfit.body),
              "dtsWearableAppearanceList": arr(outfit.wear),
              # [weapon skin, pose]: UIMain appends the gender and character_scene.initDressInfo reads all
              # three. {} raised TypeError and [] IndexError, which stopped the client before it set up
              # the teammate's kick/promote menu and flag.
              "outGameWeapon": athlete_requests.py(list(next(iter(outfit.out_weapon.values()), (0, 0)))[:2]),
              "hallVehicleAppearanceList": arr(outfit.hall_vehicle),
              "nationalFlag": bwdefs.blob(runtime.get_national_flag().encode())}
        return b"".join(ov.get(n) or bwdefs.encode_default(t, fd) for n, t, fd in D.resolve("HALL_TEAM_MEMBER_CLIENT")[1])
    def _hall_theme(self, addr):
        """(lobby theme, display vehicles) of the player at `addr` (their account state has to be loaded)."""
        outfit = self._session_outfit(addr)
        return outfit.theme or runtime.hall_theme_id(0), list(outfit.hall_vehicle)
    def _recent_list(self, addr):
        if addr not in self._recent_got:
            state = session_state.LOGIN_STATE if session_state.LOGIN_STATE is not None else local_state()
            self._recent_got[addr] = runtime._resolve_recent_got(state)
        return self._recent_got[addr]
    def _recent_update_calls(self, addr, prop_ids):
        """Athlete.recentGotPropIDList for the Depot > Recent tab."""
        if not prop_ids or addr is None:
            return b""
        recent = runtime._merge_recent_got(self._recent_list(addr), prop_ids)
        self._recent_got[addr] = recent
        if session_state.LOGIN_STATE is not None:
            session_state.LOGIN_STATE["recent_got"] = recent
        if account_link.current():
            if not account_link.persist_recent_got(recent):
                print("      [ACC-LINK] recent_got not saved to RoS_Server")
        else:
            save_local_state(recent_got=recent)
        return runtime.athlete_method("onUpdateRecentGotPropIDList", runtime._int_array(recent), quiet=True)
    def _grant_props(self, prop_ids, force=False, addr=None):
        """Add won appearance items to the client's package (other prop kinds: display only)."""
        appearance = set(runtime._all_appearance_ids())
        info = runtime._bw_blob(__import__("pickle").dumps({"ex_tm": 0}, protocol=2))
        calls = b""
        granted = []
        for iid in prop_ids:
            if force or iid in appearance:
                granted.append(int(iid))
                item = runtime._bw_blob(os.urandom(16)) + struct.pack("<i", 1) + info + struct.pack("<i", 0)
                calls += runtime.athlete_method("onAddDtsAppearanceItem",
                                        struct.pack("<iI", iid, 1) + item + struct.pack("<ii", 0, 0), quiet=True)
        return calls + self._recent_update_calls(addr, granted)
    def _lobby_data_calls(self):
        """Client-side Athlete attributes the real server fills at login (lobby UI reads them in
        UIMain.on_enter; a missing one aborts the whole lobby UI setup)."""
        import pickle, time as _t
        now = int(athlete_requests.game_now())
        lucky = {
            "operation": 10000,
            "luckySeasonDraws": 0, "luckyRoundCloseTime": now + 172800, "luckySeasonNo": 1,
            "luckyRoundBuff": 0, "luckyRoundState": 1, "luckySeasonEndTime": now + 30 * 86400,
            "luckySeasonGiftGotState": [], "luckyRoundGotIndex": [], "luckyRoundGift": [],
            "luckyRoundDraws": 0, "luckyRoundNo": 1, "luckySeasonCharge": 0,
            "luckyRoundGiftValue": 0, "luckyRoundRefreshTime": now + 21600,
            "luckyRoundIsSuper": False, "luckyRoundByRecommend": False,
        }   # all keys required: refreshLuckyCarnivalData indexes each of them (do not trim)
        py = lambda o: runtime._bw_blob(pickle.dumps(o, protocol=2))
        month_rebate = {"awards": {}, "status": [0] * 32, "gotUpradePropIdxes": [], "exp": 0}
        # Server clock first: client_utils.getServerSysTime() = this origin + elapsed
        # BigWorld time (10 Hz ticks, hence tenths of a second); without it the client uses
        # the device clock.
        calls = (runtime.athlete_method("syncServerTime", struct.pack("<q", int(now * 10))) +
                 runtime.athlete_method("syncServerTimeZone", struct.pack("<qqq", 0, 0, 0)))
        # Monthly Supreme (SysEnableMonthSupply) stays on. The page reads the device clock, and
        # the phone carries common/supplement_utils.nxs so a 2026 clock still finds the box.
        # Put SysEnableMonthSupply in LOBBY_SWITCHES_OFF to hide it; SUPPLY_ENABLE_MONTH_SUPPLY=on
        # removes that name again.
        # Returning-player sign-in (UIDtsSign via huiliu) and friend recall (Recruit Rewards) pop
        # up at login once the date is in 2022; their data is not served, so UIDtsSign stays an
        # empty dim mask that blocks the lobby. Off as well (LOBBY_SWITCHES_OFF, comma list).
        # EnableEntertainScore: the result screen's Exit / Next then opens the entertainment-score
        # panel, which reads newEntertainScore etc. from the result row (KeyError on device); the
        # gateway serves no entertainment score, so Exit / Next take the normal transit panel.
        flags = _api_game_functions()
        off = os.environ.get("LOBBY_SWITCHES_OFF", "EnableEntertainScore")
        names = [x.strip() for x in off.split(",") if x.strip()]
        if flags is not None and _function_allowed(flags, "buttons"):
            names = [name for name in names if name not in _RECALL_SWITCHES]
        elif flags is not None and not _function_allowed(flags, "buttons"):
            names.extend(name for name in _RECALL_SWITCHES if name not in names)
        if "EnableEntertainScore" not in names:
            names.append("EnableEntertainScore")
        if flags is not None and not _function_allowed(flags, "month_supply"):
            if "SysEnableMonthSupply" not in names:
                names.insert(0, "SysEnableMonthSupply")
        if runtime._env_on("SUPPLY_ENABLE_MONTH_SUPPLY"):
            names = [name for name in names if name != "SysEnableMonthSupply"]
        off = ",".join(names)
        for sw in filter(None, (x.strip() for x in off.split(","))):
            calls += runtime.athlete_method("onSetSwitches", runtime._bw_blob(sw.encode()) + b"\x00", quiet=True)
        # Weekly supply push (UIMgr.gotoThisWeekSupplyPackage) opens Supply at every login
        # until hasAlreadyShowSupplyID equals this week's box; the client reports it with
        # setHasAlreadyShowSupplyID. SUPPLY_PREACK_WEEKLY_PUSH stores Supreme box 9778 and can
        # pin Helios art on first open; leave it off unless you are debugging the weekly push.
        shown = (runtime.load_accounts().get("supply_push") or {}).get("id", 0)
        if not shown and runtime._env_on("SUPPLY_PREACK_WEEKLY_PUSH"):
            sid = athlete_requests.this_week_supply_id()
            if sid:
                runtime.save_account("supply_push", {"id": sid})
                shown = sid
        calls += runtime.athlete_method("onUpdateAlreadyShowSupplyID", struct.pack("<i", int(shown)))
        # Hall theme: dtsHallThemeID defaults to 0, which has no theme data. Leaving the outfit
        # screen restores the theme (HallTheme.onShowOriTheme -> onThemeChange -> onUIChange),
        # hits currentThemeData None ('DEFAULT_LIGHT'), aborts leave_ui and leaves every UI
        # hidden. 270000 = const.DEFAULT_HALL_THEME_ID.
        # The saved theme (Store -> Lobby Theme -> Use) wins over the default.
        calls += runtime.athlete_method("onUpdateDtsHallThemeID", struct.pack("<i", runtime.hall_theme_id()))
        try:
            import modules.events.christmas as christmas
            calls += christmas.notice_calls()
        except Exception as e:
            print(f"      [BASEAPP] Warning: christmas notices skipped: {e}")
        try:
            recent = runtime._resolve_recent_got(session_state.LOGIN_STATE or local_state())
            calls += runtime.athlete_method("onUpdateRecentGotPropIDList", runtime._int_array(recent), quiet=True)
        except Exception as e:
            print(f"      [BASEAPP] Warning: onUpdateRecentGotPropIDList skipped: {e}")
        try:
            calls += runtime.athlete_method("onUpdateLuckyCarnivalData", py(lucky))
        except Exception as e:
            print(f"      [BASEAPP] Warning: onUpdateLuckyCarnivalData skipped: {e}")
        try:
            calls += runtime.athlete_method("gmsyncRedPoints", struct.pack("<I", 0))
        except Exception as e:
            print(f"      [BASEAPP] Warning: gmsyncRedPoints skipped: {e}")
        try:
            # version, dailyCount, weeklyCount, dailyTs, weeklyTs, weeklyGiftState, clickState, weeklyGotList
            calls += runtime.athlete_method("onAccumulateChargeUpdate", struct.pack("<7i", 0, 0, 0, 0, 0, 0, 0) + py([]))
        except Exception as e:
            print(f"      [BASEAPP] Warning: onAccumulateChargeUpdate skipped: {e}")
        try:
            # Default: empty stub at login (fast enterHall). SUPPLY_CATALOG_AT_LOGIN sends the same
            # cached blob as queryAvailableSupplement so tab switches do not wait on a late catalogue.
            sup_arg = supply_cache.supplement_info_blob() if runtime._env_on("SUPPLY_CATALOG_AT_LOGIN") else py({})
            calls += runtime.athlete_method("onQueryAvailableSupplement", sup_arg)
            calls += runtime.athlete_method("onUpdateBuySupplementCntDict", py({}) + py({}) + py({}))
        except Exception as e:
            print(f"      [BASEAPP] Warning: onQueryAvailableSupplement stub skipped: {e}")
        try:
            # iVip.syncVipInfo: vipInfo keyed by card type. Each card includes rebateCoupon
            # (empty when there is no coupon) because the Supply payment buttons subscript it.
            calls += runtime.athlete_method("syncVipInfo", py(lobby_vip.vip_info(runtime.vip_claimed())))
        except Exception as e:
            print(f"      [BASEAPP] Warning: syncVipInfo skipped: {e}")
        try:
            # Benefits > Activity Points (ui.UIDailyActivity). The panel reads the client-only
            # activityProgressList / activityStateList / dailyActivityRewardStateList, which only
            # the iDailyActivity.sync* methods fill; without them [0] raised KeyError and the panel
            # could not close. Fresh-day values as the client's resetDailyActivityState builds them:
            # 14 activities (iterDailyActivityData), 4 daily tiers (30/60/90/120 pts), 2 weekly
            # tiers (300/600 pts), all const.RewardState.UnmetNeeds (0).
            # The account's stored state (server/lobby_events.py); a new day starts from those values.
            if os.environ.get("DAILY_ACTIVITY_SYNC", "on") == "off" or not _function_allowed(flags, "events"):
                raise RuntimeError("DAILY_ACTIVITY_SYNC=off")
            import modules.events._events_impl as lobby_events
            act = lobby_events.activity_state(runtime.load_accounts().get(_activity_key()), athlete_requests.game_now())
            for n, a in lobby_events.activity_sync_calls(act):
                calls += runtime.athlete_method(n, a)
        except Exception as e:
            print(f"      [BASEAPP] Warning: daily activity sync skipped: {e}")
        try:     # lane 2: stored sign-in time/level (popup stays closed after today's claim)
            import modules.events._events_impl as lobby_events
            if os.environ.get("SIGNIN_SYNC", "on") != "off":
                st, now = runtime.load_accounts().get(_signin_key()), athlete_requests.game_now()
                sync = lobby_events.signin_login_calls(st, now)
                for n, a in sync:
                    calls += runtime.athlete_method(n, a)
                print(f"      [BASEAPP] sign-in sync: level {int((st or {}).get('level') or 0)}, "
                      f"{'claimed today, popup closed' if lobby_events.signed_today(st, now) else 'popup due'}"
                      f" ({', '.join(n for n, _a in sync) or 'nothing stored'})")
        except Exception as e:
            print(f"      [BASEAPP] Warning: sign-in sync skipped: {e}")
        try:
            calls += runtime.athlete_method("syncMonthPayRebateSpecialAwardInfo", py(month_rebate))
        except Exception as e:
            print(f"      [BASEAPP] Warning: syncMonthPayRebateSpecialAwardInfo skipped: {e}")
        try:
            # Event panel (UILimitWelfareController.on_enter) reads personalRecommendCanBuy, set
            # only by iPersonalRecommend.onPersonalRecommendStateUpdated(state, time, gift, version).
            # No personal offer: state 0, empty gift list.
            calls += runtime.athlete_method("onPersonalRecommendStateUpdated", struct.pack("<ii", 0, 0) + py([]) + struct.pack("<i", 0))
        except Exception as e:
            print(f"      [BASEAPP] Warning: onPersonalRecommendStateUpdated skipped: {e}")
        try:
            # Activity panel (UILimitWelfareController.on_enter line 73) next reads isTelkosmeOpen,
            # set only by syncTelkomseOpenStatus(BOOL) (Telkomsel carrier promo): closed.
            calls += runtime.athlete_method("syncTelkomseOpenStatus", b"\x00")
        except Exception as e:
            print(f"      [BASEAPP] Warning: syncTelkomseOpenStatus skipped: {e}")
        try:
            # Prefer persisted Brave Book state so pass ownership survives reconnect.
            st = self._training_state(("lobby-sync", 0))
            calls += season_protocol.lobby_sync_calls(runtime.athlete_method, state=st)
        except Exception as e:
            print(f"      [BASEAPP] Warning: training event lobby sync skipped: {e}")
        try:
            action_ids, suit_action_ids = runtime._all_action_ids()
            emoji_ids = runtime._all_emoji_ids()
            calls += runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"SysEnableInGameAction") + b"\x01", quiet=True)
            calls += runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"SysEnableInGameAction") + b"\x01", quiet=True)
            calls += runtime.athlete_method("onSyncSwitches", runtime._bw_blob(b"SysEnableEmoji") + b"\x01", quiet=True)
            calls += runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"SysEnableEmoji") + b"\x01", quiet=True)
            if action_ids:
                calls += runtime.athlete_method("syncDtsInGameActionAppearanceIDs", py(action_ids))
            calls += runtime.athlete_method("syncDtsInGameActionSuitAppearanceIDs", py(suit_action_ids))
            if emoji_ids:
                arr_fn = lambda ids: struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", int(i)) for i in ids)
                calls += runtime.athlete_method("onUpdateDtsEmojiList", arr_fn(emoji_ids))
        except Exception as e:
            print(f"      [BASEAPP] Warning: action/emoji sync skipped: {e}")
        calls += runtime._portrait_sync_call()
        return calls
    def _sync_lobby_portrait(self, addr, bf_key):
        """Top-left profile avatar: without childBaseClientPropertyList the client has no portrait id;
        onSetPortrait('0') selects the built-in image for baseCharacterType."""
        self._enter_addr(addr)
        fid = runtime.portrait_file_id()
        level, exp = runtime.account_level()
        calls = runtime._portrait_sync_call() + runtime._level_sync_call()      # avatar image + level badge / exp bar
        self._send_bundle(addr, calls, self._last_client_seq.get(addr), bytes(bf_key))
        print(f"      [BASEAPP] profile sync fileID={fid!r} baseCharacterType={runtime.get_account_char()} "
              f"level={level} exp={exp}")
    def _unlock_all_batch(self, addr, bf_key, pos):
        """Give the test user every appearance item (onAddDtsAppearanceItem), a few per packet."""
        self._enter_addr(addr)
        import pickle
        ids = runtime._all_appearance_ids()
        n = int(os.environ.get("UNLOCK_BATCH", "12"))
        if pos >= len(ids) or self._hall_entered.get(addr) is None:
            if pos >= len(ids):
                print(f"      [BASEAPP] unlock-all done: {len(ids)} appearance items")
            return
        info = runtime._bw_blob(pickle.dumps({"ex_tm": 0}, protocol=2))   # handler reads info["ex_tm"] (0 = permanent)
        calls = b""
        for iid in ids[pos:pos + n]:
            item = runtime._bw_blob(os.urandom(16)) + struct.pack("<i", 1) + info + struct.pack("<i", 0)
            calls += runtime.athlete_method("onAddDtsAppearanceItem",
                                    struct.pack("<iI", iid, 1) + item + struct.pack("<ii", 0, 0), quiet=True)
        self._send_bundle(addr, calls, self._last_client_seq.get(addr), bytes(bf_key))
        runtime.asyncio.get_event_loop().call_later(float(os.environ.get("UNLOCK_GAP", "0.12")),
                                            self._unlock_all_batch, addr, bf_key, pos + n)
    def _push_appearance(self, addr, bf_key):
        self._enter_addr(addr)
        import pickle
        arr = lambda ids: struct.pack("<I", len(ids)) + b"".join(struct.pack("<i", i) for i in ids)
        py = lambda o: runtime._bw_blob(pickle.dumps(o, protocol=2))
        outfit = self._session_outfit(addr)
        body_ids = [int(x) for x in os.environ.get("APPEAR_BODY", "").split(",") if x.strip()]
        wear_ids = [int(x) for x in os.environ.get("APPEAR_WEAR", "").split(",") if x.strip()]
        if not body_ids:
            body_ids = list(outfit.shown("body") or outfit.body)
        if not wear_ids:
            wear_ids = list(outfit.shown("wear") or outfit.wear)
        calls = (runtime.athlete_method("onSetDtsAppearanceGender", struct.pack("<i", runtime.get_account_gender()[0])) +
                 runtime.athlete_method("onUpdateDtsShowBodyAppearanceList", arr(body_ids)) +
                 runtime.athlete_method("onUpdateDtsShowWearableAppearanceList", arr(wear_ids)))
        action_ids, suit_action_ids = runtime._all_action_ids()
        emoji_ids = runtime._all_emoji_ids()
        try:
            item_flag = b"\x01" if _function_allowed(_api_game_functions(), "items") else b"\x00"
            calls += runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"SysEnableInGameAction") + item_flag, quiet=True)
            calls += runtime.athlete_method("onSetSwitches", runtime._bw_blob(b"SysEnableEmoji") + item_flag, quiet=True)
            if action_ids:
                calls += runtime.athlete_method("syncDtsInGameActionAppearanceIDs", py(action_ids))
            calls += runtime.athlete_method("syncDtsInGameActionSuitAppearanceIDs", py(suit_action_ids))
            if emoji_ids:
                calls += runtime.athlete_method("onUpdateDtsEmojiList", arr(emoji_ids))
        except Exception as e:
            print(f"      [BASEAPP] Warning: _push_appearance action/emoji push failed: {e}")
        self._send_bundle(addr, calls, self._last_client_seq.get(addr), bytes(bf_key))
        print(f"      [BASEAPP] pushed appearance refresh body={body_ids} wear={wear_ids} + actions({len(action_ids)}) emojis({len(emoji_ids)})")
    def _transition_to_athlete(self, addr, bf_key):
        """Transition from Avatar battle/tutorial space into Athlete (Lobby/Hall player).
        PlayerAvatar already established Application.scene + Globals.player, satisfying
        prerequisites(). Sending resetEntities + createBasePlayer(Athlete) + enterHall
        causes PlayerAthlete.enterHall -> _realEnterHall -> SceneSystem.loadHallScene."""
        self._enter_addr(addr)
        if self._athlete_sent.get(addr):
            return
        self._athlete_sent[addr] = True
        print(f"      [BASEAPP] Transitioning to Athlete (Lobby/Hall)...")

        # 1. Reset current entities in battle space and create Athlete (Lobby player)
        # TRANSITION_RESET=off keeps the Avatar in the world (Globals.player stays set, which
        # ClientEntity.prerequisites requires before the Athlete can enter and get its RPCs).
        reset = b"\x04\x00" if os.environ.get("TRANSITION_RESET", "on") == "on" else b""
        trans_body = reset + runtime.athlete_create_message()

        # 2. Athlete is Base-only in BW defs, but BigWorld Mercury requires createCellPlayer
        # to populate ServerConnection::pPlayer_ (0x140) and trigger enterWorld() on player.
        # Without pPlayer_, EntityMessageHandler (0x94bc24) drops all incoming RPCs!
        if os.environ.get("ATHLETE_CELL", "off") == "on":
            ccp = (struct.pack("<II", int(os.environ.get("CCP_SPACE", "1")), 0) +
                   struct.pack("<3f", 0.0, 0.0, 0.0) + struct.pack("<3f", 0.0, 0.0, 0.0))
            trans_body += b"\x06" + struct.pack("<H", len(ccp)) + ccp
            print(f"      [BASEAPP] + createCellPlayer(Athlete)")

        c_seq = self._last_client_seq.get(addr)
        self._send_bundle(addr, trans_body, c_seq, bytes(bf_key))

        # 3. Schedule Athlete.onLogin + enterHall timer (give 2s for PlayerAthlete creation)
        delay = float(os.environ.get("HALL_DELAY", "2.0"))
        runtime.asyncio.get_event_loop().call_later(delay, self._send_enter_hall_calls, addr, bytes(bf_key))


_RECALL_SWITCHES = (
    "SysEnableHuiliuRecallSystem",
    "EnableRecallPlayer",
    "EnableNewRecallPlayer",
)


def _api_game_functions():
    """Admin allow flags. None when the API is not linked or the reply is unusable."""
    try:
        data = account_link._call("GET", "/api/v1/gateway/game/functions", None)
    except Exception:
        return None
    if not isinstance(data, dict) or "_error" in data:
        return None
    return data


def _function_allowed(flags, code):
    """Missing API or a missing key means the function stays allowed."""
    if not flags or code not in flags:
        return True
    return bool(flags[code])


def _public_party_ticket():
    """Public team ticket: a hall party of more than one player, or a solo player on the Duo/Squad/Five
    tab (bots take the open seats). Plain solo returns None so the battle stays a solo room."""
    try:
        import modules.teams.service as teams
        gid = account_link.current_gid()
        party = teams.team_of(gid)
        size = teams.effective_size(gid)
    except Exception:
        return None
    if size <= 1:
        return None
    if not party:
        return {
            "queue": "public",
            "map_id": 700,
            "team_size": size,
            "team_id": 1,
            "group_key": None,
            "grant_ranked": True,
            "team_key": "hall:solo:%s" % int(gid),
            "team_gids": [int(gid)],
            "fill_human_team": True,
            "human_count": 1,
            "human_team_id": 1,
        }
    team_id = int(party["id"])
    gids = [int(gid) for gid in party["members"]]
    return {
        "queue": "public",
        "map_id": 700,
        "team_size": size,
        "team_id": team_id,
        "group_key": None,
        "grant_ranked": True,
        "team_key": "hall:%s" % team_id,
        "team_gids": gids,
        "fill_human_team": True,
        "human_count": len(gids),
        "human_team_id": team_id,
    }
