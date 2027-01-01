/* The phone shell: a bottom bar with four sections and "More", and the More sheet that holds the rest (the old slide-in
   menu drawer is gone). Sections 4, 7, 9 and 10 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_phone_bar.js

   Runs the real app-shell.js with nav-map.js, rail-layout.js and ui-kit.js. Only the document, the history and the
   media query are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const NAV = require(path.join(ROOT, "dashboard/nav-map.js"));
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const HTML = read("dashboard/index.html"), CSS = read("dashboard/app-shell.css"), CCSS = read("dashboard/console.css");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const ids = (list) => list.map((x) => x.id).join();

// One page load of the shell on a phone (or a computer), with a history that answers popstate like a browser.
// `allInBar`: an account with four sections or fewer, whose rows are all hidden in the sheet.
function load({ phone = true, allInBar = false } = {}) {
  const docOn = {}, winOn = {}, mqOn = [], clock = { now: 1000 };
  const doc = { activeElement: null };
  const classes = new Set();
  const body = { classList: { toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); return on; },
    add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) } };
  const node = (name, kids = []) => {
    const el = { name, attrs: {}, inert: false, innerHTML: "", isConnected: true,
      setAttribute(k, v) { el.attrs[k] = String(v); }, removeAttribute(k) { delete el.attrs[k]; },
      contains: (x) => x === el || kids.indexOf(x) >= 0,
      // Like a browser: an element that is not drawn has no box and does not take the focus.
      hidden: false, getClientRects: () => (el.hidden ? [] : [{}]),
      focus() { if (!el.hidden) doc.activeElement = el; },
      querySelector: () => null, querySelectorAll: () => [] };
    return el;
  };
  const row = node("row"), moreBtn = node("moreBtn"), navToggle = node("navToggle");
  const langBox = node("langBox");
  row.hidden = allInBar;
  const rail = node("rail", [row, langBox]);
  const controls = [row, langBox];   // in page order
  rail.querySelector = (s) => (s.indexOf(":not(.in-bar)") >= 0 ? (allInBar ? null : row) : controls[0]);
  rail.querySelectorAll = () => controls;
  let layer = null;   // what is open above the sheet, as a selector it matches
  const hud = node("hud"), cview = node("cview"), input = node("chatInput");
  const byId = { moreBtn, navToggle, cview, sectionHead: node("sectionHead"), homeHead: node("homeHead") };
  const entries = [null];
  let at = 0;
  const pending = [];
  const fire = (state) => (winOn.popstate || []).forEach((f) => f({ state }));
  const history = {
    get state() { return entries[at]; },
    pushState(s) { entries.splice(at + 1); entries.push(s); at++; },
    back() { if (at) pending.push(() => { at--; fire(entries[at]); }); },
  };
  const mq = { matches: phone, addEventListener: (t, f) => mqOn.push(f) };
  Object.assign(doc, { body, documentElement: {},
    getElementById: (id) => byId[id] || null,
    querySelector: (s) => (s === ".rail" ? rail : s === ".hud" ? hud : s === "#cview" ? cview
      : layer && s.split(/\s*,\s*/).indexOf(layer) >= 0 ? {} : null),
    querySelectorAll: () => [],
    addEventListener: (t, f, capture) => { (docOn[t] = docOn[t] || []).push(f); if (capture === true) captured.push(t); } });
  const captured = [];
  const box = { console, setTimeout, JSON, Object, Array, String, Date: { now: () => clock.now }, document: doc, history,
    addEventListener: (t, f) => (winOn[t] = winOn[t] || []).push(f), matchMedia: () => mq,
    localStorage: { getItem: () => null, setItem() {} }, t: (k) => VI[k] || k, ic: () => "<svg></svg>",
    Alpine: { effect: (f) => f(), nextTick: (f) => f() } };
  box.window = box;
  vm.createContext(box);
  for (const f of ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"]) vm.runInContext(read("dashboard/" + f), box);
  const click = (...matches) => (docOn.click || []).forEach((f) =>
    f({ target: { closest: (q) => (matches.some((m) => q.split(/\s*,\s*/).indexOf(m) >= 0) ? { dataset: {} } : null) } }));
  return {
    box, S: box.JavisShell, doc, classes, rail, row, langBox, captured,
    above(sel) { layer = sel; }, moreBtn, navToggle, hud, cview, input, history, clock, click,
    open: () => classes.has("more-open"),
    key: (key) => (docOn.keydown || []).forEach((f) => f({ key })),
    back() { history.back(); this.settle(); },
    settle() { while (pending.length) pending.shift()(); },
    resize(wide) { mq.matches = !wide; mqOn.forEach((f) => f({ matches: mq.matches })); },
    tapMore() { moreBtn.focus(); click("#moreBtn"); },
    depth: () => at,
  };
}

