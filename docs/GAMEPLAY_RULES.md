# ROS Solo Battle Royale — Gameplay Rules (Gateway)

**Status:** Restoration specification + gateway conventions.  
**Not** verified original NetEase server docs. Constants marked *proposed* until Frida/client data confirms them.

Primary mode for this restore wave: **Solo**, **1 human + 9 AI bots** (Stage C).

---

## 1. Match lifecycle (required order)

```
Lobby → Solo START → MatchSession → Map load → Prep island (waiting)
  → Countdown (warmup) → Aircraft (boarding/flight) → Jump
  → Free fall → Parachute → Landing (ground)
  → Loot / combat / zone → Final circle
  → Victory | Elimination → Results → Lobby
```

- Global stage: `battle/flow.py` `MatchFlow` (`waiting` → `aircraft` → `parachute` → `ground` → `results` → `lobby`).
- Stages only move **forward**.
- Separate **player** lifecycle (`player_entity.LIFECYCLE_*`) from match stage.

---

## 2. Fill / bots

| Field | Stage C default | Notes |
|-------|-----------------|--------|
| Humans | 1 | Private session today |
| Bots | 9 | `solo_fill.json` / `SOLO_BOT_COUNT` |
| Warmup | ~30s | Proposed; not original PREPARE_TIME |
| aliveNum | humans+bots | HUD convention |

Bots must eventually be **real combatants** (navigate, loot, fight, take zone damage).  
Until `BOT_CLIENT_ENTITIES` create form is accepted, bots may be server-side only (PARTIAL).

---

## 3. Drop rules

- Board plane; jump via `requestGetOffPlane` inside jump window.
- `fallPhase` height ladder: 2→3→4→5 (see `jump.py`).
- Canopy open: client parachute button preferred.
- Landing: client position; server sets `fallPhase` 0, `hasLanded`, `pose` STAND.

---

## 4. Loot / inventory

- Battle inventory is **match-temporary**; reset every match.
- Depot / appearance lists are permanent (hall).
- Guns grant backpack ammo; reload fills mag (client).
- Pickup range must cover spawn radius; reject cosmetics in ITEMS (`package_item_ok`).

---

## 5. Combat / health (target)

- Same damage rules for human and bots.
- Armor / helmet reduce damage when equipped.
- Solo: **no** squad revive.
- Elimination once; placement from remaining alive count.
- HP≤0 from heal sync, zone poison, or `onGetFallDamage` must call `results.notify_fatal_if_dead` / `eliminate_player` (idempotent).
- Weapon fire / hit detection still **MISSING** on MatchSession path (P0).

---

## 6. Safe zone (target)

Server owns:

- Phase list, wait / shrink timers  
- Blue / white circles  
- DPS outside zone (increasing by phase)  
- Minimap sync  

Bots obey the same zone damage and should move toward the playable area (AI TBD).

*Timing/radius/DPS: use `zone` module / `battle/data` — document as proposed until verified.*

---

## 7. Vehicles / supply (P1)

- LandCar enter/drive/exit when `WORLD_VEHICLES=on`.
- Airdrop when `WORLD_AIRDROP=on` (opt-in).
- Distinct from lobby Supply store.

---

## 8. Results

- Last alive eligible participant wins Solo.
- Persist kills, damage, survival time, rewards **once**.
- Tear down entities, timers, battle inventory; return to Athlete lobby.

---

## 9. Performance

- Prefer AoI / batched updates; avoid shipping all bots every tick.
- `MOBILE_PERF=on`: fewer ground props; bots without client meshes until safe.
- `MATCH_FPS_MODE=on`: enable client high-FPS match toggle.

---

## Acceptance (device)

A human on the original APK must complete the 18-step list in the restoration brief (START through rematch), including **both** win and loss, against Stage C bots, without fake “success” RPCs.
