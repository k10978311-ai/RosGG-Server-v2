#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOGS="${ROOT}/runtime/logs"

stop_pidfile() {
  local file="$1"
  if [[ -f "${file}" ]]; then
    local pid
    pid="$(cat "${file}")"
    if kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      sleep 0.5
      kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${file}"
  fi
}

stop_pidfile "${LOGS}/dns.pid"
stop_pidfile "${LOGS}/server.pid"

# Fallback: match by script name (dev machines without pid files).
pkill -f 'network.dns.server' 2>/dev/null || true
pkill -f 'dns_server.py' 2>/dev/null || true
pkill -f 'bigworld_gateway/main.py' 2>/dev/null || true
pkill -f 'bigworld_gateway\\main.py' 2>/dev/null || true
pkill -f 'ros_server.py' 2>/dev/null || true
echo "Stopped."
