/* The decisions of a "Needs you" card: answer, send back, keep, approve, allow, retry. They go through the same routes
 * the Tasks page uses, so every surface that draws the card (agent-jobs.js `askHtml`) acts the same way.
 *
 * `create(o)` gives `{ run(job, what) }`, `what` one of send (the text in the card's box: an answer, a redo note or a
 * change request), redo, accept, approve, grant, retry.
 *   brain()             the brain the jobs belong to
 *   ui                  the card state askHtml reads: busy, askErr, askDraft, askBox, askPick (by job id)
 *   draw()              redraws the cards from `ui`
 *   done(job, what, res) once after the server accepted; `what` is the decision taken (answer, fix, change...)
 *   needText(job)       optional: the box needs words, e.g. to put the focus back in it
 *   post, confirm       optional, for tests
 * run() resolves true only when the server accepted. An accepted decision cannot be undone; it is announced with one
 * `javis:agent-jobs-changed`, so every card on screen reads its job again.
 * A job is decided once at a time in this browser tab, whichever surface asks: a second press while the first one is
 * being sent sends nothing, and its card is held until the answer comes.
 *
 * The card's words and its box rules stay in agent-jobs.js (window.JavisAgentJobs), read when a decision runs.
 */
(function () {
  "use strict";

  function card() {
    if (typeof window !== "undefined" && window.JavisAgentJobs) return window.JavisAgentJobs;
    return require("./agent-jobs.js");   // node (test)
  }

  function post(url, fields) {
    var fd = new FormData();
    Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
    return fetch(url, { method: "POST", body: fd })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j2) { return { ok: r.ok && j2.ok !== false, j: j2 }; }); });
  }

  function announce() {
    try { window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed")); } catch (e) { /* node */ }
  }

  // The route and fields of one decision, null when there is nothing to send.
  function request(what, job, ui, text, brain) {
    var id = job.ask.task_id;
    if (what === "answer" && job.ask.via === "answer") return ["/kanban/task/answer", { id: id, answer: text, brain: brain, wait: job.ask.wait || "" }];
    if (what === "answer" || what === "change") return ["/kanban/task/followup", { id: id, text: text, brain: brain }];
    if (what === "fix") return ["/kanban/task/acceptance", { id: id, decision: "fix", note: card().fixNote(job, ui, text), brain: brain }];
    if (what === "accept") return ["/kanban/task/acceptance", { id: id, decision: "accept", brain: brain }];
    if (what === "approve") return ["/kanban/task/move", { id: id, status: "done", brain: brain }];
    if (what === "grant") return ["/kanban/task/grant", { id: id, brain: brain }];
    if (what === "retry") return ["/kanban/task/retry", { id: id, brain: brain }];
    return null;
  }

  var sending = {};   // brain + job id -> the request on its way, whoever sent it

  function create(o) {
    var ui = o.ui;
    var send = o.post || post;
    var ask = o.confirm || function (text) { return typeof confirm !== "function" || confirm(text); };

    function run(job, what) {
      var C = card(), no = Promise.resolve(false);
      var brain = o.brain(), key = brain + "\n" + job.id;
      if (!job.ask || !job.ask.task_id || ui.busy[job.id]) return no;
      if (sending[key]) {
        ui.busy[job.id] = true; o.draw();
        return sending[key].then(function () { delete ui.busy[job.id]; o.draw(); return false; });
      }
      var text = String(ui.askDraft[job.id] || "").trim();
      if (what === "send") what = C.boxOf(job, ui);
      if (what === "redo") { what = "fix"; text = ""; }
      if ((what === "answer" || what === "change") && !text) {
        ui.askErr[job.id] = C.tw("ajobs.ask.need_text"); o.draw();
        if (o.needText) o.needText(job);
        return no;
      }
      if (what === "grant" && !ask(C.tw("kanban.confirm_grant"))) return no;
      var req = request(what, job, ui, text, brain);
      if (!req) return no;
      ui.busy[job.id] = true; delete ui.askErr[job.id]; o.draw();
      var free = function () { delete sending[key]; delete ui.busy[job.id]; };
      return (sending[key] = send(req[0], req[1]).then(function (res) {
        free();
        if (!res.ok) { ui.askErr[job.id] = C.tw("ajobs.action_err", { e: (res.j && res.j.error) || "" }); o.draw(); return false; }
        delete ui.askDraft[job.id]; delete ui.askBox[job.id]; delete ui.askPick[job.id];
        announce();
        o.done(job, what, res);
        return true;
      }, function () { free(); ui.askErr[job.id] = C.tw("ajobs.net_err"); o.draw(); return false; }));
    }
    return { run: run };
  }

  var api = { create: create, post: post };
  if (typeof window !== "undefined") window.JavisAskActions = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
