/* The old top bar is gone: what was on it lives in the side menu, the user menu and the phone header. Section 4 of
   docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_shell_relocated.js

   Runs the real app-shell.js, status-line.js and background-strip.js. Only the document, the clock and the network are
   stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const fakeHistory = require("./_history.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const HTML = read("dashboard/index.html").replace(/<!--[\s\S]*?-->/g, "");
const CSS = ["style.css", "console.css", "app-shell.css"].map((f) => read("dashboard/" + f)).join("\n").replace(/\/\*[\s\S]*?\*\//g, "");
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const say = (k, v) => String(VI[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && v[n] != null ? v[n] : m));
const tick = () => new Promise((r) => setImmediate(r));

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const block = (from, to) => { const i = HTML.indexOf(from); return i < 0 ? "" : HTML.slice(i, HTML.indexOf(to, i) + to.length); };

// ---- each thing is on the page once, in its new place ----
for (const id of ["graphSource", "notificationTrigger", "soundToggle", "themeToggle", "installAppBtn", "railLang", "railVersion", "aiBanner"])
  check("exactly one #" + id, (HTML.match(new RegExp('id="' + id + '"', "g")) || []).length === 1);
check("hud-top is gone", !/class="hud-top"/.test(HTML));
const left = ["index.html", "style.css", "console.css", "app-shell.css", "app-shell.js", "mobile-chat.js", "console.js", "coding.js", "model-picker.js"]
  .filter((f) => /hud-top|navToggle|nav-toggle|bar-no-more|rail-sys|sysLbl|sysHost|hud-center-title|rail-foot/.test(read("dashboard/" + f)));
check("no code or style of the old bar, its menu button or the sheet's leftovers is left", left.length === 0, left);
const menu = block('<div class="user-menu"', "\n  </div>"), side = block('<div class="rail-top"', '<div class="rail-nav"');
const phoneTop = block('<header class="phone-top"', "</header>");
for (const id of ["notificationTrigger", "themeToggle", "soundToggle", "railLang", "installAppBtn"])
  check("#" + id + " is in the user menu", menu.includes('id="' + id + '"'));
check("the user menu leads to the account", /data-account/.test(menu));
// 2027-01-02: the AI warning left the menu for the strip over the content (tests/js/test_ai_banner.js).
check("the side menu starts with the brain picker, then the search box", side.indexOf('id="graphSource"') > 0
  && side.indexOf("data-goto") > side.indexOf('id="graphSource"'));
check("the phone header has the search button, then the user's picture", phoneTop.indexOf("goto-phone") > 0
  && phoneTop.indexOf("data-user") > phoneTop.indexOf("goto-phone"));
const rail = block('<nav class="rail"', "</nav>");
check("the side menu ends with the user row, and holds no language box or version", /class="rail-user"[^>]*data-user/.test(rail)
  && !/railLang|railVersion/.test(rail) && rail.indexOf("rail-user") > rail.indexOf("rail-end"));

// ---- a page load of the shell ----
function load({ width = 1440, member = false, name = "", avatar = "", member_wait } = {}) {
  const docOn = {}, winOn = {}, mqOn = [], clock = { now: 1000 }, went = [];
  const doc = { activeElement: null };
  const classes = new Set();
  const classList = (set) => ({ toggle: (c, on) => { if (on === undefined ? !set.has(c) : on) set.add(c); else set.delete(c); },
    add: (c) => set.add(c), remove: (c) => set.delete(c), contains: (c) => set.has(c) });
  const node = (nm, opts = {}) => {
    const el = { name: nm, attrs: {}, dataset: {}, style: {}, innerHTML: "", hidden: false, isConnected: true, kids: [], parentNode: null,
      offsetHeight: 300, offsetWidth: 260, classList: classList(new Set()),
      setAttribute(k, v) { el.attrs[k] = String(v); }, removeAttribute(k) { delete el.attrs[k]; },
      insertBefore(c, at) { if (c.parentNode) c.parentNode.kids.splice(c.parentNode.kids.indexOf(c), 1); c.parentNode = el;
        el.kids.splice(at ? el.kids.indexOf(at) : el.kids.length, 0, c); return c; },
      contains: (x) => { for (; x; x = x.parentNode) if (x === el) return true; return false; },
      getClientRects: () => (el.hidden ? [] : [{}]), getBoundingClientRect: () => opts.at || { left: 12, top: 840, right: 220, bottom: 884 },
      focus() { doc.activeElement = el; },
      find: {}, querySelector: (s) => el.find[s] || null, querySelectorAll: () => el.kids };
    return el;
  };
  const railTop = node("side"), phoneTop = node("phone-top"), brain = node("brain");
  const sideSearch = node("search"), phoneSearch = node("search");
  [brain, sideSearch].forEach((x) => railTop.insertBefore(x)); railTop.find["[data-goto]"] = sideSearch;
  phoneTop.insertBefore(phoneSearch); phoneTop.find["[data-goto]"] = phoneSearch;
  const row = node("row"), pic = node("pic", { at: { left: 338, top: 6, right: 382, bottom: 50 } });
  const avs = [row, pic].map((b) => (b.find[".user-av"] = node("av")));
  row.find[".user-name"] = node("words");
  const box = node("userMenu"); box.hidden = true;
  const bell = node("bell"), theme = node("theme"), install = node("install"), account = node("account");
  install.hidden = true;
  [bell, theme, install, account].forEach((x) => box.insertBefore(x));
  const body = node("body"); body.classList = classList(classes);
  const byId = { userMenu: box, phoneTop, moreBtn: node("moreBtn"), sectionHead: node("sectionHead"), homeHead: node("homeHead"), graphSource: Object.assign(node("select"), { addEventListener() {} }) };
  const mq = { matches: width <= 860, addEventListener: (t, f) => mqOn.push(f) };
  const others = [];   // what another listener of popstate heard
  const h = fakeHistory((state) => {
    const e = { state, now: false, stopImmediatePropagation() { e.now = true; } };
    if (!send(winOn, "popstate", e).now) others.push(state);
  });
  Object.assign(doc, { hidden: true, body, documentElement: {}, getElementById: (id) => byId[id] || null,
    querySelector: (s) => ({ ".rail-top": railTop, ".navbar-brain": brain, ".rail": node("rail") }[s] || null),
    querySelectorAll: (s) => (s === "[data-user]" ? [row, pic] : []),
    addEventListener: (t, f) => (docOn[t] = docOn[t] || []).push(f) });
  const win = { console, setTimeout: h.setTimeout, clearTimeout() {}, JSON, Object, Array, String, Math, Date: { now: () => clock.now }, document: doc, innerWidth: width, innerHeight: 900,
    history: h.history, matchMedia: () => mq, localStorage: { getItem: () => null, setItem() {} },
    addEventListener: (t, f) => (winOn[t] = winOn[t] || []).push(f),
    removeEventListener: (t, f) => { winOn[t] = (winOn[t] || []).filter((x) => x !== f); },
    t: say, ic: () => "<svg></svg>", Alpine: { effect: (f) => f(), nextTick: (f) => f() },
    JavisNapCham: { goi() {} }, JavisAccount: { member: () => member, avatar: () => avatar, username: () => name, user: () => "", ready: Promise.resolve() } };
  win.window = win;
  vm.createContext(win);
  for (const f of ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"]) vm.runInContext(read("dashboard/" + f), win);
  const can = (id) => !member || id === "chat" || id === "account";
  const nav = { active: "chat", lit: { section: "chat", tab: "chat" }, sections: [], unread: {}, i18nTick: 0, go: (id) => { went.push(id); nav.active = id; } };
  win.JavisShell.connect({ env: () => ({ member, plugins: [], locked: [], order: null, canOpen: can }), nav });
  const hits = (el, sels) => (q) => (q.split(/\s*,\s*/).some((s) => sels.includes(s)) ? el : null);
  const send = (on, type, e) => { for (const f of (on[type] || []).slice()) { f(e); if (e.now) break; } return e; };
  return { win, S: win.JavisShell, doc, body, classes, railTop, phoneTop, brain, row, pic, avs, box, bell, theme, install, account, clock, went, mq,
    tap(el, ...sels) {
      const target = { closest: hits(el, sels), parentNode: el, dataset: el.dataset };
      send(docOn, "pointerdown", { target }); send(docOn, "click", { target });
    },
    key(key, more) {
      const e = Object.assign({ key, target: doc.activeElement || {}, preventDefault() { e.prevented = true; }, stopPropagation() { e.stopped = true; },
        stopImmediatePropagation() { e.stopped = e.now = true; } }, more);
      send(winOn, "keydown", e); if (!e.stopped) send(docOn, "keydown", e);
      return e;
    },
    depth: h.depth, left: h.left, others, settle: h.settle, back: h.back,
    resize(to, tall) { win.innerWidth = to; if (tall) win.innerHeight = tall; mq.matches = to <= 860; mqOn.forEach((f) => f({})); send(winOn, "resize", {}); } };
}

