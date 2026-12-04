# Test override audit

Normal play is `ROS_ENV=normal`. Overrides apply only when the matching variable is set. The server does not load a test fixture pack at startup.

| Item | Was | Now | Class |
|---|---|---|---|
| `ATHLETE_SEED_CURRENCY` default `1:10000,2:1000` | 10000 gold and 1000 diamonds | `1:10000` gold only | Test grant removed from the default. Gold 10000 kept (linked-server default) |
| `ATHLETE_SEED_TICKETS` default 999 | Every supply currency topped up to 999, including on later syncs | 0 | Test grant removed |
| `GATEWAY_FREE_BRAVE_BOOK_PASS` default on | Pass purchase cost 0 and the pass was granted | off. Price 0 also refuses the grant | Test grant removed |
| Brave Book task reward | Always success code 0 | Success only if that stub row is complete | Fake success removed |
| New `lobby_mail.json` comeback gift | Props `120901`, `2990236`, `250175` | Not in the template | Test grant removed from new files only |
| `GATEWAY_PRIVATE_TOPUP` | Code default on | Code default off. `config.cmd` / `config.sh` still set on | Explicit sandbox, not a hidden mock |
| `UNLOCK_ALL` | off | off | Already correct |
| `TEST_ACCOUNT_NAME` | empty | empty | Skips the character screen only when set |
| `FORCE_NEW_ACCOUNT` | off | off | Unchanged |
| `STARTER_WEAR_*` | off | off | Unchanged |
| `BATTLE_FLIGHT`, `AUTO_BOARD`, `FLIGHT_AUTO_RELEASE`, `BATTLE_SPACE` | off | off | Legacy shortcuts stay out of the live match |
| `debug_command` / `trigger_battle.txt` | Opt-in file | Unchanged | Not on the path unless a trigger file is written |
| `solo_engine` | Tests and tools only | Unchanged | Not imported by the phone match |
| GuestLocal HTTP forge | On | On | Required. Official SDK returns service-stopped |
| `URGENT_SWITCH_ENABLE_FORCE_UPGRADE` cleared | On | On | Stops the client forcing an update against this build |
| VIP levels | 0 | 0 | Not an artificial VIP |
| Mission auto-complete at login | Not present | Not present | — |
| Invincibility / unlimited ammo | Not present on the live match | Not present | Ammo is finite in `combat/fire.py` and `weapons/reload.py` |
| Forced victory flag | Not a cheat switch | Last player standing still wins | Solo bot elimination is the match rule |

`debug_command` remains for operators who drop a trigger file. It is not called during login or lobby entry.
