/* One warning when the AI the chat runs on is not connected (design of 2027-01-01, section 6).

       node tests/js/test_ai_banner.js

   What this pins, by running the real code:
     - one strip over the content, no close button; it goes when the server says the model is back;
     - nothing before the first answer; a failed, refused or overtaken read changes nothing;
     - it is announced once, not on every poll; its button opens the AI tab, and on that tab brings the card forward;
     - a member never asks;
     - the model chip: no green dot, a red dot with words when the signal says down;
     - the notice with the same cause is not floated while the strip shows, and stays in the inbox. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "../..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8").replace(/\r\n/g, "\n");
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}
const tick = () => new Promise((r) => setImmediate(r));
const t = (k, v) => (VI[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? v[n] : m));

const CON = read("dashboard/console.js"), HTML = read("dashboard/index.html");
const CSS = read("dashboard/app-shell.css") + read("dashboard/console.css") + read("dashboard/style.css");

// ---- the strip (console.js) ----
const DEAD = { claude: { ok: false, message: "Chưa đăng nhập Claude Code trên máy này." } };
function strip({ member = false, page = "chat", card = null } = {}) {
  const listeners = {}, events = [], vars = {}, went = [], asked = [], answers = [];
  let words = true, written = 0, html = "", click = null;
  const bar = {
    get innerHTML() { return html; }, set innerHTML(v) { html = v; written++; },
    get offsetHeight() { return html ? 57 : 0; },
    querySelector: () => null,
    addEventListener: (ev, fn) => { if (ev === "click") click = fn; },
  };
  const nav = { active: page };
  const pageBody = { querySelector: (s) => (card && card[s]) || null };
  const win = {
    t: (k, v) => (words ? t(k, v) : k),
    JavisAccount: { member: () => member },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent: (e) => { events.push(e); (listeners[e.type] || []).forEach((f) => f(e)); },
  };
  const doc = {
    getElementById: (id) => (id === "aiBanner" ? bar : null),
    documentElement: { style: { setProperty: (k, v) => { vars[k] = v; } } },
  };
  const fetchFake = (url, opts) => { asked.push([url, opts]); return new Promise((res, rej) => answers.push({ res, rej })); };
  const a = CON.indexOf("  let _engineDead = [];"), z = CON.indexOf("\n  function boot()", a);
  const make = new Function("window", "document", "fetch", "WARN_ICON", "esc", "Alpine", "navigateTo", "body", "CustomEvent", "Event",
    CON.slice(a, z) + "\nreturn { ask: refreshEngineBanner, fix: fixAi };");
  const Ev = function (type, o) { this.type = type; this.detail = o && o.detail; };
  const api = make(win, doc, fetchFake, "<i></i>", (x) => String(x), { store: () => nav }, (id) => went.push(id), () => pageBody, Ev, Ev);
  const answer = async (p, engines, o = {}) => {
    const x = answers[o.at === undefined ? answers.length - 1 : o.at];
    if (o.fail) x.rej(new Error("slow")); else x.res({ ok: o.status !== 401, json: async () => ({ engines }) });
    await p; await tick();
  };
  const told = () => events.filter((e) => e.type === "javis:ai-health");
  return { win, api, asked, told, vars, went, bar, answer,
    say: async (engines, o) => { const p = api.ask(); await answer(p, engines, o); },
    written: () => written, noWords: (v) => { words = !v; }, redraw: () => win.dispatchEvent(new Ev("javis:i18n")) };
}

(async function () {
  check("one strip in the page, announced as an alert", (HTML.match(/class="ai-banner"/g) || []).length === 1
    && /<div class="ai-banner" id="aiBanner" role="alert"><\/div>/.test(HTML));
  check("the old label in the side menu is gone", !/engineBanner|engine-banner/.test(HTML + CON + CSS + read("dashboard/app-shell.js")));
  check("its old words are gone", ["cs.eng_nomodel", "cs.eng_gotomodels"].every((k) => !(k in VI) && !(k in EN)));

  let s = strip();
  const first = s.api.ask(true);
  check("nothing is drawn before the first answer", s.bar.innerHTML === "" && s.written() === 0);
  await s.answer(first, DEAD);
  check("down: the sentence and one button", s.bar.innerHTML.includes(VI["cs.ai_down_title"]) && s.bar.innerHTML.includes(VI["cs.ai_down_text"])
    && (s.bar.innerHTML.match(/<button/g) || []).length === 1 && s.bar.innerHTML.includes(VI["cs.ai_reconnect"]), s.bar.innerHTML);
  check("no close button", !/data-close|common\.close|✕|×/.test(s.bar.innerHTML));
  check("the height it takes is handed to the layout", s.vars["--banner-h"] === "57px", s.vars);
  check("the rest of the app is told", s.win.JavisAiHealth.down() === true && s.win.JavisAiHealth.provider() === "anthropic-cli"
    && s.told().length === 1 && s.told()[0].detail.down === true
    && s.told()[0].detail.engine === "claude" && s.told()[0].detail.message === DEAD.claude.message, s.told());
  await s.say(DEAD);
  check("the next poll writes nothing again, so it is not announced twice", s.written() === 1 && s.told().length === 1, s.written());
  await s.say({}, { fail: true });
  await s.say({}, { status: 401 });
  check("a failed or refused read leaves it as it was", s.written() === 1 && s.win.JavisAiHealth.down());
  await s.say({ claude: { ok: true } });
  check("gone when health returns", s.bar.innerHTML === "" && s.vars["--banner-h"] === "0px" && !s.win.JavisAiHealth.down()
    && s.told().length === 2 && s.told()[1].detail.down === false, [s.bar.innerHTML, s.vars]);

  s = strip();
  await s.say({}, { fail: true });
  check("a failed first read is not \"down\"", s.bar.innerHTML === "" && !s.win.JavisAiHealth.down() && s.told().length === 0);
  const slow = s.api.ask(), late = s.api.ask();
  await s.answer(late, {});
  await s.answer(slow, DEAD, { at: 1 });
  check("a slow answer that a newer one overtook changes nothing", s.bar.innerHTML === "" && !s.win.JavisAiHealth.down());

  s = strip();
  const older = s.api.ask(), newer = s.api.ask();
  await s.answer(newer, {}, { fail: true });
  await s.answer(older, DEAD, { at: 0 });
  check("a newer read that failed does not throw away the older answer", s.win.JavisAiHealth.down() && s.bar.innerHTML !== "");

  s = strip();
  s.noWords(true);
  await s.say(DEAD);
  check("before the dictionary it waits, so no raw key is read out", s.bar.innerHTML === "");
  s.noWords(false); s.redraw();
  check("... and is drawn when the words arrive, without another request", s.bar.innerHTML.includes(VI["cs.ai_down_title"]) && s.asked.length === 1);

  s = strip({ member: true });
  await s.api.ask(true);
  check("a member never asks", s.asked.length === 0 && s.bar.innerHTML === "");

  s = strip({ page: "chat" });
  s.api.fix();
  check("its button opens the AI tab", s.went.join() === "models");
  check("boot wires the button", /getElementById\("aiBanner"\)[\s\S]{0,300}closest\("button"\)[\s\S]{0,40}fixAi\(\)/.test(CON.slice(CON.indexOf("\n  function boot()"))));
  const did = [];
  const see = { click: () => did.push("open") };
  const theCard = { scrollIntoView: () => did.push("scroll"), closest: () => null,
    querySelector: (q) => (q === "[data-panel-open]" ? see : null) };
  await (async () => {
    s = strip({ page: "models", card: { '.ord-card[data-p="anthropic-cli"]': theCard } });
    await s.say(DEAD);
    s.api.fix();
  })();
  check("already on the AI tab: it brings the broken card forward and opens its sign-in", s.went.length === 0 && did.join() === "scroll,open", did);
  // A card that never signed in, or was signed out, waits folded under "Connect another provider".
  const button = { focus: () => did.push("focus"), click: () => did.push("sign-in pressed") };
  const folded = { scrollIntoView: () => did.push("scroll"), closest: () => ({}), querySelector: (q) => (q === "button" ? button : null) };
  s = strip({ page: "models", card: { '[data-offp="anthropic-cli"]': folded, "#ordMore": { click: () => did.push("unfold") } } });
  await s.say(DEAD);
  did.length = 0; s.api.fix();
  check("... a folded card is unfolded and shown, and no sign-in starts by itself", did.join() === "unfold,scroll,focus", did);
  s = strip({ page: "models", card: { '[data-mtab="cloud"]': { click: () => did.push("cloud") } } });
  await s.say(DEAD);
  did.length = 0; s.api.fix();
  check("... from the local-model sub tab it goes to the cards", did.join() === "cloud", did);
  check("the AI tab asks again after each change it saves, so a fix clears the strip at once",
    /if \(window\.JavisAiHealth\) window\.JavisAiHealth\.check\(\);/.test(read("dashboard/console-models.js")));

  // The strip takes its own room: every page starts below it.
  check("its height is part of what stands above every page",
    /--topbar-h: calc\(var\(--head-h\) \+ var\(--banner-h\)\);/.test(CSS) && /\.hud \{ padding-top: var\(--topbar-h\); \}/.test(CSS)
    && /\.phone-top \{[^}]*height: var\(--head-h\)/s.test(CSS) && /\.ai-banner \{[^}]*top: var\(--head-h\)/s.test(CSS));

  // ---- the model chip (model-picker.js) ----
  async function chip({ down, main = "anthropic-cli", words = true }) {
    const dict = { here: words }, say = (k, v) => (dict.here ? t(k, v) : k);
    const node = () => {
      const cls = new Set();
      return { textContent: "", title: "", hidden: false, style: {}, attrs: {}, cls,
        classList: { toggle: (c, v) => (v ? cls.add(c) : cls.delete(c)), add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
        setAttribute(k, v) { this.attrs[k] = v; }, querySelector: () => ({}), addEventListener() {} };
    };
    const ids = { mbModelTxt: node(), mbOpen: node() }, listeners = {};
    const health = { d: false, down: () => health.d, provider: () => (health.d ? "anthropic-cli" : "") };
    const win = { t: say, JavisAiHealth: health, matchMedia: () => ({ matches: false, addEventListener() {} }),
      addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); } };
    const doc = { readyState: "loading", getElementById: (id) => ids[id] || null, addEventListener() {}, querySelector: () => null };
    const ctx = { window: win, document: doc, console, setTimeout, clearTimeout, ic: () => "",
      fetch: async (url) => ({ ok: true, json: async () => (url === "/settings"
        ? { model: { providers: [{ id: main, label: "Claude Code" }], main: { provider: main, model: "claude-opus-5" } } } : {}) }) };
    vm.createContext(ctx);
    vm.runInContext(read("dashboard/model-picker.js"), ctx);
    await win.initModelBar();
    const before = { text: ids.mbModelTxt.textContent, down: ids.mbOpen.cls.has("is-down") };
    health.d = down;
    (listeners["javis:ai-health"] || []).forEach((f) => f({ detail: { down } }));
    const now = () => ({ before, text: ids.mbModelTxt.textContent, down: ids.mbOpen.cls.has("is-down"), aria: ids.mbOpen.attrs["aria-label"] });
    const first = now();
    first.arrive = () => { dict.here = true; (listeners["javis:i18n"] || []).forEach((f) => f()); return now(); };
    return first;
  }
  let c = await chip({ down: false });
  check("healthy: the model's name, no dot", c.text === "Opus 5" && !c.down, c);
  c = await chip({ down: true });
  check("down: a red dot with words, at once", c.text === VI["cs.ai_not_connected"] && c.down && c.aria.startsWith(VI["cs.ai_not_connected"]), c);
  c = await chip({ down: true, main: "openrouter" });
  check("a chat on a model the signal does not speak of keeps its name", c.text === "Opus 5" && !c.down, c);
  c = await chip({ down: true, words: false });
  check("down before the dictionary: no raw key on the chip", !/cs\.ai_/.test(c.text + c.aria), c);
  c = c.arrive();
  check("... and the words come with the dictionary", c.text === VI["cs.ai_not_connected"] && c.down, c);
  const dot = (CSS.match(/\n\.mb-dot \{[^}]*\}/) || [""])[0];
  check("no green dot: the dot is not drawn on a healthy chip", /display: none/.test(dot) && !/--green/.test(dot), dot);
  check("the red one is", /\.mb-chip\.is-down \.mb-dot \{[^}]*background: var\(--red\)/.test(CSS)
    && /\.mb-chip\.is-down \.mb-dot[^{]*\{ display: block; \}/.test(CSS));

  // ---- the notice with the same cause (status-line.js) ----
  const DOWN = { id: "e", source: "engine", level: "urgent", title: "ThinkOS chưa dùng được", ts: 5 };
  // One page load, with `items` already in the inbox. `store` is the browser's localStorage, kept from load to load.
  async function load(down, items, store = {}) {
    const on = {}, timers = [], toasts = [], opened = { asked: 0 };
    let inbox = items.slice(), up = null;
    const health = { d: false, down: () => health.d, check: () => { opened.asked++; health.d = down; return Promise.resolve(); } };
    const w = { console, Promise, JSON, Date, setInterval() {}, clearTimeout() {}, t, JavisAiHealth: health,
      setTimeout: (f) => { timers.push(f); return timers.length; },
      localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
      document: { hidden: false, readyState: "complete", hasFocus: () => true, querySelector: () => null, addEventListener() {} },
      addEventListener: (ev, f) => (on[ev] = on[ev] || []).push(f),
      fetch: () => Promise.resolve({ json: () => Promise.resolve({ ok: true, items: [] }) }),
      JavisUiKit: { toast: (text, o) => { toasts.push(text); up = o; }, toastOpen: () => !!up }, JavisShell: { menuOpen: () => false },
      JavisInbox: { items: () => inbox, isOpen: () => false } };
    w.window = w; vm.createContext(w);
    vm.runInContext(read("dashboard/status-line.js"), w);
    const run = async () => { for (let i = 0; i < 4; i++) { await tick(); for (const f of timers.splice(0)) f(); } };
    const arrive = async (more) => {
      inbox = inbox.concat(more);
      (on["javis:inbox"] || []).forEach((f) => f({ detail: { items: inbox } }));
      await run();
    };
    await run();
    // The toast on screen runs out, with the person there.
    const end = async () => { const o = up; up = null; o.onEnd("time"); await run(); };
    return { toasts, store, arrive, end, get inbox() { return inbox; }, get asked() { return opened.asked; } };
  }
  const floated = (down, ...items) => load(down, items);
  let f = await floated(true, DOWN);
  check("the matching notice is not floated while the banner shows", f.toasts.length === 0 && f.asked === 1, f);
  check("the notice stays in the inbox", f.inbox.some((x) => x.id === "e"));
  f = await floated(false, DOWN);
  check("with no banner it floats as before", f.toasts.length === 1, f);
  f = await floated(true, { id: "k", source: "engine", level: "important", title: "Token sắp hết hạn", ts: 6 },
    { id: "c", source: "connections", level: "important", title: "Gmail lỗi", ts: 7 });
  check("other causes still float", f.toasts.length === 1 && /Token|Gmail/.test(f.toasts[0]), f.toasts);
  // A reload after the AI is fixed: what the strip covered is not told again, being no longer true.
  let page = await load(true, [DOWN]);
  page = await load(false, [DOWN], page.store);
  check("reconnect and reload: the covered notice does not float", page.toasts.length === 0, page.toasts);
  check("... and is still unread in the inbox", page.inbox.length === 1 && !page.inbox[0].read);
  // The first load of the inbox failed: it comes later, as news, with the strip already gone.
  page = await load(false, [], page.store);
  await page.arrive([DOWN]);
  check("... nor when the inbox comes only later", page.toasts.length === 0, page.toasts);
  await page.arrive([{ id: "n", source: "connections", level: "important", title: "Gmail lỗi", ts: 8 }]);
  check("... while other news still does", page.toasts.length === 1 && /Gmail/.test(page.toasts[0]), page.toasts);
  const OLDER = { id: "o", source: "connections", level: "important", title: "Gmail lỗi", ts: 4 };
  page = await load(true, [OLDER, DOWN]);
  page = await load(false, [OLDER, DOWN], page.store);
  check("an older unread notice still floats", page.toasts.length === 1 && /Gmail/.test(page.toasts[0]), page.toasts);
  const AGAIN = { id: "e2", source: "engine", level: "urgent", title: "ThinkOS lại chưa dùng được", ts: 9 };
  page = await load(false, [DOWN], { ...page.store });
  await page.arrive([AGAIN]);
  check("a new outage's notice is judged afresh: no strip, it floats", page.toasts.length === 1 && /lại/.test(page.toasts[0]), page.toasts);
  page = await load(true, [DOWN, AGAIN], page.store);
  check("... with the strip up it does not", page.toasts.length === 0, page.toasts);
  page = await load(false, [DOWN, AGAIN], page.store);
  check("... nor after that reconnect and reload", page.toasts.length === 0, page.toasts);
  check("the server still marks that notice this way",
    /on_engine_down = lambda text: _loop_notify\(text, source="engine", level="urgent"\)/.test(read("server/main.py")));

  for (const k of ["cs.ai_down_title", "cs.ai_down_text", "cs.ai_reconnect", "cs.ai_not_connected"])
    check(k + " in both languages, no long dash", !!VI[k] && !!EN[k] && !/[–—]/.test(VI[k] + EN[k]));

  console.log();
  if (fails.length) { console.log("FAILED " + fails.length + ": " + fails.join(", ")); process.exit(1); }
  console.log("OK - test_ai_banner");
})();
