/* page-people.js - the people of the Staff page: the list, and one person with their rights and what can be done. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;
  var STATE_ICONS = { active: "check", invited: "clock", expired: "warn", reset: "key", capped: "gauge", locked: "lock", leaving: "out", none: "none" };
  var SEARCH_FROM = 8;        // a search box only once the list is longer than this
  var typed = "";             // what is in it

  function stateBadge(person) {
    var state = P.stateOf(person);
    return el("span", { class: "st-state st-state-" + state }, P.icon(STATE_ICONS[state]), w("state_" + state));
  }
  function roleName(person) { return person.role ? w("role_" + person.role) : w("role_none"); }
  function teamNames(person) {
    var teams = P.S.state.teams;
    return person.teams.filter(function (t) { return teams[t]; }).map(function (t) { return teams[t].name; });
  }
  function byName(a, b) { return a.name.localeCompare(b.name, P.locale()) || a.id.localeCompare(b.id); }

  // ---- the list ----

  function personRow(person, open) {
    return el("button", { type: "button", class: "uk-row st-row", "data-k": "person-" + person.id, "aria-current": open ? "true" : null,
      on: { click: function () { P.go({ tab: "people", id: person.id }); } } },
      el("span", { class: "st-row-main" }, el("span", { class: "st-row-name" }, person.name),
        el("span", { class: "st-row-sub" }, [roleName(person)].concat(teamNames(person)).join(" · "))),
      el("span", { class: "st-row-side" }, stateBadge(person),
        el("span", { class: "st-row-sub" }, P.money(person.spent_today, person.limit, P.lang()))));
  }

  function list(openId) {
    var people = P.S.state.people.slice().sort(byName), left = leftovers();
    if (!people.length && left) return left;
    if (!people.length) {
      var ready = P.mayInvite();
      return P.empty(P.S.owner ? w("people_none") : w(Object.keys(P.S.state.teams).length ? "people_none_manager" : "teams_none_manager"),
        ready ? P.button(w("invite"), "pri", P.openInvite) : null);
    }
    var rows = el("div", { class: "st-rows" });
    function draw() {
      var q = plain(typed);
      var found = people.filter(function (p) { return !q || plain([p.name, p.id].concat(teamNames(p)).join(" ")).indexOf(q) >= 0; });
      P.fill(rows, found.length ? found.map(function (p) { return personRow(p, p.id === openId); }) : P.empty(w("search_none")));
    }
    draw();
    if (people.length <= SEARCH_FROM) { typed = ""; draw(); return [left, rows]; }
    var box = P.input({ "aria-label": w("people_search"), placeholder: w("people_search"), "data-k": "search", value: typed,
      on: { input: function () { typed = box.value; draw(); } } });
    return [left, el("div", { class: "st-search" }, box), rows];
  }
  // People let go whose record could not be taken away at the very end: no account, so nothing but going on.
  function leftovers() {
    var ids = (P.S.state.leftovers || []).map(function (l) { return l.id; });
    return ids.length ? el("div", { class: "st-leftovers" }, ids.map(function (id) {
      return el("div", { class: "st-leftover" }, el("div", { class: "st-row-main" }, el("span", { class: "st-row-name" }, id),
        el("span", { class: "st-state st-state-expired" }, P.icon("warn"), w("leftover_state"))),
        P.button(w("go_on"), "", function () { P.finishLeave(id); }, { "data-k": "left-" + id }));
    })) : null;
  }
  function plain(text) { return String(text).replace(/[đĐ]/g, "d").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim(); }

  // ---- rights, the same table for a person and a team ----

  var GROUPS = [["brain", "grp_brains"], ["connection", "grp_connections"], ["ai", "grp_ai"], ["background", "grp_more"], ["channel", "grp_more"]];

  function rightsTable(rows, withFrom) {
    var groups = [];
    GROUPS.forEach(function (g) {
      var mine = rows.filter(function (r) { return r.kind === g[0]; });
      if (!mine.length) return;
      var last = groups[groups.length - 1];
      if (last && last.title === g[1]) last.rows = last.rows.concat(mine);
      else groups.push({ title: g[1], rows: mine });
    });
    return groups.map(function (g) {
      return el("section", { class: "st-rights" }, el("h4", {}, w(g.title)), el("ul", {}, g.rows.map(function (r) {
        return el("li", {}, el("span", { class: "st-right-name" }, r.label,
          r.missing ? el("span", { class: "st-gone" }, P.icon("warn"), w("gone")) : null),
          el("span", { class: "st-right-level" + (r.kind === "ai" ? " st-right-ai" : r.kind === "connection" && r.level === w("connection_full") ? " st-strong" : "") }, r.level),
          withFrom ? el("span", { class: "st-right-from" }, w("from", { place: r.from })) : null);
      })));
    });
  }

  // ---- one person ----

  function fact(name, value) { return value ? [el("dt", {}, name), el("dd", {}, value)] : null; }

  function stateLine(person) {
    var state = P.stateOf(person);
    if (state === "invited" || state === "reset") return w("line_" + state, { date: P.dateTime(person.invite.expires) });
    if (state === "locked") return w(person.locked_by === "manager" ? "line_locked_manager" : "line_locked_owner");
    return state === "expired" ? w("line_expired") : state === "capped" ? w("line_capped") : "";
  }

  function facts(person) {
    var ctx = P.ctx(), from = P.limitFrom(person, ctx), teams = teamNames(person);
    var runs = (person.manages || []).filter(function (t) { return ctx.teams[t]; }).map(function (t) { return ctx.teams[t].name; });
    return el("dl", { class: "st-facts" },
      fact(w("f_id"), person.id), fact(w("f_role"), roleName(person)), fact(w("f_team"), teams.join(", ") || w("no_team")),
      fact(w("f_runs"), runs.join(", ")), fact(w("f_spent"), P.money(person.spent_today, person.limit, P.lang())),
      fact(w("f_limit"), P.limitText(person.limit, P.lang()) + (from ? " · " + from : "")));
  }

  // One thing that can be done: what it means on the left, its button on the right.
  function deed(text, button) { return el("div", { class: "st-deed" }, el("p", {}, text), button); }

  function deeds(person) {
    var can = person.can, state = P.stateOf(person), rows = [];
    if (can.invite_again) rows.push(deed(w("do_link_hint"), P.button(w("do_link"), state === "expired" ? "pri" : "", function () { P.newLink(person); }, { "data-k": "link" })));
    if (P.S.owner) {
      rows.push(deed(w("do_chat_hint"), el("a", { class: "uk-btn", href: "/view-as?id=" + encodeURIComponent(person.id), target: "_blank", rel: "noopener" }, w("do_chat"))));
      if (person.joined && person.status === "active") rows.push(deed(w("do_reset_hint"), P.button(w("do_reset"), "", function () { P.resetPassword(person); }, { "data-k": "reset" })));
    }
    if (can.lock) rows.push(deed(w("do_lock_hint"), P.button(w("do_lock"), "", function () { P.lockPerson(person); }, { "data-k": "lock" })));
    if (can.unlock) rows.push(deed(w(person.leaving ? "do_unlock_leaving" : "do_unlock_hint"), P.button(w("do_unlock"), "", function () { P.unlockPerson(person); }, { "data-k": "lock" })));
    if (P.S.owner && !person.leaving) rows.push(deed(w("do_leave_hint"), P.button(w("do_leave"), "danger", function () { P.openLeave(person); }, { "data-k": "leave" })));
    return rows;
  }

  function detail(id) {
    var person = P.S.state.people.find(function (p) { return p.id === id; });
    if (!person) return P.empty(w("person_gone"));
    var owner = P.S.owner, line = stateLine(person), rows = P.grantRows(person, P.ctx()), why = owner ? "" : P.whyNot(person), does = deeds(person);
    return [
      el("header", { class: "st-head" }, el("h2", { tabindex: "-1", "data-k": "detail" }, person.name), stateBadge(person),
        line ? el("p", { class: "st-head-line" }, line) : null),
      person.leaving && owner ? P.note("warn", w("leaving_note"), P.button(w("go_on"), "", function () { P.openLeave(person); })) : null,
      owner && person.record === false ? P.note("warn", w("none_note")) : null,
      facts(person),
      owner ? el("div", { class: "st-actions" },
        P.button(w("edit_info"), "", function () { P.openInfo(person); }, { "data-k": "info" }),
        P.button(w("edit_rights"), "", function () { P.openRights("person", person.id); }, { "data-k": "rights" })) : null,
      P.activity.person(id),
      el("h3", {}, w("rights")),
      rows.length ? rightsTable(rows, true) : P.empty(w("rights_none")),
      !owner && person.elsewhere ? el("p", { class: "st-hint" }, w("elsewhere")) : null,
      does.length || why ? el("h3", {}, w("account")) : null,
      why ? P.note("info", w(why)) : null,
      does,
    ];
  }

  Object.assign(P, { people: { list: list, detail: detail }, rightsTable: rightsTable, roleName: roleName, byName: byName, personRow: personRow });
})(window);
