// The owner's side of a group chat with people on the Teams page: who is in the group, adding and taking out, the group of
// a team, what is said before sending, and how far the answer to somebody's question is. Code: dashboard/team-people.js,
// with its hooks in teams.js. The page below is the real teams.js in a small document; only the server is a stand-in.
//
//     python tests/run.py --js team_people_block -v
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const D = path.resolve(__dirname, "../../dashboard");
const read = (f) => fs.readFileSync(path.join(D, f), "utf8").replace(/\r\n/g, "\n");
const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
const t = (k, v) => String(k in vi ? vi[k] : k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));
const P = require(path.join(D, "team-people.js"));
const LAZY = JSON.parse(read("index.html").match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]).teams
  .map((f) => f.split("?")[0].replace("/static/", ""));

const AN = { user_id: "an", name: "An" }, HA = { user_id: "ha", name: "Hà" }, BINH = { user_id: "binh", name: "Bình" };
const MEMBERS = [{ agent_key: "ag_1", slug: "viet-bai", name: "Viết bài", status: "active" },
  { agent_key: "ag_2", slug: "kiem-tra", name: "Kiểm tra", status: "active" }];
const TEAM = { team_id: "tm_1", session_id: "s1", name: "Nội dung", status: "active", members: MEMBERS, leader_key: "ag_1", caps: { mentions: 5 },
  counts: {} };
const NOTHING = { first: false, mandate: false, waiting_replies: 0, running_jobs: 0, waiting_jobs: 0 };
const data = (more) => Object.assign({ people: [], candidates: [BINH], will_stop: NOTHING, business_team: null, created_by_name: "Chủ" }, more);
const T = Object.assign({}, TEAM, { people: [AN] });
const BAD = "<b>x</b>";

const queue = [];
const check = (name, fn) => queue.push([name, fn]);
const turn = () => new Promise((r) => setImmediate(r));
async function settle() { for (let i = 0; i < 25; i++) await turn(); }

// ---- what the box for adding somebody says ----
const FIRST = { first: true, mandate: true, waiting_replies: 2, running_jobs: 1, waiting_jobs: 2 };
const READS_ALL = "Người này đọc được mọi tin từ bây giờ, kể cả kết quả việc bạn giao cho AI trong nhóm. AI sẽ chỉ trả lời khi được gọi tên.";
check("the fixed sentences, word for word", () => {
  assert.equal(vi["teams.people_reads_all"], READS_ALL);
  assert.equal(en["teams.people_reads_all"], "They can read every message from now on, including the results of jobs you give the AI here. The AI will answer only when called by name.");
  assert.equal(vi["teams.people_job_note"], "Mọi người trong nhóm đọc được kết quả.");
  assert.equal(en["teams.people_job_note"], "Everybody in the group can read the result.");
  assert.equal(vi["teams.people_mention_note"], "Nhóm có người: gõ @ để gọi trợ lý.");
  assert.equal(en["teams.people_mention_note"], "There are people here: type @ to call an assistant.");
});
check("the first person: the warning and everything that stops", () => assert.deepEqual(P.confirmText(FIRST, t),
  [READS_ALL, t("teams.people_stop_mandate"), t("teams.people_stop_replies", { n: 2 }), t("teams.people_jobs_go_on", { n: 3 })]));
check("only what there is to stop is named", () => assert.deepEqual(P.confirmText(Object.assign({}, FIRST, { mandate: false, waiting_replies: 0,
  running_jobs: 0, waiting_jobs: 1 }), t), [READS_ALL, t("teams.people_jobs_go_on", { n: 1 })]));
check("the second person: only who reads what", () => {
  assert.deepEqual(P.confirmText(Object.assign({}, FIRST, { first: false }), t), [READS_ALL]);
  assert.deepEqual(P.confirmText(undefined, t), [READS_ALL]);
});

