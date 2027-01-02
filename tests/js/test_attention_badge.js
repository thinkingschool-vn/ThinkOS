/* The number of waiting things at Today in the menu (dashboard/app-shell.js, window.JavisAttention).
   Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md: one number, the same as the page's.

       node tests/js/test_attention_badge.js

   Runs the real app-shell.js, today.js and the nav store of console.js. The server, the clock's timers and the other
   pages are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const DICT = { vi: JSON.parse(read("dashboard/i18n/vi.json")), en: JSON.parse(read("dashboard/i18n/en.json")) };
const CON = read("dashboard/console.js"), HTML = read("dashboard/index.html");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const settle = async () => { for (let i = 0; i < 15; i++) await new Promise((r) => setImmediate(r)); };
const NOW = Date.now() / 1000;
const job = (id) => ({ id: "kanban:" + id, source: "chat", title: "Job " + id, bucket: "needs_you", updated_at: NOW - 3600, roles: ["worker"],
  ask: { kind: "review", task_id: id, text: "", via: "answer" }, open: { kind: "work", task_id: id } });
const item = (id) => ({ key: "kanban:" + id, source: "kanban", title: "Job " + id, who: { slug: "lan", name: "Lan" }, since: NOW - 3600, ask: job(id).ask, open: job(id).open, job: job(id), incident: null });
const list = (ids, errors = []) => ({ ok: true, count: ids.length, at: NOW, errors, items: ids.map(item) });
const cut = (from, to) => { const a = CON.indexOf(from), b = CON.indexOf(to, a); if (a < 0 || b < 0) throw new Error("console.js no longer holds " + from); return CON.slice(a, b + to.length); };

// One open app. `attention`: the answer, or a function of the url that gives one (or a promise).
async function open({ attention = list([]), active = "chat", member = false, user = "owner", hidden = false, brain = "A", lang = "vi" } = {}) {
  const doc = makeDocument(), on = {}, calls = [], effects = [];
  let timers = [], clock = 0;
  const env = { brain, attention, member, user, lang };
  const t = (k, v) => String(DICT[env.lang][k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));
  const routes = { "/kanban/task/move": { ok: true }, "/kanban?": { ok: true, orchestration: "auto", operations: {} }, "/viec/all": { ok: true, brains: [] }, "/reminders": { ok: true, history: [] }, "/loops/log": { entries: [] },
    "/agents": { agents: [{ slug: "lan", name: "Lan" }] }, "/my-tasks?": { ok: true, tasks: [], projects: [] }, "/my-tasks/calendar": { ok: true, connected: true, events: [] },
    "/tasks/bots": { ok: true, bots: [], jobs: {} }, "/sessions": { sessions: [{ id: "s" }] }, "/connect/health": { engines: {} }, "/settings": {} };
  doc.hidden = hidden;
  const add = (id, tag = "div") => { const e = doc.body.appendChild(doc.createElement(tag)); e.setAttribute("id", id); return e; };
  const picker = add("graphSource", "select"), host = add("page");
  doc.getElementById = (id) => doc.body.querySelector("#" + id) || add(id);
  const box = { console, Promise, JSON, Object, Array, String, Number, Date, Math, Intl, Set, Map, RegExp, Error, encodeURIComponent, isNaN, parseInt, document: doc, location: { hash: "" },
    setTimeout: (f, ms) => { const x = { f, at: clock + (ms || 0) }; timers.push(x); return x; }, clearTimeout: (x) => { timers = timers.filter((y) => y !== x); },
    localStorage: { getItem: () => null, setItem() {} }, FormData: class { append() {} }, CustomEvent: class { constructor(type, o) { this.type = type; this.detail = o && o.detail; } },
    addEventListener(n, f) { (on[n] = on[n] || []).push(f); }, removeEventListener(n, f) { on[n] = (on[n] || []).filter((x) => x !== f); },
    dispatchEvent(e) { (on[e.type] || []).slice().forEach((f) => f(e)); return true; }, confirm: () => true, innerHeight: 800, innerWidth: 1440,
    fetch(url) {
      calls.push(url);
      const k = Object.keys(routes).find((x) => url.startsWith(x));
      const a = url.startsWith("/attention") ? env.attention : routes[k];
      return Promise.resolve().then(() => (typeof a === "function" ? a(url) : a)).then((j) => (j && j.http ? { ok: false, status: j.http, json: async () => ({}) } : { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(j)) }));
    } };
  box.window = box;
  box.Date = class extends Date { constructor(...a) { super(...(a.length ? a : [NOW * 1000 + clock])); } static now() { return NOW * 1000 + clock; } };   // the timers' clock
  box.t = t; box.ic = (n) => `<svg data-i="${n}"></svg>`;
  box.JavisI18n = { locale: () => "vi-VN", lang: () => env.lang };
  box.currentBrainPath = () => env.brain;
  box.JavisAccount = { member: () => env.member, user: () => env.user, ready: Promise.resolve({}) };
  box.JavisAiHealth = { down: () => false };
  box.JavisNapCham = { goi: (g, fn) => Promise.resolve(fn()) };
  const stores = {};
  box.Alpine = { store: (n, v) => (v === undefined ? stores[n] : (stores[n] = v)), effect: (f) => effects.push(f), nextTick: (f) => f() };
  vm.createContext(box);
  ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js", "task-model.js", "ask-actions.js", "agent-jobs.js", "workflow-approval.js", "today-model.js", "today.js"].forEach((f) => vm.runInContext(read("dashboard/" + f), box, { filename: f }));
  box.__env = () => ({ member: env.member, canOpen: (id) => !env.member || id === "chat" || id === "account", plugins: [], locked: [], order: null });
  box.__go = (id) => {
    const nav = stores.nav;
    if (nav.active === "today") box.JavisToday.unmount();
    nav.active = id;
    if (id === "today") box.JavisToday.mount(host);
  };
  vm.runInContext(`const VIEW_META = { home: {} }, COLLAPSE_ICON = "", navigateTo = __go;
    ${cut('    Alpine.store("nav", {', "\n    });")}
    Alpine.store("nav").active = ${JSON.stringify(active)};
    JavisShell.connect({ env: __env, nav: Alpine.store("nav") });`, box);
  const nav = stores.nav;
  const p = { box, nav, env, calls, doc, host,
    asked: () => calls.filter((u) => u.startsWith("/attention")).length,
    badge: () => (nav.waits ? nav.waits.n : null),
    drawn: () => nav.waitsAt(nav.sections[0]),
    spoken: () => nav.spoken(nav.sections[0]),
    headline: () => { const m = /\d+/.exec(host.querySelector("h1").textContent); return m ? Number(m[0]) : null; },
    clear: () => host.querySelector("h1").textContent === t("today.h_clear"),
    same: () => p.badge() === (p.clear() ? 0 : p.headline()) && (p.drawn() || 0) === (p.badge() || 0),
    async pass(s) {        // time goes by
      const end = clock + s * 1000;
      for (;;) {
        const due = timers.filter((x) => x.at <= end).sort((x, y) => x.at - y.at)[0];
        if (!due) break;
        timers = timers.filter((x) => x !== due);
        clock = due.at;
        due.f();
        await settle();
      }
      clock = end;
    },
    async hide(on_) { doc.hidden = on_; (doc.on.visibilitychange || []).slice().forEach((f) => f({})); await settle(); },
    async emit(type, detail) { box.dispatchEvent({ type, detail }); await settle(); },
    async brain(b) { env.brain = b; (picker.on.change || []).slice().forEach((f) => f({})); if (nav.active === "today") box.__go("today"); } };
  if (active === "today") box.JavisToday.mount(host);
  await settle();
  return p;
}

(async function () {
  // ───────────── away from Today ─────────────
  let p = await open({ attention: list(["1", "2", "3"]) });
  check("the number at start-up", p.badge() === 3 && p.drawn() === 3 && p.asked() === 1, [p.badge(), p.asked()]);
  check("its words are in the button's name", p.spoken() === "Hôm nay, 3 việc đang chờ bạn", p.spoken());
  p.env.lang = "en";
  check("... in English too", p.spoken() === "Today, 3 waiting for you", p.spoken());
  check("no other entry has a number", p.nav.sections.slice(1).every((s) => !p.nav.waitsAt(s)) && p.nav.spoken(p.nav.sections[2]) === "Work", p.nav.spoken(p.nav.sections[2]));
  p = await open({ attention: list(["1", "2"], [{ source: "loops", error: "x" }]) });
  check("some sources failed: the number found, said as a lower bound", p.badge() === 2 && p.spoken() === "Hôm nay, Ít nhất 2 việc đang chờ bạn", p.spoken());
  p = await open({ attention: list([], [{ source: "loops", error: "x" }]) });
  check("unknown count shows no number", p.badge() === null && !p.drawn() && p.spoken() === "Hôm nay", p.badge());
  p = await open();
  check("nothing waits: known, and no number drawn", p.badge() === 0 && !p.drawn() && p.spoken() === "Hôm nay");

  p = await open({ attention: list(["1"]) });
  let before = p.asked();
  await p.pass(180);
  check("one call a minute away from Today", p.asked() - before === 3, p.asked() - before);
  p.env.attention = { http: 500 };
  await p.pass(60);
  check("the list failed: no number", p.badge() === null, p.badge());
  p.env.attention = list(["1", "2"]);
  await p.hide(true); before = p.asked();
  await p.pass(600); await p.emit("javis:agent-jobs-changed"); await p.pass(5);
  check("no call while the tab is hidden", p.asked() === before, p.asked() - before);
  await p.hide(false);
  check("asked at once when it is looked at again", p.asked() === before + 1 && p.badge() === 2, [p.asked() - before, p.badge()]);
  before = p.asked();
  await p.pass(60);
  check("... and then once a minute again", p.asked() === before + 1, p.asked() - before);
  before = p.asked(); p.env.attention = list(["1"]);
  await p.emit("javis:agent-jobs-changed");
  await p.pass(1);
  check("a decision elsewhere shows at once", p.asked() === before + 1 && p.badge() === 1, [p.asked() - before, p.badge()]);
  before = p.asked();
  for (let i = 0; i < 5; i++) await p.emit("javis:team-event", { type: "x" });
  await p.emit("javis:sessions-changed", { reason: "" });
  await p.pass(5);
  check("news in a burst is one call", p.asked() === before + 1, p.asked() - before);
  before = p.asked();
  await p.emit("javis:sessions-changed", { reason: "open" }); await p.emit("javis:team-event", { type: "team_typing" }); await p.pass(2);
  check("opening another chat, or somebody typing in a team, asks nothing", p.asked() === before);

  before = p.asked();
  for (let i = 0; i < 20; i++) { await p.emit("javis:team-event", { type: "team_message" }); await p.pass(0.5); }
  check("news that never stops asks about every 5 seconds: never more often, and not put off", p.asked() - before === 2, p.asked() - before);
  await p.pass(5); before = p.asked();
  await p.emit("javis:team-event", { type: "team_message" }); await p.emit("javis:agent-jobs-changed"); await p.pass(0.1);
  check("a decision is never held back", p.asked() === before + 1, p.asked() - before);

  // ───────────── two requests, two brains ─────────────
  const gates = [];
  p = await open({ attention: () => new Promise((r) => gates.push(r)) });
  await p.emit("javis:agent-jobs-changed"); await p.pass(1);
  gates[1](list(["1"])); await settle(); gates[0](list(["1", "2"])); await settle();
  check("an older answer that comes late is dropped", p.badge() === 1, p.badge());
  p = await open({ attention: (u) => (u.endsWith("A") ? list(["1", "2"]) : new Promise((r) => gates.push(r))) });
  check("brain A", p.badge() === 2);
  await p.brain("B");
  check("another brain: no number until its own is known", p.badge() === null && !p.drawn(), p.badge());
  gates.pop()(list(["9"])); await settle();
  check("... then its own", p.badge() === 1 && p.calls.filter((u) => u.startsWith("/attention")).pop().endsWith("brain=B"), p.calls);

  // ───────────── who is asked about ─────────────
  p = await open({ member: true, user: "lan", attention: list(["1"]) });
  await p.pass(300); await p.hide(true); await p.hide(false); await p.emit("javis:agent-jobs-changed"); await p.pass(2);
  check("no request for a member", p.asked() === 0 && p.badge() === null);
  p = await open({ user: "", attention: list(["1"]) });
  await p.pass(120);
  check("no request while nobody is signed in", p.asked() === 0 && p.badge() === null, p.asked());
  p = await open({ attention: list(["1"]) });
  p.env.attention = { http: 401 }; await p.pass(60);
  check("the session ended: no number left behind", p.badge() === null);

  // ───────────── with the page open ─────────────
  p = await open({ active: "today", attention: list(["1", "2", "3"]) });
  check("badge equals the page", p.badge() === p.headline() && p.badge() === 3 && p.same(), [p.badge(), p.headline()]);
  check("the list is asked for once, by the page", p.asked() === 1, p.asked());
  const seen = [];
  p.env.attention = () => { seen.push(p.same()); return list(["1", "2"]); };
  p.host.querySelector('[data-key="kanban:1"]').querySelector(".aj-ask-approve").click(); await settle();
  check("approving a job: both go down together", p.badge() === 2 && p.headline() === 2, [p.badge(), p.headline()]);
  await p.pass(2);
  check("... and stay together when the list is asked for again", seen.length > 0 && seen.every(Boolean) && p.same() && p.badge() === 2, [seen, p.badge()]);
  before = p.asked();
  await p.pass(60);
  check("the page's rhythm only: the menu adds no call", p.asked() - before === 2, p.asked() - before);
  p.env.attention = { http: 500 }; await p.pass(31);
  check("the page cannot tell: neither can the menu", p.headline() === null && p.badge() === null && p.same());
  p.env.attention = list(["5"]); await p.pass(31);
  check("both are back", p.same() && p.badge() === 1);
  p.box.__go("chat"); await settle(); before = p.asked();
  check("leaving keeps the number without asking", p.badge() === 1 && p.asked() === before);
  await p.pass(60);
  check("... and the menu asks again within a minute", p.asked() === before + 1, p.asked() - before);

  let release;
  p.env.attention = () => new Promise((r) => { release = r; });
  p.box.__go("today"); await settle();
  check("opening Today with a known number: the page starts from it, no blink", p.same() && p.badge() === 1 && p.headline() === 1, [p.badge(), p.headline()]);
  release(list(["5", "6"])); await settle();
  check("... then the fresh one, on both", p.same() && p.badge() === 2);
  await p.brain("B"); await settle();
  check("another brain: both wait", p.badge() === null && p.headline() === null && p.same(), [p.badge(), p.headline()]);
  release(list(["7"])); await settle();
  check("... and both know it", p.same() && p.badge() === 1);
  p = await open({ attention: () => new Promise((r) => { release = r; }) });
  const late = release;
  p.env.attention = list(["1"]); p.box.__go("today"); await settle();
  late(list(["1", "2", "3"])); await settle();
  check("the menu's own late answer does not change the number under the page", p.same() && p.badge() === 1, p.badge());

  // ───────────── where it is drawn ─────────────
  const entries = HTML.match(/<button (?:type="button" )?class="(?:rail-item|bar-item)"[\s\S]*?<\/button>/g).filter((b) => b.includes("openSection"));
  check("side menu and phone bar draw it, hidden from screen readers (its words are in the name)", entries.length === 3
    && entries.filter((b) => /class="rail-num" x-text="\$store\.nav\.waitsAt\(s\) \|\| ''" aria-hidden="true"/.test(b) && b.includes("$store.nav.spoken(s)")).length === 2, entries.length);

  process.exit(failed ? 1 : 0);
})();
