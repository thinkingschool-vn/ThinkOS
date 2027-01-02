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

function open({ lang = "vi", saved = lang, member = false } = {}) {
  const on = {}, drawn = [], asked = []; let clock = 0, timers = [], broken = false, groups = [];
  const el = { innerHTML: "", cloneNode: () => el, parentNode: { replaceChild() {} }, removeAttribute() {} };
  const box = { console, Promise, JSON, Object, String, Array, Math, RegExp, encodeURIComponent, navigator: { languages: [lang] }, location: { reload() {} },
    localStorage: { getItem: () => saved, setItem(k, v) { saved = v; } }, sessionStorage: { getItem: () => null, setItem() {} },
    Date: { now: () => clock }, setTimeout: (f, ms) => { timers.push({ f, at: clock + (ms || 0) }); return timers.length; }, clearTimeout() {},
    CustomEvent: class { constructor(type) { this.type = type; } }, addEventListener(n, f) { (on[n] = on[n] || []).push(f); }, dispatchEvent(e) { (on[e.type] || []).forEach((f) => f(e)); },
    document: { cookie: "", documentElement: { setAttribute() {} }, getElementById: (id) => (id === "chatInput" ? { value: "typed" } : id === "javis-fresh" && member ? { textContent: JSON.stringify({ member: true, me_lang: "en" }) } : null), querySelectorAll: () => [] },
    window: null, AbortController,
    fetch: (url, o) => new Promise((res, rej) => { if (o && o.signal) o.signal.addEventListener("abort", () => rej(new Error("aborted")));
      asked.push(Object.assign(() => res(broken ? { ok: false } : { ok: true, json: async () => (url.includes("vi.json") ? VI : EN) }), { url })); }) };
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
  return { box, drawn, el, hang: () => asked.splice(0).length, waiting: (part = "") => asked.filter((f) => f.url.includes(part)).length,
    async answer(part) { for (const f of asked.filter((x) => x.url.includes(part))) { asked.splice(asked.indexOf(f), 1); f(); } await settle(); }, go: box.__go, groups: () => groups.splice(0).forEach((f) => f()),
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
  // A request that hangs is a failure after a while, so the retry for a server that is not up yet takes over.
  p = open(); await settle(); p.hang(); await p.pass(11000);
  check("a dictionary that hangs is given time", p.box.t("um.owner") === "" && p.waiting() === 0, p.box.t("um.owner"));
  await p.pass(3000);
  check("... then it counts as failed and is asked for again", p.waiting() > 0, p.waiting());
  p.hang(); await p.pass(13000);
  check("... with more time the next time, for a slow line", p.waiting() === 0, p.waiting());
  await p.pass(14000); await p.words();
  check("... and the words come in the end", p.box.t("um.owner") === VI["um.owner"], p.box.t("um.owner"));

  // Only the base dictionary has the limit: nothing asks again for another language, so that one may come late.
  for (const [who, o] of [["a member whose account is English", { lang: "vi", member: true }], ["a visitor with an English browser", { lang: "en", saved: null }]]) {
    p = open(o); await p.pass(11000); await p.answer("vi.json"); await p.pass(3000);
    check(who + ": English is still awaited after 14 s", p.box.JavisI18n.ready() === false && p.waiting("en.json") === 1, [p.box.JavisI18n.lang(), p.waiting("en.json")]);
    await p.answer("en.json");
    check("... and the page is English when it comes", p.box.t("um.owner") === EN["um.owner"] && p.box.JavisI18n.lang() === "en", p.box.t("um.owner"));
  }
  // Both are slow: the base one is asked for again without waiting for the other.
  p = open({ lang: "en" }); await settle(); p.hang(); await p.pass(14000);
  check("the base dictionary is asked for again while another one hangs", p.waiting("vi.json") === 1, p.waiting());

  // The limit grows once per round, to 48 s at most: 12, 24, 48, 48.
  p = open(); await settle();
  const asks = []; let t0 = 0;
  for (let s = 0; s < 200; s++) { if (p.waiting()) { p.hang(); asks.push(s - t0); t0 = s; } await p.pass(990); }
  check("the limit doubles up to 48 s and no further", asks.length >= 5 && asks.slice(1).every((d, i) => d <= [13, 26, 53, 57][Math.min(i, 3)] + 2) && asks[3] > 46, asks);

  // Another language is picked while the base dictionary is waited for.
  p = open({ lang: "en", member: true }); await settle(); await p.words(false);
  p.box.JavisI18n.init("vi"); await p.words(false);   // as the account's own menu does
  await p.pass(1200); await p.words(); await p.words();
  check("a language picked meanwhile is kept by the retry", p.box.JavisI18n.lang() === "vi" && p.box.t("um.owner") === VI["um.owner"], p.box.JavisI18n.lang());

  // Buttons drawn before the dictionary with English words of their own.
  for (const [file, from, to, id] of [["theme.js", "  function syncButton(light) {", "\n  }\n", "syncButton(true)"], ["ui-sound.js", "  function sync() {", "\n  }\n", "sync()"]]) {
    const src = read(file), a = src.indexOf(from), fn = src.slice(a, src.indexOf(to, a) + to.length), b = { setAttribute(k, v) { b[k] = v; } };
    new Function("document", "window", "mode", "on", fn + id)({ getElementById: () => b }, { t: () => "" }, () => "light", () => true);
    check(file + ": its button has words before the dictionary comes", /light|sound/i.test(b.title) && b["aria-label"] === b.title, b.title);
  }
  check("the three buttons of a spoken draft get their words when they come", /b\.dataset\.i18n='app\.adaptive_'\+key/.test(read("voice-adaptive-ui.js")));

  // A member's own language: judged once the language of this page is settled.
  {
    const run = (ready, lang, mine) => {
      const inits = [], on = [], posts = [], sel = { set innerHTML(v) {} }, I = { ready: () => ready, lang: () => lang, init: (l) => { inits.push(l); return Promise.resolve(); } };
      const win = { JavisI18n: I, addEventListener: (n, f) => on.push(f) };
      new Function("window", "document", "esc", "fetch", cut("  function memberLang(me) {", "\n  }\n") + 'memberLang({ ui_langs: [{ ma: "vi" }, { ma: "en" }], prefs: { ui_lang: "' + mine + '" } });')(
        win, { getElementById: (id) => (id === "railLang" ? sel : {}) }, String, (u, o) => { posts.push(o); return Promise.resolve(); });
      return { inits, posts, sel, settle(l) { ready = true; lang = l; on.splice(0).forEach((f) => f()); } };
    };
    let m = run(false, "en", "en");
    check("not settled yet: the default is not taken for the page's language", !m.inits.length);
    m.settle("vi");
    check("... settled on another one: the member's is used", m.inits.join() === "en", m.inits);
    m = run(false, "en", "vi"); m.settle("vi");
    check("... settled on the member's own: nothing is loaded twice", !m.inits.length, m.inits);
    m = run(true, "vi", "en");
    check("already settled: at once", m.inits.join() === "en", m.inits);
    m = run(false, "en", "vi"); m.sel.value = "en"; await m.sel.onchange(); m.settle("en");
    check("a pick made meanwhile is not undone, and its save outlives the page", m.inits.join() === "en" && m.posts[0].keepalive === true, [m.inits, m.posts]);
  }
  process.exit(failed ? 1 : 0);
})();
