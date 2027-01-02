"""ThinkOS and a Javis OS install live on the same computer and never touch each other.

    python tests/run.py side_by_side_with_javis

ThinkOS started as a copy of Javis OS, so its installer shared every machine-wide name with it: the port, the install
folder, the Windows uninstall entry, the macOS launchd labels, the Linux service and account. Worse, the scripts killed
"whoever holds port 7777" and "any python running server\\main.py", which is a Javis that belongs to somebody else.

Checks: no shared name is left, each script stops only the server of its own folder, and Javis's own stop script (which
we cannot change) does not match a running ThinkOS. On Windows the stop script really runs against two fake servers.
"""
from _paths import ROOT  # noqa: E402
import fnmatch
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001 - an old console only loses accents
    pass

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def read(rel):
    return (ROOT / rel).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


JAVIS_PORT = "7777"
JAVIS_APP_ID = "8F3C2A51-5D7E-4C0B-9E61-6A2D4B7C9E10"
JAVIS_STOP_PATTERN = r"*server\main.py*"          # stop-javis.ps1 of Javis OS 0.817.0
INSTALL_FILES = [
    "install.ps1", "install.sh", "setup.bat", "update.sh", "watchdog.sh", "javis.service",
    "start-javis.bat", "start-javis.vbs", "stop-javis.bat", "stop-javis.ps1", "open-javis.vbs", "server/open_app.py",
    "javis-autostart.bat", "javis-autostart.ps1", "javis-watchdog.bat", "javis-watchdog.ps1", "javis-watchdog.vbs",
    "ThinkOS.bat", "ThinkOS.app/Contents/Info.plist", "ThinkOS.app/Contents/MacOS/javis",
    "Start ThinkOS.command", "Stop ThinkOS.command",
    "bin/javis-start.sh", "bin/javis-stop.sh", "bin/javis-autostart.sh",
    "packaging/publish-desktop.sh", "packaging/windows/bootstrap.ps1", "packaging/windows/get-javis.ps1",
    "packaging/windows/javis-setup.iss", "packaging/windows/open-thinkos.pyw", "packaging/windows/before-install.en.txt",
    "packaging/windows/before-install.vi.txt", "packaging/macos/bootstrap.sh", "packaging/macos/launcher.sh",
    "packaging/macos/build-dmg.sh", "packaging/macos/build-zip.sh", "packaging/macos/get-javis.sh",
]

# ---- 1. no machine-wide name in common ----
missing = [f for f in INSTALL_FILES if not (ROOT / f).is_file()]
check("every install file exists", not missing, missing)
FORBIDDEN = {
    "the Javis port": rf"(?<!\d){JAVIS_PORT}(?!\d)",
    "the Javis install folder or file name": r"JavisOS",
    "the Javis app name": r"JAVIS OS",
    "the Javis uninstall entry": JAVIS_APP_ID,
    "a Javis launchd label": r"com\.javis\.|vn\.minhquy",
    "the Javis Node folder": r"\.javis/node|javis-node",
}
for what, pattern in FORBIDDEN.items():
    hits = [f for f in INSTALL_FILES if f not in missing and re.search(pattern, read(f))]
    check(f"no install file uses {what}", not hits, hits)

PORT_FILES = ["server/main.py", "server/mcp_hub.py", "server/oauth_mcp.py", "server/remote_tunnel.py",
              "server/zalo_push.py", "server/updater.py", "server/port_guard.py", "cli/javis_cli/__main__.py",
              "cli/javis_cli/commands.py", "system/plugins/javis-schedule/plugin.py", "Dockerfile", "docker-compose.yml",
              "docker-compose.hostinger.yml", "docker-compose.https.yml", "docker-compose.multi.yml"]
for f in PORT_FILES:
    code = "\n".join(ln.split("#", 1)[0] for ln in read(f).splitlines()) if f.endswith((".py", ".yml")) else read(f)
    old = re.findall(rf"""JAVIS_PORT["'], *["']{JAVIS_PORT}|return {JAVIS_PORT}|default={JAVIS_PORT}|127\.0\.0\.1:{JAVIS_PORT}["']"""
                     rf"|:{JAVIS_PORT}\"|port={JAVIS_PORT}|JAVIS_PORT={JAVIS_PORT}", code)
    check(f"{f} does not default to the Javis port", not old, old)

