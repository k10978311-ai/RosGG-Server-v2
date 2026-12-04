# Data backup

Taken before any cleanup decision. No records were deleted after the copy.

| Item | Value |
|---|---|
| Command | `python scripts/maintain_player_data.py backup` |
| When | 2026-12-01 23:03:54 local |
| Directory | `runtime/backups/20261201-230354` |
| Files | 4 (`saved_accounts.json`, `social.json`, `lobby_mail.json`, `match_results.jsonl`) |
| Git | `runtime/backups/*` is ignored |

The copy is a byte copy of those files. It was not printed and was not edited. Restore by copying a file back over `runtime/data/` while the gateway is stopped. There is no automatic restore on startup.
