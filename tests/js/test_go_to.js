/* "Go to page", opened with Ctrl K (dashboard/go-to.js, its key listener in app-shell.js).
   Sections 4 and 10 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_go_to.js

   Runs the real go-to.js, app-shell.js, nav-map.js, rail-layout.js and ui-kit.js with the real Vietnamese dictionary and
   the real alias file. Only the document and the script loader are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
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
function load({ member = null, plugins = [], platform = "Win32", lazyFails = false, aliasesFail = false } = {}) {
  const handlers = {}, went = [], toasts = [], asked = [], fetched = [];
  const doc = { hidden: false, addEventListener(n, f) { (handlers[n] = handlers[n] || []).push(f); }, querySelector: () => null };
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

  const box = { console: Object.assign({}, console, { warn() {} }), setTimeout, clearTimeout, Promise, JSON, Object, Array, String,
    document: doc, navigator: { platform }, localStorage: { getItem: () => null, setItem() {} }, addEventListener() {} };
  box.window = box;
  box.t = (k) => VI[k] || k;
  box.ic = (n) => `<svg data-i="${n}"></svg>`;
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
  const press = (key, { target = doc.activeElement, ctrlKey = false, metaKey = false, shiftKey = false, altKey = false,
    repeat = false } = {}) => {
    const e = { key, ctrlKey, metaKey, shiftKey, altKey, repeat, target, prevented: false, stopped: false,
      preventDefault() { e.prevented = true; }, stopPropagation() { e.stopped = true; } };
    const top = overlay();
    if (top) top.fire("keydown", e);
    if (!e.stopped) (handlers.keydown || []).forEach((f) => f(e));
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
  return { box, doc, overlay, press, click, control, typed, rows, went, toasts, asked, fetched, G: () => box.JavisGoTo };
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
  check("new names", first("cong viec") === "tasks" && first("doi ai") === "workspace" && first("nang cao") === "advanced", first("doi ai"));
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
    check("no match says so", p.overlay().querySelector(".pal-none").hidden === false
      && p.overlay().querySelector(".pal-none").textContent === VI["goto.none"]);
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

  // ---- markup, style, words ----
  const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
  check("go-to.js loads on first use only", /^\/static\/go-to\.js\?v=/.test((lazy.goto || [])[0]) && !/<script[^>]+go-to\.js/.test(HTML));
  check("the menu and the phone header each have the search button", (HTML.match(/data-goto\b/g) || []).length === 2);
  const src = fs.existsSync(path.join(ROOT, "dashboard/go-to.js")) ? read("dashboard/go-to.js") : "";
  const keys = [...new Set([...(src + read("dashboard/app-shell.js") + HTML).matchAll(/"(goto\.[a-z_]+)"/g)].map((x) => x[1]))];
  check("every word is in both dictionaries", keys.length >= 5 && keys.every((k) => VI[k] && EN[k]), keys);
  check("no long dash", ![src, ...keys.map((k) => VI[k] + EN[k])].some((s) => /[\u2013\u2014]/.test(s)));
  const own = CSS.slice(CSS.indexOf("/* ---- go to page"));
  check("the box is styled", own.includes(".pal"));

  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
