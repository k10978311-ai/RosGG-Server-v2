# Note10+ (2280x1080 landscape): close Events, tap PLAY, wait for BaseApp login.
# Usage: .\adb_auto_play.ps1 [-Serial R3CM90BCXGJ]
param(
  [string]$Serial = "R3CM90BCXGJ",
  [string]$Package = "com.netease.chiji.dev",
  [string]$Adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Adb)) { throw "adb not found: $Adb" }

& $Adb -s $Serial shell "input keyevent KEYCODE_WAKEUP" | Out-Null
& $Adb -s $Serial shell "am force-stop $Package" | Out-Null
Start-Sleep 1
& $Adb -s $Serial shell "monkey -p $Package -c android.intent.category.LAUNCHER 1" | Out-Null
Write-Host "launched $Package"
Start-Sleep 16

# Events X (landscape), then BACK, then PLAY (700,1800 triggered LOGIN live 2026-12-01)
& $Adb -s $Serial shell "input tap 1580 185" | Out-Null
Start-Sleep 1
& $Adb -s $Serial shell "input keyevent KEYCODE_BACK" | Out-Null
Start-Sleep 1
foreach ($t in @(@(700, 1800), @(920, 1140), @(1140, 920))) {
  Write-Host "PLAY tap $($t[0]),$($t[1])"
  & $Adb -s $Serial shell "input tap $($t[0]) $($t[1])" | Out-Null
  Start-Sleep 3
}
Write-Host "done — wait ~40s for enterHall (hall Scene may still stick on PLAY)"
