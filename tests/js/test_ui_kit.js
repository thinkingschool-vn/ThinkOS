// Shared dashboard components (dashboard/ui-kit.js): escaped HTML, aria state, and the toast that leaves by itself.
//   node tests/js/test_ui_kit.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { viTri } = require("./_thu_tu_nap.js");
const ROOT = path.join(__dirname, "..", "..");
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const K = require("../../dashboard/ui-kit.js");
let fails = 0;
function check(name, cond, them) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them ? "  [" + String(them).slice(0, 300) + "]" : ""));
  if (!cond) fails++;
}

const h = K.tabs([{ id: "files", label: "Tệp <b>" }, { id: "learn", label: "Tự học", dot: true }], "files", "data-tab");
check("selected tab", /role="tab"[^>]*aria-selected="true"[^>]*data-tab="files"|data-tab="files"[^>]*aria-selected="true"/.test(h), h);
check("one selected", (h.match(/aria-selected="true"/g) || []).length === 1, h);
check("escaped", h.includes("Tệp &lt;b&gt;") && !h.includes("<b>"), h);
check("the dot has its words", /<span class="uk-dot" role="img" aria-label="Có tin chưa đọc"><\/span>/.test(h), h);
check("tab list and dot", h.includes('role="tablist"') && (h.match(/uk-dot/g) || []).length === 1, h);
check("locked tab is marked", K.tabs([{ id: "a", label: "A", locked: true }], "", "data-tab").includes("uk-lock"));
check("ids are escaped", K.tabs([{ id: 'a"><i>', label: "A" }], "", "data-tab").includes('data-tab="a&quot;&gt;&lt;i&gt;"'));

const s = K.segment([{ id: "day", label: "Day" }, { id: "week", label: "<Week>" }], "week", "data-mode");
check("segment: a group with one pressed button", s.includes('role="group"') && (s.match(/aria-pressed="true"/g) || []).length === 1 &&
  /aria-pressed="true" data-mode="week"/.test(s) && s.includes("&lt;Week&gt;"), s);

const c = K.chip({ id: "need", label: "Need <you>", count: 0, on: true }, "data-chip");
check("chip: pressed, count 0 shown, escaped", c.includes('aria-pressed="true"') && c.includes('data-chip="need"') &&
  c.includes("<b>0</b>") && c.includes("Need &lt;you&gt;"), c);
check("chip without a count", !K.chip({ id: "all", label: "All", on: false }, "data-chip").includes("<b>"));

const e = K.empty({ text: "Nothing <yet>", button: { label: "Add & go", attr: 'data-add="1"' } });
check("empty: text and button", e.includes("uk-none") && e.includes("Nothing &lt;yet&gt;") && e.includes('data-add="1"') &&
  e.includes("Add &amp; go") && e.includes("uk-btn"), e);
check("empty without a button", !K.empty({ text: "x" }).includes("<button"));

check("error has retry", K.error({ text: "x", retryAttr: 'data-retry="a"' }).includes('data-retry="a"'));
check("error is announced", K.error({ text: "x", retryAttr: "" }).includes('role="alert"'));
check("error: retry label from the dictionary, text escaped", K.error({ text: "<x>", retryAttr: "data-r" }).includes(vi["common.retry"]) &&
  K.error({ text: "<x>", retryAttr: "data-r" }).includes("&lt;x&gt;"));

const sk = K.skeleton(3);
check("skeleton: one bar per row, busy and named", (sk.match(/class="uk-skel-row"/g) || []).length === 3 &&
  sk.includes('aria-busy="true"') && sk.includes('aria-label="' + vi["common.loading"] + '"'), sk);
check("undo word in both languages", vi["common.undo"] && en["common.undo"]);

