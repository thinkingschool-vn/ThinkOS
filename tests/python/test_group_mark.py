"""An assistant's answer in a team with people ("group_answer") is written from staff members' words. Every reader of
team messages either shows it to somebody who may read it or leaves it out: it never enters a prompt that runs with the
owner's rights.

    python tests/run.py group_mark -v      (no network, no model call: the engine is a recorder)

One team, one person's message ("HA-SAYS"), one group answer ("GROUP-SAYS"), one owner message, one assistant answer.
The group answer is stored directly: nothing in production writes this kind yet. The numbers of the checks are the
cases of the inventory in the stage 2 plan.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-mark-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHARED = _BRAINS / "Shared"
for d in (_STATE, SHARED / "agents"):
    d.mkdir(parents=True)
for slug, name in (("viet-bai", "Viết bài"), ("kiem-tra", "Kiểm tra")):
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Member\n---\nYou are {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import accounts             # noqa: E402
import chat_recall          # noqa: E402
import compaction           # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import sessions             # noqa: E402
import share_render         # noqa: E402
import team_long_memory     # noqa: E402
import team_people          # noqa: E402
import team_store           # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def refused(fn, kind=ValueError):
    try:
        fn()
    except kind:
        return True
    return False


api, ss = main._TEAM_API, main.get_store()
started, frames = [], []


def _spawn(coro):
    started.append(getattr(getattr(coro, "cr_code", None), "co_name", ""))
    coro.close()


async def _noop():
    return None


api.deps.spawn = _spawn
api.deps.broadcast = lambda ev: (frames.append(ev), _noop())[1]
B = str(SHARED)
OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
H = {"host": "localhost", "origin": "http://localhost"}
web = TestClient(main.app, base_url="http://localhost")
check("setup: the owner signs in",
      web.post("/auth/login", data={"username": "admin", "password": OWNER_PW}, headers=H).status_code == 200)


def new_team(name):
    r = web.post("/teams", params={"brain": B}, headers=H,
                 json={"name": name, "members": ["viet-bai", "kiem-tra"], "leader_slug": "viet-bai"})
    return r.json()["team"]


team = new_team("Nội dung")
TID, SID = team["team_id"], team["session_id"]
keys = {m["slug_at_join"]: m["agent_key"] for m in api.teams().members(TID)}
KEY, OTHER = keys["viet-bai"], keys["kiem-tra"]
runner = api.runner()
AN, HA = "an", "ha"
accounts.create(AN, "An", "matkhau-an-1")
accounts.create(HA, "Hà", "matkhau-ha-1")
api.teams().add_person(TID, AN)
api.teams().add_person(TID, HA)

prompts = []


def _engine_for(team_, key, role):
    async def run_(req):
        prompts.append(json.dumps(req, ensure_ascii=False, default=str))
        return {"text": "OK-ANSWER"}
    return "fake", "fake", run_


runner.engine_for = _engine_for
# With people in, no turn of the owner's runs at all (test_group_switch.py). What these checks ask is what such a turn
# would read: the turns after the last person left read the same history. So here the runner sees nobody.
runner.people_state = lambda _team_id: "none"

GROUP = sessions.GROUP_ANSWER if hasattr(sessions, "GROUP_ANSWER") else "group_answer"


def drop(where, *args):
    ss._write(lambda con: con.execute(f"DELETE FROM messages WHERE {where}", args) and None)


def group_answer(text, sid=SID, **meta):
    return ss.append_team_message(sid, GROUP, text, author_kind=GROUP, author_ref=KEY, meta=dict({"asker": AN}, **meta))[0]


owner_mid, _ = ss.append_team_message(SID, "user", "OWNER-SAYS", author_kind="owner")
agent_mid, _ = ss.append_team_message(SID, "assistant", "AGENT-SAYS", author_kind="agent", author_ref=KEY,
                                      meta={"role": "leader_reply", "status": "done", "applied": True})
ha_mid, _ = ss.append_team_message(SID, "member", "HA-SAYS", author_kind="member", author_ref=HA)
group_mid = group_answer("GROUP-SAYS")
STAFF_WORDS = ("HA-SAYS", "GROUP-SAYS")

# ---- the store ----
for role, kind, ref in (("assistant", GROUP, KEY), (GROUP, "agent", KEY), (GROUP, GROUP, "")):
    check(f"the store refuses role {role!r}, kind {kind!r}, author {bool(ref)}",
          refused(lambda: ss.append_team_message(SID, role, "x", author_kind=kind, author_ref=ref)))
idem, _ = ss.append_team_message(SID, GROUP, "GROUP-SAYS", author_kind=GROUP, author_ref=KEY, client_msg_id="g2",
                                 meta={"asker": AN})
check("a stored group answer's client id cannot be claimed by another author",
      refused(lambda: ss.append_team_message(SID, "user", "x", author_kind="owner", client_msg_id="g2")))
check("the owner's send never resolves to a group answer",
      refused(lambda: runner.submit(TID, "x", client_msg_id="g2", as_job=True), team_store.TeamError))
drop("id=?", idem)

# ---- 1. prompts of every turn with the owner's rights ----


def every_owner_turn():
    t = api.teams().get(TID)
    step = {"kind": "work", "brief": "b", "input_refs": [str(owner_mid), str(ha_mid), str(group_mid)]}
    task = {"id": "t1", "title": "Job", "team_rev": 1, "intent": "Do it"}
    for role in ("work", "plan", "leader_reply", "synthesize"):
        yield runner._context(t, KEY, role, task, step)
    yield json.dumps([runner._judge_history(t), runner._judge_members(t), main._agent_judge_history(f"team:{TID}"),
                      runner._judge_message_ctx(TID, owner_mid, "OWNER-SAYS", [KEY]), runner._route_ctx(TID, owner_mid),
                      runner._older_summary(t, 0, KEY)], ensure_ascii=False, default=str)


def reads(fn):
    return list(fn())


got = reads(every_owner_turn)
check("1. no staff words in work, plan, judge, router and summary prompts",
      not any(w in p for p in got for w in STAFF_WORDS), got[-1])
check("1. control: the owner's and the assistant's words are there", "OWNER-SAYS" in got[0] and "AGENT-SAYS" in got[0])
check("1. a summary count leaves both out", ss.team_message_count(SID, people=False) == 2)

# ---- 2. the assistant's last turn ----
check("2. a group answer is not the assistant's last turn", ss.last_message_id_by(SID, KEY) == agent_mid,
      ss.last_message_id_by(SID, KEY))

# ---- 3. the owner's own reads ----
found = [m["id"] for m in runner.search(TID, "GROUP-SAYS")]
check("3. the owner still finds it, and it counts as unread", found == [group_mid] and ss.team_unread(SID, 0)["n"] == 3,
      (found, ss.team_unread(SID, 0)))
check("3. it belongs to no job", ss.team_message(SID, group_mid)["task_id"] is None)
check("3. it is never the main chat's unread reply",
      ss.agent_activity(None, {"viet-bai": 0})["viet-bai"]["n"] == 0)

# ---- 4. nothing starts from it ----
note = {"decision_id": 1, "agent_key": OTHER, "react": "like", "score": 1.0}
peer_notes = []
proposal = group_answer("GROUP-SAYS", proposal={"title": "P", "brief": "GROUP-SAYS"})
prompts.clear()
asyncio.run(runner._volunteer_turn(TID, OTHER, group_mid, 1, {"reason": ""}))
check("4. a volunteer turn on it reads none of it", prompts and not any(w in p for p in prompts for w in STAFF_WORDS),
      prompts)
drop("content='OK-ANSWER'")
started.clear()
check("4. no reaction, volunteer, wait or proposal starts from it",
      runner._judge_reactions_apply(TID, group_mid, [note]) == []
      and runner._agent_react(TID, OTHER, {"message_id": group_mid, "value": "like"}, peer_notes, "n1") is None
      and runner._peer_feedback_op(TID, OTHER, "work", {"message_id": group_mid, "note": "n"}, peer_notes, "n2", "t",
                                   "") is None
      and runner._judge_related_ctx(TID, group_mid, KEY, [{"agent_key": OTHER}], f"msg:{group_mid}") is None
      and refused(lambda: runner.retry_reply(TID, group_mid, KEY), team_store.TeamError)
      and refused(lambda: runner.accept_proposal(TID, proposal), team_store.TeamError)
      and refused(lambda: runner.reject_proposal(TID, proposal), team_store.TeamError) and started == [], started)
drop("id=?", proposal)

# ---- 5. feedback ----
check("5. the owner cannot react to it", refused(lambda: runner.react(TID, group_mid, "like", nonce="r0"),
                                                 team_store.TeamError))
logs = []
for n, (mid, reactor, src) in enumerate(((group_mid, "owner", "owner"), (ha_mid, "owner", "owner"),
                                         (agent_mid, "owner", "owner"), (group_mid, f"agent:{OTHER}", "member"),
                                         (agent_mid, f"agent:{OTHER}", "member"))):
    logs.append(api.teams().set_reaction_ex(
        team_id=TID, session_id=SID, message_id=mid, agent_key=KEY, task_id=None, content_sha="x", value="sad",
        comment=f"note {n}", nonce=f"r{n + 1}", reactor=reactor, source_kind=src)["log_id"])
t = api.teams().get(TID)
learning_text = "\n".join(runner._feedback_lines(t, KEY) + runner._peer_feedback_lines(t, KEY))


class _Waiting:
    """The team store, with every stored reaction still waiting for its review."""

    def unconsumed_feedback(self, team_id, statuses, limit=12):
        return api.teams().recent_feedback(team_id, KEY, 0, limit)


feedback_text = "\n".join(team_long_memory.unconsumed_feedback_lines(_Waiting(), ss, t, lambda k: k, KEY))
projector = main._feedback_projector()
review = [projector.review_source(f"rx:team:{i}") for i in logs]
review_text = json.dumps(review, ensure_ascii=False, default=str)
check("5. a stored reaction on it teaches nothing",
      not any(w in learning_text + feedback_text + review_text for w in STAFF_WORDS),
      (learning_text, feedback_text, review_text))
check("5. control: a reaction on the assistant's own answer still teaches",
      "AGENT-SAYS" in learning_text and "AGENT-SAYS" in feedback_text and "AGENT-SAYS" in review_text
      and [r is None for r in review] == [True, True, False, True, False], (feedback_text, review))

# ---- 6. steps ----
ctx = runner._context(t, KEY, "work", {"id": "t1", "title": "Job", "team_rev": 1, "intent": "Do it"},
                      {"kind": "work", "brief": "b", "input_refs": [str(group_mid)]})
inputs = [] if "Đầu vào:" not in ctx else [ctx]
later = group_answer("GROUP-SAYS")
newer = runner._newer_member_messages(t, {"agent_key": OTHER, "input_refs": [agent_mid]}, None)
check("6. a step input that names it is empty, and no synthesis is repeated", (inputs, newer) == ([], []),
      (inputs, newer))
drop("id=?", later)

# ---- 7. pins ----


def pin(mid):
    return web.post(f"/teams/{TID}/messages/{mid}/decision", params={"brain": B}, headers=H, json={"on": True})


check("7. it cannot be pinned", pin(group_mid).status_code == 409 and ss.team_decisions(SID) == [])
ss.update_team_message_meta(SID, group_mid, {"decision": True})
check("7. one marked as pinned anyway is no instruction", ss.team_decisions(SID) == [])
ss.update_team_message_meta(SID, group_mid, {"decision": False})

# ---- 8. the owner's page ----


def owner_page(tid=TID):
    return {m["id"]: m for m in web.get(f"/teams/{tid}/messages", params={"brain": B, "limit": 200},
                                         headers=H).json()["messages"]}


def owner_last(tid=TID):
    return {x["team_id"]: x for x in web.get("/teams", params={"brain": B}, headers=H).json()["teams"]}[tid]["last"]


row = owner_page()[group_mid]
check("8. the owner sees who was answered", row["author_name"] == "Viết bài" and row["answer_to"] == "An", row)
check("8. the list row and a search hit name them too",
      (owner_last()["author_kind"], owner_last()["author"], owner_last()["answer_to"]) == (GROUP, "Viết bài", "An")
      and runner.search(TID, "GROUP-SAYS")[0]["author_name"] == "Viết bài", owner_last())
view = runner.message_view(t, ss.team_message(SID, group_mid))
check("8. a live frame names them too", (view.get("author_name"), view.get("answer_to")) == ("Viết bài", "An"), view)
check("8. the other rows are as before", "answer_to" not in owner_page()[agent_mid]
      and "author_name" not in owner_page()[agent_mid] and "author_name" not in owner_page()[owner_mid])
by_owner = group_answer("FOR-OWNER", asker="owner")
check("8. asked by the owner, it says so", owner_page()[by_owner]["answer_to"] in ("Chủ team", "Owner"),
      owner_page()[by_owner])
drop("id=?", by_owner)

# ---- 9. learning, recall, compaction, export, search ----
lf = main.learn_feature
brain_key = t["brain_id"]
web_chat = ss.create_session(brain=brain_key, channel="web")
ss.append_message(web_chat, GROUP, "GROUP-SAYS alpha beta gamma delta")
ss.append_message(web_chat, "user", "Owner words")
seen = []


async def _summary(*a, **k):
    seen.append(json.dumps([str(x) for x in a], ensure_ascii=False))
    return
    yield


asyncio.run(compaction.maybe_compact(ss, web_chat, "p", "k", "m", _summary, keep=0, min_chunk=1))
texts = [lf._build_digest(brain_key, [SID, web_chat]),
         json.dumps(chat_recall.recall(ss, "GROUP-SAYS alpha beta gamma delta", brain=brain_key)),
         json.dumps(seen), json.dumps(share_render.tin_cong_khai(ss.get_messages(web_chat)), ensure_ascii=False),
         json.dumps(main._github_session_info(SID), ensure_ascii=False),
         json.dumps([m for m in ss.search("GROUP-SAYS", brain=brain_key) if m["session_id"] == SID])]
hits = [i for i, x in enumerate(texts) if "GROUP-SAYS" in x]
check("9. learning, recall, compaction, export and chat search have none of it", hits == [] and seen, (hits, texts))
pulse_mid, _ = ss.append_team_message(SID, "assistant", "PULSE", author_kind="agent", author_ref=KEY)
after_pulse = group_answer("GROUP-SAYS")
check("9. it is no message an assistant's pulse wrote, and no answer of the owner to one",
      main._pulse_seen_resolve(f"team:{TID}", [group_mid], SID) == []
      and not main._pulse_interacted({"message_id": pulse_mid, "context_ref": f"team:{TID}"}))
drop("id IN (?, ?)", pulse_mid, after_pulse)

# ---- 10. quoting ----


def body_of(text, **more):
    return dict({"text": text, "client_msg_id": f"q{time.monotonic_ns()}"}, **more)


def send(tid=TID, words="GROUP-SAYS", **more):
    sid = api.teams().get(tid)["session_id"]
    before = ss.count_messages(sid)
    r = web.post(f"/teams/{tid}/messages", params={"brain": B}, headers=H, json=body_of(f"> X: {words}\n\ndo it", **more))
    send.last = r
    return r.status_code, ss.count_messages(sid) - before


attached = []
_attach = api.deps.attach
api.deps.attach = lambda team_, asked: attached.append(asked) or []
check("10. quoting it into a job is refused, and nothing is stored",
      send(quote_of=group_mid, as_job=True, attachments=[{"path": "a.txt", "name": "a.txt"}]) == (409, 0)
      and attached == [], (send.last.text, attached))
api.deps.attach = _attach
check("10. a person's message is held the same way", send(quote_of=ha_mid, as_job=True) == (409, 0), send.last.text)
check("10. a quote that names no message of this team is held too",
      send(quote_of=999999, as_job=True) == (409, 0) and send(quote_of="x") == (400, 0), send.last.text)
check("10. the runner refuses it for any other caller", refused(
    lambda: runner.submit(TID, "x", client_msg_id="qq", as_job=True, quote_of=group_mid), team_store.TeamError))
check("10. quoting an assistant's answer into a job works as before",
      send(words="AGENT-SAYS", quote_of=agent_mid, as_job=True) == (200, 1), send.last.text)
plain = ss.team_message(SID, send.last.json()["message_id"])
check("10. and its stored message is as before", "quotes_person" not in plain["meta"] and "AGENT-SAYS" in plain["content"])
drop("id=?", plain["id"])

# An owner message that quotes a person is allowed while people are in the team, and it stays in the chat. The quoted
# words still must not ride into a later prompt inside a message whose author is the owner.
sub = runner.submit(TID, "[SKILL: viet-email\nx]\n\n> Hà: HA-SAYS\n> GROUP-SAYS\n\nOWNER-ADDS", client_msg_id="qs1",
                    quote_of=ha_mid, mentions=[KEY])
quoted_mid = sub["message_id"]
check("10. the owner still reads the quote in the chat", "HA-SAYS" in ss.team_message(SID, quoted_mid)["content"])
prompts.clear()
asyncio.run(runner.run_replies(sub))
check("10. the turn it starts reads the owner's own words only",
      prompts and all("OWNER-ADDS" in p for p in prompts)
      and not any(w in p for p in prompts for w in STAFF_WORDS), prompts)
ss.update_team_message_meta(SID, quoted_mid, {"decision": True})
later_reads = reads(every_owner_turn) + [runner._context(
    api.teams().get(TID), KEY, "work", {"id": "t", "title": "J", "team_rev": 1, "intent": "i"},
    {"kind": "work", "brief": "b", "input_refs": [str(quoted_mid)]})]
prompts.clear()
asyncio.run(runner._volunteer_turn(TID, OTHER, quoted_mid, 1, {"reason": ""}))
check("10. no later prompt reads the quoted words, as history, decision, step input or volunteer turn",
      "OWNER-ADDS" in later_reads[0] and prompts
      and not any(w in p for p in later_reads + prompts for w in STAFF_WORDS), (later_reads[0], prompts))
info = main._github_session_info(SID)
check("9 again. after a quoting message, the pull request and its review read the owner's words only",
      "OWNER-ADDS" in info["task"] and not any(w in json.dumps(info, ensure_ascii=False) for w in STAFF_WORDS), info)
generic = [ss.get_messages(SID), ss.get_messages_page(SID, 200)["messages"],
           ss.get_messages_page(SID, 200, with_tools=False)["messages"]]
mine = [[m for m in rows_ if m["id"] == quoted_mid][0] for rows_ in generic]
check("10. the reads that know no author (main chat history, voice, public share) have none of the quote either",
      all("OWNER-ADDS" in m["content"] and not any(w in m["content"] for w in STAFF_WORDS)
          and "quotes_person" not in m for m in mine), mine)
for label, text, want in (
        ("a quoted line the owner typed is kept", "> Hà: HA-SAYS\n>\n> more\n\nmine\n> typed\nend", "mine\n> typed\nend"),
        ("a reply that is only such a line", "> Hà: HA-SAYS\n\n> typed", "> typed"),
        ("a skill block stands before the quote", "[SKILL: x\ny]\n\n> Hà: HA-SAYS\n\n> typed", "[SKILL: x\ny]\n\n\n> typed")):
    words = sessions.owner_words({"content": text, "meta": {"quotes_person": 1}})
    check(f"10. {label}", words == want, repr(words))
check("10. without the mark nothing is dropped", sessions.owner_words({"content": "> a\n\nb", "meta": {}}) == "> a\n\nb")
some_mid = group_answer("FOR-AN", audience=[AN])
code = send(quote_of=some_mid)
check("10. an answer only some may read is not quoted in the group, and says why", code == (409, 0)
      and send.last.json()["error"] in ("Câu trả lời này chỉ một số người đọc được, không trích vào nhóm được.",
                                        "Only some people can read this answer, so it cannot be quoted in the group."),
      (code, send.last.text))
ss._write(lambda con: con.execute("UPDATE messages SET meta_json='{broken' WHERE id=?", (some_mid,)) and None)
check("10. nor one whose meta cannot be read", send(quote_of=some_mid) == (409, 0), send.last.text)
unread = team_people.clean_message(ss.team_message(SID, some_mid), AN, lambda key: "Viết bài", "chu")
ss._write(lambda con: con.execute("UPDATE messages SET meta_json='[]' WHERE id=?", (some_mid,)) and None)
unread2 = team_people.clean_message(ss.team_message(SID, some_mid), AN, lambda key: "Viết bài", "chu")
check("audience: a stored meta that cannot be read hides the answer", unread.get("hidden") is True
      and unread2.get("hidden") is True and "FOR-AN" not in json.dumps([unread, unread2]), (unread, unread2))
drop("id=?", some_mid)
check("10. a quote id no store can hold is a bad request",
      [send(quote_of=n) for n in (2 ** 63, -1, 0, True)] == [(400, 0)] * 4, send.last.text)
check("10. quoting that message again is held like the person's own", send(quote_of=quoted_mid, as_job=True) == (409, 0))
api.teams().remove_person(TID, AN)
check("10. one person left: a plain quote is still sent", send(quote_of=group_mid) == (200, 1), send.last.text)
api.teams().remove_person(TID, HA)
check("10. nobody left: even a plain quote is refused", send(quote_of=group_mid) == (409, 0), send.last.text)
check("10. nobody left: quoting an assistant is as before", send(quote_of=agent_mid) == (200, 1), send.last.text)

solo = new_team("Solo")
check("10. there, a quoted message that is gone is sent as before",
      send(solo["team_id"], quote_of=999999, as_job=True) == (200, 1), send.last.text)
solo_mid, _ = ss.append_team_message(solo["session_id"], "assistant", "A", author_kind="agent", author_ref=KEY)
check("10. a team that never had a person: a quote changes nothing",
      send(solo["team_id"], quote_of=solo_mid, as_job=True) == (200, 1)
      and "quotes_person" not in ss.team_message(solo["session_id"], send.last.json()["message_id"])["meta"])

# ---- what a person sees ----


def clean_for(viewer, **meta):
    return team_people.clean_message({"id": 9, "ts": 1, "role": GROUP, "author_kind": GROUP, "author_ref": KEY,
                                      "content": "GROUP-SAYS", "meta": dict({"asker": AN}, **meta)}, viewer,
                                     lambda key: "Viết bài", "chu")


def hidden(viewer, audience):
    out = clean_for(viewer, audience=audience)
    return bool(out.get("hidden")) and "GROUP-SAYS" not in json.dumps(out)


check("audience: in it, out of it, nobody",
      [hidden(v, a) for v, a in ((AN, [AN]), (HA, [AN]), (HA, []))] == [False, True, True])
check("audience: a broken one is nobody's", hidden(AN, None) and hidden(AN, "an"))
clean = clean_for(HA)
check("without an audience everybody in the team reads it", clean["content"] == "GROUP-SAYS" and "hidden" not in clean
      and (clean["author_kind"], clean["author_ref"], clean["author_name"], clean["answer_to"])
      == ("agent", "", "Viết bài", "An"), clean)
check("hidden: the words say so", clean_for(HA, audience=[])["content"] in (
    "Câu trả lời này không dành cho bạn.", "This answer is not for you."), clean_for(HA, audience=[]))
check("hidden: no file name leaks", "x.pdf" not in json.dumps(clean_for(HA, audience=[], files=[{"name": "x.pdf"}])))
both = [clean_for(AN, audience=[AN, HA]), clean_for(HA, audience=[AN])]
check("staff never get the audience", all("audience" not in json.dumps(x) and "asker" not in json.dumps(x)
                                          and AN not in json.dumps(x["meta"]) for x in both), both)
check("asked by the owner: the owner's name", clean_for(HA, asker="owner")["answer_to"] == "chu")

# ---- the previous version ----


def old_filter(rows, kinds):
    return [m["id"] for m in rows if m["author_kind"] in kinds]


rows = ss.get_team_messages_page(SID, 200)["messages"][:4]
check("the previous version leaves it out too", old_filter(rows, ("owner", "agent", "system")) == [owner_mid, agent_mid],
      [(m["id"], m["author_kind"]) for m in rows])

print()
if _fails:
    print(f"FAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("ALL OK")
