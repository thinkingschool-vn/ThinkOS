/* The Groups page of an account that is not the owner, running in a small document (_dom.js) with the real answer renderer
   (chat-render.js), shared blocks (ui-kit.js) and words; only the server and the other pages are stand-ins. Not a test
   itself: test_member_groups.js and test_member_groups_live.js use it. The page's files are those of its lazy group. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const L = require("../../dashboard/rail-layout.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
const t = (k, v) => String(vi[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));
const FILES = JSON.parse(read("index.html").match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]).membergroups
  .map((f) => f.split("?")[0].replace("/static/", ""));
const SCRIPTS = FILES.filter((f) => f.endsWith(".js"));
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
// `server`: {teams, may_create, detail, post(body), pages(before, id)}; each may be changed while the page is open.
async function open(server, { phone = false, plug = null } = {}) {
  const doc = makeDocument(), on = {}, calls = [], backs = [], actions = {}, menu = [];
  const sv = Object.assign({ teams: [group("t1")], may_create: false, detail: { people: PEOPLE, agents: AGENTS }, held: [], msgs: [said(1)], read: 0,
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
    if (sv.hold && !body && sv.hold.test(url)) await new Promise((r) => sv.held.push(r));      // on its way until p.arrive()
    if (sv.down || (sv.bad && sv.bad.test(url))) throw new TypeError("offline");
    const m = /^\/me\/teams\/([^/]+)(\/.*)?$/.exec(p);
    if (p === "/me/teams" && body) return answer(await sv.make(body));
    if (p === "/me/teams") return respond(200, { ok: true, you: sv.you, may_create: sv.may_create, teams: sv.teams });
    if (p === "/me/teams/options") return respond(200, Object.assign({ ok: true }, sv.options || { teams: [], limits: {} }));
    if (!sv.teams.some((g) => g.team_id === m[1])) return respond(404, { ok: false, error: "Không có nhóm này" });
    if (!m[2]) return respond(200, Object.assign({ ok: true }, sv.detail));
    if (m[2] === "/messages" && !body) {
      const before = Number(q.get("before_id")) || Infinity, all = sv.msgs.filter((x) => x.id < before), page = all.slice(-Number(q.get("limit") || 30));
      return respond(200, { ok: true, messages: page, has_more: all.length > page.length, read_msg_id: sv.read });
    }
    if (m[2] === "/read") return respond(200, { ok: true, read_msg_id: body.message_id });
    return answer(await sv.post(body, p));
  };
  const answer = (got) => { if (got.drop) throw new TypeError("offline"); return respond(got.status || 200, got); };
  // What is meant for later than a second waits for p.later(); a request's own time limit never comes.
  let waiting = [];
  const ctx = { window: win, document: doc, fetch, console, Promise, AbortController,
    setTimeout: (f, ms) => { if (ms < 1000) return setTimeout(f, 0); const job = { f, ms }; waiting.push(job); return job; },
    clearTimeout: (job) => { if (waiting.includes(job)) waiting = waiting.filter((x) => x !== job); else if (!(job && job.f)) clearTimeout(job); } };
  const resized = [];
  win.ResizeObserver = class { constructor(f) { this.f = f; } observe(el) { resized.push({ f: this.f, el }); } disconnect() {} };
  const kept = {};
  win.sessionStorage = { getItem: (k) => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = String(v); } };
  win.location = { reload: () => { p.reloaded = (p.reloaded || 0) + 1; } };
  win.document = doc;
  vm.createContext(ctx);
  for (const f of ["ui-kit.js", ...SCRIPTS]) vm.runInContext(read(f), ctx);
  if (plug !== "real") win.JavisMemberGroupInfo = plug;      // the page alone; "real": with its panels (member-group-info.js)
  const host = doc.createElement("div");
  doc.body.appendChild(host);
  const page = win.JavisMemberGroups, first = page.mount(host);
  const p = { waits: () => waiting.filter((x) => x.ms <= 30000).map((x) => x.ms), later: async () => { const now = waiting.filter((x) => x.ms < 30000); waiting = waiting.filter((x) => x.ms >= 30000); now.forEach((x) => x.f()); await settle(); },
    arrive: async () => { sv.hold = null; sv.held.splice(0).forEach((r) => r()); await settle(); },
    // The box of messages as a screen would have it: how high it is, how much of it shows, how far it is scrolled.
    box: (height, shows, top) => { const e = p.$(".gchat-log"); Object.defineProperty(e, "scrollHeight", { value: height, writable: true, configurable: true });
      Object.defineProperty(e, "clientHeight", { value: shows, writable: true, configurable: true }); e.scrollTop = top; e.fire("scroll"); return e; },
    resize: async () => { resized.filter((x) => x.el.isConnected).forEach((x) => x.f([])); await settle(); },
    asked: (re) => calls.filter((c) => re.test(c.url)).length,
    win, doc, host, sv, calls, backs, actions, menu, page, first, $: (s) => host.querySelector(s), $$: (s) => host.querySelectorAll(s),
    html: () => host.innerHTML, view: () => (p.$(".gchat").classList.contains("open") ? "chat" : "list"),
    text: (s) => { const e = p.$(s); return e ? e.textContent : ""; },
    emit: async (detail) => { (on["javis:team-event"] || []).forEach((f) => f({ detail })); await settle(); await new Promise((r) => setTimeout(r, 5)); await settle(); },
    tap: async (s) => { const e = typeof s === "string" ? p.$(s) : s; assert.ok(e, "nothing to tap: " + s); e.click(); await settle(); },
    type: (s) => { p.$(".gchat-in").type(s); }, key: (k, more) => p.$(".gchat-in").fire("keydown", Object.assign({ key: k }, more)),
    sent: () => calls.filter((c) => c.body && c.path.endsWith("/messages")).map((c) => c.body) };
  await first; await settle();
  return p;
}
async function inGroup(server, more) { const p = await open(server, more); await p.tap('[data-open="t1"]'); return p; }

global.window = { t, JavisRailLayout: L, addEventListener() {}, location: { href: "https://x.example/", host: "x.example", origin: "https://x.example", hostname: "x.example", hash: "" } };
global.document = { addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null };
global.localStorage = { getItem: () => null, setItem() {} };
const render = require("../../dashboard/chat-render.js").mdToHtml;

const queue = [];
const check = (name, fn) => queue.push([name, fn]);
async function run() {
  let failed = 0;
  for (const [name, fn] of queue) {
    try { await fn(); console.log("ok   " + name); }
    catch (e) { console.error("FAIL " + name + ": " + (e && e.stack || e).toString().split("\n").slice(0, 6).join("\n     ")); failed++; }
  }
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
  process.exit(0);
}
module.exports = { assert, read, vi, en, t, L, A, FILES, SCRIPTS, ids, range, settle, NOW, said, own, reply, group, PEOPLE, AGENTS, open, inGroup, check, run };
