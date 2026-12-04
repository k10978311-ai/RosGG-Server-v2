# QA checklist

186 cases from the V3 QA board. **76 passed, 0 failed, 110 blocked.** Pass rate **40.9%**. A blocked case was not run. It is not a pass.

Rescored 2026-12-02 from `python -m pytest tests/compatibility/gateway -q`. A pass below is a server test. It is not a phone session. Client-only cases stay blocked.

## QA-01 Architecture and startup — 8/10

| Case | Status | Evidence |
|------|--------|----------|
| main.py starts all listeners | PASS | 2026-12-01: `python -u main.py` bound TCP 80, 443, 8080, 20001, 25000 and UDP 20001, 25000. `127.0.0.1` connected to each TCP port. DNS `python -m network.dns.server` bound UDP 53. `stop.cmd` then left all six ports closed. |
| python -m server process | BLOCKED | Same function. Process was not launched. |
| Imports resolve | PASS | `test_required_modules_import` |
| No import-time cycle in that set | PASS | Those imports returned. |
| ros_server.py removed | PASS | `test_ros_server_file_is_gone` |
| Resource paths exist | PASS | `test_health_sees_resources`, `tests/test_paths.py` |
| TCP and UDP do not bind twice | PASS | `test_shared_listeners_bind_once` |
| Shutdown cancels the shared listener task | PASS | Same test calls `stop` |
| Startup failure rolls back | PASS | `test_start_failure_stops_what_started` |
| Windows and Linux startup | BLOCKED | Windows tests ran. Linux was not run. Listeners were not booted on Windows. |

## QA-02 Account and player data — 2/10

| Case | Status | Evidence |
|------|--------|----------|
| Accounts file is a JSON object | PASS | `test_live_accounts_file_is_json_object` |
| Local store keeps both keys | PASS | `test_local_store_roundtrip` |
| Client login | BLOCKED | No client |
| Character create | BLOCKED | No client |
| Profile screen | BLOCKED | No client |
| Portrait | BLOCKED | Not exercised |
| Gender save | BLOCKED | Not exercised |
| Ban file | BLOCKED | Not exercised |
| Reconnect | BLOCKED | No client |
| Restart keeps a live session | BLOCKED | Server was not restarted |

## QA-03 Lobby and UI — 1/12

| Case | Status | Evidence |
|------|--------|----------|
| requestRoomCountInfo reply | PASS | `test_room_count_reply_uses_the_handler` |
| Hall enter | BLOCKED | No client |
| Hero select | BLOCKED | No client |
| Friends | BLOCKED | No client |
| Teams | BLOCKED | No client |
| Mail list | BLOCKED | No client |
| Season screen | BLOCKED | No client |
| Events screen | BLOCKED | No client |
| VIP screen | BLOCKED | No client |
| Shop screen | BLOCKED | No client |
| Lobby load time | BLOCKED | No client |
| UI stall | BLOCKED | No frame trace |

## QA-04 Supply and economy — 5/18

| Case | Status | Evidence |
|------|--------|----------|
| Wallet refuses overdraft | PASS | `test_pay_refuses_overdraft` |
| Same request id does not charge twice | PASS | `test_same_request_id_does_not_charge_twice` |
| Unknown supply box refused | PASS | `test_unknown_box_is_refused` |
| Paid draw replays the same prizes | PASS | `test_paid_draw_replays_the_same_prizes` |
| Warm catalogue under 100 ms | PASS | cold 0.004 ms, warm 0.001 ms, 14743 bytes |
| Free draw on client | BLOCKED | No client |
| 10x draw on client | BLOCKED | No client |
| Depot receives the item | BLOCKED | No client |
| Equip skin | BLOCKED | No client |
| Gold display | BLOCKED | No client |
| Diamond display | BLOCKED | No client |
| Sandbox purchase | BLOCKED | No client |
| Real payment | BLOCKED | Not allowed in this environment |
| Ticket currency | BLOCKED | Not exercised against a client |
| Shop buy | BLOCKED | No client |
| Refund | BLOCKED | Not exercised |
| VIP reward claim | BLOCKED | No client |
| Mail attachment claim | BLOCKED | No client |

## QA-05 Depot and Workshop — 0/14

All blocked. No client session.

Depot open, recent items, convert list, convert action, workshop compound, outfit save, skin equip, skin remove, suit on, suit off, appearance gender, vehicle appearance, weapon slot, duplicate-to-shard.

## QA-06 Matchmaking and lifecycle — 14/19

