#!/bin/bash
# ============================================================
# ThinkOS - macOS launcher (stop)
# ============================================================
set -u

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDF="${APP_DIR}/server/javis.pid"
PORT="${JAVIS_PORT:-7787}"

# Only a server that runs from THIS folder is ours. A Javis OS install can live on the same Mac, and after a reboot the
# number in the pid file can belong to any program.
ROOT_DIR="$(cd "${APP_DIR}" && pwd -P)"
is_ours() {
  local cwd
  cwd="$(lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  [ "${cwd}" = "${ROOT_DIR}/server" ] || [ "${cwd}" = "${ROOT_DIR}" ]
}

if [ -f "${PIDF}" ]; then
  pid="$(cat "${PIDF}")"
  is_ours "${pid}" && kill "${pid}" 2>/dev/null
  rm -f "${PIDF}"
fi
# No pid file (started by launchd or install.sh): the listener on the port.
for pid in $(lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null); do
  if is_ours "${pid}"; then
    kill "${pid}" 2>/dev/null || true
  else
    echo "Port ${PORT} belongs to another program (PID ${pid}), left running."
  fi
done
echo "ThinkOS stopped."