check("updater, port guard and launch scripts agree on the launchd label",
      all("vn.thinkingschool.thinkos" in read(f) for f in
          ("server/updater.py", "server/port_guard.py", "bin/javis-autostart.sh", "watchdog.sh", "update.sh")))
check("the Linux service is thinkos in install.sh and update.sh, and the updater falls back to it",
      'SVC="${JAVIS_NAME:-thinkos}"' in read("install.sh") and 'SERVICE="${JAVIS_NAME:-thinkos}"' in read("update.sh")
      and 'else "thinkos"' in read("server/updater.py"))
check("the Linux account is thinkos: a shared one would share the Claude and ChatGPT sign-ins",
      'want="${JAVIS_USER:-thinkos}"' in read("install.sh"))
check("turning on autostart leaves the Startup shortcut of Javis OS alone",
      "Remove-Item " not in read("javis-autostart.ps1"))
check("the macOS app reads its own folder variable, not JAVIS_HOME of a Javis install",
      not re.search(r"\bJAVIS_HOME\b", read("packaging/macos/launcher.sh") + read("packaging/macos/bootstrap.sh")))
check("update.sh only takes Docker mode for a container of this folder",
      "com.docker.compose.project.working_dir" in read("update.sh"))

sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="thinkos-side-"))
import mcp_hub  # noqa: E402

os.environ.pop("JAVIS_PORT", None)
check("the Codex profile in ~/.codex is not the one Javis OS writes", mcp_hub.codex_profile_name() == "thinkos",
      mcp_hub.codex_profile_name())

import remote_tunnel  # noqa: E402

check("Tailscale: not on 443, the one handler a Javis OS install uses", remote_tunnel.TS_HTTPS_PORT != 443
      and "--https=443" not in read("server/remote_tunnel.py"))
check("PRIVACY.md points at the ThinkOS folder, not at the notes of a Javis OS install", "JavisOS" not in read("PRIVACY.md"))

sys.path.insert(0, str(ROOT / "cli"))
from javis_cli import commands  # noqa: E402

_cwd = os.getcwd()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    old = Path(tmp) / "JavisOS"
    (old / "server").mkdir(parents=True)
    (old / "server" / "main.py").write_text("", encoding="ascii")
    os.chdir(old)
    try:
        found = commands._tim_javis()
    finally:
        os.chdir(_cwd)
    check("CANARY: `javis up` inside a Javis OS folder does not start that install",
          found is None or found.resolve() != old.resolve(), found)

# ---- 2. Javis's stop script does not match ThinkOS ----
run_line = next((ln for ln in read("start-javis.vbs").splitlines() if "python.exe" in ln and ln.startswith("sh.Run")), "")
ours = run_line.replace('" & root & "', r"C:\Users\me\ThinkOS").replace('""', '"')
check("start-javis.vbs passes the full path of this folder's launcher", r'C:\Users\me\ThinkOS\server/launch.py' in ours, ours)
check("the launcher starts main.py with that full path, and no stop script of Javis OS matches it",
      'f"{ROOT}\\\\server/main.py"' in read("server/launch.py")
      and not fnmatch.fnmatchcase(r'.venv\Scripts\python.exe "C:\Users\me\ThinkOS\server/main.py"', JAVIS_STOP_PATTERN))
check("CANARY: the stop script of Javis OS does not match a running ThinkOS",
      bool(ours) and not fnmatch.fnmatchcase(ours, JAVIS_STOP_PATTERN), ours)
opener = read("server/open_app.py")
check("the launcher of the shortcuts passes the same full path", r'f"{ROOT}\\server/launch.py"' in opener)
check("it looks for ThinkOS on the port of ThinkOS", '"JAVIS_PORT", "7787"' in opener)
bat = read("setup.bat")
check("setup.bat starts the server the same way", r'"%~dp0server/launch.py"' in bat and "main.py" not in bat)
check("no ThinkOS window carries a title Javis OS closes", not any(
    re.search(r"(?im)^title .*javis", read(f)) for f in INSTALL_FILES if f.endswith(".bat")))
check("stop-javis.bat closes no window by title", "taskkill" not in read("stop-javis.bat"))
check("install.ps1 and setup.bat leave stopping to stop-javis.ps1",
      "Stop-Process" not in read("install.ps1") and "taskkill /F /PID %%a" not in bat
      and "stop-javis.ps1" in read("install.ps1") and "stop-javis.ps1" in bat)

