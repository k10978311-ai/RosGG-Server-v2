# Removed test behavior

Working handlers, the match state machine, bots, inventory, shop settle, Supply catalog, and the test suite stay. Only default grants and one fake success reply changed.

## Code

| File | Change |
|---|---|
| `server/core/config.py` | `ROS_ENV` (`normal`, `development`, `testing`). Default seed currency `1:10000`. Default tickets 0 |
| `server/modules/economy/wallet_service.py` | Uses those defaults |
| `server/lobby/runtime.py` | Login currency list and ticket seed use those defaults |
| `server/protocol/athlete/handlers/requests.py` | Three ticket top-ups use the same default |
| `server/modules/season/_training_impl.py` | Brave Book pass is not free. Unfinished task claims return code 1 |
| `server/modules/payments/sandbox_provider.py` | Sandbox top-up is off unless `GATEWAY_PRIVATE_TOPUP` is set |
| `server/modules/mail/mailbox.py` | Default mailbox template no longer includes the item gift |
| `config.cmd`, `config.sh` | `ROS_ENV=normal`, Brave Book free pass off. Sandbox top-up stays on in these start scripts |
| `scripts/maintain_player_data.py` | Backup, key list, default check, cache clear. Cache clear runs only for `ROS_ENV=testing` and `--confirm` |
| `tests/unit/test_normal_defaults.py` | Locks the normal defaults |
| `.gitignore` | `runtime/backups/*` |

## Not removed

Protocol handlers, Blowfish login, BaseApp channel, `MatchFlow`, aircraft/jump modules, bot fill, economy `settle`, Supply draw, workshop planner, analytics, and the existing tests.

## Not deleted

`runtime/data/saved_accounts.json`, `social.json`, `lobby_mail.json`, `match_results.jsonl`.
