#!/bin/bash
# ============================================================
# ThinkOS - macOS launcher (stop)
# ============================================================
set -u

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
. "${APP_DIR}/bin/stop-lib.sh"

# By the pid file of javis-start.sh, by the port (started by launchd or install.sh) and by the lock of the data folder.
thinkos_stop "${APP_DIR}" "${JAVIS_PORT:-7787}" || exit 1
rm -f "${APP_DIR}/server/javis.pid"
echo "ThinkOS stopped."
