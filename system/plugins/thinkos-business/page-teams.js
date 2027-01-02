/* page-teams.js - the teams of the Staff page: the list, one team, and the owner's forms for it. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;

  function membersOf(teamId) {
    return P.S.state.people.filter(function (p) { return p.teams.indexOf(teamId) >= 0; }).sort(P.byName);
  }
  function peopleCount(n) { return w(n === 1 ? "count_one" : "count_people", { n: n }); }
  function managerNames(team) {
    return P.S.state.people.filter(function (p) { return team.managers.indexOf(p.id) >= 0; }).sort(P.byName).map(function (p) { return p.name; });
  }

  function list(openId) {
    var teams = P.S.state.teams, ids = Object.keys(teams).sort(function (a, b) { return teams[a].name.localeCompare(teams[b].name, P.locale()); });
    if (!ids.length) return P.empty(w(P.S.owner ? "teams_none" : "teams_none_manager"), P.S.owner ? P.button(w("team_new"), "pri", function () { openTeam(""); }) : null);
    return el("div", { class: "st-rows" }, ids.map(function (id) {
      var managers = managerNames(teams[id]);
      return el("button", { type: "button", class: "uk-row st-row", "data-k": "team-" + id, "aria-current": id === openId ? "true" : null,
        on: { click: function () { P.go({ tab: "teams", id: id }); } } },
        el("span", { class: "st-row-main" }, el("span", { class: "st-row-name" }, teams[id].name),
          el("span", { class: "st-row-sub" }, managers.length ? w("run_by", { names: managers.join(", ") }) : w("run_by_owner"))),
        el("span", { class: "st-row-side" }, el("span", {}, peopleCount(membersOf(id).length))));
    }));
  }

  function detail(id) {
    var team = P.has(P.S.state.teams, id) && P.S.state.teams[id], owner = P.S.owner;
    if (!team) return P.empty(w("team_gone"));
    var members = membersOf(id), rows = P.teamRows(id, P.ctx()), managers = managerNames(team);
    return [
      el("header", { class: "st-head" }, el("h2", { tabindex: "-1", "data-k": "detail" }, team.name),
        el("p", { class: "st-head-line" }, managers.length ? w("run_by", { names: managers.join(", ") }) : w("run_by_owner"))),
      owner ? el("div", { class: "st-actions" },
        P.button(w("team_edit"), "", function () { openTeam(id); }, { "data-k": "team-edit" }),
        P.button(w("edit_rights"), "", function () { P.openRights("team", id); }, { "data-k": "rights" })) : null,
      el("h3", {}, w("rights_team")),
      rows.length ? P.rightsTable(rows, false) : P.empty(w(owner ? "rights_none_team" : "rights_none_team_manager")),
      owner ? el("dl", { class: "st-facts" }, el("dt", {}, w("f_limit")),
        el("dd", {}, team.spend_usd === null ? w("limit_common", { limit: P.limitText(P.S.state.default_spend_usd, P.lang()) }) : P.limitText(team.spend_usd, P.lang()))) : null,
      el("div", { class: "st-h3-row" }, el("h3", {}, peopleCount(members.length)),
        owner && P.S.state.people.length > members.length ? P.button(w("team_add"), "txt", function () { openAdd(id); }, { "data-k": "team-add" }) : null),
      members.length ? el("div", { class: "st-rows" }, members.map(function (p) { return P.personRow(p); })) : P.empty(w("team_empty")),
      owner ? el("div", { class: "st-deed st-deed-last" }, el("p", {}, w("team_delete_hint")),
        P.button(w("team_delete"), "danger", function () { openDelete(id, team, members.length); }, { "data-k": "team-delete" })) : null,
    ];
  }

  // The name and who runs it. id "": a new team. `also`: somebody ticked already, who does not run it yet.
  function openTeam(id, also) {
    var team = id ? P.S.state.teams[id] : { name: "", managers: [] };
    if (!team) return;
    var rev = P.S.state.rev, chosen = team.managers.slice(), base = team.managers.slice(), ticks = el("div", {});
    if (also && chosen.indexOf(also) < 0) chosen.push(also);
    function managers() { return P.S.state.people.filter(function (p) { return p.role === "manager" && p.record; }).sort(P.byName); }
    function draw() {
      var all = managers();
      P.fill(ticks, all.length ? el("fieldset", { class: "st-group" }, el("legend", {}, w("team_managers")), all.map(function (p) {
        return P.check(p.name, chosen.indexOf(p.id) >= 0, function (on) { if (on) chosen.push(p.id); else chosen.splice(chosen.indexOf(p.id), 1); }, p.id);
      })) : el("p", { class: "st-hint" }, w("team_no_managers")));
    }
    // Somebody else was faster: the team as it is by now, with what was changed here.
    function again() {
      var now = P.S.state && P.S.state.teams[id];
      if (!now) return false;
      var can = managers().map(function (p) { return p.id; });
      chosen = P.mergeList(base, chosen, now.managers, function (uid) { return can.indexOf(uid) >= 0; });
      if (name.input.value.trim() === team.name) name.input.value = now.name;
      team = now;
      base = now.managers.slice();
      rev = P.S.state.rev;
      draw();
      return true;
    }
    draw();
    var name = P.field(w("team_name"), P.input({ maxlength: 60, autofocus: true, value: team.name, on: { input: function () { name.say(""); } } }));
    P.dialog({ title: w(id ? "team_edit" : "team_new"), body: [name.node, ticks],
    action: { label: w(id ? "save" : "team_create"), run: function (dlg) {
      var bad = P.nameProblem(name.input.value), body = id ? { rev: rev, id: id } : {};
      if (bad) { name.say(w(bad)); name.input.focus(); return false; }
      if (!id || name.input.value.trim() !== team.name) body.name = name.input.value.trim();
      if (!P.sameList(chosen, base)) body.managers = chosen.slice();
      if (id && Object.keys(body).length === 2) return true;
      return P.act("api/team", body).then(function (r) {
        if (!r.ok) { dlg.say(r.code !== "stale" || !id ? r.error : w(again() ? "stale_kept" : "team_gone")); return false; }
        P.saved(r);
        return P.reload().then(function () { P.go({ tab: "teams", id: r.id }); return true; });
      });
    } } });
  }

  // Several people into one team: their teams are kept with each person, so one call each. Whoever could not be added
  // stays ticked, with the reason.
  function openAdd(id) {
    var chosen = [], outside = P.S.state.people.filter(function (p) { return p.teams.indexOf(id) < 0; }).sort(P.byName);
    P.dialog({ title: w("team_add_title", { name: P.S.state.teams[id].name }), body: [outside.map(function (p) {
      return P.check(p.name, false, function (on) { if (on) chosen.push(p.id); else chosen.splice(chosen.indexOf(p.id), 1); }, p.id);
    })], action: { label: w("add"), run: function (dlg) {
      if (!chosen.length) { dlg.say(w("people_needed")); return false; }
      return chosen.slice().reduce(function (before, uid) {
        return before.then(function (error) {
          var person = P.S.state.people.find(function (p) { return p.id === uid; });
          if (error || !person) return error;
          return P.act("api/person", { id: uid, teams: person.teams.concat([id]) }).then(function (r) {
            if (!r.ok) return w("add_failed", { name: person.name, error: r.error });
            P.saved(r);
            chosen.splice(chosen.indexOf(uid), 1);
            return "";
          });
        });
      }, Promise.resolve("")).then(function (error) {
        return P.reload().then(function () {
          if (error) dlg.say(error);
          return !error;
        });
      });
    } } });
  }

  function openDelete(id, team, members) {
    var rev = P.S.state.rev;
    function words(n) { return el("p", {}, w("team_delete_text", { people: peopleCount(n) })); }
    P.dialog({ title: w("team_delete_title", { name: team.name }), body: [words(members)],
      action: { label: w("team_delete"), kind: "danger", run: function (dlg) {
        return P.act("api/team-delete", { rev: rev, id: id }).then(function (r) {
          if (r.code === "stale" && P.S.state) {          // what is about to be deleted may be another team by now
            var now = P.S.state.teams[id];
            dlg.say(now ? r.error : w("team_gone"));
            if (!now) return false;
            rev = P.S.state.rev;
            dlg.title(w("team_delete_title", { name: now.name }));
            dlg.body(words(membersOf(id).length));
            return false;
          }
          if (!r.ok) { dlg.say(r.error); return false; }
          P.saved(r);
          P.go({ tab: "teams", id: "" });
          return P.reload().then(function () { return true; });
        });
      } } });
  }

  Object.assign(P, { teams: { list: list, detail: detail }, openTeam: openTeam });
})(window);
