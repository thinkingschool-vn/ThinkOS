/* page-rights.js - the one form for the rights and the limit of a person or a team. It saves as a whole; when somebody
   else changed the same rights meanwhile, what was typed is laid over the new state and nothing is saved until it has
   been looked at again. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;
  var FILTER_FROM = 8;        // a search box only over lists longer than this

  function placeOf(kind, id) {
    return kind === "team" ? P.S.state.teams[id] : P.S.state.people.find(function (p) { return p.id === id; });
  }

  // `at` "limit": opened for the limit, so the focus goes there.
  function openRights(kind, id, at) {
    var place = placeOf(kind, id);
    var form = { kind: kind, id: id, place: place, rev: P.S.state.rev, base: P.draftOf(place.grants, place.spend_usd), yes: {} };
    form.draft = Object.assign({}, form.base);
    form.limitText = P.limitInput(form.draft.limit, P.lang());
    form.dlg = P.dialog({
      title: w("rights_title", { name: place.name }), wide: true, body: parts(form),
      action: { label: w("save"), run: function () { return save(form); } },
      mayClose: function (dlg) {
        if (form.leaving || !P.differs(form.base, form.draft)) return true;
        form.leaving = true;          // asked once; Escape again closes
        dlg.say(P.note("warn", w("unsaved"), el("div", { class: "st-actions" },
          P.button(w("keep_editing"), "", function () { form.leaving = false; dlg.say(""); }),
          P.button(w("drop_changes"), "danger", dlg.close))));
        return false;
      },
    });
    if (at === "limit") form.limitPart.querySelector("input:checked").focus();
  }

  function set(form, key, value) {
    form.draft = Object.assign({}, form.draft);
    if (value === undefined) delete form.draft[key]; else form.draft[key] = value;
    form.leaving = false;
  }

  function parts(form) {
    form.given = form.kind === "person" ? P.givenByTeams(form.place, P.ctx()) : {};
    return [
      section(w("grp_brains"), levelRows(form, "brain", P.S.options.brains.map(function (b) { return { id: b.name, label: b.label }; }), form.place.grants.brains)),
      section(w("grp_connections"), levelRows(form, "conn", P.S.options.connections.map(function (c) {
        return { id: c.id, label: c.label, meta: c.enabled ? "" : w("conn_off") };
      }), form.place.grants.connections)),
      section(w("grp_ai"), accounts(form)),
      section(w("grp_more"), [
        P.choice(w("grp_background"), [["", w("level_none")]].concat(P.BACKGROUND_LEVELS.map(function (l) { return [l, w("background_" + l)]; })),
          form.draft.background, function (v) { set(form, "background", v); }),
        anyway(form, "background"),
        el("fieldset", { class: "st-group" }, el("legend", {}, w("channels")), Object.keys(P.CHANNELS).map(function (c) {
          return P.check(P.CHANNELS[c], !!form.draft["channel:" + c], function (on) { set(form, "channel:" + c, on || undefined); }, anywayText(form, "channel:" + c));
        })),
      ]),
      form.limitPart = section(w("limit"), P.limitField(form.draft.limit, form.limitText, form.kind === "team" ? w("limit_next_team") : w("limit_next_person"),
        function (value, text) { set(form, "limit", value); form.limitText = text; }, function (f) { form.limitField = f; }, form.given.limit ? w("limit_anyway", { given: form.given.limit }) : "")),
    ];
  }
  // A right of their own is added to what their teams give: said here, so "none" is not read as "has nothing".
  function anywayText(form, key) { return form.given[key] ? w("anyway", { given: form.given[key] }) : ""; }
  function anyway(form, key) { var text = anywayText(form, key); return text ? el("p", { class: "st-hint" }, text) : null; }
  function section(title, content) { return el("section", { class: "st-part" }, el("h3", {}, title), content); }

  // ---- brains and connections: one line each with its levels ----

  function levelRows(form, kind, known, given) {
    var levels = kind === "brain" ? P.BRAIN_LEVELS : P.CONNECTION_LEVELS, word = kind === "brain" ? "brain_" : "connection_";
    var gone = Object.keys(given).filter(function (id) { return !known.some(function (k) { return k.id === id; }) && P.has(form.draft, kind + ":" + id); });
    if (!known.length && !gone.length) return P.empty(w(kind === "brain" ? "brains_none" : "connections_none"));
    return filtered(known, function (item) {
      var key = kind + ":" + item.id, warning = el("div", {}), company = P.S.state.company_brain;
      var all = kind === "brain" && company && company.name === item.id;
      // Everybody sees the company brain: for it, "nothing of their own" is called by what it means.
      var items = levels.map(function (l) { return [l, w(word + l)]; });
      if (!(all && form.draft[key] === "view")) items = all ? [["", w("brain_view")], items[1]] : [["", w("level_none")]].concat(items);
      function warn() {
        P.fill(warning, kind === "brain" && !all && form.draft[key] && !form.base[key]
          ? P.note("warn", w(form.kind === "team" ? "warn_brain_team" : "warn_brain", { name: item.label })) : null);
      }
      warn();
      return el("div", { class: "st-level" },
        P.choice(item.label, items, form.draft[key] || "", function (v) { set(form, key, v || undefined); warn(); }),
        all ? el("p", { class: "st-hint" }, w("brain_for_all")) : item.meta ? el("p", { class: "st-hint" }, item.meta) : null,
        anyway(form, key), warning);
    }, gone.map(function (id) { return goneRow(given[id].label, form, kind + ":" + id); }));
  }
  function goneRow(label, form, key) {
    var row = el("div", { class: "st-level st-level-gone" }, el("span", {}, label, el("span", { class: "st-gone" }, P.icon("warn"), w("gone"))),
      P.button(w("take_away"), "", function () {
        set(form, key, undefined);
        var next = row.nextElementSibling || row.previousElementSibling, target = next && next.querySelector("input, button");
        row.remove();
        if (target) target.focus();
      }, { "aria-label": w("take_away_x", { name: label }) }));
    return row;
  }
  function filtered(items, draw, first) {
    var rows = items.map(function (item) { return { text: item.label.toLowerCase(), node: draw(item) }; });
    var box = items.length > FILTER_FROM ? P.input({ "aria-label": w("filter"), placeholder: w("filter"), on: { input: function () {
      var q = box.value.trim().toLowerCase();
      rows.forEach(function (r) { r.node.hidden = r.text.indexOf(q) < 0; });
    } } }) : null;
    return [box ? el("div", { class: "st-search" }, box) : null, first, rows.map(function (r) { return r.node; })];
  }

  // ---- AI accounts, and the models of each card that has one ----

  function accounts(form) {
    var known = P.S.options.ai_accounts, models = el("div", {});
    var gone = form.place.grants.ai_accounts.filter(function (a) {
      return P.has(form.draft, "ai:" + P.accountKey(a)) && !known.some(function (k) { return P.accountKey(k) === P.accountKey(a); });
    });
    if (!known.length && !gone.length) return P.empty(w("ai_none"));
    drawModels(form, models);
    return [
      gone.map(function (a) { return goneRow(a.label || P.providerName(a.provider), form, "ai:" + P.accountKey(a)); }),
      known.map(function (a) {
        var id = P.accountKey(a), key = "ai:" + id, yes = el("div", {});
        function ask() {
          P.fill(yes, P.newPlans(form.base, form.draft, { ai_accounts: known }).indexOf(id) < 0 ? null
            : P.note("warn", w("warn_plan"), P.check(w("plan_yes"), !!form.yes[id], function (on) { form.yes[id] = on; })));
        }
        ask();
        return el("div", {}, P.check(a.label || P.providerName(a.provider), !!form.draft[key], function (on) {
          set(form, key, on || undefined);
          form.yes[id] = false;
          ask();
          drawModels(form, models);
        }, P.providerName(a.provider) + " · " + w(a.kind === "plan" ? "kind_plan" : "kind_api") + (a.signed_in ? "" : " · " + w("signed_out"))),
          el("div", { class: "st-under-tick" }, anyway(form, key)), yes);
      }),
      models,
    ];
  }

  function drawModels(form, box) {
    var cards = [];
    Object.keys(form.draft).forEach(function (key) {
      var card = key.indexOf("ai:") === 0 ? P.accountOf(key.slice(3)).provider : "";
      if (card && cards.indexOf(card) < 0) cards.push(card);
    });
    P.fill(box, cards.sort().map(function (card) { return cardModels(form, card); }));
  }
  function cardModels(form, card) {
    var key = "models:" + card, names = (P.S.options.models[card] || []).slice(), some = el("div", {});
    (form.draft[key] || []).forEach(function (n) { if (names.indexOf(n) < 0) names.push(n); });
    function draw() {
      var chosen = form.draft[key];
      P.fill(some, !chosen ? null : !names.length ? el("p", { class: "st-hint" }, w("models_unknown", { card: P.providerName(card) }))
        : [el("div", { class: "st-models" }, filtered(names.map(function (n) { return { label: n }; }), function (item) {
          return P.check(item.label, chosen.indexOf(item.label) >= 0, function (on) {
            var now = form.draft[key].filter(function (n) { return n !== item.label; });
            set(form, key, on ? now.concat([item.label]) : now);
          }, P.isUnpriced(P.S.options, card, item.label) ? w("model_unpriced") : "");
        })), el("p", { class: "st-hint" }, w("models_more", { card: P.providerName(card) }))]);
    }
    draw();
    return el("div", { class: "st-card-models" }, P.choice(w("models_of", { card: P.providerName(card) }),
      [["all", w("models_all")], ["some", w("models_some")]], form.draft[key] ? "some" : "all", function (v) {
        set(form, key, v === "some" ? [] : undefined);
        draw();
      }), some);
  }

  // ---- saving ----

  function problem(form) {
    var body = P.bodyOf(form.draft), cards = body.grants.ai_accounts.map(function (a) { return a.provider; });
    var bare = Object.keys(body.grants.models).find(function (card) { return !body.grants.models[card].length && cards.indexOf(card) >= 0; });
    if (bare) return w("models_needed", { card: P.providerName(bare) });
    if (P.newPlans(form.base, form.draft, P.S.options).some(function (id) { return !form.yes[id]; })) return w("plan_needed");
    return "";
  }

  function save(form) {
    if (!form.limitField.ok()) return false;
    var bad = problem(form);
    if (bad) { form.dlg.say(bad); return false; }
    if (!P.differs(form.base, form.draft)) return true;
    var body = Object.assign({ rev: form.rev, id: form.id }, P.bodyOf(form.draft));
    if (P.newPlans(form.base, form.draft, P.S.options).length) body.confirm_plan = true;
    return P.act(form.kind === "team" ? "api/team" : "api/person", body).then(function (r) {
      if (r.ok) { P.saved(r); return P.reload().then(function () { return true; }); }
      if (r.code === "stale") return again(form);
      form.dlg.say(r.error);
      return false;
    });
  }
  // The state is new by now (P.act loaded it): draw the form again with both changes in it.
  function again(form) {
    var place = placeOf(form.kind, form.id);
    if (!place || !P.S.options) {
      form.dlg.say(w(form.kind === "team" ? "team_gone" : "person_gone"));
      return false;
    }
    var now = P.draftOf(place.grants, place.spend_usd);
    form.draft = P.mergeDraft(form.base, form.draft, now, P.S.options);
    form.base = now;
    form.rev = P.S.state.rev;
    form.place = place;
    form.limitText = P.limitInput(form.draft.limit, P.lang());
    form.dlg.body(parts(form));
    form.dlg.say(P.note("warn", w("stale_kept")));
    return false;
  }

  // ---- a daily limit, here and in the settings ----

  // `next`: what an empty limit means, "" where there has to be one. onChange(value, text), and `take` gets {ok()}, which
  // says what is wrong with a number that is not one. `also`: a line of its own under the choices.
  function limitField(value, text, next, onChange, take, also) {
    var kind = value === null ? "next" : P.isOpen(value) ? "open" : "usd";
    var usd = P.field(w("limit_usd"), P.input({ inputmode: "decimal", value: text, on: { input: function () { usd.say(""); tell(); } } }));
    var items = [["usd", w("limit_number")], ["open", w("limit_open")]];
    if (next) items.unshift(["next", next]);
    function read() { return kind === "next" ? null : kind === "open" ? P.UNLIMITED : P.parseLimit(usd.input.value); }
    function tell() { onChange(kind === "usd" && read() === null ? undefined : read(), usd.input.value); }
    function show() { usd.node.hidden = kind !== "usd"; }
    show();
    take({ ok: function () {
      if (kind !== "usd" || read() !== null) return true;
      usd.say(w("limit_bad"));
      usd.input.focus();
      return false;
    } });
    return [P.radios(w("limit_per_day"), items, kind, function (v) { kind = v; show(); tell(); if (v === "usd") usd.input.focus(); }),
      usd.node, also ? el("p", { class: "st-hint" }, also) : null, el("p", { class: "st-hint" }, w("warn_limit"))];
  }

  Object.assign(P, { openRights: openRights, limitField: limitField });
})(window);
