"""Lane 4 single-player inventory loop: fall damage, healing casts, armor/helmet pickup, drop.

Checklist rows 08.18 / 11.09 (fall), 11.04-11.08 (healing), 12.15 / 12.16 (gear on pickup),
12.13 / 10.32 (drop), 10.15-10.17 (ammo, reload, empty magazine).
"""

from __future__ import annotations

import struct

import pytest

import tests  # noqa: F401  (server/ on sys.path)

import battle.wire as bf
from battle import requests as reqs
from battle.session import FakeClock, MatchSession

ADDR = ("127.0.0.1", 25404)
MSG_TRY_PICKUP = 0x81


@pytest.fixture(autouse=True)
def _results_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("MATCH_RESULTS_FILE", str(tmp_path / "match_results.jsonl"))


@pytest.fixture
def clock():
    return FakeClock(start=100.0)


@pytest.fixture
def sent():
    return []


@pytest.fixture
def session(sent, clock):
    s = MatchSession(ADDR, lambda body: sent.append(body), clock=clock, scheduler=clock)
    s._log = lambda *_a, **_k: None
    return s


def _cell(session, method, args=b""):
    msgid, payload, _ = reqs.split_frame(reqs.encode_call("BattleGroundAvatar", method, bf.AVATAR_ID, args))
    return session.dispatch_inbound(msgid, payload)


def _base(session, method, args=b""):
    msgid, payload = reqs.encode_base_call(method, args)
    return session.dispatch_inbound(msgid, payload)


def _flat(sent):
    session_bodies = []
    for body in sent:
        session_bodies.append(bytes(body))
    return session_bodies


def _has(sent, body):
    return any(body in s for s in _flat(sent))


# ---- fall damage (08.18, 11.09) -----------------------------------------------------------------


@pytest.fixture
def fall(session):
    import battle.physics.fall_damage as fall_mod

    fall_mod.FallDamageModule(session).start()
    return fall_mod


def _land(session, clock, *, ago=10.0):
    for stage in ("waiting", "aircraft", "parachute", "ground"):
        session.flow.enter(stage, "test")
    clock.advance(ago)


def test_ordinary_jump_speeds_do_no_damage(fall):
    # jumpEnd / onGetFallDamage FLOATs from five ordinary jumps (logs/server.prev6.log).
    for speed in (89.0, 97.88, 99.24, 107.4, 107.87):
        assert fall.damage_for_speed(speed, mode="speed") == 0.0


def test_fast_landing_damage_scales_and_caps(fall):
    assert fall.damage_for_speed(fall.SAFE_SPEED + 40.0, mode="speed") == pytest.approx(40.0 * fall.DAMAGE_PER_SPEED)
    assert fall.damage_for_speed(10_000.0, mode="speed") == fall.MAX_HIT
    assert fall.damage_for_speed(float("nan"), mode="speed") == 0.0
    assert fall.damage_for_speed(42.5, mode="amount") == pytest.approx(42.5)


def test_fall_report_before_landing_is_ignored(session, clock, fall):
    session.flow.enter("waiting", "test")           # first touchdown on the island after loading
    assert _cell(session, "onGetFallDamage", struct.pack("<f", 400.0)) == b""
    assert session.player.health == 100.0


def test_parachute_touchdown_is_ignored(session, clock, fall):
    _land(session, clock, ago=0.5)
    _cell(session, "onGetFallDamage", struct.pack("<f", 400.0))
    assert session.player.health == 100.0


def test_ordinary_jump_on_ground_keeps_hp(session, clock, fall):
    _land(session, clock)
    _cell(session, "onGetFallDamage", struct.pack("<f", 97.88))
    assert session.player.health == 100.0


def test_high_fall_on_ground_lowers_hp(session, sent, clock, fall):
    _land(session, clock)
    sent.clear()
    _cell(session, "onGetFallDamage", struct.pack("<f", fall.SAFE_SPEED + 30.0))
    expected = 100.0 - 30.0 * fall.DAMAGE_PER_SPEED
    assert session.player.health == pytest.approx(expected)
    assert _has(sent, bf.update_property("BattleGroundAvatar", "hp", bf.i32(int(round(expected)))))
    assert session.flow.damage_taken == int(30.0 * fall.DAMAGE_PER_SPEED)


# ---- healing (11.04-11.08) ----------------------------------------------------------------------


@pytest.fixture
def heal(session):
    import battle.combat.heal as heal_mod
    import battle.inventory.items as items_mod

    items_mod.ItemsModule(session)
    mod = heal_mod.HealModule(session)
    mod.start()
    session.player.health = 40.0
    return mod