// ---- before sending ----
check("a job here: everybody reads the result", () => assert.equal(P.composerNote(T, { asJob: true }, t), vi["teams.people_job_note"]));
check("no @ here: the assistants stay silent, said before sending", () => {
  assert.equal(P.composerNote(T, { text: "hi" }, t), vi["teams.people_mention_note"]);
  assert.equal(P.composerNote(T, { text: "  " }, t), "");
  assert.equal(P.composerNote(T, { text: "hi", agents: ["ag_1"] }, t), "");
  assert.equal(P.composerNote(T, { text: "@Hà hi", people: ["ha"] }, t), "");
  assert.equal(P.composerNote(Object.assign({}, T, { members: [] }), { text: "hi" }, t), "", "nobody to call");
  assert.equal(P.composerNote(Object.assign({}, T, { members: [Object.assign({}, MEMBERS[0], { status: "left" })] }), { text: "hi" }, t), "");
});
check("a group without people says nothing", () => {
  assert.equal(P.composerNote(TEAM, { asJob: true }, t), "");
  assert.equal(P.composerNote(Object.assign({}, TEAM, { people: [] }), { text: "hi" }, t), "");
});

// ---- the page ----
// `sv`: {staff, data, replies, refuse}; each may change while the page is open. `sv.calls`: every request.
async function open(sv, { plug = true } = {}) {
  sv = Object.assign({ staff: true, data: data(), msgs: [], team: TEAM, calls: [] }, sv);
  const doc = makeDocument(), on = {}, went = [], asked = [];
  doc.visibilityState = "visible";
  const make = doc.createElement;
  doc.createElement = (tag) => { const e = make(tag); if (tag === "template") e.content = e; return e; };
  const win = { t, ic: () => "", addEventListener: (n, f) => { (on[n] = on[n] || []).push(f); },
    matchMedia: (q) => ({ matches: /min-width: 1061px/.test(q) }), JavisNav: { go: (id) => went.push(id) } };
  win.confirm = (words) => { asked.push(words); return true; };
  const reply = (status, body) => ({ status, json: async () => JSON.parse(JSON.stringify(body)) });
  const fetch = async (url, init) => {
    const verb = (init && init.method) || "GET", [p] = url.split("?"), body = init && init.body ? JSON.parse(init.body) : null;
    sv.calls.push({ verb, p, body });
    if (sv.down && verb !== "GET") throw new TypeError("offline");
    if (sv.refuse && verb !== "GET") return reply(sv.refuse[0], { ok: false, error: sv.refuse[1] });
    if (p === "/teams") return reply(200, { ok: true, teams: [Object.assign({}, sv.team)], next: null });
    if (p === "/teams/tm_1" && verb === "GET") return reply(200, Object.assign({ ok: true, team: sv.team, typing: [], pinned: [] }, sv.staff ? { staff: true } : {}));
    if (p === "/teams/tm_1" || p.endsWith("/business-team")) return reply(200, { ok: true, team: sv.team });
    if (p === "/teams/tm_1/people" && verb === "GET") return reply(200, Object.assign({ ok: true }, sv.data));
    if (p === "/teams/tm_1/messages" && verb === "GET") return reply(200, { ok: true, messages: sv.msgs, has_more: false });
    if (p === "/teams/tm_1/messages") return reply(200, { ok: true, message_id: 99, created: true, notes: sv.notes || [] });
    if (p.endsWith("/queue")) return reply(200, { ok: true, running: [], waiting: [], blocked: [], finished: [], archived: [] });
    if (p.startsWith("/sessions/")) return reply(200, { ok: true, files: [], links: [], counts: { images: 0, files: 0, links: 0 } });
    return reply(200, { ok: true, skills: [] });
  };
  const ctx = { window: win, document: doc, fetch, console, Promise, AbortController, localStorage: { getItem: () => null, setItem() {} },
    clearTimeout, setTimeout: (f, ms) => setTimeout(f, ms > 500 ? 3600000 : 0).unref(), confirm: win.confirm,
    IntersectionObserver: undefined };
  win.document = doc;
  vm.createContext(ctx);
  for (const f of ["reactions.js"].concat(LAZY.filter((x) => /^team(s|-people)\.js$/.test(x)))) if (plug || f !== "team-people.js") vm.runInContext(read(f), ctx);
  const host = doc.createElement("div");
  doc.body.appendChild(host);
  win.JavisTeams.render(host);
  await settle(); await new Promise((r) => setTimeout(r, 5)); await settle();
  const p = { sv, win, doc, host, went, asked, $: (s) => host.querySelector(s), $$: (s) => host.querySelectorAll(s),
    block: () => p.$("[data-tp-root]"), text: () => (p.block() ? p.block().textContent : ""),
    tap: async (s) => { const e = typeof s === "string" ? p.$(s) : s; assert.ok(e, "nothing to tap: " + s); e.click(); await settle(); },
    emit: async (detail) => { (on["javis:team-event"] || []).forEach((f) => f({ detail })); await settle(); await new Promise((r) => setTimeout(r, 5)); await settle(); },
    raw: (detail) => (on["javis:team-event"] || []).forEach((f) => f({ detail })),
    type: (s) => p.$(".tm-input").type(s), hint: () => { const e = p.$(".tm-hint"); return e.hidden ? "" : e.textContent; },
    sent: () => sv.calls.filter((c) => c.verb !== "GET" && !/\/opened$/.test(c.p)),
    gets: (re) => sv.calls.filter((c) => c.verb === "GET" && re.test(c.p)).length };
  await p.tap('[data-tab="info"]');
  return p;
}
const actions = (p) => p.$$("[data-tp]").map((e) => e.getAttribute("data-tp"));

