@echo off
rem ===== RoS private server config (edit this) =====
rem LAN IP of this PC (must match what the phone/emulator uses as DNS + game server)
if "%ROS_PC_IP%"=="" set ROS_PC_IP=192.168.180.137
rem Strip accidental trailing spaces from parent shells / env files
set "ROS_PC_IP=%ROS_PC_IP: =%"
rem Fixed lobby test account. Leave EMPTY for real new-player behaviour: a new device account
rem gets the in-game character screen (normal male/female human, starter outfit, no hero).
rem Set it (e.g. TestPlayer) only to skip that screen for quick tests.
if "%TEST_ACCOUNT_NAME%"=="" set TEST_ACCOUNT_NAME=
rem Server behaviour (working lobby route: base-only Athlete, method ids 0x80)
set REPLY_VARIANT=24
set CBP_TYPE=41
set CBP_PROPS=account
set SWITCH_TO=athlete
set AUTO_TRANSITION_HALL=on
set TRANSITION_DELAY=3
set HALL_DELAY=3
set ATHLETE_CELL=off
set TRANSITION_RESET=off
set LEAVE_OLD_AVATAR=off
set METHOD_BASE=0x80
set METHOD_EXT=byte
rem Phone/Note10+: Scene registers after Level stall; short settle sent enterHall too early (stays on PLAY).
rem Verified hang: ACKs resume before Scene exists; need long settle + retry (PHONE_SETUP.md).
rem PEER_TIMEOUT must exceed hall Level stall (~45-90s) or keepalive stops and enterHall never sends.
if "%HALL_GATE_SETTLE%"=="" set HALL_GATE_SETTLE=25
if "%HALL_GATE_MAX%"=="" set HALL_GATE_MAX=120
if "%HALL_GATE_BUSY%"=="" set HALL_GATE_BUSY=1.0
if "%HALL_ENTER_RETRY%"=="" set HALL_ENTER_RETRY=20
if "%PEER_TIMEOUT%"=="" set PEER_TIMEOUT=180
rem Two clients at once (LDPlayer + phone): unique gives each login its own sessionKey, so each
rem BaseApp login finds its own Blowfish key. fixed (0x11223344 for everyone) until checked in-game.
if "%SESSION_U32_MODE%"=="" set SESSION_U32_MODE=fixed
rem Dev trigger files (trigger_*.txt) and the battle wire hot reload are polled every N seconds.
if "%TRIGGER_POLL%"=="" set TRIGGER_POLL=0.25
rem Keep False so login popups do not stack on a slow Scene load.
if "%HALL_POPUPS%"=="" set HALL_POPUPS=off
rem --- phone/session stability (verified 2026-11-18) ---
rem 6023 individual item-add calls freeze Depot/inventory on the client main thread.
rem Keep off for playable hall. Prefer granting a small skin set via API, not unlock-all.
set UNLOCK_ALL=off
rem server heartbeat packets caused REASON_CORRUPTED_PACKET relog loops; keep off
set HALL_HEARTBEAT=0
set FRAG_BODY=700
rem --- lobby date (2026-11-19) ---
rem Game data ends in 2022: the server clock runs from GAME_DATE. LDPlayer's own date is set to
rem 2022-04-20 too (setup_emulator.ps1 after each cold start).
if "%GAME_DATE%"=="" set GAME_DATE=2022-04-20 12:00:00
rem Monthly Supreme stays on. The phone uses common/supplement_utils.nxs, so a 2026 clock still finds the box.
rem Add SysEnableMonthSupply here only to hide the page. SUPPLY_ENABLE_MONTH_SUPPLY=on removes that name.
rem EnableEntertainScore OFF: the result screen's Exit / Next otherwise open a panel the gateway has no data for.
set LOBBY_SWITCHES_OFF=EnableEntertainScore
rem Lobby activity row (Carnival, Monthly Offer, Recruit Guide) is hidden by the loose
rem script ui/main/UIMainActivityEntrance.nxs, the same way the ROS 2.0 path banner is hidden.
if "%HIDE_LOBBY_ACTIVITIES%"=="" set HIDE_LOBBY_ACTIVITIES=on
if "%SUPPLY_ENABLE_MONTH_SUPPLY%"=="" set SUPPLY_ENABLE_MONTH_SUPPLY=on
rem Supply: LDPlayer primary profile can use full catalogue at login (Looks tab / preview).
rem Phone/Note10+: MUST stay off — large catalog causes BASEAPP RESEND + stuck PLAY spinner.
rem Do not set SUPPLY_PREACK_WEEKLY_PUSH=1 (stores Supreme box 9778 and pins the wrong banner).
set SUPPLY_CATALOG_AT_LOGIN=off
set SUPPLY_CLEAR_WEEKLY_FLAGS=1
set PUSH_APPEARANCE_AFTER_HALL=off
set PORTRAIT_SYNC=off
set DAILY_ACTIVITY_SYNC=on
rem Starting supply currencies when the account has none saved. Supreme costs 1 of currency 214.
if "%ATHLETE_SEED_TICKETS%"=="" set ATHLETE_SEED_TICKETS=20
rem Daily sign-in: the stored claim time/level go out before enterHall (2 INT32 calls), so the popup
rem shows once per day. off = the popup comes back at every login.
if "%SIGNIN_SYNC%"=="" set SIGNIN_SYNC=on
set APPEARANCE_PUSH=
rem Bare hero until hall loads (worn skins can hang ModelDisplayUtils on Dev client).
set STARTER_WEAR_MALE=off
set STARTER_WEAR_FEMALE=off
rem normal = live rules. development / testing may set explicit overrides; they are not loaded automatically.
if "%ROS_ENV%"=="" set ROS_ENV=normal
rem Sandbox top-up only (no real USD / mpay). Set off for check/limit replies without granting diamonds.
if "%GATEWAY_PRIVATE_TOPUP%"=="" set GATEWAY_PRIVATE_TOPUP=on
rem Brave Book pass is not free unless this is set on. Diamond cost: GATEWAY_BRAVE_BOOK_PASS_DIAMONDS.
if "%GATEWAY_FREE_BRAVE_BOOK_PASS%"=="" set GATEWAY_FREE_BRAVE_BOOK_PASS=off
if "%GATEWAY_CURRENT_SEASON%"=="" set GATEWAY_CURRENT_SEASON=21
rem Match modules (space/plane/jump/zone/props) own entity creation; disable legacy spacet / FLIGHT_STEPS.
if "%BATTLE_SPACE%"=="" set BATTLE_SPACE=off
if "%BATTLE_FLIGHT%"=="" set BATTLE_FLIGHT=off
if "%AUTO_BOARD%"=="" set AUTO_BOARD=off
if "%FLIGHT_AUTO_RELEASE%"=="" set FLIGHT_AUTO_RELEASE=off
rem Solo Stage C (GAMEPLAY restore): 1 human + 9 bots. Scale up only after combat/AI VERIFIED.
if "%SOLO_HUMAN_COUNT%"=="" set SOLO_HUMAN_COUNT=1
if "%SOLO_BOT_COUNT%"=="" set SOLO_BOT_COUNT=9
if "%SOLO_WARMUP_SECONDS%"=="" set SOLO_WARMUP_SECONDS=30
if "%SPACE_ALIVE_NUM%"=="" set SPACE_ALIVE_NUM=10
rem Driveable LandCar after landing (battle/vehicles/world_vehicles.py). Uses outfit vehicle skin.
rem 2026-12-02 OFF: on the Note10+ (build 617289) the LandCar create (26000, char 115501, tps 1) made the
rem client log "'LandCar' object has no attribute 'prerequisiteReady'" every frame (4,829x in 80 s) and the
rem player could no longer move or pick up loot. Cause not proven; see docs/LOBBY_FINDINGS.md 2026-12-02 (lane 5).
if "%WORLD_VEHICLES%"=="" set WORLD_VEHICLES=off
rem Keep hall/match clothing + gun/vehicle/item skins on BattleGroundAvatar (default on).
if "%OUTFIT_IN_MATCH%"=="" set OUTFIT_IN_MATCH=on
rem High FPS path: canMatchFPSMode + battle fpsMode (client 60–120 when device allows).
if "%MATCH_FPS_MODE%"=="" set MATCH_FPS_MODE=on
rem Fewer ground props per cluster on a phone.
if "%MOBILE_PERF%"=="" set MOBILE_PERF=on
rem Off again: 2026-12-02 on the Note10+ the client still crashed (NativeCrashCallback) right after the
rem 9 Robot creates with hero bodies 10002/10006 (seq 102-110, never ACKed). Client log before the crash:
rem "SequenceDataType::createFromStream: Invalid size on stream: 1107623936" -> the Robot property stream
rem is misread, so it is the create layout, not the zombie body. Bots stay server-side until that is fixed.
if "%BOT_CLIENT_ENTITIES%"=="" set BOT_CLIENT_ENTITIES=off
if "%TARGET_CLIENT_FPS%"=="" set TARGET_CLIENT_FPS=90
