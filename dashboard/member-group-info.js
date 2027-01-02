/* member-group-info.js - making a group chat and its info panel, for an account that is not the owner (2027-01-02).
   Section 9 of docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

   openCreate(options, done): the form of a manager. `options` is the answer of GET /me/teams/options; done(team_id) once
   the group is there, done("") when it may be there. openInfo(team_id, done): who is in a group, for everybody in it; its
   manager also changes it. done() after every change. The routes are in server/group_manage.py, which decides everything.

   The draft of a manager is only what they want changed, so a group that changes meanwhile is drawn anew under it
   (rebase). After a change that was refused or got no answer the group is read again: what the panel then shows is what
   the server has, and what is still to be saved.

   The rules at the top need no page (tests/js/test_member_group_info.js). Drawing: member-group-panel.js. Lazy group
   "membergroups". No em dash. */
(function (root) {
  "use strict";

  var NEWS_MS = 600, WHO_MAX = 20;       // the server names at most this many of a refusal (group_manage.py)

  // ---- rules ----
  function only(list) { return list && list.length === 1 ? list[0] : null; }
  function teamOf(options, id) { return (options.teams || []).filter(function (x) { return x.business_team === id; })[0] || null; }
  function brainOf(team, id) { return ((team && team.brains) || []).filter(function (b) { return b.id === id; })[0] || null; }
  function without(list, out) { return list.filter(function (x) { return out.indexOf(x) < 0; }); }
  function toggled(list, id, on) { return without(list, [id]).concat(on ? [id] : []); }

  // What a new form has picked already: the team when there is one, its brain when there is one.
  function start(options) {
    var team = only(options.teams), brain = team && only(team.brains);
    return { team: team ? team.business_team : "", brain: brain ? brain.id : "" };
  }
  // An assistant belongs to its brain: one with the same slug in another brain is somebody else.
  function pickBrain(form, brain) {
    return brain === form.brain ? form : Object.assign({}, form, { brain: brain, agents: [] });
  }
  function pickTeam(form, options, id) {
    if (id === form.team) return form;
    var team = teamOf(options, id), brain = team && only(team.brains), here = ((team && team.people) || []).map(function (x) { return x.user_id; });
    return Object.assign({}, form, { team: id, brain: brain ? brain.id : "", agents: [],
      people: form.people.filter(function (x) { return here.indexOf(x) >= 0; }) });
  }
  function createBody(form) {
    return { client_req_id: form.req, name: form.name.trim(), business_team: form.team, brain: form.brain, people: form.people.slice(), agents: form.agents.slice() };
  }
  function changes(before, after) { return { add: without(after, before), remove: without(before, after) }; }

  // A name as the server keeps it (team_store.clean_name): one space between words, none around them.
  function tidy(name) { return String(name || "").trim().replace(/\s+/g, " "); }

  function empty() { return { name: null, people: { add: [], remove: [] }, agents: { add: [], remove: [] } }; }
  function idsOf(now) {
    return { people: now.people.map(function (x) { return x.user_id; }), agents: now.agents.map(function (x) { return x.ref; }) };
  }
  // The draft over a newer state of the group: what has happened already is no change any more. An assistant that is in
  // the group and offered too was deleted and made again: adding it is still something to do.
  function rebase(draft, now) {
    var here = idsOf(now), offered = ((now.options && now.options.agents) || []).map(function (a) { return a.slug; });
    return { name: draft.name === null || tidy(draft.name) === now.team.name ? null : draft.name,
      people: { add: without(draft.people.add, here.people), remove: draft.people.remove.filter(function (x) { return here.people.indexOf(x) >= 0; }) },
      agents: { add: draft.agents.add.filter(function (x) { return here.agents.indexOf(x) < 0 || offered.indexOf(x) >= 0; }),
        remove: draft.agents.remove.filter(function (x) { return here.agents.indexOf(x) >= 0; }) } };
  }
  // The calls a draft needs: [{what, tail, body}], only for what changed.
  function calls(draft, now) {
    var out = [], here = idsOf(now), name = draft.name === null ? "" : tidy(draft.name);
    if (name && name !== now.team.name) out.push({ what: "name", tail: "/update", body: { name: name } });
    ["people", "agents"].forEach(function (kind) {
      var d = draft[kind], body = changes(here[kind], without(here[kind], d.remove).concat(d.add));
      // One made again under its old slug takes the place of the old one, so it is added and not taken out too.
      if (kind === "agents") body.add = d.add;
      if (body.add.length || body.remove.length) out.push({ what: kind, tail: "/" + kind, body: body });
    });
    return out;
  }

  var api = { start: start, pickBrain: pickBrain, pickTeam: pickTeam, createBody: createBody, changes: changes, rebase: rebase, calls: calls };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root) return;

  // ---- what both panels use ----
  var cur = null;             // the open panel
  var PART = { bad_people: "people", too_many_people: "people", last_person: "people", bad_agents: "agents", too_many_agents: "agents" };
  var TITLE = { people: "mg.people", agents: "mg.assistants" }, FULL = { people: "mg.full_people", agents: "mg.full_agents" };
  var SAVED = { name: "mg.part_name", people: "mg.part_people", agents: "mg.part_agents" };

  function kit() { return root.JavisMemberGroups.kit; }
  function t(k, o) { return kit().t(k, o); }
  function esc(s) { return kit().esc(s); }
  function panel() { return root.JavisMemberGroupPanel; }
  function newId() {
    var c = root.crypto;
    if (c && c.randomUUID) return c.randomUUID();        // only where the page is served safely
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
  }
  function unsure(r) { return !r.ok && !(r.status >= 400 && r.status < 500); }     // no answer that says it was not done
  function button(attr, words, more, icon) {
    return '<button type="button" class="uk-btn ' + (more || "") + '" ' + attr + ">" + (icon ? kit().ic(icon) : "") + "<span>" + esc(words) + "</span></button>";
  }
  function parts(open) {
    return { people: { q: "", open: open, bad: "", who: [] }, agents: { q: "", open: open, bad: "", who: [] } };
  }
  function clearBad(p, kind) { p.part[kind].bad = ""; p.part[kind].who = []; p.said = ""; }

  // Names by id, of everybody this panel has seen: a refusal may be about somebody who is in no list any more.
  function learn(p, kind, list) {
    p.same = null;
    (list || []).forEach(function (x) { p.names[kind][x.user_id || x.slug || x.ref] = x.name; });
  }
  // What tells this one from another of the same name: the id, "" when nobody else is called so.
  // How often each name is there is counted once after learn().
  function hint(p, kind, id) {
    var plain = root.JavisMemberGroupsModel.plain, all = p.names[kind], same = p.same || (p.same = {});
    if (!same[kind]) {
      same[kind] = new Map();
      Object.keys(all).forEach(function (x) { var name = plain(all[x]); same[kind].set(name, (same[kind].get(name) || 0) + 1); });
    }
    return same[kind].get(plain(all[id])) > 1 ? id : "";
  }
  function nameOf(p, kind, id) {
    var name = p.names[kind][id] || "";
    return kind === "people" && id === kit().me() ? t("mg.is_you", { name: name }) : name;
  }
  function called(p, kind, ids) {
    return ids.filter(function (id) { return p.names[kind][id]; }).map(function (id) {
      var h = hint(p, kind, id);
      return nameOf(p, kind, id) + (h ? " (" + h + ")" : "");
    }).join(", ");
  }
  // A refusal in words, with the names of who it is about. An id nobody here knows is left out, never shown alone.
  function refused(p, kind, r) {
    var who = r.data.who || [], names = kind ? called(p, kind, who) : "";
    return (r.data.error || t("mg.err_do")) + (names ? " " + t(who.length >= WHO_MAX ? "mg.who_more" : "mg.who", { names: names }) : "");
  }
  function markBad(p, kind, r) {
    p.part[kind].bad = refused(p, kind, r);
    p.part[kind].who = r.data.who || [];
  }

  // One list with who can be added: `here` the rows in it, `can` the ids to choose from, `n` how many are in it in the
  // end (the maker of a new group too), `none` the words for nobody to choose from.
  function fill(p, kind, here, can, n, most, none) {
    var s = p.part[kind], row = function (id) { return { id: id, name: nameOf(p, kind, id), hint: hint(p, kind, id) }; };
    panel().fillPart(p.ui.el, kind, { title: t(TITLE[kind]) + " (" + n + ")", bad: s.bad, open: s.open, q: s.q, none: none,
      here: here.map(function (x) {
        var bad = x.added && s.who.indexOf(x.id) >= 0;
        return Object.assign(row(x.id), x, { bad: bad, note: bad ? t("mg.cannot") : x.note });
      }), can: can.map(row), full: most && n >= most ? t(FULL[kind], { n: most }) : "" });
  }
  function takeAct(p, kind, id, added) {
    var words = { name: nameOf(p, kind, id) };
    return [(added ? "data-new " : "") + "data-take", "x", t(added ? "mg.unpick" : "mg.take_out", words)];
  }
  function pressed(e) { return function (attr) { return e.target.closest("[" + attr + "]"); }; }
  function kindAt(el) { return el.closest("[data-part]").dataset.part; }
  // Draws after `id` was added, with the focus on what stands in its place now.
  function afterPut(p, kind, b) {
    var all = Array.prototype.slice.call(b.closest("ul").querySelectorAll("[data-put]")), at = all.indexOf(b);
    p.draw();
    panel().focusAfterPut(p.ui.el, kind, at);
    p.ui.say(t("mg.picked", { name: nameOf(p, kind, b.dataset.put) }));
  }
  // To the button `what` ("take", "back") of `id` in a list, or to the list's name.
  function focusIn(p, kind, what, id) {
    var part = p.ui.el.querySelector('[data-part="' + kind + '"]');
    var b = what && Array.prototype.filter.call(part.querySelectorAll("[data-" + what + "]"), function (x) { return x.dataset[what] === id; })[0];
    (b || part.querySelector("h3")).focus({ preventScroll: true });
  }
  // To what was refused, with the view: the words stand under a list that can be long.
  function focusBad(p, what) {
    var el = p.ui.el.querySelector(what === "name" ? "#gchatName" : "#gchat-" + what + "E");
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: "center" });
  }
  function onType(p, e) {
    if (e.target.id === "gchatName") p.typed(e.target.value);
    else if ("find" in e.target.dataset) { p.part[kindAt(e.target)].q = e.target.value; p.draw(); }
  }
  function show(p, title, unsaved, closed, onClick) {
    if (cur) cur.ui.shut();
    cur = p;
    p.ui = panel().open({ title: function () { return t(title); }, unsaved: unsaved, closed: function () { if (cur === p) cur = null; closed(); } });
    p.ui.el.addEventListener("click", function (e) { onClick(pressed(e)); });
    p.ui.el.addEventListener("input", function (e) { onType(p, e); });
    p.ui.el.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.isComposing && e.target.id === "gchatName") { e.preventDefault(); p.enter(); } });
  }

  // ---- making a group ----
  // The id belongs to the open form and stays for every try of it: the server gives back the first group made with it, in
  // the same brain. So after a try without an answer the brain is held, or one more group could be made; and when other
  // words were sent after such a try and the server says `duplicate`, the group is the one of before: the panel says so.
  function openCreate(options, done) {
    var f = { options: options, form: Object.assign({ req: newId(), name: "", people: [], agents: [] }, start(options)), names: { people: {}, agents: {} },
      part: parts(true), errs: {}, said: "", busy: false, tried: [], made: "" };
    var limits = options.limits || {}, me = kit().me();
    (options.teams || []).forEach(function (x) { learn(f, "people", x.people); });

    function radios(what, label, list, picked) {
      var id = "gchat-" + what;
      if (list.length === 1 && picked) return { key: what, html: '<p class="gchat-fact"><span>' + esc(label) + "</span><b>" + esc(list[0].name) + "</b></p>" };
      return { key: what, html: '<fieldset class="gchat-radios" data-radio="' + what + '" aria-describedby="' + id + 'E"><legend>' + esc(label) + "</legend><div>" + list.map(function (x) {
        return '<label><input type="radio" name="' + id + '" value="' + esc(x.id) + '"><span>' + esc(x.name) + "</span></label>";
      }).join("") + '</div><p class="gchat-bad" id="' + id + 'E" role="alert"></p></fieldset>' };
    }
    function fillRadios(what, picked) {
      var box = f.ui.el.querySelector('[data-radio="' + what + '"]');
      if (!box) return;
      Array.prototype.forEach.call(box.querySelectorAll("input"), function (i) { i.checked = i.value === picked; i.disabled = f.busy || f.tried.length > 0; });
      box.querySelector(".gchat-bad").textContent = f.errs[what] || "";
    }
    f.draw = function () {
      if (!f.ui.up()) return;
      var ui = panel(), form = f.form, team = teamOf(options, form.team), brain = brainOf(team, form.brain);
      var close = button("data-shut", t("common.close"));
      if (f.made) return f.ui.draw([ui.line("made", "warn", "info", t("mg.made_before"))], [{ key: "acts", html: '<div class="gchat-acts">' + button("data-open-made", t("mg.open"), "uk-btn-pri") + "</div>" }]);
      if (!(options.teams || []).length) return f.ui.draw([ui.line("none", "", "info", t("mg.no_brain"))], [{ key: "acts", html: '<div class="gchat-acts">' + close + "</div>" }]);
      learn(f, "agents", brain && brain.agents);
      var body = [ui.nameRow(), radios("team", t("mg.team"), options.teams.map(function (x) { return { id: x.business_team, name: x.name }; }), form.team)];
      if (team) body.push(Object.assign(radios("brain", t("mg.brain"), team.brains, form.brain), { key: "brain" + form.team }), ui.line("brainnote", "", "", t("mg.brain_note")));
      body.push(ui.line("owner", "", "eye", t("mg.owner_reads")));
      if (team) body.push(ui.partRow("people", true, false));
      if (brain) body.push(ui.partRow("agents", true, false));
      var foot = f.said ? [{ key: "said", html: '<p class="gchat-line bad" role="alert"><span>' + esc(f.said) + "</span></p>" }] : [];
      f.ui.draw(body, foot.concat({ key: "acts", html: '<div class="gchat-acts">' + button("data-shut", t("common.cancel")) +
        button("data-make", t("mg.create"), "uk-btn-pri") + "</div>" }));
      ui.fillButton(f.ui.el, "[data-make]", f.busy, t(f.busy ? "mg.making" : f.tried.length ? "mg.send_again" : "mg.create"));
      ui.fillName(f.ui.el, form.name, f.errs.name, f.busy);
      fillRadios("team", form.team);
      fillRadios("brain", form.brain);
      var row = function (kind) { return function (id) { return { key: "n" + id, id: id, added: true, act: takeAct(f, kind, id, true) }; }; };
      if (team) {
        fill(f, "people", [{ key: "me", id: me, name: t("mg.you"), hint: "" }].concat(form.people.map(row("people"))), without(team.people.map(function (x) { return x.user_id; }), form.people), form.people.length + 1, limits.people, t("mg.no_people_new"));
      }
      if (brain) fill(f, "agents", form.agents.map(row("agents")), without(brain.agents.map(function (x) { return x.slug; }), form.agents), form.agents.length, limits.agents, t("mg.no_agents_new"));
    };
    f.typed = function (words) { f.form = Object.assign({}, f.form, { name: words }); if (f.errs.name) { f.errs = {}; f.draw(); } };

    function missing() {
      var errs = {};
      if (!f.form.name.trim()) errs.name = t("mg.need_name");
      if (!f.form.team) errs.team = t("mg.need_team");
      else if (!f.form.brain) errs.brain = t("mg.need_brain");
      f.errs = errs;
      var first = Object.keys(errs)[0];
      f.draw();
      if (first) f.ui.el.querySelector(first === "name" ? "#gchatName" : '[data-radio="' + first + '"] input').focus();
      return !!first;
    }
    async function make() {
      if (f.busy || missing()) return;
      var body = createBody(f.form), key = JSON.stringify(body);
      clearBad(f, "people");
      clearBad(f, "agents");
      f.busy = true;
      f.draw();
      var r = await kit().call("/me/teams", body);
      f.busy = false;
      if (!f.ui.up()) return done("");          // closed meanwhile: it may be there
      if (r.ok) {
        if (r.data.duplicate && f.tried.some(function (x) { return x !== key; })) {
          f.made = r.data.team_id;
          f.draw();
          return f.ui.el.querySelector("h2").focus({ preventScroll: true });
        }
        f.form = Object.assign({}, f.form, { name: "", people: [], agents: [] });
        f.tried = [];
        f.ui.shut();
        return done(r.data.team_id);
      }
      if (unsure(r)) f.tried = f.tried.concat(key);
      var kind = PART[r.data.code];
      if (unsure(r)) f.said = t("mg.err_make") + (options.teams.length > 1 || teamOf(options, f.form.team).brains.length > 1 ? " " + t("mg.err_make_lock") : "");
      else if (kind) markBad(f, kind, r);
      else f.said = refused(f, "", r);
      f.draw();
      if (kind) focusBad(f, kind);
    }
    f.enter = make;

    show(f, "mg.create", function () {
      if (f.made || !(f.form.name.trim() || f.form.people.length || f.form.agents.length)) return null;
      return { title: t("mg.unmade_h"), text: t(f.tried.length || f.busy ? "mg.unsure_p" : "mg.unmade_p"), yes: t("mg.discard_new"), no: t("mg.keep_on") };
    }, function () { if (f.tried.length) done(""); }, function (near) {
      var b, kind;
      if (near("data-make")) return make();
      if (near("data-open-made")) { var id = f.made; f.tried = []; f.ui.shut(); return done(id); }
      if (f.busy || !(b = near("data-put") || near("data-take"))) return;
      kind = kindAt(b);
      var put = "put" in b.dataset, next = {};
      next[kind] = toggled(f.form[kind], b.dataset.put || b.dataset.take, put);
      f.form = Object.assign({}, f.form, next);
      clearBad(f, kind);
      if (put) return afterPut(f, kind, b);
      f.draw();
      focusIn(f, kind);
    });
    f.ui.el.addEventListener("change", function (e) {
      var box = e.target.closest("[data-radio]");
      if (!box) return;
      f.form = box.dataset.radio === "team" ? pickTeam(f.form, options, e.target.value) : pickBrain(f.form, e.target.value);
      f.errs = {};
      if (box.dataset.radio === "team") clearBad(f, "people");
      clearBad(f, "agents");
      f.draw();
    });
    f.draw();
  }

  // ---- the info panel ----
  function openInfo(id, done) {
    var p = { id: id, now: null, failed: false, lost: false, draft: empty(), names: { people: {}, agents: {} }, part: parts(false), nameBad: "", muteBad: "",
      said: "", note: "", busy: "", asked: 0, due: false, mutedNow: null };
    var me = kit().me();

    function edits() { return !!(p.now && p.now.team.can_manage && p.now.options); }
    function todo() { return edits() ? calls(p.draft, p.now) : []; }
    function dirty() { return edits() && (todo().length > 0 || (p.draft.name !== null && tidy(p.draft.name) !== p.now.team.name)); }
    function change(kind, more) {
      var next = {};
      next[kind] = kind === "name" ? more : Object.assign({}, p.draft[kind], more);
      p.draft = Object.assign({}, p.draft, next);
      if (kind === "name") { p.nameBad = ""; p.said = ""; } else clearBad(p, kind);
      p.note = "";
    }

    async function load() {
      var mine = ++p.asked, r = await kit().call(kit().url(id));
      if (!p.ui.up() || mine !== p.asked) return;
      if (r.status === 404) {
        p.lost = true;
        p.draw();
        return p.ui.el.querySelector("h2").focus({ preventScroll: true });
      }
      p.failed = !r.ok;
      if (r.ok) {
        // Read before the switch was pressed: it knows the old state of it.
        var m = p.mutedNow;
        take(m && mine <= m.asked ? Object.assign({}, r.data, { team: Object.assign({}, r.data.team, { muted: m.on }) }) : r.data);
      }
      p.draw();
    }
    function take(now) {
      var could = edits(), had = dirty();
      ["people", "agents"].forEach(function (kind) { learn(p, kind, now.options && now.options[kind]); learn(p, kind, now[kind]); });
      p.now = now;
      p.draft = edits() ? rebase(p.draft, now) : empty();
      if (edits() || !could) return;
      p.part = parts(false);
      p.nameBad = p.said = "";
      p.note = [now.team.can_manage ? "" : t("mg.not_manager"), had ? t("mg.dropped") : ""].filter(Boolean).join(" ");
    }

    function rowsOf(kind) {
      var d = p.draft[kind], can = edits();
      return p.now[kind].map(function (x) {
        var one = kind === "people" ? x.user_id : x.ref, out = d.remove.indexOf(one) >= 0;
        return { key: "h" + one, id: one, out: out, note: out ? t("mg.will_remove") : x.mine === false ? t("mg.not_yours") : "",
          act: !can ? null : out ? ["data-back", "undo-2", t("mg.keep", { name: nameOf(p, kind, one) })] : takeAct(p, kind, one) };
      }).concat(d.add.map(function (one) { return { key: "n" + one, id: one, added: true, note: t("mg.will_add"), act: takeAct(p, kind, one, true) }; }));
    }
    function left(kind) { return p.now[kind].length - p.draft[kind].remove.length + p.draft[kind].add.length; }

    function footRows() {
      var ui = panel(), out = [], add = p.draft.people.add, changed = dirty();
      if (add.indexOf(me) >= 0) out.push(ui.line("self", "", "info", t("mg.self_in")));
      if (without(add, [me]).length) out.push(ui.line("fromnow", "", "info", t("mg.from_now")));
      if (p.said) out.push({ key: "said", html: '<p class="gchat-line' + (changed ? " bad" : "") + '" role="status"><span>' + esc(p.said) + "</span></p>" });
      if (changed || p.busy === "save") {
        out.push({ key: "acts", html: '<div class="gchat-acts">' + button("data-undo", t("mg.discard")) + button("data-save", t("common.save"), "uk-btn-pri") + "</div>" });
      }
      return out;
    }
    p.draw = function () {
      if (!p.ui.up()) return;
      var ui = panel(), now = p.now, UK = root.JavisUiKit;
      if (p.lost) return p.ui.draw([ui.line("lost", "warn", "lock", t("mg.gone"))], [{ key: "acts", html: '<div class="gchat-acts">' + button("data-shut", t("common.close")) + "</div>" }]);
      if (!now) return p.ui.draw([{ key: "wait", html: "<div>" + (p.failed ? UK.error({ text: t("mg.err_load"), retryAttr: "data-reload" }) : UK.skeleton(6)) + "</div>" }], []);
      var g = now.team, can = edits(), body = [];
      if (p.note) body.push(ui.line("note", "warn", "info", p.note));
      body.push(can ? ui.nameRow() : { key: "called", html: '<p class="gchat-called">' + esc(g.name) + "</p>" });
      if (g.business_team_name) body.push({ key: "team", html: '<p class="gchat-fact"><span>' + esc(t("mg.team")) + "</span><b>" + esc(g.business_team_name) + "</b></p>" });
      if (g.status === "archived") body.push(ui.line("archived", "", "archive", t("mg.archived") + " " + t("mg.archived_owner")));
      if (!g.inside) {
        body.push(ui.line("outside", "", "lock", t("mg.outside")));
        if (can && now.options.people.some(function (x) { return x.user_id === me; }) && p.draft.people.add.indexOf(me) < 0) {
          body.push({ key: "join", html: button("data-join", t("mg.join_self"), "gchat-add", "user-plus") });
        }
      }
      body.push(ui.line("owner", "", "eye", t("mg.owner_reads")));
      if (g.inside) body.push({ key: "mute", html: '<div class="gchat-mute"><div><b id="gchatMuteH">' + esc(t("mg.mute")) + '</b><small id="gchatMuteN">' + esc(t("mg.mute_note")) +
        '</small></div><button type="button" class="gchat-sw" role="switch" data-mute aria-checked="false" aria-labelledby="gchatMuteH" aria-describedby="gchatMuteN gchatMuteE"><span></span></button>' +
        '<p class="gchat-bad" id="gchatMuteE" role="alert"></p></div>' });
      body.push(ui.partRow("people", can, true), ui.partRow("agents", can, true));
      if (can) body.push({ key: "archive", html: '<div class="gchat-end">' + button("data-archive", t("mg.archive"), "uk-btn-danger", "archive") + "</div>" });
      p.ui.draw(body, footRows());
      ui.fillButton(p.ui.el, "[data-undo]", !!p.busy, t("mg.discard"));
      ui.fillButton(p.ui.el, "[data-save]", !!p.busy, t(p.busy === "save" ? "mg.saving" : "common.save"));
      ui.fillName(p.ui.el, p.draft.name === null ? g.name : p.draft.name, p.nameBad, !!p.busy);
      if (g.inside) {
        p.ui.el.querySelector("[data-mute]").setAttribute("aria-checked", String(!!g.muted));
        p.ui.el.querySelector("#gchatMuteE").textContent = p.muteBad;
      }
      var o = now.options || { people: [], agents: [], limits: {} };
      fill(p, "people", rowsOf("people"), without(o.people.map(function (x) { return x.user_id; }), p.draft.people.add), left("people"), o.limits.people, t("mg.no_people"));
      fill(p, "agents", rowsOf("agents"), without(o.agents.map(function (x) { return x.slug; }), p.draft.agents.add), left("agents"), o.limits.agents, t("mg.no_agents"));
    };

    // ---- changing it ----
    function takeOut(kind, one, added) {
      if (kind === "people" && left("people") <= 1) {
        clearBad(p, kind);
        p.part.people.bad = t("mg.last_person");
        return p.draw();
      }
      change(kind, added ? { add: without(p.draft[kind].add, [one]) } : { remove: p.draft[kind].remove.concat(one) });
      p.draw();
      focusIn(p, kind, added ? "" : "back", one);
    }
    function outQuestion() {
      var out = p.draft.people.remove, others = without(out, [me]);
      return { title: t("mg.out_h", { names: called(p, "people", out) }), yes: t("mg.out_yes"),
        text: [others.length ? t("mg.out_p") : "", others.length < out.length ? t("mg.out_self") : ""].filter(Boolean).join(" ") };
    }
    // The name, the people and the assistants are a call each, and one may be refused alone. So the group is read again
    // after them, and the words come from what is then still to be saved.
    async function save() {
      if (p.busy || !dirty()) return;
      if (p.draft.name !== null && !tidy(p.draft.name)) {
        p.nameBad = t("mg.need_name");
        p.draw();
        return p.ui.el.querySelector("#gchatName").focus();
      }
      if (p.draft.people.remove.length) {
        p.busy = "ask";
        var yes = await panel().ask(outQuestion());
        p.busy = "";
        if (!yes || !p.ui.up() || !edits()) return p.draw();       // no manager any more: take() has said what was dropped
      }
      var list = todo(), saved = [], not = [];
      if (!list.length) {           // somebody else did it while the question was open
        p.said = t("mg.changed_since");
        p.draw();
        return p.ui.el.querySelector("h2").focus({ preventScroll: true });
      }
      p.busy = "save";
      p.asked++;                    // an answer on its way was read before this
      ["people", "agents"].forEach(function (kind) { clearBad(p, kind); });
      p.nameBad = p.note = "";
      p.draw();
      for (var i = 0, go = true; i < list.length && go && p.ui.up(); i++) {      // closed: what is not sent yet is not sent
        var r = await kit().call(kit().url(id, list[i].tail), list[i].body);
        if (r.ok) saved.push(list[i].what);
        else not.push({ what: list[i].what, r: r });
        go = r.ok || !(unsure(r) || r.status === 403 || r.status === 404 || r.data.code === "archived");
        if (r.ok) keep(list[i].what, r.data, list[i].body);
      }
      if (p.ui.up()) await freshen();
      if (!p.ui.up()) return done();
      var bad = tell(saved, not);
      p.draw();
      if (bad) focusBad(p, bad);
      else if (!p.ui.el.querySelector("[data-save]")) p.ui.el.querySelector("h2").focus({ preventScroll: true });       // it is gone
      done();
    }
    // What a call has saved, kept also when the group cannot be read again.
    function keep(what, got, body) {
      var now = p.now;
      if (what === "name") p.now = Object.assign({}, now, { team: Object.assign({}, now.team, { name: body.name }) });
      else {
        var next = {}, key = what === "people" ? "user_id" : "slug";
        next[what] = got[what];
        next.options = Object.assign({}, now.options);
        next.options[what] = now.options[what].filter(function (x) { return body.add.indexOf(x[key]) < 0; });
        p.now = Object.assign({}, now, next);
      }
      p.draft = rebase(what === "name" ? Object.assign({}, p.draft, { name: null }) : p.draft, p.now);
    }
    // Gives back the first part that was refused, "" when none was.
    function tell(saved, not) {
      if (!edits()) return "";
      var bad = "", still = todo().map(function (x) { return x.what; }), moved = false, words = function (list) { return list.map(function (x) { return t(SAVED[x]); }).join(", "); };
      not.forEach(function (x) {
        if (still.indexOf(x.what) < 0) { if (unsure(x.r)) saved.push(x.what); else moved = true; }
        else if (unsure(x.r)) return;
        else if (x.what === "name") p.nameBad = refused(p, "", x.r);
        else markBad(p, x.what, x.r);
        if (still.indexOf(x.what) >= 0 && !unsure(x.r)) bad = bad || x.what;
      });
      if (!still.length) p.part = parts(false);
      p.said = !still.length ? t(moved ? "mg.changed_since" : "mg.saved") : t(saved.length ? "mg.saved_some" : "mg.saved_none", { done: words(saved), left: words(still) }) +
        (not.some(function (x) { return unsure(x.r) && still.indexOf(x.what) >= 0; }) ? " " + t("mg.err_save") : "");
      return bad;
    }
    async function archive() {
      if (p.busy) return;
      p.busy = "ask";
      var yes = await panel().ask({ title: t("mg.archive_h", { name: p.now.team.name }), text: t("mg.archive_p") + (dirty() ? " " + t("mg.archive_unsaved") : ""), yes: t("mg.archive") });
      p.busy = "";
      if (!yes || !p.ui.up() || !edits()) return p.draw();
      p.busy = "archive";
      p.asked++;
      p.draw();
      var r = await kit().call(kit().url(id, "/update"), { archived: true });
      if (r.ok) p.draft = empty();
      await freshen();
      if (!r.ok && edits()) p.said = unsure(r) ? t("mg.err_do") : refused(p, "", r);
      p.draw();
      if (p.ui.up()) p.ui.el.querySelector("h2").focus({ preventScroll: true });
      done();
    }
    async function mute() {
      if (p.muting) return;
      p.muting = true;
      var r = await kit().call(kit().url(id, "/mute"), { on: !p.now.team.muted });
      p.muting = false;
      if (r.status === 404) return load();
      p.muteBad = r.ok ? "" : t("mg.err_do");
      if (r.ok) {
        p.now = Object.assign({}, p.now, { team: Object.assign({}, p.now.team, { muted: r.data.muted }) });
        p.mutedNow = { on: r.data.muted, asked: p.asked };
      }
      p.draw();
      done();
    }

    // Read after a change. What was told while that was on its way is read once more.
    async function freshen() {
      p.due = false;
      await load();
      p.busy = "";
      if (p.due && p.ui.up()) load();
    }

    p.typed = function (words) {
      change("name", words === p.now.team.name ? null : words);
      p.draw();
    };
    p.enter = save;
    // Something happened to this group: read again, or once the change that is on its way is done.
    p.news = function () { if (p.busy === "save" || p.busy === "archive") p.due = true; else if (!p.lost) load(); };

    show(p, "mg.info", function () {
      if (p.busy === "save") return { title: t("mg.saving_h"), text: t("mg.saving_p"), yes: t("common.close"), no: t("mg.saving_stay") };
      return !p.lost && dirty() ? { title: t("mg.unsaved_h"), text: t("mg.unsaved_p"), yes: t("mg.discard"), no: t("mg.keep_on") } : null;
    }, function () {}, function (near) {
      var b;
      if (near("data-reload")) { p.failed = false; p.draw(); return load(); }
      if (near("data-mute")) return mute();
      if (near("data-save")) return save();
      if (near("data-archive")) return archive();
      if (p.busy) return;
      if (near("data-undo")) {
        p.draft = empty();
        p.part = parts(false);
        p.nameBad = p.said = "";
        p.draw();
        p.ui.el.querySelector("h2").focus({ preventScroll: true });
      } else if (near("data-join")) {
        change("people", { add: p.draft.people.add.concat(me) });
        p.draw();
        focusIn(p, "people");
      } else if ((b = near("data-add"))) {
        var s = p.part[kindAt(b)];
        s.open = !s.open;
        s.q = "";
        p.draw();
        var find = b.closest("[data-part]").querySelector(".gchat-find");
        if (s.open && !find.hidden) find.querySelector("input").focus({ preventScroll: true });
      } else if ((b = near("data-put"))) {
        change(kindAt(b), { add: p.draft[kindAt(b)].add.concat(b.dataset.put) });
        afterPut(p, kindAt(b), b);
      } else if ((b = near("data-take"))) takeOut(kindAt(b), b.dataset.take, "new" in b.dataset);
      else if ((b = near("data-back"))) {
        var kind = kindAt(b), one = b.dataset.back;
        change(kind, { remove: without(p.draft[kind].remove, [one]) });
        p.draw();
        focusIn(p, kind, "take", one);
      }
    });
    p.draw();
    return load();
  }

  var soon = 0;
  root.addEventListener("javis:team-event", function (e) {
    var d = e.detail || {};
    if (!cur || !cur.news || (d.type !== "team_resync" && !(d.type === "team_changed" && d.team_id === cur.id))) return;
    clearTimeout(soon);
    soon = setTimeout(function () { if (cur && cur.news) cur.news(); }, NEWS_MS);
  });
  root.addEventListener("javis:i18n", function () { if (cur) cur.draw(); });

  root.JavisMemberGroupInfo = { openCreate: openCreate, openInfo: openInfo, close: function () { if (cur) cur.ui.shut(); } };
})(typeof window !== "undefined" ? window : null);
