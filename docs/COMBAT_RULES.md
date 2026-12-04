# Combat Rules (Gateway Solo)

**Status:** PARTIAL — server logic present; client visual bot damage **not VERIFIED**.  
**Damage values:** proposed via `COMBAT_BULLET_DAMAGE` (default 28), `COMBAT_HEADSHOT_MULT` (default 2.0).

## Inbound (Avatar)

| Method | Effect |
|--------|--------|
| `fire` / `shootNotHit` | Consume 1 magazine round if loaded |
| `shootHit` / `chargeShootHit` | Consume round + parse target eid / hit part → damage bot if known |

Args layout for `shootHit` (from `.def`): `SHOOT_WEAPON_INFO`(16) + `VECTOR3`(12) + `ENTITY_ID` + `HIT_PART` + …

## Authority

- Damage is **server-computed**, not client-supplied.
- Armor: `MatchPackage` helmet/vest reduction (items module); headshots prefer helmet.
- Eliminated players cannot fire (`can_perform_combat_action`).
- Bot death: `aliveNum--`, kill counters, Solo victory when no bots remain and human alive.
- Human HP≤0 → `notify_fatal_if_dead`.

## Gaps

- Robot create / AoI accept still blocks live shootHit targets when `BOT_CLIENT_ENTITIES=off`.
- Robot `damage` / `die` / kill-tip S2C formats not live-proven — omitted rather than invented.
- Mag empty still allows client muzzle FX until further research.

See [GAMEPLAY_AUDIT.md](GAMEPLAY_AUDIT.md).
