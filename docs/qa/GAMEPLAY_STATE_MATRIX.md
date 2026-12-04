# Gameplay state matrix

Proposed names are not wire ids. The server does not send `WORLD_LOADING` or `AIRCRAFT_BOARDING`.

## Wire match (`battle.flow.MatchFlow`)

Order is fixed. `enter` returns false for the current or an earlier stage. A timeout records the stage and calls the normal completion hook. The aircraft timeout calls `jump._force_drop_if_needed` and leaves the stage at `aircraft`.

| Proposed name | Server stage | Client signals used by this code | This run |
|---------------|--------------|----------------------------------|----------|
| WORLD_LOADING | Before `waiting` | Map entities are created by battle modules, not by `MatchFlow` | Not observed |
| PREPARATION | `waiting` | Countdown / warmup timeline phase `warmup` | Unit test only |
| AIRCRAFT_BOARDING | `aircraft` starts | Timeline phase `boarding` | Unit test only |
| AIRCRAFT_FLIGHT | Still `aircraft` | Plane position updates live in `battle/aircraft` and `battle/wire` | Not observed |
| FREE_FALL | `parachute` begins when the player leaves the plane (`jumped_at`) | `fallPhase` on the avatar | Not observed |
| PARACHUTE | Still `parachute` until landing | `FALL_CAN_OPEN` / `FALL_OPENED` in `battle/wire/match.py` | Not observed |
| GROUNDED | `ground` (`landed_at`) | `fallPhase` 0, `gameStatus` fight | Not observed |
| ACTIVE_BATTLE | `ground` | Loot, combat, zone modules | Not observed |
| MATCH_FINISHED | `results`, then `lobby` | Result call, then leave-space | Not observed |

## Legacy `Match` stages

`battle/wire/match.py` also tracks `ground -> spawned -> plane -> falling -> parachute -> landed`. Height checks there change `fallPhase`. Those transitions were not driven by a client in this run. Byte samples of `die_call` and `result_call` were checked in the earlier architecture pass and were not repeated as a client match.

## solo_engine phases

`SoloEngine` uses its own `MatchPhase` enum (`LOADING`, `PREPARATION`, and later combat phases). After `mark_loaded` and one second of ticks the smoke match was still `PREPARATION` because warmup is 30 seconds. That simulator is not the Android protocol.
