# Unlock high refresh / Game Optimizing for RoS Dev on Samsung (Note10+ etc.).
# Target: client Match FPS Mode (gateway MATCH_FPS_MODE=on) + device peak up to 120 Hz when panel allows.
. "$PSScriptRoot\adb_common.ps1"

$serial = Resolve-RosSerial -Target phone
if (-not $serial) { throw "Connect phone with USB debugging." }

$pkg = if ($env:ROS_PACKAGE) { $env:ROS_PACKAGE } else { "com.netease.chiji.dev" }
$targetFps = if ($env:TARGET_CLIENT_FPS) { [int]$env:TARGET_CLIENT_FPS } else { 90 }
if ($targetFps -lt 60) { $targetFps = 60 }
if ($targetFps -gt 120) { $targetFps = 120 }

Write-Host "Applying mobile FPS boost for $pkg (target ~${targetFps}) on $serial..." -ForegroundColor Cyan

# Samsung / AOSP peak refresh votes (harmless if panel is 60 Hz only).
& $RosAdb -s $serial shell "settings put system peak_refresh_rate $targetFps" 2>$null | Out-Null
& $RosAdb -s $serial shell "settings put system min_refresh_rate 60" 2>$null | Out-Null
# 1 = adaptive / high on many Samsung builds; 0 = standard 60.
& $RosAdb -s $serial shell "settings put secure refresh_rate_mode 1" 2>$null | Out-Null

# Prefer performance game mode when the platform supports it (API 31+).
& $RosAdb -s $serial shell "cmd game mode --user 0 $pkg performance" 2>$null | Out-Null
& $RosAdb -s $serial shell "cmd game set --user 0 $pkg mode performance" 2>$null | Out-Null

# Keep screen awake while USB debugging (stable capture during FPS tests).
& $RosAdb -s $serial shell "settings put global stay_on_while_plugged_in 3" 2>$null | Out-Null

Write-Host "peak_refresh_rate=$( & $RosAdb -s $serial shell settings get system peak_refresh_rate )"
Write-Host "refresh_rate_mode=$( & $RosAdb -s $serial shell settings get secure refresh_rate_mode )"
Write-Host "Done. In-game: enable Match FPS / High frame rate if the toggle appears. Gateway MATCH_FPS_MODE=on answers it." -ForegroundColor Green