// ---- which section goes where ----
const S = load().S;
const all = () => true;
const owner = NAV.build({ canOpen: all, hasToday: true });
const LONG = "Quản lý hội viên và học phí chi nhánh 12";
const plugin = { id: "ext:x", label: LONG, labelKey: "", icon: "users", group: "viec" };
const withPlugin = NAV.build({ canOpen: all, hasToday: true, plugins: [plugin] });
const member = NAV.build({ member: true, canOpen: (id) => id === "chat" || id === "account" });
const P = (list) => S.phoneItems(list);
check("owner bar", ids(P(owner).bar) === "today,chat,work,customers", ids(P(owner).bar));
check("the rest is in More", ids(P(owner).more) === "team,knowledge,settings", ids(P(owner).more));
check("without Today the bar starts with Chat", ids(P(NAV.build({ canOpen: all })).bar) === "chat,work,customers");
check("plugin section goes to More", P(withPlugin).more.some((s) => s.id === "ext:x") && !P(withPlugin).bar.some((s) => s.id === "ext:x"), ids(P(withPlugin).more));
check("four or fewer sections: no More", P(member).more.length === 0 && P(member).bar.length === 2, [ids(P(member).bar), ids(P(member).more)]);
const four = NAV.build({ member: true, canOpen: (id) => ["chat", "account", "workspace", "ext:x"].indexOf(id) >= 0, plugins: [plugin] });
check("... even when one of the four is a plugin", four.length === 4 && ids(P(four).bar) === ids(four), ids(four));
check("the list it was given is not touched", (P(member).bar.pop(), member.length) === 2);

// ---- the sheet ----
let p = load();
p.input.focus();
p.tapMore();
check("More opens the sheet", p.open() && p.moreBtn.attrs["aria-expanded"] === "true" && p.rail.attrs.role === "dialog");
check("focus moves into the sheet", p.doc.activeElement === p.row, p.doc.activeElement && p.doc.activeElement.name);
check("the page behind it cannot be reached", p.hud.inert === true && p.cview.inert === true);
check("opening adds one history step", p.depth() === 1 && p.history.state.jvm === 1);
p.clock.now += 80; p.click("#moreBtn"); p.click("#moreBackdrop");
check("the second click of one tap (80 ms later) does not close it", p.open());

const backWithSheetOpen = () => {
  const b = load();
  b.tapMore(); b.back();
  return (b.open() ? "sheet open" : "sheet closed") + ", " + (b.depth() === 0 ? "page kept" : "page left");
};
check("back closes the More sheet first", backWithSheetOpen() === "sheet closed, page kept", backWithSheetOpen());

p = load();
p.tapMore(); p.clock.now += 500; p.click("#moreBackdrop"); p.settle();
check("a tap outside closes it, takes its history step back and returns focus", !p.open() && p.depth() === 0
  && p.doc.activeElement === p.moreBtn && p.moreBtn.attrs["aria-expanded"] === "false" && !p.hud.inert && !p.cview.inert
  && !p.rail.attrs.role);
p.tapMore(); p.clock.now += 500; p.click("#moreBtn"); p.settle();
check("More again closes it", !p.open() && p.depth() === 0);
p.tapMore(); p.key("Escape"); p.settle();
check("Esc closes it at once", !p.open() && p.depth() === 0 && p.doc.activeElement === p.moreBtn);
p.tapMore(); p.click(".rail .rail-item"); p.settle();
check("choosing a section closes it", !p.open() && p.depth() === 0);
p.tapMore(); p.input.focus(); p.key("Escape"); p.settle();
check("closing does not steal focus from a box the new page focused", p.doc.activeElement === p.input);
p.tapMore(); p.resize(false);
check("a resize that stays a phone (rotation) keeps it open", p.open());
p.resize(true); p.settle();
check("a wide window closes it and leaves no lock behind", !p.open() && p.depth() === 0 && !p.hud.inert && !p.cview.inert);
p.tapMore();
check("on a computer there is no sheet to open", !p.open() && p.depth() === 0);
p = load();
p.tapMore(); p.S.closeMore(); p.tapMore(); p.settle();
check("reopening before the step back has landed leaves the sheet open", p.open());
p = load();
p.back();
check("back with no sheet does nothing here", !p.open());
p = load();
p.navToggle.focus(); p.click("#navToggle");
check("the header button opens the same sheet (accounts with no More)", p.open() && p.navToggle.attrs["aria-expanded"] === "true");
p.key("Escape"); p.settle();
check("... and focus returns to it", p.doc.activeElement === p.navToggle);

// ---- an account with four sections or fewer ----
p = load({ allInBar: true });
p.navToggle.focus(); p.click("#navToggle");
check("with every row in the bar, focus goes to the first control that is drawn", p.doc.activeElement === p.langBox,
  p.doc.activeElement && p.doc.activeElement.name);

// ---- Esc closes the top layer only ----
for (const sel of [".bp-pop.open", ".mp-overlay.open", ".modal-overlay.open", ".info-pop", ".sn-wrap", ".inud-wrap"]) {
  p = load();
  p.tapMore(); p.above(sel); p.key("Escape"); p.settle();
  const kept = p.open();
  p.above(null); p.key("Escape"); p.settle();
  check("Esc leaves the sheet under " + sel + ", and closes it next", kept && !p.open(), [kept, p.open()]);
}
check("Esc is read before a layer above closes itself", load().captured.indexOf("keydown") >= 0);

