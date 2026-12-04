# File migration

No files were moved or deleted in this pass. The phone match already uses `features.py`. Moving packages would break `register()` imports and the hot path that the Note10+ is playing.

| Path | Action | Reason |
|---|---|---|
| `server/battle/features.py` | KEEP | The module list |
| `server/battle/session.py`, `flow.py` | KEEP | One session, one stage list |
| `server/battle/player/` | KEEP | Stance, jump, camera |
| `server/battle/aircraft/` | KEEP | Plane and parachute |
| `server/battle/loot/props.py` | UPDATE | Spawns are gateway-authored. Do not replace with invented coordinates. |
| `server/battle/inventory/`, `weapons/` | KEEP | Bag, equip, reload |
| `server/battle/combat/`, `physics/` | KEEP | Shots, heal, fall damage |
| `server/battle/bots/` | UPDATE | Server-side AI stays. Client Robot create stays off until the stream crash is fixed. |
| `server/battle/zone/` | KEEP | Circle data from the map 700 table already in code |
| `server/battle/results/` | KEEP | One settlement path |
| `server/battle/vehicles/` | BLOCKED | Do not default `WORLD_VEHICLES=on` |
| `server/battle/wire/codec.py` | KEEP | Encoding |
| `server/battle/wire/match.py` | KEEP | Legacy Match. Do not add new phone behavior here. |
| `server/battle/matchmaking/room.py` | KEEP | Other clients in a room |
| `server/battle/core`, `movement`, `lifecycle`, `synchronization` | KEEP | Re-exports only |
| `server/battle/spectator/` | BLOCKED | Stub. Death observe is inside `results/end_match.py`. |
| `server/battle/simulation/` | KEEP | Offline name map only |
| `server/battle/diagnostics/` | KEEP | Not on the hot path unless a tool calls them |
| `solo_engine/` | KEEP | Tests and tools. Not the phone match. |
| `resources/extract/map700_loot.json` | KEEP | Marked gateway-authored. Not an original spawn table. |

Remove a file only after the session tests and one phone Solo match still pass without it.
