# Test data cleanup

No account, mail, social, inventory, or match record was deleted.

## Why

`runtime/data/saved_accounts.json` has 19 top-level keys. None use a `test`, `qa`, `trace`, or `fixture` name. They are `default`, sign-in and supply slots, and per-player keys for numeric ids. Those ids are the players who have logged in on this machine, including the account that reached the lobby. They cannot be split into "temporary test" and "real player" from the file alone.

`social.json` has two player keys of the same kind. `lobby_mail.json` is the live mailbox (3 messages), not a fresh template. `match_results.jsonl` is 178 bytes of match notes. Deleting any of these would be a guess.

The linked FastAPI service is not answering, so its rows were not listed and were not wiped.

## What was done instead

- Backup copied the four data files. See `DATA_BACKUP_REPORT.md`.
- New mail files created after this change do not include the comeback item gift. The current `lobby_mail.json` was left as it is.
- Cache clear is implemented and refused while `ROS_ENV` is `normal`.

## Approval needed before any deletion

Name the keys to remove. The maintenance tool will not delete numeric player keys by itself.
