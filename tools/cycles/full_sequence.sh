#!/usr/bin/env bash
# One full match transition on LDPlayer, checked step by step (docs/GAMEPLAY_TRANSITION_TEST.md):
# relaunch -> title -> lobby -> START -> preparation island -> countdown -> aircraft boarding -> flight
# -> manual Jump -> free fall -> parachute (button) -> landing -> ground loot.
#
#   bash tools/cycles/full_sequence.sh <run-name>             # gateway must already be running
#   PROBE_WARMUP=client/frida/payloads/<p>.py bash tools/cycles/full_sequence.sh run1
#
# Taps happen only on a screen tools/cycles/screen_state.py recognises (the Supply screen has DRAW 10x
# where the lobby has START). Takes and releases the LDPlayer lock. Output: logs/checklist/runs_full/<run>/
cd "$(dirname "$0")/../.."
RUN=${1:-run}; O=logs/checklist/runs_full/$RUN; mkdir -p "$O"
A="${ADB:-/c/LDPlayer/LDPlayer9/adb.exe} -s ${ADB_SERIAL:-emulator-5554}"
PY=${PY:-../.venv/Scripts/python.exe}
export MSYS_NO_PATHCONV=1
LOG=logs/server.log; RES=$O/result.txt; : > "$RES"
log(){ echo "[$(date +%T)] $*" | tee -a "$RES"; }
shot(){ $A exec-out screencap -p > "$O/$1.png"; }
state(){ shot _state; $PY -I tools/cycles/screen_state.py "$O/_state.png" | cut -d' ' -f1; }
seen(){ sed -n "$N0,\$p" $LOG | grep -q "$1"; }
wait_for(){ local pat=$1 secs=$2; for _ in $(seq 1 $((secs / 2))); do seen "$pat" && return 0; sleep 2; done; return 1; }
check(){ if seen "$2"; then log "PASS $1"; else log "FAIL $1 (no '$2')"; fi; }

powershell -NoProfile -File tools/ldplayer_lock.ps1 acquire -Owner full_sequence -Task "$RUN" >/dev/null || { echo "LDPlayer locked"; exit 1; }
trap 'powershell -NoProfile -File tools/ldplayer_lock.ps1 release -Owner full_sequence >/dev/null' EXIT

N0=$(wc -l < $LOG)
$A shell am force-stop com.netease.chiji; $A logcat -c
$A shell monkey -p com.netease.chiji -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
log "launch"
wait_for 'notice_pc_hw\|server_list_ad' 120 && log "menu HTTP" || log "FAIL menu HTTP"
for _ in $(seq 1 60); do                         # title / events popup -> PLAY -> lobby
  seen 'queryAvailableActivity' && break
  case $(state) in
    events) $A shell input tap 1536 90 ;;
    title)  $A shell input tap 790 655 ;;
  esac
  sleep 5
done
check "login + lobby data" 'queryAvailableActivity'
for _ in $(seq 1 30); do                         # lobby (close the weekly Supply push) -> START
  case $(state) in
    lobby)  N0=$(wc -l < $LOG); $A shell input tap 1280 805; log "START"; break ;;
    supply) $A shell input tap 150 35 ;;
  esac
  sleep 5
done
wait_for 'matchBattleGround' 30 && log "PASS matchmaking" || { log "FAIL matchmaking"; exit 1; }
wait_for 'match start' 300; check "loading -> in world" 'match start'
wait_for 'stage -> waiting' 20; check "preparation island (waiting)" 'stage -> waiting'
sleep 12; shot 1_island
grep -E 'battle spawn' $LOG | tail -1 | tee -a "$RES"
if [ -n "$PROBE_WARMUP" ]; then
  $A shell "su -c 'nohup /data/local/tmp/frida-server >/dev/null 2>&1 &'"; sleep 3
  PY=$PY bash tools/probe.sh "$PROBE_WARMUP" "$O/probe_warmup.log" >/dev/null
  $A shell "su -c 'pkill -f frida-server'" >/dev/null
  log "probe -> $O/probe_warmup.log"
fi
if [ -n "$STOP_AFTER_ISLAND" ]; then
  sleep 20; shot 1b_island
  pidof_game=$($A shell pidof com.netease.chiji | tr -d '
')
  [ -n "$pidof_game" ] && log "PASS client alive after island" || log "FAIL client died on the island"
  exit 0
fi
wait_for 'stage -> aircraft' 120; check "countdown -> aircraft" 'stage -> aircraft'
wait_for 'plane board' 20; check "boarding (planeID sent)" 'plane board'
sleep 8; shot 2_boarded
wait_for 'inJumpArea=1' 40; check "jump window open" 'inJumpArea=1'
sleep 15; shot 3_flight
$A shell input tap 1275 685; sleep 1; $A shell input tap 1275 685
wait_for 'leave plane reason=request' 10 && log "PASS manual jump" || log "FAIL manual jump (see leave plane reason)"
sleep 4; shot 4_freefall
if [ -n "$PROBE_FREEFALL" ]; then
  $A shell "su -c 'nohup /data/local/tmp/frida-server >/dev/null 2>&1 &'"; sleep 3
  PY=$PY bash tools/probe.sh "$PROBE_FREEFALL" "$O/probe_freefall.log" >/dev/null
  $A shell "su -c 'pkill -f frida-server'" >/dev/null
  log "probe -> $O/probe_freefall.log"
fi
opened=0
for _ in $(seq 1 90); do
  if [ $opened = 0 ] && seen 'fallPhase 4'; then $A shell input tap 1275 685; sleep 3; shot 5_parachute; opened=1; fi
  seen 'jump landed' && break; sleep 2
done
check "parachute opened (changeFallPhase 5)" 'changeFallPhase(5)'
check "landing" 'jump landed (client position'
sleep 8; shot 6_landed
check "ground loot generated" 'generated loot'
check "zone after landing" 'zone stage 1'
sed -n "$N0,\$p" $LOG | grep -E 'stage -> |plane board|leave plane|jump landed|bots module spawn' >> "$RES"
$A logcat -d -v time 2>/dev/null | grep '<SCRIPT>' | grep -E 'Error|Traceback' | sed -E 's/^.*\): //' \
  | sort | uniq -c | sort -rn | head -15 > "$O/client_errors.txt"
log "done: $(grep -c '^.*PASS' "$RES") PASS, $(grep -c '^.*FAIL' "$RES") FAIL"
