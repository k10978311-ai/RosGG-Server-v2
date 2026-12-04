# QA report

Date: 2026-12-02. Device: Note10+ `R3CM90BCXGJ`, package `com.netease.chiji.dev`. Gateway on `192.168.180.137`.

## Automated

| Command | Result |
|---|---|
| `RoS_Server`: `pytest tests/compatibility/gateway/session/test_battle_play_controls.py tests/compatibility/gateway/session/test_player_pose.py` | 11 passed |
| `bigworld_gateway`: `pytest tests/gameplay tests/unit/test_world_vehicles_default.py` | 32 passed |

These tests cover camera repeat suppression, ground jump and sprint release, position reports longer than 24 bytes, reload not spending ammo twice, loot flag, and vehicles staying off by default.

Ten in-process sessions are covered by `test_ten_consecutive_sessions_settle_once_each` from an earlier run. That test fails if it shares a process with the session-folder tests, because those tests swap the `battle` package. Run it in its own process.

## Phone Solo, this day

| Phase | Result |
|---|---|
| Lobby to START | Account ghhx, Private-Server, character visible in the hall |
| Prep island | Third-person body visible. Countdown. 10 left. Server log: `camera angle mode=1 stored` |
| Plane | Model visible, 9 onboard, parachute and paraglider, jump button. `plane board try 1` |
| Freefall | Earlier match: island visible at 162 km/h, fall phases 3, 4, 5 |
| Landing and loot | Earlier match: ground controls, Nearby list, M4A1, AKM, and grenade picked up. HUD 30/120 |
| Result screen, 10 matches, reconnect mid-fight | Not run |

## Not claimed

- Original map loot coordinates.
- Bot characters on the client.
- Driveable cars.
- iOS.
- Client FPS. No frametime dump was taken.
- A forced win, unlimited ammo, or a skipped plane. Those are not in the normal path. `FLIGHT_AUTO_RELEASE` is off. `GUN_AMMO_GRANT` is 90, not unlimited. `BATTLE_DEV_LOOT` remains on because it is the only loot source.

## Rollback

The camera change is in `battle/player/runtime.py`. The gender field on the battle avatar is in `lobby/runtime.py`. Neither deletes account data. Restart `main.py` to load them. Leave the DNS process running.