let toastTall = 60;
// Toast, in a window with the smallest DOM it needs and a clock the test turns by hand.
function el(tag) {
  const node = { tag, get offsetHeight() { return toastTall; }, contains(x) { return x === node || node.kids.includes(x); }, vars: {}, style: { setProperty(k, v) { node.vars[k] = v; } }, kids: [], parent: null, attrs: {}, listeners: {}, className: "", textContent: "", innerHTML: "", type: "",
    setAttribute(k, v) { node.attrs[k] = String(v); }, addEventListener(k, f) { node.listeners[k] = f; },
    appendChild(c) { c.parent = node; node.kids.push(c); return c; },
    remove() { if (node.parent) node.parent.kids = node.parent.kids.filter((x) => x !== node); node.parent = null; } };
  return node;
}
const body = el("body");
body.appendChild(el("div")).setAttribute("role", "status");   // index.html #toastHost
const timers = new Map();
let seq = 0;
const ctx = { window: { t: (k) => "T:" + k, addEventListener() {}, removeEventListener() {} }, document: { body, createElement: el, getElementById: (id) => (id === "toastHost" ? body.kids[0] : null), querySelectorAll: () => [], elementsFromPoint: () => [] },
  setTimeout: (f, ms) => { timers.set(++seq, { f, ms }); return seq; }, clearTimeout: (id) => timers.delete(id) };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, "dashboard", "ui-kit.js"), "utf8"), ctx);
const W = ctx.window.JavisUiKit;
const toasts = () => body.kids.flatMap((host) => host.kids);
const buttons = () => toasts()[0].kids.filter((k) => k.tag === "button");

let undone = 0;
W.toast("Done <b>", { undo: () => undone++ });
check("toast: one, announced, text kept as text", toasts().length === 1 && body.kids[0].attrs.role === "status" &&
  toasts()[0].kids[0].textContent === "Done <b>" && toasts()[0].kids[0].innerHTML === "");
check("toast: undo and close, words from t()", buttons().length === 2 && buttons()[0].textContent === "T:common.undo" &&
  buttons()[1].attrs["aria-label"] === "T:common.close");
check("toast: leaves after 6 seconds", timers.size === 1 && [...timers.values()][0].ms === 6000);
buttons()[0].listeners.click();
check("undo runs once and closes the toast", undone === 1 && toasts().length === 0 && timers.size === 0);
W.toast("first");
W.toast("second");
check("a new toast replaces the old one and its timer", body.kids.length === 1 && toasts().length === 1 && timers.size === 1 &&
  toasts()[0].kids[0].textContent === "second" && buttons().length === 1);
[...timers.values()][0].f();
check("the timer removes it", toasts().length === 0);
const why = [];
let ran = 0;
W.toast("News", { action: { label: "Open", run: () => ran++ }, onEnd: (w) => why.push(w) });
check("toast: an action of its own", buttons()[0].textContent === "Open" && W.toastOpen());
toasts()[0].listeners.pointerenter();
check("toast: stays while the pointer is on it", timers.size === 0);
toasts()[0].listeners.focusin(); toasts()[0].listeners.pointerleave();
check("toast: and while the keyboard is in it, also once the pointer has left", timers.size === 0);
toasts()[0].listeners.pointerenter(); toasts()[0].listeners.focusout();
check("toast: and while the pointer is on it, also once the keyboard has left", timers.size === 0);
toasts()[0].listeners.pointerleave();
check("toast: counts again once neither holds it", timers.size === 1);
// A touch screen sends pointerenter and pointerleave with each tap; a mouseenter it makes up has no mouseleave.
toasts()[0].listeners.pointerenter(); toasts()[0].listeners.pointerleave();
check("toast: a tap on its words does not hold it for good", timers.size === 1 && !("mouseenter" in toasts()[0].listeners));
buttons()[0].listeners.click();
check("toast: the action runs once and says why the toast left", ran === 1 && why.join() === "action" && !W.toastOpen() && timers.size === 0);
W.toast("a", { onEnd: (w) => why.push(w) }); W.toast("b", { onEnd: (w) => why.push(w) }); buttons()[0].listeners.click();
W.toast("c", { onEnd: (w) => why.push(w) }); [...timers.values()][0].f();
check("toast: replaced, closed and timed out are told apart", why.join() === "action,replaced,x,time", why.join());

