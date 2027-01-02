/* The approval card of a workflow that waits for the owner: what runs once approved, and what it was given. The Today page,
 * a workflow's chat (workspace.js) use it. Styles: workflow-approval.css.
 *
 *   load(query)          the waits of {run_id} or {session_id} in {brain}: a list, never null; throws when it cannot be read
 *   bodyHtml(w)          the step, its question, its tool and what the step before made
 *   buttonsHtml(w, busy, main) Approve and Stop; a run that cannot go on has Stop only. They carry data-wfa and data-run.
 *                        main: the first one is the main button (the Today page gives that to one card itself)
 *   jobHtml(brain, wait) the same for the card of a Kanban job whose workflow waits (`wait`: agent_jobs.ask_of), with an
 *                        Approve button that answers the job through the card's own box. Filled in once it has been read
 *   jobAskHtml(brain, ask) what the card of a Kanban job adds to its question (agent_jobs.ask_of): the above, or the button
 *                        that runs the workflow again when that is the question
 *   decide(w, what)      what: "approve" | "stop". {ok} or {ok: false, late, error}. late: it was decided already
 *
 * A wait is known by its run, so two runs of one chat and a run without a chat are never mixed up. Its code is kept in the
 * object `load` gave and goes back with the decision. It is not shown and not stored. Approving cannot be undone.
 */
(function () {
  "use strict";
  function t(key, vars) { return window.t(key, vars); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }

  async function load(q) {
    var url = "/workflows/approval?brain=" + encodeURIComponent(q.brain || "brain") +
      (q.wait ? "&wait=" + encodeURIComponent(q.wait) : q.run_id ? "&run_id=" + encodeURIComponent(q.run_id) : "&session_id=" + encodeURIComponent(q.session_id || ""));
    var r = await fetch(url, { cache: "no-store" }), j = r.ok ? await r.json() : null;
    if (!j || !j.ok) throw new Error("HTTP " + r.status);
    return j.waiting || [];
  }

  function part(label, text, mono) {
    return text ? '<div class="wfa-part"><span>' + esc(label) + '</span><div class="wfa-text' + (mono ? " wfa-mono" : "") + '" tabindex="0">' + esc(text) + "</div></div>" : "";
  }
  function bodyHtml(w) {
    if (w.problem) return '<div class="wfa"><p>' + esc(t(w.problem === "changed" ? "wfa.changed" : "wfa.gone")) + "</p></div>";
    return '<div class="wfa"><p><b>' + esc(t("wfa.step", { step: w.node })) + "</b>" + (w.prompt ? " " + esc(w.prompt) : "") + "</p>" +
      (w.inputs || []).map(function (x) { return part(w.inputs.length > 1 ? t("wfa.content_of", { step: x.step }) : t("wfa.content"), x.text); }).join("") + part(t("wfa.tool"), w.tool) + part(t("wfa.arguments"), w.arguments, true) +
      '<small>' + esc(t("studio.wait_warn")) + "</small></div>";
  }
  function buttonsHtml(w, busy, main) {
    function btn(what, key, cls) {
      return '<button type="button" class="ws-btn ' + cls + '" data-wfa="' + what + '" data-run="' + esc(w.run_id) + '"' + (busy ? " disabled" : "") + ">" + esc(t(key)) + "</button>";
    }
    return (w.problem ? "" : btn("approve", "studio.approve", main ? "primary " : "")) + btn("stop", "wfa.stop", "");
  }

  // What the jobs on screen ask to approve, by wait. Each is read once; one that could not be read is asked for again.
  var jobs = {}, asking = {};
  function jobButton(key) { return '<div class="wfa-acts"><button type="button" class="ws-btn" data-wfa-job="' + key + '">' + esc(t(key)) + "</button></div>"; }
  function jobInner(w) {
    if (!w.problem) return bodyHtml(w) + jobButton("studio.approve");
    return '<div class="wfa"><p>' + esc(t(w.problem === "changed" ? "wfa.job_changed" : "wfa.job_gone")) + "</p>" +
      ((w.worked || []).length ? "<p>" + esc(t("wfa.worked", { steps: w.worked.join(", ") })) + "</p>" : "") + "</div>" + jobButton("wfa.restart");
  }
  function jobAskHtml(brain, ask) { return !ask ? "" : ask.restart ? '<div class="wfa-job">' + jobButton("wfa.restart") + "</div>" : jobHtml(brain, ask.wait); }
  function jobHtml(brain, wait) {
    if (!wait) return "";
    if (!jobs[wait] && !asking[wait]) {
      asking[wait] = true;
      load({ brain: brain, wait: wait }).then(function (list) { return list[0] ? jobs[wait] = jobInner(list[0]) : ""; }, function () { return "<p>" + esc(t("wfa.unread")) + "</p>"; })
        .then(function (html) {
          delete asking[wait];
          Array.prototype.forEach.call(document.querySelectorAll("[data-wfa-wait]"), function (el) { if (el.dataset.wfaWait === wait) el.innerHTML = html; });
        });
    }
    return '<div class="wfa-job" data-wfa-wait="' + esc(wait) + '">' + (jobs[wait] || "") + "</div>";
  }
  // A button on a job's card is its own words sent through the box of that card, which names the wait it shows.
  document.addEventListener("click", function (e) {
    var b = e.target && e.target.closest && e.target.closest("[data-wfa-job]"), card = b && b.closest("form, li");
    var box = card && card.querySelector("textarea"), send = card && card.querySelector('[data-aj-ask-send], [type="submit"]');
    if (!box || !send || send.disabled) return;
    e.preventDefault();
    box.value = t(b.dataset.wfaJob);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    send.click();
  });

  async function decide(w, what) {
    var fd = new FormData();
    fd.append("run_id", w.run_id); fd.append("node", w.node); fd.append("code", w.code); fd.append("decision", what);
    try {
      var r = await fetch("/workflows/approval", { method: "POST", body: fd });
      var j = await r.json().catch(function () { return {}; });
      if (r.ok && j.ok) return { ok: true };
      return { ok: false, late: r.status === 409 && j.code !== "busy", error: r.status === 403 ? t("wfa.not_here") : t("ajobs.action_err", { e: j.error || "HTTP " + r.status }) };
    } catch (e) { return { ok: false, late: false, error: t("ajobs.net_err") }; }
  }
  function said(w, what) { return t(what === "approve" ? "wfa.approved" : "wfa.stopped", { step: w.node, name: w.name }); }

  window.JavisWorkflowApproval = { load: load, bodyHtml: bodyHtml, buttonsHtml: buttonsHtml, jobHtml: jobHtml, jobAskHtml: jobAskHtml, decide: decide, said: said };
})();
