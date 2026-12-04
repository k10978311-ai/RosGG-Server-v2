# Default Solo rules

Live switches are in `bigworld_gateway/config.cmd`. Values below are what that file sets when the variable is empty.

| Rule | Normal value | Notes |
|---|---|---|
| Map | 700 | `BATTLE_MAP` / space.json |
| Humans | 1 | `SOLO_HUMAN_COUNT` |
| Bots | 9 | `data/solo_fill.json` and `SOLO_BOT_COUNT`. Builtin fallback in code is 59; the file and config keep Stage C at 9. |
| Alive count | 10 | Shown as "10 LEFT" |
| Warmup | 30 s | Gateway clock. The client countdown can read higher. |
| Flight | 85 s, speed 500 | Jump window 10–90% |
| Auto release from plane | off | `FLIGHT_AUTO_RELEASE` |
| Character | Account hero, 10002 male or 10006 female | `hero_rules.normalize_hero`. 20001/20002 are zombies and are not used. |
| Island HP | 99 / 100 | 100 draws the bar at 35% white. 99 is the full bar, not extra health. |
| Camera | First `switchOperateMode` is stored. A later mode change on the ground moves the camera. | Repeating the same mode does not pull the camera. |
| Gun ammo grant | 90 reserve on gun pickup, one magazine filled | `GUN_AMMO_GRANT`. Not unlimited. Ammo piles also spawn in the landing kit. |
| Dev loot | on | `BATTLE_DEV_LOOT`. Gateway-authored. Original map 700 spawn table is not in the extract. |
| Bot models on the client | off | `BOT_CLIENT_ENTITIES`. On caused a native crash (invalid sequence size). |
| Vehicles | off | `WORLD_VEHICLES`. LandCar `tpsVehicleID` 1 froze the client. |
| Outfit in match | on | Body and wear lists. Weapon and vehicle skin lists stay empty because those arrays aborted `enterWorld`. |
| Ranked rewards | on | `EnableEntertainScore` is off so Exit does not open an empty panel. |

Normal gameplay does not grant unlimited ammo, force a win, or skip the plane. The landing loot pile and the 90-round reserve are gateway stand-ins until an original loot table exists.
