# BigWorld gateway (RoS private play server)

Preservation / research gateway for **Rules of Survival 1.610637.617289** (BigWorld Mercury).

This folder is the **original-client game server**: login, lobby (Athlete), match, HTTP/HTTPS/DNS targets, and UDP/TCP gates. It runs separately from the FastAPI app in `RoS_Server/app/` and uses the repository `.venv`.

| Piece | Role |
|-------|------|
| `start.cmd` / `stop.cmd` | Launch / stop DNS + game server (reads `config.cmd`) |
| `config.cmd` | LAN IP, lobby route, supply/hall/battle flags |
| `main.py` / `python -m server` | Process entry. Both call `core.bootstrap.main` |
| `server/network/udp/gateway.py` | UDP controller: datagrams, keepalive, packet send |
| `server/protocol/athlete/handlers/` | Athlete request families |
| `server/modules/` | Lobby meta-game packages (economy, supply, shop, …) |
| `server/battle/` | In-match modules (space, plane, loot, bots, …) |
| `RoS_Server/app` | Durable accounts, yuanbao ledger, admin API (via `account_link`) |

---

## Folder structure

`main.py` and `python -m server` both call `core.bootstrap.main`. Import root is `server/` (`import lobby.runtime`, not `import server.lobby`). The V4 map is [`../docs/ARCHITECTURE_V4.md`](../docs/ARCHITECTURE_V4.md) and [`../docs/FILE_MIGRATION_MAP.md`](../docs/FILE_MIGRATION_MAP.md).

```
bigworld_gateway/
├── main.py                   # process entry
├── config.cmd / config.sh    # ROS_PC_IP, UNLOCK_ALL, SOLO_*, …
├── start.cmd / stop.cmd      # DNS process + main.py
├── configs/                  # operator YAML
├── resources/                # extract/, real/, portraits/
├── runtime/data/             # saved_accounts.json, social.json, lobby_mail.json
├── runtime/logs/             # server.log, dns.log
├── runtime/captures/
├── secrets/                  # certs/, server_keys/, latest_bf_key.bin
├── server/
│   ├── core/                 # bootstrap, paths, settings
│   ├── services/             # HTTP, HTTPS, stub, registry, shared TCP/UDP task
│   ├── network/              # udp/gateway.py, dns, http, tcp
│   ├── protocol/athlete/     # codecs, requests, handlers (canonical Athlete package)
│   ├── modules/              # lobby economy, supply, shop, inventory, …
│   ├── modules/protocol/     # re-exports of protocol.athlete.handlers
│   ├── battle/               # wire match packages (see below)
│   ├── battle/modules/       # empty; MatchSession loads battle.features
│   ├── solo_engine/          # generated offline simulator (not the Android wire)
│   ├── ros_server/           # compatibility facade for tests (no ros_server.py)
│   ├── analytics/            # in-memory events
│   └── infrastructure/       # accounts, API link, perf_monitor
├── tools/fps/                # gfxinfo frame-time parser
├── tools/perf/               # server-side timing script
└── client/                   # APK, scripts, patches, frida
```

---

## `server/modules/` — lobby meta-game

Lobby business logic. The UDP controller is `network/udp/gateway.py`. Athlete methods are `protocol/athlete/handlers/requests.py`. `import ros_server` is a compatibility facade, not the process entry.

```
server/modules/
├── economy/          # wallet, currencies (YB/GP), settle, ledger reasons
│   ├── wallet_service.py
│   ├── currency.py
│   ├── ledger.py
│   └── transaction.py
├── supply/           # Supply boxes, draw RNG, free-draw state
│   ├── supply_service.py
│   ├── supply_catalog.py
│   ├── reward_pool.py
│   ├── lucky_draw.py
│   ├── draw_history.py
│   └── supply_handler.py
├── season/           # Brave Book / Spec Train
│   ├── season_service.py
│   ├── season_config.py
│   ├── season_pass.py
│   ├── progression.py
│   └── season_rewards.py
├── events/           # daily sign-in, activity missions, VIP
│   ├── event_manager.py
│   ├── daily_login.py
│   ├── missions.py
│   ├── reward_claim.py
│   └── …
├── shop/             # mall catalogue + buy planning
│   ├── shop_catalog.py
│   ├── purchase_service.py
│   ├── purchase_limits.py
│   └── discounts.py
├── payments/         # private Top-up (no real store SDK)
│   ├── payment_service.py
│   ├── payment_repository.py
│   ├── sandbox_provider.py
│   └── receipt_verifier.py
├── inventory/        # depot / appearance grant + login package cap
│   ├── depot_service.py
│   ├── item_catalog.py
│   ├── item_grant.py
│   └── duplicate_rewards.py
```

Athlete method sets live in `server/protocol/athlete/handlers/` (`season.py`, `supply.py`, `events.py`, `payment.py`, `purchase.py`). `server/modules/protocol/` re-exports those same objects.

**Hard rule:** do not dump thousands of skins into `dtsAppearancePackage` or `UNLOCK_ALL=calls` for normal play — Depot freezes. Cap via `APPEARANCE_LOGIN_SEED` (default 128). Grant small sets through the API when testing skins.

---

## `server/battle/` — in-match

`MatchSession` loads `battle.features` and calls `register(session)` on each package. A test can still pass a temporary directory of `*.py` files. The old `battle/modules/*.py` loaders are gone.

