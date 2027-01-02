/* status-line.js - a new notice, or an appointment about to start, as a toast that leaves by itself (JavisUiKit.toast).
 *
 * Until 2027-01-02 these ran on a line in the middle of the top bar. That bar is gone (design of 2027-01-01, section 4);
 * the rules the owner settled for the line still hold:
 *   1. only what counts in the bell: unread, not filtered by Javis Core or by "Not needed". News (releases) lives in
 *      /notifications, not the inbox, so it is never shown here;
 *   2. not a result of the chat the owner is looking at: it already landed in that chat;
 *   3. three or more waiting at once become one toast, "5 new: a, b, c", that opens the bell.
 * A notice nobody saw is never lost: nothing shows while the owner is on another tab or in another window, and opening
 * the app shows the latest one not seen yet. "Seen" means it stayed its time on screen while they were here, or they
 * closed it, opened it, or opened the bell; up to which one is kept in localStorage, so a seen notice never comes back.
 * An appointment is told once, when its reminder is due, with the minutes left: its own notice in the bell is the same
 * news and is not shown a second time.
 */
(function () {
  "use strict";

  var GATHER_MS = 600;      // notices a moment apart are gathered before deciding "one" or "a group"
  var GROUP_AT = 3;
  var NEXT_GAP_MS = 550;
  var BUSY_MS = 1000;       // another toast (perhaps an Undo) or a menu is open: look again after this
  var APPT_POLL_MS = 60000;
  var MAX_CHARS = 160;

  /* Pure parts, tested under node (tests/js/test_status_line.js). */

  // The inbox items that are new notices to show. `seen` collects every id met, so each item is judged once.
  function pickNew(items, seen, viewingSid) {
    var out = [];
    (items || []).forEach(function (x) {
      if (!x || x.id == null) return;
      var id = String(x.id);
      if (seen.has(id)) return;
      seen.add(id);
      if (x.read || x.filtered || x.hidden) return;                              // rule 1
      if (viewingSid && x.session_id && String(x.session_id) === String(viewingSid)) return;   // rule 2
      out.push(x);
    });
    return out;
  }

  // The notice shown when the app opens: the newest one that is unread, unfiltered, not the chat on screen, and newer
  // than the newest one the owner has seen.
  function latestUnread(items, sinceTs, viewingSid) {
    var best = null;
    (items || []).forEach(function (x) {
      if (!x || x.id == null || x.read || x.filtered || x.hidden) return;
      if (viewingSid && x.session_id && String(x.session_id) === String(viewingSid)) return;
      var ts = Number(x.ts) || 0;
      if (ts <= (Number(sinceTs) || 0)) return;
      if (!best || ts > (Number(best.ts) || 0)) best = x;
    });
    return best;
  }

  // What to show next from the waiting queue (it is emptied as it is shown). Rule 3: three or more become one line.
  function plan(queue) {
    if (!queue || !queue.length) return null;
    if (queue.length >= GROUP_AT) return { kind: "group", items: queue.splice(0, queue.length) };
    return { kind: "one", items: [queue.shift()] };
  }

  // The server's "the AI is not connected" notice: the same cause as the AI warning strip (console.js).
  function isAiNotice(x) { return x.source === "engine" && x.level === "urgent"; }

  // Whole minutes left until an appointment starts (rounded up, so "in 1 min" until the very start).
  function minutesLeft(startTs, nowMs) {
    return Math.max(0, Math.ceil((Number(startTs) * 1000 - nowMs) / 60000));
  }

  // The appointments to tell about: those that have not started yet, soonest first.
  function upcoming(items, nowMs) {
    return (items || []).filter(function (x) { return x && Number(x.start_ts) * 1000 > nowMs; })
      .sort(function (a, b) { return a.start_ts - b.start_ts; });
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { pickNew: pickNew, latestUnread: latestUnread, plan: plan, minutesLeft: minutesLeft, upcoming: upcoming,
      GROUP_AT: GROUP_AT };
  }
  if (typeof document === "undefined") return;

  function t(key, vars) { return window.t ? window.t(key, vars) : key; }
  function inbox() { return window.JavisInbox || {}; }
  function inboxItems() { return (inbox().items && inbox().items()) || []; }
  function bellOpen() { return !!(inbox().isOpen && inbox().isOpen()); }

  // The chat the owner is looking at right now: the open session, only while the chat is on screen.
  function viewingSid() {
    if (document.hidden) return "";
    try {
      var nav = window.Alpine && window.Alpine.store("nav");
      if (nav && nav.active && nav.active !== "home" && nav.active !== "chat") return "";
    } catch (e) {}
    try { return (window.JavisSessions && window.JavisSessions.current()) || ""; } catch (e) { return ""; }
  }

  // Is the owner here: this tab on screen and its window in front?
  function away() {
    if (document.hidden) return true;
    try { return typeof document.hasFocus === "function" && !document.hasFocus(); } catch (e) { return false; }
  }

  var SEEN_KEY = "javis.statusLine.seenTs";   // the ts of the newest notice seen
  var seenTs = 0;
  try { seenTs = Number(localStorage.getItem(SEEN_KEY)) || 0; } catch (e) {}
  function markSeen(items) {
    var m = seenTs;
    (items || []).forEach(function (x) { var ts = Number(x && x.ts) || 0; if (ts > m) m = ts; });
    if (m <= seenTs) return;
    seenTs = m;
    try { localStorage.setItem(SEEN_KEY, String(m)); } catch (e) {}
  }
  function wasSeen(x) { var ts = Number(x && x.ts) || 0; return ts > 0 && ts <= seenTs; }

  // The AI notices the strip covered, by id (seenTs would also silence older ones still waiting). They stay unread in
  // the inbox, and are not floated after a reload either: once the AI is back, what they say is no longer true.
  var COVERED_KEY = "javis.statusLine.covered", covered = [];
  try { covered = [].concat(JSON.parse(localStorage.getItem(COVERED_KEY)) || []); } catch (e) {}
  function isCovered(x) { return covered.indexOf(String(x.id)) >= 0; }
  function underStrip(x) {
    if (isCovered(x)) return true;   // also when the strip has gone since
    if (!isAiNotice(x) || !window.JavisAiHealth || !window.JavisAiHealth.down()) return false;
    covered = covered.concat(String(x.id)).slice(-20);
    try { localStorage.setItem(COVERED_KEY, JSON.stringify(covered)); } catch (e) {}
    return true;
  }

  var seen = new Set(), primed = false, queue = [], timer = null;
  function pumpIn(ms) { clearTimeout(timer); timer = setTimeout(pump, ms); }
  function isApptNotice(x) { return x.source === "mytask" && /^appt:/.test(String(x.dedup || "")); }

  function onInbox(ev) {
    var items = (ev && ev.detail && ev.detail.items) || [], fresh;
    if (primed) fresh = pickNew(items, seen, viewingSid());
    else {
      // The first load learns what is already there and shows the newest notice not seen yet.
      primed = true;
      items.forEach(function (x) { if (x && x.id != null) seen.add(String(x.id)); });
      fresh = [latestUnread(items.filter(function (x) { return x && !isApptNotice(x) && !isCovered(x); }), seenTs, viewingSid())].filter(Boolean);
    }
    if (fresh.some(isApptNotice)) pollAppt();
    add(fresh.filter(function (x) { return !isApptNotice(x) && !isAiNotice(x); }));
    // It can arrive before the next health poll: ask first, so it is not floated over a strip about to appear.
    var cause = fresh.filter(isAiNotice), health = window.JavisAiHealth;
    if (cause.length) Promise.resolve(health && health.check()).then(function () { add(cause); });
  }
  function add(fresh) {
    fresh = fresh.filter(function (x) { return !underStrip(x); });   // the strip already says it
    if (!fresh.length) return;
    if (bellOpen()) { markSeen(fresh); return; }   // right there in the open list
    // Oldest first, so they show in the order they came.
    queue = queue.concat(fresh.sort(function (a, b) { return (a.ts || 0) - (b.ts || 0); }));
    pumpIn(GATHER_MS);
  }

  // A menu or a list is open: a notice would lie over it.
  function overlaid() {
    return (window.JavisShell && window.JavisShell.menuOpen()) || bellOpen() || !!document.querySelector(".goto-scrim, .bp-pop.open");
  }
  function pump() {
    if (!queue.length || away()) return;   // away: presence() comes back here
    // A toast is written once: it waits for the words of its button too.
    if ((window.JavisI18n && !window.JavisI18n.ready()) || window.JavisUiKit.toastOpen() || overlaid()) { pumpIn(BUSY_MS); return; }
    // Judged again at show time: the tab may have been hidden when they came (rule 2 could not apply), the owner may have
    // read them since, an appointment may have started.
    var vs = viewingSid(), have = inboxItems();
    queue = queue.filter(function (x) {
      if (x.still) return x.still();
      if (underStrip(x)) return false;   // the strip came up while it waited
      var now = have.filter(function (y) { return String(y.id) === String(x.id); })[0];
      return !(now && now.read) && !wasSeen(x) && !(vs && x.session_id && String(x.session_id) === String(vs));
    });
    // News with its own place to open never goes into a group, which opens the bell.
    var own = queue.filter(function (x) { return x.still; })[0], p = own ? { kind: "one", items: [own] } : plan(queue);
    if (own) queue = queue.filter(function (x) { return x !== own; });
    if (p) show(p);
  }

  function lines(x) {
    return inbox().lines ? inbox().lines(x) : { title: String(x.title || ""), sub: String(x.summary || "") };
  }
  function textOf(p) {
    var s;
    if (p.kind === "group") {
      s = t("sl.more", { count: p.items.length }) + " " + p.items.map(function (x) { return lines(x).title; }).join(", ");
    } else if (p.items[0].still) {
      var own = p.items[0].text;
      s = typeof own === "function" ? own() : own;
    } else {
      var l = lines(p.items[0]);
      s = l.title + (l.sub ? ": " + l.sub : "");
    }
    return s.length > MAX_CHARS ? s.slice(0, MAX_CHARS - 3) + "..." : s;
  }
  var showing = false;   // the toast on screen is ours
  function show(p) {
    if (p.items[0].shown) p.items[0].shown();
    window.JavisUiKit.toast(textOf(p), { action: { label: t("sl.open"), run: function () { openIt(p); } },
      onEnd: function (why) {
        showing = false;
        // Its time ran out with nobody here, or another toast took its place: it waits for its turn again.
        if (why === "replaced" || (why === "time" && away())) queue = p.items.concat(queue);
        else markSeen(p.items);
        pumpIn(NEXT_GAP_MS);
      } });
    showing = true;
  }
  function openIt(p) {
    var box = inbox(), x = p.items[0];
    if (p.kind === "group") { if (box.open) box.open(); }
    else if (x.open) x.open();
    else if (box.openItem) box.openItem(x.id);
  }

  // News that is not in the inbox: {id, text (or a function), open(), still(): is it true at the moment it would show,
  // shown(): called when it does}. It waits for its turn like the rest.
  function tell(x) { queue.push(x); pumpIn(GATHER_MS); }

  // background-strip.js, after each answer of the server: `count` jobs of the brain `where` only wait, because
  // self-driving is off. People read that as "it is running", so each such stall is told once: not again while jobs of
  // that brain keep waiting, here or after a reload, and again after it was back to zero.
  var STALL_KEY = "javis.stallTold.";   // + brain
  var stalled = { brain: "", count: 0 }, waiting = "";   // the last answer; the brain whose toast is in the queue
  function saidOnPage() { try { return ["tasks", "today"].indexOf(window.Alpine.store("nav").active) >= 0; } catch (e) { return false; } }
  function stall(where, count) {
    var key = STALL_KEY + where, told = "";
    stalled = { brain: where, count: count };
    try {
      if (!count) localStorage.removeItem(key);
      told = localStorage.getItem(key);
    } catch (e) {}
    if (!count || told || waiting === where) return;
    var done = function () { waiting = ""; try { localStorage.setItem(key, "1"); } catch (e) {} };
    if (saidOnPage()) { done(); return; }   // these pages say it themselves
    waiting = where;
    window.JavisStatusLine.tell({ id: "stall:" + where,
      text: function () { return t("nv.orch.waiting", { n: stalled.count }); },
      open: function () { window.JavisShell.openTab("tasks"); },
      still: function () {
        var yes = stalled.brain === where && stalled.count > 0 && !saidOnPage();
        if (!yes) waiting = "";
        return yes;
      },
      shown: done });
  }

  // Appointments inside their reminder window.
  function pollAppt() {
    fetch("/my-tasks/next", { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        upcoming(d && d.ok && d.items, Date.now()).forEach(function (a) {
          var id = "appt:" + a.id + ":" + a.start_ts;
          if (seen.has(id)) return;
          seen.add(id);
          tell({ id: id,
            text: function () {
              var left = minutesLeft(a.start_ts, Date.now());
              return a.title + ": " + a.time + " \u00b7 " + (left > 0 ? t("sl.left_min", { n: left }) : t("sl.left_now"));
            },
            open: function () { if (inbox().openTask) inbox().openTask(a.id, a.brain_ui || ""); },
            still: function () { return a.start_ts * 1000 > Date.now(); } });
        });
      })
      .catch(function () {});
  }

  // The bell redrew (notifications.js): open, it shows every notice, so they are all seen. Or a menu or a list has opened
  // (app-shell.js, go-to.js, brain-picker.js): a notice on screen goes back to the queue.
  function sync() {
    if (bellOpen()) markSeen(inboxItems());
    if (showing && overlaid()) window.JavisUiKit.endToast("replaced");
  }

  function init() {
    // The owner's page only: the appointments are the owner's, and a member has the dot on the picture and the bell.
    if (window.JavisAccount && window.JavisAccount.member()) return;
    // This file loads lazily (nap-cham.js), often after the inbox's first load: learn what is already there.
    var have = inbox().items && inbox().items();   // null: not loaded yet
    if (have) onInbox({ detail: { items: have } });
    window.addEventListener("javis:inbox", onInbox);
    function presence() { if (!away()) pumpIn(GATHER_MS); }
    document.addEventListener("visibilitychange", function () { if (!document.hidden) pollAppt(); presence(); });
    window.addEventListener("focus", presence);
    pollAppt();
    setInterval(function () { if (!document.hidden) pollAppt(); }, APPT_POLL_MS);
  }

  window.JavisStatusLine = { sync: sync, tell: tell, stall: stall };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