check("no staff accounts: the page is as before, and nothing more is asked", async () => {
  assert.equal(P.blockHtml(TEAM, null, t), "");
  const was = await open({ staff: false }, { plug: false }), now = await open({ staff: false });
  assert.equal(now.host.innerHTML, was.host.innerHTML);
  assert.deepEqual(now.sv.calls, was.sv.calls);
  assert.equal(now.block(), null);
  assert.ok(now.$(".tm-info-sec"), "the Info tab is open");
  now.type("hi");
  assert.equal(now.hint(), "");
});
check("who is in it, with a way to add and to take out", async () => {
  const p = await open({ data: data({ people: [AN, HA] }) });
  assert.ok(p.text().includes(t("teams.people_h", { n: 2 })) && p.text().includes("An") && p.text().includes("Hà"));
  assert.deepEqual(actions(p), ["add", "out", "out"]);
  p.$$(".tp-list .tm-ava").forEach((e) => assert.ok(/tm-ava-c\d/.test(e.className), "no colour: " + e.className));
  assert.ok(p.$(".tm-chat-head").textContent.includes(t("teams.people_count", { n: 2 })), "the head says there are people");
});
check("no second in command: asked for only while the group is the owner's alone", async () => {
  const none = Object.assign({}, TEAM, { leader_key: null });
  assert.ok(!(await open({ team: none, data: data({ people: [AN] }) })).$(".tm-banners").textContent.includes(vi["teams.no_leader"]));
  assert.ok((await open({ team: none })).$(".tm-banners").textContent.includes(vi["teams.no_leader"]));
});
check("nobody to add: why, and a way to Staff", async () => {
  const p = await open({ data: data({ candidates: [] }) });
  await p.tap('[data-tp="add"]');
  assert.ok(p.text().includes(vi["teams.people_none_add"]), p.text());
  const a = p.$('a[href="/ext/thinkos-business/"]');
  await p.tap(a);
  assert.deepEqual(p.went, ["ext:thinkos-business"]);
  const q = await open({ data: data({ candidates: [], business_team: { name: "Kinh doanh", gone: false } }) });
  await q.tap('[data-tp="add"]');
  assert.ok(q.text().includes(t("teams.people_none_add_team", { team: "Kinh doanh" })), q.text());
});
check("adding: picked, told what stops, then added; nothing is sent before", async () => {
  const p = await open({ data: data({ will_stop: FIRST }) });
  await p.tap('[data-tp="add"]');
  await p.tap('[data-tp="pick"]');
  P.confirmText(FIRST, t).forEach((line) => assert.ok(p.text().includes(line), line));
  assert.deepEqual(p.sent(), []);
  assert.equal(p.doc.activeElement.getAttribute("data-tp"), "yes", "the focus is on the answer");
  p.sv.data = data({ people: [BINH], candidates: [] });
  await p.tap('[data-tp="yes"]');
  assert.deepEqual(p.sent(), [{ verb: "POST", p: "/teams/tm_1/people", body: { user_id: "binh" } }]);
  assert.ok(p.text().includes(t("teams.people_added", { name: "Bình" })), p.text());
  assert.ok(!p.text().includes(READS_ALL));
  assert.equal(p.doc.activeElement.getAttribute("data-tp"), "add", "the focus stays in the block");
});
check("what stops is read again when somebody is picked", async () => {
  const p = await open({});
  await p.tap('[data-tp="add"]');
  p.sv.data = data({ will_stop: FIRST });
  await p.tap('[data-tp="pick"]');
  assert.ok(p.text().includes(vi["teams.people_stop_mandate"]), p.text());
});
check("a refusal and a lost connection are said, and the box stays", async () => {
  const p = await open({});
  await p.tap('[data-tp="add"]'); await p.tap('[data-tp="pick"]');
  p.sv.refuse = [400, "Chưa được " + BAD];
  await p.tap('[data-tp="yes"]');
  assert.ok(p.text().includes("Chưa được " + BAD) && p.$('[data-tp="yes"]') && !p.$('[data-tp="yes"]').disabled);
  assert.ok(!p.block().innerHTML.includes(BAD));
  p.sv.refuse = null; p.sv.down = true;
  await p.tap('[data-tp="yes"]');
  assert.ok(p.text().includes(vi["teams.people_unsure"]), p.text());
});
check("no: nothing is done", async () => {
  const p = await open({});
  await p.tap('[data-tp="add"]'); await p.tap('[data-tp="pick"]'); await p.tap('[data-tp="no"]');
  assert.deepEqual(p.sent(), []);
  assert.ok(!p.text().includes(READS_ALL));
  await p.tap('[data-tp="add"]'); await p.tap('[data-tp="pick"]');
  p.$('[data-tp="yes"]').fire("keydown", { key: "Escape" });
  await settle();
  assert.ok(!p.text().includes(READS_ALL) && !p.$(".tm-side").hidden, "Escape closes the box, not the panel");
});
check("taking somebody out", async () => {
  const p = await open({ data: data({ people: [AN, HA] }) });
  await p.tap('[data-tp="out"][data-uid="ha"]');
  assert.ok(p.text().includes(vi["teams.people_out_p"]) && !p.text().includes(vi["teams.people_out_last"]), p.text());
  p.sv.data = data({ people: [AN] });
  await p.tap('[data-tp="yes"]');
  assert.deepEqual(p.sent(), [{ verb: "DELETE", p: "/teams/tm_1/people/ha", body: null }]);
  assert.ok(p.text().includes(t("teams.people_taken", { name: "Hà" })));
});
check("the last one out: the group is the owner's again, and the goal is turned on by hand", async () => {
  const p = await open({ data: data({ people: [AN] }) });
  await p.tap('[data-tp="out"]');
  assert.ok(p.text().includes(vi["teams.people_out_last"]) && !p.text().includes(vi["teams.people_out_goal"]), "no goal here");
  const q = await open({ data: data({ people: [AN] }), team: Object.assign({}, TEAM, { mandate: { status: "paused" } }) });
  await q.tap('[data-tp="out"]');
  assert.ok(q.text().includes(vi["teams.people_out_goal"]), q.text());
});
check("a group of a team: its name and who made it", async () => {
  const p = await open({ data: data({ people: [AN], business_team: { name: "Kinh doanh", gone: false }, created_by_name: "An" }) });
  assert.ok(p.text().includes(t("teams.people_of_team", { team: "Kinh doanh", name: "An" })), p.text());
  assert.deepEqual(actions(p), ["add", "out"]);
});
const GONE = { people: [AN], business_team: { name: "Kinh doanh", gone: true }, created_by_name: "An" };
check("its team is gone: detach or archive, and what each does is said before", async () => {
  const p = await open({ data: data(GONE) });
  assert.deepEqual(actions(p).filter((x) => x === "detach" || x === "archive"), ["detach", "archive"]);
  for (const k of ["teams.people_gone", "teams.people_gone_wait", "teams.people_detach_p"]) {
    assert.ok(p.text().includes(t(k, { team: "Kinh doanh" })), k);
  }
  await p.tap('[data-tp="detach"]');
  assert.deepEqual(p.sent(), []);
  p.sv.data = data({ people: [AN] });
  await p.tap('[data-tp="yes"]');
  assert.deepEqual(p.sent(), [{ verb: "POST", p: "/teams/tm_1/business-team", body: { detach: true } }]);
  assert.ok(!p.text().includes("Kinh doanh"), p.text());
});
check("archiving from there", async () => {
  const p = await open({ data: data(GONE) });
  await p.tap('[data-tp="archive"]');
  assert.ok(p.text().includes(vi["teams.people_archive_p"]));
  await p.tap('[data-tp="yes"]');
  assert.deepEqual(p.sent(), [{ verb: "PATCH", p: "/teams/tm_1", body: { status: "archived" } }]);
});
check("an archived group: nobody is added, archive is not offered again", async () => {
  const p = await open({ team: Object.assign({}, TEAM, { status: "archived" }), data: data(GONE) });
  assert.deepEqual(actions(p), ["detach", "out"]);
});
check("archiving from the Team tab says that answers stop, when there are people", async () => {
  const p = await open({ data: data({ people: [AN] }) });
  await p.tap('[data-tab="team"]'); await p.tap("[data-team-archive]");
  assert.ok(p.asked[0].includes(vi["teams.people_archive_p"]), p.asked[0]);
  const q = await open({});
  await q.tap('[data-tab="team"]'); await q.tap("[data-team-archive]");
  assert.deepEqual(q.asked, [vi["teams.archive_confirm"]]);
});
check("names go in as text", async () => {
  const bad = { user_id: "x1", name: BAD };
  const p = await open({ data: data({ people: [bad], candidates: [{ user_id: "x2", name: BAD }], created_by_name: BAD, business_team: { name: BAD, gone: true } }) });
  assert.ok(!p.host.innerHTML.includes(BAD) && p.text().includes(BAD));
  await p.tap('[data-tp="add"]');
  assert.ok(!p.host.innerHTML.includes(BAD));
  await p.tap('[data-tp="pick"]');
  assert.ok(!p.host.innerHTML.includes(BAD));
  p.type("@b");
  assert.ok(!p.host.innerHTML.includes(BAD) && p.$(".tm-sug").textContent.includes(BAD));
});
check("a manager's change is followed, and an open box stays", async () => {
  const p = await open({ data: data({ people: [AN] }) });
  await p.tap('[data-tp="add"]');
  p.sv.data = data({ people: [AN, HA] });
  await p.emit({ type: "team_state", team_id: "tm_1" });
  assert.ok(p.text().includes(t("teams.people_h", { n: 2 })) && p.$('[data-tp="pick"]'), p.text());
  await p.tap('[data-tp="pick"]');
  p.sv.data = data({ people: [AN, HA, BINH], candidates: [] });
  await p.emit({ type: "team_state", team_id: "tm_1" });
  assert.ok(!p.$('[data-tp="yes"]'), "somebody else added them meanwhile");
});
check("a message alone does not ask for the people again", async () => {
  const p = await open({ data: data({ people: [AN] }) }), n = p.gets(/\/people$/);
  assert.equal(n, 1);
  await p.emit({ type: "team_message", team_id: "tm_1", message: { id: 5, ts: 5, author_kind: "member", author_ref: "an", author_name: "An", content: "hi", meta: {} } });
  assert.equal(p.gets(/\/people$/), n);
});
check("many to choose from: a field to find them, accents or not", async () => {
  const many = Array.from({ length: 12 }, (x, i) => ({ user_id: "u" + i, name: "Người " + i })).concat([{ user_id: "ha", name: "Hà" }]);
  const p = await open({ data: data({ candidates: many }) });
  await p.tap('[data-tp="add"]');
  p.$('[data-tp="find"]').type("ha");
  assert.deepEqual(p.$$('[data-tp="pick"]').filter((e) => !e.hidden).map((e) => e.getAttribute("data-uid")), ["ha"]);
  await p.emit({ type: "team_state", team_id: "tm_1" });
  p.$('[data-tab="info"]').click(); await settle();
  assert.deepEqual(p.$$('[data-tp="pick"]').filter((e) => !e.hidden).map((e) => e.getAttribute("data-uid")), ["ha"], "drawn anew: still what was looked for");
  p.$('[data-tp="find"]').type("zz");
  assert.ok(!p.$("[data-tp-nomatch]").hidden);
});