W.toast("d", { onEnd: (w) => why.push(w) }); W.endToast("replaced");
check("toast: another file can end it", why.pop() === "replaced" && !W.toastOpen());

// The chat box: a toast at the foot of the screen stands above it, not on it. `boxes`: top and bottom of each one, and
// whether another page lies over it. `tall`: the toast's own height.
let chatBoxes = [];
const shape = (top, bottom) => ({ top, bottom, left: 10, width: 370, height: bottom - top });
const view = (boxes, vv, tall = 60) => {
  ctx.window.innerHeight = 844; toastTall = tall;
  ctx.window.visualViewport = vv && Object.assign(eyes, vv);
  chatBoxes = boxes.map(([top, bottom, under]) => { const node = { under, top, bottom, contains: (x) => x === node, getBoundingClientRect: () => shape(top, bottom) }; return node; });
};
ctx.document.querySelectorAll = () => chatBoxes;
// The toast itself is the first thing at every point: on screen it may lie over the box it has to clear.
ctx.document.elementsFromPoint = (x, y) => [toasts()[0]].filter(Boolean).concat(chatBoxes.filter((n) => !n.under && y > n.top && y < n.bottom));
const listeners = (o) => { const on = {}; o.addEventListener = (k, f) => { (on[k] = on[k] || []).push(f); };
  o.removeEventListener = (k, f) => { on[k] = (on[k] || []).filter((x) => x !== f); }; return on; };
const eyes = {}, eyesOn = listeners(eyes), winOn = listeners(ctx.window);
const settled = () => [...timers].filter(([, t]) => t.ms < 1000).forEach(([id, t]) => { timers.delete(id); t.f(); });
const lowNow = () => body.kids[0].vars["--toast-low"];
const low = (boxes, vv, tall) => { view(boxes, vv, tall); W.toast("x"); const at = lowNow(); W.endToast(); return at; };
check("no chat box: nothing to stand on", low([]) === "0px");
check("a chat box at the foot: above it", low([[650, 770]]) === "194px", low([[650, 770]]));
check("one in the middle of an empty chat: nothing to avoid", low([[352, 444]]) === "0px");
check("... unless the toast is so tall that it would reach it", low([[352, 650]], null, 60) === "0px" && low([[352, 650]], null, 150) === "492px", [low([[352, 650]], null, 60), low([[352, 650]], null, 150)]);
check("one that is not drawn does not count", low([[0, 0]]) === "0px");
check("one that lies under the page on screen (the graph page's own) does not count", low([[650, 770, true]]) === "0px", low([[650, 770, true]]));
check("keyboard up: above the box over the keyboard", low([[380, 480]], { offsetTop: 0, height: 490 }) === "464px", low([[380, 480]], { offsetTop: 0, height: 490 }));
check("keyboard up with no chat box: above the keyboard", low([], { offsetTop: 0, height: 490 }) === "354px");
view([[650, 770]], { offsetTop: 0, height: 844 }); W.toast("x");
view([[380, 480]], { offsetTop: 0, height: 490 }); (eyesOn.resize || []).forEach((f) => f());
check("the chat box moves only after the same event: not measured at once", lowNow() === "194px", lowNow());
settled();
check("the keyboard opens under a toast: it moves up", lowNow() === "464px", lowNow());
W.endToast();
check("... and nobody listens once it has gone", (eyesOn.resize || []).length === 0);
view([], { offsetTop: 0, height: 844 }); W.toast("x"); eyesOn.resize.forEach((f) => f()); W.endToast(); settled();
check("... a measure still to come finds no toast and does nothing", !W.toastOpen());
view([[650, 770]]); W.toast("x"); view([]); (winOn.resize || []).forEach((f) => f()); settled();
check("the window changes under a toast, in a browser without the visual viewport", lowNow() === "0px", lowNow());
W.endToast();
check("the boxes it looks for are the chat boxes of the chat, the teams and the customers", ["hudVoice", "tm-composer", "ib-cin"].every((n) =>
  fs.readFileSync(path.join(ROOT, "dashboard", "ui-kit.js"), "utf8").includes(n)));
