"""Group chats through the whole app: the real main.py wiring, only the engines at the very bottom are stand-ins.

    python tests/run.py group_app -v      (no network, no model)

1. An install without staff: the same model calls, frames and answers as before there were groups with people.
2. An asks an assistant: the answer reaches the live sockets of An, of a second person and of the owner, on An's model
   and limit, which then runs out for An and for nobody else. The owner asks: the same lane, the owner's model.
3. A restart and a locked account, seen from the pages.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-app-")).resolve()
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHARED = _BRAINS / "Shared"
for d in (_STATE, SHARED / "agents"):
    d.mkdir(parents=True)
AGENTS = {"viet-bai": "Viết bài", "kiem-tra": "Kiểm tra"}
for slug, name in AGENTS.items():
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Member\n---\nYou are {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import agent_judge          # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import usage_store          # noqa: E402
from anyio.from_thread import start_blocking_portal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:900]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def until(what, limit=10.0):
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(0.02)
    return True


api, ss, B = main._TEAM_API, main.get_store(), str(SHARED)
access.set_loader(None) if hasattr(access, "set_loader") else None
portal_cm = start_blocking_portal()
portal = portal_cm.__enter__()


def _stop(kind, error, where):
    """An error must end the test: the thread of the portal would keep the process waiting."""
    traceback.print_exception(kind, error, where)
    sys.stdout.flush()
    os._exit(1)


sys.excepthook = _stop
H = {"host": "localhost", "origin": "http://localhost"}


def client():
    web = TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000))
    web.portal = portal
    return web


# ═════ 1. without staff ═════
TRACE, SLUG_OF = [], {}


def team_engine(team, key, role):
    async def run(req):
        TRACE.append(f"{role}:{SLUG_OF.get(key, key)}")
        # Called together, the two answers would end in any order, or both before either frame is made. The leader's first.
        while role == "member_reply" and "-- Cả nhóm cho ý kiến" in TRACE and not any("viet-bai=done" in x for x in TRACE[
                TRACE.index("-- Cả nhóm cho ý kiến"):]):
            await asyncio.sleep(0.01)
        return {"text": f"{role} trả lời", "tokens_in": 1, "tokens_out": 1}
    return "fake", "fake-model", run


async def judge_ask(prompt, purpose, started):
    started()
    TRACE.append("judge")
    import re
    return json.dumps({"decisions": [{"agent_key": k, "verdict": "silent", "score": 0.1, "reason": "x"}
                                     for k in re.findall(r"^- \[([^\]]+)\]", prompt, re.M)]})


async def router(team, prompt):
    TRACE.append("router")
    return "{}"


real_publish = api.deps.broadcast


async def seen_publish(ev):
    if ev.get("type") in ("team_message", "team_replies"):
        rows = [f"{SLUG_OF.get(r['agent_key'])}={r['status']}" for r in ev.get("replies") or []]
        TRACE.append(f"{ev['type']}({(ev.get('message') or {}).get('author_kind') or ','.join(rows)})")
    await real_publish(ev)


api.deps.engine_for, api.deps.router, api.deps.broadcast = team_engine, router, seen_publish
main._agent_judge_ask = agent_judge.mark_test_fake(judge_ask)
CHARGED = []
if getattr(api.deps, "group_answer", None) is not None:
    real_lane = api.deps.group_answer
    api.deps.group_answer = lambda ask: (CHARGED.append(ask), real_lane(ask))[1]

# What the server does when it starts, before any request (this client starts nothing). Done later, the first tick takes the
# job that is running for one a restart cut off.
portal.call(api.tick)
boss = client()
team = boss.post("/teams", params={"brain": B}, headers=H, json={
    "name": "Nội dung", "members": list(AGENTS), "leader_slug": "viet-bai"}).json()["team"]
TID, SID = team["team_id"], team["session_id"]
KEY = {m["slug_at_join"]: m["agent_key"] for m in api.teams().members(TID)}
SLUG_OF.update({v: k for k, v in KEY.items()})
GOT = []


def settled(limit=60.0):
    """Nothing runs in the background, and nothing new for a while."""
    n, since, end = len(TRACE), time.monotonic(), time.monotonic() + limit
    while time.monotonic() - since < 0.8:
        time.sleep(0.05)
        if (len(TRACE) != n or api._bg) and time.monotonic() < end:
            n, since = len(TRACE), time.monotonic()


def step(what, **body):
    TRACE.append(f"-- {what}")
    r = boss.post(f"/teams/{TID}/messages", params={"brain": B}, headers=H,
                  json={"text": what, "client_msg_id": what, **body})
    GOT.append(sorted(r.json()))
    settled()
    return r.json()


step("Mọi người ơi tuần này ưu tiên gì?")
step("Kiểm tra giúp nhé", mentions=[KEY["kiem-tra"]])
step("Cả nhóm cho ý kiến", mention_all=True)
step("Viết bài tuần", as_job=True)
portal.call(api.tick)
settled()
last = boss.get(f"/teams/{TID}/messages", params={"brain": B}).json()["messages"]
keys = sorted({k for m in last for r in m.get("replies") or [] for k in r} - {"asker"})
if "--print" in sys.argv:           # how the constants below were read off the version before groups with people
    print(json.dumps([TRACE, GOT, keys], ensure_ascii=False, indent=1))
    os._exit(0)


def steps(trace):
    """{what was sent: what it caused, in order}. Two assistants called at once answer side by side: sorted there, and
    without the states in between."""
    out = {}
    for x in trace:
        if x.startswith("-- "):
            at = out.setdefault(x[3:], [])
        else:
            at.append(x)
    both = "Cả nhóm cho ý kiến"
    out[both] = sorted(x for x in out.get(both, []) if "running" not in x and "queued" not in x)
    return out


def replied(slug, role):
    return [f"team_replies({slug}=running)"] * 2 + [f"{role}:{slug}", "team_message(agent)", f"team_replies({slug}=done)"]


OWN = "team_message(owner)"
BEFORE = {       # read off the version before groups with people (--print)
    "Mọi người ơi tuần này ưu tiên gì?": [OWN, "team_replies(viet-bai=queued)", "router", *replied("viet-bai", "leader_reply"),
                                         "judge"],
    "Kiểm tra giúp nhé": [OWN, "team_replies(kiem-tra=queued)", *replied("kiem-tra", "member_reply")],
    "Cả nhóm cho ý kiến": sorted([OWN, "leader_reply:viet-bai", "member_reply:kiem-tra", "team_message(agent)",
                                 "team_message(agent)", "team_replies(viet-bai=done,kiem-tra=done)"]),
    "Viết bài tuần": [OWN, "plan:viet-bai", "team_message(agent)", "team_message(agent)"]}
now = steps(TRACE)
for what, was in BEFORE.items():
    check(f"1. without staff: the same calls and frames in the same order ({what})", now.get(what) == was, now.get(what))
base = ["created", "message_id", "notes", "ok", "replies", "session_id", "task_id", "team_id", "text"]
asked = sorted(base + ["addressed", "judge", "merge"])
check("1. the same answer to the page", GOT == [sorted(asked + ["route"]), asked, asked, base], GOT)
check("1. and the same rows, but for who asked, which is empty", keys == [
    "agent_key", "attempt", "created_at", "detail", "engine", "message_id", "model", "reason", "result_msg_id", "seq", "status",
    "team_id", "turn_id", "updated_at"] and not any(r.get("asker") for m in last for r in m.get("replies") or []), keys)
check("1. the group lane answered nothing and holds nothing", CHARGED == [] and main._MEMBER_RUNNING == {}, CHARGED)
check("1. main.py wires the lane", api.group_queue() is not None and main._GROUP_QUEUE == [api.group_queue()])

# ═════ 2. with people ═════
AN, HA, OWNER = "an", "ha", "owner"
cfg = c.read_settings()
cfg["auth"] = {"username": "Chủ", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
LIMIT = {AN: 1.0}


def provider(q):
    if q.get("kind") == "spend":
        return LIMIT.get(q.get("user_id"), True)
    if q.get("kind") == "agent":
        return q.get("action") == "use"
    return q.get("kind") == "brain" or (q.get("kind") in ("route", "socket") and q.get("need") == access.MEMBER)


access.set_provider(provider, "test-group-app", kinds=["agent", "spend"])
WEB = {OWNER: client(), AN: client(), HA: client()}
for uid, name in ((AN, "An"), (HA, "Hà")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
for uid, login, word in ((OWNER, "Chủ", "matkhau-chu-1"), (AN, AN, "matkhau-an-1"), (HA, HA, "matkhau-ha-1")):
    r = WEB[uid].post("/auth/login", data={"username": login, "password": word}, headers=H)
    check(f"setup: {uid} signs in", r.status_code == 200, r.text[:200])

RUNS = []
usage_store._prices = lambda: {"staff/model": {"in": 3000, "out": 3000}, "owner/model": {"in": 3000, "out": 3000}}
main._chat_provider = lambda mcfg, only=None: ("openrouter", "api", "k", (
    "owner" if main.ai_accounts.acting() == OWNER else "staff") + "/model")
main._ai_card_open = lambda mcfg, prov: True
HOLD = threading.Event()


def fake_engine(prov, key, model, messages, reasoning, tools, route, **kw):
    RUNS.append((model, messages[-1]["content"], sorted(t["fn"] for t in tools)))

    async def events():
        while HOLD.is_set():
            await asyncio.sleep(0.02)
        yield {"type": "text", "content": "Ba tiêu đề"}
        yield {"type": "usage", "input": 100, "output": 100}        # 0.6 USD
    return events()


main._bot_stream_co_tool = fake_engine
FRAMES = {u: [] for u in WEB}


def listen(uid):
    with WEB[uid].websocket_connect("ws://localhost/ws", headers=H) as ws:
        while True:
            FRAMES[uid].append(ws.receive_json())


for uid in WEB:
    threading.Thread(target=listen, args=(uid,), daemon=True).start()
check("setup: three open pages", until(lambda: all(FRAMES.values())), {u: len(f) for u, f in FRAMES.items()})
for uid in (AN, HA):
    r = WEB[OWNER].post(f"/teams/{TID}/people", params={"brain": B}, headers=H, json={"user_id": uid})
    check(f"setup: {uid} is in the group", r.status_code == 200, r.text[:200])
TRACE.clear()


def an_asks(text):
    return WEB[AN].post(f"/me/teams/{TID}/messages", headers=H, json={"text": text, "client_msg_id": text,
                                                                     "agents": ["viet-bai"]}).json()


def texts(uid, mid):
    return [f["message"]["content"] for f in FRAMES[uid] if f.get("type") == "team_message"
            and f["message"].get("reply_to") == mid]


mid = an_asks("Gợi ý ba tiêu đề").get("message_id")
check("2. the answer reaches the live pages of the asker, another person and the owner", until(
    lambda: [texts(u, mid) for u in (AN, HA, OWNER)] == [["Ba tiêu đề"]] * 3), {u: texts(u, mid) for u in FRAMES})
check("2. it ran once, on the asker's model", [r[0] for r in RUNS] == ["staff/model"], RUNS)
check("2. no engine of the owner's lane and no judge ran", not [x for x in TRACE if ":" in x or x in ("judge", "router")], TRACE)


def usage():
    return [json.loads(x) for x in usage_store._EVENTS_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]


line = usage()[-1]
check("2. it is charged to An, in this group", (line["who"]["user"], line["who"].get("group"), line["model"])
      == (AN, TID, "staff/model"), line)
second = an_asks("Thêm ba cái nữa")["message_id"]
until(lambda: texts(AN, second))
third = an_asks("Và ba cái nữa")["message_id"]


def sees(uid, mid):
    page = WEB[uid].get(f"/me/teams/{TID}/messages", headers=H).json()["messages"]
    return (next(m for m in page if m["id"] == mid).get("answers") or [{}])[0]


check("2. then An's limit is used up: no model call", until(lambda: sees(AN, third).get("status") == "failed")
      and len(RUNS) == 2, (sees(AN, third), len(RUNS)))
check("2. An reads why, Hà only that it failed", "limit" in sees(AN, third).get("reason", "")
      and "reason" not in sees(HA, third) and sees(HA, third)["status"] == "failed", (sees(AN, third), sees(HA, third)))
r = WEB[HA].post(f"/me/teams/{TID}/messages", headers=H, json={"text": "Còn tôi?", "client_msg_id": "h1", "agents": ["viet-bai"]})
check("2. Hà still gets answers", until(lambda: texts(HA, r.json()["message_id"]) == ["Ba tiêu đề"]))
r = WEB[OWNER].post(f"/teams/{TID}/messages", params={"brain": B}, headers=H, json={
    "text": "Chủ hỏi", "client_msg_id": "c1", "mentions": [KEY["kiem-tra"]]}).json()
check("2. the owner asks in the same lane, on the owner's model", until(lambda: texts(HA, r["message_id"]) == ["Ba tiêu đề"])
      and RUNS[-1][0] == "owner/model" and not [x for x in TRACE if x.startswith("member_reply")], RUNS[-1:])
check("2. no tool that writes or asks for more was there", all(set(t) <= main.group_turn.BUILTIN_TOOLS for _m, _p, t in RUNS),
      RUNS[-1][2])

# ═════ 3. stopping ═════
LIMIT.clear()
HOLD.set()
mid = an_asks("Đang viết")["message_id"]
until(lambda: sees(AN, mid).get("status") == "running" and len(RUNS) == 5)
accounts.set_status(AN, accounts.LOCKED)
HOLD.clear()
check("3. An is locked while it is written: nothing is posted, the place is free", until(lambda: not main._MEMBER_RUNNING)
      and sees(HA, mid)["status"] == "failed" and texts(HA, mid) == [], sees(HA, mid))
time.sleep(0.3)
check("3. nor later", texts(OWNER, mid) == [])

print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
sys.stdout.flush()
os._exit(1 if _fails else 0)        # the three listeners still wait on their sockets
