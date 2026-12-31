#!/bin/bash
# ============================================================
# ThinkOS.app (the one inside ThinkOS-macOS.zip, or a .dmg built on a Mac) - what a double-click runs.
#
# First run (no ThinkOS in ~/ThinkOS yet): opens Terminal on bootstrap.sh, which checks the Mac,
# installs what is missing and starts ThinkOS. Terminal on purpose: the first install takes
# minutes and may ask for the Mac password once, so the person must SEE what happens.
# Every run after that: bin/javis-start.sh, which only opens the window when ThinkOS is already
# up and starts it first when it is not. It never restarts a running server.
#
# Unlike the in-repo "ThinkOS.app" (which must stay inside the repo folder), this bundle can
# live in /Applications: it finds ThinkOS through THINKOS_HOME, default ~/ThinkOS.
# ============================================================
THINKOS_HOME="${THINKOS_HOME:-$HOME/ThinkOS}"
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"

if [ -d "${THINKOS_HOME}/.git" ] && [ -x "${THINKOS_HOME}/.venv/bin/python" ] && [ -x "${THINKOS_HOME}/bin/javis-start.sh" ]; then
  exec "${THINKOS_HOME}/bin/javis-start.sh"
fi

# macOS asks once whether "ThinkOS" may control Terminal. If the person clicks Don't Allow
# (or the prompt never shows), osascript fails and nothing would happen at all: fall back to
# putting the command on the clipboard, opening Terminal, and saying "paste it".
# Not `open -a Terminal bootstrap.sh`: a script copied off the downloaded .dmg carries the
# quarantine flag, and Gatekeeper blocks it when it is opened through LaunchServices.
if ! osascript - "${RES}/bootstrap.sh" "${THINKOS_HOME}" <<'AS' >/dev/null 2>&1
on run argv
  tell application "Terminal"
    activate
    do script "THINKOS_HOME=" & quoted form of (item 2 of argv) & " bash " & quoted form of (item 1 of argv)
  end tell
end run
AS
then
  # %q escapes spaces and quotes in a form both bash and zsh (the Terminal default) accept.
  printf 'THINKOS_HOME=%q bash %q\n' "${THINKOS_HOME}" "${RES}/bootstrap.sh" | pbcopy
  open -a Terminal
  osascript -e 'display alert "ThinkOS" message "Terminal is open. Paste (Cmd+V) and press Enter to install ThinkOS.\n\nTerminal da mo. Dan (Cmd+V) roi bam Enter de cai ThinkOS."' >/dev/null 2>&1 || true
fi