const LAN1 = { user_id: "lan", name: "Hà Lan" }, LAN2 = { user_id: "lan-2", name: " hà  LAN ".normalize("NFD") }, HA_LAN = { user_id: "halan", name: "Ha Lan" };
check("two of one name, in the group or to be added: each with its id, everywhere the owner chooses", async () => {
  const p = await open({ data: data({ people: [LAN1, AN], candidates: [LAN2, HA_LAN, BINH] }) });
  const row = (uid) => p.$('[data-tp="out"][data-uid="' + uid + '"]').closest("li");
  assert.ok(row("lan").querySelector(".tp-id").textContent === "lan" && !row("an").querySelector(".tp-id"), p.text());
  assert.equal(p.$('[data-tp="out"][data-uid="lan"]').getAttribute("aria-label"), t("teams.people_out_of", { name: "Hà Lan (lan)" }));
  assert.equal(p.$('[data-tp="out"][data-uid="an"]').getAttribute("aria-label"), t("teams.people_out_of", { name: "An" }));
  await p.tap('[data-tp="out"][data-uid="lan"]');
  assert.ok(p.$(".tp-box").textContent.includes(t("teams.people_out_h", { name: "Hà Lan (lan)" })), p.text());
  await p.tap('[data-tp="no"]'); await p.tap('[data-tp="add"]');
  const ids = p.$$('[data-tp="pick"]').map((e) => (e.querySelector(".tp-id") || { textContent: "" }).textContent);
  assert.deepEqual(ids, ["lan-2", "", ""], "another accent is another name");
  await p.tap('[data-tp="pick"][data-uid="lan-2"]');
  const title = p.$(".tp-box strong").textContent;
  assert.equal(title, t("teams.people_add_h", { name: LAN2.name + " (lan-2)" }));
  assert.equal(p.$(".tp-box").getAttribute("aria-label"), title);
  p.sv.data = data({ people: [LAN1, LAN2, AN], candidates: [] });
  await p.tap('[data-tp="yes"]');
  assert.ok(p.text().includes(t("teams.people_added", { name: LAN2.name + " (lan-2)" })), p.text());
});
check("an id looked for finds its person; a hostile id is text", async () => {
  const evil = '"><b id="q">x</b>', many = Array.from({ length: 9 }, (x, i) => ({ user_id: "u" + i, name: "Người " + i }));
  const p = await open({ data: data({ people: [LAN1, { user_id: evil, name: "Hà Lan" }], candidates: many.concat(LAN2) }) });
  assert.ok(!p.$("#q") && p.text().includes(evil));
  await p.tap(p.$$('[data-tp="out"]')[1]);
  assert.ok(!p.$("#q") && p.$(".tp-box strong").textContent.includes(evil));
  await p.tap('[data-tp="no"]'); await p.tap('[data-tp="add"]');
  const shown = () => p.$$('[data-tp="pick"]').filter((e) => !e.hidden).map((e) => e.getAttribute("data-uid"));
  p.$('[data-tp="find"]').type("lan-2");
  assert.deepEqual(shown(), ["lan-2"]);
  await p.tap('[data-tab="info"]');
  assert.deepEqual(shown(), ["lan-2"], "drawn anew");
});
check("names are counted once per draw", () => {
  let n = 0;
  const people = Array.from({ length: 200 }, (x, i) => ({ user_id: "u" + i, get name() { n++; return "Người " + i; } }));
  P.blockHtml(TEAM, data({ people, candidates: [] }), t);
  assert.ok(n < 2000, n + " reads");
});