| Case | Status | Evidence |
|------|--------|----------|
| Stages only move forward | PASS | `test_stages_only_move_forward` |
| Aircraft timeout force-drops and does not jump to ground | PASS | `test_aircraft_timeout_does_not_skip_to_ground` |
| Solo queue on the client | BLOCKED | No client |
| Bot count on the wire match | PASS | `test_spawn_nine_unique_bot_ids_from_solo_fill`, ten-session test. Server count, not a client portrait. |
| Map load | BLOCKED | No client scene |
| Preparation movement | BLOCKED | No client |
| Countdown | PASS | `test_countdown_shows_the_waiting_length` |
| Board aircraft | BLOCKED | No client camera |
| Aircraft camera | BLOCKED | No client |
| Flight route | PASS | `test_plane_flies_along_its_route` |
| Jump available | PASS | `test_request_get_off_plane_in_window` |
| Free fall | PASS | `test_force_drop_enters_parachute_and_sets_fall_phase`. Server sets `parachute` and does not drop twice. |
| Parachute | PASS | `test_choose_parachute_and_glider_only_in_window` |
| Landing | PASS | `test_timed_landing_enters_ground`. Timed fallback sets `ground` and does not land twice. |
| Ground movement after land | PASS | Landing sets stand pose and `GROUND`. `test_change_pose_sets_crouch_prone_and_swim` |
| Match end | PASS | `test_record_match_called_once_on_death`, `test_bot_kill_declares_victory` |
| Return to lobby | PASS | `test_quit_records_once_and_moves_the_flow_to_the_lobby`, `test_apply_lobby_return_invokes_gate_hooks`. Not a client scene. |
| Second match | PASS | `test_second_session_starts_clean_after_end` |
| Ten consecutive matches | PASS | `test_ten_consecutive_sessions_settle_once_each` (10 server sessions). Not 10 phone matches. |

## QA-07 Player gameplay — 14/23

| Case | Status | Evidence |
|------|--------|----------|
| Move | PASS | `test_try_sync_xyz_updates_player_and_zone`. Position report, not a joystick capture. |
| Jump | PASS | `test_request_get_off_plane_in_window` (aircraft). Ground hop is client-side. |
| Crouch | PASS | `test_change_pose_sets_crouch_prone_and_swim` |
| Prone | PASS | Same test, pose 2 |
| Sprint | PASS | Same test, `onTryingToRun` |
| Swim | PASS | Same test, pose 7 |
| Aim | BLOCKED | Client camera |
| Shoot | PASS | `test_hit_uses_equipped_gun_damage` (M4A1 = 41, headshot = 82) |
| Reload | PASS | `test_reload_fills_mag_and_deducts_bag`, `test_reload_reject_without_ammo` |
| Heal | BLOCKED | Handler exists. No gateway test. |
| Armor | PASS | `test_armor_mitigation_reduces_damage` (100 at 0.55 vest → 45) |
| Weapons | PASS | `test_pickup_gun_at_range`, `test_wear_slot_uses_ro059_encoder` |
| Ammo | PASS | `test_empty_magazine_does_not_damage`, `test_partial_ammo_pickup_leaves_remainder` |
| Attachments | BLOCKED | Wear path exists. No integration test. |
| Vehicles | BLOCKED | `WORLD_VEHICLES` off. No test. |
| Doors | PASS | `test_open_known_door_echoes_on_element_open`, `test_close_known_door_echoes_on_element_close` |
| Fall damage | PASS | `test_fatal_fall_ends_match` |
| Stuck position | PASS | `test_stuck_aircraft_stage_is_recorded_and_recovered_once` |
| Terrain collision | BLOCKED | No navmesh |
| Input reject | BLOCKED | No reject path |
| Animation | BLOCKED | Client |
| Camera | BLOCKED | Client |
| Swim to land | BLOCKED | No transition test |

## QA-08 Combat and bots — 12/20

| Case | Status | Evidence |
|------|--------|----------|
| solo_engine 9-bot step stays inside 50 ms | PASS | Prior sample P95 0.204 ms in PREPARATION. Not the Android wire match. |
| Wire-match bots | PASS | `test_spawn_nine_unique_bot_ids_from_solo_fill`, `test_default_keeps_bots_server_side` |
| Loot | PASS | `test_pickup_gun_at_range`, `test_building_pile_spawns_at_land` |
| Damage | PASS | `test_weapon_table_damage_replaces_flat_value` |
| Elimination | PASS | `test_bot_kill_declares_victory`, `test_fatal_fall_ends_match` |
| Safe zone | PASS | `test_zone_client_stages.py` (8 tests) |
| Vehicles in match | BLOCKED | Default off |
| Bot navigation on the wire | PASS | `test_bot_walks_toward_the_safe_circle`, `test_flight_interpolates_instead_of_jumping_to_the_drop` |
| Bot loot | PASS | `test_bot_picks_up_a_nearby_gun` |
| Bot shot | PASS | `test_visible_bot_deals_table_damage_and_spends_a_round`. Hidden bots do not shoot. |
| Friendly fire rules | BLOCKED | Solo only. No squad rule test. |
| Grenade | BLOCKED | No throw test |
| Reload in match | PASS | `test_reload_fills_mag_and_deducts_bag` |
| Armor mitigation | PASS | `test_armor_mitigation_reduces_damage` |
| Knock / DBNO | BLOCKED | Not in this match path |
| Zone damage | PASS | `test_zone_damage_follows_the_stage_cadence_and_kills`, `test_storm_damages_a_bot_without_kill_credit` |
| 29-bot wire match | BLOCKED | Not run |
| 59-bot wire match | BLOCKED | Not run |
| 119-bot wire match | BLOCKED | Not run |
| Bot work off the UDP thread | BLOCKED | Tick cost measured in-process (p95 0.166 ms). Not sampled on the live gate. |