# ---- 3. Windows: run the real stop script against two servers ----
FAKE = ("import os,socket,sys,time\n"
        "s=socket.socket(); s.bind(('127.0.0.1', int(os.environ['FAKE_PORT']))); s.listen()\n"
        "time.sleep(120)\n")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listening(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait(cond, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


def make_install(folder):
    (folder / "server").mkdir(parents=True)
    (folder / "server" / "main.py").write_text(FAKE, encoding="ascii")
    (folder / "stop-javis.ps1").write_bytes((ROOT / "stop-javis.ps1").read_bytes())
    return folder


def stop(folder, port):
    env = {**os.environ, "JAVIS_PORT": str(port), "JAVIS_STATE_DIR": str(folder / "server")}
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(folder / "stop-javis.ps1")], env=env, capture_output=True, text=True, timeout=90)


if os.name == "nt":
    # The space in the folder name is on purpose: Windows account names have them.
    base = Path(tempfile.mkdtemp(prefix="thinkos stop "))
    mine, twin, javis = (make_install(base / n) for n in ("ThinkOS", "ThinkOS-2", "JavisOS"))
    p_mine, p_twin, p_javis = free_port(), free_port(), free_port()
    procs = []

    def start(folder, port, script):
        p = subprocess.Popen([sys.executable, script], cwd=folder, env={**os.environ, "FAKE_PORT": str(port)})
        procs.append(p)
        return p

    try:
        start(mine, p_mine, f"{mine}\\server/main.py")
        start(twin, p_twin, f"{twin}\\server/main.py")
        start(javis, p_javis, r"server\main.py")
        check("the three fake servers are up", wait(lambda: all(map(listening, (p_mine, p_twin, p_javis)))))
        # The port setting names Javis's port: the worst case, when both share a JAVIS_PORT variable.
        r = stop(mine, p_javis)
        check("stop-javis.ps1 stops the server of its own folder", wait(lambda: not listening(p_mine)), r.stdout + r.stderr)
        check("CANARY: it leaves Javis OS running, even on the port it was told to use", listening(p_javis), r.stdout)
        check("CANARY: it leaves a second ThinkOS in a folder with a similar name running", listening(p_twin), r.stdout)
        check("it says the port belongs to another program", str(p_javis) in r.stdout, r.stdout)
        check("it leaves the marker the watchdog reads", (mine / "server" / "stopped-on-purpose").is_file())
    finally:
        for p in procs:
            p.kill()
            p.wait(10)
        for f in sorted(base.rglob("*"), reverse=True):
            f.unlink() if f.is_file() else f.rmdir()
        base.rmdir()
else:
    print("skip the stop-javis.ps1 run (Windows only)")

# ---- 4. macOS and Linux: bin/javis-stop.sh ----
if os.name != "nt" and subprocess.run(["sh", "-c", "command -v lsof"], capture_output=True).returncode == 0:
    base = Path(tempfile.mkdtemp(prefix="thinkos stop "))
    port = free_port()
    for n in ("ThinkOS", "JavisOS"):
        (base / n / "server").mkdir(parents=True)
        (base / n / "server" / "main.py").write_text(FAKE, encoding="ascii")
    (base / "ThinkOS" / "bin").mkdir()
    script = base / "ThinkOS" / "bin" / "javis-stop.sh"
    script.write_text(read("bin/javis-stop.sh"), encoding="utf-8")
    (script.parent / "stop-lib.sh").write_text(read("bin/stop-lib.sh"), encoding="utf-8")
    env = {**os.environ, "JAVIS_PORT": str(port), "FAKE_PORT": str(port)}

    def run_from(name):
        p = subprocess.Popen([sys.executable, "main.py"], cwd=base / name / "server", env=env)
        wait(lambda: listening(port))
        subprocess.run(["bash", str(script)], env=env, capture_output=True, timeout=60)
        time.sleep(1)
        alive = p.poll() is None
        p.kill()
        p.wait(10)
        return alive

    check("CANARY: javis-stop.sh leaves a Javis OS holding the port running", run_from("JavisOS"))
    check("javis-stop.sh stops the server of its own folder", not run_from("ThinkOS"))
else:
    print("skip the javis-stop.sh run (needs lsof)")

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
