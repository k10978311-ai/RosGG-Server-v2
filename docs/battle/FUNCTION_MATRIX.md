# Function matrix

Status words:

- **Phone** — seen on the Note10+ (`com.netease.chiji.dev`) on 2026-12-02.
- **Coded** — server path and unit tests exist. Not played in this session.
- **Blocked** — a device run showed a crash or the original data is missing.

| Function | Status | Evidence |
|---|---|---|
| Solo matchmaking | Phone | `createHallTeam mode=4`, `matchBattleGround`, map 700 |
| Player entity | Phone | BattleGroundAvatar, character 10002 |
| Character visible | Phone | Third person, white hair, black coat, prep island |
| Camera follow | Phone | Behind the player on the island. Plane camera after boarding. First camera report stored, not applied. |
| Movement and rotation | Coded | Position msg 2 updates xyz and yaw. A walk was not captured before the plane left. |
| Jump, crouch, prone, sprint | Coded | `player/runtime.py` echoes pose, jump, and run. Buttons are on the HUD. |
| Collision and gravity | Phone | Player stands on island ground. Fall stops on terrain. |
| Aircraft boarding and flight | Phone | Plane 20002, try 1, 9 onboard, parachute choice |
| Freefall and parachute | Phone | Earlier match the same day: 162 km/h, terrain, fallPhase 3, 4, 5 |
| Landing | Phone | Earlier match: ground HUD, land near the drop xz |
| Real map loot | Blocked | No original map 700 spawn table in the extract |
| Nearby and pickup | Phone | Generated landing pile. Guns 1001 and 1002 picked up. Grenade 1401 picked up. |
| Backpack, stacking, ammo | Phone | HUD showed 30/120 after two rifles. Reserve grant is 90. |
| Armor and helmet | Coded | `items.py` sets `dtsHelmet` / vest and `onWearDtsSafetyGear`. Not confirmed on this run. |
| Drop, consumable use | Coded | Discard and heal modules. Sports drink was used on an earlier phone run. |
| Remove fake loot | Blocked | Turning `BATTLE_DEV_LOOT` off removes the only loot the client can see. |
| Shooting and damage | Coded | Weapon table, range, magazine, armor reduction, down at 1 HP |
| Reload | Coded | `reloadSucceed` does not spend ammo twice. Tests in `test_battle_play_controls.py`. |
| Attachments, fire mode | Coded | Equip module and `dtsWeaponOperateTypes`. Not played. |
| Grenades | Coded | Cook and throw, 4 s, radius damage |
| Healing, revive, knockdown | Coded | Down at 1 HP, bleed 15 s, med or `requestReborn` stands the player up |
| Vehicles | Blocked | `WORLD_VEHICLES` off after the LandCar freeze |
| Safe zone | Phone | Timer has shown. Stage table is the map 700 list in `safe_zone.py`. |
| Death, spectator, death loot | Coded | `end_match.py`. Defeat panel was not shown on an earlier shared Frida run. |
| Victory and rewards | Coded | One win, one result record. Duplicate settlement is guarded. |
| Return to lobby | Coded | `requestLeaveDynamicSpace`, else 60 s |
| Remote players | Blocked | Bot client creates crash. One phone only. |
| Reconnect | Coded | A new login creates a new session. Mid-match resume of position and bag was not played. |
| iOS | Blocked | No iOS client in this run |
| 10 phone matches in a row | Blocked | Not run. Server test `test_ten_consecutive_sessions_settle_once_each` covers 10 in-process sessions. |