## QA-09 Network synchronization — 6/14

| Case | Status | Evidence |
|------|--------|----------|
| Handshake | BLOCKED | No live socket this pass |
| Entity create | PASS | `test_sample_create_matches_bot_entities_offline_hex`, plane create tests |
| Position sync | PASS | `test_try_sync_implicit_reads_xyz_at_offset_0` |
| Packet loss | BLOCKED | No loss injection on a live socket |
| Reconnect mid-match | BLOCKED | No live session |
| Duplicate client seq on a live socket | BLOCKED | No live socket |
| Latency | PASS | `test_latency_reports_round_trip_in_ms` |
| Ordering | PASS | `test_ordered_sends` |
| AOI | BLOCKED | Interest management not measured |
| Property update | PASS | Circle, hp, and pose property tests |
| Resend storm | BLOCKED | Not generated |
| Two clients | BLOCKED | Not run |
| Capture files | PASS | `test_capture_files_are_off_by_default` |
| Clock skew | BLOCKED | Not measured |

## QA-10 Results and persistence — 8/14

| Case | Status | Evidence |
|------|--------|----------|
| Victory | PASS | `test_bot_kill_declares_victory`, `test_surviving_the_last_circle_is_a_victory` |
| Death | PASS | `test_record_match_called_once_on_death`, `test_zone_damage_follows_the_stage_cadence_and_kills` |
| Quit | PASS | `test_quit_records_once_and_moves_the_flow_to_the_lobby` |
| Placement | PASS | Ten-session test, placement 1. Death placement in results tests. |
| Reward grant | PASS | `test_linked_records_on_ros_server_only` (stubbed link) |
| Match history file | PASS | `test_not_linked_saves_one_local_line` |
| Lobby after results | PASS | `test_apply_lobby_return_invokes_gate_hooks`. Not a client scene. |
| Reward once | PASS | `test_ten_consecutive_sessions_settle_once_each` (one call per session) |
| Restart | BLOCKED | Gateway process was not restarted |
| Reconnect during results | BLOCKED | No live session |
| Season progress | BLOCKED | Not asserted from a match report |
| Mail reward | BLOCKED | Not part of match end |
| Leaderboard | BLOCKED | Not asserted |
| Profile stats | BLOCKED | Link was stubbed. Live profile file was not rewritten. |

## QA-11 Performance and FPS — 3/19

| Case | Status | Evidence |
|------|--------|----------|
| Cached Supply response under 100 ms | PASS | 0.001 ms warm |
| solo_engine tick P95 under 50 ms | PASS | 0.204 ms, 9 bots, 20 ticks |
| Wire bot tick P95 under 50 ms | PASS | 9 bots, 200 ticks: mean 0.139 ms, p95 0.166 ms, max 0.446 ms. Server time, not client FPS. |
| Client average FPS | BLOCKED | adb and ldconsole are not on PATH |
| 1% low FPS | BLOCKED | No frame trace |
| P95 frame time | BLOCKED | No frame trace |
| P99 frame time | BLOCKED | No frame trace |
| Lobby FPS | BLOCKED | No client |
| Supply FPS | BLOCKED | No client |
| Preparation FPS | BLOCKED | No client |
| Aircraft FPS | BLOCKED | No client |
| Free-fall FPS | BLOCKED | No client |
| Combat FPS | BLOCKED | No client |
| Server CPU | BLOCKED | Gate process was not running |
| Server RAM growth | BLOCKED | No soak |
| GPU | BLOCKED | No device |
| Cold client start | BLOCKED | No client |
| API P95 | BLOCKED | API was not called |
| Database P95 | BLOCKED | No database in this process |
| 2-hour soak | BLOCKED | Not run |

## QA-12 Data integrity and security — 3/13

| Case | Status | Evidence |
|------|--------|----------|
| Analytics drops token and password fields | PASS | `test_buffer_drops_oldest_and_strips_secrets` |
| Cert and login key files exist under secrets | PASS | `test_health_sees_resources`, `test_keys_and_certs_prefer_secrets` |
| Duplicate match rewards | PASS | Ten sessions: 10 matches, 10 `record_match` calls. `ended` blocks a second settlement. |
| Account loss | BLOCKED | No restart test of a played session |
| Log secrets | BLOCKED | Live log was not scanned |
| Key file permissions | BLOCKED | Not checked |
| Injection of pickle from a client | BLOCKED | No client |
| Replay of a live purchase | BLOCKED | No client |
| Linked API refusal | BLOCKED | API not called |
| Ban enforcement | BLOCKED | Not exercised |
| Session fixation | BLOCKED | Not exercised |
| Capture file exposure | BLOCKED | Not reviewed this pass |
| Two-process account write | BLOCKED | Not run |