| Package | Canonical source |
|---------|------------------|
| `aircraft/` | plane route and parachute |
| `world/` | preparation island (`space.py`), doors, `service.py` |
| `player/` | `runtime.py` |
| `physics/` | fall damage, latency |
| `combat/` | fire, heal |
| `weapons/` | reload |
| `inventory/` | items, equip, discard |
| `loot/` | ground props |
| `vehicles/` | world vehicles |
| `bots/` | robot spawn, solo fill |
| `zone/` | safe zone |
| `results/` | `end_match.py` and `store.py` |
| `events/` | map marker |
| `wire/` | ClientInterface encoding |
| `simulation/` | maps `solo_engine` phases onto `battle.flow` stages |

`solo_engine/` stays the generated copy of `app/game/solo`. The Android client match does not import it.

Match flags in `config.cmd`: `BATTLE_SPACE`, `SOLO_*`, `SPACE_ALIVE_NUM`, `WORLD_VEHICLES`, `OUTFIT_IN_MATCH`, `MOBILE_PERF`, …

---

## `resources/extract/` — static tables

Client-derived JSON used at runtime (not edited by the match loop). `core.paths.EXTRACT_DIR` points here:

| File | Used for |
|------|----------|
| `hall_props.json` | Appearance / depot ids |
| `mall_goods.json` | Store catalogue |
| `supplement_*.json` | Supply boxes / prizes |
| `pay_goods.json` | Top-up pack amounts |
| `vip_levels.json` | VIP Privilege |
| `daily_activity.json` | Activity Points (optional) |
| `appearance_cultivate.json` | Workshop upgrades |
| entity / battle prop defs | createEntity streams |

---

## Run

1. Set `ROS_PC_IP` in `config.cmd` to this PC’s LAN IP (device DNS must match).
2. Use parent `.venv`: `pip install -r requirements.txt` if needed.
3. Optional link to RoS_Server: set `GATEWAY_API_KEY` (see Accounts below), start FastAPI on `:8000`.
4. `start.cmd` → then `client\scripts\sync_server_list.ps1` / `verify_play_path.ps1`.
5. Install / launch the game (`client\scripts\install_ros.ps1` or phone setup docs).

Logs: `runtime/logs/server.log`, `runtime/logs/dns.log`.

---

## Accounts and admin (`.env`)

From `RoS_Server` root: `python scripts/sync_gateway_env.py` after changing `GATEWAY_API_KEY`.  
`account_link.py` reads **environment → `bigworld_gateway/.env` → `RoS_Server/.env`**.

| Setting | Meaning |
|---------|---------|
| `ROS_API_URL` | RoS_Server API (default `http://127.0.0.1:8000`) |
| `GATEWAY_API_KEY` | Shared key; empty = local-only (`runtime/data/saved_accounts.json`) |
| `ROS_API_TIMEOUT` | Seconds before local fallback |

- **Linked:** device uid → `gw_<uid>`; diamonds / owned props / outfit live in RoS_Server.
- **Not linked:** `runtime/data/saved_accounts.json`; `TEST_ACCOUNT_NAME` can skip the character screen.
- **Depot:** `APPEARANCE_LOGIN_SEED` stays 128. `UNLOCK_ALL` defaults to `off` (`config.cmd` and `core.config`). `UNLOCK_ALL=calls` still floods skins and freezes Depot.

Never commit real admin passwords or API keys.

---

## Tests

From `RoS_Server` root (`.venv`):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/compatibility/gateway -q
```

Lobby module unit checks: `tests/compatibility/gateway/lobby_modules/`.  
Domain suites: `supply/`, `store/`, `lobby_new/`, `plane/`, `space/`, `solo_fill/`, …

---

## Docs index

| Doc | Purpose |
|-----|---------|
| [docs/PHONE_SETUP.md](docs/PHONE_SETUP.md) | Device / hall_gate / DNS |
| [docs/LOBBY_FINDINGS.md](docs/LOBBY_FINDINGS.md) | Wire protocol evidence |
| [docs/HOSTING.md](docs/HOSTING.md) | Hosting notes |
| [docs/GAMEPLAY_REFERENCE_617289.md](docs/GAMEPLAY_REFERENCE_617289.md) | Build feature reference |
| [docs/SERVER_GAMEPLAY_ROADMAP.md](docs/SERVER_GAMEPLAY_ROADMAP.md) | Implementation phases |
| [docs/README.md](docs/README.md) | Full docs table |
| [../docs/ARCHITECTURE_V4.md](../docs/ARCHITECTURE_V4.md) | V4 layout, what moved, what stayed |
| [../docs/GAMEPLAY_VALIDATION.md](../docs/GAMEPLAY_VALIDATION.md) | Solo lifecycle checks and what was not run on a device |
| [../docs/PERFORMANCE_REPORT.md](../docs/PERFORMANCE_REPORT.md) | Supply, seed cap, and bot tick samples |
| [../docs/FPS_ANALYSIS.md](../docs/FPS_ANALYSIS.md) | Why client FPS is not a number in this run |

Parent repo docs for Supply: `RoS_Server/docs/SUPPLY_SYSTEM.md`.

---

## Sync with RosGG-Server-v2

This tree may be kept in sync with an external RosGG gateway checkout. From `RoS_Server` root:

```powershell
python scripts/sync_rosgg_gateway.py status --source <RosGG-Server-v2>
python scripts/sync_rosgg_gateway.py pull  --source <RosGG-Server-v2> --fetch --ref origin/main
python scripts/sync_rosgg_gateway.py push  --source <RosGG-Server-v2>
```

Keys, `.env`, logs, `saved_accounts.json`, and APKs never cross. Commit by hand after tests.
