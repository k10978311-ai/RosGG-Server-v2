# Legacy removal report

Checked on the working tree at baseline `95eaf16`. Python files directly under `server/` after this pass: `__init__.py` and `__main__.py` only.

## Removed in this pass

| File | Replacement | Evidence before removal |
|------|-------------|-------------------------|
| `server/ros_server.py` | `network/udp/gateway.py`, `lobby/runtime.py`, `protocol/athlete/handlers/requests.py`, `sessions/state.py`, `network/tcp/gate.py` | `python -m compileall` succeeded. Offline startup trace byte sizes matched the pre-move trace. `import ros_server` has no remaining Python caller. |
| `server/run_configured.py` | `scripts/run_configured.py` | It only loaded `config.cmd` and exec'd `ros_server.py`. No other file imported it. |

## Removed earlier (already absent from `server/` at the start of this pass)

Classified from the git status deletions. Canonical modules were already in the packages below. They were not restored.

| Old root module | Canonical module |
|-----------------|------------------|
| `account_link.py` | `infrastructure/api/account_link.py` |
| `api_client.py` | `infrastructure/api/` |
| `athlete_requests.py` | `protocol/athlete/requests.py` |
| `battle_flow.py` | `battle/wire/` |
| `battle_world.py` | `battle/world/service.py` |
| `bwdefs.py` | `protocol/codecs/bwdefs.py` |
| `client_pickle.py` | `protocol/codecs/client_pickle.py` |
| `dns_server.py` | `network/dns/server.py` |
| `hero_rules.py` | `lobby/hero_rules.py` |
| `lobby_mail.py` | `modules/mail/mailbox.py` |
| `lobby_rank.py` | `modules/ranking/service.py` |
| `lobby_topup.py` | `modules/payments/payment_repository.py` |
| `lobby_vip.py` | `modules/vip/service.py` |
| `local_store.py` | `infrastructure/persistence/local_store.py` |
| `loginapp.py` | `auth/loginapp.py` |
| `match_results.py` | `battle/results/store.py` |
| `perf_monitor.py` | `infrastructure/monitoring/perf_monitor.py` |
| `profile_screens.py` | `lobby/profile_screens.py` |
| `server_registry.py` | `network/registry.py` |
| `social.py` | `modules/social/service.py` |
| `supply_cache.py` | `modules/supply/cache.py` |
| `teams.py` | `modules/teams/service.py` |
| `training_event.py` | `modules/season/_training_impl.py` |

`hall_gate.py`, `mercury_frag.py`, `pay_goods.py`, and `match_room.py` were in the same deletion set. Their behavior is in `network/udp/gateway.py` (hall timers), `network/mercury/fragment.py`, `modules/payments/sandbox_provider.py`, and `battle/matchmaking/room.py`.

## Left in place on purpose

| Path | Why |
|------|-----|
| `server/certs/`, `server/server_keys/` | Fallback if `secrets/` is removed. The process reads `secrets/` first. Both copies are gitignored. |
| `server/solo_engine/` | Protocol-free engine with no gateway caller. Not a shim. |
| `logs/` | Older launch logs. New `start.cmd` writes `runtime/logs/`. |

No compatibility module named `ros_server` was added. Tools that patched that module were updated (`tools/startup_trace.py`, `infrastructure/persistence/accounts.py`).
