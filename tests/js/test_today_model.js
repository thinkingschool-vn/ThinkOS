/* What the Today page shows, worked out from the answers it reads (dashboard/today-model.js, no DOM).
   Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_today_model.js

   The task lists come from the real task-model.js, so the fields are the ones the page gets. */
"use strict";
const path = require("node:path");
const DASH = path.resolve(__dirname, "../../dashboard");
const TM = require(path.join(DASH, "task-model.js"));
const T = require(path.join(DASH, "today-model.js"));

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}

// Wednesday 2027-01-06, 11:10 where the browser is.
const at = (h, m, day = 6) => new Date(2027, 0, day, h, m).getTime() / 1000;
const NOW = at(11, 10), DAY = "2027-01-06", BRAIN = "B";
const viec = (loops = [], reminders = []) => ({ ok: true, brains: [{ name: "B", path: BRAIN, is_default: true, loops, reminders }] });
const loop = (slug, more) => Object.assign({ slug, name: "Lặp " + slug, enabled: true, interval_min: 5, next_run: NOW + 120, last_run: NOW - 180 }, more);
const rem = (id, due, more) => Object.assign({ id, label: "Nhắc " + id, text: "x", status: "pending", mode: "notify", due_at: due }, more);
const fired = (id, when, more) => Object.assign({ id, label: "Nhắc " + id, status: "done", fired_at: when, result: "ok" }, more);
const card = (id, status, more) => Object.assign({ id, title: "Việc " + id, status, created_at: NOW - 9000, updated_at: NOW - 600, metadata: {} }, more);
const board = (ops, more) => Object.assign({ ok: true, orchestration: "auto", operations: ops }, more);
const tasks = (src) => TM.model(Object.assign({ brain: BRAIN }, src), NOW);
const mine = (list, gcal = []) => TM.mineModel({ tasks: list, gcal }, DAY, "11:10");
const own = (id, more) => Object.assign({ id, title: "Của tôi " + id, status: "open", date: DAY, created_at: 1 }, more);
const item = (key) => ({ key, source: "kanban", title: key, who: { slug: "lan", name: "Lan" }, since: 5 });
const answer = (items, errors = []) => ({ ok: true, items, count: items.length, errors });

const b = { attention: answer([]), tasks: tasks({}), mine: mine([]), errors: {}, now: NOW };
const ids = (rows) => rows.map((r) => r.id).join();

// ───────────── the headline ─────────────
check("nothing read yet: no number and no word about it", T.build({ ...b, attention: null }).headline.kind === "loading");
check("attention failed: never says clear", T.build({ ...b, attention: null, errors: { attention: "x" } }).headline.kind === "unknown");
check("a failed refresh: the last list stays, its number is not repeated as true",
  T.build({ ...b, attention: answer([item("a")]), errors: { attention: "x" } }).headline.kind === "unknown"
  && T.build({ ...b, attention: answer([item("a")]), errors: { attention: "x" } }).need.length === 1);
check("partly failed: never says clear", T.build({ ...b, attention: { items: [], count: 0, errors: [{ source: "loops" }] } }).headline.kind === "unknown");
check("no items and no error: clear", T.build({ ...b, attention: { items: [], count: 0, errors: [] } }).headline.kind === "clear");
const three = answer(["a", "b", "c"].map(item));
check("count comes from attention", T.build({ ...b, attention: three }).headline.n === 3 && T.build({ ...b, attention: three }).headline.kind === "count");
const some = T.build({ ...b, attention: answer(three.items, [{ source: "loops", error: "x" }]) });
check("some found and a source failed: the number is a lower bound", some.headline.kind === "count" && some.headline.partial === true
  && T.build({ ...b, attention: three }).headline.partial === false);
check("the failed sources are named", some.errors.need.join() === "loops", some.errors);
check("other sources failing do not touch the headline", T.build({ ...b, errors: { kanban: "x", viec: "x", my: "x" } }).headline.kind === "clear");

// ───────────── today's schedule ─────────────
const fiveMinuteLoop = { ...b, tasks: tasks({ viec: viec([loop("x")]), loopLog: { entries: ["## [2027-01-06 11:05] x · loop (g/full) - due\nXong", "## [2027-01-06 11:00] x · loop (g/full) - due\nXong"] } }) };
check("a loop of every 5 minutes shows once", T.build(fiveMinuteLoop).schedule.filter((r) => r.ref === "x").length === 1, T.build(fiveMinuteLoop).schedule);
const mixed = { ...b, mine: mine([own("no1"), own("late", { time: "15:00" }), own("no2")]), tasks: tasks({ viec: viec([], [rem("r1", at(17, 30))]) }) };
check("untimed own tasks come last", T.build(mixed).schedule.at(-1).time === "");
check("in the order of the clock", T.build(mixed).schedule.map((r) => r.time).join() === "15:00,17:30,,", T.build(mixed).schedule);
const often = T.build({ ...b, tasks: tasks({ viec: viec([], [rem("r1", at(12, 0), { repeat_min: 60 })]),
  rems: { ok: true, history: [fired("r1", at(11, 0)), fired("r1", at(10, 0)), fired("once", at(8, 0)), fired("daily", at(7, 0), { repeat_min: 1440 })] } }) }).schedule;
