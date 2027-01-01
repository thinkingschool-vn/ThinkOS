/* page-setup.js - the company brain, chosen before anything else, and the settings tab. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;

  function newBrain(name) {
    var form = new FormData();
    form.append("name", name);
    return P.request("/brains/new", { method: "POST", body: form }, true);
  }

  // Make a new, empty brain (suggested) or take one that exists. Gives {node, save(say)}: save resolves to true once the
  // company brain is set. `kept`: the brain that is the company brain now.
  function brainForm(kept) {
    var brains = P.S.options.brains, rev = P.S.state.rev, how = "new", chosen = "", made = "";
    var name = P.field(w("brain_new_name"), P.input({ maxlength: 60, value: w("brain_new_default"), on: { input: function () { name.say(""); } } }), w("brain_new_hint"));
    var rest = el("div", {}), warning = el("div", {});
    function warn() {
      var brain = brains.find(function (b) { return b.name === chosen; });
      P.fill(warning, brain ? P.note("warn", w("warn_company", { name: brain.label })) : null);
    }
    function draw() {
      P.fill(rest, how === "new" ? name.node : [P.radios(w("brain_which"), brains.map(function (b) {
        return [b.name, b.label, b.name === kept ? w("brain_now") : ""];
      }), chosen, function (v) { chosen = v; warn(); }), warning]);
      warn();
    }
    draw();
    function take(brain) {
      return P.act("api/setup", { rev: rev, company_brain: brain }).then(function (r) {
        if (r.code === "stale" && P.S.state && P.S.options) {       // the list of now, with what was chosen here
          rev = P.S.state.rev;
          brains = P.S.options.brains;
          kept = P.S.state.company_brain ? P.S.state.company_brain.name : "";
          if (!brains.some(function (b) { return b.name === chosen; })) chosen = "";
          draw();
          return Object.assign({}, r, { error: w("stale_kept") });
        }
        if (r.ok && r.private_brains_elsewhere) P.notice("info", w("brains_elsewhere", { n: r.private_brains_elsewhere }));
        return r;
      });
    }
    return {
      node: el("div", {}, brains.length ? P.radios(w("brain_how"), [["new", w("brain_make"), w("brain_make_hint")], ["old", w("brain_take")]], how,
        function (v) { how = v; draw(); }) : null, rest),
      save: function (say) {
        if (how === "old") {
          if (!chosen) { say(w("brain_needed")); return Promise.resolve(false); }
          return take(chosen).then(function (r) { if (!r.ok) say(r.error); return r.ok; });
        }
        var typed = name.input.value.trim();
        if (!typed) { name.say(w("name_empty")); name.input.focus(); return Promise.resolve(false); }
        return (made ? Promise.resolve({ ok: true, name: made }) : newBrain(typed)).then(function (r) {
          if (!r.ok) { name.say(r.error); name.input.focus(); return false; }
          made = r.name;          // pressed again after the second step failed: it is there already
          P.reloadBrains(root);
          name.input.disabled = true;
          return take(made).then(function (s) { if (!s.ok) say(s.error); return s.ok; });
        });
      },
    };
  }

  // The whole page while there is no company brain and nobody in it yet.
  function firstUse() { return P.keep("first", makeFirstUse); }
  function makeFirstUse() {
    var form = brainForm(""), says = el("div", {}), busy = false;
    // The page may show something else by now: then the words stand above it.
    function tell(text) { if (form.node.isConnected) P.fill(says, P.note("error", text)); else P.notice("warn", text); }
    var go = P.button(w("setup_go"), "pri", function () {
      if (busy) return;
      hold(true);
      P.fill(says);
      form.save(tell).then(function (ok) {
        hold(false);
        if (ok) { P.unkeep(); P.reload(); }
      });
    });
    function hold(on) { busy = on; go.disabled = on; go.textContent = w(on ? "working" : "setup_go"); }
    return el("div", { class: "st-first" }, el("h2", {}, w("setup_title")), el("p", {}, w("setup_text")), form.node, says,
      el("div", { class: "st-actions" }, go));
  }

  function needsPassword() {
    return el("div", { class: "st-first" }, el("h2", {}, w("password_title")), el("p", {}, w("password_text")),
      el("div", { class: "st-actions" }, el("a", { class: "uk-btn uk-btn-pri", href: "/#p=settings", target: "_top" }, w("password_go")),
        P.button(w("password_done"), "", function () { P.reload(); })));
  }

  function openBrain() {
    var now = P.S.state.company_brain, form = brainForm(now ? now.name : "");
    P.dialog({ title: w("company_brain"), body: [el("p", { class: "st-hint" }, w("setup_text")), form.node], action: { label: w("save"), run: function (dlg) {
      return form.save(dlg.say).then(function (ok) { return ok && P.reload().then(function () { return true; }); });
    } } });
  }

  function settings() {
    var brain = P.S.state.company_brain;
    return [
      el("section", { class: "st-part" }, el("h2", {}, w("company_brain")),
        el("p", {}, brain ? brain.label : w("brain_not_chosen"), brain && brain.missing ? el("span", { class: "st-gone" }, P.icon("warn"), w("gone")) : null),
        el("p", { class: "st-hint" }, w("company_brain_hint")),
        el("div", { class: "st-actions" }, P.button(w(brain ? "brain_change" : "brain_choose"), "", openBrain, { "data-k": "brain" }))),
      P.keep("limit", commonLimit),
    ];
  }
  function commonLimit() {
    var rev = P.S.state.rev, value = P.S.state.default_spend_usd, field, says = el("div", {});
    var save = P.button(w("save"), "pri", null, { type: "submit" });
    return el("form", { class: "st-part", novalidate: true, on: { submit: function (e) {
        e.preventDefault();
        if (save.disabled || !field.ok()) return;
        save.disabled = true;
        P.fill(says);
        P.act("api/settings", { rev: rev, default_spend_usd: value }).then(function (r) {
          save.disabled = false;
          if (r.code === "stale" && P.S.state) {
            rev = P.S.state.rev;
            P.fill(says, P.note("warn", w("stale_kept"), el("p", {}, w("limit_now", { limit: P.limitText(P.S.state.default_spend_usd, P.lang()) }))));
            if (!says.isConnected) P.notice("warn", w("stale_loaded"));
            return;
          }
          if (!r.ok) { P.fill(says, P.note("error", r.error)); return; }
          P.unkeep();
          P.toast(w("saved"));
          P.reload();
        });
      } } }, el("h2", {}, w("limit_all")), el("p", { class: "st-hint" }, w("limit_all_hint")),
        P.limitField(value, P.limitInput(value, P.lang()), "", function (v) { value = v; }, function (f) { field = f; }),
        says, el("div", { class: "st-actions" }, save));
  }

  Object.assign(P, { firstUse: firstUse, needsPassword: needsPassword, openBrain: openBrain, settings: settings });
})(window);
