#!/usr/bin/env bash
# ============================================================================
# ThinkOS - cập nhật lên bản mới nhất của kênh cập nhật (THINKOS_UPDATE_REPO=chủ/kho trên GitHub, đặt trong .env).
#   ./update.sh            (tự nhận Docker hay native)
#   ./update.sh docker     (ép chế độ Docker)
#   ./update.sh native     (ép chế độ native/systemd)
# ============================================================================
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
MODE="${1:-auto}"
SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"

# Tên bản ThinkOS Ở THƯ MỤC NÀY. Nhiều bản trên cùng VPS thì mỗi bản một .env riêng; không đọc
# .env ở đây thì `./update.sh` của bản này đi restart container/dịch vụ của bản khác.
if [ -z "${JAVIS_NAME:-}" ] && [ -f .env ]; then
  JAVIS_NAME="$(sed -n 's/^[[:space:]]*JAVIS_NAME[[:space:]]*=[[:space:]]*//p' .env | tail -1)"
fi
NAME="${JAVIS_NAME:-javis}"          # the container (docker-compose.yml)
SERVICE="${JAVIS_NAME:-thinkos}"     # the systemd service (install.sh); "javis" may be a Javis OS install

# The release channel: the same setting and the same checks as server/release_channel.py. Without one this script
# stops here, before any git, network or Docker call. The upstream author's repositories are refused: merging that
# code would overwrite ThinkOS.
if [ -z "${THINKOS_UPDATE_REPO:-}" ] && [ -f .env ]; then
  THINKOS_UPDATE_REPO="$(sed -n 's/^[[:space:]]*THINKOS_UPDATE_REPO[[:space:]]*=[[:space:]]*//p' .env | tail -1 | tr -d "\"'\r" | sed 's/[[:space:]]*$//')"
fi
REPO="${THINKOS_UPDATE_REPO:-}"
if ! printf '%s\n' "$REPO" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$' \
   || printf '%s\n' "$REPO" | grep -Eiq '^blogminhquy/|\.\.|\.$|\.git$'; then
  echo "[!] Chưa cấu hình kênh cập nhật, không có gì thay đổi. Đặt THINKOS_UPDATE_REPO=chủ/kho trong .env rồi chạy lại."
  echo "[!] No update channel configured, nothing was changed. Set THINKOS_UPDATE_REPO=owner/repository in .env and run again."
  exit 1
fi

# A root install runs ThinkOS as a regular account that owns this whole folder (install.sh, 2026-11-12). Root then pulls
# and installs AS that account: git refuses a repository owned by someone else, and files left owned by root would
# lock the service out of its own folder. Only when the folder, .git and .venv all belong to the same account: a
# `sudo ./install.sh` inside someone's clone left a root-owned .venv, and that install keeps updating as root.
AS_OWNER=""
if [ "$(id -u)" -eq 0 ] && command -v runuser >/dev/null 2>&1; then
  OWNER="$(stat -c %U . 2>/dev/null || echo root)"
  for f in .git .venv; do
    if [ -e "$f" ] && [ "$(stat -c %U "$f" 2>/dev/null || echo root)" != "$OWNER" ]; then OWNER=root; fi
  done
  OWNER_HOME="$(getent passwd "$OWNER" 2>/dev/null | cut -d: -f6)"
  if [ "$OWNER" != "root" ] && [ -n "$OWNER_HOME" ]; then
    AS_OWNER="runuser -u $OWNER -- env HOME=$OWNER_HOME USER=$OWNER LOGNAME=$OWNER"
    echo "==> This install belongs to the account '$OWNER': updating its files as that account."
  fi
fi

echo "==> Pulling the latest code from github.com/$REPO..."
# By address, not from `origin`: an old clone's origin may still be the upstream project.
$AS_OWNER git fetch "https://github.com/$REPO.git" main
NEW="$($AS_OWNER git rev-parse FETCH_HEAD)"

is_docker() {
  command -v docker >/dev/null 2>&1 && [ -f docker-compose.yml ] && \
  docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$NAME" && \
  [ "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$NAME" 2>/dev/null)" = "$PWD" ]
}

if [ "$MODE" = "docker" ] || { [ "$MODE" = "auto" ] && is_docker; }; then MODE=docker; else MODE=native; fi

# The Rust server of the new version is made from a copy of its source, before anything here changes: compiling can take
# many minutes, and the server that runs must not meet files of two versions meanwhile. Nothing uses the new program
# before the merge below, and the one from before stays in rust-bin/.
if [ "$MODE" = "native" ] && $AS_OWNER git merge-base --is-ancestor HEAD "$NEW"; then
  . bin/rust-lib.sh
  if thinkos_wants_rust "$PWD"; then
    if command -v systemctl >/dev/null 2>&1 && systemctl cat "$SERVICE" 2>/dev/null | grep '^ExecStart=.*uvicorn' >/dev/null; then
      echo "[!] Dịch vụ $SERVICE còn theo kiểu cũ nên vẫn chạy Python. Chạy lại ./install.sh một lần để dùng Rust."
      echo "[!] The service $SERVICE still has its old form and runs Python. Run ./install.sh once to use Rust."
    else
      echo "==> Getting the Rust server for the new version (compiling it can take many minutes)..."
      if ! thinkos_rust_next "$PWD" "$NEW" $AS_OWNER; then
        echo "[!] Chưa có máy chủ Rust cho bản này, ThinkOS sẽ chạy bằng Python. Chạy lại ./update.sh để thử lại."
        echo "[!] No Rust server for this version yet, ThinkOS starts with Python. Run ./update.sh again to retry."
      fi
    fi
  fi
