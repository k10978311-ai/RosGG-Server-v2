"""Match end: result screen wire, RoS_Server report, session teardown (RO-071).

Gateway-local placement and rank deltas — not original RoS values. When the session
has ``return_to_lobby`` or ``gate`` set (future ``ros_server`` hook), schedules lobby
return after the result UI delay. Otherwise only the client result bytes and cleanup run.

Other modules call ``session.results_module.eliminate_player`` / ``declare_victory`` or
``apply_zone_fatal`` (zone module, RO-064).

``notify_fatal_if_dead(session, reason=...)`` bridges HP<=0 from heal/fall/combat into
``eliminate_player`` so death always opens results (audit P0, 2026-12-01).
"""

from __future__ import annotations

import os
import pickle
import struct
import time
import traceback
from dataclasses import dataclass, field

import infrastructure.api.account_link as account_link
import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs

AVATAR_ID = bf.AVATAR_ID
# The result screen's Exit / Next (10 s auto) sends requestLeaveDynamicSpace and ros_server returns
# the player to the lobby. This is only the fallback when that never comes: returning earlier left the
# result panel open on top of the lobby (device, 2026-11-27).
RESULTS_LOBBY_DELAY = float(os.environ.get("RESULTS_LOBBY_DELAY", "60"))


def notify_fatal_if_dead(session, *, reason="death"):
    """If the human player is at 0 HP / eliminated, end the match via results (idempotent)."""
    results = getattr(session, "results_module", None)
    if results is None or getattr(results, "ended", False) or getattr(results, "spectating", False):
        return False
    player = getattr(session, "player", None)
    dead = False
    if player is not None:
        dead = (not getattr(player, "alive", True)) or float(getattr(player, "health", 1)) <= 0
    zone = getattr(session, "zone_module", None)
    if not dead and zone is not None and int(getattr(zone, "player_hp", 1) or 0) <= 0:
        dead = True
    if not dead:
        return False
    if hasattr(results, "eliminate_player"):
        results.eliminate_player(reason=reason)
        return True
    return False


@dataclass
class MatchCounters:
    """Session stats mapped to ``GatewayMatchReport``."""

    kills: int = 0
    deaths: int = 0
    assists: int = 0
    damage: int = 0
    head_shots: int = 0
    hits: int = 0
    fires: int = 0
    collect_count: int = 0
    heal_count: int = 0
    kill_distance_dm: int = 0
    move_distance_dm: int = 0
    fight_time_seconds: int = 0
    team_mode: str = "solo"
    queue: str = "total"
    started_mono: float = field(default_factory=time.monotonic)


def _gid():
    try:
        return int(account_link.current_gid())
    except (TypeError, ValueError):
        return int(os.environ.get("CBP_GID", "9000000001"))


def _result_gid():
    """The row key: the client looks its row up with BigWorld.player().gid, which ros_server sets
    from account_link.current_gid()."""
    return int(account_link.current_gid())


def _nickname():
    cur = account_link.current() or {}
    return str(cur.get("nickname") or os.environ.get("BATTLE_NICK", "Player"))[:32]


def _encode_result_item(*, gid, nickname, kill, die, player_id=1, level=1, main_weapon=0, char_type=10002):
    """One ``SINGLE_BATTLE_GAME_RESULT_ITEM`` row."""
    return (
        struct.pack("<i", int(player_id))
        + bwdefs.blob(nickname.encode("utf-8"))
        + struct.pack("<Q", int(gid))
        + struct.pack("<i", int(level))
        + struct.pack("<i", int(main_weapon))
        + struct.pack("<i", int(kill))
        + struct.pack("<i", int(die))
        + struct.pack("<i", int(char_type))
        + struct.pack("<i", 0)  # rankDValue
    )


def encode_single_battle_game_result(players):
    """``SINGLE_BATTLE_GAME_RESULT`` bytes (ARRAY of items)."""
    rows = [p if isinstance(p, (bytes, bytearray)) else _encode_result_item(**p) for p in players]
    return struct.pack("<I", len(rows)) + b"".join(rows)


def encode_game_end(mode, players):
    """``BattleGroundSpace.gameEnd(INT8, SINGLE_BATTLE_GAME_RESULT)`` args."""
    return struct.pack("<b", int(mode)) + encode_single_battle_game_result(players)


def _py_arg(obj):
    return bwdefs.blob(pickle.dumps(obj, protocol=2))


