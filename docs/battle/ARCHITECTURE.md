# Battle architecture

The Android match is the wire session in `server/battle/`. `MatchSession` loads the modules listed in `features.py`. `solo_engine/` is an offline simulator and is not imported by the phone match.

## Canonical path

```
lobby START
  -> protocol/athlete/handlers/requests.py _enter_battle
  -> lobby/runtime.py avatar_create_messages (BattleGroundAvatar)
  -> battle/session.py MatchSession + features.FEATURES
  -> battle/flow.py stages
  -> aircraft, loot, combat, zone, results
```

`battle/wire/codec.py` encodes the client packets. `battle/wire/match.py` is the older `Match` object. The phone session uses the feature modules. Codec helpers (`forced_position`, property updates, weapon tables) stay in `wire`.

## Packages

| Package | Role | Class |
|---|---|---|
| `features.py`, `session.py`, `flow.py`, `timeline.py` | Session, stage order, phase clock | KEEP |
| `player/runtime.py`, `player_entity.py`, `position_sync.py` | Own player, stance, camera, position reports | KEEP |
| `aircraft/plane.py`, `aircraft/jump.py` | Plane entity, jump, fall phases, landing | KEEP |
| `world/space.py`, `world/doors.py` | Space entity, doors | KEEP |
| `loot/props.py`, `inventory/`, `weapons/reload.py` | World props, bag, equip, reload | UPDATE loot source |
| `combat/fire.py`, `combat/heal.py`, `physics/fall_damage.py` | Shots, heals, fall damage | KEEP |
| `bots/fill.py`, `bots/controller.py`, `bots/behavior.py` | Solo fill and server-side bots | UPDATE client create |
| `zone/safe_zone.py` | Circle stages and zone damage | KEEP |
| `results/end_match.py`, `results/report.py`, `results/store.py` | Elimination, rewards, saved result | KEEP |
| `vehicles/world_vehicles.py`, `world/service.py` | LandCar | BLOCKED on device |
| `matchmaking/room.py` | Other-player creates for a shared room | KEEP |
| `wire/codec.py` | Packet encoding | KEEP |
| `wire/match.py` | Legacy Match | KEEP as codec/fallback, do not drive the phone |
| `core/`, `movement/`, `lifecycle/`, `synchronization/` | Re-exports | KEEP as aliases |
| `spectator/__init__.py` | Empty stub | BLOCKED |
| `simulation/` | Maps solo_engine phases to wire stages | KEEP out of the phone path |
| `diagnostics/` | Validators and tick profiler | KEEP |
| `solo_engine/` | Offline simulator | KEEP out of the phone path |

## Rules

- Do not add a second player controller, inventory, or match clock.
- Do not import `solo_engine` from the wire match.
- Do not delete `wire/match.py` until nothing in the gateway imports `battle.wire.Match`.
- Empty folders (`spectator`) are not a migration target until a device trace names the client methods.
