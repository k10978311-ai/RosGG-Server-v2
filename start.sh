#!/usr/bin/env bash
# Starts DNS + game gateway on Linux. Prefer systemd units on a VPS:
#   sudo systemctl enable --now ros-gateway-dns ros-gateway
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT}"

# shellcheck source=config.sh
source "${ROOT}/config.sh"

if [[ -f "${ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT}/.env"
  set +a
fi

mkdir -p "${ROOT}/logs"
PY="${ROOT}/../.venv/bin/python"
if [[ ! -x "${PY}" ]]; then
  PY="${ROOT}/.venv/bin/python"
fi
if [[ ! -x "${PY}" ]]; then
  PY="$(command -v python3)"
fi

cd "${ROOT}/server"
nohup "${PY}" -u dns_server.py >>"${ROOT}/logs/dns.log" 2>>"${ROOT}/logs/dns_err.log" &
echo $! >"${ROOT}/logs/dns.pid"
nohup "${PY}" -u ros_server.py >>"${ROOT}/logs/server.log" 2>>"${ROOT}/logs/server_err.log" &
echo $! >"${ROOT}/logs/server.pid"

echo "Gateway starting on ${ROS_PC_IP} (UDP/TCP 25000, DNS 53, HTTP 80, HTTPS 443, SDK 8080)."
echo "Logs: ${ROOT}/logs/  API link: ${ROS_API_URL} (key set: $([ -n "${GATEWAY_API_KEY}" ] && echo yes || echo no))"