def encode_on_battle_ground_result(
    *,
    map_id=700,
    mode_byte=0,
    placement,
    kills,
    extra_score=0,
    extra=None,
    meta=None,
):
    """``BattleGroundAvatar.onBattleGroundResult`` args (7 fields)."""
    extra = extra if extra is not None else {}
    meta = meta if meta is not None else {}
    return (
        struct.pack("<i", int(map_id))
        + struct.pack("<b", int(mode_byte))
        + struct.pack("<i", int(placement))
        + struct.pack("<i", int(kills))
        + struct.pack("<i", int(extra_score))
        + _py_arg(extra)
        + _py_arg(meta)
    )


def build_match_report(counters, *, placement, rank_score_delta=None):
    """Body for ``account_link.record_match``."""
    fight = counters.fight_time_seconds
    if fight <= 0:
        fight = max(0, int(time.monotonic() - counters.started_mono))
    delta = rank_score_delta
    if delta is None:
        if placement == 1:
            delta = 25
        elif placement <= 5:
            delta = 5
        else:
            delta = -5
    return {
        "queue": counters.queue,
        "team_mode": counters.team_mode,
        "placement": int(placement),
        "kills": int(counters.kills),
        "deaths": max(1, int(counters.deaths)) if placement > 1 else int(counters.deaths),
        "assists": int(counters.assists),
        "damage": int(counters.damage),
        "head_shots": int(counters.head_shots),
        "hits": int(counters.hits),
        "fires": int(counters.fires),
        "fight_time_seconds": int(fight),
        "collect_count": int(counters.collect_count),
        "heal_count": int(counters.heal_count),
        "kill_distance_dm": int(counters.kill_distance_dm),
        "move_distance_dm": int(counters.move_distance_dm),
        "rank_score_delta": int(delta),
    }


def _starting_alive(session):
    flow = getattr(session, "flow", None)
    if flow is not None and getattr(flow, "bots", 0):
        return int(flow.slots)
    fill = getattr(session, "solo_fill", None)
    if fill is not None and hasattr(fill, "alive_num"):
        return int(fill.alive_num)
    space = getattr(session, "space_module", None)
    if space is not None and getattr(space, "defaults", None):
        return int(space.defaults.get("aliveNum", 100))
    return int(os.environ.get("SPACE_ALIVE_NUM", "100"))


def apply_lobby_return(gate, addr, bf_key):
    """Mirror ``ros_server`` quit-match path (call from the gate when RO-071 hooks land)."""
    gate.__dict__.setdefault("_matches", {}).pop(addr, None)
    end = getattr(gate, "_end_match_session", None)
    if callable(end):
        end(addr)
    if getattr(gate, "_in_battle", None) is not None:
        gate._in_battle[addr] = False
    if getattr(gate, "_athlete_sent", None) is not None:
        gate._athlete_sent.pop(addr, None)
    if getattr(gate, "_hall_entered", None) is not None:
        gate._hall_entered.pop(addr, None)
    transition = getattr(gate, "_transition_to_athlete", None)
    if callable(transition):
        transition(addr, bytes(bf_key))


