#!/usr/bin/env bash
# ===== RoS private server config (edit or export before start.sh) =====
# Public / LAN IP players use as DNS + game host (must match server list).
: "${ROS_PC_IP:=127.0.0.1}"

# Fixed lobby test account. Empty = real new-player character screen.
: "${TEST_ACCOUNT_NAME:=}"

# Working lobby route defaults (see config.cmd).
: "${REPLY_VARIANT:=24}"
: "${CBP_TYPE:=41}"
: "${CBP_PROPS:=account}"
: "${SWITCH_TO:=athlete}"
: "${AUTO_TRANSITION_HALL:=on}"
: "${TRANSITION_DELAY:=3}"
: "${HALL_DELAY:=3}"
: "${ATHLETE_CELL:=off}"
: "${TRANSITION_RESET:=off}"
: "${LEAVE_OLD_AVATAR:=off}"
: "${METHOD_BASE:=0x80}"
: "${METHOD_EXT:=byte}"
: "${UNLOCK_ALL:=off}"
: "${HALL_HEARTBEAT:=0}"
: "${FRAG_BODY:=700}"
: "${GAME_DATE:=2022-04-20 12:00:00}"
: "${LOBBY_SWITCHES_OFF:=SysEnableHuiliuRecallSystem,EnableRecallPlayer,EnableNewRecallPlayer}"
: "${SUPPLY_CATALOG_AT_LOGIN:=1}"
: "${SUPPLY_CLEAR_WEEKLY_FLAGS:=1}"
: "${GATEWAY_PRIVATE_TOPUP:=on}"
: "${GATEWAY_FREE_BRAVE_BOOK_PASS:=on}"
: "${GATEWAY_CURRENT_SEASON:=21}"
: "${BATTLE_SPACE:=off}"

# Link to FastAPI (also readable from bigworld_gateway/.env).
: "${ROS_API_URL:=http://127.0.0.1:8000}"
: "${ROS_API_TIMEOUT:=2}"
# GATEWAY_API_KEY must match RoS_Server; empty disables the link.
: "${GATEWAY_API_KEY:=}"

# Public server list file name under server/real/ (optional).
: "${SERVER_LIST_FILE:=server_list_ad.public.txt}"

export ROS_PC_IP TEST_ACCOUNT_NAME REPLY_VARIANT CBP_TYPE CBP_PROPS SWITCH_TO
export AUTO_TRANSITION_HALL TRANSITION_DELAY HALL_DELAY ATHLETE_CELL TRANSITION_RESET
export LEAVE_OLD_AVATAR METHOD_BASE METHOD_EXT UNLOCK_ALL HALL_HEARTBEAT FRAG_BODY
export GAME_DATE LOBBY_SWITCHES_OFF SUPPLY_CATALOG_AT_LOGIN SUPPLY_CLEAR_WEEKLY_FLAGS
export GATEWAY_PRIVATE_TOPUP GATEWAY_FREE_BRAVE_BOOK_PASS GATEWAY_CURRENT_SEASON BATTLE_SPACE
export ROS_API_URL ROS_API_TIMEOUT GATEWAY_API_KEY SERVER_LIST_FILE