check("a reminder of every hour shows its next time only; what ran once today stays, past", ids(often) === "rh:daily,rh:once,r:r1"
  && often.map((r) => r.past).join() === "true,true,false", often);
const edges = T.build({ ...b, tasks: tasks({ viec: viec([loop("n", { next_run: at(0, 0, 7), interval_min: 60 })], [rem("a", at(0, 0)), rem("z", at(23, 59)), rem("t", at(0, 0, 7)), rem("y", at(23, 59, 5))]) }) }).schedule;
check("today is midnight to midnight where the browser is", ids(edges) === "r:a,r:z", edges);
const others = T.build({ ...b, mine: mine([own("old", { date: "2027-01-05" }), own("none", { date: null }), own("done", { status: "done", time: "09:00" }), own("gone", { status: "cancelled" })],
  [{ id: "g1", title: "Họp", start: new Date(at(10, 30) * 1000).toISOString(), end: new Date(at(11, 30) * 1000).toISOString() }, { id: "g2", title: "Nghỉ", start: DAY, all_day: true }]) }).schedule;
check("own tasks of today and calendar events only", ids(others) === "m:done,g:g1,g:g2", others);
check("a meeting that still runs is not past; a done task says so", others[1].past === false && others[0].done === true && others[0].tick === true && !others[1].tick, others);
const jobs = T.build({ ...b, tasks: tasks({ kanban: board({ queue: [card("q", "ready"), card("s", "ready", { not_before: at(14, 0) })], active: [card("run", "running")] }) }) });
check("a queued job without a time is not on the clock, one with a start time is", ids(jobs.schedule) === "k:s", jobs.schedule);
check("what runs now is under Running, not on the clock", ids(T.build({ ...b, tasks: tasks({ viec: viec([loop("x", { running: true })]) }) }).schedule) === "");

const quiet = T.build({ ...b, errors: { kanban: "x" } });
check("the board failed: the schedule says so, its timed jobs are missing", quiet.errors.schedule.join() === "kanban" && quiet.errors.running.join() === "kanban", quiet.errors);

// ───────────── running ─────────────
const running = { ...b, tasks: tasks({ kanban: board({ active: [card("run", "running")] }) }) };
check("steps only when real", T.build(running).running[0].steps === null && ids(T.build(running).running) === "k:run");
const stepped = T.build({ ...b, tasks: tasks({ kanban: board({ active: [card("run", "running", { progress: { done: 2, total: 4 } })] }) }) }).running[0].steps;
check("... and drawn when they are", stepped.done === 2 && stepped.total === 4, stepped);
const started = { ...b, tasks: tasks({ kanban: board({ active: [card("run", "running", { current_run_id: "r9" })] }) }) };
check("since when: the start of its run once known, never its last sign of life", T.build(started).running[0].since === 0
  && T.build(started).running[0].run === "r9" && T.build({ ...started, starts: { r9: NOW - 700 } }).running[0].since === NOW - 700);
check("a loop run by hand while it is switched off is listed too",
  ids(T.build({ ...b, tasks: tasks({ viec: viec([loop("off", { enabled: false, running: true }), loop("on", { running: true })]) }) }).running) === "l:on,l:off");

// ───────────── just finished ─────────────
const eightDone = { ...b, tasks: tasks({ kanban: board({ handled: [1, 2, 3, 4, 5, 6, 7, 8].map((n) => card("d" + n, "done", { updated_at: NOW - n * 60 })) }) }) };
check("done: 24 hours, five at most, newest first", T.build(eightDone).done.length === 5);
check("... the newest first", T.build(eightDone).done.map((r) => r.ref).join() === "k:d1,k:d2,k:d3,k:d4,k:d5", T.build(eightDone).done);
const aged = T.build({ ...b, tasks: tasks({ kanban: board({ handled: [card("in", "done", { updated_at: NOW - 86400 + 5 }), card("out", "done", { updated_at: NOW - 86400 - 5 }),
  card("no", "cancelled"), card("ahead", "done", { updated_at: NOW + 7200 })] }) }) }).done;
check("24 hours to the minute, across midnight; not a cancelled one, nor a time still to come", aged.map((r) => r.ref).join() === "k:in", aged);
check("a loop that ran many times is one line, with its own name", T.build(fiveMinuteLoop).done.length === 1 && T.build(fiveMinuteLoop).done[0].title === "Lặp x"
  && T.build(fiveMinuteLoop).done[0].ref === "l:x", T.build(fiveMinuteLoop).done);