def _spectator_bytes(session) -> list:
    """Death camera. Solo has no teammate entity to follow, so the client gets the
    no-target spectate call and isObserver. A living bot that was actually created
    on the client is preferred when one exists."""
    bodies = []
    try:
        bodies.append(bf.update_property("BattleGroundAvatar", "isObserver", bytes([1])))
    except Exception:
        return bodies
    target = 0
    if os.environ.get("BOT_CLIENT_ENTITIES", "off") == "on":
        combatants = getattr(session, "combatants", None) or {}
        living = [
            b for b in combatants.values()
            if getattr(b, "is_bot", False) and getattr(b, "alive", False) and getattr(b, "entity_id", None)
        ]
        if living:
            target = int(living[0].entity_id)
    try:
        if target:
            bodies.append(bf.update_property("BattleGroundAvatar", "observeEntityID", bf.i32(target)))
        else:
            bodies.append(bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onNoTeammateToObserve", bf.i32(0)))
    except Exception:
        pass
    return bodies


class ResultsModule:
    """One match end sequence per session."""

    def __init__(self, session):
        self.session = session
        self.counters = MatchCounters()
        self.ended = False
        self._reported = False
        self._eliminated = 0
        self.space_id = getattr(session, "space_id", bf.SPACE_ID)

    @property
    def _alive_start(self):
        return _starting_alive(self.session)

    def _default_death_placement(self):
        remaining = max(0, self._alive_start - self._eliminated - 1)
        return remaining + 1

    def eliminate_player(self, *, placement=None, reason="death"):
        if self.ended or self.session.closed or getattr(self, "spectating", False):
            return
        from battle.loot.props import drop_combatant_loadout

        drop_combatant_loadout(self.session, getattr(self.session, "player", None))
        if placement is None:
            placement = self._default_death_placement()
        self.counters.deaths = max(self.counters.deaths, 1)
        self._eliminated += 1
        self.end_match(placement=int(placement), victory=False, reason=reason)

    def declare_victory(self, *, placement=1, kills=None):
        if kills is not None:
            self.counters.kills = int(kills)
        self.end_match(placement=int(placement), victory=True, reason="victory")

    def apply_zone_fatal(self, *, placement=None):
        """Zone poison killed the player (RO-064 calls this)."""
        self.eliminate_player(placement=placement, reason="zone")

    def end_match(self, *, placement, victory=False, reason="end"):
        if self.ended or self.session.closed or getattr(self, "spectating", False):
            return
        if not victory:
            try:
                from gameplay.team_state import note_eliminated

                remaining = note_eliminated(getattr(self.session, "team_key", None), _gid())
            except Exception:
                remaining = None
            if remaining is not None and remaining > 0:
                # Squad spectate: onBattleGroundDie opens that panel. No result and no lobby
                # return while registered teammates are still in the match. Solo has no team_key.
                self.spectating = True
                player = getattr(self.session, "player", None)
                if player is not None:
                    player.lifecycle = "SPECTATOR"
                for body in _spectator_bytes(self.session):
                    self.session.enqueue(body)
                self.session.enqueue(bf.die_call())
                self.session._log("      [BATTLE] team spectate remaining=%s reason=%s" % (remaining, reason))
                return
        self.ended = True
        self._reason = reason
        if not victory:
            try:
                from analytics.collector import collect
                collect("match.elimination", reason=str(reason)[:64])
            except Exception:
                pass
        flow = getattr(self.session, "flow", None)
        if flow is not None:
            flow.placement, flow.victory = int(placement), bool(victory)
            self.counters.kills = max(int(self.counters.kills), int(flow.kills))
            flow.enter("results", reason)

        gid = _gid()
        nick = _nickname()
        kills = self.counters.kills
        deaths = 0 if victory else 1

        player_row = {
            "gid": gid,
            "nickname": nick,
            "kill": kills,
            "die": deaths,
            "player_id": 1,
        }
        total = int(self._alive_start)

        bodies = []
        if not victory:
            player = getattr(self.session, "player", None)
            if player is not None:
                player.lifecycle = "SPECTATOR"
            bodies.extend(_spectator_bytes(self.session))
        if os.environ.get("RESULT_GAME_END", "off") == "on":       # not measured live yet
            game_end_args = encode_game_end(1, [player_row])
            bodies.append(bf.entity_method(self.space_id, "BattleGroundSpace", "gameEnd", game_end_args))
        if not victory and os.environ.get("RESULT_DIE_CALL", "off") == "on":
            # onBattleGroundDie opens the result panel in spectate mode (squads: "Your team still have
            # a chance!" + Spectate). A solo death needs only onBattleGroundResult (device 2026-11-27).
            bodies.append(bf.die_call())
        # UIBattlegroundsResult.delayShowResult closes the panel again (leave_self_ui, no showResult)
        # while the player is alive (not deadInGame) and the space isInFightStatus (gameStatus == FIGHT).
        # A winner is alive, so the space goes to END (4) first (client_frida payloads result_ui_keys /
        # fight_status, 2026-11-28; run 3: result entered, no panel).
        bodies.append(bf.update_property("BattleGroundSpace", "gameStatus", bf.i32(bf.GS_END), eid=self.space_id))
        # Client layout (LOBBY_FINDINGS index 267): INT32 gameType, INT8 teamSize, INT32 rank,
        # INT32 total, INT32 bannerID, PY_DICT {gid: row}, PY_DICT killerInfo. The old 7 fields
        # (map 700, mode, placement, kills, 0, {reason}, {}) left the panel on its placeholder text.
        from battle.results.report import match_exp

        exp = match_exp(_result_gid(), int(placement), total, kills, log=self.session._log)   # 21.07/21.08
        bodies.append(bf.result_call(int(placement), total, _result_gid(), nick, kills=kills, exp=exp))
        alive_left = 0 if victory else max(0, self._alive_start - self._eliminated - 1)
        if alive_left >= 0:
            bodies.append(
                bf.update_property("BattleGroundSpace", "aliveNum", bf.i32(alive_left), eid=self.space_id)
            )
        for chunk in bodies:
            self.session.enqueue(chunk)

        self._send_match_report(placement)
        self._teardown_plane()          # space and bots stay until the lobby return (session close)
        self.session.schedule(RESULTS_LOBBY_DELAY, self._return_to_lobby)
        self.session._log(
            "      [BATTLE] results end placement=%s victory=%s reason=%s alive_left=%s"
            % (placement, victory, reason, alive_left)
        )

    def _send_match_report(self, placement):
        if self._reported:
            return
        self._reported = True
        if getattr(self.session, "custom_room", False) or getattr(self.session, "grant_ranked", True) is False:
            self.session._log("      [BATTLE] results custom room: ranked record skipped")
            return
        report = build_match_report(self.counters, placement=placement)

        def done(profile):
            # Not linked / down / refused: keep the result in match_results.jsonl instead.
            if profile is None:
                self._save_local(placement)

        # RO-070: off the match loop when linked (bounded by the api_client timeouts), see report.py.
        from battle.results.report import post_match

        try:
            post_match(report, log=lambda m: self.session._log(m.replace("[BATTLE] ", "[BATTLE] results ", 1)),
                       on_result=done)
        except Exception as e:
            self.session._log(f"      [BATTLE] results record_match failed: {e!r}")
            self.session._log(traceback.format_exc())

    def _save_local(self, placement):
        """Not linked to RoS_Server: keep the result in match_results.jsonl (the only other writer)."""
        import time
        import types

        import battle.results.store as match_results

        flow = getattr(self.session, "flow", None)
        survived = flow.survival_seconds() if flow is not None else 0.0
        shim = types.SimpleNamespace(
            map_id=int(os.environ.get("BATTLE_MAP", "700")), kills=int(self.counters.kills), collected=0,
            death_cause=getattr(self, "_reason", "end"), t_start=time.time() - survived)
        total = flow.slots if flow is not None else self._alive_start
        match_results.save(shim, _gid(), _nickname(), int(placement), int(total),
                           won=bool(flow.victory) if flow is not None else int(placement) == 1,
                           log=self.session._log)

    def record_quit(self):
        """Quit Game: record the result (placement = players still alive) without the result screens;
        the gate already sends the player back to the lobby."""
        if self.ended or self.session.closed:
            return
        self.ended = True
        placement = self._default_death_placement()
        self._reason = "quit"
        flow = getattr(self.session, "flow", None)
        if flow is not None:
            flow.placement, flow.victory = placement, False
            flow.enter("results", "quit")
            flow.enter("lobby", "quit")
        self._send_match_report(placement)
        self.session._log("      [BATTLE] results quit placement=%s" % placement)

    def _teardown_plane(self):
        plane = getattr(self.session, "plane_module", None)
        if plane is not None and hasattr(plane, "remove"):
            try:
                plane.remove()
            except Exception as e:
                self.session._log(f"      [BATTLE] results plane remove failed: {e!r}")

    def _return_to_lobby(self):
        if self.session.closed:
            return
        flow = getattr(self.session, "flow", None)
        if flow is not None:
            flow.enter("lobby", "results")
        cb = getattr(self.session, "return_to_lobby", None)
        if callable(cb):
            try:
                cb()
            except Exception as e:
                self.session._log(f"      [BATTLE] results return_to_lobby callback failed: {e!r}")
        gate = getattr(self.session, "gate", None)
        bf_key = getattr(self.session, "bf_key", None)
        if gate is not None:
            fresh = getattr(gate, "_last_bf", {}).get(self.session.addr)
            if fresh is not None:
                bf_key = bytes(fresh)
        if gate is not None and bf_key is not None:
            try:
                apply_lobby_return(gate, self.session.addr, bf_key)
            except Exception as e:
                self.session._log(f"      [BATTLE] results apply_lobby_return failed: {e!r}")
        else:
            self.session._log(
                "      [BATTLE] results lobby return pending (set session.gate + bf_key or return_to_lobby)"
            )
        self.session.close()


def _inbound_handler(session, mod):
    def _handle(msgid, payload):
        if mod.ended:
            return b""
        req = bf.decode_request(msgid, payload)
        if req is None:
            return None
        _eid, entity, name, _args = req
        if entity == "BattleGroundAvatar" and name in (
            "suicideFromClient",
            "requestLeaveSpaceBeforeWin",
        ):
            mod.eliminate_player(reason=name)
            return b""
        return None

    return _handle


LEAVE_REQUESTS = ("suicideFromClient", "requestLeaveSpaceBeforeWin")


def _is_leave_request(msgid, payload):
    """Only the BattleGroundAvatar requests that end the match; any other request is left to
    the modules that own it (the old 0x80-0xBF catch-all hid Jump and every later request)."""
    req = bf.decode_request(msgid, payload)
    return req is not None and req[1] == "BattleGroundAvatar" and req[2] in LEAVE_REQUESTS


def register(session):
    """MatchSession entry point."""
    mod = ResultsModule(session)
    session.results_module = mod
    session.on_inbound(_is_leave_request, _inbound_handler(session, mod))
    session._log("      [BATTLE] results module registered")
    return mod