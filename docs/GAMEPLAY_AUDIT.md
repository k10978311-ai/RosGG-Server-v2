# ROS Gameplay Restoration Audit

**Date:** 2026-12-01 (updated after specialist wave)  
**Scope:** Solo BR · `com.netease.chiji.dev` · `bigworld_gateway`  
**Stage C default:** 1 human + **9** bots (`SOLO_BOT_COUNT=9`, `SPACE_ALIVE_NUM=10`)  

Statuses: `NOT_CHECKED` | `MISSING` | `BROKEN` | `PARTIAL` | `IMPLEMENTED` | `VERIFIED` | `BLOCKED`

Related: [GAMEPLAY_RULES.md](GAMEPLAY_RULES.md), [SERVER_GAMEPLAY_ROADMAP.md](SERVER_GAMEPLAY_ROADMAP.md), [RESTORATION_CHECKLIST.md](RESTORATION_CHECKLIST.md)

---

## Specialist wave (merged)

| Agent | Report |
|-------|--------|
| [Protocol sync audit](5bd8df7f-6518-49ad-bcad-25b752ea7df9) | Entity AoI + position + equip/reload **IMPLEMENTED**; **fire/combat MISSING**; reconnect **BROKEN** |
| [World aircraft loot audit](2d7501a5-6003-48ac-a574-ddc86b180c51) | Island→plane→jump→land **strong**; airdrop **BLOCKED** on module path; vehicles **PARTIAL** |
| [Player combat inventory audit](552105a5-c7ca-4d4c-9723-3b1f8bc7bd4e) | Loot/equip/reload/heal/zone **IMPLEMENTED**; PvP hit/damage/armor absorb **MISSING** |
| [Bot AI and match rules audit](2bc24355-7a14-44c1-99b6-596416f98d6b) | Zone/results **strong**; bots **counter-only**; Stage C config aligned to 9 |

---

## Scoreboard (provisional)

| Bucket | Approx | Notes |
|--------|--------|-------|
| VERIFIED / strong IMPLEMENTED | ~12–15 / 47 | Drop path, zone poison, doors, pickup modules |
| PARTIAL | ~15 | Vehicles, parachute UX, results without PvP |
| MISSING / BLOCKED | ~15+ | Combat fire, bot AI, visible Robots, airdrop tick, reconnect |

**Do not treat pytest as VERIFIED.**

---

## Lifecycle

| Stage | Status | Notes |
|-------|--------|-------|
| Lobby → Solo START | PARTIAL | Private MatchSession |
| Matchmaking / bots | PARTIAL | Fill 1+9; bots HUD-only (`BOT_CLIENT_ENTITIES=off`) |
| Map load / prep island / countdown | IMPLEMENTED | space + timeline warmup |
| Aircraft board / flight | IMPLEMENTED | plane module |
| Jump / freefall / parachute | PARTIAL–IMPLEMENTED | Canopy needs client button |
| Landing | IMPLEMENTED | pose STAND on `_land_at` |
| Loot / equip / reload | PARTIAL–IMPLEMENTED | Device rematch needed after range/ammo fixes |
| Combat (fire/hit) | **PARTIAL** (2026-12-01) | `combat.py`: mag consume + bot HP/kills/victory; Robot S2C damage/die still unverified; hits need bot entity ids (`BOT_CLIENT_ENTITIES`) |
| Fall damage HP | **IMPLEMENTED** (2026-12-01) | `fall_damage.py` + `notify_fatal_if_dead` |
| Safe zone | IMPLEMENTED | shrink + poison; device polish |
| Bot AI | **MISSING** / **BLOCKED** | No nav/loot/fight; Robot create unverified |
| Vehicles | PARTIAL | WORLD_VEHICLES=on; drive via legacy Match |
| Airdrop | **BLOCKED** | No MatchSession tick when plane_module set |
| Results / lobby | PARTIAL | Zone/quit/win; HP fatal now routed to results |
| Reconnect mid-match | **BROKEN** | re-login abandons match |

---

## P0 backlog (ordered)

1. Device **aircraft→landing** regression (Stage A/C)  
2. Live **fire → shootHit** against bot eids (needs accepted Robot create or alternate targeting)  
3. Verified Robot `damage`/`die` / `dtsKillTip` S2C (research only — do not invent)  
4. Bot AI loop (nav / loot / fight) once entities stick  
5. Airdrop Session hook (or document out of Stage C)  
6. Reconnect / abandon policy  

---

## Follow-ups applied this merge

- Stage C **9 bots** already in `config.cmd` / `solo_fill.json` / `DEFAULT_BOT_COUNT`  
- `results.notify_fatal_if_dead` + heal / zone HP≤0 bridge  
- `battle/modules/fall_damage.py` handles `onGetFallDamage`  
- `battle/modules/combat.py` — fire/hit, mag, armor helper, bot eliminate → `aliveNum` + Solo victory  

Restart gateway before device QA.
