/* task-model.js - the task model of the Tasks page and its data sources, shared by the pages that show tasks.
 *
 * Pure functions merge Kanban jobs, reminders, loops, page watches, incidents and the owner's own tasks; they run under
 * node too. `loadSources` fetches the raw answers and keeps a failed source apart from an empty one, so a page can tell
 * "nothing to show" from "could not load". No DOM here.
 */
(function () {
  "use strict";

  function tw(key, vars) {
    var s = (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key;
    if (vars) s = String(s).replace(/\{(\w+)\}/g, function (m, k) { return Object.prototype.hasOwnProperty.call(vars, k) ? String(vars[k]) : m; });
    return s;
  }
  var pad2 = function (n) { return String(n).padStart(2, "0"); };
  function isoOf(d) { return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()); }
  function hmOf(d) { return pad2(d.getHours()) + ":" + pad2(d.getMinutes()); }
  function addDays(iso, n) { var d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return isoOf(d); }

  var CORE = "javis-core";   // Javis Core's slug in GET /agents (server/javis_core.py SLUG)
  var FIN = { done: 1, cancel: 1 };

  function agentOf(card) {
    var m = card && card.metadata, a = m && m.agent;
    if (a && a.slug) return a.slug;
    // "agent:<code>:<slug>:<nonce>" (server/agent_jobs.py assign_key); an older one is "agent:<slug>:<nonce>".
    var k = String((card && card.idempotency_key) || "").split(":");
    return k[0] === "agent" && k.length > 2 && k[1] ? (k.length > 3 && k[2]) || k[1] : CORE;
  }
  // 0.429.0: a job a chatbot made belongs to the bot's assistant, or to the bot itself when that assistant is not in
  // this brain. src.bots is GET /tasks/bots ({bots, jobs: {"r:<id>"|"l:<slug>"|"k:<id>": bot id}}).
  // a reminder or loop made in a partner chat names that assistant (`agent`) and belongs to it.
  function botWho(src) {
    var B = src.bots || {}, bots = {}, known = {}, jobs = B.jobs || {};
    (B.bots || []).forEach(function (b) { bots[b.id] = b; });
    (src.agents || []).forEach(function (a) { known[a.slug] = 1; });
    return function (key, createdBy, agent) {
      if (agent && known[agent]) return agent;
      var cb = String(createdBy || ""), b = bots[jobs[key] || (cb.indexOf("bot:") === 0 ? cb.slice(4) : "")];
      if (!b) return CORE;
      return b.agent && known[b.agent] ? b.agent : "bot:" + b.id;
    };
  }
  function kanbanState(c, now) {
    var s = c.status;
    if (s === "running") return "run";
    if (s === "review") return "ask";
    if (s === "blocked") {
      var k = c.block_kind || "";
      if (k === "needs_input" || k === "capability" || k === "acceptance_failed" || k === "handover") return "ask";
      if (k === "cancelled") return "cancel";
      return "calm";
    }
    if (s === "done") return "done";
    if (s === "cancelled" || s === "archived") return "cancel";
    if (c.not_before && c.not_before > now) return "sched";
    return "queue";
  }
  function stamp(sec) {
    if (!sec) return { date: null, time: "" };
    var d = new Date(sec * 1000);
    return { date: isoOf(d), time: hmOf(d) };
  }
  function momentOf(sec) {
    var I = typeof window !== "undefined" && window.JavisI18n;
    return sec ? new Date(sec * 1000).toLocaleString((I && I.locale && I.locale()) || "vi-VN",
      { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  }
  function everyMin(m) {
    m = Number(m || 0);
    if (!m) return "";
    if (m % 1440 === 0) return m === 1440 ? tw("nv.rep.daily") : tw("nv.rep.every_days", { n: m / 1440 });
    if (m % 60 === 0) return m === 60 ? tw("nv.rep.hourly") : tw("nv.rep.every_hours", { n: m / 60 });
    return tw("nv.rep.every_min", { n: m });
  }
  function repText(r) {
    if (r.cron_human) return r.cron_human;
    return everyMin(r.repeat_min);
  }

  // A round of the loop log that did not end well. The log has no status: these are the lines server/self_improve.py writes
  // for an error, a check that failed, the pause after three failures and a round cut off by the daily limit.
  var ROUND_BAD = /^L\u1ed7i:|^\*\*Ki\u1ec3m ch\u1ee9ng:\*\* \u2717|^\u26a0 \*\*T\u1ef1 t\u1ea1m d\u1eebng |^\((?:V\u00f2ng n\u00e0y d\u1eebng gi\u1eefa ch\u1eebng v\u00ec h\u1ebft h\u1ea1n m\u1ee9c|This round stopped mid-way: the daily limit ran out)\.\)$/;
  function roundOk(body) {
    return !body.split("\n").some(function (line, i) { return ROUND_BAD.test(line) && (i === 0 || line.indexOf("L\u1ed7i:") !== 0); });
  }

  // The time of a loop log heading ("YYYY-MM-DD HH:MM", server/self_improve.py) in epoch seconds, 0 when unreadable.
  // It is written in the owner's time zone: `tz` its name, without one (or with an unknown one) the browser's is used.
  function logTime(text, tz) {
    var m = String(text).trim().match(/^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})$/);
    var t = m ? new Date(m[1] + "T" + m[2] + ":00").getTime() : NaN;
    if (isNaN(t)) return 0;
    try { if (tz) t = zoned(Date.parse(m[1] + "T" + m[2] + ":00Z"), tz); } catch (e) { /* not a time zone */ }
    return t / 1000;
  }
  // The moment when clocks in `tz` show what clocks in UTC show at `wall` (milliseconds).
  function zoned(wall, tz) {
    var f = new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric" });
    var ahead = function (at) {
      var p = {};
      f.formatToParts(new Date(at)).forEach(function (x) { p[x.type] = Number(x.value); });
      return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - at;
    };
    return wall - ahead(wall - ahead(wall));   // twice: the clocks may change in between
  }

  // sources: {kanban, viec, rems, watch, incidents, loopLog, tz}. Returns {items, recurring, fails, log, ask, orch, waiting}.
  function model(src, nowSec) {
    var now = nowSec || Math.floor(Date.now() / 1000);
    var today = isoOf(new Date(now * 1000));
    var items = [], recurring = [], fails = [], log = [];
    var kb = src.kanban || {}, ops = kb.operations || {}, whoOf = botWho(src);
    var seen = {};
    ["active", "attention", "queue", "handled", "history"].forEach(function (k) {
      (ops[k] || []).forEach(function (c) {
        if (!c || seen[c.id]) return;
        seen[c.id] = 1;
        var st = kanbanState(c, now);
        // Finished: the day it finished. Open with a start time (not_before): that time, so one held past its time is overdue.
        var when = st === "done" || st === "cancel" ? (c.updated_at || c.created_at) : (c.not_before || 0);
        var ts = stamp(when);
        var md = c.metadata || {};
        var it = {
          id: "k:" + c.id, src: "kanban", ref: c.id, title: c.title || c.intent || "", desc: c.intent || "",
          who: agentOf(c) === CORE ? whoOf("k:" + c.id, c.created_by) : agentOf(c), st: st, date: ts.date || (FIN[st] ? null : today), time: ts.time, rep: "",
          result: c.result || "", reason: c.block_reason || "", blockKind: c.block_kind || "", status: c.status,
          // A queued job of an account that may not start it now: why it waits (server words, already translated).
          held: st === "queue" || st === "sched" ? String(c.held || "") : "",
          needsApproval: !!c.needs_approval, unverified: (c.status === "done" || c.status === "review") && String(md.acceptance_check || "") === "unverified",
          took: Number(md.run_seconds || 0), at: when || c.created_at || 0, raw: c
        };
        items.push(it);
        if (st === "done" || st === "cancel") log.push({ at: it.at, title: it.title, text: it.result, who: it.who, ok: st === "done", ref: it.id });
        if (st === "calm" && (c.block_kind === "transient" || c.block_kind === "limit")) {
          fails.push({ id: "kf:" + c.id, ref: it.id, title: it.title, at: c.updated_at || now, why: c.block_reason || "", open: true, self: true });
        }
      });
    });
    var brains = (src.viec && src.viec.brains) || [];
    var brainPath = src.brain || "";
    var mine = brains.filter(function (b) { return !brainPath || b.path === brainPath || b.name === brainPath || (brainPath === "brain" && b.is_default); });
    if (!mine.length && brains.length) mine = brains.filter(function (b) { return b.is_default; });
    mine.forEach(function (b) {
      (b.reminders || []).forEach(function (r) {
        var rep = repText(r), paused = r.status === "paused", ts = stamp(r.due_at);
        var title = r.label || r.text || "";
        var mode = r.mode === "notify" ? "remind" : "do", rwho = whoOf("r:" + r.id, r.created_by, r.agent);
        if (rep || paused) {      // a paused one-off is listed here too, or nothing could turn it on again
          // Issue 1480: runs skipped because an earlier one was late or long show next to the schedule.
          var sc = (rep || momentOf(r.due_at)) + (Number(r.missed_total) > 0 ? " · " + tw("nv.rep.missed", { n: Number(r.missed_total) }) : "");
          recurring.push({ id: "r:" + r.id, src: "reminder", ref: r.id, title: title, who: rwho, sc: sc, next: r.due_at || 0,
            on: !paused, running: !!r.running, mode: mode, raw: r });
        }
        if (paused) return;
        items.push({ id: "r:" + r.id, src: "reminder", ref: r.id, title: title, desc: r.text || "", who: rwho,
          st: r.running ? "run" : "sched", date: ts.date, time: ts.time, rep: rep, mode: mode,
          result: r.result || "", reason: r.error || "", at: r.due_at || 0, raw: r });
      });
      (b.loops || []).forEach(function (lp) {
        var paused = !!lp.auto_paused_reason, lwho = whoOf("l:" + lp.slug, "", lp.agent);
        recurring.push({ id: "l:" + lp.slug, src: "loop", ref: lp.slug, title: lp.name || lp.slug, who: lwho,
          sc: everyMin(lp.interval_min), next: lp.next_run || 0, on: !!lp.enabled && !paused,
          running: !!lp.running, mode: "do", raw: lp });
        if (lp.enabled && lp.next_run && !paused) {
          var t2 = stamp(lp.next_run);
          items.push({ id: "l:" + lp.slug, src: "loop", ref: lp.slug, title: lp.name || lp.slug, desc: "", who: lwho,
            st: lp.running ? "run" : "sched", date: t2.date, time: t2.time, rep: everyMin(lp.interval_min),
            mode: "do", result: lp.last_summary || "", reason: "", at: lp.next_run, raw: lp });
        }
        if (paused || Number(lp.fail_streak || 0) >= 2) {
          fails.push({ id: "lf:" + lp.slug, ref: "l:" + lp.slug, title: lp.name || lp.slug, at: lp.last_run || now,
            why: lp.auto_paused_reason || lp.last_status || "", open: true, self: !paused });
        }
      });
    });
    var hist = (src.rems && src.rems.history) || [];
    hist.forEach(function (r) {
      if (r.status !== "done" && r.status !== "failed") return;
      var ts = stamp(r.fired_at);
      var title = r.label || r.text || "", hwho = whoOf("r:" + r.id, r.created_by, r.agent);
      if (r.status === "done") {
        items.push({ id: "rh:" + r.id, src: "reminder", ref: r.id, title: title, desc: r.text || "", who: hwho, st: "done",
          date: ts.date, time: ts.time, rep: "", mode: r.mode === "notify" ? "remind" : "do", result: r.result || "", reason: "",
          at: r.fired_at || 0, raw: r });
      }
      log.push({ at: r.fired_at || 0, title: title, text: r.result || r.error || "", who: hwho, ok: r.status === "done", ref: "rh:" + r.id });
      if (r.status === "failed") fails.push({ id: "rf:" + r.id, ref: "rh:" + r.id, title: title, at: r.fired_at || now, why: r.error || "", open: false });
    });
    ((src.watch && src.watch.watches) || []).forEach(function (w) {
      var on = w.status !== "paused";
      recurring.push({ id: "w:" + w.id, src: "watch", ref: w.id, title: w.title || w.url || "", who: CORE,
        sc: everyMin(w.interval_min), next: w.next_at || 0, on: on, running: false, mode: "do", raw: w });
      if (Number(w.fail_streak || 0) > 0) fails.push({ id: "wf:" + w.id, ref: "w:" + w.id, title: w.title || w.url || "", at: w.last_at || now, why: w.last_error || "", open: true, self: true });
    });
    ((src.incidents && src.incidents.incidents) || []).forEach(function (inc) {
      if (brainPath && inc.brain && inc.brain !== brainPath && !String(brainPath).endsWith(String(inc.brain))) return;
      var open = inc.status !== "resolved";
      fails.push({ id: "i:" + inc.id, ref: "", inc: inc.id, title: inc.title || inc.source || "", at: inc.last_at || inc.at || now,
        why: inc.message || inc.error || "", open: open, needYou: inc.status === "needs_you" });
    });
    ((src.loopLog && src.loopLog.entries) || []).forEach(function (e) {
      var m = String(e).match(/^##\s*\[([^\]]+)\]\s*([^\n]*)\n?([\s\S]*)$/);
      if (m) log.push({ at: logTime(m[1], src.tz), when: m[1], title: m[2], text: m[3].trim(), who: whoOf("l:" + m[2].split(" \u00b7 ")[0].trim()), ok: roundOk(m[3].trim()), ref: "" });
    });
    // Overdue: a job that should have started before today and has not.
    items.forEach(function (it) { it.over = !FIN[it.st] && it.st !== "run" && !!it.date && it.date < today; });
    fails.sort(function (a, b) { return b.at - a.at; });
    log.sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
    var ask = items.filter(function (i) { return i.st === "ask"; });
    var orch = kb.orchestration || "off";
    var waiting = items.filter(function (i) { return i.src === "kanban" && i.st === "queue"; }).length;
    return { items: items, recurring: recurring, fails: fails, log: log, ask: ask, orch: orch, waiting: waiting, today: today, now: now };
  }

  // Which list an item belongs to, by list id (pure).
  function inList(it, list, today) {
    if (list === "all") return !FIN[it.st];
    if (list === "nodate") return !FIN[it.st] && !it.date;
    if (list.indexOf("proj:") === 0) return (it.tags || (it.proj ? [it.proj] : [])).indexOf(list.slice(5)) >= 0 && !FIN[it.st];
    if (list === "today") return it.date === today;
    if (list === "week") return !FIN[it.st] && !!it.date && it.date > today && it.date <= addDays(today, 8);
    if (list === "over") return !!it.over;
    if (list === "done") return FIN[it.st] && it.st === "done";
    if (list.indexOf("who:") === 0) return it.who === list.slice(4) && !FIN[it.st];
    return false;
  }
  function byTime(a, b) {
    var ka = (a.date || "9999") + (a.time || "99"), kb = (b.date || "9999") + (b.time || "99");
    return ka < kb ? -1 : ka > kb ? 1 : 0;
  }

  // ---------- the owner's own tasks (tab "Mine", 0.423.0) ----------
  function dayNum(iso) { return Math.round(new Date(iso + "T12:00:00Z").getTime() / 86400000); }
  function wdOf(iso) { return new Date(iso + "T12:00:00Z").getUTCDay(); }
  // Whether a repeat rule {unit, n, days} anchored on `start` falls on day `iso` (pure).
  function occursOn(rep, start, iso) {
    if (!rep || !start || iso < start) return false;
    var n = Math.max(1, rep.n || 1), d0 = dayNum(start), d = dayNum(iso);
    if (rep.unit === "day") return (d - d0) % n === 0;
    if (rep.unit === "week") {
      var days = rep.days && rep.days.length ? rep.days : [wdOf(start)];
      if (days.indexOf(wdOf(iso)) < 0) return false;
      var w0 = Math.floor((d0 + 3) / 7), w = Math.floor((d + 3) / 7);   // weeks start on Monday
      return (w - w0) % n === 0;
    }
    var s = start.split("-").map(Number), x = iso.split("-").map(Number);
    // A day that a month does not have (the 31st, Feb 29) falls on that month's last day.
    var last = new Date(Date.UTC(x[0], x[1], 0)).getUTCDate(), dayOk = s[2] === x[2] || (s[2] > last && x[2] === last);
    if (rep.unit === "month") return dayOk && ((x[0] - s[0]) * 12 + (x[1] - s[1])) % n === 0;
    if (rep.unit === "year") return s[1] === x[1] && dayOk && (x[0] - s[0]) % n === 0;
    return false;
  }
  function nextOcc(rep, start, from) {
    for (var i = 0, d = from < start ? start : from; i < 800; i++, d = addDays(d, 1)) if (occursOn(rep, start, d)) return d;
    return null;
  }
  // The latest occurrence before `today`, or null (pure).
  function prevOcc(rep, start, today) {
    for (var i = 0, d = addDays(today, -1); i < 800 && d >= start; i++, d = addDays(d, -1)) if (occursOn(rep, start, d)) return d;
    return null;
  }
  // Literal keys (the i18n test reads them from the source): weekday short names, 0 = Sunday.
  var WD_KEYS = ["nv.wd.sun", "nv.wd.mon", "nv.wd.tue", "nv.wd.wed", "nv.wd.thu", "nv.wd.fri", "nv.wd.sat"];
  function repHuman(rep, time) {
    if (!rep) return "";
    var n = rep.n || 1, at = time ? " " + tw("nv.rep.at", { t: time }) : "", s;
    if (rep.unit === "day") s = n === 1 ? tw("nv.rep.daily") : tw("nv.rep.every_days", { n: n });
    else if (rep.unit === "week") {
      var names = (rep.days || []).slice().sort(function (a, b) { return ((a + 6) % 7) - ((b + 6) % 7); }).map(function (d) { return tw(WD_KEYS[d]); });
      s = (n === 1 ? tw("nv.rep.weekly") : tw("nv.rep.every_weeks", { n: n })) + (names.length ? " (" + names.join(", ") + ")" : "");
    } else if (rep.unit === "month") s = n === 1 ? tw("nv.rep.monthly") : tw("nv.rep.every_months", { n: n });
    else s = n === 1 ? tw("nv.rep.yearly") : tw("nv.rep.every_years", { n: n });
    return s + at;
  }
  // An appointment on `date` from `time` to `end`: "past" once it ended, "live" while it runs, else "todo" (pure).
  function apptState(date, time, end, today, nowHM) {
    if (!date || date < today) return date ? "past" : "todo";
    if (date > today) return "todo";
    if (end && nowHM >= end) return "past";
    if (time && nowHM >= time) return "live";
    return "todo";
  }
  // 0.463.0: a task's tags (several allowed; a store from before keeps one `project`).
  function tagsOf(t) {
    if (t && Array.isArray(t.tags)) return t.tags.filter(function (x, i, a) { return x && a.indexOf(x) === i; });
    return t && t.project ? [t.project] : [];
  }
  function mineModel(store, today, nowHM) {
    var items = [], recurring = [], hm = nowHM || "00:00";
    var start = function (t) { return t.date || (t.created_at ? isoOf(new Date(t.created_at * 1000)) : today); };
    ((store && store.tasks) || []).forEach(function (t) {
      var base = { src: "mine", ref: t.id, title: t.title, desc: t.notes || "", who: "me", proj: tagsOf(t)[0] || "", tags: tagsOf(t), time: t.time || "",
        kind: t.kind || "task", fromJavis: !!t.from_javis, raw: t, end: t.end || "" };
      if (t.kind === "appt") {
        // Appointments are not ticked: they turn "past" on their own once their time is over.
        // A time skipped on purpose ("Skip this time") is not shown; the next one is.
        var skA = t.skip_dates || {}, nextA = function (from) { var d = nextOcc(t.repeat, start(t), from); for (var g = 0; d && skA[d] && g < 50; g++) d = nextOcc(t.repeat, start(t), addDays(d, 1)); return d; };
        var first = t.repeat ? nextA(today) : t.date;
        var occs = [first];
        if (t.repeat && first === today && apptState(today, t.time, t.end, today, hm) === "past") occs.push(nextA(addDays(today, 1)));
        occs.forEach(function (d, i) {
          if (!d) return;
          var as = apptState(d, t.time, t.end, today, hm);
          items.push(Object.assign({}, base, { id: i || !t.repeat ? (i ? "mn:" + t.id + ":" + d : "m:" + t.id) : (d === today ? "m:" + t.id : "mn:" + t.id + ":" + d),
            date: d, st: as === "past" ? "done" : "todo", live: as === "live", appt: true, rep: t.repeat ? repHuman(t.repeat) : "", occ: d, over: false }));
        });
        if (t.repeat) recurring.push(Object.assign({}, base, { id: "m:" + t.id, sc: repHuman(t.repeat, t.time), nextDate: first, on: true, appt: true, habit: false }));
        return;
      }
      if (!t.repeat) {
        var done = t.status === "done";
        items.push(Object.assign({}, base, { id: "m:" + t.id, date: t.date || null, st: done ? "done" : t.status === "cancelled" ? "cancel" : "todo",
          doneAt: t.done_at || 0, over: !done && !!t.date && t.date < today && t.kind !== "appt" }));
        return;
      }
      var st0 = start(t), dd = t.done_dates || {};
      var next = nextOcc(t.repeat, st0, today), skd = t.skip_dates || {};
      for (var sg = 0; next && skd[next] && !dd[next] && sg < 50; sg++) next = nextOcc(t.repeat, st0, addDays(next, 1));
      recurring.push(Object.assign({}, base, { id: "m:" + t.id, sc: repHuman(t.repeat, t.time), nextDate: next, on: true,
        habit: !!(t.habit && !t.habit.off), doneToday: !!dd[today], sched: occursOn(t.repeat, st0, today) }));
      // Today's occurrence keeps the task's own id (its row ticks today); a later one gets its own id with its date.
      if (next) items.push(Object.assign({}, base, { id: next === today ? "m:" + t.id : "mn:" + t.id + ":" + next, date: next, st: next === today && dd[today] ? "done" : "todo",
        rep: repHuman(t.repeat), occ: next, over: false }));
      var miss = prevOcc(t.repeat, st0, today);
      if (miss && !dd[miss] && !(t.skip_dates || {})[miss] && t.kind !== "appt") items.push(Object.assign({}, base, { id: "mo:" + t.id + ":" + miss, date: miss, st: "todo",
        rep: repHuman(t.repeat), occ: miss, over: true }));
      Object.keys(dd).forEach(function (d) {
        if (d !== today) items.push(Object.assign({}, base, { id: "md:" + t.id + ":" + d, date: d, st: "done", rep: repHuman(t.repeat), occ: d, doneAt: dd[d].at || 0, over: false }));
      });
    });
    // 0.427.0: read-only events from a connected Google Calendar sit next to the appointments.
    ((store && store.gcal) || []).forEach(function (e) {
      var c = calWhen(e);
      if (!c.date) return;
      var as = apptState(c.date, c.time, c.end, today, hm);
      items.push({ id: "g:" + e.id, src: "gcal", ref: e.id, title: e.title, desc: "", who: "me", proj: "", time: c.time, end: c.end, kind: "appt",
        raw: { location: e.location || "", link: e.link || "", source: e.source || "", all_day: !!e.all_day }, appt: true, gcal: true,
        date: c.date, st: as === "past" ? "done" : "todo", live: as === "live", rep: "", occ: c.date, over: false });
    });
    return { items: items, recurring: recurring };
  }
  // Local date and times of a calendar event: an all-day one has no time, a timed one is read in the browser's zone.
  function calWhen(e) {
    if (e.all_day || /^\d{4}-\d{2}-\d{2}$/.test(e.start || "")) return { date: String(e.start || "").slice(0, 10), time: "", end: "" };
    var a = new Date(e.start), b = e.end ? new Date(e.end) : null;
    if (isNaN(a)) return { date: "", time: "", end: "" };
    var endHm = b && !isNaN(b) ? (isoOf(b) === isoOf(a) ? hmOf(b) : "23:59") : "";
    return { date: isoOf(a), time: hmOf(a), end: endHm };
  }

  // ---------- loading ----------
  // Every source a task page reads, by name: its URL, with {brain} for the encoded brain path. The names are data keys
  // (model(src) reads the same ones), so this is a table of strings.
  var SOURCES = {
    kanban: "/kanban?brain={brain}&history=40",
    viec: "/viec/all",
    rems: "/reminders?brain={brain}",
    watch: "/watch?brain={brain}",
    incidents: "/incidents?limit=50",
    loopLog: "/loops/log?brain={brain}&limit=60",
    agents: "/agents?brain={brain}&prompt=0&system=1",
    my: "/my-tasks?brain={brain}",
    bots: "/tasks/bots?brain={brain}",
    machine: "/schedules/this-machine",
    calendar: "/my-tasks/calendar?brain={brain}&days=14"
  };
  // A non-2xx answer comes back as {ok: false, error}; a network failure or a broken body throws.
  async function fetchSource(url) {
    var r = await fetch(url, { cache: "no-store" });
    if (r.ok) return r.json();
    var j = await r.json().catch(function () { return null; });
    return { ok: false, error: (j && typeof j.detail === "string" && j.detail) || "HTTP " + r.status };
  }
  // Why an answer is a failure, or "". A calendar that is simply not connected is a normal answer.
  function failureOf(name, j) {
    if (!j) return "no answer";
    if (name === "calendar" && j.connected === false) return "";
    return j.ok === false ? String(j.error || j.detail || "request failed") : "";
  }
  // Fetch the wanted sources at once. Resolves {data: {name: answer or null}, errors: {name: reason}}; a source not
  // wanted is in neither. `fetchJson(url, name)` replaces the built-in fetch.
  async function loadSources(brain, want, fetchJson) {
    var get = fetchJson || fetchSource, enc = encodeURIComponent(brain), data = {}, errors = {};
    await Promise.all(want.map(async function (name) {
      try {
        var j = await get(SOURCES[name].replace("{brain}", enc), name), why = failureOf(name, j);
        data[name] = why ? null : j;
        if (why) errors[name] = why;
      } catch (e) {
        data[name] = null;
        errors[name] = String((e && e.message) || e);
      }
    }));
    return { data: data, errors: errors };
  }

  var api = { model: model, mineModel: mineModel, inList: inList, byTime: byTime, loadSources: loadSources, kanbanState: kanbanState, everyMin: everyMin, stamp: stamp,
    occursOn: occursOn, nextOcc: nextOcc, prevOcc: prevOcc, repHuman: repHuman, apptState: apptState, tagsOf: tagsOf, WD_KEYS: WD_KEYS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.JavisTaskModel = api;
})();
