# Bot system

Solo fill is `battle/bots/fill.py`. The live file `data/solo_fill.json` is 1 human + 9 bots. `config.cmd` sets `SOLO_BOT_COUNT=9`. The HUD reads 10 LEFT.

## What runs

| Piece | Behavior |
|---|---|
| `controller.py` | Creates server-side bot records, ids 40000 onward. |
| `behavior.py` | Movement, loot, combat, and zone avoidance on the server. Same damage and loot rules as the human where those functions call the shared combat and inventory code. |
| Client robots | Off. `BOT_CLIENT_ENTITIES=on` crashed the Note10+ with `SequenceDataType::createFromStream: Invalid size on stream`. Bots still count in `aliveNum` and can eliminate the player on the server. |

## Rules

- Bots are not killed by a script to award the human a win.
- Do not raise the count to 59 until a device match shows the robots without the sequence crash.
- Bot tick work stays inside the existing behavior step. No extra thread.

## Phone

2026-12-02: the plane showed "9 Onboard" with client entities off, so the count includes server-side bots. Their models were not on screen.
