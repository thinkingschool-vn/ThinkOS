/* The page the app opens on: Today on a new visit, the page on screen after a reload, a link in the address before both.
   Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_start_page.js

   Runs the real app-shell.js, nav-map.js and rail-layout.js with khoiPhucTrang, navigateTo, the plugin page, the member's
   pages and the start of boot() cut out of console.js. Only the page drawing, the server and the document are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const CON = read("dashboard/console.js");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
function cut(from, to) {
  const a = CON.indexOf(from), b = CON.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error("console.js no longer holds " + from);
  return CON.slice(a, b + to.length);
}
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
const PLUGIN = { id: "ext:team", path: "/ext/team/", label: "Team", group: "viec" };

// One browser tab. `session`: its sessionStorage page (null: a new visit). `member`: the optional pages the server opens
// for it, or null for the owner. `before(page)` runs before boot() picks the page.
function page({ session = null, hash = "", member = null, plugins = [], phone = false, saved = {}, before = null } = {}) {
  const on = {}, drawn = [], replaced = [], hold = [], bodyEl = { innerHTML: "", classList: { add() {}, remove() {} }, querySelector: () => ({ addEventListener() {} }) };
  const store = (o) => ({ data: o, getItem: (k) => (k in o ? o[k] : null), setItem: (k, v) => { o[k] = String(v); }, removeItem: (k) => { delete o[k]; } });
  const el = () => ({ innerHTML: "", classList: { toggle() {}, add() {}, remove() {} }, querySelector: () => null, querySelectorAll: () => [], setAttribute() {}, addEventListener() {} });
  const answer = (j) => new Promise((res) => hold.push(() => res({ ok: true, status: 200, json: async () => j })));
  const box = { console, setTimeout, clearTimeout, Promise, JSON, Object, Array, String, RegExp, parseInt, decodeURIComponent, Number, Date,
    sessionStorage: store(session === null ? {} : { javis_page: session }), localStorage: store({ ...saved }),
    location: { hash, pathname: "/", search: "" }, history: { state: null, entries: 0, pushState(s) { box.history.state = s; }, go() {},
      replaceState(s, t, url) { replaced.push(url); box.location.hash = url.includes("#") ? url.slice(url.indexOf("#")) : ""; } },
    matchMedia: () => ({ matches: phone, addEventListener() {} }), performance: null,
    addEventListener(n, f) { (on[n] = on[n] || []).push(f); },
    document: { body: el(), documentElement: el(), activeElement: null, hidden: false, getElementById: el, querySelector: () => null, querySelectorAll: () => [], addEventListener() {} },
    fetch(url) {
      if (url.startsWith("/ui/plugin-menu")) return answer({ items: plugins });
      if (url.startsWith("/me/agents")) return answer({ agents: member.includes("workspace") ? [{}] : [] });
      if (url.startsWith("/me/background")) return answer({ shown: member.includes("tasks") });
      return answer({});
    } };
  box.window = box;
  box.t = (k) => k; box.ic = () => ""; box.currentBrainPath = () => "brain";
  box.JavisAccount = { member: () => !!member, ready: Promise.resolve({ member: !!member }), user: () => (member ? "lan" : "owner") };
  const stores = {};
  box.Alpine = { store: (n, v) => (v === undefined ? stores[n] : (stores[n] = v)), effect: (f) => f(), nextTick: (f) => f() };
  vm.createContext(box);
  for (const f of ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"]) vm.runInContext(read("dashboard/" + f), box, { filename: f });
  Object.assign(box, { __drawn: drawn, __body: bodyEl });
  vm.runInContext(`
    const VIEW_META = { home: {} }, VIEW_ICON = {}, COLLAPSE_ICON = "", MEMBER_VIEWS = { conversations: [], workspace: [], tasks: [], models: [], settings: [] };
    const esc = String, t = (k) => k, body = () => __body, saveViewport = () => {}, trackNavigation = () => {}, refreshModelUi = () => {}, parkQuickSet = () => {}, recomputeGraph = () => {};
    const _goiNhom = () => {}, openTaskLink = () => { Alpine.store("nav").go("tasks"); }, openConvLink = () => { Alpine.store("nav").go("conversations"); };
    const openVaultPath = () => {}, moCongSu = () => { setTimeout(() => Alpine.store("nav").go("workspace"), 0); };
    let _pageLeave = null, _pagePrev = "", _tabHoiThoaiCho = "", _renderGen = 0;
    ${cut("  const RAIL_ITEMS = [", "const RAIL_BY_ID = Object.fromEntries(RAIL_ITEMS.map(i => [i.id, i]));")}
    ${cut("  let _railPlugins = [];", "\n  }\n")}
    ${cut("  // What nav-map.js builds the menu from.", "catch (e) {} }\n")}
    ${cut("  const _memberHas = {};", "  // Its rights can change while it is signed in")}
    ${cut("  let _pluginMenuP = null", "  // icon lấy từ VIEW_ICON")}
    ${cut("  function renderPluginPage(el, id) {", "\n  }\n")}
    ${cut("  const TRANG_GOP = {", "  // conversations.js loads lazily")}
    ${cut("  const OWNER_ONLY_PAGE = ", "  // Local diagnostic ring")}
    ${cut("  function navigateTo(id) {", "\n  }\n")}
    function renderPage(id) { _renderGen++; __drawn.push(id); __body.innerHTML = ""; if (id.startsWith("ext:")) return renderPluginPage(__body, id); if (id === OWNER_ONLY_PAGE) renderOwnerOnly(__body); }
    ${cut('    Alpine.store("nav", {', "\n    });")}
    JavisShell.connect({ env: shellEnv, nav: Alpine.store("nav") });
    window.__boot = () => {
      loadPluginMenu(); loadMemberPages();
      khoiPhucTrang();
      ${cut("    let deepHashDone = null;", "    if (member) {").replace(/    if \(member\) \{$/, "")}
      window.__link = runDeepLink;
    };
  `, box);
  const nav = stores.nav;
  const p = { box, nav, drawn, replaced, at: () => nav.active, tab: () => nav.settingsTab, key: () => box.sessionStorage.data.javis_page, body: () => bodyEl.innerHTML,
    go: (id, tab) => (tab ? vm.runInContext(`navigateTo(${JSON.stringify(id)}, true, ${JSON.stringify(tab)})`, box) : nav.go(id)),
    follow(h) { const was = box.location.hash; box.location.hash = h; if (h !== was) on.hashchange.forEach((f) => f()); },   // as a browser: no event for the same address
    pop(state) { const e = { state, stopImmediatePropagation() {} }; (on.popstate || []).forEach((f) => f(e)); },
    async answer() { for (let i = 0; i < 4; i++) { await settle(); hold.splice(0).forEach((f) => f()); } await settle(); },
    async take(now) { member = now; vm.runInContext("loadMemberPages()", box); await p.answer(); },   // the owner changed what this member may open
    reload(more) { return page({ session: p.key() === undefined ? null : p.key(), hash: box.location.hash, member, plugins, ...more }); } };
  if (before) before(p);
  box.__boot();
  return p;
}
const start = (o) => page(o).at();

(async function () {
  check("new visit opens Today", start({ session: null, hash: "" }) === "today");
  check("reload stays", start({ session: "files", hash: "" }) === "files");
  check("a deep link wins", start({ session: "files", hash: "#p=models" }) === "models");
  check("member opens Chat", start({ member: [], session: null, hash: "" }) === "chat");
  check("the page remembered by older versions no longer decides", start({ saved: { javis_last_page: "workspace" } }) === "today");

  // ───────────── every page stays ─────────────
  for (const id of ["today", "home", "chat", "tasks", "conversations", "workspace", "teams", "files", "settings", "models", "account", "advanced", "terminal"]) {
    const p = page(); p.go("chat"); p.go(id);
    const q = p.reload();
    check("reload stays on " + id, q.at() === id && !q.drawn.some((x) => x !== id), [q.at(), q.drawn]);
  }
  let p = page(); p.go("settings", "voice");
  check("... and on the tab of Settings", p.reload().at() === "settings" && p.reload().tab() === "voice", p.key());
  p.go("usage");
  check("... opened by its old page name too", p.reload().tab() === "usage", p.key());
  p.go("settings");
  check("General is the plain page", p.key() === "settings");
  const a = page({ session: "files" }), b = page({ session: "learn" });
  a.go("share");
  check("each browser tab keeps its own page", a.reload().at() === "share" && b.reload().at() === "learn");
  for (const bad of ["not-a-page", "constructor", "owner-only", "", "/", "ext:"]) {
    check("a saved page that does not exist opens Today: " + JSON.stringify(bad), start({ session: bad }) === "today", start({ session: bad }));
  }

  // ───────────── links ─────────────
  check("links to one thing open on its page at once, with no other page first", page({ session: "files", hash: "#task=k:1" }).drawn.join() === "tasks"
    && page({ hash: "#ht=12" }).drawn.join() === "conversations" && page({ hash: "#cs=agent:lan" }).drawn.join() === "workspace" && page({ hash: "#p=kanban" }).drawn.join() === "tasks");
  check("a file link opens beside the chat, or on the page that was reloaded", start({ hash: "#open=a.md" }) === "chat" && start({ hash: "#open=a.md", session: "files" }) === "files");
  p = page({ hash: "#p=models" });
  check("the link is still in the address while its page is open", p.box.location.hash === "#p=models");
  p.go("tasks");
  p.box.__link();       // the settings have arrived
  check("leaving before the settings arrive is not undone", p.at() === "tasks", p.at());
  check("once left, the link is out of the address: a reload stays", p.box.location.hash === "" && p.reload().at() === "tasks", [p.box.location.hash, p.reload().at()]);
  p.follow("#p=models");
  check("... and the same link works again", p.at() === "models", p.at());
  p.follow("#p=files"); p.follow("#p=models");
  check("going back and forth between two links still works", p.at() === "models" && p.box.location.hash === "#p=models");
  p = page({ hash: "#cs=agent:lan" }); p.box.__link(); await settle(); await new Promise((r) => setTimeout(r, 5));
  check("a partner's link stays in the address while the partners page opens", p.box.location.hash === "#cs=agent:lan" && p.at() === "workspace", p.box.location.hash);
  p.go("chat");
  check("... and goes when it is left", p.box.location.hash === "");
  p = page({ hash: "#p=models", phone: true });
  const out = p.box.JavisShell.backCloses(() => {});     // the "More" sheet: its own entry on top of the history
  p.go("files"); out();
  check("phone: under an open sheet the address is left alone", p.box.location.hash === "#p=models" && !p.replaced.length, p.replaced);
  await new Promise((r) => setTimeout(r, 5)); p.pop(null);
  check("... and cleaned once the sheet's entry is gone", p.box.location.hash === "" && p.at() === "files", [p.box.location.hash, p.at()]);

  // ───────────── something opened a page before the start ─────────────
  p = page({ before: (q) => q.go("teams") });
  check("a voice command or a notice that opened a page first is kept", p.at() === "teams" && p.drawn.join() === "teams", p.drawn);

  // ───────────── a page of a plugin ─────────────
  p = page({ session: "ext:team", plugins: [PLUGIN] });
  check("a plugin's page waits for the menu, with the waiting line that keeps the start-up screen", p.at() === "ext:team" && /pg-loading/.test(p.body()), p.body());
  await p.answer();
  check("... then shows", p.at() === "ext:team" && /plugin-frame/.test(p.body()), p.body());
  p = page({ session: "ext:team" });
  await p.answer();
  check("the plugin is gone: Today", p.at() === "today" && p.key() === "today", [p.at(), p.key()]);
  p = page({ session: "ext:team", member: [] });
  await p.answer();
  check("... Chat for a member", p.at() === "chat", p.at());
  p = page({ session: "ext:team" }); p.go("files"); await p.answer();
  check("moved on while it waited: nothing pulls back", p.at() === "files", p.at());
  p = page(); await p.answer(); p.go("ext:team");
  check("opened by hand, a plugin that is gone says so", p.at() === "ext:team" && /plugin-gone/.test(p.body()), p.body());

  // ───────────── a member ─────────────
  check("a member's saved owner page opens Chat", start({ member: [], session: "files" }) === "chat" && start({ member: [], session: "today" }) === "chat");
  p = page({ member: ["tasks"], session: "tasks" });
  await p.answer();
  check("a page the server opens for this member stays after a reload", p.at() === "tasks" && !p.drawn.includes("chat"), [p.at(), p.drawn]);
  p = page({ member: [], session: "tasks" });
  await p.answer();
  check("... and opens Chat once it was taken away", p.at() === "chat" && p.key() === "chat", [p.at(), p.key()]);
  p = page({ member: ["tasks"], session: "tasks" }); await p.answer(); p.go("chat");
  await p.take([]); p.go("tasks"); await p.answer();
  check("taken away later: a link to it says so, it does not jump to Chat", p.at() === "owner-only", p.at());
  p = page({ member: [], hash: "#p=tasks" });
  await p.answer();
  check("opened by a link it says only the owner can", p.at() === "owner-only" && /rail.owner_only/.test(p.body()), [p.at(), p.body()]);

  // ───────────── signing out ─────────────
  const cache = read("dashboard/chat-cache.js"), sess = { javis_page: "settings", other: "1" };
  const keep = (o) => ({ get length() { return Object.keys(o).length; }, key: (i) => Object.keys(o)[i], getItem: (k) => (k in o ? o[k] : null), setItem: (k, v) => { o[k] = v; }, removeItem: (k) => { delete o[k]; } });
  const c = { console, Promise, Date, Math, String, parseInt, setTimeout: () => 0, localStorage: keep({}), sessionStorage: keep(sess), addEventListener() {} };
  c.window = c; vm.createContext(c); vm.runInContext(cache, c);
  c.JavisChatCache.leave();
  check("signing out forgets the page: the next sign-in is a new visit", !("javis_page" in sess) && sess.other === "1", sess);

  process.exit(failed ? 1 : 0);
})();
