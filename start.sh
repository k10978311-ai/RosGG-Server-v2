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

mkdir -p "${ROOT}/runtime/logs"
PY="${ROOT}/../.venv/bin/python"
if [[ ! -x "${PY}" ]]; then
  PY="${ROOT}/.venv/bin/python"
fi
if [[ ! -x "${PY}" ]]; then
  PY="$(command -v python3)"
fi

export PYTHONPATH="${ROOT}/server${PYTHONPATH:+:${PYTHONPATH}}"
nohup "${PY}" -u -m network.dns.server >>"${ROOT}/runtime/logs/dns.log" 2>>"${ROOT}/runtime/logs/dns_err.log" &
echo $! >"${ROOT}/runtime/logs/dns.pid"
nohup "${PY}" -u "${ROOT}/main.py" >>"${ROOT}/runtime/logs/server.log" 2>>"${ROOT}/runtime/logs/server_err.log" &
echo $! >"${ROOT}/runtime/logs/server.pid"

echo "Gateway starting on ${ROS_PC_IP} (UDP/TCP 25000 and 20001, DNS 53, HTTP 80, HTTPS 443, SDK 8080)."
echo "Logs: ${ROOT}/runtime/logs/  API link: ${ROS_API_URL} (key set: $([ -n "${GATEWAY_API_KEY}" ] && echo yes || echo no))"
