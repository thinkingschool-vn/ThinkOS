// Task model module: loading the sources with their failures kept apart from empty answers, and loop log times.
// Run: node tests/js/test_task_model_sources.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const M = require(path.join(__dirname, "..", "..", "dashboard", "task-model.js"));

let fails = 0;
function check(name, cond, got) { console.log((cond ? "ok   " : "FAIL ") + name + (!cond && got !== undefined ? "  [" + JSON.stringify(got) + "]" : "")); if (!cond) fails++; }

const ALL = ["kanban", "viec", "rems", "watch", "incidents", "loopLog", "agents", "my", "bots", "machine", "calendar"];

async function main() {
  const r = await M.loadSources("b", ["kanban", "viec"], async (u) => { if (u.startsWith("/kanban")) throw new Error("down"); return { ok: true, brains: [] }; });
  check("failed source is named", r.errors.kanban === "down" && !("viec" in r.errors), r.errors);
  check("failed source has no fake data", r.data.kanban === null);
  check("a good source keeps its answer", !!r.data.viec && Array.isArray(r.data.viec.brains));
  check("a source not wanted is absent", Object.keys(r.data).sort().join() === "kanban,viec" && !("my" in r.errors), r);

  const bad = await M.loadSources("b", ["my"], async () => ({ ok: false, error: "x" }));
  check("ok:false counts", bad.errors.my === "x" && bad.data.my === null, bad);
  const none = await M.loadSources("b", ["my"], async () => null);
  check("no answer counts", typeof none.errors.my === "string" && none.errors.my.length > 0 && none.data.my === null, none);

  const cal = await M.loadSources("b", ["calendar"], async () => ({ ok: true, connected: false, events: [] }));
  check("a calendar that is not connected is not an error", !cal.errors.calendar && cal.data.calendar.connected === false, cal);

  const urls = {};
  await M.loadSources("a b", ALL, async (u, name) => { urls[name] = u; return {}; });
  const want = {
    kanban: "/kanban?brain=a%20b&history=40", viec: "/viec/all", rems: "/reminders?brain=a%20b", watch: "/watch?brain=a%20b",
    incidents: "/incidents?limit=50", loopLog: "/loops/log?brain=a%20b&limit=60", agents: "/agents?brain=a%20b&prompt=0&system=1",
    my: "/my-tasks?brain=a%20b", bots: "/tasks/bots?brain=a%20b", machine: "/schedules/this-machine",
    calendar: "/my-tasks/calendar?brain=a%20b&days=14",
  };
  check("each source has its URL", ALL.every((n) => urls[n] === want[n]), urls);

  // the built-in fetch: a non-2xx answer and a network failure are errors, a good answer is data
  const calls = [];
  global.fetch = async (u, opts) => {
    calls.push(opts);
    if (u.startsWith("/viec")) return { ok: false, status: 500, json: async () => { throw new Error("not json"); } };
    if (u.startsWith("/watch")) return { ok: false, status: 404, json: async () => ({ detail: "Not Found" }) };
    if (u.startsWith("/incidents")) throw new Error("offline");
    return { ok: true, status: 200, json: async () => ({ watches: [] }) };
  };
  const h = await M.loadSources("b", ["viec", "watch", "incidents", "rems"]);
  check("http error without a body", h.errors.viec === "HTTP 500" && h.data.viec === null, h);
  check("http error with a detail", h.errors.watch === "Not Found" && h.data.watch === null, h);
  check("network error", h.errors.incidents === "offline" && h.data.incidents === null, h);
  check("built-in fetch returns the body", !h.errors.rems && !!h.data.rems, h);
  check("built-in fetch skips the cache", calls.every((o) => o && o.cache === "no-store"));

  // loop log: the text time becomes a real time
  const now = Date.parse("2027-01-01T12:00:00") / 1000;
  const m = M.model({ loopLog: { entries: ["## [2027-01-01 08:05] Dọn wiki · xong\nok"] } }, now);
  check("loop log has a time", m.log[0].at === Date.parse("2027-01-01T08:05:00") / 1000, m.log[0].at);
  const utc = (...a) => Date.UTC(...a) / 1000, logAt = (text, tz) => M.model({ loopLog: { entries: ["## [" + text + "] x\n"] }, tz }, now).log[0].at;
  check("log time in the owner's own time zone, wherever the browser is", logAt("2027-01-01 08:05", "Asia/Ho_Chi_Minh") === utc(2027, 0, 1, 1, 5)
    && logAt("2027-01-01 00:10", "America/New_York") === utc(2027, 0, 1, 5, 10), logAt("2027-01-01 08:05", "Asia/Ho_Chi_Minh"));
  check("...on both sides of a clock change", logAt("2027-03-14 01:30", "America/New_York") === utc(2027, 2, 14, 6, 30)
    && logAt("2027-03-14 03:30", "America/New_York") === utc(2027, 2, 14, 7, 30));
  check("an unknown zone reads the time as the browser's", logAt("2027-01-01 08:05", "Nowhere/x") === logAt("2027-01-01 08:05"));
  const given = M.model({ kanban: { operations: { history: [{ id: "1", status: "done", idempotency_key: "agent:ag_12:lan:n1" }, { id: "2", status: "done", idempotency_key: "agent:ag_12:lan:v:n1" }] } } }, now);
  check("a job given to an assistant belongs to its slug, not to its code", given.items.map((i) => i.who).join() === "lan,lan", given.items.map((i) => i.who));
  check("unreadable log time stays 0", M.model({ loopLog: { entries: ["## [hôm qua] x\n"] } }, now).log[0].at === 0);
  const mix = M.model({
    rems: { history: [{ id: "h1", text: "older", status: "done", fired_at: Date.parse("2027-01-01T07:00:00") / 1000 }] },
    loopLog: { entries: ["## [2027-01-01 08:05] newer\nok", "## [hôm qua] unknown\n"] },
  }, now);
  check("the journal is sorted by time, unreadable last", mix.log.map((e) => e.title).join() === "newer,older,unknown", mix.log.map((e) => e.title));

  // The page must take every shared function it calls from the module: a missed one only fails when that screen opens.
  const read = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8").replace(/^\s*\/\/.*$/gm, "");
  const page = read("tasks.js"), shared = [...read("task-model.js").matchAll(/^  (?:async )?function ([A-Za-z_]\w*)/gm)].map((x) => x[1]);
  const missing = shared.filter((n) => new RegExp("(^|[^\\w.])" + n + "\\(", "m").test(page)
    && !new RegExp("function " + n + "\\(|\\b" + n + " = TM\\." + n + "\\b").test(page));
  check("the Tasks page has every shared function it calls", shared.length > 10 && !missing.length, missing);

  // The browser path: no module or require, the two files run one after the other in the order index.html lists them.
  const box = { window: {}, document: {}, localStorage: { getItem: () => null, setItem() {} } };
  vm.createContext(box);
  const group = JSON.parse(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/.exec(
    fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "index.html"), "utf8"))[1]).nhiemvu;
  const scripts = group.map((u) => u.split("?")[0].replace("/static/", "")).filter((f) => f === "task-model.js" || f === "tasks.js");
  check("the model loads before the page", scripts.join() === "task-model.js,tasks.js", scripts);
  scripts.forEach((f) => vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8"), box));
  const shown = box.window.JavisTasks && box.window.JavisTasks._model;
  check("the page uses the shared model", !!shown && shown.model === box.window.JavisTaskModel.model && shown.inList === box.window.JavisTaskModel.inList);

  console.log(fails ? `\n${fails} FAILED` : "\nall passed");
  process.exit(fails ? 1 : 0);
}
main().catch((e) => { console.error(e); process.exit(1); });
