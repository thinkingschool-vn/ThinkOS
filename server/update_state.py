"""Tầng thuần dùng chung cho cập nhật: so sánh phiên bản + đọc/ghi update_state.json +
quyết định rollback. Không phụ thuộc FastAPI/main - import được từ cả main.py lẫn updater.py."""
import json
import os
import re
import sys
import time

import config as cfgmod
import file_lock
import replace_file

STATE_DIR = cfgmod.STATE_DIR
STATE_FILE = STATE_DIR / "update_state.json"
# The updater holds this while it works, so a server that starts can tell a running update from one that was cut short.
LOCK_FILE = STATE_DIR / "update.lock"
ACTIVE = frozenset({"preparing", "pulling", "installing", "restarting", "health_check", "rolling_back"})


def ver_tuple(s):
    try:
        parts = [int(x) for x in re.split(r"[.\-]", (s or "").strip().lstrip("vV"))[:3] if x.isdigit()]
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])
    except Exception:
        return None


def ver_newer(latest, cur) -> bool:
    """So sánh semver: latest MỚI HƠN cur? (tránh báo nhầm khi local ahead / lệch định dạng)."""
    lt, ct = ver_tuple(latest), ver_tuple(cur)
    if lt is None or ct is None:
        return False
    return lt > ct


def read_state() -> dict:
    for _ in range(5):
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except PermissionError:      # Windows, at the moment another process puts a new one in its place
            time.sleep(0.02)
        except (OSError, ValueError):
            break
    return {}


def write_state(patch: dict) -> dict:
    """Merge patch vào state hiện có rồi ghi. Trả state sau khi ghi. Written beside and then put in its place: a rollback
    and a repair have no other record."""
    st = read_state()
    st.update(patch)
    beside = STATE_FILE.with_name(f"{STATE_FILE.name}.{os.getpid()}.tmp")
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(beside, "w", encoding="utf-8") as out:
            out.write(json.dumps(st, ensure_ascii=False, indent=2))
            out.flush()
            os.fsync(out.fileno())
        replace_file.replace(beside, STATE_FILE)
    except OSError as exc:
        print(f"[update] {STATE_FILE}: {exc}", file=sys.stderr, flush=True)
        try:
            beside.unlink(missing_ok=True)
        except OSError:
            pass
    return st


def record_boot_version(current: str, port=None) -> dict:
    """Chạy mỗi lần khởi động: duy trì last_good_version + previous_version để mọi mode biết
    'lùi về đâu'. Vừa lên bản mới hơn thì previous = last_good cũ.
    `port`: where it listens, "" when nobody chose one. `updater.py --rollback` in a terminal finds the server by it when
    neither the environment nor .env names a port."""
    st = read_state()
    last_good = st.get("last_good_version")
    patch = {} if port is None else {"port": str(port)}
    if last_good and last_good != current and ver_newer(current, last_good):
        patch["previous_version"] = last_good
    patch["last_good_version"] = current
    return write_state(patch)


def rollback_target(state: dict, head: str) -> tuple:
    """(commit, version) of the version before this one that ran well, ("", "") when none is known.

    `old_sha` is where the last update started from, `kept_sha` the same for the update before it. After an update that
    was undone the code is at `old_sha` already."""
    if (state.get("phase") in ACTIVE or state.get("merging") or state.get("stash")) and state.get("old_sha"):
        return state["old_sha"], state.get("old_version") or ""
    return version_before(state, head)


def version_before(state: dict, head: str) -> tuple:
    """The same while `head` is whole. The updater puts it on record as `kept_sha` before it writes its own start."""
    for name in ("old", "kept"):
        sha = state.get(f"{name}_sha") or ""
        if sha and sha != head:
            return sha, state.get(f"{name}_version") or ""
    return "", ""


def settle_interrupted(current: str, now: str, say) -> bool:
    """At the start of a server: end an update that was cut short (the power went, the updater was killed), or the page
    would wait for it. Only for an updater that holds LOCK_FILE. True when it wrote something."""
    st = read_state()
    if st.get("phase") == "preparing" and "locked" not in st and not st.get("result") and ver_newer(
            current, st.get("old_version") or current):
        # Begun by an older release whose updater keeps its record in the folder of .env (state_folder.py).
        write_state({"phase": "done", "result": "success", "error": None, "finished_at": now})
        return True
    if st.get("phase") not in ACTIVE or st.get("result") or not st.get("locked") or not LOCK_FILE.exists():
        return False
    if file_lock.take(LOCK_FILE).state != file_lock.TAKEN:
        return False
    file_lock.release(LOCK_FILE)
    back = "python server/updater.py --rollback"
    if not ver_newer(current, st.get("old_version") or "0.0.0"):
        text = say(f"Lần cập nhật trước bị ngắt giữa chừng. ThinkOS vẫn chạy bản {current}, dữ liệu giữ nguyên. "
                   "Hãy bấm Cập nhật để thử lại.",
                   f"The last update was cut short. ThinkOS still runs {current} and your data is unchanged. "
                   "Press Update to try again.")
    elif st["phase"] in ("restarting", "health_check"):
        write_state({"phase": "done", "result": "success", "error": None, "finished_at": now})
        return True
    else:
        text = say(f"Lần cập nhật bị ngắt giữa chừng. Mã của bản {current} đã có nhưng thư viện có thể chưa cài xong. Hãy "
                   f"chạy pip install -r requirements.txt trong môi trường của ThinkOS rồi mở lại, hoặc về bản cũ: {back}",
                   f"The update was cut short. The code of {current} is in place but its libraries may not be. Run "
                   f"pip install -r requirements.txt in the environment of ThinkOS and start it again, or go back: {back}")
    write_state({"phase": "error", "result": "error", "error": text, "finished_at": now})
    return True


def docker_update_did_not_take(state: dict, current: str) -> bool:
    """A Docker container booting on the SAME version an update started from, while that update is still marked as
    restarting toward a newer one. Javis itself never rolls a Docker install back; this boot means the new container
    never took over: Watchtower could not create or start it and gave the old container its name back, or javis-guard
    started the old container again after a stop or removal that broke halfway (2026-12-17, issue #2514). Until now
    the page kept waiting 10 minutes and then offered steps to roll back an install that was already back."""
    if not isinstance(state, dict) or state.get("phase") != "restarting" or state.get("result"):
        return False
    old, target = state.get("old_version"), state.get("target_version")
    if not old or not target or not ver_newer(target, current):
        return False
    return ver_tuple(current) == ver_tuple(old)


def update_outcome(health_ok: bool, current: str, old: str, target=None) -> str:
    """Kết quả sau khi thử bật bản mới. Tách riêng để test được (poll health nằm ở updater)."""
    if not health_ok:
        return "need_rollback"
    ct, tt = ver_tuple(current), ver_tuple(target)
    if target and ct and tt and ct >= tt:
        return "success"
    if ver_newer(current, old):
        return "success"
    return "version_mismatch"
