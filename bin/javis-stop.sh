#!/bin/bash
# ============================================================
# ThinkOS - macOS launcher (stop)
# ============================================================
set -u

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDF="${APP_DIR}/server/javis.pid"
PORT="${JAVIS_PORT:-7787}"

if [ -f "${PIDF}" ]; then
  kill "$(cat "${PIDF}")" 2>/dev/null
  rm -f "${PIDF}"
fi
# No pid file (started by launchd or install.sh): stop the listener on the port, but only when it runs from THIS
# folder. A Javis OS install or any other program on the port is left alone.
HERE="$(cd "${APP_DIR}/server" && pwd -P)"
for pid in $(lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null); do
  cwd="$(lsof -a -p "${pid}" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  if [ "${cwd}" = "${HERE}" ]; then
    kill "${pid}" 2>/dev/null || true
  else
    echo "Port ${PORT} belongs to another program (PID ${pid}), left running."
  fi
done
echo "ThinkOS stopped."
