# Default game logic

Scope: a new account on client `1.610637.617289` against this private server. Official NetEase first-login grants that are not in the client tables or the server docs stay **UNVERIFIED**. Nothing below invents those numbers.

## Restored for normal play (`ROS_ENV=normal`, the default)

| Item | Normal behavior | Source |
|---|---|---|
| Environment | `normal`. `development` and `testing` do not load fixtures by themselves | `server/core/config.py` `ros_env` |
| Diamonds | 0 unless `ATHLETE_FREE_YUANBAO` / `ATHLETE_PAY_YUANBAO` or a saved balance says otherwise | `docs/PHONE_SETUP.md`, `login_yuanbao` |
| Gold | 10000 only when the account has no saved gold | `RoS_Server` `gateway_start_gold` default 10000. Seed spec is now `1:10000` |
| Extra diamond seed `2:1000` | Removed from the default. Set `ATHLETE_SEED_CURRENCY` to opt in | Was a code default, not an official grant |
| Supply tickets | 0 unless saved or `ATHLETE_SEED_TICKETS` is set | Official starting tickets: **UNVERIFIED**. 999 was an artificial grant |
| Character screen | Shown when the account has no saved name. `TEST_ACCOUNT_NAME` empty does not skip it | `config.cmd`, `is_new_account` |
| Heroes | Normal male 10002, female 10006 after `normalize_hero` | `server/lobby/hero_rules.py` |
| Starter clothes | Not forced. `STARTER_WEAR_MALE` and `STARTER_WEAR_FEMALE` are `off` | Phone stability note in `config.cmd` |
| Level / exp | 1 / 0 | `account_level()` |
| VIP | 0 / 0 | `VIP_SILVER_LEVEL`, `VIP_GOLD_LEVEL` |
| Rank stats | 0 | ranking service defaults |
| Season | 21, matching the client window that contains `GAME_DATE` `2022-04-20` | `LOBBY_FINDINGS.md`. Live season progress is a stub |
| Missions | Progress starts unmet. Claiming a Brave Book task succeeds only when that row's progress meets its target. The stub rows start at 0, so a claim is refused | `_training_impl.py` |
| Brave Book pass | Not granted for free. `GATEWAY_FREE_BRAVE_BOOK_PASS` defaults off. With no configured diamond price the buy is refused | Official price: **UNVERIFIED** |
| Equipped items | Saved outfit, otherwise the bare hero | Not a full official wardrobe |
| Locked content | `UNLOCK_ALL=off`. Login appearance rows stay capped at 128 | `core/config.py` |
| Mail template for a new file | Welcome text only. No item gift | `mailbox.DEFAULT_MAILS` |
| Payments | Real receipts stay rejected. `config.cmd` turns the sandbox top-up on for this private server | `sandbox_provider.py` |

## Left unchanged because they are the private-server path

- Guest SDK answers for `mpsdk.easebar.com`. The official service is dead.
- Login reply variant 24 and the BaseApp channel.
- Solo bot count 9. That is the private-server match, not a cheat flag.
- `HALL_POPUPS=off`. The sign-in window can still appear; that was already documented.
- Legacy flight shortcuts stay off: `BATTLE_SPACE`, `BATTLE_FLIGHT`, `AUTO_BOARD`, `FLIGHT_AUTO_RELEASE`.

## UNVERIFIED official defaults

Starting supply tickets, the exact wardrobe granted at character creation, Brave Book diamond price, Supply weights, and pity rules. This server does not pretend those are known.
