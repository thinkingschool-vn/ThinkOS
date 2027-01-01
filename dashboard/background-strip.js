/* background-strip.js - how much work runs in the background, for the voice and the orb, and a word when it does not run.
 *
 * The voice says "still working on it" while a job it handed over runs (app.js, setVoiceJobs), and the orb of the graph
 * page shows that something works. Both counts come from GET /background, the server's own list, never from a guess in
 * the browser. Nothing is drawn here since 2027-01-02: the line in the old top bar went away with that bar, the Tasks
 * page lists what runs and what waits, and each chat shows its own jobs (chat-viec.js).
 */
(function () {
  "use strict";

  var POLL_LIVE_MS = 6000;     // something runs: the voice has to know soon when it ends
  var POLL_QUIET_MS = 20000;
  var POLL_HIDDEN_MS = 60000;  // a hidden tab asks at once when it comes back
  var timer = null, inflight = false, running = 0;

  function chatId() {
    try { var s = window.JavisSessions.current(); return s ? "web:" + s : ""; } catch (e) { return ""; }
  }
  function brain() {
    try { return window.JavisSessions.brain() || "brain"; } catch (e) { return "brain"; }
  }
  function tell(d, where) {
    // Jobs that only wait because self-driving is off: status-line.js says it once.
    if (window.JavisNapCham) window.JavisNapCham.cho("statusline").then(function () {
      if (window.JavisStatusLine) window.JavisStatusLine.stall(where, Number(d.stalled_count) || 0);
    });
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
