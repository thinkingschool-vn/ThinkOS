/* The dashboard's shell: the seven-section menu and the header with tabs above each page (dashboard/app-shell.js).
   Sections 3 and 4 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_app_shell.js

   Runs the real app-shell.js, nav-map.js, rail-layout.js and ui-kit.js with the real nav store, navigateTo and JavisNav
   cut out of console.js. Only the page drawing and the document are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const CON = read("dashboard/console.js"), HTML = read("dashboard/index.html"), CSS = read("dashboard/app-shell.css");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
function cut(from, to) {
  const a = CON.indexOf(from), b = CON.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error("console.js no longer holds " + from);
  return CON.slice(a, b + to.length);
}

// One page load. `member`: the pages this account may open, or null for the owner.
function load({ member = null, plugins = [], locked = [], order = null, saved = {}, active = "home" } = {}) {
  const store = new Map(Object.entries(saved)), els = {}, handlers = {}, drawn = [], effects = [];
  const el = (id) => (els[id] = els[id] || { id, innerHTML: "", contains: () => false, querySelector: () => null, querySelectorAll: () => [], setAttribute() {}, removeAttribute() {},
    classList: { toggle() {}, add() {}, remove() {} }, addEventListener() {} });
  const box = { console, setTimeout, clearTimeout, Promise, JSON, Object, Array, String,
    localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) },
    addEventListener(n, f) { (handlers[n] = handlers[n] || []).push(f); },
    document: { activeElement: null, hidden: false, body: el("body"), getElementById: el, querySelector: () => null, querySelectorAll: () => [],
      addEventListener(n, f) { (handlers[n] = handlers[n] || []).push(f); } } };
  box.window = box;
  box.t = (k) => VI[k] || k;
  box.JavisAccount = { member: () => true, ready: new Promise(() => {}) };   // the number at Today: tests/js/test_attention_badge.js
  box.ic = (n) => `<svg data-i="${n}"></svg>`;
  const stores = {};
  box.Alpine = { store: (n, v) => (v === undefined ? stores[n] : (stores[n] = v)), effect: (f) => { effects.push(f); f(); }, nextTick: (f) => f() };
  vm.createContext(box);
  for (const f of ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"]) vm.runInContext(read("dashboard/" + f), box, { filename: f });
  Object.assign(box, { __env: () => ({ member: !!member, canOpen: (id) => !member || member.includes(id) || id.startsWith("ext:"), plugins, locked, order }), __drawn: drawn });
  vm.runInContext(`
    const VIEW_META = { home: {} }, COLLAPSE_ICON = "", OWNER_ONLY_PAGE = "owner-only", MEMBER_VIEWS = {}, _goiNhom = () => {};
    const isMember = () => __env().member, pageOpen = (id) => __env().canOpen(id), body = () => null, loadMemberPages = () => {};
    const saveViewport = () => {}, trackNavigation = () => {}, refreshModelUi = () => {}, parkQuickSet = () => {}, recomputeGraph = () => {};
    const shellEnv = __env, renderPage = (id) => { __drawn.push(id); }, _navStore = () => Alpine.store("nav");
    let _pageLeave = null, _pagePrev = "", _refusedPage = "", _tabHoiThoaiCho = "";
    const rememberPage = () => {};   // tests/js/test_start_page.js
    ${cut("const TRANG_GOP = {", "};")}
    ${cut("  function navigateTo(id) {", "\n  }\n")}
    ${cut('    Alpine.store("nav", {', "\n    });")}
    ${cut("    window.JavisNav = {", "\n    };").replace(/VIEW_ICON/g, "({})").replace(/_chatSlots/g, "[]").replace(/TRANG_GIU_CHAT/g, "[]")}
    ${cut("    JavisShell.connect({", "});")}
  `, box);
  const nav = stores.nav, S = box.JavisShell;
  const settle = () => effects.forEach((f) => f());
  const on = (n, e) => (handlers[n] || []).forEach((f) => f(e));
  const click = (sel, data) => on("click", { target: { closest: (q) => (q.includes(sel) ? { dataset: data, closest: () => ({}) } : null) }, preventDefault() {} });
  const lit = () => nav.section + "/" + nav.tab;
  const go = (id) => { nav.go(id); settle(); return lit(); };
  if (active !== "home") go(active);
  return { box, nav, S, store, els, drawn, settle, on, click, lit, go, head: () => (nav.active === "home" ? el("homeHead") : el("sectionHead")).innerHTML };
}
const ids = (list) => list.map((x) => x.id).join();
const PLUGIN = (group, more) => ({ id: "ext:x", slug: "x", path: "/ext/x/", label: "Members", labelKey: "", icon: "users", group, strings: {}, ...more });

// ---- links, menu, last tab ----
let p = load();
check("the menu has seven sections, Today first", ids(p.nav.sections) === "today,chat,work,customers,team,knowledge,settings", ids(p.nav.sections));
check("deep link lights section and tab", p.go("learn") === "knowledge/learn", p.lit());
check("menu click opens the last tab used", (p.go("share"), p.go("chat"), p.S.openSection("knowledge"), p.nav.active) === "share", p.nav.active);
check("the last tab is kept per section in this browser", p.store.get("javis_section_tab.knowledge") === "share");
check("a section never opened starts on its first tab", (p.S.openSection("team"), p.nav.active) === "workspace");
check("Today opens its page and has no row of tabs", p.S.openSection("today") && p.nav.active === "today" && p.head() === "");
p.go("workspace");
check("an unknown section opens nothing", p.S.openSection("nope") === false && p.nav.active === "workspace");
p = load({ saved: { "javis_section_tab.knowledge": "gone" }, active: "chat" });
check("a saved tab that can no longer open falls back", (p.S.openSection("knowledge"), p.nav.active) === "files", p.nav.active);
p = load({ saved: { "javis_section_tab.knowledge": "files" } });
check("starting on the graph does not replace the tab used last", p.nav.active === "home" && p.store.get("javis_section_tab.knowledge") === "files");
for (const [id, want] of [["home", "knowledge/home"], ["tasks", "work/tasks"], ["kanban", "work/tasks"], ["chatbots", "customers/conversations"],
  ["usage", "settings/settings"], ["pet", "settings/settings"], ["logs", "settings/settings"], ["coding", "chat/chat"], ["models", "settings/models"],
  ["webhooks", "settings/advanced"], ["terminal", "settings/advanced"]]) {
  check("opening " + id + " lights " + want, load({ active: "chat" }).go(id) === want);
}

p = load({ saved: { "javis_section_tab.team": "skills" } });
p.go("workspace");
check("the page restored at start-up becomes its section's last tab, like any page that comes on screen", p.store.get("javis_section_tab.team") === "workspace");

// ---- voice groups ----
p = load({ active: "chat" });
check("voice group opens a section", p.box.JavisNav.openGroup("nang_luc") === true && p.nav.section === "team", p.lit());
for (const [g, s] of [["viec", "work"], ["bo_nao", "knowledge"], ["ket_noi", "settings"], ["he_thong", "settings"]]) {
  check("voice group " + g + " opens " + s, p.box.JavisNav.openGroup(g) === true && p.nav.section === s, p.lit());
}
check("an unknown voice group is refused", p.box.JavisNav.openGroup("gone") === false && p.box.JavisNav.openGroup("constructor") === false);
check("the five group ids are still listed", p.box.JavisNav.groupIds().join() === "viec,bo_nao,nang_luc,ket_noi,he_thong");

// ---- workflow mode of the partners page ----
p = load({ active: "chat" });
p.S.openTab("workspace:workflow"); p.settle();
check("workflow tab opens workspace in workflow mode", p.nav.active + "|" + p.store.get("javis_ws_loai") === "workspace|workflow" && p.lit() === "team/workspace:workflow", p.lit());
p.S.openTab("workspace"); p.settle();
check("with the page's code still on its way the other tab is remembered and lit", p.store.get("javis_ws_loai") === "agent" && p.lit() === "team/workspace", p.lit());
p = load({ active: "files", saved: { javis_ws_loai: "agent" } });
p.box.JavisLeaveGuard = { ok: () => false };
p.S.openTab("workspace:workflow"); p.settle();
check("leaving was refused: the partners page keeps its mode for the next visit", p.nav.active === "files" && p.store.get("javis_ws_loai") === "agent"
  && p.nav.kind === "agent", [p.nav.active, p.store.get("javis_ws_loai"), p.nav.kind]);
p.box.JavisLeaveGuard = null;
p.S.openTab("workspace"); p.settle();
const modes = [];
p.box.JavisWorkspace = { openTab: (k) => modes.push(k) };
p.S.openTab("workspace:workflow"); p.settle();
check("on the page itself the tab switches the page's own mode", modes.join() === "workflow" && p.lit() === "team/workspace:workflow", modes);
p.on("javis:workspace-tabs", { detail: { kind: "agent", unread: { agent: false, workflow: true } } }); p.settle();
check("a partner opened from elsewhere moves the lit tab", p.lit() === "team/workspace", p.lit());

// ---- unread dots ----
const dots = (pg) => [].concat(...pg.nav.sections.map((s) => [pg.nav.sectionUnread(s) ? "section:" + s.id : ""].concat(
  s.tabs.map((x) => (pg.nav.tabUnread(x.id) ? "tab:" + x.id : ""))))).filter(Boolean).join();
check("while the partners page is open each of its tabs has its own dot", dots(p) === "section:team,tab:workspace:workflow", dots(p));
p = load({ active: "chat" });
p.nav.unread = { workspace: true }; p.settle();
check("unread dot on section and tab", dots(p) === "section:team,tab:workspace", dots(p));
p.go("skills");
check("the tab's dot is drawn in the header", /data-tab="workspace">[^<]*<span class="uk-dot"/.test(p.head()) && (p.head().match(/uk-dot/g) || []).length === 1, p.head());
check("the unread words are part of the tab's name", /data-tab="workspace">[^<]*<span class="uk-dot" role="img" aria-label="[^"]+">/.test(p.head())
  && p.head().includes('aria-label="' + VI["nav.unread"] + '"'));
check("... and of the menu button's name", p.nav.spoken(p.nav.sections.find((s) => s.id === "team")) === VI["nav.section.team"] + ", " + VI["nav.unread"]
  && p.nav.spoken(p.nav.sections.find((s) => s.id === "work")) === VI["nav.section.work"]);
p.nav.unread = { chat: true };
check("unread chats mark the chat section", dots(p) === "section:chat,tab:chat", dots(p));

// ---- the header ----
const heading = (id, opts) => { const g = load(Object.assign({ active: "files" }, opts)); g.go(id); return (g.head().match(/<h1[^>]*>([^<]*)<\/h1>/) || [])[1] || ""; };
check("chat and today have no heading", !heading("chat") && !heading("today") && !heading("coding"));
check("each other section names itself once", heading("files") === VI["nav.section.knowledge"] && heading("plugins") === VI["nav.section.team"]
  && heading("tasks") === VI["nav.section.work"]);
p = load({ active: "files" });
const tabRow = (id) => { p.go(id); return (p.head().match(/data-tab="[^"]+"/g) || []).length; };
check("a one-tab section draws no tab row", tabRow("tasks") === 0 && tabRow("conversations") === 0);
check("the other sections draw one tab per page", tabRow("files") === 4 && tabRow("teams") === 5 && tabRow("models") === 7);
p.go("files");
check("the lit tab is the selected one", /aria-selected="true" data-tab="files"/.test(p.head()) && (p.head().match(/aria-selected="true"/g) || []).length === 1);
const atFiles = p.drawn.length;
p.go("home");
check("on the graph the header moves above it and no page is drawn over it", /<h1/.test(p.els.homeHead.innerHTML) && p.els.sectionHead.innerHTML === ""
  && p.nav.active === "home" && p.drawn.length === atFiles);
p.go("files");
check("... and back", p.els.homeHead.innerHTML === "" && /<h1/.test(p.els.sectionHead.innerHTML));
p.click("[data-tab]", { tab: "learn" }); p.settle();
check("a tap on a tab opens its page", p.nav.active === "learn");
p.go("terminal");
check("an advanced page keeps a way back to the list and says which page it is", /data-tab="advanced"/.test(p.head())
  && /data-back/.test(p.head()) && p.head().includes(VI["page.terminal.label"]), p.head());
p.click("[data-back]", { back: "" }); p.settle();
check("... which opens the list", p.nav.active === "advanced" && p.lit() === "settings/advanced");

// ---- main button ----
p = load({ active: "tasks" });
let pressed = 0;
p.S.setAction("tasks", p.S.mainButton("plus", "Thêm <việc>"), () => pressed++);
check("a page's main button sits in the header", /class="sec-act"><button[^>]*class="uk-btn uk-btn-pri"/.test(p.head()) && p.head().includes("Thêm &lt;việc&gt;"), p.head());
p.click(".sec-act", {});
check("pressing it runs the page's own code", pressed === 1);
p.go("files");
check("it leaves with its page", !/sec-act/.test(p.head()));
p.go("tasks");
check("... and waits for the page to set it again", !/sec-act/.test(p.head()));
p.S.setAction("plugins", "<button>x</button>");
check("a page that is not on screen cannot put its button there", !/sec-act/.test(p.head()));

// ---- advanced list ----
const list = { innerHTML: "", addEventListener() {} };
p.S.renderAdvanced(list);
check("the advanced list names its five pages, each with its one sentence", ["webhooks", "logins", "terminal", "browser", "resources"].every((id) =>
  list.innerHTML.includes(`data-adv="${id}"`) && list.innerHTML.includes(VI[`page.${id}.label`].replace(/&/g, "&amp;")) && list.innerHTML.includes(VI[`page.${id}.sub`])), list.innerHTML);
p.click("[data-adv]", { adv: "logins" }); p.settle();
check("a row opens its page", p.nav.active === "logins");

// ---- members ----
p = load({ member: ["chat", "account"], active: "chat" });
check("a member with two pages has two sections", ids(p.nav.sections) === "chat,settings", ids(p.nav.sections));
check("one page left in a section: it opens straight, with no tab row", (p.S.openSection("settings"), p.settle(), p.nav.active) === "account" && !/data-tab/.test(p.head()));
p.nav.go("today"); p.settle();
check("a member has no Today page, by link or voice either", p.nav.active === "owner-only" && p.drawn.pop() === "owner-only", p.nav.active);
p.nav.go("account"); p.settle();
check("a voice group the member has nothing in is refused", p.box.JavisNav.openGroup("viec") === false && p.nav.active === "account");
p.go("terminal");
check("a page only the owner can open lights nothing", p.nav.active === "owner-only" && p.lit() === "/" && p.head() === "", p.lit());
p = load({ member: ["chat", "account", "workspace", "tasks"], order: ["tasks", "workspace", "ext:x", "account"], plugins: [PLUGIN("nang_luc")], active: "chat" });
check("a member's saved order and plugin", ids(p.nav.sections.find((s) => s.id === "team").tabs) === "workspace,workspace:workflow,ext:x");

p.go("workspace");
const redrawn = [];
p.box.JavisMemberAgents = { openTab: (k) => redrawn.push(k) };
p.S.openTab("workspace:workflow"); p.settle();
check("a member's partners page follows the two tabs as well", redrawn.join() === "workflow" && p.lit() === "team/workspace:workflow", p.lit());

// ---- plugins and locked items ----
p = load({ plugins: [PLUGIN("viec")], locked: [{ id: "lock:staff", slot: "staff", group: "he_thong", after: "account", icon: "users" }], active: "files" });
check("a plugin of Work stands alone under Customers, with its own words", ids(p.nav.sections) === "today,chat,work,customers,ext:x,team,knowledge,settings"
  && p.nav.sections[4].label === "Members", ids(p.nav.sections));
check("its page lights it", p.go("ext:x") === "ext:x/ext:x" && /<h1[^>]*>Members<\/h1>/.test(p.head()));
p.go("models");
check("a locked tab carries its lock", /data-tab="lock:staff">[^<]*<span class="uk-lock"/.test(p.head()), p.head());
p = load({ plugins: [PLUGIN("bo_nao", { label: "<img src=x>" })], active: "files" });
check("a plugin's words are escaped", !p.head().includes("<img src=x>") && p.head().includes("&lt;img src=x&gt;"));
p = load({ plugins: [PLUGIN("bo_nao", { labelKey: "plugin.x.gone" })], active: "files" });
check("a plugin word with no translation falls back to its label", p.head().includes("Members") && !p.head().includes("plugin.x.gone"));

// The Staff page (system/plugins/thinkos-business) tells people where to find it: the words have to follow the menu.
const STAFF = read("system/plugins/thinkos-business/plugin.yaml");
p = load({ plugins: [PLUGIN("he_thong", { id: "ext:thinkos-business", after: "settings", unlocks: "staff", label: "Nhân viên" })], active: "models" });
const settingsTabs = p.nav.sections.find((s) => s.id === "settings").tabs.map((x) => x.id);
check("the Staff page is a tab of Settings, right after General", settingsTabs.indexOf("ext:thinkos-business") === settingsTabs.indexOf("settings") + 1, settingsTabs);
check("its description sends people there, in both languages", STAFF.includes("mở tab Nhân viên trong " + VI["nav.section.settings"] + ", ngay sau tab " + VI["settings.tab.general"])
  && STAFF.includes("open the Staff tab in " + EN["nav.section.settings"] + ", right after " + EN["settings.tab.general"]) && !/menu Hệ thống|System menu/.test(STAFF));

// ---- markup, style, words ----
check("index.html has one header place on pages and one above the graph", (HTML.match(/id="sectionHead"/g) || []).length === 1 && (HTML.match(/id="homeHead"/g) || []).length === 1);
check("both menu rows and the phone bar use the spoken name", (HTML.match(/:aria-label="\(\$store\.nav\.i18nTick, \$store\.nav\.spoken\(s\)\)"/g) || []).length === 3);
check("app-shell.js runs after what it draws with and before console.js", ["nav-map.js", "ui-kit.js", "icons.js"].every((f) =>
  HTML.indexOf("/static/" + f + "?v=") < HTML.indexOf("/static/app-shell.js?v=")) && HTML.indexOf("/static/app-shell.js?v=") < HTML.indexOf("/static/console.js?v=")
  && HTML.indexOf("/static/app-shell.js?v=") > 0);
check("the menu is 232px wide on a computer", /--rail-w: 232px;/.test(CSS + read("dashboard/console.css")));
const sizes = [...CSS.matchAll(/font-size:\s*([\d.]+)px/g)].map((m) => +m[1]);
check("its text uses the scale only", sizes.length > 0 && sizes.every((s) => [13, 14, 16, 20, 28, 36].includes(s)), sizes);
check("its corners are 4px, 8px or round", [...CSS.matchAll(/border-radius:\s*([^;}]+)/g)].every((m) => /^(4px|8px|50%)$/.test(m[1].trim())));
check("its colours come from variables", !/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i.test(CSS.replace(/\/\*[\s\S]*?\*\//g, "")));
const SRC = read("dashboard/app-shell.js");
const keys = [...SRC.matchAll(/"((?:nav|shell|page|rail)\.[a-z_.]+[a-z])"/g)].map((m) => m[1]);
check("every word is in both dictionaries", keys.every((k) => VI[k] && EN[k]), keys.filter((k) => !VI[k] || !EN[k]));

console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
process.exit(failed ? 1 : 0);
