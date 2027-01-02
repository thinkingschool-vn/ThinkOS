/* page-activity.js - the Activity tab: how much each team uses AI and who needs help, one team, and the same numbers on a
   person's own page.

   Numbers are never ranked or coloured: using more is not doing better. What is not known (null) is said, never 0. */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;
  var PERIODS = [7, 30];
  var JOBS = ["running", "waiting", "failed", "asks", "stopped_loops"];
  var LEAST_ASKS = 5, LEAST_USD = 0.01, MOST_TIMES = 10;      // a percent of less says nothing; of more, only "over 10 times"
  var period = PERIODS[0], helpOpen = false, daysOpen = false;      // as long as the page is open

  // ---- numbers and days as text ----

  // "+18%", or "" when there is nothing to compare with, or less than `least`.
  function change(now, before, least) {
    if (typeof now !== "number" || !before || before < (least || 0)) return "";
    if (now > before * MOST_TIMES) return w("act_times", { n: MOST_TIMES });
    var percent = Math.round((now - before) / before * 100) || 0;       // no "-0"
    return (percent > 0 ? "+" : "") + percent.toLocaleString(P.locale()) + "%";
  }
  // The days of a chart with the height of each bar in percent. None when they could not be read.
  function bars(days) {
    if (days.some(function (d) { return d.asks === null; })) return [];
    var most = Math.max.apply(null, days.map(function (d) { return d.asks; }).concat(1));
    return days.map(function (d) { return { day: d.day, asks: d.asks, height: Math.round(d.asks / most * 100) }; });
  }
  function count(key, n) { return w("act_n_" + key + (n === 1 ? "_one" : ""), { n: n.toLocaleString(P.locale()) }); }
  function usd(n) { return w("act_usd", { n: P.spent(n, P.lang()) }); }
  function date(day) {
    var p = day.split("-");
    // Browsers write a short Vietnamese day as 28-12; the rest of the page says 28/12.
    return new Date(Number(p[0]), p[1] - 1, Number(p[2])).toLocaleDateString(P.locale(), { day: "2-digit", month: "2-digit" }).replace("-", "/");
  }
  function unread() { return el("span", { class: "st-unread" }, w("act_unreadable")); }
  function known(n, draw) { return n === null || n === undefined ? unread() : draw(n); }
  function sub(text) { return text ? el("span", { class: "st-cell-sub" }, text) : null; }
  function hint(text) { return el("p", { class: "st-hint" }, text); }

  // `today` is the server's: the last day of the answer.
  function when(day, today) {
    var ago = Math.round((Date.parse(today) - Date.parse(day)) / 86400000);
    return ago === 0 ? w("act_today") : ago === 1 ? w("act_yesterday") : date(day);
  }
  // Only so many days are read, and a manager sees them from the day somebody came into the team: neither is a "never".
  function never(row) { return row.none_in_days ? w("act_none_in", { n: row.none_in_days }) : w(row.held_back ? "act_never_since" : "act_never"); }
  function lastUse(row, a) {
    if (!row.last_day) return a.readable.usage && a.readable.groups ? never(row) : unread();
    if (!row.last_at) return when(row.last_day, a.to);
    var at = new Date(row.last_at * 1000), here = [at.getFullYear(), at.getMonth() + 1, at.getDate()].map(function (n) { return String(n).padStart(2, "0"); }).join("-");
    // A browser in another time zone may have another day for it: then its own day and time together.
    return here !== row.last_day ? P.dateTime(row.last_at)
      : when(row.last_day, a.to) + ", " + at.toLocaleTimeString(P.locale(), { hour: "2-digit", minute: "2-digit" });
  }

  function asksCell(x) { return known(x.asks, function (n) { return [n.toLocaleString(P.locale()), delta(n, x.asks_before, LEAST_ASKS)]; }); }
  function delta(now, before, least) {
    var text = change(now, before, least);
    return text ? el("span", { class: "st-delta" }, text, el("span", { class: "st-sr" }, " " + w("act_than_before"))) : null;
  }
  // Turns that cost nothing here or whose price is not known are never silently free.
  function costCell(x) {
    return known(x.cost_usd, function (n) {
      return [el("span", { class: "st-usd" }, usd(n)), delta(n, x.cost_before, LEAST_USD), sub(x.plan_asks && count("plan", x.plan_asks)), sub(x.unpriced_asks && count("unpriced", x.unpriced_asks))];
    });
  }
  // `calls` went through, `failed` did not: the first number is both, so "0 calls" never stands beside failed ones.
  function callsCell(row, a) {
    if (a.connections_log === false) return sub(w("act_no_log"));
    return known(row.calls, function (n) {
      var failed = row.failed || 0, all = n + failed;
      var said = !failed ? "" : n ? count("calls_failed", failed) : w(failed === 1 ? "act_all_failed_one" : "act_all_failed");
      return [count("calls", all), sub(said), sub(row.other_connections && w("act_other"))];
    });
  }
  function jobsCell(row) {
    return known(row.jobs, function (jobs) {
      return JOBS.filter(function (k) { return jobs[k]; }).map(function (k) { return count("job_" + k, jobs[k]); }).join(", ") || w("act_no_jobs");
    });
  }

  // ---- asking the server ----

  // One for each thing on the page. Only the answer to the newest question counts. `box` is where it was drawn last: an
  // answer fills that again, not the whole page, so nobody typing somewhere else is disturbed.
  function slot() { return { subject: null, key: "", path: "", seq: 0, asking: false, busy: false, stale: false, answer: null, error: null, box: null, paint: null }; }
  var slots = { all: slot(), team: slot(), person: slot() };

  // `subject`: of whom these numbers are. A change of it takes the old ones away; a change of the period leaves them.
  function part(name, subject, path, draw) {
    var s = slots[name], key = subject + "|" + period;
    if (s.subject !== subject) Object.assign(s, { subject: subject, answer: null, error: null });
    s.box = el("div", { class: "st-act-part" });
    s.paint = function () {
      var had = s.box.contains(document.activeElement), focused = had && document.activeElement.getAttribute("data-k");
      s.box.setAttribute("aria-busy", s.busy ? "true" : "false");
      P.fill(s.box, draw(s.answer, s.error, s.error ? P.failed(s.error.error, function () { ask(s); }) : null),
        s.busy && s.answer ? el("p", { class: "st-sr", role: "status" }, w("loading")) : null);
      // What had the focus is gone (the button to try again, a row): to the heading of the team, else to the period.
      if (had && !(focused && P.focusOn(focused))) P.focusOn(name === "team" ? "detail" : "days-" + period);
      if (!s.busy) P.focusLate();
    };
    s.path = path + "days=" + period;
    if (s.key !== key || s.stale) { s.key = key; ask(s); } else s.paint();
    return s.box;
  }
  // `quiet`: nobody asked for this look, so a stumble of the server changes nothing.
  function ask(s, quiet) {
    var mine = ++s.seq;
    s.asking = true;
    s.stale = false;
    if (!quiet) { s.busy = true; s.error = null; s.paint(); }
    P.get(s.path).then(function (r) {
      if (mine !== s.seq) return;
      var out = r.status === 401 || r.status === 403;
      s.asking = s.busy = false;
      if (quiet && !r.ok && !out && r.status !== 404) return;
      if (quiet && r.ok && !s.error && JSON.stringify(r) === JSON.stringify(s.answer)) return;
      if (out) forget();
      if (r.ok || r.status === 404) s.answer = r.ok ? r : null;
      s.error = r.ok ? null : r;
      s.paint();
      if (out || r.status === 404) P.reload(true);      // the rest of the page may have to go as well
    });
  }
  function each(fn) { Object.keys(slots).forEach(function (name) { fn(slots[name]); }); }
  function forget() { each(function (s) { s.answer = null; if (s.box && s.box.isConnected) s.paint(); }); }
  function stale() { each(function (s) { s.stale = true; }); }
  // Not the numbers on a person's page: whoever reads their rights there did not ask for them every half minute.
  function look() { each(function (s) { if (s !== slots.person && s.box && s.box.isConnected && !s.asking) ask(s, true); }); }

  // ---- parts of the views ----

  function periods() {
    return el("div", { class: "uk-seg", role: "group", "aria-label": w("act_period") }, PERIODS.map(function (days) {
      return el("button", { type: "button", class: "uk-seg-btn", "data-k": "days-" + days, "aria-pressed": days === period ? "true" : "false",
        on: { click: function () { if (days !== period) { period = days; P.redraw(); } } } }, w("act_days", { n: days }));
    }));
  }
  function range(a) { return a ? hint(w("act_range", { from: date(a.from), to: date(a.to) })) : null; }
  function untold(a) {
    return ["untold", "untold_locked"].map(function (k) { return a[k] ? hint(w("act_" + k + (a[k] === 1 ? "_one" : ""), { n: a[k] })) : null; });
  }

  // A real table. On a phone each row is a card, so every cell carries its name; the roles keep it a table there.
  // rows: {head, cells, note, kind}; `note`: one cell in place of all.
  function table(label, heads, rows) {
    function cell(content, name) {
      return el("td", { role: "cell" }, el("span", { class: "st-cell-name", "aria-hidden": "true" }, name), el("div", { class: "st-cell" }, content));
    }
    return el("table", { class: "st-table", role: "table", "aria-label": label },
      el("thead", { role: "rowgroup" }, el("tr", { role: "row" }, heads.map(function (h) { return el("th", { role: "columnheader", scope: "col" }, h); }))),
      el("tbody", { role: "rowgroup" }, rows.map(function (r) {
        return el("tr", { role: "row", class: r.kind || null }, el("th", { role: "rowheader", scope: "row" }, r.head),
          r.note ? el("td", { role: "cell", colspan: heads.length - 1 }, el("div", { class: "st-cell" }, r.note))
            : r.cells.map(function (c, i) { return cell(c, heads[i + 1]); }));
      })));
  }
  function opener(key, name, press, more) {
    return el("button", Object.assign({ type: "button", class: "st-opener", "data-k": key, on: { click: press } }, more), name);
  }

  function chart(days) {
    var all = bars(days);
    if (!all.some(function (b) { return b.asks; })) return null;
    var few = all.length <= 7, most = Math.max.apply(null, all.map(function (b) { return b.asks; }));
    function column(b) {
      var bar = el("span", { class: "st-bar" }, few ? el("span", { class: "st-col-n" }, b.asks.toLocaleString(P.locale())) : null);
      bar.style.setProperty("--h", b.height + "%");
      return el("span", { class: "st-col", title: date(b.day) + ": " + count("asks", b.asks) },
        el("span", { class: "st-track" }, bar), few ? el("span", { class: "st-col-day" }, date(b.day)) : null);
    }
    var title = w("act_per_day") + (few ? "" : ". " + w("act_most", { n: most.toLocaleString(P.locale()) }));
    return el("figure", { class: "st-chart" }, el("figcaption", {}, title),
      el("div", { class: "st-bars" + (few ? " st-bars-few" : ""), "aria-hidden": "true" }, all.map(column)),
      few ? null : el("div", { class: "st-axis", "aria-hidden": "true" }, [0, all.length >> 1, all.length - 1].map(function (i) {
        return el("span", {}, date(all[i].day));
      })),
      few ? el("div", { class: "st-sr" }, dayTable(all))
        : el("details", { class: "st-help", open: daysOpen, on: { toggle: function (e) { daysOpen = e.target.open; } } },
          el("summary", { "data-k": "act-by-day" }, w("act_by_day")), dayTable(all)));
  }
  function dayTable(all) {
    return el("table", { class: "st-days" }, el("caption", { class: "st-sr" }, w("act_per_day")),
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, w("act_day")), el("th", { scope: "col" }, w("act_h_asks")))),
      el("tbody", {}, all.map(function (b) {
        return el("tr", {}, el("th", { scope: "row" }, date(b.day)), el("td", {}, b.asks.toLocaleString(P.locale())));
      })));
  }

  function things(rows) {
    return el("ul", { class: "st-things" }, rows.map(function (r) { return el("li", {}, el("strong", {}, r[0]), " ", r[1]); }));
  }
  // [[name, what was done with it]]. Those without a name cannot be told apart: one line with their sum.
  function connectionRows(a) {
    var all = a.connections || [], nameless = all.filter(function (c) { return !c.label; });
    var gone = nameless.reduce(function (sum, c) {
      return { label: "", reads: sum.reads + c.reads, writes: sum.writes + c.writes, failed: sum.failed + c.failed };
    }, { label: "", reads: 0, writes: 0, failed: 0 });
    return all.filter(function (c) { return c.label; }).concat(nameless.length ? gone : []).map(function (c) {
      var parts = ["reads", "writes", "failed"].filter(function (k) { return c[k]; }).map(function (k) { return count(k, c[k]); });
      return [c.label || w("act_conn_gone"), parts.join(", ")];
    });
  }
  function connectionsFrom(a) { return a.connections_log === false ? w("act_conn_no_log") : a.connections_from ? w("act_conn_from", { date: date(a.connections_from) }) : ""; }
  function connections(a) {
    var rows = connectionRows(a), since = connectionsFrom(a);
    if (a.connections && !rows.length && !since) return null;
    return [el("h3", {}, w("grp_connections")), since ? hint(since) : null, a.connections ? things(rows) : el("p", {}, unread())];
  }
  function groups(a) {
    if (a.groups && !a.groups.length) return null;
    return [el("h3", {}, w("act_groups")), !a.groups ? el("p", {}, unread()) : things(a.groups.map(function (g) {
      var parts = [count("messages", g.messages), g.asks === null ? "" : count("asks", g.asks), g.last_day ? when(g.last_day, a.to) : ""];
      return [g.name, parts.filter(Boolean).join(", ")];
    }))];
  }
  function help() {
    var words = [["act_h_active", "act_help_active"], ["act_h_asks", "act_help_asks"], ["act_h_cost", "act_help_cost"],
      ["act_h_change", "act_help_change"], ["grp_connections", "act_help_calls"]];
    return el("details", { class: "st-help", open: helpOpen, on: { toggle: function (e) { helpOpen = e.target.open; } } },
      el("summary", { "data-k": "act-help" }, w("act_help")),
      el("dl", {}, words.map(function (x) { return [el("dt", {}, w(x[0])), el("dd", {}, w(x[1]))]; })));
  }

  // ---- what needs attention ----

  function personOf(id) { return P.S.state.people.find(function (p) { return p.id === id; }); }
  function openPerson(id, key, team) { P.go({ tab: "people", id: id, via: { from: P.hashOf(P.S.route), key: key, team: team } }); }
  function deed(item, key) {
    var id = item.person.id, person = personOf(id);
    if (item.action === "limit" && person) P.openRights("person", id, "limit");
    else if (item.action === "new_link" && person) P.newLink(person);
    else openPerson(id, key, item.team);
  }
  // The sentence and the button of one thing: {text, label}.
  function line(item) {
    var variant = item.count === 1 ? "_one" : item.kind === "quiet" && !item.since ? "_unknown" : "";
    if (item.kind === "connection" && !item.connection) variant = "_gone";
    var about = { name: item.person.name, n: item.count, connection: item.connection,
      date: item.since ? date(item.since) : "" };
    return { text: w("act_line_" + item.kind + variant, about), label: w("act_do_" + item.action) };
  }
  function attention(a) {
    var complete = Object.keys(a.readable).every(function (k) { return a.readable[k]; }), skipped = a.untold || a.untold_locked || a.no_record, keys = {};
    return el("section", { class: "st-attention" }, el("h2", { class: "st-sub", tabindex: "-1", "data-k": "attn" }, w("act_attention")),
      a.attention.length ? el("ul", { class: "st-attn" }, a.attention.map(function (item, i) {
        var said = line(item), key = ["attn", item.kind, item.person.id, item.connection || ""].join("-");
        if (P.has(keys, key)) key += "-" + i;           // a second connection without a name
        keys[key] = true;
        return el("li", { class: "st-deed" }, el("p", { id: "stAttn" + i }, said.text),
          P.button(said.label, "", function () { deed(item, key); }, { "data-k": key, "aria-describedby": "stAttn" + i }));
      })) : complete && !skipped ? el("p", {}, w("act_calm")) : null,
      a.attention_more ? hint(w("act_more", { n: a.attention_more })) : null,
      complete ? null : hint(w("act_partial")), skipped ? hint(w("act_not_looked")) : null);
  }

  // ---- all teams ----

  function teamRow(id, name, x) {
    var open = P.S.route.id === id, key = "activity-" + id;
    return { kind: open ? "st-tr-open" : "", cells: numbers(x), head: opener(key, name, function () {
      P.go({ tab: "activity", id: open ? "" : id });
      if (open) P.focusOn(key);
    }, { "aria-expanded": open ? "true" : "false" }) };
  }
  function numbers(x) {
    return [known(x.active, function (n) { return n.toLocaleString(P.locale()) + "/" + x.members.toLocaleString(P.locale()); }), asksCell(x), costCell(x)];
  }
  function teamsTable(a) {
    var rows = a.teams.slice().sort(P.byName).map(function (t) { return teamRow(t.id, t.name, t); });
    if (a.loose && a.loose.members) rows.push(teamRow(P.LOOSE, w("act_loose"), a.loose));
    if (a.total) rows.push({ kind: "st-tr-total", head: w("act_total"), cells: numbers(a.total) });
    return table(w("act_by_teams"), [w("f_team"), w("act_h_active"), w("act_h_asks"), w("act_h_cost")], rows);
  }
  function heldBack(a) { return a.teams.some(function (t) { return t.held_back; }); }
  // Is it certain that nobody used AI? Not with somebody who is in no number, nor with days a manager may not see.
  function unused(a) {
    return !heldBack(a) && !a.untold && !a.untold_locked && !a.no_record && !(a.gone && a.gone.asks) && (a.total ? [a.total] : a.teams).every(function (x) { return x.active === 0; });
  }
  function notes(a) {
    var twice = P.S.state.people.some(function (p) { return p.teams.length > 1; });
    return el("div", { class: "st-act-notes" },
      twice ? hint(w("act_twice") + (a.total ? " " + w("act_twice_total") : "")) : null,
      heldBack(a) ? hint(w("act_held")) : null,
      a.gone && a.gone.asks ? hint(w("act_gone", { asks: count("asks", a.gone.asks), cost: usd(a.gone.cost_usd) })) : null,
      untold(a), a.no_record ? hint(w(a.no_record === 1 ? "act_no_record_one" : "act_no_record", { n: a.no_record })) : null);
  }
  function overview(a, _error, failed) {
    var head = el("div", { class: "st-act-head" }, el("div", {}, range(a)), periods());
    if (!a) return [head, failed || P.loading(5)];
    var table = !a.teams.length && !P.S.owner ? el("p", {}, w("teams_none_manager"))
      : [unused(a) ? el("p", {}, w("act_none" + a.days)) : null, teamsTable(a)];
    return [head, failed, attention(a), el("section", {}, el("h2", { class: "st-sub" }, w("act_by_teams")), table, notes(a)), help()];
  }

  function tab() {
    var id = P.S.route.id, phone = P.isPhone();
    return el("div", { class: "st-act" + (id ? " st-open" : "") },
      id && phone ? null : el("section", { class: "st-act-all", "aria-label": w("tab_activity") }, part("all", "all", "api/activity?", overview)),
      id ? el("section", { class: "st-detail st-act-team", "aria-label": w("details") }, team(id)) : null);
  }

  // ---- one team ----

  function personRow(row, a) {
    var key = "act-person-" + row.id;
    return {
      head: [opener(key, row.name, function () { openPerson(row.id, key, a.id); }), sub(row.also_elsewhere && w("act_elsewhere")),
        sub(row.seen_from && row.seen_from <= a.to && w("act_from", { date: date(row.seen_from) }))],
      note: row.seen_from > a.to ? w("act_starts", { date: date(row.seen_from) }) : null,
      cells: [asksCell(row), costCell(row), callsCell(row, a), jobsCell(row), lastUse(row, a)],
    };
  }
  function team(id) {
    var known = P.has(P.S.state.teams, id) && P.S.state.teams[id], loose = id === P.LOOSE && P.S.owner, phone = P.isPhone();
    var back = el("div", { class: "st-back" }, P.button([P.icon("back"), w("tab_activity")], "txt", P.back));
    if (!known && !loose) return [back, P.empty(w("team_gone"), phone ? null : P.button(w("close"), "", P.back, { "data-k": "act-close" }))];
    return [back, el("header", { class: "st-head st-act-head" }, el("h2", { tabindex: "-1", "data-k": "detail" }, loose ? w("act_loose") : known.name),
      phone ? null : P.button(w("close"), "", P.back, { "data-k": "act-close" })),
      part("team", id, "api/activity-team?id=" + encodeURIComponent(loose ? "" : id) + "&", function (a, error, failed) {
        var head = el("div", { class: "st-act-head" }, el("div", {}, range(a)), phone ? periods() : null);
        if (error && error.status === 404) return P.empty(w("team_gone"));
        return a ? [head, failed, teamBody(a), phone ? help() : null] : [head, failed || P.loading(4)];
      })];
  }
  function teamBody(a) {
    var heads = [w("tab_people"), w("act_h_asks"), w("act_h_cost"), w("grp_connections"), w("grp_background"), w("act_h_last")];
    var rows = a.people.slice().sort(P.byName).map(function (row) { return personRow(row, a); });
    return [chart(a.days), rows.length ? table(w("tab_people"), heads, rows) : P.empty(w("act_nobody")), untold(a), groups(a), connections(a)];
  }

  // ---- on a person's own page ----

  // Which of their teams to look at: to a manager the days and connections differ by team. The one they were opened from
  // first. The owner sees the same in each.
  function teamOf(person) {
    var from = P.S.route.via && P.S.route.via.team;
    return person.teams.indexOf(from) >= 0 ? from : person.teams.slice().sort(function (a, b) {
      var teams = P.S.state.teams;
      return P.has(teams, a) && P.has(teams, b) ? teams[a].name.localeCompare(teams[b].name, P.locale()) : 0;
    })[0] || "";
  }
  // null for somebody who never came in or has no record: there is nothing of theirs.
  function person(id) {
    var who = personOf(id), at = who ? teamOf(who) : "", named = P.has(P.S.state.teams, at) && P.S.state.teams[at];
    if (!who || !who.joined || who.record === false) return null;
    var path = "api/activity-team?id=" + encodeURIComponent(at) + "&person=" + encodeURIComponent(id) + "&";
    var byTeam = !P.S.owner && who.teams.length > 1 && named ? named.name : "";
    return el("section", { class: "st-act-person" }, part("person", id + "/" + at, path, function (a, error, failed) {
      if (error && error.status === 404) return null;                 // not theirs to see
      return [el("div", { class: "st-h3-row" }, el("h3", {}, w("act_person")), periods()), range(a), failed,
        a ? personBody(a, byTeam) : failed ? null : P.loading(3)];
    }));
  }
  function personBody(a, byTeam) {
    var row = a.people[0];
    if (!row) return untold(a);
    var notes = [byTeam && w("act_by_team", { name: byTeam }), row.also_elsewhere && !P.S.owner && w("act_elsewhere"),
      row.seen_from && w(row.seen_from > a.to ? "act_starts" : "act_from", { date: date(row.seen_from) })];
    var calls = [callsCell(row, a), connectionRows(a).map(function (c) { return sub(c[0] + ": " + c[1]); }), sub(connectionsFrom(a))];
    var facts = [["act_h_asks", asksCell(row)], ["act_h_cost", costCell(row)], ["grp_connections", calls],
      ["grp_background", jobsCell(row)], ["act_h_last", lastUse(row, a)]];
    return [notes.filter(Boolean).map(hint), row.seen_from > a.to ? null : [chart(a.days),
      el("dl", { class: "st-facts" }, facts.map(function (f) { return [el("dt", {}, w(f[0])), el("dd", {}, f[1])]; }))]];
  }

  Object.assign(P, { activity: { tab: tab, team: team, person: person, look: look, stale: stale, forget: forget }, change: change, bars: bars, line: line });
})(window);
