/* background-strip.js - how much work runs in the background, for the voice and the orb, and a word when it does not run.
 *
 * The voice says "still working on it" while a job it handed over runs (app.js, setVoiceJobs), and the orb of the graph
 * page shows that something works. Both counts come from GET /background, the server's own list, never from a guess in
 * the browser. Nothing is drawn here since 2027-01-02: the line in the old top bar went away with that bar, the Tasks
 * page lists what runs and what waits, and each chat shows its own jobs (chat-viec.js).
 *
 * Jobs handed over while self-driving is off only wait, which people read as "it is running". Until the Today page says
 * so, each such stall is told once, as a toast that leads to Công việc: not again while jobs of that brain keep waiting,
 * on this page or after a reload, and again once the number has been back to zero.
 */
(function () {
  "use strict";

  var POLL_LIVE_MS = 6000;     // something runs: the voice has to know soon when it ends
  var POLL_QUIET_MS = 20000;
  var POLL_HIDDEN_MS = 60000;  // a hidden tab asks at once when it comes back
  var STALL_KEY = "javis.stallTold.";   // + brain: its stall has been told
  var timer = null, inflight = false, running = 0;
  var stalled = { brain: "", count: 0 }, queued = "";   // the last answer; the brain whose toast waits for its turn

  function chatId() {
    try { var s = window.JavisSessions.current(); return s ? "web:" + s : ""; } catch (e) { return ""; }
  }
  function brain() {
    try { return window.JavisSessions.brain() || "brain"; } catch (e) { return "brain"; }
  }
  function read(key) { try { return localStorage.getItem(key) || ""; } catch (e) { return ""; } }
  function onTasks() { try { return window.Alpine.store("nav").active === "tasks"; } catch (e) { return false; } }
  function tellStall(where, count) {
    var key = STALL_KEY + where;
    stalled = { brain: where, count: count };
    if (!count) { try { localStorage.removeItem(key); } catch (e) {} return; }
    if (read(key) || queued === where || !window.JavisNapCham) return;
    var told = function () { queued = ""; try { localStorage.setItem(key, "1"); } catch (e) {} };
    if (onTasks()) { told(); return; }   // that page says it itself
    queued = where;
    window.JavisNapCham.cho("statusline").then(function () {
      if (!window.JavisStatusLine) { queued = ""; return; }   // the file did not load: the next answer tries again
      window.JavisStatusLine.tell({ id: "stall:" + where,
        text: function () { return window.t("nv.orch.waiting", { n: stalled.count }); },
        open: function () { window.JavisShell.openTab("tasks"); },
        still: function () {
          var yes = stalled.brain === where && stalled.count > 0 && !onTasks();
          if (!yes) queued = "";
          return yes;
        },
        shown: told });
    });
  }
  function tell(d, where) {
    tellStall(where, Number(d.stalled_count) || 0);
    running = Number(d.running_count) || 0;
    var orb = window.JavisOrb;
    if (!orb) return;
    orb.setBackground(running);
    if (orb.setVoiceJobs) orb.setVoiceJobs(Number(d.voice_count) || 0);
  }

  function refresh() {
    if (inflight) return Promise.resolve();
    inflight = true;
    var where = brain();
    return fetch("/background?brain=" + encodeURIComponent(where) + "&chat_id=" + encodeURIComponent(chatId()), { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d && d.ok) tell(d, where); })
      .catch(function () { /* offline: the last counts stand */ })
      .then(function () { inflight = false; });
  }
  function tick() {
    clearTimeout(timer);
    refresh().then(function () {
      clearTimeout(timer);
      timer = setTimeout(tick, document.hidden ? POLL_HIDDEN_MS : running ? POLL_LIVE_MS : POLL_QUIET_MS);
    });
  }

  document.addEventListener("visibilitychange", function () { if (!document.hidden) tick(); });
  tick();
  // reset: another chat was opened, so the voice's count is another one.
  window.JavisBackground = { refresh: refresh, reset: refresh };
})();
