"""`python server/updater.py --rollback`: back to the version before this one (docs/dev/rust/dot-6-dac-ta.md, section 4).

Code, libraries and the Rust program go back. The data stays as it is. The person who types it may do so in a terminal of
ThinkOS itself, which ends with the server, so the work is done by a second process and this one only shows its log.

`u` is the updater module: this file is imported by it.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback

import file_lock
import update_steps
import winproc

WAIT_S = 20                                  # for a file in use, before the version that is here stays
BEFORE = "refs/thinkos/before-rollback"      # the code as it was, for `git reset --hard` by hand


def main(u, a) -> int:
    state = u.us.read_state()
    sha, version, refused = _target(u, state)
    mode, why = _mode(u) if not refused else ("", "")
    refused = refused or why
    if refused:
        print(refused, flush=True)
        return 1
    if a.dry_run:
        print(f"PLAN: backup -> stop -> reset {sha[:12]} ({version or '?'}) -> pip -> start -> health")
        return 0
    if not a.detached:
        print(u._chu(f"Đang đưa ThinkOS về bản {version or sha[:12]}. Dữ liệu giữ nguyên.",
                     f"Taking ThinkOS back to {version or sha[:12]}. Your data stays as it is."), flush=True)
        return _watch(u)
    if file_lock.take(u.us.LOCK_FILE).state == file_lock.BUSY:
        u.log("Another update is running.")
        return 1
    # .env and the environment say where ThinkOS listens. The port on record only finds a server they do not describe.
    port = str(a.given_port or os.getenv("JAVIS_PORT") or state.get("port") or "7787")
    os.environ["JAVIS_PORT"] = port
    try:
        return _go_back(u, a, state, mode, port, sha, version)
    except Exception:  # noqa: BLE001 - nobody sees this process, and ThinkOS must run again
        a.port = port
        u._start_after_error(a, mode, traceback.format_exc())
        return 1


def _target(u, state) -> tuple:
    """(commit, version, why not)."""
    head = u._head_hien_tai()
    if not head:
        return "", "", u._chu(
            "Thư mục này không phải git checkout nên không tự lùi được. Với Docker, hãy dựng lại image của bản cũ.",
            "This folder is not a git checkout, so it cannot go back by itself. With Docker, build the image of the older "
            "version again.")
    sha, version = u.us.rollback_target(state, head)
    if not sha and state.get("old_sha") == head and _is_mixed(u):
        sha, version = head, state.get("old_version") or ""
    if not sha or u.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"]).returncode != 0:
        return "", "", u._chu("Không có bản trước nào được ghi lại để quay về. Chưa thay đổi gì.",
                              "No earlier version is on record to go back to. Nothing was changed.")
    return sha, version, ""


def _is_mixed(u) -> bool:
    """The files are not those of HEAD: every release changes VERSION."""
    noted = u.run(["git", "show", "HEAD:VERSION"])
    return noted.returncode == 0 and (noted.stdout or "").strip() != u.read_current_version()


def _mode(u) -> tuple:
    """(how this install starts and stops, why it cannot be done from here)."""
    mode = u.service_mode()
    if os.name != "nt" and os.geteuid() == 0 and u.ROOT.stat().st_uid != 0:
        return "", u._chu(f"Hãy chạy lệnh này bằng tài khoản sở hữu {u.ROOT}, không phải root.",
                          f"Run this with the account that owns {u.ROOT}, not as root.")
    if mode != "systemd":
        return mode, ""
    name = u.systemd_service_name()
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as file:
            inside = f"/{name}.service" in file.read()
    except OSError:
        inside = False
    if inside:
        return "", u._chu("Hãy chạy lệnh này trong cửa sổ SSH: cửa sổ lệnh trong ThinkOS đóng lại khi ThinkOS dừng.",
                          "Run this in an SSH session: the terminal inside ThinkOS closes when ThinkOS stops.")
    if os.geteuid() == 0:
        return mode, ""
    if u._unit_property(name, "Restart") == "always":
        return "systemd-signal", ""
    return "", u._chu(f"Tài khoản này không được dừng {name}.service. Hãy chạy lại bằng quyền quản trị.",
                      f"This account may not stop {name}.service. Run it again with administrator rights.")


def _watch(u) -> int:
    """Do the work in a process that outlives this terminal, and show what it logs."""
    log = u.us.STATE_DIR / "update.log"
    seen = log.stat().st_size if log.exists() else 0
    command = [sys.executable, str(u.ROOT / "server" / "updater.py"), *sys.argv[1:], "--detached"]
    kwargs = ({"creationflags": winproc.DETACHED_PROCESS | winproc.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
              else {"start_new_session": True})
    worker = subprocess.Popen(command, cwd=str(u.ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, **kwargs)
    while True:
        code = worker.poll()
        if log.exists():
            with open(log, "rb") as file:
                file.seek(seen)
                text = file.read()
            seen += len(text)
            print(text.decode("utf-8", "replace"), end="", flush=True)
        if code is not None:
            break
        time.sleep(0.5)
    print(u.us.read_state().get("error") or "", flush=True)
    return code


def _go_back(u, a, state, mode, port, sha, version) -> int:
    head = u._head_hien_tai()
    if not update_steps.is_cut_short(state) and _is_mixed(u):
        state = {**state, "merging": (u.run(["git", "rev-parse", "-q", "--verify", "FETCH_HEAD"]).stdout or "").strip()}
    cut_short = state.get("phase") in u.us.ACTIVE or update_steps.is_cut_short(state)
    u.log(f"Rollback by hand: {head[:12]} -> {sha[:12]} ({version or '?'}), {mode}, port {port}")
    u.us.write_state({"phase": "rolling_back", "started_at": u._now(), "finished_at": None, "locked": True,
                      "result": None, "error": None, "cause": None, "old_sha": sha, "old_version": version,
                      "target_version": version})
    if not a.no_backup and u.back_up(u.read_current_version())[0]:
        u.log("  Going back all the same: nothing here changes the data.")
    if u.stop_server(mode, 0, port) is False:
        return _end(u, "error", u._chu("Không dừng được máy chủ đang chạy nên chưa thay đổi gì. Hãy dừng ThinkOS rồi thử lại.",
                                       "The running server could not be stopped, so nothing was changed. Stop ThinkOS, then "
                                       "try again."))
    if cut_short:
        update_steps.clear_git_lock(u.run, u.ROOT, u.log)
        failed = update_steps.heal(u.run, u.ROOT, state, u.log, update_steps.REPAIR_WAIT_S)
        if failed:
            return _end(u, "rollback_failed", update_steps.not_whole(failed, state.get("stash") or ""))
    runtime = u.set_aside_runtime_state()
    stash, error = u.stash_local_changes()
    if error:
        u.put_back_runtime_state(runtime)
        u.start_server(mode, port)
        return _end(u, "error", error)
    u.us.write_state({"stash": stash, "stashed": bool(stash), "merging": sha})     # of what is being written now
    u.run(["git", "update-ref", BEFORE, head])
    failed = update_steps.make_whole(u.run, u.ROOT, sha, "", u.log, WAIT_S)
    if failed and update_steps.make_whole(u.run, u.ROOT, head, sha, u.log):
        failed = update_steps.make_whole(u.run, u.ROOT, sha, "", u.log, update_steps.REPAIR_WAIT_S)
        if failed:
            u.put_back_runtime_state(runtime)
            return _end(u, "rollback_failed", update_steps.not_whole(failed, stash))
    there, note = not failed, ""
    if stash:
        restored, why = u.restore_local_changes(stash)
        if restored and u.drop_update_stash(stash, restored):
            u.us.write_state({"stashed": False})
        elif not restored:
            note += u._chu(f"Sửa đổi của bạn nằm trong git stash {stash[:12]}: {why}. ",
                           f"Your own changes are in git stash {stash[:12]}: {why}. ")
    u.put_back_runtime_state(runtime)
    u.us.write_state({"stash": "", "merging": ""})
    if u.pip_install().returncode != 0:
        note += "pip install -r requirements.txt: rc != 0. "
    note += update_steps.fetch_rust(u.ROOT, u.venv_python(), u.log)
    mark = u.mark_server_logs()
    u.start_server(mode, port)
    if not there:
        up = u.poll_health(port, u.HEALTH_WAIT_S)
        return _end(u, "error", u._chu(f"Chưa về được bản {version}: {failed}. ", f"Could not go back to {version}: {failed}. ") + (
            u._chu("ThinkOS vẫn chạy bản hiện tại. ", "ThinkOS still runs the version you have. ") if up else "") + note)
    if u.poll_health(port, u.HEALTH_WAIT_S, u.read_current_version()):
        u.us.record_boot_version(u.read_current_version())
        return _end(u, "rolled_back", u._chu(f"ThinkOS đã về bản {version}. Dữ liệu giữ nguyên. ",
                                             f"ThinkOS is back on {version}. Your data is unchanged. ") + note)
    cause = u.record_startup_failure(mode, mark)
    return _end(u, "rollback_failed", u._chu(
        f"Chưa chạy lại được bản {version}. {cause} {note}Mã của bản vừa rời còn ở {head[:12]}: git reset --hard {head[:12]}",
        f"{version} does not run. {cause} {note}The code you left is still at {head[:12]}: git reset --hard {head[:12]}"))


def _end(u, result: str, text: str) -> int:
    u.log(text)
    u.us.write_state({"phase": "done" if result == "rolled_back" else "error", "result": result, "error": text.strip(),
                      "finished_at": u._now()})
    return 0 if result == "rolled_back" else 1
