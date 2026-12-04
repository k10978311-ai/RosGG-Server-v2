# `ros_server.py`

Process entry for the original-client gateway. `start.cmd` runs this file. It starts HTTP, HTTPS, the port-8080 stub, the server-list heartbeat, then the TCP and UDP gates.

The file is about 3,900 lines. HTTP listeners live in `network/http/server.py` and are imported at the bottom so `ros_server.RoSHTTPHandler` still exists. `GateUDP` still owns the Athlete method dispatch.

## Startup

```text
__main__
  start_http_server          thread, port 80
  start_https_server         thread, port 443
  start_stub_8080            thread, port 8080
  server_registry.start      when GATEWAY_API_KEY is set
  start_tcp_gate             asyncio: TCP 20001 and 25000, UDP GateUDP on the same ports
```

| Name | Role |
|------|------|
| `start_tcp_gate` | Binds TCP and UDP. Creates one `GateUDP` per port. |
| `handle_gate_client` | TCP login path before the client moves to UDP. |
| `RoSHTTPHandler` | HTTP notices, server list, portraits. Defined in `network/http/server.py`. |
| `LoggingTLSServer` | HTTPS wrapper. Same module. |
| `Stub8080Handler` / `start_stub_8080` | Empty OK on port 8080 so UniSDK does not block. |

## Classes in this file

### `GateUDP`

One UDP peer. `datagram_received` decrypts a bundle, then `_dispatch_athlete` / `_athlete_request` answers Athlete calls.

| Method | Role |
|--------|------|
| `datagram_received` | Decrypt, select the session, dispatch messages. |
| `_select_session` / `_bind_session` / `_enter_addr` | Map a UDP address to the login session. |
| `_keepalive` | Retransmit unacked reliable packets. |
| `_drop_stale_channel` / `_drop_dead_peer` / `_abandon_match` | Drop a dead or replaced client. |
| `_send_enter_hall_calls` | onLogin bundle, then schedule `enterHall`. |
| `_start_hall_gate` / `_hall_gate_tick` / `_retry_enter_hall` | Wait until the client is responsive (`lobby.gate.HallGate`). |
| `_dispatch_athlete` / `_athlete_request` | Athlete method name to a reply. Supply, mall, mail, VIP, and match branches are still here. |
| `_settle` | Charge diamonds or gold and grant props via `modules.economy.transaction`. |
| `_credit_yuanbao` / `_complete_private_pay` / `_pay_request` | Private top-up. No real store. |
| `_session_wallet` / `_refresh_session_currencies` | Per-address wallet. |
| `_session_outfit` / `_save_outfit` / `_outfit_calls` | Worn clothes, guns, vehicles. |
| `_owned` / `_counts` / `_add_counts` / `_grant_props` | Depot items for this session. |
| `_supply_draw_failed` | Supply failure reply plus a balance resync. |
| `_cultivate_compound` | Workshop upgrade. |
| `_item_convert_query` / `_item_convert_do` | Depot convert. |
| `_mail_request` / `_mail_reply` / `_mail_claim` | Mailbox. |
| `_rank_reply` | Leaderboards. |
| `_profile_reply` | My Page, stats, credit. |
| `_activity_reward` / `_note_activity_event` | Daily activity. Linked mode does not write the shop-buy row locally. |
| `_training_request` / `_training_state` | Brave Book and Spec Train. |
| `_start_match_session` / `_enter_battle` / `_end_match_session` | Solo match. Uses `battle_flow`. |
| `_send_bundle` | Encrypt and send one reliable or unreliable packet. |
| `_unlock_all_batch` | Test-only skin flood. `UNLOCK_ALL` stays off. |

## Module-level functions

Grouped by job. Names starting with `_` are internal.

| Group | Functions |
|-------|-----------|
| Session globals | `_stash`, `_activate`, `_new_session`, `_bf_plain_ok` |
| Wire helpers | `_int_array`, `_string_array`, `_bw_blob`, `client_method`, `client_method_ex`, `athlete_method`, `parse_client_bundle`, `_entity_msg` |
| Login avatar | `build_base_player_props`, `avatar_create_messages`, `athlete_create_message`, `_encode_pkg_items`, `_encode_appearance_pkg`, `_encode_child_client_property_list2` |
| Account | `is_new_account`, `link_login`, `get_account_name`, `get_account_char`, `set_account_char`, `get_account_gender`, `current_gender`, `login_yuanbao`, `login_gold` |
| Portrait and level | `get_account_portrait`, `avatar_image`, `account_level`, `_portrait_sync_call`, `_level_sync_call` |
| Outfit merge | `_merge_linked_outfit`, `hall_theme_id` |
| Mail builders | `mail_list_entry`, `mail_content`, `mail_props`, `mail_award_ids` |
| Saved accounts | Re-exported from `infrastructure.persistence.accounts`: `load_accounts`, `save_account`, `local_state`, `save_local_state` |

`load_accounts` and `ACCOUNTS_FILE` stay on this module so tests can patch them.

## Modules this file calls

Root names are shims unless noted. The body lives in the package.

| Import | Body | Used for |
|--------|------|----------|
| `athlete_requests` | codec in `protocol/codecs/athlete.py`; tables in `modules/catalog` | Decode client calls, mall and supply tables, `Outfit` |
| `account_link` | this file (real module) | FastAPI accounts, purchase, top-up |
| `bwdefs` | `protocol/codecs/bwdefs.py` | Entity property streams |
| `client_pickle` | `protocol/codecs/client_pickle.py` | Safe unpickle of client PYTHON |
| `profile_screens` | `lobby/profile_impl.py` | My Page replies |
| `hero_rules` | `modules/inventory/hero_rules.py` | Male and female hero ids |
| `lobby_mail` | `modules/mail/mailbox.py` | Mail rows |
| `lobby_rank` | `modules/ranking/service.py` | Ranks |
| `lobby_topup`, `pay_goods` | `modules/payments` | Diamond packs |
| `lobby_vip`, lobby events | `modules/events` | VIP and sign-in |
| `training_event` | `modules/season` | Brave Book |
| `social`, `teams` | `modules/social/service.py`, `modules/teams/service.py` | Friends and squad |
| `supply_cache` | `modules/supply/cache.py` | Pickled supply catalogue |
| `local_store` | this file (real module) | `saved_accounts.json` |
| `server_registry` | `infrastructure/api/server_registry.py` | Game-server heartbeat |
| `perf_monitor` | `infrastructure/monitoring/performance.py` | Request timing |
| `infrastructure.persistence.accounts` | that package | Account JSON helpers |
| `modules.economy` | that package | Wallet and `settle` |
| `modules.shop` | that package | Mall buy plan |
| `modules.supply` | that package | Draw and catalogue |
| `modules.inventory` | that package | Depot seed cap |
| `network.http.server` | that package | HTTP listeners |
| `battle_flow` | `battle/wire.py` | Match entities and timeline |
| `loginapp` | `auth/login_impl.py` | Blowfish login replies |
| `hall_gate` | `lobby/gate.py` | Delay `enterHall` |

`dns_server.py` is a separate process. This file does not start DNS.

## What is still inside `GateUDP`

Supply draws, mall buys, workshop, mail, VIP, social, and match start are still branches of `_athlete_request`. Moving one family at a time is the next step. Do not split `datagram_received` in the same change.