// ---- @ and sending ----
check("@ offers people too; a person picked is called as a person, not as an assistant", async () => {
  const p = await open({ data: data({ people: [AN, HA] }) });
  p.type("@h");
  const keys = p.$$("[data-mention]").map((e) => e.getAttribute("data-mention"));
  assert.deepEqual(keys, ["person:ha"]);
  await p.tap('[data-mention="person:ha"]');
  assert.equal(p.$(".tm-input").value, "@Hà ");
  assert.ok(p.$(".tm-calls").textContent.includes("Hà"));
  assert.equal(p.hint(), "", "calling a person is not asking an assistant");
  p.type("@Hà xem giúp @Viết bài");
  await p.tap(".tm-send");
  const body = p.sent()[0].body;
  assert.deepEqual([body.people, body.mentions], [["ha"], ["ag_1"]]);
});
check("@all calls the assistants only; more than three are refused before sending, a job may have them", async () => {
  const four = MEMBERS.concat([3, 4].map((n) => ({ agent_key: "ag_" + n, slug: "a" + n, name: "A " + n, status: "active" })));
  const p = await open({ team: Object.assign({}, TEAM, { members: four }), data: data({ people: [AN] }) });
  p.type("@all hi");
  assert.equal(p.hint(), t("teams.hint_cap", { cap: 3 }));
  assert.ok(p.$(".tm-send").disabled && !p.$(".tm-calls").textContent.includes("An"));
  await p.tap(".tm-plus"); await p.tap(".tm-plus-menu .tm-asjob");
  assert.ok(!p.$(".tm-send").disabled);
  assert.ok(p.hint().includes(vi["teams.people_job_note"]), p.hint());
  const q = await open({ team: Object.assign({}, TEAM, { members: four }), data: data() });
  q.type("@all hi");
  assert.equal(q.hint(), t("teams.hint_all", { n: 4 }));
});
check("@all sends no person", async () => {
  const p = await open({ data: data({ people: [AN] }) });
  p.type("@all @An hi");
  assert.ok(p.$(".tm-calls").textContent.includes("@all (2)"), p.$(".tm-calls").textContent);
  p.type("@all hi");
  await p.tap(".tm-send");
  const body = p.sent()[0].body;
  assert.deepEqual([body.mention_all, body.mentions, "people" in body], [true, ["ag_1", "ag_2"], false]);
});
check("a reply to an assistant that calls a person asks the person only", async () => {
  const p = await open({ data: data({ people: [HA] }), msgs: [{ id: 5, ts: 5, author_kind: "agent", author_ref: "ag_1", content: "xong", meta: {} }] });
  await p.tap('[data-reply="5"]');
  p.type("tiếp đi");
  assert.equal(p.hint(), "", "the reply calls the assistant");
  p.type("@Hà xem nhé");
  await p.tap(".tm-send");
  assert.deepEqual([p.sent()[0].body.people, p.sent()[0].body.mentions], [["ha"], []]);
});
check("without people a message is sent as before", async () => {
  const p = await open({});
  p.type("@Viết bài hi");
  await p.tap(".tm-send");
  assert.deepEqual(Object.keys(p.sent()[0].body).sort(), ["as_job", "client_msg_id", "mentions", "text"]);
});
check("no @: said before sending, and not once more after it", async () => {
  const p = await open({ data: data({ people: [AN] }), notes: ["people_no_mention"] });
  p.type("hi");
  assert.equal(p.hint(), vi["teams.people_mention_note"]);
  await p.tap(".tm-send");
  assert.equal(p.$(".tm-note").hidden, true);
  const q = await open({ notes: ["people_no_mention"] });     // the page did not know yet that somebody came in
  q.type("hi");
  await q.tap(".tm-send");
  assert.ok(q.$(".tm-note").textContent.includes(vi["teams.note.people_no_mention"]));
});

