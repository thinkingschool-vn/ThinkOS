/* The keyboard and the names of a row of page tabs (JavisUiKit.tabs, drawn by the section header in app-shell.js).

       node tests/js/test_tabs_keyboard.js

   The pattern of role="tab" with manual activation: Tab stops once in the row, the arrows, Home and End move the focus,
   Enter or Space opens. The arrows do not open a page, because leaving one may ask about unsaved changes.
   Runs the real ui-kit.js, app-shell.js, nav-map.js and rail-layout.js in a small document (_dom.js). */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const VI = JSON.parse(read("dashboard/i18n/vi.json"));

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}

function load({ active, unread = {}, t = (k) => VI[k] || k, plugins = [], locked = [] }) {
  const doc = makeDocument(), effects = [], went = [];
  doc.body.innerHTML = '<button id="before"></button><main id="hudCenter"></main><header class="sec-head" id="homeHead"></header>' +
    '<header class="sec-head" id="sectionHead"></header><div id="cviewBody"></div><select id="graphSource"></select><button id="after"></button><button id="me" data-user><span class="user-av"></span></button>';
  const box = { console, Promise, JSON, Object, Array, String, setTimeout() {}, clearTimeout() {}, document: doc, navigator: { platform: "Win32" },
    localStorage: { getItem: () => null, setItem() {} }, addEventListener() {}, t, ic: (n) => `<svg data-i="${n}"></svg>`,
    JavisAccount: { member: () => true, ready: new Promise(() => {}) }, Alpine: { effect: (f) => { effects.push(f); f(); }, nextTick: (f) => f() } };
  box.window = box;
  vm.createContext(box);
  ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"].forEach((f) => vm.runInContext(read("dashboard/" + f), box, { filename: f }));
  const S = box.JavisShell, env = () => ({ member: false, canOpen: () => true, plugins, locked, order: null });
  const nav = { active, unread, kindUnread: null, i18nTick: 0, get sections() { return S.sections().map((s) => Object.assign({ label: S.word(s) }, s)); }, get lit() { return S.lit(nav.active, "agent", nav.sections); },
    go(id) { went.push(id); nav.active = id; effects.forEach((f) => f()); } };
  S.connect({ env, nav });
  const tabs = () => doc.querySelectorAll('.sec-head [role="tab"]'), at = () => doc.activeElement.dataset.tab || doc.activeElement.id;
  const stops = () => tabs().filter((x) => x.getAttribute("tabindex") === "0").map((x) => x.dataset.tab);
  return { doc, nav, S, went, tabs, at, stops, draw: () => effects.forEach((f) => f()), by: (id) => doc.getElementById(id),
    press: (key, more) => doc.activeElement.fire("keydown", Object.assign({ key }, more)) };
}

let p = load({ active: "workspace" });
const ids = p.tabs().map((x) => x.dataset.tab);
check("the section has tabs to walk through", ids.length >= 3, ids);
check("one tab stop, the open tab", p.stops().join() === "workspace", p.stops());
p.tabs()[0].focus();
const e = p.press("ArrowRight");
check("right arrow: the next tab has the focus, the page does not move", p.at() === ids[1] && e.prevented && !p.went.length, [p.at(), p.went]);
check("... and is the one tab stop, so Tab leaves the row", p.stops().join() === ids[1], p.stops());
p.press("ArrowLeft"); p.press("ArrowLeft");
check("left arrow goes round to the last tab", p.at() === ids[ids.length - 1], p.at());
p.press("ArrowRight");
check("right arrow goes round to the first", p.at() === ids[0], p.at());
p.press("End");
check("End: the last tab", p.at() === ids[ids.length - 1], p.at());
p.press("Home");
check("Home: the first tab", p.at() === ids[0], p.at());
check("a shortcut with Alt or Ctrl is left to the browser", !p.press("ArrowRight", { altKey: true }).prevented && !p.press("End", { ctrlKey: true }).prevented && p.at() === ids[0], p.at());
check("another key does nothing", !p.press("x").prevented && p.at() === ids[0]);

// The row is drawn again under the focus (an unread mark came).
p.press("ArrowRight");
p.nav.unread = { [ids[2]]: true }; p.draw();
check("drawn again: the focus and the tab stop stay on the same tab", p.at() === ids[1] && p.stops().join() === ids[1], [p.at(), p.stops()]);
p.by("after").focus();
check("the focus leaves: the tab stop is the open tab again", p.stops().join() === "workspace", p.stops());

// Opening one.
p.tabs()[0].focus(); p.press("ArrowRight"); p.doc.activeElement.click();
check("pressed: its page opens, the focus stays on it", p.went.length === 1 && p.at() === ids[1] && p.stops().join() === ids[1]
  && p.doc.activeElement.getAttribute("aria-selected") === "true", [p.went, p.at(), p.stops()]);