fi

$AS_OWNER git merge --ff-only "$NEW"

if [ "$MODE" = "docker" ]; then
  echo "==> Docker → building the new image from this source and restarting..."
  # Đang bật HTTPS (Caddy)? Giữ nguyên override để cập nhật KHÔNG gỡ mất Caddy.
  HTTPS_ARGS=""
  if docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$NAME-caddy"; then
    HTTPS_ARGS="-f docker-compose.yml -f docker-compose.https.yml"
    echo "==> Caddy (HTTPS) detected → keeping the HTTPS setup."
  fi
  # Đứng sau proxy dùng chung (nhiều bản, mỗi bản một tên miền) thì giữ luôn override multi,
  # không thì lượt cập nhật này gỡ mất nhãn Caddy và bản đó rơi khỏi proxy.
  if [ -f docker-compose.multi.yml ] && docker network inspect javis-web >/dev/null 2>&1; then
    HTTPS_ARGS="-f docker-compose.yml -f docker-compose.multi.yml"
    echo "==> Shared proxy (javis-web) detected → keeping the multi-instance setup."
  fi
  # Đã mở cổng 8000 cho đăng nhập Google Workspace (docker-compose.google.yml, issue #855)? Giữ lại.
  if [ -f docker-compose.google.yml ] && docker port "$NAME" 8000 >/dev/null 2>&1; then
    HTTPS_ARGS="${HTTPS_ARGS:--f docker-compose.yml} -f docker-compose.google.yml"
    echo "==> Google sign-in port (8000) detected → keeping it."
  fi
  docker compose $HTTPS_ARGS build javis
  docker compose $HTTPS_ARGS up -d
  echo "==> Done. Follow the logs:  docker compose logs -f"
else
  echo "==> Native → updating Python libraries and restarting the service..."
  [ -d .venv ] && $AS_OWNER ./.venv/bin/pip install -r requirements.txt -q || true
  # Updating Python alone leaves the ChatGPT model catalog on an old Codex CLI.
  if command -v npm >/dev/null 2>&1; then
    if ! npm install -g @openai/codex@latest && ! $SUDO npm install -g @openai/codex@latest; then
      echo "[!] Could not update Codex; the ChatGPT model list may be out of date."
    fi
  else
    echo "[!] npm not found; update Codex by hand to get the newest ChatGPT models."
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files 2>/dev/null | grep -q "^$SERVICE\.service"; then
    $SUDO systemctl restart "$SERVICE"
    echo "==> Restarted. Follow the logs:  journalctl -u $SERVICE -f"
  elif [ "$(uname)" = "Darwin" ] && \
       launchctl print "gui/$(id -u)/${JAVIS_LAUNCHD_LABEL:-vn.thinkingschool.thinkos}" >/dev/null 2>&1; then
    # Mac chạy dưới launchd (KeepAlive): kill PID rồi tự chạy nohup là đua bind cổng với bản
    # launchd respawn ([Errno 48], vụ 14/08/2026). Để launchd tự đổi ca bằng kickstart -k.
    TARGET="gui/$(id -u)/${JAVIS_LAUNCHD_LABEL:-vn.thinkingschool.thinkos}"
    echo "==> launchd ($TARGET) detected → kickstart -k..."
    launchctl kickstart -k "$TARGET"
    echo "==> Asked launchd to restart ThinkOS. Logs: server/javis.log"
  else
    # Mac / Linux không systemd: kill tiến trình đang giữ cổng rồi chạy lại nền (như install.sh)
    PORT="${JAVIS_PORT:-7787}"
    . bin/stop-lib.sh
    # Something that cannot be ended keeps the data folder: a new server would only give up after a minute.
    thinkos_stop "$(pwd -P)" "$PORT" || exit 1
    if [ -n "$AS_OWNER" ]; then
      # As in install.sh: setsid keeps runuser (the server's parent) out of this terminal's session, and the log
      # redirect sits inside the owner's own shell so javis.log is not left owned by root.
      DETACH=""; command -v setsid >/dev/null 2>&1 && DETACH="setsid"
      ( cd server && export JAVIS_STATE_DIR="$PWD" && exec $DETACH $AS_OWNER bash -c \
          'exec nohup ../.venv/bin/python launch.py --host "$0" --port "$1" > javis.log 2>&1' \
          "${JAVIS_HOST:-127.0.0.1}" "$PORT" ) </dev/null >/dev/null 2>&1 &
    else
      ( cd server && JAVIS_STATE_DIR="$PWD" nohup ../.venv/bin/python launch.py \
          --host "${JAVIS_HOST:-127.0.0.1}" --port "$PORT" > javis.log 2>&1 & )
    fi
    echo "==> Restarted (nohup). Logs: server/javis.log"
  fi
fi