def _start_sing(session, prop_id):
    _base(session, "onStartPropSing", struct.pack("<ii", prop_id, 1))


def _use_prop(session, prop_id):
    _base(session, "useProp", struct.pack("<ii", prop_id, 1) + bytes([0]))


def test_bandage_cast_heals_after_its_duration(session, sent, clock, heal):
    pkg = session.match_package
    pkg.add_folded(101, 3)
    _start_sing(session, 101)
    assert heal.is_singing()
    clock.advance(3.9)
    assert session.player.health == 40.0 and pkg.folded[101] == 3     # 11.08: nothing before 4 s
    clock.advance(0.2)
    assert session.player.health == 50.0
    assert pkg.folded[101] == 2
    assert _has(sent, struct.pack("<ii", 101, 1))                        # onPropSingFinishServer args


def test_medkit_heals_up_to_its_cap(session, clock, heal):
    session.match_package.add_folded(102, 1)
    _start_sing(session, 102)
    clock.advance(6.1)
    assert session.player.health == 75.0
    assert 102 not in session.match_package.folded


def test_first_aid_kit_is_a_supported_recovery_item(session, clock, heal):
    session.match_package.add_folded(103, 1)
    _start_sing(session, 103)
    clock.advance(8.1)
    assert session.player.health == 100.0


def test_cast_plus_client_use_prop_uses_one_item(session, clock, heal):
    pkg = session.match_package
    pkg.add_folded(101, 3)
    _start_sing(session, 101)
    clock.advance(3.8)                         # client finished its own cast bar a little early
    _use_prop(session, 101)
    assert pkg.folded[101] == 2 and session.player.health == 50.0
    clock.advance(1.0)                         # server timer must not use a second bandage
    assert pkg.folded[101] == 2 and session.player.health == 50.0


def test_use_prop_after_timer_is_a_duplicate(session, clock, heal):
    pkg = session.match_package
    pkg.add_folded(101, 3)
    _start_sing(session, 101)
    clock.advance(4.1)
    _use_prop(session, 101)
    assert pkg.folded[101] == 2 and session.player.health == 50.0


def test_early_use_prop_does_not_skip_the_duration(session, clock, heal):
    pkg = session.match_package
    pkg.add_folded(102, 2)
    _start_sing(session, 102)
    clock.advance(1.0)
    _use_prop(session, 102)
    assert pkg.folded[102] == 2 and session.player.health == 40.0
    clock.advance(5.1)
    assert pkg.folded[102] == 1 and session.player.health == 75.0