// ---- 44px targets on a phone, and nothing over the bar ----
const STAR = read("dashboard/star-nudge.css");
const phoneConsole = CCSS.slice(CCSS.indexOf("/* The menu is the \"More\" sheet"));
const tall = (sel) => {
  const rule = phoneConsole.split("}").find((r) => r.split("{")[0].split(",").some((s) => s.replace(/\/\*[\s\S]*?\*\//g, "").trim() === sel));
  return !!rule && /(min-)?height: 44px/.test(rule);
};
for (const sel of [".rail .rail-lang-sel", ".rail .rail-foot #themeToggle", ".rail .rail-foot #soundToggle",
  ".rail .rail-foot .rf-star", ".rail .rail-foot .rf-install", ".rail .rail-sys .bp-btn", ".rail .rail-foot .rf-author"]) {
  check(sel + " is at least 44px high in the sheet", tall(sel));
}
check("the star card stays above the bar", /\.sn-wrap \{\s*position: fixed; right: 20px; bottom: calc\(20px \+ var\(--bar-h, 0px\)\);/.test(STAR));
check("... and, lifted, gives the same room off its height, so its top stays on a sideways phone",
  /\.sn-the \{\s*position: relative; max-height: calc\(100vh - 40px - var\(--bar-h, 0px\)\);/.test(STAR));

// ---- the bar in the page ----
const phoneCss = CSS.slice(CSS.indexOf("/* ---- phone: bottom bar"));
const barHidden = ({ keyboard }) => (keyboard ? /body\.kb-open \.phone-bar \{ display: none; \}/.test(phoneCss)
  : !/\.phone-bar \{[^}]*display: flex/.test(phoneCss));
check("bar hides while the keyboard is open", barHidden({ keyboard: true }) === true);
check("bar shows on a phone otherwise", barHidden({ keyboard: false }) === false);
check("... and never on a computer", /\n\.phone-bar, \.more-backdrop \{ display: none; \}\n/.test(CSS) && /@media \(max-width: 860px\)/.test(phoneCss));
check("the room it takes is one variable, zero while typing", /:root \{ --bar-h: calc\(56px \+ env\(safe-area-inset-bottom, 0px\)\); \}/.test(phoneCss)
  && /body\.kb-open \{ --bar-h: 0px; \}/.test(phoneCss) && /padding-bottom: env\(safe-area-inset-bottom, 0px\)/.test(phoneCss));
check("the chat box and the page layer end above the bar", /padding-bottom: var\(--bar-h, 0px\);/.test(CCSS)
  && /height: calc\(var\(--app-h, 100dvh\) - var\(--topbar-h\) - var\(--bar-h, 0px\)\)/.test(CCSS));
check("a long label is cut with an ellipsis, never wider than its button", /\.bar-item \{[^}]*min-width: 0/.test(phoneCss)
  && /\.bar-lbl \{[^}]*overflow: hidden[^}]*text-overflow: ellipsis[^}]*white-space: nowrap/.test(phoneCss));
check("the sheet holds only what the bar does not", /\.rail-item\.in-bar[^{]*\{ display: none; \}/.test(CCSS)
  && /body\.more-open \.rail \{ display: flex; \}/.test(CCSS) && /body\.more-open \.more-backdrop \{ display: block; \}/.test(CCSS));
const bar = (HTML.match(/<nav class="phone-bar"[\s\S]*?<\/nav>/) || [""])[0];
check("the bar draws the store's sections and a More button", /x-for="s in \$store\.nav\.phone\.bar"/.test(bar)
  && /id="moreBtn"[^>]*aria-haspopup="dialog"[^>]*aria-expanded="false"/.test(bar) && /x-show="\$store\.nav\.phone\.more\.length"/.test(bar));
check("each bar button says when its section is unread, and shows the dot", (bar.match(/rail-dot/g) || []).length === 2
  && /\$store\.nav\.spoken\(s\)/.test(bar));
check("the sheet's rows know which of them the bar already has", (HTML.match(/'in-bar': \$store\.nav\.inBar\(s\)/g) || []).length === 2);
check("the words are in both languages", VI["nav.more"] === "Thêm" && EN["nav.more"] === "More" && /data-i18n="nav\.more"/.test(bar));

// ---- the drawer is gone ----
const drawer = /nav-open|navBackdrop|nav-backdrop/;
check("no drawer code is left", ["index.html", "console.css", "mobile-chat.js", "install-nudge.js", "app-shell.js"]
  .every((f) => !drawer.test(read("dashboard/" + f))), ["index.html", "console.css", "mobile-chat.js", "install-nudge.js"].filter((f) => drawer.test(read("dashboard/" + f))));

if (failed) { console.log("\nFAIL " + failed); process.exit(1); }
console.log("\nOK - test_phone_bar: all pass");
