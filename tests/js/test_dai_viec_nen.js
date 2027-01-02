/* Background work draws nothing over the pages; only its count is kept, for the orb and the voice.

       node tests/js/test_dai_viec_nen.js

   The strip that listed it lived in the old top bar and left with it (design of 2027-01-01, section 4). The rule it was
   built on stays true in a stronger form: work that only waits for its time never shows up by itself. What runs and what
   waits is on the Tasks page, and a chat shows its own jobs (chat-viec.js). Runs the real background-strip.js. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const SRC = read("background-strip.js");

const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}
const tick = () => new Promise((r) => setImmediate(r));

// One page: `answers` are what GET /background says, in order (null: the network is down).
async function page(answers, { hidden = false, session = "s 1", brain = "path:/b", active = "chat", store = {} } = {}) {
  const news = [], opened = [], told = [], urls = [], waits = [], on = {}, next = [];
  const box = { console, Promise, JSON, Number, encodeURIComponent, clearTimeout() {}, setTimeout: (f, ms) => { waits.push(ms); next.push(f); return next.length; },
    document: { hidden, readyState: "complete", addEventListener: (t, f) => { on[t] = f; } },
    JavisSessions: { current: () => session, brain: () => brain },
    localStorage: { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    t: (k, v) => k + " " + v.n, Alpine: { store: () => ({ active }) }, JavisShell: { openTab: (id) => opened.push(id) },
    JavisNapCham: { cho: () => Promise.resolve() }, JavisAccount: { member: () => false }, addEventListener() {}, setInterval() {},
    JavisOrb: { setBackground: (n) => told.push(["orb", n]), setVoiceJobs: (n) => told.push(["voice", n]) },
    fetch: (u) => { urls.push(u); const a = answers.shift(); return a ? Promise.resolve({ json: () => Promise.resolve(a) }) : Promise.reject(new Error("offline")); } };
  box.window = box;
  vm.createContext(box);
  box.window.JavisUiKit = { toastOpen: () => false };
  const real = box.fetch, timer = box.setTimeout;
  box.fetch = () => new Promise(() => {}); box.setTimeout = () => 0;   // status-line.js asks for appointments: not here
  vm.runInContext(read("status-line.js"), box);
  box.JavisStatusLine.tell = (x) => news.push(x);
  box.fetch = real; box.setTimeout = timer;
  vm.runInContext(SRC, box);
  const settle = async () => { for (let i = 0; i < 6; i++) await tick(); };
  await settle();
  return { news, opened, told, urls, waits, box, on, settle, async next() { next.shift()(); await settle(); } };
}

(async () => {
  check("no strip in the page, and the file draws nothing", !/bgStrip/.test(read("index.html")) && !/innerHTML|createElement|getElementById/.test(SRC));

  const reminders = Array.from({ length: 9 }, (_, i) => ({ kind: "reminder", id: "r" + i, status: "pending" }));
  let p = await page([{ ok: true, level: "idle", count: 9, running_count: 0, voice_count: 0, items: reminders }]);
  check("nine reminders waiting for their time: nothing runs", JSON.stringify(p.told) === '[["orb",0],["voice",0]]', p.told);
  check("... so the server is asked rarely", p.waits.join() === "20000", p.waits);
  check("it asks for this brain and this chat", p.urls[0] === "/background?brain=path%3A%2Fb&chat_id=web%3As%201", p.urls);

  p = await page([{ ok: true, running_count: 2, voice_count: 1, items: [] }, null, { ok: true, running_count: 0, items: [] }]);
  check("two jobs run, one handed over by voice", JSON.stringify(p.told) === '[["orb",2],["voice",1]]', p.told);
  check("... so it is asked often", p.waits.join() === "6000", p.waits);
  await p.next();
  check("offline: the last counts stand, and it asks again", p.told.length === 2 && p.waits.length === 2, [p.told, p.waits]);
  await p.next();
  check("the work ended: both are told, an answer with no voice count means none", JSON.stringify(p.told.slice(2)) === '[["orb",0],["voice",0]]', p.told);

  p = await page([{ ok: false }, { ok: true, running_count: 1 }], { hidden: true, session: "" });
  check("a refused answer tells nothing", p.told.length === 0);
  check("a hidden tab asks once a minute", p.waits.join() === "60000", p.waits);
  check("no chat open: no chat id", p.urls[0].endsWith("&chat_id="), p.urls);
  p.box.document.hidden = false; p.on.visibilitychange(); await p.settle();
  check("back on the tab it asks at once", p.urls.length === 2 && p.told.length === 2);
  check("app.js can ask after a turn and after another chat opens", typeof p.box.JavisBackground.refresh === "function" && typeof p.box.JavisBackground.reset === "function");

  // ---- jobs that wait because self-driving is off: one toast per stall ----
  const wait = (n) => ({ ok: true, level: n ? "stall" : "idle", running_count: 0, stalled_count: n, orchestration: "off", items: [] });
  const store = {};
  const stall = async (answers, opts) => page(answers, Object.assign({ store }, opts));
  p = await stall([wait(2), wait(2), wait(3), wait(0), wait(1)]);
  check("two jobs wait: said once, with the number", p.news.length === 1 && p.news[0].text() === "nv.orch.waiting 2", p.news);
  p.news[0].open();
  check("... its button opens Công việc", p.opened.join() === "tasks");
  await p.next();
  check("not shown yet (another toast is up): not queued a second time", p.news.length === 1);
  p.news[0].shown(); await p.next();
  check("the same stall growing from 2 to 3 is not said again", p.news.length === 1 && p.news[0].still() === true);
  let q = await stall([wait(3)]);
  check("nor after a reload", q.news.length === 0);
  q = await stall([wait(3)], { brain: "other" });
  check("another brain's stall is another one", q.news.length === 1);
  await p.next();
  check("nobody waits any more: a toast still in the queue is dropped", p.news[0].still() === false);
  await p.next();
  check("from zero again: said again", p.news.length === 2, p.news.length);
  q = await stall([wait(2)], { active: "tasks", brain: "third" });
  check("on Công việc itself the page says it, no toast", q.news.length === 0);
  q = await stall([wait(2), wait(2)], { active: "today", brain: "fourth" });
  await q.next();
  check("nor on Today, which has the same line", q.news.length === 0);

  // ---- and Công việc says it: the line with its button ----
  const TASKS = read("tasks.js"), bar = (TASKS.match(/function askBar\(\) \{[\s\S]*?\n  \}/) || [""])[0];
  const draw = (orch, waiting, tab) => new Function("S", "ic", "esc", "tw", bar + "; return askBar();")(
    { tab: tab || "ai", ai: { ask: [], recurring: [], orch, waiting } }, () => "", String, (k, v) => k + (v ? " " + v.n : ""));
  check("self-driving off and jobs wait: the line, and a button that turns it on", /nv\.orch\.waiting 2</.test(draw("off", 2))
    && /<button[^>]*data-act="orch" data-v="auto">nv\.orch\.on<\/button>/.test(draw("off", 2)), draw("off", 2));
  check("nothing waits, or self-driving is on: no line", draw("off", 0) === "" && draw("auto", 2) === "" && draw("off", 2, "me") === "");
  const model = require(path.join(ROOT, "dashboard/task-model.js"));
  check("the number is the model's count of queued jobs", typeof model === "object" && /waiting = items\.filter\(function \(i\) \{ return i\.src === "kanban" && i\.st === "queue"; \}\)\.length/.test(read("task-model.js")));
  const VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));
  check("its words are in both languages", ["nv.orch.waiting", "nv.orch.on"].every((k) => VI[k] && EN[k]));

  if (fails.length) { console.log("\nFAIL - test_dai_viec_nen: " + fails.length); process.exit(1); }
  console.log("\nOK - test_dai_viec_nen: all pass");
})();