(async () => {
  // ---- the brain picker and the AI warning follow the width ----
  const brainParent = (width) => load({ width }).brain.parentNode.name;
  check("brain picker moves between phone and desktop", brainParent(390) === "phone-top" && brainParent(1440) === "side",
    [brainParent(390), brainParent(1440)]);
  let p = load({ width: 390 });
  const names = (el) => el.kids.map((x) => x.name).join();
  check("... in front of the search button", names(p.phoneTop) === "brain,search", names(p.phoneTop));
  let placed = ""; p.win.JavisBrainPicker = { replace() { placed = p.brain.parentNode.name; } };
  p.resize(1200);
  check("an open brain list is placed again, after its button has moved", placed === "side"
    && /api\.replace = function \(\) \{ if \(open\) place\(\); \};/.test(read("dashboard/brain-picker.js")), placed);
  check("... and go back when the window gets wide", names(p.railTop) === "brain,search", names(p.railTop));

  // ---- who is signed in ----
  p = load({ name: "Lan <b>" }); await tick();
  check("the row shows the account's name, escaped, and its role", p.row.find[".user-name"].innerHTML.includes("<b>Lan &lt;b&gt;</b>")
    && p.row.find[".user-name"].innerHTML.includes(VI["um.owner"]), p.row.find[".user-name"].innerHTML);
  check("with no picture the first letter stands for it", p.avs.every((a) => a.innerHTML === "L"), p.avs.map((a) => a.innerHTML));
  p = load({ name: "lan", member: true, avatar: "/accounts/lan/avatar?v=1" }); await tick();
  check("with a picture both places show it", p.avs.every((a) => a.innerHTML.includes('src="/accounts/lan/avatar?v=1"')));
  check("a member's role is said", p.row.find[".user-name"].innerHTML.includes(VI["um.member"]));
  p = load(); await tick();
  check("no sign-in name: the row says You", p.row.find[".user-name"].innerHTML.includes(VI["um.you"]) && !!EN["um.you"]);

  // ---- unread notices ----
  const avatarDot = ({ unread }) => {
    const q = load(); q.S.setUnread(unread);
    return q.classes.has("noti-unread") && /body\.noti-unread \.user-av::after \{/.test(CSS);
  };
  check("unread notices show on the avatar", avatarDot({ unread: 3 }) === true && avatarDot({ unread: 0 }) === false);
  p.S.setUnread(3);
  check("... and in the button's name", p.pic.attrs["aria-label"] === VI["um.you"] + ", " + say("um.unread", { count: 3 }), p.pic.attrs["aria-label"]);
  check("the bell tells the shell its count", /JavisShell\.setUnread\(tong\)/.test(read("dashboard/notifications.js")));

  // ---- the user menu ----
  p = load(); p.row.focus();
  p.tap(p.row, "[data-user]");
  check("the row opens the menu and the keyboard goes in", !p.box.hidden && p.doc.activeElement === p.bell && p.row.attrs["aria-expanded"] === "true");
  check("it opens above the row when there is no room below", parseFloat(p.box.style.top) === 840 - 300 - 4 && parseFloat(p.box.style.left) === 12, p.box.style);
  let e = p.key("Escape");
  check("Esc closes it, and nothing else hears that Esc", p.box.hidden && e.stopped === true && p.doc.activeElement === p.row
    && p.row.attrs["aria-expanded"] === "false");
  check("the shell says when a menu is open", p.S.menuOpen() === false && (p.S.openUserMenu(p.row), p.S.menuOpen()) === true);
  p.S.closeUserMenu();
  check("closed, it no longer takes Esc", !p.key("Escape").stopped);
  p.tap(p.row, "[data-user]"); p.tap(p.row, "[data-user]");
  check("the second click of one tap does not close it", !p.box.hidden);
  p.clock.now += 500; p.tap(p.row, "[data-user]");
  check("the row again closes it", p.box.hidden);
  p.clock.now += 500; p.tap(p.row, "[data-user]"); p.tap(p.body);
  check("a press elsewhere closes it", p.box.hidden);
  const choose = (q, el, ...sels) => { q.clock.now += 500; q.tap(q.row, "[data-user]"); q.tap(el, "#userMenu", "#userMenu button", ...sels); return !q.box.hidden; };
  check("light/dark and sound keep it open, so the change is seen", choose(load(), p.theme, "#themeToggle") && choose(load(), p.theme, "#soundToggle"));
  check("the bell closes it", choose(load(), p.bell, "#notificationTrigger") === false);
  p = load(); choose(p, p.account, "[data-account]");
  check("Account opens the account page", p.went.join() === "account" && p.box.hidden, p.went);
  p = load({ member: true, name: "lan" }); choose(p, p.account, "[data-account]");
  check("... for a member too", p.went.join() === "account");
  p = load(); p.tap(p.row, "[data-user]");
  p.account.focus(); e = p.key("Tab");
  check("Tab goes round inside it, past what is not drawn", e.prevented && p.doc.activeElement === p.bell);
  e = p.key("Tab", { shiftKey: true });
  check("... and back", e.prevented && p.doc.activeElement === p.account);
  p.key("k", { ctrlKey: true });
  check("the page finder takes its place", p.box.hidden);
  p = load({ width: 390 }); p.S.openUserMenu(p.pic);
  check("on a phone it opens under the picture, inside the screen", !p.box.hidden && parseFloat(p.box.style.top) === 54
    && parseFloat(p.box.style.left) === 390 - 260 - 8, p.box.style);
  p.resize(1000);
  check("turning the phone closes it", p.box.hidden);

  check("so does a computer's window that gets lower: the menu would hang off the screen",
    (p = load(), p.S.openUserMenu(p.row), p.resize(1440, 560), p.box.hidden));
  check("a phone that only gets lower (its address bar, a keyboard) keeps it",
    (p = load({ width: 390 }), p.S.openUserMenu(p.pic), p.resize(390, 500), !p.box.hidden));

  // ---- Back on a phone closes what is open, and nothing of it stays behind in the history ----
  const onPhone = () => { const q = load({ width: 390 }); q.pic.focus(); q.tap(q.pic, "[data-user]"); q.clock.now += 500; return q; };
  p = onPhone(); p.back();
  check("Back closes the user menu, not the app", p.box.hidden && p.depth() === 0 && !p.left() && p.doc.activeElement === p.pic);
  p.back();
  check("... and the next Back leaves as before", p.left());
  const shutBy = (how) => { const q = onPhone(); const during = q.depth(); how(q); q.settle(); return [during, q.box.hidden, q.depth()].join(); };
  check("closed by a tap outside: no step stays", shutBy((q) => q.tap(q.body)) === "1,true,0");
  check("by Esc", shutBy((q) => q.key("Escape")) === "1,true,0");
  check("by the picture again", shutBy((q) => q.tap(q.pic, "[data-user]")) === "1,true,0");
  check("by a row that opens a page", shutBy((q) => q.tap(q.account, "#userMenu", "#userMenu button", "[data-account]")) === "1,true,0");
  check("by turning the phone", shutBy((q) => q.resize(1000)) === "1,true,0");
  p = onPhone(); p.tap(p.body); p.settle();
  check("our own step back is not news to other listeners of the history", p.others.length === 0, p.others);
  p = load(); p.S.openUserMenu(p.row);
  check("a computer gets no step", p.depth() === 0);
  p = onPhone();
  let bellShut = 0, bellOut = p.S.backCloses(() => { bellShut++; bellOut(); });
  p.tap(p.bell, "#userMenu", "#userMenu button"); p.settle();
  check("from the menu to the bell: one step for the bell", p.box.hidden && p.depth() === 1 && bellShut === 0, p.depth());
  p.back();
  check("... and Back closes the bell", bellShut === 1 && p.depth() === 0);
  p = load({ width: 390 }); bellOut = p.S.backCloses(() => {}); bellOut(); bellOut(); p.settle();
  check("a layer closed twice takes its step back once", p.depth() === 0 && !p.left());
  // Two layers, one over the other (the page finder over the More sheet).
  const both = () => { const q = load({ width: 390 }), log = [];
    const out = ["under", "over"].map((n) => { const shut = q.S.backCloses(() => { log.push(n); shut(); }); return shut; });
    return { q, log, out }; };
  let two = both(); two.q.back();
  check("Back closes the upper layer only", two.log.join() === "over" && two.q.depth() === 1, two.log);
  two.q.back();
  check("... the next one the lower", two.log.join() === "over,under" && two.q.depth() === 0);
  two = both(); two.out[1](); two.out[0](); two.q.settle();
  check("both closed in one go: both steps are gone", two.q.depth() === 0 && !two.q.left(), two.q.depth());
  two = both(); two.out[1](); two.q.S.backCloses(() => two.log.push("new")); two.q.settle(); two.q.back();
  check("one closed and another opened at once: Back closes the new one", two.log.join() === "new" && two.q.depth() === 1, [two.log, two.q.depth()]);
  const NOTI = read("dashboard/notifications.js");
  check("the bell's panel uses the same step", /JavisShell\.backCloses\(closePanel\)/.test(NOTI) && /if \(stepOut\) \{ stepOut\(\); stepOut = null; \}/.test(NOTI));
  check("... and the sheet too: one place writes to the history", (read("dashboard/app-shell.js").match(/pushState\(/g) || []).length === 1);

  // ---- nothing leaves room for the old bar ----
  check("on a computer the page starts at the top", /--head-h: 0px;/.test(CSS) && /--banner-h: 0px;/.test(CSS));
  check("the phone header's height is one variable", /\.phone-top \{[^}]*height: var\(--head-h\)/.test(CSS)
    && /padding-top: var\(--topbar-h\)/.test(CSS) && !/calc\(46px \+ env/.test(CSS));
  check("the phone header follows the screen while typing", /body\.kb-open \.phone-top \{ top: var\(--vv-top, 0px\); \}/.test(CSS));
  check("its buttons are 44px", /\.phone-top :is\(\.goto-phone, \.user-pic[^{]*\{[^}]*width: 44px; height: 44px;/.test(CSS));
  check("the version is the Updates tab's for the owner, the user menu's for an account that has no Settings",
    menu.includes('id="railVersion"') && /html:not\(\.is-member\) \.user-menu \.ver-meta \{ display: none; \}/.test(CSS)
    && /replaceWith\(_verMeta\)/.test(read("dashboard/console-settings.js")));
  check("a member has no AI warning", /\.is-member #aiBanner[^{]*\{ display: none !important; \}/.test(CSS));

  // ---- background work: no strip on any page, the count still reaches the voice and the orb ----
  const seen = { running: null, voice: null }, polls = [];
  const bg = { console, setTimeout: (f, ms) => { polls.push(ms); return 1; }, clearTimeout() {}, encodeURIComponent, Promise, JSON,
    addEventListener() {}, document: { hidden: false, readyState: "complete", addEventListener() {}, getElementById() { throw new Error("it draws"); } },
    JavisOrb: { setBackground: (n) => { seen.running = n; }, setVoiceJobs: (n) => { seen.voice = n; } },
    fetch: () => Promise.resolve({ json: () => Promise.resolve({ ok: true, running_count: 2, voice_count: 1, items: [] }) }) };
  bg.window = bg; vm.createContext(bg);
  let drew = "";
  try { vm.runInContext(read("dashboard/background-strip.js"), bg); await tick(); await tick(); } catch (err) { drew = String(err); }
  check("no page shows a background work strip: none is in the page, and the file draws nothing", !drew && !/bgStrip|bg-strip/.test(HTML), drew);
  check("the orb and the voice still know what runs", seen.running === 2 && seen.voice === 1, seen);
  check("it is asked every 6 seconds while something runs", polls.includes(6000), polls);

  // ---- new notices and upcoming appointments are notices that leave by themselves ----
  async function line({ member = false, inbox = [], next = [], hidden = false } = {}) {
    const on = {}, timers = [], toasts = [], opened = [], store = {};
    const doc = { hidden, readyState: "complete", hasFocus: () => true, querySelector: (q) => (layer.on && q.split(/\s*,\s*/).includes(layer.on) ? {} : null), addEventListener: (t, f) => (on["d:" + t] = on["d:" + t] || []).push(f) };
    const st = { up: false }, menu = { open: false }, bell = { open: false }, layer = { on: "" }, gone = [];
    const w = { console, Promise, JSON, Date: { now: () => 1_800_000_000_000 }, document: doc, setInterval() {}, clearTimeout() {},
      setTimeout: (f) => { timers.push(f); return timers.length; }, localStorage: { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; } },
      addEventListener: (t, f) => (on[t] = on[t] || []).push(f), t: say, JavisAccount: { member: () => member },
      fetch: () => Promise.resolve({ json: () => Promise.resolve({ ok: true, items: next }) }),
      JavisUiKit: { toast: (text, o) => { toasts.push(Object.assign({ text }, o)); st.up = true; }, toastOpen: () => st.up,
        endToast: (why) => { gone.push(why); st.up = false; toasts[toasts.length - 1].onEnd(why); } },
      JavisShell: { menuOpen: () => menu.open }, JavisInbox: { items: () => inbox, isOpen: () => bell.open, open: () => opened.push("bell"), openItem: (id) => opened.push(id),
        openTask: (id, brain) => opened.push("task:" + id + ":" + brain), lines: (x) => ({ title: x.title, sub: x.summary || "" }) } };
    w.window = w; vm.createContext(w);
    vm.runInContext(read("dashboard/status-line.js"), w);
    const run = async () => { await tick(); await tick(); for (const f of timers.splice(0)) f(); await tick(); };
    await run();
    return { w, toasts, opened, store, st, menu, bell, layer, gone, doc, run,
      async arrive(...items) { inbox = (inbox || []).concat(items); (on["javis:inbox"] || []).forEach((f) => f({ detail: { items: inbox } })); await run(); },
      async end(why) { const t = toasts[toasts.length - 1]; st.up = false; if (why === "action") t.action.run(); t.onEnd(why); await run(); },
      async back() { doc.hidden = false; (on["d:visibilitychange"] || []).forEach((f) => f()); await run(); } };
  }
  let s = await line();
  await s.arrive({ id: "a", title: "Báo cáo tuần", summary: "đã xong", ts: 5 });
  check("a new notice is a toast with a button that opens it", s.toasts.length === 1 && s.toasts[0].text === "Báo cáo tuần: đã xong"
    && !!s.toasts[0].action.label, s.toasts);
  await s.end("action");
  check("... and it opens that notice", s.opened.join() === "a", s.opened);
  s = await line();
  s.st.up = true;
  await s.arrive({ id: "a", title: "A", ts: 5 });
  check("it waits while another toast is up, so an Undo is never lost", s.toasts.length === 0);
  s.st.up = false; await s.run();
  check("... then shows", s.toasts.length === 1);
  s = await line();
  s.menu.open = true;
  await s.arrive({ id: "a", title: "A", ts: 5 });
  check("it waits while the user menu or the More sheet is open", s.toasts.length === 0);
  s.menu.open = false; await s.run();
  check("... and shows once that is closed", s.toasts.length === 1);
  s.menu.open = true; s.w.JavisStatusLine.sync();
  check("a menu that opens over a notice sends it back to its queue", s.gone.join() === "replaced" && !s.st.up);
  await s.run();
  check("... where it waits", s.toasts.length === 1);
  s.menu.open = false; await s.run();
  check("... and comes again", s.toasts.length === 2);
  await s.end("x"); s.st.up = true; s.w.JavisStatusLine.sync();
  check("a toast that is not a notice (an Undo) is left alone", s.gone.length === 1);
  for (const [what, layer] of [["the page finder", ".goto-scrim"], ["the brain list", ".bp-pop.open"]]) {
    s = await line(); s.layer.on = layer;
    await s.arrive({ id: "a", title: "A", ts: 5 });
    check("it waits under " + what, s.toasts.length === 0);
  }
  s = await line(); s.bell.open = true;
  s.w.JavisStatusLine.tell({ id: "q", text: "x", open() {}, still: () => true, shown() {} });
  await s.run();
  check("it waits while the notices panel is open", s.toasts.length === 0);
  s = await line({ inbox: [{ id: "a", title: "A", ts: 5 }] });
  s.bell.open = true; s.w.JavisStatusLine.sync(); await s.run(); s.bell.open = false; await s.run();
  check("the panel opening over a notice has shown it: it does not come again", s.gone.length === 1 && s.toasts.length === 1, [s.gone, s.toasts.length]);
  check("the sheet, the user menu, the finder and the brain list say when they open", ["app-shell.js", "go-to.js", "brain-picker.js"]
    .every((f) => /JavisStatusLine\.sync\(\)/.test(read("dashboard/" + f))));
  await s.end("time");
  s = await line({ inbox: [{ id: "a", title: "A", ts: 5 }], hidden: true });
  check("nothing shows while the person is away", s.toasts.length === 0);
  await s.back();
  check("the newest unseen notice shows once they are back", s.toasts.length === 1);
  s.doc.hidden = true; await s.end("time");
  check("one that ran out while they were away is not seen, and comes back with them", !s.store["javis.statusLine.seenTs"]);
  await s.back();
  check("... again", s.toasts.length === 2);
  await s.end("x");
  check("closed by hand, it is seen", s.store["javis.statusLine.seenTs"] === "5", s.store);
  const call = { id: "m_1", title: "Họp K9", time: "19:30", start_ts: 1_800_000_000 + 720, brain_ui: "b2" };
  s = await line({ next: [call], inbox: [{ id: "r", source: "mytask", dedup: "appt:m_1:2027-01-02", title: "15 phút nữa: Họp K9", ts: 9 }] });
  check("an appointment about to start is told once, not again by its own reminder", s.toasts.length === 1
    && s.toasts[0].text === "Họp K9: 19:30 · " + say("sl.left_min", { n: 12 }), s.toasts.map((x) => x.text));
  await s.end("action"); await s.back();
  check("... opens on the Tasks page, and is not repeated", s.opened.join() === "task:m_1:b2" && s.toasts.length === 1, [s.opened, s.toasts.length]);
  s = await line({ next: [call, { id: "m_2", title: "Họp K10", time: "19:35", start_ts: call.start_ts + 300, brain_ui: "b2" }] });
  await s.end("x");
  check("a second appointment in the same window is told too", s.toasts.length === 2 && /K10/.test(s.toasts[1].text), s.toasts.map((x) => x.text));
  s = await line({ inbox: null });
  await s.arrive({ id: "o1", title: "Old 1", ts: 1 }, { id: "o2", title: "Old 2", ts: 2 }, { id: "o3", title: "Old 3", ts: 3 });
  check("loaded before the inbox: what was already there is not news, only the newest shows", s.toasts.length === 1 && s.toasts[0].text === "Old 3",
    s.toasts.map((x) => x.text));
  s = await line();
  let waits = true, shown = 0;
  s.w.JavisStatusLine.tell({ id: "stall", text: "2 việc đang chờ", open: () => s.opened.push("tasks"), still: () => waits, shown: () => shown++ });
  await s.run();
  check("another file's news goes through the same queue", s.toasts.length === 1 && s.toasts[0].text === "2 việc đang chờ" && shown === 1);
  await s.end("action");
  check("... with its own place to open", s.opened.join() === "tasks");
  s = await line(); shown = 0; s.st.up = true;
  s.w.JavisStatusLine.tell({ id: "stall", text: "x", open() {}, still: () => waits, shown: () => shown++ });
  await s.run(); waits = false; s.st.up = false; await s.run();
  check("... and is dropped when it is no longer true by the time it could show", s.toasts.length === 0 && shown === 0);
  s = await line();
  s.w.JavisStatusLine.tell({ id: "stall", text: "x", open() {}, still: () => true, shown() {} });
  await s.arrive({ id: "a", title: "A", ts: 5 }, { id: "b", title: "B", ts: 6 }, { id: "c", title: "C", ts: 7 });
  check("a group never swallows it", s.toasts[0].text === "x");
  s = await line({ member: true, inbox: [{ id: "a", title: "A", ts: 5 }] });
  await s.arrive({ id: "b", title: "B", ts: 6 });
  check("a member's page has none, as before: the dot and the bell tell them", s.toasts.length === 0);

  // ---- where a toast sits: one place for every page ----
  const APP = read("dashboard/app-shell.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const TOAST = [...APP.matchAll(/\.uk-toast \{([^}]*)\}/g)].map((m) => m[1]);
  check("at the foot, above the bottom bar, the chat box or the keyboard, whichever is higher, at every width", TOAST.length === 2
    && /right: 24px; bottom: calc\(max\(var\(--bar-h, 0px\), var\(--toast-low, 0px\)\) \+ 12px\);/.test(TOAST[0]) && !/top:/.test(TOAST.join()), TOAST);
  check("a phone only makes it as wide as the screen", /left: 16px; right: 16px; width: auto; max-width: none;/.test(TOAST[1]) && !/bottom:/.test(TOAST[1]));

  // ---- words ----
  const keys = [...new Set((read("dashboard/app-shell.js") + menu + side + rail + phoneTop + read("dashboard/status-line.js")).match(/\b(?:um|sl)\.[a-z_]+/g))];
  check("every word is in both languages", keys.length > 5 && keys.every((k) => VI[k] && EN[k]), keys.filter((k) => !VI[k] || !EN[k]));

  if (failed) { console.log("\nFAIL " + failed); process.exit(1); }
  console.log("\nOK - test_shell_relocated: all pass");
})();
