/* "Go to page", opened with Ctrl K (dashboard/go-to.js, its key listener in app-shell.js).
   Sections 4 and 10 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_go_to.js

   Runs the real go-to.js, app-shell.js, nav-map.js, rail-layout.js and ui-kit.js with the real Vietnamese dictionary and
   the real alias file. Only the document and the script loader are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const fakeHistory = require("./_history.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const HTML = read("dashboard/index.html"), CSS = read("dashboard/app-shell.css");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const ids = (list) => list.map((p) => p.id);
const tick = () => new Promise((r) => setImmediate(r));

// One page load. `member`: the pages this account may open, or null for the owner. `lazyFails`: go-to.js does not arrive.
function load({ member = null, plugins = [], platform = "Win32", lazyFails = false, aliasesFail = false, phone = false } = {}) {
  const handlers = {}, captures = {}, winCaptures = {}, went = [], toasts = [], asked = [], fetched = [];
  const into = (map) => (n, f, capture) => { (map[n] = map[n] || []).push(f); };
  const doc = { hidden: false, querySelector: () => null, elementFromPoint: () => null,
    addEventListener(n, f, capture) { into(capture ? captures : handlers)(n, f); } };
  function element(name) {
    const kids = {}, on = {};
    const el = {
      name, innerHTML: "", textContent: "", value: "", hidden: false, isConnected: true, attrs: {}, children: [], on,
      className: "", dataset: {},
      classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
      setAttribute(k, v) { el.attrs[k] = String(v); }, removeAttribute(k) { delete el.attrs[k]; },
      addEventListener(n, f) { (on[n] = on[n] || []).push(f); },
      appendChild(c) { el.children.push(c); c.parent = el; c.isConnected = true; return c; },
      remove() { if (el.parent) el.parent.children = el.parent.children.filter((c) => c !== el); el.isConnected = false; },
      querySelector(sel) { return (kids[sel] = kids[sel] || element(sel)); }, querySelectorAll: () => [],
      contains: () => false, closest: () => null, scrollIntoView() {},
      focus() { doc.activeElement = el; },
      fire(n, e) { (on[n] || []).forEach((f) => f(e)); },
    };
    return el;
  }
  const els = {};
  Object.assign(doc, { body: element("body"), createElement: element, getElementById: (id) => (els[id] = els[id] || element(id)) });
  doc.activeElement = doc.body;

  const onPop = [], h = fakeHistory((state) => onPop.forEach((f) => f({ state, stopImmediatePropagation() {} })));
  const box = { console: Object.assign({}, console, { warn() {} }), setTimeout: h.setTimeout, clearTimeout, history: h.history,
    matchMedia: () => ({ matches: phone, addEventListener() {} }), Promise, JSON, Object, Array, String,
    document: doc, navigator: { platform }, localStorage: { getItem: () => null, setItem() {} }, innerWidth: 1000, innerHeight: 800,
    getComputedStyle: (el) => ({ position: el.position || "static" }),
    addEventListener(n, f, capture) { if (capture) into(winCaptures)(n, f); else if (n === "popstate") onPop.push(f); },
    removeEventListener(n, f) { winCaptures[n] = (winCaptures[n] || []).filter((x) => x !== f); } };
  box.window = box;
  box.t = (k) => VI[k] || k;
  box.ic = (n) => `<svg data-i="${n}"></svg>`;
  box.JavisAccount = { member: () => true, ready: new Promise(() => {}) };   // the number at Today: tests/js/test_attention_badge.js
  box.Alpine = { effect() {}, nextTick: (f) => f() };
  box.fetch = (url) => { fetched.push(url); return aliasesFail ? Promise.reject(new Error("offline"))
    : Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(read("dashboard/page-aliases.json"))) }); };
  vm.createContext(box);
  const run = (f) => vm.runInContext(read("dashboard/" + f), box, { filename: f });
  ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"].forEach(run);
  box.JavisUiKit.toast = (text) => toasts.push(text);
  box.JavisNapCham = { goi(group, fn) {
    asked.push(group);
    if (!lazyFails && !box.JavisGoTo) run("go-to.js");
    return Promise.resolve(fn());
  } };
  box.JavisShell.connect({ env: () => ({ member: !!member, plugins, locked: [], order: null,
    canOpen: (id) => !member || member.includes(id) || id.startsWith("ext:") }), nav: { active: "home", go: (id) => went.push(id) } });

  const overlay = () => doc.body.children.filter((c) => c.className === "goto-scrim")[0];
  // Window capture, document capture, the box itself, document: as a browser hands a key on.
  const press = (key, { target = doc.activeElement, ctrlKey = false, metaKey = false, shiftKey = false, altKey = false,
    repeat = false, isComposing = false, keyCode = 0 } = {}) => {
    const e = { key, ctrlKey, metaKey, shiftKey, altKey, repeat, isComposing, keyCode, target, prevented: false, stopped: false,
      now: false, preventDefault() { e.prevented = true; }, stopPropagation() { e.stopped = true; },
      stopImmediatePropagation() { e.stopped = true; e.now = true; } };
    const top = overlay();
    for (const stage of [winCaptures.keydown, captures.keydown, top && top.on.keydown, handlers.keydown]) {
      if (e.stopped) break;
      for (const f of (stage || []).slice()) { f(e); if (e.now) break; }
    }
    return e;
  };
  const click = (matches) => {
    const target = { closest: (sel) => (sel === matches ? target : null), dataset: {} };
    (handlers.click || []).forEach((f) => f({ target }));
  };
  // A control inside `area`, such as the chat box or the editor.
  const control = (area) => {
    const el = element("control");
    el.closest = (sel) => (area && sel.split(",").map((s) => s.trim()).includes(area) ? el : null);
    return el;
  };
  const typed = (q) => { const input = overlay().querySelector(".pal-in"); input.value = q; input.fire("input", { target: input }); };
  const rows = () => [...overlay().querySelector(".pal-list").innerHTML.matchAll(/data-id="([^"]+)"/g)].map((m) => m[1]);
  return { h, box, doc, element, winCaptures, overlay, press, click, control, typed, rows, went, toasts, asked, fetched, G: () => box.JavisGoTo };
}

(async () => {
  // ---- match(): what is typed -> pages ----
  let p = load();
  p.box.JavisNapCham.goi("goto", () => {});
  const G = p.G() || { match: () => [], pages: () => [] };
  const page = (id, label, section, aliases) => ({ id, label, section, aliases });
  const pages = [
    page("chat", "Trò chuyện", "", ["chat"]),
    page("workspace", "Cộng sự", "Đội AI", ["tro ly", "agent"]),
    page("skills", "Kỹ năng", "Đội AI", ["skill", "cong viec cu"]),
    page("tasks", "Công việc", "", ["nhiem vu", "kanban"]),
    page("mcp", "Ứng dụng", "Cài đặt", ["apps", "ket noi"]),
    page("models", "AI", "Cài đặt", ["model", "mo hinh"]),
  ];
  const memberPages = pages.filter((x) => ["chat", "workspace", "tasks"].includes(x.id));
  check("no accents needed", ids(G.match("ung dung", pages))[0] === "mcp");
  check("accents are fine too", ids(G.match("Ứng Dụng", pages))[0] === "mcp");
  check("old name works", ids(G.match("trợ lý", pages)).includes("workspace"));
  check("label match ranks above alias match", ids(G.match("công việc", pages))[0] === "tasks", ids(G.match("công việc", pages)));
  check("a section's name finds its pages", ids(G.match("đội ai", pages)).join() === "workspace,skills", ids(G.match("đội ai", pages)));
  check("pages the account cannot open are absent", !ids(G.match("models", memberPages)).includes("models"));
  check("an empty box lists every page in order", ids(G.match("  ", pages)).join() === ids(pages).join());
  check("nothing matches nothing", G.match("zzzz", pages).length === 0);

  // ---- the pages of this account ----
  const table = JSON.parse(read("dashboard/page-aliases.json"));
  const mine = G.pages(table);
  check("the owner can go to every page the dashboard has", ["chat", "tasks", "conversations", "workspace", "workspace:workflow",
    "teams", "skills", "plugins", "files", "home", "learn", "share", "settings", "models", "mcp", "channels", "packs", "account",
    "advanced", "webhooks", "logins", "terminal", "browser", "resources", "chatbots", "usage", "pet", "logs", "coding"]
    .every((id) => ids(mine).includes(id)), ids(mine));
  check("no page is listed twice", new Set(ids(mine)).size === mine.length);
  const first = (q) => ids(G.match(q, mine))[0];
  check("new names", first("cong viec") === "tasks" && first("doi ai") === "workspace" && first("nang cao") === "advanced"
    && first("hom nay") === "today" && first("tong quan") === "today" && first("trang chu") === "home", first("doi ai"));
  check("old names", first("nhiem vu") === "tasks" && first("cong cu") === "plugins" && first("cap nhat") === "logs", first("cap nhat"));
  check("spoken aliases", first("kanban") === "tasks" && first("telegram") === "channels" && first("no ron") === "home");
  check("workflow words go to the workflow tab", first("quy trinh") === "workspace:workflow" && first("workflow") === "workspace:workflow", first("workflow"));
  const m = load({ member: ["chat", "account", "tasks"], plugins: [] });
  m.box.JavisNapCham.goi("goto", () => {});
  const theirs = m.G() ? m.G().pages(table) : [];
  check("a member is told only the pages they may open", ids(theirs).sort().join() === "account,chat,tasks", ids(theirs));
  check("so no name of another page is in the list", !JSON.stringify(theirs).match(/Nơ-ron|Models|Kênh Admin|Terminal|Nâng cao/));

  // ---- Ctrl K ----
  p = load();
  const chatInput = p.control(null);
  chatInput.focus();
  const e = p.press("k", { ctrlKey: true });
  check("the code arrives on first use", p.asked.join() === "goto" && !!p.overlay());
  check("the browser keeps its hands off Ctrl K", e.prevented);
  check("the box takes the cursor", !!p.overlay() && p.doc.activeElement === p.overlay().querySelector(".pal-in"));
  check("it is a dialog", !!p.overlay() && /role="dialog"/.test(p.overlay().innerHTML) && /aria-modal="true"/.test(p.overlay().innerHTML));
  if (p.overlay()) p.press("Escape");
  check("Ctrl K in the chat box opens it, Esc returns focus there", !p.overlay() && p.doc.activeElement === chatInput);
  p.press("k", { ctrlKey: true });
  p.press("K", { ctrlKey: true });
  check("pressing it again shuts it", !p.overlay() && p.doc.activeElement === chatInput);
  check("holding the keys does not flicker", (p.press("k", { ctrlKey: true, repeat: true }), !p.overlay()));
  check("Ctrl Shift K is not ours", !p.press("k", { ctrlKey: true, shiftKey: true }).prevented && !p.overlay());
  check("a plain k is typing", !p.press("k").prevented && !p.overlay());
  for (const [name, area] of [["the editor", ".ne-body"], ["the terminal", ".term-host"], ["the remote browser", ".bw-frame"]]) {
    p = load();
    const inside = p.control(area);
    inside.focus();
    const key = p.press("k", { ctrlKey: true });
    check(name + " keeps Ctrl K", !key.prevented && !p.overlay() && p.asked.length === 0);
  }
  p = load({ platform: "MacIntel" });
  check("on a Mac Ctrl K stays with the text box", !p.press("k", { ctrlKey: true }).prevented && !p.overlay());
  p.press("k", { metaKey: true });
  check("on a Mac it is Cmd K", !!p.overlay());

  // ---- using it ----
  p = load();
  p.click("[data-goto]");
  check("the search button opens it", !!p.overlay());
  await tick(); await tick();
  check("the aliases come from the shared file", p.fetched.join() === "/static/page-aliases.json", p.fetched);
  if (p.overlay()) {
    p.typed("telegram");
    check("typing filters the list", p.rows()[0] === "channels", p.rows());
    p.typed("cong");
    const before = p.rows();
    p.press("ArrowDown"); p.press("ArrowDown"); p.press("ArrowUp");
    p.press("Enter");
    check("arrows choose and Enter goes there", p.went.join() === before[1] && !p.overlay(), [p.went, before]);
    p.click("[data-goto]");
    p.typed("zzzz");
    const note = p.overlay().querySelector(".pal-none");
    check("no match says so", note.textContent === VI["goto.none"]);
    check("the note is a live region that is never hidden, so it is announced",
      /<p class="pal-none" role="status"><\/p>/.test(p.overlay().innerHTML) && note.hidden === false);
    p.press("Enter");
    check("Enter on nothing stays", !!p.overlay() && p.went.length === 1);
    const row = { dataset: { id: "skills" } };
    p.overlay().fire("click", { target: { closest: (sel) => (sel === ".pal-row" ? row : null) } });
    check("a press on a row goes there", p.went[1] === "skills" && !p.overlay());
    p.click("[data-goto]");
    const scrim = p.overlay();
    scrim.fire("click", { target: scrim });
    check("a press outside shuts it", !p.overlay());
  }

  p = load({ aliasesFail: true });
  p.click("[data-goto]");
  await tick(); await tick();
  if (p.overlay()) p.typed("ung dung");
  check("without the alias file, names still work", !!p.overlay() && p.rows()[0] === "mcp");

  p = load({ lazyFails: true });
  p.press("k", { ctrlKey: true });
  check("code that does not arrive says so", p.toasts.join() === VI["goto.failed"], p.toasts);

  // ---- Esc with a file open: the box is on top, so it takes the key first ----
  const CON = read("dashboard/console.js"), FE = read("dashboard/file-editor.js"), KEYS = read("dashboard/key-box.js");
  const cut = (src, from, to) => {
    const a = src.indexOf(from), b = src.indexOf(to, a);
    if (a < 0 || b < 0) throw new Error("no longer holds " + from);
    return src.slice(a, b + to.length);
  };
  // The note editor's own listener, cut out of console.js: capture on document, as there.
  const withNoteEditor = (p) => {
    p.closed = [];
    p.box.closeNote = () => p.closed.push("note");
    vm.runInContext([cut(CON, "  function _neKeyHandler(e) {", "\n  }\n"), cut(CON, "  function _neOTextNgoai(el) {", "\n  }\n"),
      cut(CON, "  function _neBarKeepsEsc(el) {", "\n  }\n"), cut(CON, "  function _neTrongEditor(target) {", "\n  }\n"),
      'document.addEventListener("keydown", _neKeyHandler, true);'].join("\n"), p.box);
    p.doc.getElementById("noteEditor").hidden = false;
  };
  p = load();
  withNoteEditor(p);
  let chat = p.control(null);
  chat.focus();
  p.press("Escape");
  check("by itself the note editor closes the file on Esc", p.closed.join() === "note");
  p.closed.length = 0;
  p.press("k", { ctrlKey: true });
  p.press("Escape");
  check("with a file open, Esc shuts the box and leaves the file", !p.overlay() && p.closed.length === 0
    && p.doc.activeElement === chat, [!!p.overlay(), p.closed]);
  p.press("Escape");
  check("the next Esc is the file's again", p.closed.join() === "note");

  // The file editor's window (file-editor.js), opened while the box is up.
  p = load();
  p.closed = [];
  vm.runInContext("(function (isOpen, close) {\n" + cut(FE, '    document.addEventListener("keydown", function (e) {\n      if (!isOpen()) return;',
    "\n    }, true);") + "\n})", p.box)(() => true, () => p.closed.push("file"));
  p.press("k", { ctrlKey: true });
  p.press("Escape");
  check("file-editor.js: Esc shuts the box, not the file", !p.overlay() && p.closed.length === 0, p.closed);

  // The key box (key-box.js) listens on window; one that appears under the open box does not get the Esc.
  p = load();
  p.closed = [];
  p.press("k", { ctrlKey: true });
  p.box.close = () => p.closed.push("key box");
  vm.runInContext(cut(KEYS, "    function onKey(e) {", "\n    }\n") + '\nwindow.addEventListener("keydown", onKey, true);', p.box);
  p.press("Escape");
  check("key-box.js: Esc shuts the box only", !p.overlay() && p.closed.length === 0, p.closed);
  p.press("Escape");
  check("the box stops listening once shut", p.closed.join() === "key box" && p.winCaptures.keydown.length === 1);

  // ---- keys of an input method ----
  p = load();
  withNoteEditor(p);
  p.press("k", { ctrlKey: true });
  await tick(); await tick();
  p.press("Escape", { isComposing: true });
  check("Esc that cancels typing leaves box and file alone", !!p.overlay() && p.closed.length === 0);
  p.press("Enter", { keyCode: 229 });
  p.press("ArrowDown", { isComposing: true });
  p.press("Enter", { isComposing: true });
  check("Enter and arrows of an input method are not ours", !!p.overlay() && p.went.length === 0);
  p.press("Enter");
  check("and the choice has not moved", p.went.join() === "today", p.went);   // the first page of the list

  // ---- a press on the box keeps the cursor in it ----
  p = load();
  p.press("k", { ctrlKey: true });
  const down = (target) => { const e = { target, prevented: false, preventDefault() { e.prevented = true; } }; p.overlay().fire("mousedown", e); return e; };
  check("a press on an icon, the list or the note does not take the cursor away", down(p.element("icon")).prevented);
  check("a press in the text box is left alone", !down(p.overlay().querySelector(".pal-in")).prevented);

  // ---- after a choice ----
  p = load();
  chat = p.control(null);
  let focused = 0;
  chat.focus = () => { focused++; p.doc.activeElement = chat; };
  chat.focus();
  p.press("k", { ctrlKey: true });
  focused = 0;
  p.press("ArrowDown"); p.press("Enter");
  check("choosing a page does not send the cursor back to the old page", p.went.length === 1 && focused === 0, focused);

  // ---- a phone's Back ----
  const phoneOpen = () => { const q = load({ phone: true }); q.press("k", { ctrlKey: true }); return q; };
  p = phoneOpen();
  check("on a phone the box adds one history step", !!p.overlay() && p.h.depth() === 1, p.h.depth());
  p.h.back();
  check("Back closes it and stays in the app", !p.overlay() && p.h.depth() === 0 && !p.h.left() && p.went.length === 0);
  const shut = (how) => { const q = phoneOpen(); how(q); q.h.settle(); return [!q.overlay(), q.h.depth(), q.h.left()].join(); };
  check("Esc leaves no step behind", shut((q) => q.press("Escape")) === "true,0,false");
  check("nor a tap outside", shut((q) => { const o = q.overlay(); o.fire("click", { target: o }); }) === "true,0,false");
  check("nor choosing a page", shut((q) => q.press("Enter")) === "true,0,false");
  p = load({ phone: true });
  let under = true;
  const underOut = p.box.JavisShell.backCloses(() => { under = false; underOut(); });
  p.press("k", { ctrlKey: true }); p.h.back();
  check("over the More sheet Back closes the box alone", !p.overlay() && under && p.h.depth() === 1, [under, p.h.depth()]);
  p.h.back();
  check("... then the sheet", !under && p.h.depth() === 0);

  // ---- a member's answer arrives while the box is open ----
  const allowed = ["chat", "account"];
  p = load({ member: allowed });
  p.press("k", { ctrlKey: true });
  check("before the answer: the two pages", p.rows().join() === "chat,account", p.rows());
  p.typed("c");
  allowed.push("tasks");
  if (p.G().refresh) p.G().refresh();
  check("after it the open box lists the new page, with what was typed", p.rows().includes("tasks")
    && p.overlay().querySelector(".pal-in").value === "c", p.rows());
  check("console.js tells the open box", /function _railTick\(\)[^\n]*JavisGoTo\.refresh\(\)/.test(CON));

  // ---- a layer that holds the screen: Ctrl K does nothing ----
  // What the browser finds at a point, and the boxes around it.
  const node = (position, rect, parentElement, modal) => ({ position, parentElement: parentElement || null,
    getBoundingClientRect: () => rect, getAttribute: (k) => (k === "aria-modal" && modal !== undefined ? String(modal) : null) });
  const full = { left: 0, top: 0, right: 1000, bottom: 800 };
  const pressAt = (hit) => {
    const q = load();
    q.doc.elementFromPoint = hit;
    q.press("k", { ctrlKey: true });
    return q;
  };
  const wizard = node("fixed", full);
  check("a full-screen layer (setup, new password, long paste): nothing opens",
    !pressAt(() => node("static", { left: 300, top: 200, right: 700, bottom: 600 }, wizard)).overlay());
  const scrim = node("fixed", full);
  const sheet = node("fixed", { left: 0, top: 400, right: 1000, bottom: 800 });
  check("a dimmed screen beside its sheet holds it too", !pressAt((x, y) => (y < 400 ? scrim : sheet)).overlay());
  // Display scaling: the window's size is rounded, the layer's is not.
  const rounded = node("fixed", { left: 0.4, top: 0.4, right: 999.2, bottom: 799.2 });
  check("a full-screen layer that is under 1px short still holds the screen", !pressAt(() => rounded).overlay());
  check("one that is 2px short does not", !!pressAt(() => node("fixed", { left: 0, top: 0, right: 998, bottom: 800 })).overlay());
  check("a page that fills the screen but is not fixed holds nothing", !!pressAt(() => node("static", full)).overlay());
  check("nor does a side column or a small floating box", !!pressAt(() => node("fixed", { left: 0, top: 0, right: 240, bottom: 800 })).overlay());
  // The panel of the Self-improvement page: its dim is a shadow, which no point of the screen belongs to.
  const middle = (modal) => pressAt((x, y) => (x > 100 && x < 900 && y > 24 && y < 776 ? node("static", {}, node("fixed", { left: 100, top: 24, right: 900, bottom: 776 }, null, modal)) : null));
  check("a modal panel in the middle that does not reach the edges holds it too", !middle(true).overlay());
  check("one that says it is not modal does not", !!middle(false).overlay());
  p = load();
  p.doc.querySelector = (sel) => (sel === "dialog[open]" ? {} : null);
  p.press("k", { ctrlKey: true });
  check("a <dialog> on screen: nothing opens", !p.overlay());

  check("the More sheet counts the box as a layer above it", /ABOVE_SHEET = "[^"]*\.goto-scrim/.test(read("dashboard/app-shell.js")));

  // ---- markup, style, words ----
  const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
  check("go-to.js loads on first use only", /^\/static\/go-to\.js\?v=/.test((lazy.goto || [])[0]) && !/<script[^>]+go-to\.js/.test(HTML));
  check("the menu and the phone header each have the search button", (HTML.match(/data-goto\b/g) || []).length === 2);
  const cacheKey = (f) => +(HTML.match(new RegExp('/static/' + f.replace(/\./g, "\\.") + "\\?v=(\\d+)")) || [])[1];
  check("changed files have new cache keys", cacheKey("code-term.js") > 3 && cacheKey("profile-picture.js") > 1);
  const src = fs.existsSync(path.join(ROOT, "dashboard/go-to.js")) ? read("dashboard/go-to.js") : "";
  const keys = [...new Set([...(src + read("dashboard/app-shell.js") + HTML).matchAll(/"(goto\.[a-z_]+)"/g)].map((x) => x[1]))];
  check("every word is in both dictionaries", keys.length >= 5 && keys.every((k) => VI[k] && EN[k]), keys);
  check("no long dash", ![src, ...keys.map((k) => VI[k] + EN[k])].some((s) => /[\u2013\u2014]/.test(s)));
  const own = CSS.slice(CSS.indexOf("/* ---- go to page"));
  check("the box is styled", own.includes(".pal"));

  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
