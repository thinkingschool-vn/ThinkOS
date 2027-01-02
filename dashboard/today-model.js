/* today-model.js - what the Today page shows, worked out from the answers it reads. Pure functions, no DOM; they run under
 * node too (tests/js/test_today_model.js). Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.
 *
 * build({attention, tasks, mine, errors, starts, now}):
 *   attention   the answer of GET /attention, null before the first one
 *   tasks       JavisTaskModel.model(...), null before the first one; mine: JavisTaskModel.mineModel(...), the same
 *   errors      {source: reason} of the sources that failed: "attention" and the names of JavisTaskModel.loadSources
 *   starts      {id of a run of a Kanban job: when it started}, for the jobs that run
 *   now         epoch seconds
 * "Today" is midnight to midnight where the browser is.
 */
(function () {
  "use strict";

  var DAY_S = 86400, DONE_MAX = 5;
  // The sources each part is made of. "attention" names its own failed sources (the `errors` of its answer).
  var PART_SOURCES = { schedule: ["my", "calendar", "viec", "kanban"], running: ["kanban", "viec"], done: ["kanban", "rems", "loopLog"] };

  function two(n) { return (n < 10 ? "0" : "") + n; }
  function clock(now) {
    var d = new Date(now * 1000);
    return { day: d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()), time: two(d.getHours()) + ":" + two(d.getMinutes()) };
  }

  function headline(att, failed, loading) {
    if (loading) return { kind: "loading", n: 0, partial: false };
    var n = att ? att.count : 0, partial = !!(att && (att.errors || []).length);
    if (failed || (partial && !n)) return { kind: "unknown", n: n, partial: partial };
    return { kind: n ? "count" : "clear", n: n, partial: partial };
  }

  function row(it, past, more) {
    return Object.assign({ id: it.id, ref: it.ref, src: it.src, title: it.title, who: it.who, time: it.time || "", past: past, done: it.st === "done",
      tick: false, rep: it.rep || "", link: "" }, more);
  }
  // Timed things of today by the clock, then the untimed ones. What repeats within the day shows its next time only;
  // with none left today, its last one.
  function schedule(tasks, mine, at) {
    var rows = [], ahead = {}, last = {};
    (tasks ? tasks.items : []).forEach(function (it) {
      if (it.date !== at.day || !it.time) return;
      var key = it.src + ":" + it.ref;
      if (it.st === "sched") { ahead[key] = true; rows.push(row(it, it.time < at.time)); }
      else if (it.st === "done" && it.src === "reminder" && (!last[key] || last[key].at < it.at)) last[key] = it;
    });
    Object.keys(last).forEach(function (key) { if (!ahead[key]) rows.push(row(last[key], true)); });
    (mine ? mine.items : []).forEach(function (it) {
      if (it.date !== at.day || it.st === "cancel") return;
      var over = it.appt ? it.st === "done" : !!it.time && it.time < at.time;
      rows.push(row(it, over, { tick: !it.appt, occ: it.raw && it.raw.repeat ? it.occ : "", link: (it.gcal && it.raw.link) || "" }));
    });
    return rows.map(function (r, i) { return [r.time || "99", i, r]; })
      .sort(function (a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1]; })
      .map(function (x) { return x[2]; });
  }

  function running(tasks, starts) {
    if (!tasks) return [];
    var rows = tasks.items.filter(function (it) { return it.st === "run"; }), have = {};
    rows.forEach(function (it) { have[it.id] = true; });
    // A loop or a reminder that is switched off and was run by hand is only in this list.
    return rows.concat(tasks.recurring.filter(function (it) { return it.running && !have[it.id]; })).map(function (it) {
      var p = it.raw && it.raw.progress, run = (it.raw && it.raw.current_run_id) || "";
      return { id: it.id, ref: it.ref, title: it.title, who: it.who, run: run, since: Number(starts[run]) || 0,
        steps: p && p.total > 0 ? { done: p.done, total: p.total } : null };
    });
  }

  // What ended well in the last 24 hours, newest first. A loop that ran many times is one line.
  function done(tasks, now) {
    var rows = [], seen = {}, loops = {};
    if (!tasks) return rows;
    tasks.recurring.forEach(function (r) { if (r.src === "loop") loops[r.ref] = r; });
    tasks.log.forEach(function (e) {
      if (!e.ok || e.at > now + 60 || e.at < now - DAY_S) return;
      var slug = e.ref ? "" : String(e.title).split(" \u00b7 ")[0].trim(), lp = loops[slug];   // the loop log has no ref
      var key = e.ref || "l:" + slug;
      if (seen[key]) return;
      seen[key] = true;
      rows.push({ ref: e.ref || (lp ? lp.id : ""), title: lp ? lp.title : slug || e.title, who: e.who, at: e.at, text: e.text || "" });
    });
    return rows.sort(function (a, b) { return b.at - a.at; }).slice(0, DONE_MAX);
  }

  function build(o) {
    var att = o.attention, errors = o.errors || {}, parts = { need: [] };
    if (errors.attention) parts.need.push("attention");
    ((att && att.errors) || []).forEach(function (e) { parts.need.push(e.source); });
    Object.keys(PART_SOURCES).forEach(function (part) { parts[part] = PART_SOURCES[part].filter(function (s) { return errors[s]; }); });
    return { headline: headline(att, !!errors.attention, !att && !errors.attention), need: (att && att.items) || [],
      schedule: schedule(o.tasks, o.mine, clock(o.now)), running: running(o.tasks, o.starts || {}), done: done(o.tasks, o.now),
      boardOff: o.tasks && o.tasks.orch === "off" ? o.tasks.waiting : 0, errors: parts };
  }

  // A brain never used: no chat of any kind and no job so far. `sessions` and `tasks` are null while they are not known.
  // An AI that is down does not count: the warning strip says that.
  function isNewUser(o) { return o.sessions === 0 && o.tasks === 0; }

  // Where the cause of an incident ({source, ref, message}) is put right: {page, hash?}. The cause said in words comes
  // before the kind of run that broke.
  var AI = /\b(models?|claude|codex|grok|quota)\b|h\u1ea1n m\u1ee9c|m\u00f4 h\u00ecnh|b\u1ed9 n\u00e3o|(openai|chatgpt|anthropic|gemini|groq|deepseek|openrouter|ollama)[^.]*\bapi[ _-]?key|\bapi[ _-]?key[^.]*(openai|chatgpt|anthropic|gemini|groq|deepseek|openrouter|ollama)/i;
  var LINK = /k\u1ebft n\u1ed1i|\bconnection|\bconnected|\btoken|\bapi[ _-]?key|\u0111\u0103ng nh\u1eadp|\b(log|sign)(ged)?[ -]?in\b|\b(session|credentials?)\b[^.]*\bexpired/i;
  var PAGE = { webhook: "webhooks", workflow: "workspace" }, TASK = { kanban: "k:", reminder: "r:" };
  function fixTarget(inc) {
    var said = String(inc.message || ""), id = TASK[inc.source];
    if (AI.test(said)) return { page: "models" };
    if (LINK.test(said)) return { page: "mcp" };
    if (id && /^[\w.-]{1,80}$/.test(inc.ref || "")) return { page: "tasks", hash: "#task=" + id + inc.ref };
    return { page: PAGE[inc.source] || "tasks" };
  }

  var api = { build: build, isNewUser: isNewUser, fixTarget: fixTarget, clock: clock };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.JavisTodayModel = api;
})();