// ───────────── self-driving off, errors, new user ─────────────
const off = (mode) => T.build({ ...b, tasks: tasks({ kanban: board({ queue: [card("q", "ready"), card("q2", "todo")] }, { orchestration: mode }) }) }).boardOff;
check("self-driving off: how many jobs only wait", off("off") === 2 && off("auto") === 0);
// The loop log carries no status: what the server writes when a round fails (server/self_improve.py) tells.
const round = (body, head = "x · loop (g/full) - due") => T.build({ ...b, tasks: tasks({ viec: viec([loop("x")]), loopLog: { entries: ["## [2027-01-06 11:05] " + head + "\n" + body] } }) }).done.length;
for (const [what, body] of [["an error", "Lỗi: Claude Code dừng với mã thoát 1"], ["a check that failed", "Đã viết bài.\n\n**Kiểm chứng:** ✗ Chưa đạt: thiếu nguồn"],
  ["the round that paused the loop", "Xong nửa chừng\n\n⚠ **Tự tạm dừng 06/01 11:05: 3 lần lỗi/kiểm chứng không đạt liên tiếp** - bật lại"],
  ["a round cut off by the limit", "Đang làm\n\n(Vòng này dừng giữa chừng vì hết hạn mức.)"], ["the same in English", "Working\n\n(This round stopped mid-way: the daily limit ran out.)"]]) {
  check("not finished work: " + what, round(body) === 0);
}
for (const [what, body, head] of [["a good round that talks about errors", "Đã sửa 3 lỗi chính tả.\nLỗi: không còn."], ["a good check", "Xong\n\n**Kiểm chứng:** ✓ Đạt: đủ, không lỗi"], ["a loop named after errors", "Không có gì mới", "error-report · loop (g/full) - lỗi"]]) {
  check("finished work: " + what, round(body, head) === 1);
}

const broken = T.build({ ...b, errors: { kanban: "x", calendar: "y", loopLog: "z" } }).errors;
check("each part names its own failed sources", broken.need.join() === "" && broken.schedule.join() === "calendar,kanban" && broken.running.join() === "kanban"
  && broken.done.join() === "kanban,loopLog", broken);
check("nothing loaded yet is not an error and has no rows", (() => { const e = T.build({ attention: null, tasks: null, mine: null, errors: {}, now: NOW });
  return !e.schedule.length && !e.running.length && !e.done.length && e.boardOff === 0 && !e.errors.done.length; })());

check("the AI is down in a used brain: not new", T.isNewUser({ aiDown: true, sessions: 9, tasks: 9 }) === false
  && T.isNewUser({ aiDown: true, sessions: null, tasks: null }) === false);
check("... in a brain never used: new", T.isNewUser({ aiDown: true, sessions: 0, tasks: 0 }) === true);
check("quiet but used brain is not new", T.isNewUser({ aiDown: false, sessions: 3, tasks: 0 }) === false
  && T.isNewUser({ aiDown: false, sessions: 0, tasks: 2 }) === false);
check("never used: new", T.isNewUser({ aiDown: false, sessions: 0, tasks: 0 }) === true);
check("not known (a source failed): not called new", T.isNewUser({ aiDown: false, sessions: null, tasks: 0 }) === false
  && T.isNewUser({ aiDown: false, sessions: 0, tasks: null }) === false);

// ───────────── where an incident is fixed ─────────────
const fix = (source, ref, message) => { const f = T.fixTarget({ source, ref, message }); return f.page + (f.hash || ""); };
check("expired connection", T.fixTarget({ source: "reminder", ref: "1", message: "Google Calendar token expired" }).page === "mcp");
check("AI key", T.fixTarget({ source: "loop", ref: "x", message: "Claude not logged in" }).page === "models");
for (const [source, ref, message, want] of [
  ["kanban", "7", "Hết hạn mức (quota) của tuần", "models"], ["kanban", "7", "OpenAI API key invalid", "models"],
  ["kanban", "7", "Model không trả lời", "models"], ["webhook", "h", "Codex: 401", "models"],
  ["webhook", "h", "Kết nối Zalo đã hết hạn", "mcp"], ["kanban", "7", "Phiên đăng nhập hết hạn", "mcp"], ["reminder", "1", "Pancake API key invalid", "mcp"],
  ["webhook", "h", "500", "webhooks"], ["workflow", "w", "Bước 2 hỏng", "workspace"], ["kanban", "7", "Lỗi lạ", "tasks#task=k:7"],
  ["reminder", "1", "Lỗi lạ", "tasks#task=r:1"], ["loop", "x", "Lỗi lạ", "tasks"], ["moi", "1", "Lỗi lạ", "tasks"], ["kanban", "7", "", "tasks#task=k:7"]]) {
  check("fix: " + source + " / " + message + " -> " + want, fix(source, ref, message) === want, fix(source, ref, message));
}
check("a ref that is no id makes no link", fix("kanban", 'a"b c', "Lỗi lạ") === "tasks");

process.exit(failed ? 1 : 0);
