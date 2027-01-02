# Ends the ThinkOS server of one folder and waits until it is gone. Sourced by update.sh and bin/javis-stop.sh.
#
#   thinkos_stop ROOT PORT        prints what it does; 1 when something is still running
#
# A server that is told to stop closes its port first and then finishes its open requests, which can take long. While it
# lives it holds server/server.lock, and the next server cannot start. So it gets THINKOS_STOP_WAIT_S seconds, and it is
# also found by the number in server.lock, when its port is closed already.
#
# The Rust server starts its Python again when that ends, so it is always ended first. Its Python then stops by itself.
# launch.py stands above the Rust server and may start it again in its first minute, so it is told together with it.
#
# Only a server that runs from ROOT is ever sent a signal: a Javis OS install can live on the same machine, and a number
# in an old file can belong to any program by now. Bash 3.2, the one of macOS.

THINKOS_STOP_WAIT_S="${THINKOS_STOP_WAIT_S:-15}"

thinkos_cwd() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1
  else
    readlink "/proc/$1/cwd" 2>/dev/null
  fi
}

thinkos_command() { ps -ww -o command= -p "$1" 2>/dev/null; }      # -ww: macOS cuts the line to the window without it
thinkos_parent() { ps -o ppid= -p "$1" 2>/dev/null | tr -d '[:space:]'; }
thinkos_listeners() { lsof -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null; }
thinkos_signal() { kill "-$1" "$2" 2>/dev/null; }      # signal 0 only asks whether the process is there

# PID: it runs. One that has ended stays on the list, as Z, until the program that started it asks for it.
thinkos_alive() {
  thinkos_signal 0 "$1" || return 1
  case "$(ps -o stat= -p "$1" 2>/dev/null)" in Z*) return 1;; esac
}

# ROOT PID: the process runs from this folder.
thinkos_runs_here() {
  local cwd
  cwd="$(thinkos_cwd "$2" || true)"
  [ -n "$cwd" ] && { [ "$cwd" = "$1/server" ] || [ "$cwd" = "$1" ]; }
}

# ROOT PID: and it is a server. For a number out of a file.
thinkos_is_server() {
  case "$2" in ''|*[!0-9]*|0|1) return 1;; esac
  thinkos_runs_here "$1" "$2" || return 1
  thinkos_is_rust "$2" && return 0
  case "$(thinkos_command "$2" || true)" in
    *uvicorn*main:app*|*python*main.py*|*python*thinkos_bridge.py*|*python*launch.py*) return 0;;
  esac
  return 1
}

# PID: the Rust server, which stands in front of a Python.
thinkos_is_rust() {
  case "$(thinkos_command "$1" || true)" in
    thinkos-server|thinkos-server\ *|*/thinkos-server|*/thinkos-server\ -*) return 0;;
  esac
  return 1
}

thinkos_is_launcher() {
  case "$(thinkos_command "$1" || true)" in *python*launch.py*) return 0;; esac
  return 1
}

thinkos_first_line() { [ -f "$1" ] && head -1 "$1" 2>/dev/null | tr -d '[:space:]'; }

# SECONDS PID...: waits, and prints those that are still there.
thinkos_wait_gone() {
  local left="$1" pid still
  shift
  while :; do
    still=""
    for pid in "$@"; do if thinkos_alive "$pid"; then still="$still $pid"; fi; done
    if [ -z "$still" ] || [ "$left" -le 0 ]; then break; fi
    left=$((left - 1))
    sleep 1
  done
  echo "$still"
}

# ROOT PID...: TERM, a wait, then KILL. 1 when one of them is still running.
thinkos_end() {
  local root="$1" pid still
  shift
  for pid in "$@"; do thinkos_signal TERM "$pid" || true; done
  still="$(thinkos_wait_gone "$THINKOS_STOP_WAIT_S" "$@")"
  [ -n "$still" ] || return 0
  echo "==> Still there after $THINKOS_STOP_WAIT_S seconds, ending it now (PID:$still)..."
  for pid in $still; do
    # Asked again: the number may have gone to another program in the meantime.
    if thinkos_runs_here "$root" "$pid"; then thinkos_signal KILL "$pid" || true; fi
  done
  still="$(thinkos_wait_gone 5 $still)"
  [ -n "$still" ] || return 0
  echo "[!] Could not end PID$still. Try again with the account that started it, or with sudo."
  return 1
}

thinkos_stop() {
  local root="$1" port="$2" pid parent pids="" rust="" python=""
  for pid in $(thinkos_first_line "$root/server/javis.pid" || true) $(thinkos_first_line "$root/server/server.lock" || true); do
    case " $pids " in *" $pid "*) continue;; esac
    if thinkos_is_server "$root" "$pid"; then pids="$pids $pid"; fi
  done
  for pid in $(thinkos_listeners "$port" || true); do
    case " $pids " in *" $pid "*) continue;; esac
    if thinkos_runs_here "$root" "$pid"; then
      pids="$pids $pid"
    else
      echo "Port $port belongs to another program (PID $pid), left running."
    fi
  done
  # The lock names the Python. Its Rust server may listen on a port that nobody told us, and has the launcher above it.
  for pid in $pids; do
    parent="$(thinkos_parent "$pid" || true)"
    while thinkos_is_server "$root" "$parent" && { thinkos_is_rust "$parent" || thinkos_is_launcher "$parent"; }; do
      case " $pids " in *" $parent "*) ;; *) pids="$pids $parent";; esac
      parent="$(thinkos_parent "$parent" || true)"
    done
  done
  [ -n "$pids" ] || return 0
  for pid in $pids; do
    if thinkos_is_rust "$pid" || thinkos_is_launcher "$pid"; then rust="$rust $pid"; else python="$python $pid"; fi
  done
  echo "==> Stopping ThinkOS (PID:$pids)..."
  if [ -n "$rust" ]; then thinkos_end "$root" $rust || return 1; fi
  if [ -n "$python" ]; then thinkos_end "$root" $python || return 1; fi
}
