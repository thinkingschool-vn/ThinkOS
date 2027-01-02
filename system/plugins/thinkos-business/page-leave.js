/* page-leave.js - letting somebody go: what they have, a clear yes, the result, and going on when it stopped half way. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;
  var STEPS = ["lock", "hand_over", "ai_accounts", "remove"];
  var TITLES_SHOWN = 5;

  // {kind: [titles]} as lines: the kind, how many, and the first names.
  function things(table) {
    return el("ul", { class: "st-things" }, Object.keys(table).map(function (kind) {
      var titles = table[kind], rest = titles.length - TITLES_SHOWN;
      return el("li", {}, el("strong", {}, w("has_" + kind)), " ", titles.length
        ? titles.slice(0, TITLES_SHOWN).join(", ") + (rest > 0 ? " " + w("and_more", { n: rest }) : "") : w("unreadable"));
    }));
  }

  // Somebody whose account is gone already: nothing of theirs is left to look at, only the record to take away.
  function finishLeave(id) {
    P.dialog({ title: w("leave_title", { name: id }), body: [el("p", {}, w("leftover"))],
      action: { label: w("go_on"), kind: "danger", run: function (dlg) { return run(dlg, { id: id, name: id }); } } });
  }

  function openLeave(person) {
    var again = person.leaving;
    var dlg = P.dialog({ title: w("leave_title", { name: person.name }), body: [P.loading(3)], action: null });
    function load() {
      P.get("api/owned?id=" + encodeURIComponent(person.id)).then(function (r) {
        if (!dlg.node.open) return;
        if (!r.ok) { dlg.body(P.failed(r.error, load)); return; }
        showOwned(dlg, person, r, again);
      });
    }
    load();
  }

  function showOwned(dlg, person, owned, again) {
    var work = {}, kinds = Object.keys(owned.items).filter(function (k) { return owned.items[k].count; });
    kinds.forEach(function (k) { work[k] = owned.items[k].titles; });
    var accounts = owned.ai_accounts.map(function (a) { return a.label || P.providerName(a.provider); });
    var typed = P.field(w("leave_type", { name: owned.name }), P.input({ on: { input: function () { dlg.enable(matches()); } } }));
    function matches() { return again || typed.input.value.trim().normalize("NFC") === owned.name.trim().normalize("NFC"); }
    dlg.body(
      el("p", {}, w(again ? "leave_again" : "leave_text")),
      el("h3", {}, w("leave_moves")), kinds.length ? things(work) : el("p", {}, w("leave_nothing")),
      owned.running.length ? P.note("warn", w("leave_running", { titles: owned.running.join(", ") })) : null,
      owned.unreadable.length ? P.note("warn", w("leave_unreadable", { kinds: owned.unreadable.map(function (k) { return w("has_" + k); }).join(", ") })) : null,
      accounts.length ? [el("h3", {}, w("leave_signs_out")), el("p", {}, accounts.join(", "))] : null,
      keeps(owned.private_brains), again ? null : typed.node);
    dlg.foot({ label: w(again ? "go_on" : "do_leave"), kind: "danger", disabled: !again, run: function () { return run(dlg, person); } });
    if (!again) typed.input.focus();
  }
  function keeps(brains) {
    return brains.length ? [el("h3", {}, w("leave_keeps")), el("p", {}, w("leave_brain", { name: brains.map(function (b) { return b.label; }).join(", ") }))] : null;
  }

  function run(dlg, person) {
    return P.act("api/offboard", { id: person.id }).then(function (r) {
      if (!r.ok && !r.stopped_at) {
        dlg.say(r.error);
        return P.reload().then(function () { return false; });
      }
      P.saved(r);
      return P.reload().then(function () {        // drawn once this press is over: until then the buttons belong to it
        return function () { (r.ok ? finished : stopped)(dlg, person, r); };
      });
    });
  }

  function stopped(dlg, person, r) {
    dlg.title(w("leave_stopped", { name: person.name }));
    dlg.body(P.note("warn", r.error),
      el("ol", { class: "st-steps" }, STEPS.map(function (step) {
        var done = r.done.indexOf(step) >= 0, here = r.stopped_at === step;
        return el("li", { class: done ? "st-step-done" : here ? "st-step-here" : "" }, P.icon(done ? "check" : here ? "warn" : "clock"),
          el("span", {}, w("step_" + step), el("span", { class: "st-hint" }, w(done ? "step_is_done" : here ? "step_is_here" : "step_waits"))));
      })),
      Object.keys(r.left).length ? [el("h3", {}, w("leave_left")), things(r.left)] : null);
    ending(dlg, { label: w("go_on"), kind: "danger", run: function () { return run(dlg, person); } }, w("close"));
  }
  function finished(dlg, person, r) {
    dlg.title(w("leave_done", { name: person.name }));
    dlg.body(el("p", {}, w("leave_done_text")), keeps(r.private_brains));
    ending(dlg, null, w("done"));
  }
  function ending(dlg, action, cancel) {
    dlg.foot(action, cancel);
    dlg.node.querySelector(".st-dlg-foot button:last-child").focus();
  }

  Object.assign(P, { openLeave: openLeave, finishLeave: finishLeave });
})(window);
