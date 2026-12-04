@echo off
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match '-u main.py|network.dns.server|dns_server.py|ros_server.py|run_configured.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Stopped.