// The tab and its page name each other.
let open = p.doc.activeElement, body = p.by("cviewBody");
check("the open tab controls the page area, which is named after it", open.getAttribute("aria-controls") === "cviewBody" && body.getAttribute("role") === "tabpanel"
  && open.id && body.getAttribute("aria-labelledby") === open.id, [open.outerHTML, body.outerHTML]);
check("the other tabs, whose pages are not there, control nothing", p.tabs().filter((x) => x.hasAttribute("aria-controls")).length === 1);
check("the row has the section's name", p.doc.querySelector('[role="tablist"]').getAttribute("aria-label") === p.doc.querySelector("h1").textContent);
p.nav.go("today");
check("a page without tabs is no tabpanel", !body.hasAttribute("role") && !body.hasAttribute("aria-labelledby"), body.outerHTML);
p.nav.go("home");
open = p.doc.querySelector('[role="tab"][aria-selected="true"]');
check("the graph page: its own area is the panel", open.getAttribute("aria-controls") === "hudCenter" && p.by("hudCenter").getAttribute("aria-labelledby") === open.id && !body.hasAttribute("role"));
p.nav.go("files");
check("... and no longer once another page is open", !p.by("hudCenter").hasAttribute("role") && body.getAttribute("role") === "tabpanel");

// What is said of a tab: its words, then the mark's.
p = load({ active: "workspace", unread: { skills: true } });
const words = (el) => el.childNodes.map((c) => c.text !== undefined ? c.text : c.getAttribute("aria-label") || c.textContent).join("");
const skills = p.tabs().filter((x) => x.dataset.tab === "skills")[0];
check("an unread tab says so, apart from its name", words(skills) === VI["nav.tab.skills"] + " " + VI["nav.unread"] || words(skills).endsWith(" " + VI["nav.unread"]), words(skills));
check("... and has no name of its own that would hide it", !skills.hasAttribute("aria-label"));

// The focused tab is gone with the next drawing (a plugin was turned off).
let gone = [{ id: "ext:x", slug: "x", path: "/ext/x/", label: "Members", labelKey: "", icon: "users", group: "nang_luc", strings: {} }];
p = load({ active: "workspace", plugins: gone });
p.tabs().filter((x) => x.dataset.tab === "ext:x")[0].focus();
gone.length = 0; p.draw();
check("the focused tab is gone: the focus goes to the open one", p.at() === "workspace" && p.stops().join() === "workspace", p.at());

// The person's button before the words come.
p = load({ active: "workspace", t: () => "" });
p.S.setUnread(2);
check("no words yet: the person's button is not called a comma", p.by("me").getAttribute("aria-label") === "", p.by("me").getAttribute("aria-label"));

// A plugin's tab and a locked one are tabs like the rest.
const PLUGIN = { id: "ext:x", slug: "x", path: "/ext/x/", label: "Members", labelKey: "", icon: "users", group: "nang_luc", strings: {} };
p = load({ active: "workspace", plugins: [PLUGIN] });
const ext = p.tabs().filter((x) => x.dataset.tab === "ext:x")[0];
if (ext) {
  p.tabs()[0].focus();
  for (let i = 0; i < p.tabs().length && p.at() !== "ext:x"; i++) p.press("ArrowRight");
  check("a plugin's tab is reached and opened the same way", p.at() === "ext:x" && (p.doc.activeElement.click(), p.nav.active) === "ext:x" && p.at() === "ext:x", [p.at(), p.nav.active]);
}
check("the plugin's tab is in the row", !!ext, p.tabs().map((x) => x.dataset.tab));

p = load({ active: "settings", locked: [{ id: "lock:staff", slot: "staff", group: "he_thong", after: "account", icon: "users" }] });
const lock = p.tabs().filter((x) => x.dataset.tab === "lock:staff")[0];
p.tabs()[0].focus(); p.press("ArrowRight");
check("a locked tab too, and it says that it is locked", p.at() === "lock:staff" && words(lock).endsWith(" " + VI["common.locked"]), [p.at(), lock && words(lock)]);

// Another file's own row (the Members plugin has its own keys) is left alone.
p.by("after").innerHTML = "";
p.doc.body.appendChild(p.doc.createElement("div")).innerHTML = '<div class="uk-tabs" role="tablist"><button role="tab" id="own1"></button><button role="tab" id="own2" tabindex="-1"></button></div>';
p.by("own1").focus();
check("a row that handles its own keys is left alone", !p.press("ArrowRight").prevented && p.at() === "own1" && p.by("own2").getAttribute("tabindex") === "-1");

console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
process.exit(failed ? 1 : 0);