check("tabs of any kind are brought into view, the sub-tabs of Settings too",
  /JavisUiKit\.revealTab\(el\)/.test(fs.readFileSync(path.join(ROOT, "dashboard", "console-settings.js"), "utf8"))
  && /\[role="tab"\]\[aria-selected="true"\]/.test(fs.readFileSync(path.join(ROOT, "dashboard", "ui-kit.js"), "utf8")));

// The open tab is scrolled into view inside its own strip, never the page.
const strip = { scrollLeft: 100, getBoundingClientRect: () => ({ left: 0, right: 300 }) };
const at = (left, right) => ({ querySelector: () => ({ parentElement: strip, getBoundingClientRect: () => ({ left, right }) }) });
W.revealTab(at(350, 420));
check("reveal: tab past the right edge", strip.scrollLeft === 220, strip.scrollLeft);
W.revealTab(at(-40, 30));
check("reveal: tab past the left edge", strip.scrollLeft === 180, strip.scrollLeft);
W.revealTab(at(10, 90));
check("reveal: visible tab stays put", strip.scrollLeft === 180, strip.scrollLeft);
W.revealTab({ querySelector: () => null });
check("reveal: no tabs, no error", true);

// A live region made and filled in one step may not be read out: it is in the page from the start, empty.
const page = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
check("the toast's live region is in the page before any toast", /<div id="toastHost" role="status"><\/div>/.test(page)
  && body.kids.length === 1 && page.indexOf('id="toastHost"') < page.indexOf("/static/ui-kit.js"));

const css = viTri("ui-kit.css"), js = viTri("ui-kit.js");
check("index.html loads the kit css after style.css", css > viTri("style.css"));
check("index.html loads the kit js after icons.js", js > viTri("icons.js") && js < 1e9);

// Phones: every control of the kit is at least 44px tall. The height that counts is the last one the stylesheet gives it,
// desktop rules first, then the 860px block on top.
const sheet = fs.readFileSync(path.join(ROOT, "dashboard", "ui-kit.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const phoneAt = sheet.indexOf("@media (max-width: 860px)");
const phoneBlock = sheet.slice(phoneAt, sheet.indexOf("\n}", phoneAt)).replace(/^@media[^{]*\{/, "");
const desktop = sheet.replace(/@[a-z-]+[^{]*\{(?:[^{}]*\{[^{}]*\})*\s*\}/g, "");
function tall(selector) {
  let px = 0;
  for (const m of (desktop + phoneBlock).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (!m[1].split(/,(?![^(]*\))/).map((x) => x.trim()).includes(selector)) continue;
    const h = /(?:^|[;\s])(?:min-)?height\s*:\s*(\d+)px/.exec(m[2]);
    if (h) px = +h[1];
  }
  return px;
}
// A disabled button does not answer the pointer, and the rule that says so adds no weight (:where), so variants still win.
const hovers = [...desktop.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => m[1].split(",")).map((x) => x.trim()).filter((x) => /^\.uk-(btn|chip|row)[^ ]*:hover$/.test(x));
check("every hover of a button, chip or row leaves a disabled one alone", hovers.length >= 7 && hovers.every((x) => x.includes(":where(:not(:disabled)):hover")), hovers);

for (const control of [".uk-tab", ".uk-seg-btn", ".uk-chip", ".uk-btn", ".uk-field", ".uk-row", ".uk-toast button"]) {
  check("phone target at least 44px: " + control, tall(control) >= 44, tall(control) + "px");
}
// A class the builders put on a button must be in the list above (a variant rides on its base class).
const drawn = [...fs.readFileSync(path.join(ROOT, "dashboard", "ui-kit.js"), "utf8").matchAll(/button\("(uk-[a-z-]+)"/g)].map((m) => m[1]);
check("every button the kit draws is covered", drawn.length > 0 && drawn.every((c) => tall("." + c) >= 44), drawn);

process.exit(fails ? 1 : 0);
