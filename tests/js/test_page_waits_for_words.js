/* A page is drawn once its words are there (dashboard/console.js renderPage, dashboard/i18n/index.js hasWords).

       node tests/js/test_page_waits_for_words.js

   Since a reload stays on its page, that page is drawn while the dictionary is still on its way. Drawn at once, Settings,
   Files and most others showed the keys ("settings.tab.general") until the next change of page. Runs the real i18n module
   and the real renderPage; the page drawing, the server and the clock are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
const CON = read("console.js"), VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));
let failed = 0;
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok ? "" : "  -> " + JSON.stringify(more))); if (!ok) failed++; };
const cut = (from, to) => { const a = CON.indexOf(from), b = CON.indexOf(to, a); if (a < 0 || b < 0) throw new Error("console.js no longer holds " + from); return CON.slice(a, b + to.length); };
const settle = async () => { for (let i = 0; i < 15; i++) await new Promise((r) => setImmediate(r)); };

function open({ lang = "vi" } = {}) {
  const on = {}, drawn = [], asked = []; let clock = 0, timers = [], broken = false, groups = [];
  const el = { innerHTML: "", cloneNode: () => el, parentNode: { replaceChild() {} }, removeAttribute() {} };
  const box = { console, Promise, JSON, Object, String, Array, Math, RegExp, encodeURIComponent, navigator: { languages: [lang] }, location: { reload() {} },
    localStorage: { getItem: () => lang, setItem() {} }, sessionStorage: { getItem: () => null, setItem() {} },
    Date: { now: () => clock }, setTimeout: (f, ms) => { timers.push({ f, at: clock + (ms || 0) }); return timers.length; }, clearTimeout() {},
    CustomEvent: class { constructor(type) { this.type = type; } }, addEventListener(n, f) { (on[n] = on[n] || []).push(f); }, dispatchEvent(e) { (on[e.type] || []).forEach((f) => f(e)); },
    document: { cookie: "", documentElement: { setAttribute() {} }, getElementById: (id) => (id === "chatInput" ? { value: "typed" } : null), querySelectorAll: () => [] },
    fetch: (url) => new Promise((res) => asked.push(() => res(broken ? { ok: false } : { ok: true, json: async () => (url.includes("vi.json") ? VI : EN) }))) };
  box.window = box;
  const nav = { active: "chat", i18nTick: 0 };
  box.Alpine = { store: () => nav };
  box.JavisNapCham = { cho: () => new Promise((r) => groups.push(r)) };
  vm.createContext(box);
  vm.runInContext(read("i18n/index.js"), box);
  Object.assign(box, { __el: el, __draw: (id) => { drawn.push(id + ":" + box.t("settings.tab.general")); el.innerHTML = "page"; } });
  vm.runInContext(`
    const esc = String, body = () => __el, parkQuickSet = () => {}, isMember = () => false, pageOpen = () => true, renderOwnerOnly = () => {}, MEMBER_VIEWS = {}, OWNER_ONLY_PAGE = "owner-only";
    const NHOM_TRANG = { lazy: ["lazy"] }, renderChat = () => __draw("chat"), JavisShell = { renderAdvanced: () => __draw("advanced") }, JavisResources = { mount: () => { __draw("lazy"); } };
    let _pageTouched = false, _renderGen = 0, _tabHoiThoaiCho = "", _pageLeave = null;
    ${cut("  // ---- A page waits for its words ----", "  async function renderPage(id) {").replace(/  async function renderPage\(id\) \{$/, "")}
    ${cut("  async function renderPage(id) {", 'if (id === "resources") {').replace(/if \(id === "resources"\) \{$/, 'if (id === "lazy") __draw("lazy"); }')}
    ${cut('  window.addEventListener("javis:i18n", () => {', "\n  });")}
    window.__go = (id) => { Alpine.store("nav").active = id; renderPage(id); };
  `, box);
  return { box, drawn, el, go: box.__go, groups: () => groups.splice(0).forEach((f) => f()),
    async words(ok = true) { broken = !ok; await settle(); asked.splice(0).forEach((f) => f()); await settle(); },
    async pass(ms) { const end = clock + ms; while (clock < end) { clock += 30; const due = timers.filter((x) => x.at <= clock); timers = timers.filter((x) => x.at > clock); due.forEach((x) => x.f()); await settle(); } } };
}

(async () => {
  for (const [lang, word] of [["vi", "Chung"], ["en", "General"]]) {
    const p = open({ lang });
    p.go("chat"); await p.pass(5000);
    check(lang + ": the dictionary is slow: nothing is drawn, a waiting line without a key", !p.drawn.length && /pg-loading/.test(p.el.innerHTML) && !/>common\.loading</.test(p.el.innerHTML), [p.drawn, p.el.innerHTML]);
    await p.words(); await p.pass(60);
    check(lang + ": it is drawn once, with its words", p.drawn.join() === "chat:" + word, p.drawn);
    p.go("advanced");
    check(lang + ": with the words there a page is drawn at once, in the same step", p.drawn.length === 2 && p.drawn[1] === "advanced:" + word, p.drawn);
  }
  // What is drawn at start-up and does not wait (the menu, the orb, the chips) stays blank, never a key.
  let p = open({ lang: "en" });
  check("before the words come, a word is blank, not its key", ["um.owner", "um.member", "sl.open", "orb.ready", "eff.high"].every((k) => p.box.t(k) === "") && p.box.t("x.more", { count: 2 }) === "", p.box.t("um.owner"));
  await p.words();
  check("... with them it is the word, and a word nobody wrote is its key", p.box.t("um.owner") === EN["um.owner"] && p.box.t("no.such_word") === "no.such_word", p.box.t("um.owner"));
  p = open(); await p.words(false);
  check("... and a dictionary that could not be read leaves the keys, as before", p.box.t("um.owner") === "um.owner", p.box.t("um.owner"));
  p = open(); p.go("lazy"); await p.words(); await p.pass(60);
  check("a page whose code is still on its way waits for that too", !p.drawn.length, p.drawn);
  p.groups(); await settle();
  check("... then is drawn once", p.drawn.join() === "lazy:Chung", p.drawn);
  p = open(); p.go("chat"); p.go("advanced"); await p.words(); await p.pass(60);
  check("moved on while waiting: only the page on screen is drawn", p.drawn.join() === "advanced:Chung", p.drawn);
  p = open(); p.go("chat"); await p.words(false); await p.pass(3000);
  check("the dictionary could not be read: a short wait", !p.drawn.length, p.drawn);
  await p.pass(1500);
  check("... then the page is drawn all the same", p.drawn.length === 1, p.drawn);
  await p.words(); await p.pass(60);
  check("... and once more when the words come", p.drawn.length === 2 && p.drawn[1] === "chat:Chung", p.drawn);
  p = open(); p.go("chat"); await p.pass(16000);
  check("a dictionary that never answers does not hold the page for ever", p.drawn.length === 1, p.drawn);
  process.exit(failed ? 1 : 0);
})();
