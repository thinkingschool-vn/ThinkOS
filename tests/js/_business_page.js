/* The Staff page's own files in a small document, for the tests of the page (test_business_*.js). Not a test itself.

   `open(server(), "#people/an")` gives the page as it stands after loading, over a made-up server others may change. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const PLUGIN = path.resolve(__dirname, "../../system/plugins/thinkos-business");
const read = (f) => fs.readFileSync(path.join(PLUGIN, f), "utf8");
const FILES = [...read("page.html").matchAll(/<script src="([^"]*?)(page[\w-]*\.js)/g)].map((m) => m[2]).filter((f) => f !== "page-theme.js");

const settle = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const copy = (x) => JSON.parse(JSON.stringify(x));

// ---- a small document: what the page needs of one and nothing more ----
function fits(n, q) {
  const over = q.trim().split(" ").slice(0, -1).join(" ");
  if (over) { let p = n.parent; while (p && !fits(p, over)) p = p.parent; if (!p) return false; }
  const m = /^([a-z0-9]*)((?:\.[\w-]+)*)(?:\[([\w-]+)(?:="([^"]*)")?\])?(?::[\w-]+)?$/.exec(q.trim().split(" ").pop());
  return !!m && (!m[1] || n.tag === m[1]) && m[2].split(".").filter(Boolean).every((c) => (n.attrs.class || "").split(" ").includes(c))
    && (!m[3] || (m[3] in n.attrs && (m[4] === undefined || n.attrs[m[3]] === m[4])));
}
function document_() {
  const doc = { hidden: false, on: {}, activeElement: null, documentElement: null };
  function make(tag) {
    const n = { tag, attrs: {}, kids: [], on: {}, hidden: false, disabled: false, value: "", checked: false, parent: null, text: "", scrollTop: 0,
      setAttribute(k, v) { n.attrs[k] = String(v); }, getAttribute: (k) => (k in n.attrs ? n.attrs[k] : null), removeAttribute(k) { delete n.attrs[k]; },
      addEventListener(t, f) { (n.on[t] = n.on[t] || []).push(f); },
      fire(t, e) { const ev = { type: t, target: n, preventDefault() {}, ...e }; for (let x = n; x; x = x.parent) (x.on[t] || []).forEach((f) => f(ev)); },
      append(...c) { c.forEach((k) => { const x = k && k.tag ? k : Object.assign(make("#text"), { text: String(k) }); if (x.parent) x.parent.kids.splice(x.parent.kids.indexOf(x), 1); x.parent = n; n.kids.push(x); }); },
      replaceChildren(...c) { n.kids.forEach((k) => { k.parent = null; }); n.kids = []; n.append(...c); },
      remove() { if (n.parent) n.parent.kids.splice(n.parent.kids.indexOf(n), 1); n.parent = null; },
      contains: (x) => { for (; x; x = x.parent) if (x === n) return true; return false; },
      all: () => [].concat(...n.kids.map((k) => [k, ...k.all()])),
      matches: (q) => q.split(",").some((one) => fits(n, one)),
      querySelectorAll: (q) => n.all().filter((x) => x.matches(q)), querySelector: (q) => n.querySelectorAll(q)[0] || null,
      style: { setProperty(k, v) { n.style[k] = String(v); } }, focus() { doc.activeElement = n; }, scrollIntoView() {}, select() {}, click() { n.fire("click"); },
      showModal() { n.open = true; n.attrs.open = ""; }, close() { n.open = false; delete n.attrs.open; n.fire("close"); } };
    Object.defineProperty(n, "textContent", { get: () => n.text + n.kids.map((k) => k.textContent).join(""), set: (v) => { n.replaceChildren(); n.text = String(v); } });
    Object.defineProperty(n, "isConnected", { get: () => doc.body.contains(n) });
    return n;
  }
  doc.body = make("body");
  const host = make("div"); host.setAttribute("id", "stHost"); doc.body.append(host);
  Object.assign(doc, { createElement: make, createElementNS: (ns, t) => make(t), querySelector: (q) => doc.body.querySelector(q), querySelectorAll: (q) => doc.body.querySelectorAll(q),
    getElementById: (id) => doc.body.all().find((x) => x.attrs.id === id) || null, addEventListener(t, f) { (doc.on[t] = doc.on[t] || []).push(f); },
    fire: (t) => (doc.on[t] || []).forEach((f) => f({})) });
  return { doc, host };
}

const NONE = { brains: {}, connections: {}, ai_accounts: [], models: {}, background: "", channels: [] };
const person = (id, name, role, teams) => ({ id, name, status: "active", role, joined: true, invite: null, spent_today: 0, limit: 1, locked_by: null, leaving: false,
  can: { lock: true, unlock: false, invite_again: false }, record: true, teams, manages: [], spend_usd: null, grants: copy(NONE),
  sources: { brains: {}, connections: {}, ai_accounts: [], models: {}, background: {}, channels: {}, spend_usd: "default" } });
function server() {
  return { rev: 5, status: 200, posts: [], asked: [], held: null, activity: null,
    state: { ok: true, role: "owner", ready: true, needs_password: false, default_spend_usd: 1, company_brain: { name: "Cong-ty", label: "Công ty" }, leftovers: [],
      people: [person("an", "An", "member", ["kd"]), person("ql", "Quân", "manager", ["kd"]), person("hoa", "Hoa", "manager", [])],
      teams: { kd: { name: "Kinh doanh", managers: ["ql"], grants: copy(NONE), spend_usd: null }, kt: { name: "Kế toán", managers: [], grants: copy(NONE), spend_usd: null } } },
    options: { ok: true, brains: [{ name: "Shop", label: "Cửa hàng" }, { name: "Cong-ty", label: "Công ty" }, { name: "Kho", label: "Kho" }], connections: [], ai_accounts: [], models: {}, unpriced: {}, levels: {}, max_limit_usd: 10000 } };
}
// The dashboard around the page on a phone: the real Back handling of app-shell.js over a made-up history.
function around() {
  const shell = fs.readFileSync(path.resolve(__dirname, "../../dashboard/app-shell.js"), "utf8");
  const code = shell.slice(shell.indexOf("  var backs = [];"), shell.indexOf("  // For a change to the history entry"));
  const entries = [null], later = [], on = {}, top = { at: 0 };
  const pop = () => (on.popstate || []).forEach((f) => f({ state: entries[top.at], stopImmediatePropagation() {} }));
  const go = (n) => later.push(() => { top.at += n; pop(); });
  const win = { matchMedia: () => ({ matches: true }), addEventListener(t, f) { (on[t] = on[t] || []).push(f); },
    history: { pushState: (state) => { entries.splice(++top.at, entries.length, state); }, go } };
  win.JavisShell = vm.runInNewContext("(function () { var afters = [], layered = function () { return true; }; " + code + " return { backCloses: backCloses }; })()",
    { window: win, phone: { matches: true }, setTimeout: (f) => later.push(f) });
  const run = async () => { while (later.length) later.shift()(); await settle(); };
  return Object.assign(top, { win, later, settle: run, back: async () => { assert.ok(top.at > 0, "Back leaves the app"); go(-1); await run(); } });
}
// `state`: what the browser kept in the history, as after loading the page again.
async function open(s = server(), hash = "#people/an", phone = null, state = null) {
  const { doc, host } = document_(), timers = [], win = { on: {} };
  const answer = (status, d) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(copy(d)) });
  Object.assign(win, { document: doc, location: { hash, origin: "https://x.example", host: "x.example" }, navigator: {}, history: { state, back() {}, replaceState: (a, b, h) => { win.history.state = a; win.location.hash = h; }, pushState: (a, b, h) => { win.history.state = a; win.location.hash = h; win.pushed++; } },
    parent: phone && phone.win, pushed: 0, matchMedia: () => ({ matches: !!phone, addEventListener() {} }), addEventListener(t, f) { (win.on[t] = win.on[t] || []).push(f); }, scrollTo() {}, JavisUiKit: { toast() {} } });
  const ctx = { window: win, document: doc, console, Promise, Object, setTimeout: (f) => (phone ? phone.later.push(f) : 0), FormData: class { append() {} }, encodeURIComponent,
    setInterval: (f, ms) => { timers.push([f, ms]); }, fetch: (url, o) => {
      if (!o || o.method !== "POST") {
        s.asked.push(url);
        if (s.status >= 400) return answer(s.status, { ok: false });
        // `activity(url)`: {status, body} or a promise of it; without one the page finds no numbers of anybody.
        if (/^api\/activity/.test(url)) {
          return Promise.resolve(s.activity ? s.activity(url) : { status: 404, body: { ok: false, code: "unknown_person", error: "-" } }).then((r) => answer(r.status || 200, r.body));
        }
        return (s.held || Promise.resolve()).then(() => answer(200, { ...(/options/.test(url) ? s.options : s.state), rev: s.rev }));
      }
      if (/brains\/new/.test(url)) return answer(200, { ok: true, name: "Moi" });
      const body = JSON.parse(o.body); s.posts.push([url, body]);
      if (body.rev !== s.rev) return answer(409, { ok: false, code: "stale", error: "stale", rev: s.rev });
      s.rev++;
      return answer(200, { ok: true, rev: s.rev, id: body.id || "new", links_ended: [] });
    } };
  vm.createContext(ctx);
  FILES.forEach((f) => vm.runInContext(read(f), ctx, { filename: f }));
  await settle();
  const P = win.ThinkStaff, dlg = () => doc.body.querySelector("dialog"), within = (n, tag, words) => n.querySelectorAll(tag).find((b) => b.textContent.trim().startsWith(words));
  const page = { s, doc, host, P, win, timers, dlg,
    press: async (words, n) => { const b = within(n || dlg() || host, "button", words); assert.ok(b, "no button " + words); if (b.attrs.type === "submit") { let f = b; while (f.tag !== "form") f = f.parent; f.fire("submit"); } else b.click(); await settle(); },
    tick: (words, n) => { const i = within(n || dlg(), "label", words).querySelector("input"); i.checked = i.attrs.type === "radio" ? true : !i.checked; i.fire("change"); return i; },
    ticked: (n) => (n || dlg()).querySelectorAll("label").filter((l) => { const i = l.querySelector("input"); return i && i.checked; }).map((l) => l.textContent),
    type: (input, text) => { input.value = text; input.fire("input"); },
    last: () => s.posts[s.posts.length - 1], reload: async () => { P.reload(); await settle(); },
    visible: async () => { doc.activeElement = null; doc.fire("visibilitychange"); await settle(); } };
  return page;
}

module.exports = { read, settle, copy, NONE, person, server, around, open };
