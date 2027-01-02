"""Starts ThinkOS: the one place that decides which server runs (docs/dev/rust/dot-6-dac-ta.md, section 2).

    python server/launch.py [--host H] [--port P]
    python server/launch.py --fetch      get thinkos-server if this machine uses it, wait for it, start nothing. A
                                         native install that compiled it before compiles it again.
                                         Exit code 1: this machine wants it and has none

THINKOS_SERVER=rust, in the environment or in .env, asks for thinkos-server. Without it, or when that program is missing,
does not run or belongs to other source, Python runs with the command line it always had: the stop scripts of older
releases look for it. When thinkos-server ends by itself within a minute, twice in a row, Python runs as well: a machine is not
left without a server. One that has run longer is never followed by the other one.

On Linux and macOS Python takes the place of this process. Otherwise this process waits, passes on the signal to stop, and
ends with the exit code of the server.
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import env_file
import rust_binary
import state_folder

SERVER = Path(os.path.abspath(__file__)).parent   # not resolve(): stop-javis.ps1 looks for the path as it was given
ROOT = SERVER.parent
WINDOWS = os.name == "nt"
EARLY_S = 60                                      # a server that ends sooner did not really start
NOT_ITS_TURN = 75                                 # server_lock.EXIT_CODE: another server uses the data folder
CTRL_C = 0xC000013A                               # of a Windows program that was ended by the keyboard
ENGINE = "THINKOS_RUST_ENGINE"
ENGINE_PARTS = ("api", "mcp", "process", "jobs")  # thinkos-server does not start with a name it does not know
ENGINE_WORDS = ("", "0", "1", "true", "false", "yes", "no", "on", "off")
LOOPBACK = ("127.0.0.1", "localhost", "::1")      # as config.require_login


class Settings:
    """The environment first, then .env. A blank value counts as not set."""

    def __init__(self):
        self.file = env_file.read()

    def get(self, name: str, default: str = "") -> str:
        return (os.environ.get(name) or "").strip() or self.file.get(name, "").strip() or default


def main(argv=None) -> int:
    args = _arguments(argv)
    if not sys.stderr.isatty():
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")   # the log file, as server output goes there
    settings = Settings()
    rust = _wants_rust(settings)
    if args.fetch:
        return 0 if not rust or rust_binary.fetch(ROOT) or rust_binary.compile_again(ROOT) else 1
    state_folder.settle(quiet=True)   # the server says it itself
    _clear_stop_marks(settings)
    host = args.host or settings.get("JAVIS_HOST", "127.0.0.1")
    port = args.port or settings.get("JAVIS_PORT", "7787")
    env = {**os.environ, **_sign_in(settings, host)}
    env.pop("THINKOS_RUST_OFF", None)      # of a ThinkOS from whose terminal this one is started
    if rust:
        program, why = rust_binary.look(ROOT)
        if program:
            rust_binary.mark_used(program)
            rust_binary.tidy(ROOT)
            _say(f"thinkos-server {rust_binary.build_id(ROOT)}")
            code, why = _run_rust([str(program), "--host", host, "--port", port, "--app-root", str(ROOT), "--python",
                                   sys.executable], {**env, **_for_rust(settings)})
            if code is not None:
                return code
        else:
            why = f"{why}. {rust_binary.how_to_get(ROOT)}"
            _fetch_beside()
        _say(f"chạy bằng Python / running in Python: {why}")
        env["THINKOS_RUST_OFF"] = why      # the server shows it beside its version
    return _run(*_python(args, env, host, port))


def _arguments(argv):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--host", default="")
    parser.add_argument("--port", default="")
    parser.add_argument("--fetch", action="store_true")
    return parser.parse_args(argv)


def _wants_rust(settings: Settings) -> bool:
    choice = settings.get("THINKOS_SERVER", "python").lower()
    if choice not in ("python", "rust"):
        _say(f"THINKOS_SERVER={choice!r}: chỉ nhận python hoặc rust, nên chạy Python / only python and rust are known, "
             "so Python runs")
    return choice == "rust"


def _sign_in(settings: Settings, host: str) -> dict:
    """A JAVIS_HOST open to the network asks for sign-in even without a password. When --host makes only this start local
    (a proxy on this machine is in front) the server would no longer see that, so it is said in words."""
    public = settings.get("JAVIS_HOST", "127.0.0.1").lower() not in LOOPBACK
    if public and host.lower() in LOOPBACK and not settings.get("JAVIS_REQUIRE_LOGIN"):
        return {"JAVIS_REQUIRE_LOGIN": "1"}
    return {}


def _for_rust(settings: Settings) -> dict:
    """What the Rust server reads from its environment only. Python loads .env itself."""
    given = {name: value for name, value in settings.file.items() if name not in os.environ
             and (name.startswith("THINKOS_RUST_") or name == "FORWARDED_ALLOW_IPS")}
    parts = _engine_parts(os.environ.get(ENGINE, given.get(ENGINE, "")))
    return given if parts is None else {**given, ENGINE: parts}


def _engine_parts(chosen: str) -> str | None:
    """The list without names that this version does not know: a typing error, or a part of a newer version that this
    install went back from. Nothing left means that Python does it all. None: the list is fine as it is."""
    names = [name.strip() for name in chosen.lower().split(",") if name.strip()]
    unknown = [name for name in names if name not in ENGINE_PARTS]
    if not unknown or chosen.strip().lower() in ENGINE_WORDS:
        return None
    parts = ",".join(name for name in names if name in ENGINE_PARTS) or "0"
    _say(f"{ENGINE}: bỏ qua tên không biết / ignoring unknown names {', '.join(unknown)}; dùng / using {parts}")
    return parts


def _clear_stop_marks(settings: Settings) -> None:
    """The stop script tells the watchdog to leave ThinkOS down with a file in the data folder, which .env may name. This is
    a start: without it a server that fails would never be started again."""
    for folder in {str(SERVER), os.environ.get("JAVIS_STATE_DIR") or str(SERVER), settings.get("JAVIS_STATE_DIR", str(SERVER))}:
        try:
            (Path(folder) / "stopped-on-purpose").unlink(missing_ok=True)
        except OSError as exc:
            _say(str(exc))


def _python(args, env: dict, host: str, port: str) -> tuple:
    if not WINDOWS:
        return [sys.executable, "-m", "uvicorn", "main:app", "--host", host, "--port", port], env
    # The full path with "/" before main.py: stop-javis.ps1 finds the server of this folder by it, and the stop script
    # of a Javis OS install ends every python whose command line has "server\\main.py".
    # main.py takes host and port from the environment or .env.
    given = {name: value for name, value in (("JAVIS_HOST", args.host), ("JAVIS_PORT", args.port)) if value}
    return [sys.executable, f"{ROOT}\\server/main.py"], {**env, **given}


def _run_rust(command: list, env: dict) -> tuple:
    """(exit code, ""), or (None, why Python has to run instead)."""
    for _ in range(2):
        began = time.monotonic()
        code, was_told = _run_beside(command, env)
        if code is None:
            return None, f"{command[0]} không chạy được / does not run"
        lived = time.monotonic() - began
        if was_told or code in (0, NOT_ITS_TURN, CTRL_C) or lived >= EARLY_S:
            return code, ""
        _say(f"thinkos-server tự dừng sau {lived:.0f} giây, mã {code} / ended by itself after {lived:.0f} s, code {code}")
    return None, ("thinkos-server tự dừng hai lần ngay sau khi mở, lý do nằm trong log của máy chủ. / thinkos-server ended by "
                  "itself twice right after it started, the log of the server says why.")


def _run_beside(command: list, env: dict) -> tuple:
    """(exit code, whether this process was told to stop) of a server that runs beside this process. The code is None when
    it could not be started."""
    told, child, ours = [], None, []

    if WINDOWS:     # Ctrl+C reaches the server too, which then ends
        for name in ("SIGINT", "SIGBREAK"):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
    else:
        for name in ("SIGTERM", "SIGINT", "SIGHUP"):
            if signal.getsignal(getattr(signal, name)) != signal.SIG_IGN:      # nohup ignores one of them
                signal.signal(getattr(signal, name), lambda number, _frame: (
                    told.append(number), child and child.send_signal(signal.SIGTERM)))
                ours.append(getattr(signal, name))
    sys.stdout.flush()
    try:
        # Windows: the folder stays the one the start script chose: a relative BRAINS_DIR or JAVIS_STATE_DIR counts from
        # it. No creationflags: the server shares the console of this process, as it did with the start script.
        child = subprocess.Popen(command, env=env, cwd=None if WINDOWS else SERVER)
    except OSError as exc:
        _say(f"{command[0]}: {exc}")
        return None, False
    if told and not WINDOWS:
        child.send_signal(signal.SIGTERM)
    code = child.wait()
    for number in ours:
        signal.signal(number, signal.SIG_DFL)
    return code, bool(told)


def _run(command: list, env: dict) -> int:
    """Python, until it ends."""
    if not WINDOWS:
        sys.stdout.flush()
        os.chdir(SERVER)   # where uvicorn finds main, and where stop-lib.sh looks for the server
        os.execve(command[0], command, env)
    code, _ = _run_beside(command, env)
    if code is None:
        raise SystemExit(1)
    return code


def exit_code(code: int) -> int:
    """Windows gives crash codes as numbers that sys.exit cannot take. A signal is told as a shell does."""
    if code < 0 and not WINDOWS:
        return 128 - code
    return code - 2 ** 32 if code >= 2 ** 31 else code


def _fetch_beside() -> None:
    """Get the program for the next start while the server runs."""
    if WINDOWS:
        threading.Thread(target=rust_binary.fetch, args=(ROOT,), daemon=True).start()
        return
    # This process is about to become the server. Through a shell that ends at once, so that the download is no child of it.
    subprocess.run(["/bin/sh", "-c", '"$@" &', "sh", sys.executable, os.path.abspath(__file__), "--fetch"],
                   stdin=subprocess.DEVNULL, start_new_session=True)


def _say(text: str) -> None:
    print(f"[launch] {text}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    ended = main()
    sys.stdout.flush()
    os._exit(exit_code(ended))   # at once: a download that is still running is not waited for
