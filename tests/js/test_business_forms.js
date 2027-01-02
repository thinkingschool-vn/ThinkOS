/* The forms of the Staff page against a server that other people change meanwhile.

       node tests/js/test_business_forms.js

   The page's own files run in a small document. Each form sends the revision it was opened with, so nothing somebody
   else changed is overwritten without a word; what was typed survives the page looking again by itself. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const PLUGIN = path.resolve(__dirname, "../../system/plugins/thinkos-business");
const read = (f) => fs.readFileSync(path.join(PLUGIN, f), "utf8");
const FILES = [...read("page.html").matchAll(/<script src="([^"]*?)(page[\w-]*\.js)/g)].map((m) => m[2]).filter((f) => f !== "page-theme.js");

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); } catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const settle = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const copy = (x) => JSON.parse(JSON.stringify(x));

// ---- a small document: what the page needs of one and nothing more ----
function fits(n, q) {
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
      focus() { doc.activeElement = n; }, scrollIntoView() {}, select() {}, click() { n.fire("click"); },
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
  return { rev: 5, status: 200, posts: [], held: null,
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
async function open(s = server(), hash = "#people/an", phone = null) {
  const { doc, host } = document_(), timers = [], win = { on: {} };
  const answer = (status, d) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(copy(d)) });
  Object.assign(win, { document: doc, location: { hash, origin: "https://x.example", host: "x.example" }, navigator: {}, history: { replaceState: (a, b, h) => { win.location.hash = h; }, pushState: (a, b, h) => { win.location.hash = h; win.pushed++; } },
    parent: phone && phone.win, pushed: 0, matchMedia: () => ({ matches: !!phone, addEventListener() {} }), addEventListener(t, f) { (win.on[t] = win.on[t] || []).push(f); }, scrollTo() {}, JavisUiKit: { toast() {} } });
  const ctx = { window: win, document: doc, console, Promise, Object, setTimeout: (f) => (phone ? phone.later.push(f) : 0), FormData: class { append() {} }, encodeURIComponent,
    setInterval: (f, ms) => { timers.push([f, ms]); }, fetch: (url, o) => {
      if (!o || o.method !== "POST") {
        if (s.status >= 400) return answer(s.status, { ok: false });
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

(async () => {
  await check("the files of the page run here", async () => { const p = await open(); assert.match(p.host.textContent, /An.*Kinh doanh/); });

  // ---- which revision each form sends ----
  const elsewhere = async (p, change) => { change(p.s.state); p.s.rev++; await p.reload(); };
  await check("rights: changed elsewhere and loaded under the open form, the save is refused first", async () => {
    const p = await open();
    await p.press("Sửa quyền và hạn mức"); p.tick("Nhắc hẹn");
    await elsewhere(p, (st) => { st.people[0].grants.brains = { Shop: { level: "edit", label: "Cửa hàng" } }; });
    await p.press("Lưu");
    assert.equal(p.last()[1].rev, 5); assert.match(p.dlg().textContent, /giữ phần bạn sửa/);
    await p.press("Lưu");
    assert.deepEqual([p.last()[1].rev, p.last()[1].grants.brains, p.last()[1].grants.background], [6, { Shop: "edit" }, "reminder"]);
  });
  await check("name, role and teams", async () => {
    const p = await open();
    await p.press("Sửa tên, vai trò, team"); p.tick("Kế toán");
    await elsewhere(p, (st) => { st.people[0].teams = []; });
    await p.press("Lưu"); assert.equal(p.last()[1].rev, 5);
    await p.press("Lưu"); assert.deepEqual([p.last()[1].rev, p.last()[1].teams], [6, ["kt"]]);
  });
  await check("a team: after the refusal the ticks are those of now, with what was ticked here", async () => {
    const p = await open(server(), "#teams/kd");
    await p.press("Sửa tên và người phụ trách"); p.type(p.dlg().querySelector("input"), "Bán hàng");
    await elsewhere(p, (st) => { st.teams.kd.managers = ["hoa"]; });
    await p.press("Lưu"); assert.equal(p.last()[1].rev, 5);
    assert.match(p.dlg().textContent, /giữ phần bạn sửa/); assert.deepEqual(p.ticked().map((t) => t.slice(0, 3)), ["Hoa"]);
    await p.press("Lưu"); assert.deepEqual(p.last()[1], { rev: 6, id: "kd", name: "Bán hàng" }, "the managers are not touched");
  });
  await check("... and a tick made here is added to them", async () => {
    const p = await open(server(), "#teams/kt");
    await p.press("Sửa tên và người phụ trách"); p.tick("Quân");
    await elsewhere(p, (st) => { st.teams.kt.managers = ["hoa"]; });
    await p.press("Lưu"); await p.press("Lưu");
    assert.deepEqual([p.last()[1].rev, [...p.last()[1].managers].sort()], [6, ["hoa", "ql"]]);
  });
  await check("... a team that is gone is said", async () => {
    const p = await open(server(), "#teams/kd");
    await p.press("Sửa tên và người phụ trách"); p.tick("Hoa");
    await elsewhere(p, (st) => { delete st.teams.kd; });
    await p.press("Lưu"); assert.match(p.dlg().textContent, /Team này không còn/);
  });
  await check("deleting a team: refused once, then with the words of now", async () => {
    const p = await open(server(), "#teams/kd");
    await p.press("Xóa team"); assert.match(p.dlg().textContent, /2 người sẽ mất/);
    await elsewhere(p, (st) => { st.people[2].teams = ["kd"]; });
    await p.press("Xóa team"); assert.equal(p.last()[1].rev, 5); assert.match(p.dlg().textContent, /3 người sẽ mất/);
    await p.press("Xóa team"); assert.equal(p.last()[1].rev, 6);
  });
  await check("the company brain", async () => {
    const p = await open(server(), "#settings");
    await p.press("Đổi bộ não"); p.tick("Dùng một bộ não đang có"); p.tick("Cửa hàng");
    await elsewhere(p, (st) => { st.company_brain = { name: "Kho", label: "Kho" }; });
    await p.press("Lưu"); assert.equal(p.last()[1].rev, 5); assert.match(p.dlg().textContent, /giữ phần bạn sửa/);
    assert.match(p.dlg().querySelectorAll("label").find((l) => l.textContent.startsWith("Kho")).textContent, /hiện nay|đang|Bộ não công ty/i);
    await p.press("Lưu"); assert.deepEqual(p.last()[1], { rev: 6, company_brain: "Shop" });
  });
  await check("several calls in a row go on with the running revision", async () => {
    const p = await open(server(), "#teams/kt");
    await p.press("Thêm người"); p.tick("An"); p.tick("Hoa"); await p.press("Thêm");
    assert.deepEqual(p.s.posts.map((x) => x[1].rev), [5, 6]); assert.equal(p.dlg(), null);
  });

  // ---- what was typed ----
  const limit = (p) => p.host.querySelector(".st-settings").querySelectorAll("input").find((i) => i.attrs.inputmode === "decimal");
  await check("the common limit: changed elsewhere, the typed number and the reason both stay", async () => {
    const p = await open(server(), "#settings");
    p.type(limit(p), "3");
    p.s.state.default_spend_usd = 7; p.s.rev++;
    await p.press("Lưu", p.host);
    assert.equal(p.last()[1].rev, 5); assert.equal(limit(p).value, "3");
    assert.match(p.host.textContent, /giữ phần bạn sửa/); assert.match(p.host.textContent, /7 USD mỗi ngày/, "what it is now");
    await p.press("Lưu", p.host); assert.deepEqual(p.last()[1], { rev: 6, default_spend_usd: 3 });
  });
  await check("... nothing typed: the page shows what is new", async () => {
    const p = await open(server(), "#settings");
    await elsewhere(p, (st) => { st.default_spend_usd = 7; }); assert.equal(limit(p).value, "7");
  });
  await check("... and leaving the tab drops what was typed", async () => {
    const p = await open(server(), "#settings");
    p.type(limit(p), "3"); p.P.go({ tab: "people", id: "" }); p.P.go({ tab: "settings", id: "" }); assert.equal(limit(p).value, "1");
  });
  await check("coming back to the browser tab asks as the quiet look does", async () => {
    const p = await open(server(), "#settings");
    p.type(limit(p), "3"); p.s.state.default_spend_usd = 7; p.s.rev++; await p.visible(); assert.equal(limit(p).value, "3");
    const q = await open(); q.s.state.people[0].name = "An Mới"; q.s.rev++; await q.visible(); assert.match(q.host.textContent, /An Mới/);
  });
  const fresh = () => { const s = server(); Object.assign(s.state, { company_brain: null, people: [], teams: {} }); return s; };
  await check("the first use: the typed name stays, by itself and after a refusal", async () => {
    const p = await open(fresh()), name = () => p.host.querySelectorAll("input").find((i) => i.attrs.type === "text");
    p.type(name(), "Mây"); p.s.state.leftovers = [{ id: "x" }]; p.s.rev++; await p.visible(); await p.timers[0][0](); await settle();
    assert.equal(name().value, "Mây"); assert.equal(p.P.S.state.rev, 5, "it did not even ask");
    await p.press("Bắt đầu", p.host); assert.equal(p.last()[1].rev, 5);
    assert.equal(name().value, "Mây"); assert.match(p.host.textContent, /Có người vừa đổi/);
    await p.press("Bắt đầu", p.host); assert.equal(p.last()[1].rev, 6);
  });

  // ---- Back on a phone, inside the dashboard ----
  const row = async (p, id) => { p.host.querySelectorAll("button").find((b) => b.attrs["data-k"] === "person-" + id).click(); await settle(); };
  await check("Back closes the dialog, then the person, and the page is left with nothing behind", async () => {
    const d = around(), p = await open(server(), "#people", d);
    await row(p, "an"); assert.equal(d.at, 1); assert.equal(p.win.pushed, 0, "no entry of the frame's own");
    await p.press("Khóa"); assert.equal(d.at, 2);
    await d.back(); assert.equal(p.dlg(), null); assert.equal(p.win.location.hash, "#people/an");
    await d.back(); assert.equal(p.win.location.hash, "#people"); assert.equal(d.at, 0);
  });
  await check("closing by its own button, or leaving the page, takes the entry out", async () => {
    const d = around(), p = await open(server(), "#people", d);
    await p.press("Mời người"); assert.equal(d.at, 1);
    await p.press("Hủy"); await d.settle(); assert.equal(d.at, 0);
    await row(p, "an"); await p.press("Khóa"); assert.equal(d.at, 2);
    p.win.on.pagehide.forEach((f) => f({ persisted: true })); await d.settle(); assert.equal(d.at, 2, "put aside by the browser: nothing changed");
    p.win.on.pagehide.forEach((f) => f({ persisted: false })); await d.settle(); assert.equal(d.at, 0);
  });
  await check("the back button of the page counts like Back", async () => {
    const d = around(), p = await open(server(), "#people", d);
    await row(p, "an"); p.host.querySelector(".st-back").querySelector("button").click(); await d.settle();
    assert.equal(p.win.location.hash, "#people"); assert.equal(d.at, 0);
  });
  await check("what was typed is asked about, and the next Back asks again", async () => {
    const d = around(), p = await open(server(), "#people", d);
    await row(p, "an"); await p.press("Sửa quyền và hạn mức"); p.tick("Nhắc hẹn");
    await d.back(); assert.ok(p.dlg(), "still open"); assert.equal(d.at, 2);
  });
  await check("after an invite Back closes the link first, then the person", async () => {
    const d = around(), s = server(), p = await open(s, "#people", d);
    await p.press("Mời người"); p.type(p.dlg().querySelector("input"), "Lan"); await p.press("Tạo lời mời"); await d.settle();
    assert.match(p.dlg().textContent, /link/i); assert.equal(p.win.location.hash, "#people/lan"); assert.equal(d.at, 2);
    await d.back(); assert.equal(p.dlg(), null); assert.equal(p.win.location.hash, "#people/lan");
    await d.back(); assert.equal(p.win.location.hash, "#people");
  });
  await check("on its own, or in a page it may not look at, it works as before", async () => {
    const closed = {}; Object.defineProperty(closed, "matchMedia", { get() { throw new Error("cross-origin"); } });
    for (const win of [{ matchMedia: () => ({ matches: true }) }, closed]) {
      const p = await open(server(), "#people", { win, later: [] });
      await row(p, "an"); assert.equal(p.win.pushed, 1); await p.press("Khóa"); await p.press("Hủy"); assert.equal(p.dlg(), null);
    }
  });
  await check("no password yet: the button leads to where it is set", async () => {
    const s = server(); s.state.needs_password = true;
    const p = await open(s, "#people");
    assert.equal(p.host.querySelector("a").attrs.href, "/#p=account"); assert.match(p.host.textContent, /Mở Tài khoản/);
  });

  // ---- a quiet look ----
  await check("a quiet look that is refused shows it, the names go", async () => {
    for (const status of [401, 403]) {
      const p = await open(); p.s.status = status; await p.timers[0][0](); await settle();
      assert.ok(!/Kinh doanh/.test(p.host.textContent), String(status)); assert.match(p.host.textContent, /Thử lại/);
    }
    const p = await open(); p.s.status = 500; await p.timers[0][0](); await settle(); assert.match(p.host.textContent, /Kinh doanh/, "a stumble of the server changes nothing");
  });
  console.log(failed ? failed + " FAILED" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
