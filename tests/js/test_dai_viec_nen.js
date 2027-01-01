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
async function page(answers, { hidden = false, session = "s 1" } = {}) {
  const told = [], urls = [], waits = [], on = {}, next = [];
  const box = { console, Promise, JSON, Number, encodeURIComponent, clearTimeout() {}, setTimeout: (f, ms) => { waits.push(ms); next.push(f); return next.length; },
    document: { hidden, addEventListener: (t, f) => { on[t] = f; } },
    JavisSessions: { current: () => session, brain: () => "path:/b" },
    JavisOrb: { setBackground: (n) => told.push(["orb", n]), setVoiceJobs: (n) => told.push(["voice", n]) },
    fetch: (u) => { urls.push(u); const a = answers.shift(); return a ? Promise.resolve({ json: () => Promise.resolve(a) }) : Promise.reject(new Error("offline")); } };
  box.window = box;
  vm.createContext(box);
  vm.runInContext(SRC, box);
  const settle = async () => { for (let i = 0; i < 6; i++) await tick(); };
  await settle();
  return { told, urls, waits, box, on, settle, async next() { next.shift()(); await settle(); } };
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

  if (fails.length) { console.log("\nFAIL - test_dai_viec_nen: " + fails.length); process.exit(1); }
  console.log("\nOK - test_dai_viec_nen: all pass");
})();
