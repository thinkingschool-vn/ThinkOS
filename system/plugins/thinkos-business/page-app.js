/* page-app.js - the Staff page itself: what it knows (P.S), loading it, which tab and whom it shows, and drawing that.

   The open tab and person are in the address after "#". A person opened from the Activity tab keeps where that was
   (route.via: {from: its address, key: what was pressed, team}), and going back leads there. On a phone Back leaves what
   is open one view at a time: through the dashboard when the page is in it (P.backCloses, S.outs), else with entries of its
   own (S.stepped: how many). */
(function (root) {
  "use strict";

  var P = root.ThinkStaff, el = P.el, w = P.w;
  var host = document.getElementById("stHost");
  var LOOK_AGAIN_MS = 30000;
  var phone = root.matchMedia("(max-width: 860px)");
  // state: api/state; options: api/options, the owner's only; failed: why there is no state; notices: what has to be read.
  var S = P.S = { state: null, options: null, owner: false, failed: null, notices: [], route: here(), stepped: steps(), outs: [] };

  P.ctx = function () { return Object.assign({ lang: P.lang() }, S.options, S.state); };

  // ---- talking to the server ----

  var loads = 0;
  // `quiet`: nobody asked for this look, so an answer that failed or says the same changes nothing on the page.
  P.reload = function (quiet) {
    var mine = quiet ? loads : ++loads;      // a quiet look never takes the place of one that was asked for
    return P.get("api/state").then(function (r) {
      var owner = r.ok && r.role === "owner";
      return (owner ? P.get("api/options") : Promise.resolve(null)).then(function (o) {
        if (mine !== loads) return;             // a later look is on its way: that one is newer
        var bad = !r.ok ? r : o && !o.ok ? o : null;
        var out = bad && (bad.status === 401 || bad.status === 403);      // no right to see these names any more
        if (quiet && !out && (bad || !mayLookAgain() || JSON.stringify([r, o]) === JSON.stringify([S.state, S.options]))) return;
        if (bad && S.state && bad.code !== "store_broken" && !out) {
          P.notice("error", bad.error);         // what is on the page stays, and the line says it may be old
          return;
        }
        S.failed = bad;
        S.owner = owner;
        S.state = bad ? null : r;
        S.options = bad ? null : o;
        if (!quiet) P.activity.stale();         // after an action its numbers may be others
        if (bad) P.activity.forget();
        draw();
      });
    });
  };
  // One action. A form sends the revision it was opened with (`body.rev`), since the page may have looked again under it;
  // without one the version of now counts. When somebody else was faster the new state is loaded first.
  P.act = function (path, body) {
    return P.post(path, Object.assign({ rev: S.state ? S.state.rev : null }, body)).then(function (r) {
      if (typeof r.rev === "number" && S.state && r.code !== "stale") S.state = Object.assign({}, S.state, { rev: r.rev });
      if (r.code !== "stale") return r;
      return P.reload().then(function () { return Object.assign({}, r, { error: w("stale_loaded") }); });
    });
  };
  // An action with no dialog of its own: what went wrong stands at the top of the page.
  P.direct = function (path, body, done) {
    if (S.busy) return;
    S.busy = true;
    P.act(path, body).then(function (r) {
      S.busy = false;
      if (!r.ok) { P.notice("error", r.error); return; }
      done(r);
      P.reload();
    });
  };

  // ---- lines that stay until they are closed ----

  // `action`: {label, run}, a button in the line; pressing it closes the line.
  P.notice = function (kind, text, action) {
    S.notices = S.notices.filter(function (n) { return n.text !== text; }).concat([{ kind: kind, text: text, action: action }]);
    drawNotices();
  };
  // Invite links that a change took back: their owners are named, since a new one has to be made.
  P.saved = function (answer) {
    var names = (answer.links_ended || []).map(function (id) {
      var person = S.state && S.state.people.find(function (p) { return p.id === id; });
      return person ? person.name : id;
    });
    if (names.length) P.notice("warn", w("links_ended", { names: names.join(", ") }));
  };
  function drawNotices() {
    var box = document.getElementById("stNotices");
    if (!box) return;
    P.fill(box, S.notices.map(function (n) {
      function gone() { S.notices = S.notices.filter(function (m) { return m !== n; }); drawNotices(); }
      var line = P.note(n.kind, n.text, n.action ? P.button(n.action.label, "", function () { gone(); n.action.run(); }) : null);
      line.append(P.iconButton("x", w("close"), gone));
      return line;
    }));
  }

  // ---- where the page is ----

  // Where the address says the page is, with what the browser kept of how it got there.
  function here() {
    var route = P.routeOf(root.location.hash), kept = root.history.state, via = kept && kept.via;
    return route.tab === "people" && route.id && via ? Object.assign({}, route, { via: via }) : route;
  }
  function steps() { return (root.history.state && root.history.state.steps) || 0; }
  function before(route) { return route.via ? P.routeOf(route.via.from) : { tab: route.tab, id: "" }; }
  // How many views lie under this one.
  function depth(route) { return !route.id ? 0 : 1 + depth(before(route)); }

  P.go = function (route) {
    var was = depth(S.route), now = depth(route), into = phone.matches && now > was;
    S.late = null;
    S.kept = null;              // a form of the page is left for good with its tab
    S.route = route;
    S.notices = S.notices.filter(function (n) { return n.kind !== "error"; });
    if (into) {
      var out = P.backCloses(function () { upOne(); });       // one of its own for each view: they are told apart by it
      if (out) S.outs.push(out); else S.stepped++;
    } else while (S.outs.length > now) S.outs.pop()();
    root.history[into && S.stepped ? "pushState" : "replaceState"]({ via: route.via || null, steps: S.stepped }, "", P.hashOf(route));
    P.activity.stale();         // opening something asks the server about it
    draw();
    if (route.id && (phone.matches || route.via || route.tab === "activity")) toDetail();
  };
  function toDetail() {
    var title = host.querySelector(".st-detail h2");
    if (phone.matches) root.scrollTo(0, 0);
    else if (title) title.scrollIntoView({ block: "start" });
    if (title) title.focus({ preventScroll: true });
    else Array.prototype.some.call(host.querySelectorAll(".st-detail button"), function (b) {     // nobody there: the way out
      b.focus({ preventScroll: true });
      return document.activeElement === b;
    });
  }
  P.back = function () {
    if (S.stepped) root.history.back();
    else upOne();
  };
  function upOne() {
    var left = S.route;
    P.go(before(left));
    focusRow(left);
  }
  function moved() {
    var left = S.route;
    S.stepped = steps();
    S.route = here();
    P.activity.stale();
    draw();
    if (left.id && depth(S.route) < depth(left)) focusRow(left);
    else if (S.route.id) toDetail();
  }
  // What was left: the row it was opened with, or the button.
  // What is not there, or not yet (its numbers are still asked for): a place that is, and focusLate() tries again.
  function focusRow(left) {
    var key = left.via ? left.via.key : { people: "person-", teams: "team-", activity: "activity-" }[left.tab] + left.id;
    if (focusOn(key, true)) return;
    var at = S.route.id ? "detail" : "tab-" + S.route.tab;
    focusOn(at, true);
    S.late = { key: key, at: at };
  }
  // Numbers arrived. Not when the focus went somewhere else meanwhile.
  P.focusLate = function () {
    var late = S.late, at = document.activeElement;
    if (!late) return;
    if (!at || at.getAttribute("data-k") !== late.at || focusOn(late.key, true)) S.late = null;
  };

  // ---- drawing ----

  function tabs() {
    var ids = P.TABS.filter(function (t) { return S.owner || t !== "settings"; });
    return el("div", { class: "uk-tabs", role: "tablist", on: { keydown: function (e) {
      var step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      var next = ids[(ids.indexOf(S.route.tab) + step + ids.length) % ids.length];
      P.go({ tab: next, id: "" });
      focusOn("tab-" + next);
    } } }, ids.map(function (t) {
      var on = S.route.tab === t;
      return el("button", { type: "button", class: "uk-tab", role: "tab", id: "stTab-" + t, "data-k": "tab-" + t, "aria-selected": on ? "true" : "false",
        "aria-controls": "stPanel", tabindex: on ? null : "-1", on: { click: function () { P.go({ tab: t, id: "" }); } } }, w("tab_" + t));
    }));
  }
  function company() { return S.state.company_brain && !S.state.company_brain.missing; }
  P.mayInvite = function () { return S.owner ? !!company() : S.state.ready && Object.keys(S.state.teams).length > 0; };

  // What keeps anybody from being invited, in words, and the way out of it for the owner.
  function hurdle() {
    if (S.owner && !company()) {
      return P.note("warn", w(S.state.company_brain ? "brain_gone" : "brain_missing"), S.route.tab === "settings" ? null : P.button(w("brain_choose"), "", P.openBrain));
    }
    return S.owner || S.state.ready ? null : P.note("info", w("not_ready"));
  }
  function mainButton() {
    if (S.route.tab === "teams" && S.owner) return P.button([P.icon("plus"), w("team_new")], "pri", function () { P.openTeam(""); }, { "data-k": "new" });
    return S.route.tab === "people" && P.mayInvite() ? P.button([P.icon("plus"), w("invite")], "pri", P.openInvite, { "data-k": "new" }) : null;
  }

  function firstOf(part) {
    if (phone.matches) return "";
    if (part === "teams") {
      return Object.keys(S.state.teams).sort(function (a, b) { return S.state.teams[a].name.localeCompare(S.state.teams[b].name, P.locale()); })[0] || "";
    }
    return (S.state.people.slice().sort(P.byName)[0] || {}).id || "";
  }
  // The list and who is open in it: side by side on a computer, one after the other on a phone.
  function split(part) {
    var id = S.route.id || firstOf(part), named = part === "teams" ? P.teams : P.people;
    var via = S.route.via;
    var aside = id ? el("section", { class: "st-detail", "aria-label": w("details") },
      el("div", { class: "st-back" + (via ? " st-back-on" : "") }, P.button([P.icon("back"), w("tab_" + (via ? "activity" : part))], "txt", P.back)), named.detail(id)) : null;
    return el("div", { class: "st-split" + (S.route.id ? " st-open" : "") + (aside ? "" : " st-alone") },
      el("section", { class: "st-list", "aria-label": w("tab_" + part) }, named.list(id)), aside);
  }

  function firstUse() { return S.owner && !S.state.needs_password && !S.state.company_brain && !S.state.people.some(function (p) { return p.record; }); }
  // A form that stands in the page itself (first use, settings): the same one again once something was typed in it, whatever
  // was loaded meanwhile. `make()` gives its node.
  P.keep = function (kind, make) {
    if (S.kept && S.kept.kind === kind && S.kept.touched) return S.kept.node;
    var mine = S.kept = { kind: kind, touched: false, node: make() };
    ["input", "change"].forEach(function (type) { mine.node.addEventListener(type, function () { mine.touched = true; }); });
    return mine.node;
  };
  P.unkeep = function () { S.kept = null; };

  function content() {
    if (S.failed) {
      return el("div", { class: "st-first" }, el("h2", {}, w(S.failed.code === "store_broken" ? "broken_title" : "failed_title")),
        el("p", { role: "alert" }, S.failed.error), S.failed.code === "store_broken" ? el("p", {}, w("broken_text")) : null,
        el("div", { class: "st-actions" }, P.button(w("retry"), "pri", function () { P.reload(); }, { "data-k": "retry" })));
    }
    if (!S.state) return el("div", { class: "st-first" }, P.loading(5));
    if (S.owner && S.state.needs_password) return P.needsPassword();
    if (firstUse()) return P.firstUse();
    if (S.route.tab === "settings" && !S.owner) S.route = { tab: "people", id: "" };
    var inside = S.route.tab === "settings" ? el("div", { class: "st-settings" }, P.settings()) : S.route.tab === "activity" ? P.activity.tab() : split(S.route.tab);
    return [el("header", { class: "st-top" + (S.route.id ? " st-top-open" : "") }, tabs(), mainButton()),
      el("div", { id: "stNotices", class: "st-notices", "aria-live": "polite" }), hurdle(),
      el("main", { id: "stPanel", role: "tabpanel", "aria-labelledby": "stTab-" + S.route.tab }, inside)];
  }
  // `show`: scroll there as well. A line that needed attention and is settled by now: to the heading over the lines.
  function focusOn(key, show) {
    function find(k) { return Array.prototype.find.call(host.querySelectorAll("[data-k]"), function (n) { return n.getAttribute("data-k") === k; }); }
    var node = find(key) || (key.indexOf("attn-") === 0 ? find("attn") : null);
    if (!node) return false;
    node.focus({ preventScroll: true });
    if (show) node.scrollIntoView({ block: "nearest" });
    return true;
  }
  P.focusOn = focusOn;
  P.isPhone = function () { return phone.matches; };
  // Drawn anew each time; the focus goes back to what it was on, and the two columns stay where they were scrolled to.
  function draw() {
    var key = host.contains(document.activeElement) && document.activeElement.getAttribute("data-k");
    var at = [".st-list", ".st-act", ".st-detail"].map(function (q) { var n = host.querySelector(q); return [q, n ? n.scrollTop : 0]; });
    var shown = host.getAttribute("data-shown"), now = P.hashOf(S.route);
    P.fill(host, content());
    drawNotices();
    at.forEach(function (a) { var n = host.querySelector(a[0]); if (n && (a[0] !== ".st-detail" || shown === now)) n.scrollTop = a[1]; });
    host.setAttribute("data-shown", now);
    if (key) focusOn(key);
  }
  P.redraw = draw;

  // ---- starting ----

  root.addEventListener("popstate", moved);
  phone.addEventListener("change", draw);
  root.addEventListener("javis:i18n", draw);
  root.addEventListener("storage", function (e) { if (e.key === "javis.ui_lang" && e.newValue) root.JavisI18n.init(e.newValue); });
  function mayLookAgain() {
    return P.looksAgain({ state: S.state, hidden: document.hidden, dialog: document.querySelector("dialog[open]"), busy: S.busy,
      typing: document.activeElement && document.activeElement.matches("input, textarea, select"), tab: S.state && firstUse() ? "settings" : S.route.tab });
  }
  setInterval(function () {
    if (!mayLookAgain()) return;
    P.reload(true);
    P.activity.look();
  }, LOOK_AGAIN_MS);
  document.addEventListener("visibilitychange", function () {       // money and links go on while nobody looks
    if (mayLookAgain()) P.reload();
  });
  draw();
  // The language is known once the dashboard's words are there: waiting for it keeps the page from being drawn in another
  // one first. Without an answer the page starts anyway.
  if (root.JavisI18n && !root.JavisI18n.ready()) {
    var start = function () { if (!loads) P.reload(); };
    root.addEventListener("javis:i18n", start, { once: true });
    setTimeout(start, 2000);
  } else P.reload();
})(window);
