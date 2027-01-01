/* page-invite.js - inviting somebody, the link that is shown once, and what is done to one account: name, role and teams,
   a new password, locking. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;

  function sortedTeams() {
    var teams = P.S.state.teams;
    return Object.keys(teams).sort(function (a, b) { return teams[a].name.localeCompare(teams[b].name, P.locale()); });
  }
  // Ticks for the teams. `chosen` is a list the boxes keep up to date.
  function teamTicks(legend, chosen) {
    var ids = sortedTeams();
    return ids.length ? el("fieldset", { class: "st-group" }, el("legend", {}, legend), ids.map(function (id) {
      return P.check(P.S.state.teams[id].name, chosen.indexOf(id) >= 0, function (on) {
        if (on) chosen.push(id); else chosen.splice(chosen.indexOf(id), 1);
      });
    })) : null;
  }
  function nameProblem(name) { return !name.trim() ? "name_empty" : name.trim().length > 60 ? "name_long" : ""; }

  // ---- inviting ----

  function openInvite() {
    var owner = P.S.owner, ids = sortedTeams(), role = "member", chosen = !owner && ids.length === 1 ? [ids[0]] : [], own = false;
    var name = P.field(w("f_name"), P.input({ maxlength: 60, autofocus: true, on: { input: function () {
      name.say("");
      if (!own) { id.input.value = P.suggestId(name.input.value); id.say(""); }
    } } }));
    var id = P.field(w("f_id"), P.input({ maxlength: 40, autocapitalize: "none", on: { input: function () {
      own = !!id.input.value;
      checkId();
    } } }), w("id_hint"));
    var teamsBox = el("div", {});
    function checkId(all) {
      var problem = P.idProblem(id.input.value.trim(), P.S.state.people);
      id.say(problem && (all || problem !== "id_empty") ? w(problem) : "");
      return !problem;
    }
    function drawTeams() { P.fill(teamsBox, teamTicks(w(role === "manager" ? "teams_to_run" : "f_team"), chosen)); }
    drawTeams();
    P.dialog({
      title: w("invite"),
      body: [name.node, id.node,
        owner ? P.choice(w("f_role"), [["member", w("role_member")], ["manager", w("role_manager")]], role, function (v) { role = v; drawTeams(); }) : null,
        teamsBox],
      action: { label: w("invite_go"), run: function (dlg) {
        var bad = nameProblem(name.input.value), ok = checkId(true);
        name.say(bad ? w(bad) : "");
        if (bad || !ok) { (bad ? name : id).input.focus(); return false; }
        if (!owner && !chosen.length) { dlg.say(w("team_needed")); return false; }
        return send({ id: id.input.value.trim(), name: name.input.value.trim(), role: role, teams: chosen.slice() }, dlg, id);
      } },
    });
  }

  function send(who, dlg, id) {
    var body = P.S.owner ? who : { id: who.id, name: who.name, teams: who.teams };
    return P.act("api/invite", body).then(function (r) {
      if (!r.ok) {
        if (r.code === "taken" || r.code === "bad_id") { id.say(r.error); id.input.focus(); } else dlg.say(r.error);
        return false;
      }
      return (who.role === "manager" ? letRun(who) : Promise.resolve([])).then(function (notRun) {
        dlg.close();
        // The dialog with the link has the reason; the line that stays under it leads straight to the team, with this
        // person ticked already.
        notRun.forEach(function (x) {
          P.notice("warn", w("not_run_line", { name: who.name, team: x.team }), { label: w("give_team"), run: function () {
            P.go({ tab: "teams", id: x.id });
            P.openTeam(x.id, who.id);
          } });
        });
        showLink(who.name, r, false, notRun);
        P.go({ tab: "people", id: who.id });
        return P.reload();
      });
    });
  }
  // Who runs a team is written at the team: one call each, after the invite. Gives the teams where it failed.
  function letRun(who) {
    return who.teams.reduce(function (before, teamId) {
      return before.then(function (failed) {
        var team = P.S.state.teams[teamId];
        return P.act("api/team", { id: teamId, managers: team.managers.concat([who.id]) }).then(function (r) {
          return r.ok ? failed : failed.concat([{ id: teamId, team: team.name, error: r.error }]);
        });
      });
    }, Promise.resolve([]));
  }

  // ---- the link, once ----

  function showLink(name, answer, reset, notRun) {
    var box = P.input({ readonly: true, "aria-label": w("link_label"), value: P.inviteUrl(root.location.origin, answer.url_path),
      on: { focus: function () { box.select(); } } });
    var says = el("p", { class: "st-says st-good", role: "status" });
    function copied(ok) {
      says.textContent = w(ok ? "copied" : "copy_by_hand");
      if (!ok) { box.focus(); box.select(); }
    }
    function copy() {
      if (root.navigator.clipboard && root.isSecureContext) root.navigator.clipboard.writeText(box.value).then(function () { copied(true); }, byHand);
      else byHand();
    }
    function byHand() {
      var ok = false;
      box.focus();
      box.select();
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      copied(ok);
    }
    P.dialog({
      title: w(reset ? "link_title_reset" : "link_title", { name: name }),
      body: [
        (notRun || []).map(function (x) { return P.note("error", w("not_run", { name: name, team: x.team, error: x.error })); }),
        el("p", {}, w("link_once", { name: name })),
        el("div", { class: "st-link" }, box, el("button", { type: "button", class: "uk-btn uk-btn-pri", autofocus: true, on: { click: copy } }, P.icon("copy"), w("copy"))),
        says,
        el("p", { class: "st-hint" }, w("link_until", { date: P.dateTime(answer.expires) })),
        P.isLocalOrigin(root.location.origin) ? P.note("warn", w("link_local")) : null,
      ],
      action: null, cancel: w("done"),
      onClose: function () { box.value = ""; },
    });
  }
  function newLink(person) {
    P.direct("api/invite-again", { id: person.id }, function (r) { showLink(person.name, r, false); });
  }

  // ---- one account ----

  function ask(title, text, label, kind, path, person, after) {
    P.dialog({ title: title, body: [el("p", {}, text)], action: { label: label, kind: kind, run: function (dlg) {
      return P.act(path, { id: person.id }).then(function (r) {
        if (!r.ok) { dlg.say(r.error); return false; }
        if (after) { dlg.close(); after(r); }
        return P.reload().then(function () { return true; });
      });
    } } });
  }
  function resetPassword(person) {
    ask(w("reset_title", { name: person.name }), w("reset_text"), w("reset_go"), "pri", "api/reset-password", person,
      function (r) { showLink(person.name, r, true); });
  }
  function lockPerson(person) {
    ask(w("lock_title", { name: person.name }), w(person.joined ? "lock_text" : "lock_text_invited"), w("do_lock"), "danger", "api/lock", person,
      function (r) { if (r.hint) P.notice("warn", r.hint); });
  }
  function unlockPerson(person) {
    P.direct("api/unlock", { id: person.id }, function () { P.toast(w(person.joined ? "unlocked" : "unlocked_link", { name: person.name })); });
  }

  // Name, role and teams in one form. Only what was changed is sent, so it does not undo what somebody else did.
  function openInfo(person) {
    var role = person.role || "member", teams = person.teams.slice(), base = { name: person.name, role: person.role, teams: person.teams.slice() };
    var name = P.field(w("f_name"), P.input({ maxlength: 60, autofocus: true, value: person.name, on: { input: function () { name.say(""); } } }));
    var rest = el("div", {}), hint = el("p", { class: "st-hint" });
    function drawHint() {
      hint.textContent = role === "manager" ? w("manager_hint") : person.manages.length ? w("no_more_manager") : "";
    }
    function draw() {
      P.fill(rest, P.choice(w("f_role"), [["member", w("role_member")], ["manager", w("role_manager")]], role, function (v) { role = v; drawHint(); }),
        hint, teamTicks(w("f_team"), teams));
      drawHint();
    }
    draw();
    P.dialog({ title: w("edit_info"), body: [name.node, rest], action: { label: w("save"), run: function (dlg) {
      var bad = nameProblem(name.input.value), body = { id: person.id };
      if (bad) { name.say(w(bad)); name.input.focus(); return false; }
      if (name.input.value.trim() !== base.name) body.name = name.input.value.trim();
      if (role !== base.role) body.role = role;
      if (teams.slice().sort().join() !== base.teams.slice().sort().join()) body.teams = teams.slice();
      if (Object.keys(body).length === 1) return true;
      return P.act("api/person", body).then(function (r) {
        if (r.ok) { P.saved(r); return P.reload().then(function () { return true; }); }
        var now = r.code === "stale" && P.S.state.people.find(function (p) { return p.id === person.id; });
        if (now) {          // their teams as they are by now, with what was ticked here
          teams = now.teams.filter(function (t) { return base.teams.indexOf(t) < 0 || teams.indexOf(t) >= 0; })
            .concat(teams.filter(function (t) { return base.teams.indexOf(t) < 0 && now.teams.indexOf(t) < 0 && P.S.state.teams[t]; }));
          if (role === base.role) role = now.role || "member";
          if (name.input.value.trim() === base.name) name.input.value = now.name;
          base = { name: now.name, role: now.role, teams: now.teams.slice() };
          person = now;
          draw();
        }
        dlg.say(r.code === "stale" ? w(now ? "stale_kept" : "person_gone") : r.error);
        return false;
      });
    } } });
  }

  Object.assign(P, { openInvite: openInvite, newLink: newLink, resetPassword: resetPassword, lockPerson: lockPerson, unlockPerson: unlockPerson,
    openInfo: openInfo, nameProblem: nameProblem });
})(window);
