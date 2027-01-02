/* The Groups page of an account that is not the owner (dashboard/member-groups.js, member-groups-model.js, 2027-01-02).
   Section 9 of docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

       node tests/js/test_member_groups.js

   Runs the real page in a small document (_dom.js) with the real answer renderer (chat-render.js), shared blocks
   (ui-kit.js) and words; only the server and the other pages are stand-ins. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const P = require("../../dashboard/member-groups-model.js");
const L = require("../../dashboard/rail-layout.js");
const N = require("../../dashboard/nav-map.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
const t = (k, v) => String(vi[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));

let failed = 0;
const queue = [];
const check = (name, fn) => queue.push([name, fn]);
const ids = (list) => list.map((m) => m.id);
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const turn = () => new Promise((r) => setImmediate(r));
async function settle() { for (let i = 0; i < 20; i++) await turn(); }

const NOW = Math.floor(Date.now() / 1000);
const said = (id, more) => Object.assign({ id, ts: NOW - 9000 + id, content: "tin " + id, author_kind: "member", author_ref: "ha", author_name: "Hà",
  reply_to: null, meta: {} }, more);
const own = (id, more) => said(id, Object.assign({ author_ref: "an", author_name: "An", mine: true }, more));
const reply = (id, more) => said(id, Object.assign({ author_kind: "agent", author_ref: "", author_name: "Viết bài", answer_to: "An" }, more));
const group = (id, more) => Object.assign({ team_id: id, name: "Nhóm " + id, description: "", status: "active", avatar_image: "", muted: false,
  unread: { n: 0, at: 0 }, last: null, business_team_name: "Kinh doanh", inside: true, can_manage: false }, more);
const PEOPLE = [{ user_id: "an", name: "An" }, { user_id: "ha", name: "Hà" }, { user_id: "vy", name: "Vy" }];
const AGENTS = [{ ref: "viet-bai", name: "Viết bài", mine: true }, { ref: "video", name: "Video", mine: false },
  { ref: "lan-1", name: "Lan", mine: true }, { ref: "lan-2", name: "Lan", mine: true }, { ref: "kiem-tra", name: "Kiểm tra", mine: true }];
const agentPick = (id, name, at) => Object.assign({ kind: "agent", id, name }, at === undefined ? {} : { at });

// ---- who a message calls ----
check("the picker calls who was picked, two of one name too", () => {
  assert.deepEqual(P.bodyOf({ text: "@Lan ơi", picks: [agentPick("lan-2", "Lan")] }).agents, ["lan-2"]);
  assert.deepEqual(P.bodyOf({ text: "@Lan và @Lan", picks: [agentPick("lan-2", "Lan"), agentPick("lan-1", "Lan")] }).agents, ["lan-2", "lan-1"]);
});
check("a name typed by hand calls nobody", () => assert.deepEqual(P.bodyOf({ text: "@Viết bài ơi", picks: [] }).agents, []));
check("a pick deleted from the text is not sent", () => {
  assert.deepEqual(P.bodyOf({ text: "thôi", picks: [agentPick("viet-bai", "Viết bài")] }).agents, []);
  // Of two equal names the one that was deleted goes, not the other.
  const two = { text: "@Lan @Lan x", picks: [agentPick("lan-1", "Lan", 0), agentPick("lan-2", "Lan", 5)] };
  assert.deepEqual(P.bodyOf(P.editDraft(two, "@Lan x", 0)).agents, ["lan-2"]);
  assert.deepEqual(P.bodyOf(P.editDraft(two, "@Lan x", 5)).agents, ["lan-1"]);
});
check("a name that was broken and typed again by hand calls nobody", () => {
  let d = { text: "@Lan x", picks: [agentPick("lan-1", "Lan", 0)] };
  d = P.editDraft(d, "@La x", 3);
  d = P.editDraft(d, "@Lan x", 4);
  assert.deepEqual(P.bodyOf(d).agents, []);
});
check("words in front of a pick move it along", () => {
  const d = P.editDraft({ text: "@Lan x", picks: [agentPick("lan-1", "Lan", 0)] }, "nhờ @Lan x", 4);
  assert.deepEqual([d.picks[0].at, P.bodyOf(d).agents], [4, ["lan-1"]]);
});
check("one name inside another is not taken for it", () => {
  const body = P.bodyOf({ text: "@Lan Anh", picks: [agentPick("lan", "Lan"), { kind: "person", id: "lan-anh", name: "Lan Anh" }] });
  assert.deepEqual([body.people, body.agents], [["lan-anh"], []]);
});
check("two parts, no assistant they may not use", () => {
  const got = P.mentionItems(PEOPLE, AGENTS, "vi");
  assert.deepEqual(got.map((x) => x.id), ["viet-bai"]);
  const both = P.mentionItems([{ user_id: "vinh", name: "Vinh" }], AGENTS, "vi");
  assert.deepEqual(both.map((x) => x.kind), ["person", "agent"]);
});
check("found without accents and by any word; equal names say which is which", () => {
  assert.deepEqual(P.mentionItems(PEOPLE, AGENTS, "bai").map((x) => x.id), ["viet-bai"]);
  assert.deepEqual(P.mentionItems(PEOPLE, AGENTS, "ha").map((x) => x.id), ["ha"]);
  assert.deepEqual(P.mentionItems([], AGENTS, "lan").map((x) => x.hint), ["lan-1", "lan-2"]);
  assert.equal(P.mentionItems(PEOPLE, AGENTS, "viet")[0].hint, "");
});
check("@ opens the list after a space or at the start, not in an address", () => {
  assert.deepEqual(P.mentionAt("a @vi", 5, []), { at: 2, query: "vi" });
  assert.equal(P.mentionAt("an@vi", 5, []), null);
  assert.equal(P.mentionAt("@Lan x", 6, [agentPick("lan-1", "Lan", 0)]), null, "one that was picked already");
});

// ---- messages ----
check("a frame and a page with the same message: one row, in order", () => {
  const list = P.mergeMessages([said(3, { answers: [1] }), said(1)], [said(2), said(3)]);
  assert.deepEqual(ids(list), [1, 2, 3]);
  assert.deepEqual(list[2].answers, [1], "a frame without answers does not take them away");
});
const pages = (last, asked) => async (before) => {
  const end = before ? before.id - 1 : last, from = Math.max(1, end - 29);
  if (asked) asked.push(end);
  return { messages: range(from, end).map((i) => said(i)), has_more: from > 1 };
};
check("the gap is filled back to the last one seen, and no further", async () => {
  const asked = [], got = await P.fillGap(range(1, 10).map((i) => said(i)), pages(75, asked), false);
  assert.deepEqual(ids(got.messages), range(1, 75));
  assert.deepEqual(asked, [75, 45, 15]);
  const near = [], all = await P.fillGap(range(40, 74).map((i) => said(i)), pages(75, near), true);
  assert.deepEqual([near.length, ids(all.messages), all.more], [1, range(40, 75), true]);
});
check("after a very long silence there is no hole: the newest stand alone, older ones can be asked for", async () => {
  const got = await P.fillGap([said(1)], pages(2000), false);
  assert.deepEqual([got.messages.length, got.messages[0].id, got.more], [300, 1701, true]);
});
check("who is answering whom; why only for the asker", () => {
  const a = (more) => Object.assign({ slot: 0, agent_name: "Viết bài", asker_name: "An", mine: false }, more);
  const lines = [a({ status: "waiting" }), a({ status: "failed", mine: true, reason: "Bạn đã hết hạn mức." }), a({ status: "failed", reason: "X" }), a({ status: "done" })]
    .map((x) => P.answerLine(x, t));
  assert.deepEqual(lines, ["Viết bài đang chờ tới lượt trả lời An", "Viết bài chưa trả lời được bạn. Bạn đã hết hạn mức.", "Viết bài chưa trả lời được An.", ""]);
});

check("the list: newest talk first, archived after, those only run from outside last", () => {
  const list = [group("old", { status: "archived", last: said(9) }), { team_id: "out", inside: false }, group("a", { last: said(1) }), group("quiet"), group("b", { last: said(2) })];
  assert.deepEqual(P.inOrder(list).map((g) => g.team_id), ["b", "a", "quiet", "old", "out"]);
});
check("the line in the list shows an answer without its marks", () =>
  assert.equal(P.oneLine("## Ý\n\n1. **Một** `x`\n- [nguồn](https://a.example)\n<!-- JAVIS_CARD: {} -->"), "Ý 1. Một x nguồn"));

// ---- the page ----
// `server`: {teams, may_create, detail, post(body), pages(before, id)}; each may be changed while the page is open.
async function open(server, { phone = false, plug = null } = {}) {
  const doc = makeDocument(), on = {}, calls = [], backs = [], actions = {}, menu = [];
  const sv = Object.assign({ teams: [group("t1")], may_create: false, detail: { people: PEOPLE, agents: AGENTS }, msgs: [said(1)], read: 0,
    post: () => ({ ok: true, message_id: 9, created: true, notes: [] }) }, server);
  const respond = (status, data) => ({ ok: status < 400, status, json: async () => data });
  const win = { t, ic: (n) => "<svg></svg>", addEventListener: (n, f) => { (on[n] = on[n] || []).push(f); },
    matchMedia: (q) => ({ matches: phone && /767/.test(q) }), JavisAccount: { user: () => "an" }, mdToHtml: render, JavisMemberGroupInfo: plug,
    JavisRailLayout: L, JavisRailUnread: { groups: (d) => menu.push(L.unreadTotal(d.teams)) },
    JavisShell: { backCloses: (f) => { backs.push(f); return () => { const i = backs.indexOf(f); if (i >= 0) backs.splice(i, 1); }; },
      setAction: (id, html, run) => { actions[id] = html ? run : null; }, mainButton: () => "" } };
  const fetch = async (url, init) => {
    const body = init && init.body ? JSON.parse(init.body) : null, [p, query] = url.split("?"), q = new URLSearchParams(query);
    calls.push({ url, path: p, body });
    assert.ok(A.routeOk(body ? "POST" : "GET", p), "not a member route: " + url);
    if (sv.down) throw new TypeError("offline");
    const m = /^\/me\/teams\/([^/]+)(\/.*)?$/.exec(p);
    if (p === "/me/teams") return respond(200, { ok: true, may_create: sv.may_create, teams: sv.teams });
    if (p === "/me/teams/options") return respond(200, { ok: true, teams: [], limits: {} });
    if (!sv.teams.some((g) => g.team_id === m[1])) return respond(404, { ok: false, error: "Không có nhóm này" });
    if (!m[2]) return respond(200, Object.assign({ ok: true }, sv.detail));
    if (m[2] === "/messages" && !body) {
      const before = Number(q.get("before_id")) || Infinity, all = sv.msgs.filter((x) => x.id < before), page = all.slice(-30);
      return respond(200, { ok: true, messages: page, has_more: all.length > page.length, read_msg_id: sv.read });
    }
    if (m[2] === "/read") return respond(200, { ok: true, read_msg_id: body.message_id });
    const got = await sv.post(body, p);
    if (got.drop) throw new TypeError("offline");
    return respond(got.status || 200, got);
  };
  const ctx = { window: win, document: doc, fetch, console, setTimeout: (f, ms) => setTimeout(f, ms > 5000 ? ms : 0), clearTimeout, Promise, AbortController };
  win.document = doc;
  vm.createContext(ctx);
  for (const f of ["ui-kit.js", "member-groups-model.js", "member-groups.js"]) vm.runInContext(read(f), ctx);
  const host = doc.createElement("div");
  doc.body.appendChild(host);
  const page = win.JavisMemberGroups, first = page.mount(host);
  const p = { win, doc, host, sv, calls, backs, actions, menu, page, first, $: (s) => host.querySelector(s), $$: (s) => host.querySelectorAll(s),
    html: () => host.innerHTML, view: () => (p.$(".gchat").classList.contains("open") ? "chat" : "list"),
    text: (s) => { const e = p.$(s); return e ? e.textContent : ""; },
    emit: async (detail) => { (on["javis:team-event"] || []).forEach((f) => f({ detail })); await settle(); await new Promise((r) => setTimeout(r, 5)); await settle(); },
    tap: async (s) => { const e = typeof s === "string" ? p.$(s) : s; assert.ok(e, "nothing to tap: " + s); e.click(); await settle(); },
    type: (s) => { p.$(".gchat-in").type(s); }, key: (k, more) => p.$(".gchat-in").fire("keydown", Object.assign({ key: k }, more)),
    sent: () => calls.filter((c) => c.body && c.path.endsWith("/messages")).map((c) => c.body) };
  await first; await settle();
  return p;
}
let render;
async function inGroup(server, more) { const p = await open(server, more); await p.tap('[data-open="t1"]'); return p; }

check("a fourth assistant is stopped before sending", async () => {
  const agents = ["a", "b", "c", "d"].map((x) => ({ ref: x, name: "Bạn " + x, mine: true }));
  const p = await inGroup({ detail: { people: PEOPLE, agents } });
  for (const x of ["a", "b", "c", "d"]) { p.type(p.$(".gchat-in").value + "@Bạn " + x); p.key("Enter"); }
  assert.ok(p.text(".gchat-note").includes(t("mg.too_many", { n: 3 })));
  await p.tap(".gchat-send");
  assert.equal(p.sent().length, 0);
  assert.ok(p.$(".gchat-in").value.includes("@Bạn d"), "the words stay");
});
check("picking with the keys: down, up, Enter, Esc; Enter in the open list does not send", async () => {
  const p = await inGroup();
  p.type("@");
  assert.equal(p.$$(".gchat-cap").length, 2, "people and assistants");
  assert.ok(!p.text(".gchat-pop").includes("Video") && !p.text(".gchat-pop").includes("An"), "nobody they may not call, nor themselves");
  const first = p.$(".gchat-in").getAttribute("aria-activedescendant");
  p.key("ArrowDown");
  assert.notEqual(p.$(".gchat-in").getAttribute("aria-activedescendant"), first);
  p.key("ArrowUp"); p.key("ArrowUp");
  assert.equal(p.$('[aria-selected="true"]').textContent, "Kiểm tra", "up from the first goes to the last");
  p.key("Escape");
  assert.ok(p.$(".gchat-pop").hidden);
  p.type("@la");
  p.key("ArrowDown"); p.key("Enter");
  assert.equal(p.$(".gchat-in").value, "@Lan ");
  assert.ok(p.text(".gchat-note").includes("Lan sẽ trả lời"));
  assert.equal(p.sent().length, 0);
  p.type("@Lan chào");
  p.key("Enter");
  await settle();
  assert.deepEqual(p.sent()[0].agents, ["lan-2"]);
});
check("a group without an assistant to call: the box says only to write", async () => {
  const p = await inGroup({ detail: { people: PEOPLE, agents: [{ ref: "video", name: "Video", mine: false }] } });
  assert.equal(p.$(".gchat-in").getAttribute("placeholder"), vi["mg.write_people"]);
  assert.equal((await inGroup()).$(".gchat-in").getAttribute("placeholder"), vi["mg.write"]);
});
check("sent: the box is empty, the message is there", async () => {
  const p = await inGroup();
  p.sv.post = (body) => { p.sv.msgs.push(own(2, { content: body.text })); return { ok: true, message_id: 2, created: true, notes: ["Bạn chưa được dùng Video."] }; };
  p.type("chào cả nhà");
  await p.tap(".gchat-send");
  assert.equal(p.$(".gchat-in").value, "");
  assert.ok(p.text(".gchat-log").includes("chào cả nhà") && p.text(".gchat-note").includes("Video"));
});
check("a failed send keeps the words, and sending again uses the same id", async () => {
  const p = await inGroup({ post: () => ({ drop: true }) });
  p.type("quan trọng");
  await p.tap(".gchat-send");
  assert.equal(p.$(".gchat-in").value, "quan trọng");
  assert.ok(p.text(".gchat-note").includes(vi["mg.err_send"]));
  await p.tap(".gchat-note [data-send]");
  p.type("quan trọng hơn");
  await p.tap(".gchat-send");
  const calls = p.sent();
  assert.ok(calls[0].client_msg_id);
  assert.equal(calls[0].client_msg_id, calls[1].client_msg_id);
  assert.notEqual(calls[1].client_msg_id, calls[2].client_msg_id, "other words are another message");
});
check("two presses while it is on its way send once; the next message has an id of its own", async () => {
  let let_go;
  const p = await inGroup({ post: () => new Promise((r) => { let_go = () => r({ ok: true, message_id: 2, created: true, notes: [] }); }) });
  p.type("một");
  p.$(".gchat-send").click(); p.key("Enter");
  await settle();
  assert.equal(p.sent().length, 1);
  let_go(); await settle();
  p.type("một");
  p.$(".gchat-send").click(); await settle();
  assert.notEqual(p.sent()[0].client_msg_id, p.sent()[1].client_msg_id);
});
check("429 keeps the words and says wait", async () => {
  const p = await inGroup({ post: () => ({ status: 429, ok: false, error: "x" }) });
  p.type("hỏi");
  await p.tap(".gchat-send");
  assert.ok(p.text(".gchat-note").includes(vi["mg.full"]));
  assert.equal(p.$(".gchat-in").value, "hỏi");
});
check("after a resync the gap is filled back to the last one seen", async () => {
  const p = await inGroup({ msgs: range(1, 10).map((i) => said(i)) });
  p.sv.msgs = range(1, 75).map((i) => said(i));
  await p.emit({ type: "team_resync" });
  assert.deepEqual(p.$$(".gchat-msg").length, 75);
});
check("a live message comes in once; an answer's state follows its frames, whichever comes first", async () => {
  const p = await inGroup();
  const a = { slot: 0, agent_name: "Viết bài", asker_name: "Hà", mine: false, status: "running" };
  await p.emit({ type: "team_answers", team_id: "t1", message_id: 2, answers: [a] });
  await p.emit({ type: "team_message", team_id: "t1", message: said(2) });
  await p.emit({ type: "team_message", team_id: "t1", message: said(2) });
  await p.emit({ type: "team_message", team_id: "t2", message: said(77, { content: "nhóm khác" }) });
  assert.equal(p.$$(".gchat-msg").length, 2);
  assert.ok(p.text(".gchat-ans").includes("Viết bài đang trả lời Hà") && !p.text(".gchat-log").includes("nhóm khác"));
  await p.emit({ type: "team_answers", team_id: "t1", message_id: 2, answers: [Object.assign({}, a, { status: "done" })] });
  assert.equal(p.$(".gchat-ans"), null);
});
check("stop and try again only where the server says so, by the slot", async () => {
  const line = (id, more) => own(id, { answers: [Object.assign({ slot: 1, agent_name: "Lan", asker_name: "An", mine: true }, more)] });
  const p = await inGroup({ msgs: [line(1, { status: "running", can_stop: true }), line(2, { status: "failed", can_retry: true, reason: "Lỗi." }),
    line(3, { status: "failed", mine: false })], post: () => ({ ok: true }) });
  assert.deepEqual([p.$$("[data-stop]").length, p.$$("[data-retry]").length], [1, 1]);
  await p.tap("[data-stop]"); await p.tap("[data-retry]");
  assert.deepEqual(p.calls.filter((c) => /answers/.test(c.path)).map((c) => c.path), ["/me/teams/t1/messages/1/answers/1/stop", "/me/teams/t1/messages/2/answers/1/retry"]);
});
check("removed while open: back to the list with a line, no error", async () => {
  const p = await inGroup({ teams: [group("t1"), group("t2")] });
  p.sv.teams = [group("t2")];
  await p.emit({ type: "team_changed", team_id: "t1" });
  assert.equal(p.view(), "list");
  assert.equal(p.text(".gchat-said"), vi["mg.gone"]);
  assert.ok(!p.$('[data-open="t1"]') && !p.$(".uk-error"));
});
check("removed without being told: the same once the server refuses a message", async () => {
  const p = await inGroup();
  p.sv.teams = [];
  p.type("còn đây không");
  await p.tap(".gchat-send");
  assert.deepEqual([p.view(), p.text(".gchat-said")], ["list", vi["mg.gone"]]);
});
const EVIL = '<img src="x" onerror="alert(1)">';
check("names and messages go in as text", async () => {
  const p = await inGroup({ teams: [group("t1", { name: EVIL, business_team_name: EVIL, last: said(1, { content: EVIL, author_name: EVIL }) })],
    msgs: [said(1, { content: EVIL, author_name: EVIL, meta: { files: [{ name: EVIL }] }, answers: [{ slot: 0, agent_name: EVIL, asker_name: EVIL, status: "failed" }] }),
      said(2, { content: EVIL, author_kind: "system" }), reply(3, { author_name: EVIL, answer_to: EVIL, content: "x", hidden: true }), reply(4, { content: EVIL })],
    detail: { people: [{ user_id: "ha", name: EVIL }], agents: [{ ref: "a", name: EVIL, mine: true }] },
    post: () => ({ status: 400, ok: false, error: EVIL }) });
  p.type("@");
  assert.ok(!p.$("img") && !p.html().includes("<img"));
  p.key("Enter"); await p.tap(".gchat-send");
  assert.ok(!p.$("img") && !p.html().includes("<img") && p.text(".gchat-note").includes("<img"));
});
check("words of a person are not markdown; an answer is", async () => {
  const p = await inGroup({ msgs: [said(1, { content: "**a** ![x](https://evil.example/p.png)" }), reply(2, { content: "**b**" })] });
  assert.equal(p.$$("strong").length, 1);
  assert.ok(p.text(".gchat-text").includes("**a**") && !p.$("img") && p.$$(".chat-img-held").length === 0);
});
check("a picture from outside is held, not loaded", async () => {
  const html = (await inGroup({ msgs: [reply(1, { content: "![x](https://evil.example/p.png)" })] })).html();
  assert.ok(html.includes("chat-img-held") && !html.includes('<img class="chat-img" src="https://'));
});
check("an answer that is not for them says so and nothing else", async () => {
  const p = await inGroup({ msgs: [reply(1, { hidden: true, content: "Câu trả lời này không dành cho bạn." })] });
  assert.ok(p.text(".gchat-hid").includes("không dành cho bạn") && p.text(".gchat-who").includes("trả lời An"));
});
check("a run of one writer has one name; another day or writer starts a new one", async () => {
  const p = await inGroup({ msgs: [said(1), said(2), own(3), said(4, { ts: NOW - 9000 + 90000 })] });
  assert.equal(p.$$(".gchat-who").length, 3);
  assert.equal(p.$$(".gchat-day").length, 2);
});
check("what is seen is read once, and another tab reading it takes the badge away", async () => {
  const AFTER_READ = [group("t1"), group("t2")];
  assert.equal(P.unreadTotal(AFTER_READ), 0);
  assert.equal(P.unreadTotal([group("t1", { unread: { n: 2, at: 0 } }), group("t2", { unread: { n: 3, at: 1 } }), { team_id: "x", inside: false }]), 5);
  const p = await open({ teams: [group("t1", { unread: { n: 2, at: 0 } }), group("t2", { unread: { n: 1, at: 0 } })], msgs: [said(1), said(2)] });
  assert.deepEqual([p.menu.at(-1), p.$$(".gchat-n").length], [3, 2]);
  await p.tap('[data-open="t1"]');
  assert.deepEqual(p.calls.filter((c) => c.path.endsWith("/read")).map((c) => c.body.message_id), [2]);
  assert.equal(p.menu.at(-1), 1);
  p.sv.teams = AFTER_READ;
  await p.emit({ type: "team_read", team_id: "t2", read_msg_id: 5 });
  assert.deepEqual([p.menu.at(-1), p.$$(".gchat-n").length], [0, 0]);
});
check("nothing is marked read while nobody looks at the page", async () => {
  const p = await open();
  p.doc.hidden = true;
  await p.tap('[data-open="t1"]');
  assert.equal(p.calls.filter((c) => c.path.endsWith("/read")).length, 0);
});
check("a group they run from outside: what it is, no message asked for", async () => {
  const p = await inGroup({ teams: [{ team_id: "t1", name: "Kín", description: "", status: "active", avatar_image: "", business_team_name: "Kinh doanh", inside: false, can_manage: true }] });
  assert.equal(p.view(), "chat");
  assert.ok(p.text(".gchat-main").includes(vi["mg.outside"]) && !p.$(".gchat-in"));
  assert.equal(p.calls.filter((c) => /messages|read/.test(c.path)).length, 0);
});
check("an archived group is read, not written in", async () => {
  const p = await inGroup({ teams: [group("t1", { status: "archived" })] });
  assert.ok(p.text(".gchat-log").includes("tin 1") && !p.$(".gchat-in") && p.text(".gchat-foot").includes(vi["mg.archived"]));
});
check("empty, loading and failed each say so; Try again tries again", async () => {
  assert.ok((await open({ teams: [] })).text(".gchat-list").includes(vi["mg.none"]));
  const p = await open({ down: true });
  assert.ok(p.$(".uk-error"));
  p.sv.down = false;
  await p.tap("[data-again]");
  assert.ok(p.$('[data-open="t1"]') && !p.$(".uk-error"));
  const q = await open();
  q.sv.down = true;
  await q.tap('[data-open="t1"]');
  assert.ok(q.$(".gchat-log .uk-error"));
  q.sv.down = false;
  await q.tap(".gchat-log [data-again]");
  assert.equal(q.$$(".gchat-msg").length, 1);
});
check("on a phone Back closes the group; leaving the page takes the step out too", async () => {
  const p = await inGroup({}, { phone: true });
  assert.equal(p.backs.length, 1);
  p.backs.pop()();
  assert.equal(p.view(), "list");
  await p.tap('[data-open="t1"]');
  await p.tap("[data-back]");
  assert.deepEqual([p.view(), p.backs.length], ["list", 0]);
  await p.tap('[data-open="t1"]');
  p.page.leave();
  assert.equal(p.backs.length, 0);
  assert.equal((await inGroup()).backs.length, 0, "two columns: nothing to go back from");
});
check("words not sent yet wait in their group", async () => {
  const p = await inGroup({ teams: [group("t1"), group("t2")] });
  p.type("nháp");
  await p.tap('[data-open="t2"]');
  assert.equal(p.$(".gchat-in").value, "");
  await p.tap('[data-open="t1"]');
  assert.equal(p.$(".gchat-in").value, "nháp");
});
check("a message that did not change keeps its element when something new comes", async () => {
  const p = await inGroup(), was = p.$(".gchat-msg");
  await p.emit({ type: "team_message", team_id: "t1", message: own(2) });
  assert.ok(p.$(".gchat-msg") === was && p.$$(".gchat-msg").length === 2);
  assert.equal(p.$(".gchat-log").getAttribute("role"), "log");
});
check("making a group and its info have a place, and no button before they are there", async () => {
  const bare = await inGroup({ may_create: true });
  assert.ok(!bare.actions.teams && !bare.$("[data-info]"));
  const asked = [], plug = { openCreate: (o, done) => asked.push(["create", typeof done]), openInfo: (id, done) => asked.push([id, typeof done]) };
  const p = await inGroup({ may_create: true }, { plug });
  await p.tap("[data-info]");
  p.actions.teams(); await settle();
  assert.deepEqual(asked, [["t1", "function"], ["create", "function"]]);
  assert.ok(!(await inGroup({ may_create: false }, { plug })).actions.teams);
});

// ---- the menu ----
check("in the menu right after Chat once the server says so; the owner's menu stays as it is", () => {
  const menu = (member) => N.build({ member, canOpen: member ? L.memberPage : () => true, plugins: [], locked: [], order: null });
  L.setMemberExtra(["workspace"]);
  assert.ok(!menu(true).some((s) => s.tabs.some((x) => x.id === "teams")));
  L.setMemberExtra(["workspace", "teams"]);
  assert.deepEqual(menu(true).map((s) => s.id), ["chat", "groups", "team", "settings"]);
  assert.deepEqual(N.sectionOf("teams", menu(true)), { section: "groups", tab: "teams" });
  L.setMemberExtra([]);
  assert.ok(!menu(false).some((s) => s.id === "groups") && menu(false).find((s) => s.id === "team").tabs.some((x) => x.id === "teams"));
});
check("console.js: shown with a group or the right to make one; its own code, the owner keeps both groups of theirs", () => {
  const src = read("console.js");
  assert.ok(src.includes('ask("teams", "/me/teams", d => !!window.JavisRailUnread?.groups(d))'));
  assert.ok(src.includes('teams: ["membergroups", NHOM_TRANG.teams, "JavisMemberGroups"]') && src.includes("[MEMBER_VIEWS[id][isMember() ? 0 : 1]].flat()"));
  const lazy = JSON.parse(read("index.html").match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.deepEqual(lazy.membergroups.map((f) => f.split("?")[0]), ["/static/member-groups.css", "/static/member-groups-model.js", "/static/member-groups.js"]);
});
// rail-unread.js as it runs: {the number, what was asked} for one frame.
async function railAfter(type, { member = true, entry = true, answer = { teams: [group("t1", { unread: { n: 4, at: 0 } })] }, shown = false } = {}) {
  const on = {}, asked = [], reload = [], nav = { groupUnread: 0, unread: {} }, late = [];
  const win = { addEventListener: (n, f) => { (on[n] = on[n] || []).push(f); }, Alpine: { store: () => nav }, JavisAccount: { member: () => member },
    JavisRailLayout: { unreadTotal: L.unreadTotal, memberPage: () => entry }, JavisReloadMemberMenu: () => reload.push(1), JavisMemberGroups: { shown: () => shown } };
  const ctx = { window: win, document: { addEventListener() {}, visibilityState: "visible" }, setInterval() {}, clearTimeout() {}, setTimeout: (f) => late.push(f), fetch: async (u) => { asked.push(u); return { ok: true, json: async () => answer }; } };
  vm.runInNewContext(read("rail-unread.js"), ctx);
  late.length = 0;
  (on["javis:team-event"] || []).forEach((f) => f({ detail: { type } }));
  late.forEach((f) => f()); await settle();
  return { n: nav.groupUnread, asked: asked.filter((u) => u === "/me/teams").length, reload: reload.length };
}
check("the number in the menu follows the socket, and costs nothing without groups", async () => {
  assert.deepEqual(await railAfter("team_message"), { n: 4, asked: 1, reload: 0 });
  assert.deepEqual(await railAfter("team_message", { entry: false }), { n: 0, asked: 0, reload: 0 });
  assert.deepEqual(await railAfter("team_resync", { entry: false }), { n: 0, asked: 0, reload: 0 });
  assert.deepEqual(await railAfter("team_changed", { entry: false }), { n: 4, asked: 1, reload: 1 }, "put in a first group");
  assert.deepEqual(await railAfter("team_changed", { answer: { teams: [] } }), { n: 0, asked: 1, reload: 1 }, "out of the last one");
  assert.deepEqual(await railAfter("team_changed", { member: false }), { n: 0, asked: 0, reload: 0 }, "the owner");
  assert.deepEqual(await railAfter("team_message", { shown: true }), { n: 0, asked: 0, reload: 0 }, "the open page reads the list itself");
});
check("app.js hands on both frames", () => assert.ok(/data\.type === "team_answers" \|\| data\.type === "team_changed"/.test(read("app.js"))));
check("every word has vi and en", () => {
  const src = read("member-groups.js") + read("member-groups-model.js");
  const keys = [...new Set((src.match(/"mg\.[a-z_]+"/g) || []).map((k) => k.slice(1, -1)).concat("nav.section.groups"))];
  const missingWords = keys.filter((k) => !vi[k] || !en[k]);
  assert.ok(keys.length > 40);
  assert.deepEqual(missingWords, []);
  assert.deepEqual(Object.keys(vi).filter((k) => /^mg\./.test(k) && !keys.includes(k) && k !== "mg.unread"), [], "no word nobody uses");
});
check("no em dash", () => ["member-groups.js", "member-groups-model.js", "member-groups.css"].forEach((f) => assert.ok(!read(f).includes("\u2014"), f)));

(async () => {
  global.window = { t, addEventListener() {} };
  global.document = { addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null };
  global.localStorage = { getItem: () => null, setItem() {} };
  render = require("../../dashboard/chat-render.js").mdToHtml;
  for (const [name, fn] of queue) {
    try { await fn(); console.log("ok   " + name); }
    catch (e) { console.error("FAIL " + name + ": " + (e && e.stack || e).toString().split("\n").slice(0, 6).join("\n     ")); failed++; }
  }
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
  process.exit(0);
})();