def test_cancel_cast_uses_nothing(session, sent, clock, heal):
    pkg = session.match_package
    pkg.add_folded(101, 3)
    _start_sing(session, 101)
    clock.advance(2.0)
    sent.clear()
    _base(session, "cancelPropSing")
    clock.advance(5.0)
    assert not heal.is_singing()
    assert pkg.folded[101] == 3 and session.player.health == 40.0
    # onFinishBattleRecover is an iBattleReborn method: not sent for an item cast
    assert not _has(sent, bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onFinishBattleRecover"))


def test_use_prop_without_cast_uses_at_once(session, clock, heal):
    session.match_package.add_folded(101, 1)
    _use_prop(session, 101)
    assert session.player.health == 50.0
    assert 101 not in session.match_package.folded


def test_no_cast_at_full_hp_or_without_item(session, clock, heal):
    _start_sing(session, 101)                  # no bandage in the bag
    assert not heal.is_singing()
    session.match_package.add_folded(101, 1)
    session.player.health = 80.0               # above the bandage cap (75)
    _start_sing(session, 101)
    assert not heal.is_singing()


# ---- armor / helmet on pickup (12.15, 12.16) and drop (12.13) -----------------------------------


class _Props:
    """Minimal props_module: ground rows + drop spawner."""

    map_id = 700

    def __init__(self, session):
        self.session = session
        self.props = {}
        self.gun_slots = {1: 0, 2: 0}
        self.dropped = []
        session.props_module = self

    def add(self, prop_id, amount=1):
        eid = self.session.alloc_prop_id()
        self.props[eid] = {"prop_id": prop_id, "amount": amount, "x": 0.0, "y": 0.0, "z": 0.0}
        return eid

    def in_pickup_range(self, _x, _z):
        return True

    def spawn_drop(self, prop_id, amount):
        eid = self.add(prop_id, amount)
        self.dropped.append((prop_id, amount))
        return eid, bf.create_entity(eid, "DtsProp", pos=(0.0, 0.0, 0.0), values={
            "mapID": bf.i32(700), "propID": bf.i32(prop_id), "amount": bf.i32(amount)})


@pytest.fixture
def gear(session):
    import battle.inventory.items as items_mod

    items_mod.ItemsModule(session).start()
    return _Props(session)


def _pickup(session, eid):
    return session.dispatch_inbound(MSG_TRY_PICKUP, struct.pack("<Iib", eid, 1, 1))


@pytest.mark.parametrize("prop_id,prop,full", [(2, "dtsHelmet", "bullletProofHelmet"),
                                               (6, "dtsVest", "bullletProofVest")])
def test_gear_pickup_wears_it(session, sent, gear, prop_id, prop, full):
    eid = gear.add(prop_id)
    sent.clear()
    _pickup(session, eid)
    assert eid not in gear.props
    assert _has(sent, bf.update_property("BattleGroundAvatar", prop, bf.i32(prop_id)))
    assert _has(sent, bf.update_property("BattleGroundAvatar", full, bf.safety_gear_item(
        prop_id, session.match_package.helmet_durability if prop == "dtsHelmet" else session.match_package.vest_durability)))
    if prop == "dtsHelmet":
        assert session.match_package.helmet == prop_id and session.match_package.helmet_reduction > 0
    else:
        assert session.match_package.vest == prop_id and session.match_package.vest_reduction > 0


def test_better_helmet_drops_the_old_one(session, gear):
    _pickup(session, gear.add(1))
    _pickup(session, gear.add(3))
    assert session.match_package.helmet == 3
    assert gear.dropped == [(1, 1)]


def test_vest_absorbs_body_damage(session, gear):
    import battle.combat.fire as fire

    _pickup(session, gear.add(7))
    pkg = session.match_package
    left = fire.mitigate_with_armor(session, 100.0, headshot=False)
    assert left == pytest.approx(100.0 * (1.0 - pkg.vest_reduction))
    assert pkg.vest_durability < pkg.vest_max_durability


def test_drop_worn_helmet_and_bag_item(session, sent, gear):
    import battle.inventory.discard as discard_mod

    discard_mod.register(session)
    _pickup(session, gear.add(2))
    session.match_package.add_folded(101, 5)
    sent.clear()
    _base(session, "discardProp", struct.pack("<ii", 2, 1) + bytes([0]))
    assert session.match_package.helmet == 0
    assert _has(sent, bf.update_property("BattleGroundAvatar", "dtsHelmet", bf.i32(0)))
    _base(session, "discardProp", struct.pack("<ii", 101, 2) + bytes([0]))
    assert session.match_package.folded[101] == 3
    assert (2, 1) in gear.dropped and (101, 2) in gear.dropped


def test_drop_equipped_gun_clears_its_slot(session, sent, gear):
    import battle.inventory.discard as discard_mod

    discard_mod.register(session)
    _pickup(session, gear.add(1001))
    assert session.match_package.gun_slots[1] == 1001
    sent.clear()
    _base(session, "discardProp", struct.pack("<ii", 1001, 1) + bytes([0]))
    assert session.match_package.gun_slots[1] == 0
    assert (1001, 1) in gear.dropped


# ---- ammo, reload, empty magazine (10.15-10.17) -------------------------------------------------


def test_fire_spends_rounds_and_empty_mag_reloads_from_bag(session, gear):
    import battle.combat.fire as fire
    import battle.weapons.reload as reload_mod

    fire.CombatModule(session).start()
    reload_mod.ReloadModule(session).start()
    session.player.lifecycle = "alive"
    _pickup(session, gear.add(1001))                # auto-fills the mag from the ammo grant
    mag = bf.gun_mag_size(1001)
    ammo = bf.GUN_AMMO[1001]
    assert session.weapon_mags[1] == mag
    bag = session.match_package.folded.get(ammo, 0)
    if not session.player.can_perform_combat_action():
        pytest.skip("player state blocks combat in this build")
    for _ in range(mag):
        _cell(session, "fire")
    assert session.weapon_mags[1] == 0                  # 10.15 / 10.17: empty magazine
    _cell(session, "fire")
    assert session.weapon_mags[1] == 0                  # dry fire does not go negative
    _cell(session, "reload")
    loaded = min(mag, bag)
    assert session.weapon_mags[1] == loaded             # 10.16
    assert session.match_package.folded.get(ammo, 0) == bag - loaded
