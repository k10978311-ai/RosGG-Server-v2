@echo off
rem Starts DNS + game gateway. Logs: runtime\logs\  (stop with stop.cmd)
setlocal
cd /d %~dp0
call "%~dp0config.cmd"
if not exist runtime\logs mkdir runtime\logs
set PY=%~dp0..\.venv\Scripts\python.exe
if not exist "%PY%" set PY=%~dp0.venv\Scripts\python.exe
if not exist "%PY%" set PY=python
set PYTHONPATH=%~dp0server
start "ros_dns" /b cmd /c ""%PY%" -u -m network.dns.server > runtime\logs\dns.log 2> runtime\logs\dns_err.log"
start "ros_gateway" /b cmd /c ""%PY%" -u main.py > runtime\logs\server.log 2> runtime\logs\server_err.log"
echo Gateway starting on %ROS_PC_IP% (UDP/TCP 25000 and 20001, DNS 53, HTTP 80, HTTPS 443). Logs: runtime\logs\