check("an answer drawn anew while it comes in block by block is shown to its end", async () => {
  const p = await open({ data: data({ people: [AN] }) });
  const m = { id: 9, ts: 9, author_kind: "agent", author_ref: "ag_1", content: "Kết quả", task_id: "t1", task_title: "", meta: { job_result: true } };
  p.raw({ type: "team_message", team_id: "tm_1", message: m });
  assert.ok(p.$(".tm-rv-hide"), "it comes in block by block");
  p.raw({ type: "team_message", team_id: "tm_1", message: Object.assign({}, m, { task_title: "Viết dàn ý" }) });
  await p.emit({ type: "team_read", team_id: "tm_1" });
  assert.equal(p.$(".tm-rv-hide"), null);
  assert.ok(p.$('[data-mid="9"]').textContent.includes("Kết quả"));
});

// ---- the answers ----
const LONG_AGO = Date.now() / 1000 - 3000;
const asks = (rows) => [{ id: 7, ts: 7, author_kind: "member", author_ref: "an", author_name: "An", content: "hỏi", meta: {},
  replies: rows.map((r) => Object.assign({ agent_key: "ag_1", asker: "an", asker_name: "An", status: "queued", reason: "", detail: "", updated_at: LONG_AGO }, r)) }];
const line = async (row) => { const p = await open({ data: data({ people: [AN] }), msgs: asks([row]) }); p.line = p.$(".tm-reply"); return p; };
check("waiting, also for long: never called stuck, with a way to stop", async () => {
  const p = await line({});
  assert.ok(p.line.textContent.includes(t("teams.people_waiting", { asker: "An" })), p.line.textContent);
  assert.ok(!p.line.textContent.includes(vi["teams.reply.stuck"]) && !p.$("[data-retry]"));
  await p.tap("[data-answer-stop]");
  assert.deepEqual(p.sent(), [{ verb: "POST", p: "/teams/tm_1/messages/7/replies/ag_1/stop", body: null }]);
});
check("being written: who it answers, with a way to stop", async () => {
  const p = await line({ status: "running" });
  assert.ok(p.line.textContent.includes(t("teams.people_answering", { asker: "An" })) && p.$("[data-answer-stop]"), p.line.textContent);
  const q = await line({ status: "running", asker: "owner", asker_name: "Chủ" });
  assert.ok(q.line.textContent.includes(t("teams.people_answering", { asker: vi["teams.people_you"] })), q.line.textContent);
});
check("failed: why, and Try again only for the owner's own question", async () => {
  const p = await line({ status: "error", reason: "limit", detail: "Bạn đã hết hạn mức" });
  assert.ok(p.line.textContent.includes(vi["teams.reply.why.limit"]) && !p.line.textContent.includes("Bạn đã"), p.line.textContent);
  assert.ok(!p.$("[data-retry]") && !p.$("[data-answer-stop]"));
  const q = await line({ status: "error", reason: "stopped", asker: "owner" });
  assert.ok(q.$("[data-retry]") && q.line.textContent.includes(vi["teams.reply.why.stopped"]));
  const old = await line({ status: "error", reason: "people_joined", asker: "", asker_name: undefined });
  assert.ok(old.$("[data-retry]"), "the owner's own, from before somebody came in");
});
check("what an engine said: the owner reads theirs as it is, somebody else's as what that person reads", async () => {
  const q = await line({ status: "error", reason: "engine", detail: "Mất quá lâu " + BAD, asker: "owner" });
  assert.ok(q.line.textContent.includes("Mất quá lâu") && !q.line.textContent.includes(vi["teams.reply.why.engine"]) && !q.line.innerHTML.includes(BAD));
  const p = await line({ status: "error", reason: "engine", detail: "Bạn chưa được cấp model" });
  assert.ok(p.line.textContent.includes(t("teams.people_they_read", { name: "An", text: "Bạn chưa được cấp model" })), p.line.textContent);
});
check("an engine that can only write text here says so to the owner who asked", async () => {
  const q = await line({ status: "done", asker: "owner", text_only: true });
  assert.ok(q.line && q.line.textContent.includes(vi["teams.people_text_only"]));
  assert.equal((await line({ status: "done" })).line, null);
  assert.equal((await line({ status: "done", text_only: true })).line, null);
});
check("a name in an answer's line goes in as text", async () => {
  const p = await line({ status: "running", asker_name: BAD });
  assert.ok(p.line.textContent.includes(BAD) && !p.line.innerHTML.includes(BAD));
});
check("a stop that came too late reads the chat again", async () => {
  const p = await line({ status: "running" }), n = p.gets(/\/messages$/);
  await p.tap("[data-answer-stop]");
  assert.ok(p.gets(/\/messages$/) > n);
});

check("every word in both languages, no long dash", () => {
  const src = read("team-people.js") + read("teams.js"), keys = [...new Set(src.match(/"teams\.people_[a-z_]+"/g).map((k) => k.slice(1, -1)))];
  assert.ok(keys.length > 20);
  keys.forEach((k) => { assert.ok(vi[k] && en[k], k); assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k); });
  Object.keys(vi).filter((k) => k.startsWith("teams.people_")).forEach((k) => assert.ok(keys.includes(k), "not used: " + k));
});
check("nothing is added to the start-up JS", () => {
  assert.ok(LAZY.includes("team-people.js") && LAZY.indexOf("team-people.js") < LAZY.indexOf("teams.js"));
  assert.equal(read("index.html").split("team-people.js").length, 2);
});

(async () => {
  let failed = 0;
  for (const [name, fn] of queue) {
    try { await fn(); console.log("ok   " + name); }
    catch (e) { console.error("FAIL " + name + ": " + (e && e.stack || e).toString().split("\n").slice(0, 6).join("\n     ")); failed++; }
  }
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
  process.exit(0);
})();
