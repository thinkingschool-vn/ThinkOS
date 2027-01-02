/* team-people.js - the people of a group chat on the owner's Teams page (2027-01-02). Section 8 and 9 of
   docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

   - blockHtml(team, data, t): "People in the group" on the Info tab. `data` is the answer of GET /teams/{id}/people, null on
     an install without staff accounts: then there is nothing here and the page is as it was.
   - bind(el, team, reload, call): makes the block inside `el` work after it was drawn. `reload()` reads the people again;
     `call(verb, url, body)` resolves {code, j}.
   - confirmText(will_stop, t): what the owner reads before somebody comes in, line by line.
   - composerNote(team, draft, t): the line under the box. `team.people`: who is in it; `draft`: {text, asJob, agents, people}.
   - rows, split, overCap, headNote, answerHtml: people in the @ list, and the state of an answer somebody asked for.

   teams.js holds only the places where these are called. Every name is escaped here. Lazy group "teams". No em dash. */
(function (root) {
  "use strict";

  var KEY = "person:";          // an @ entry of a person; an assistant's key never looks like this
  var ASKED_MAX = 3;            // assistants one message may call with people here (group_queue.ASKED_MAX)
  var FIND_FROM = 9;            // so many to choose from and there is a field to find them
  var STAFF = "thinkos-business";

  // What is open in the block: one group at a time. step: "" | pick | add | out | detach | archive.
  var ui = blank("");
  var last = null;              // {team, data, t} as drawn last

  function blank(id) { return { team: id, step: "", uid: "", name: "", find: "", busy: false, err: "", said: "", focus: "" }; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function ic(name) { return root && root.ic ? root.ic(name) : ""; }
  function fold(s) { return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\u0111/g, "d").replace(/\u0110/g, "D").toLowerCase().trim(); }
  // Two people of one name are told apart by their id. Equal is what looks equal: spaces, capitals and how an accent is
  // stored make no difference. Counted once per draw, over who is in the group and who can be added.
  var twins = {};
  function looks(name) { return String(name || "").normalize("NFC").trim().replace(/\s+/g, " ").toLowerCase(); }
  function countNames(data) {
    var seen = new Map(), ids = {};
    inside(data).concat(data.candidates || []).forEach(function (p) {
      if (ids["u" + p.user_id]) return;
      ids["u" + p.user_id] = true;
      var n = looks(p.name);
      seen.set(n, (seen.get(n) || []).concat(p.user_id));
    });
    twins = {};
    seen.forEach(function (who) { if (who.length > 1) who.forEach(function (id) { twins["u" + id] = true; }); });
  }
  function idOf(p) { return twins["u" + p.user_id] ? p.user_id : ""; }
  function label(p) { return p.name + (idOf(p) ? " (" + idOf(p) + ")" : ""); }
  function nameHtml(p) { return "<span>" + esc(p.name) + (idOf(p) ? ' <small class="tp-id">' + esc(idOf(p)) + "</small>" : "") + "</span>"; }

  function inside(x) { return (x && x.people) || []; }
  function find(list, uid) { return (list || []).filter(function (p) { return p.user_id === uid; })[0] || null; }

  // ---- what the owner reads before they do it ----
  function confirmText(stop, t) {
    var out = [t("teams.people_reads_all")];
    if (!stop || !stop.first) return out;
    var jobs = (Number(stop.running_jobs) || 0) + (Number(stop.waiting_jobs) || 0);
    if (stop.mandate) out.push(t("teams.people_stop_mandate"));
    if (stop.waiting_replies) out.push(t("teams.people_stop_replies", { n: stop.waiting_replies }));
    if (jobs) out.push(t("teams.people_jobs_go_on", { n: jobs }));
    return out;
  }

  function composerNote(team, draft, t) {
    if (!inside(team).length) return "";
    if (draft.asJob) return t("teams.people_job_note");
    var called = (draft.agents || []).length + (draft.people || []).length;
    var anybody = (team.members || []).some(function (m) { return !m.status || m.status === "active"; });
    return String(draft.text || "").trim() && !called && anybody ? t("teams.people_mention_note") : "";
  }

  // ---- @ ----
  // The people as entries of the page's own @ list, which takes the longest name and keeps what was picked.
  function rows(data, t) {
    return inside(data).map(function (p) {
      return { agent_key: KEY + p.user_id, name: p.name, slug: "", title: t("teams.person"), status: "active", person: true };
    });
  }
  function split(keys) {
    var out = { agents: [], people: [] };
    (keys || []).forEach(function (k) { if (k.indexOf(KEY) === 0) out.people.push(k.slice(KEY.length)); else out.agents.push(k); });
    return out;
  }
  // Too many assistants for one message here. A job may have them: it does not go to the group's answers.
  function overCap(data, n, asJob) { return !!inside(data).length && !asJob && n > ASKED_MAX; }

  function headNote(data, t) { var n = inside(data).length; return n ? " · " + t("teams.people_count", { n: n }) : ""; }

  // ---- an answer somebody asked for ----
  // `x`: its row; `o`: {id, who, face, why, retry, acts}. An answer may wait its turn and may be written for 15 minutes, so
  // none is called stuck. The owner stops any of them, and tries again only what they asked: it costs who asked.
  function answerHtml(x, o, t) {
    var mine = x.asker === "owner", asker = mine ? t("teams.people_you") : x.asker_name || t("teams.person");
    var line = function (kind, words, acts) {
      return '<div class="tm-reply tm-reply-' + kind + '" role="status">' + o.face + '<span class="tm-reply-main"><b>' + esc(o.who) + "</b> " + words +
        "</span>" + (acts ? '<span class="tm-reply-acts">' + acts + "</span>" : "") + "</div>";
    };
    if (x.status === "done") return mine && x.text_only ? line("merged", esc(t("teams.people_text_only"))) : "";
    if (x.status === "error") {
      // An engine's own words are written to who asked: read as they are only by them.
      var theirs = x.reason === "engine" && x.detail ? String(x.detail).slice(0, 300) : "";
      var why = !theirs ? o.why : mine ? theirs : t("teams.people_they_read", { name: asker, text: theirs });
      return line("error", esc(t("teams.people_failed", { asker: asker })) + " " + esc(why), mine ? o.acts + o.retry : x.reason === "team_paused" ? o.acts : "");
    }
    var running = x.status === "running";
    return line(running ? "answering" : "queued", esc(t(running ? "teams.people_answering" : "teams.people_waiting", { asker: asker })) +
      '<span class="tm-dots" aria-hidden="true"><i></i><i></i><i></i></span>',
      '<button type="button" class="ws-btn tm-reply-act" data-answer-stop="' + esc(o.id) + '" data-answer-key="' + esc(x.agent_key) + '">' +
      ic("square") + esc(t("teams.people_stop")) + "</button>");
  }

  // ---- the block ----
  function button(act, words, more) {
    return '<button type="button" class="ws-btn' + ((more && more.cls) || "") + '" data-tp="' + act + '"' + (more && more.uid ? ' data-uid="' + esc(more.uid) + '"' : "") +
      (more && more.label ? ' aria-label="' + esc(more.label) + '"' : "") + (more && more.off ? " disabled" : "") + ">" + (more && more.icon ? ic(more.icon) + " " : "") + esc(words) + "</button>";
  }
  function face(name) {
    if (root && root.JavisTeams && root.JavisTeams.avaHtml) return root.JavisTeams.avaHtml(name);
    return '<span class="tm-ava" aria-hidden="true">' + esc(Array.from(String(name || "?").trim() || "?")[0].toUpperCase()) + "</span>";
  }
  function paras(list) { return list.map(function (x) { return "<p>" + esc(x) + "</p>"; }).join(""); }

  // A question before something happens: what it is, what comes of it, yes and no.
  function askHtml(title, lines, yes, t, danger) {
    return '<div class="tp-box" role="group" aria-label="' + esc(title) + '"><strong>' + esc(title) + "</strong>" +
      (lines.length > 1 ? "<ul>" + lines.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>" : paras(lines)) +
      (ui.err ? '<p class="tp-err" role="alert">' + esc(ui.err) + "</p>" : "") + '<div class="tp-acts">' +
      button("yes", ui.busy ? t("teams.people_doing") : yes, { cls: danger ? " tm-danger" : " tm-primary", off: ui.busy }) +
      button("no", t("teams.people_no"), { off: ui.busy }) + "</div></div>";
  }

  function pickHtml(team, data, t) {
    var list = data.candidates || [], of = data.business_team;
    var h = '<div class="tp-box" role="group" aria-label="' + esc(t("teams.people_pick")) + '">';
    if (!list.length) {
      h += paras([of ? t("teams.people_none_add_team", { team: of.name }) : t("teams.people_none_add")]) +
        '<div class="tp-acts"><a class="ws-btn" href="/ext/' + STAFF + '/" data-tp="staff">' + esc(t("teams.people_staff")) + "</a>" +
        button("no", t("teams.people_close")) + "</div>";
      return h + "</div>";
    }
    h += "<strong>" + esc(t("teams.people_pick")) + "</strong>";
    if (list.length >= FIND_FROM) {
      h += '<input type="search" class="tp-find" data-tp="find" value="' + esc(ui.find) + '" placeholder="' + esc(t("teams.people_find")) + '" aria-label="' +
        esc(t("teams.people_find")) + '">';
    }
    var hits = 0;
    h += '<div class="tp-picks">' + list.map(function (p) {
      var hit = fold(p.name + " " + idOf(p)).indexOf(fold(ui.find)) >= 0;
      if (hit) hits++;
      return '<button type="button" class="tp-pick" data-tp="pick" data-uid="' + esc(p.user_id) + '"' + (hit ? "" : " hidden") + ">" + face(p.name) + nameHtml(p) + "</button>";
    }).join("") + "</div>" + '<p class="tm-sub" data-tp-nomatch' + (hits ? " hidden" : "") + ">" + esc(t("teams.people_no_match")) + "</p>";
    return h + '<div class="tp-acts">' + button("no", t("teams.people_close")) + "</div></div>";
  }

  function outLines(team, data, t) {
    var lines = [t("teams.people_out_p")];
    if (inside(data).length > 1) return lines;
    lines.push(t("teams.people_out_last"));
    if (team.mandate && team.mandate.status === "paused") lines.push(t("teams.people_out_goal"));
    return lines;
  }

  function stepHtml(team, data, t) {
    if (ui.step === "pick") return pickHtml(team, data, t);
    if (ui.step === "add") return askHtml(t("teams.people_add_h", { name: ui.name }), confirmText(data.will_stop, t), t("teams.people_add_yes"), t);
    if (ui.step === "out") return askHtml(t("teams.people_out_h", { name: ui.name }), outLines(team, data, t), t("teams.people_out_yes"), t, true);
    if (ui.step === "detach") return askHtml(t("teams.people_detach_h", { team: data.business_team.name }), [t("teams.people_detach_p"), t("teams.people_detach_once")], t("teams.people_detach"), t, true);
    if (ui.step === "archive") return askHtml(t("teams.people_archive_h"), [t("teams.people_archive_p")], t("teams.people_archive"), t, true);
    return "";
  }

  // What was open may have been settled by somebody else meanwhile.
  function keepStep(team, data) {
    if (ui.team !== team.team_id) ui = blank(team.team_id);
    var gone = data.business_team && data.business_team.gone;
    if (ui.step === "add" && !ui.busy && !find(data.candidates, ui.uid)) ui.step = find(inside(data), ui.uid) ? "" : "pick";
    if (ui.step === "out" && !ui.busy && !find(inside(data), ui.uid)) ui.step = "";
    if ((ui.step === "detach" || ui.step === "archive") && !ui.busy && !gone) ui.step = "";
    if (team.status === "archived" && /^(pick|add|archive)$/.test(ui.step) && !ui.busy) ui.step = "";
  }

  function innerHtml(team, data, t) {
    countNames(data);
    keepStep(team, data);
    // A second one of that name may have come since they were picked. Gone from both lists: the name as it was.
    var picked = ui.uid && (find(inside(data), ui.uid) || find(data.candidates, ui.uid));
    if (picked) ui.name = label(picked);
    var people = inside(data), of = data.business_team, open = team.status !== "archived";
    var h = '<div class="tm-info-sechead"><h4>' + esc(t("teams.people_h", { n: people.length })) + "</h4>" +
      (open ? button("add", t("teams.people_add"), { icon: "plus" }) : "") + "</div>";
    if (of && !of.gone) h += '<p class="tm-sub tp-of">' + esc(t("teams.people_of_team", { team: of.name, name: data.created_by_name })) + "</p>";
    if (of && of.gone) {
      h += '<div class="tp-box tp-gone">' + paras([t("teams.people_gone", { team: of.name }), t("teams.people_gone_wait"), t("teams.people_detach_p")]) +
        '<div class="tp-acts">' + button("detach", t("teams.people_detach")) + (open ? button("archive", t("teams.people_archive")) : "") + "</div></div>";
    }
    if (ui.step === "detach" || ui.step === "archive" || ui.step === "pick" || ui.step === "add") h += stepHtml(team, data, t);
    h += people.length ? '<ul class="tm-info-members tp-list">' + people.map(function (p) {
      var asked = ui.step === "out" && ui.uid === p.user_id;
      return "<li>" + face(p.name) + nameHtml(p) +
        (asked ? "" : button("out", t("teams.people_out"), { uid: p.user_id, cls: " tp-out", label: t("teams.people_out_of", { name: label(p) }) })) + "</li>" +
        (asked ? '<li class="tp-ask">' + stepHtml(team, data, t) + "</li>" : "");
    }).join("") + "</ul>" : ui.step ? "" : '<p class="tm-sub">' + esc(t("teams.people_nobody")) + "</p>";
    return h + '<p class="tm-sub tp-said" role="status">' + esc(ui.said) + "</p>";
  }

  function blockHtml(team, data, t) {
    if (!data) return "";
    last = { team: team, data: data, t: t };
    // The page is about to draw the panel again: whoever was in the block gets back to the same place.
    var at = typeof document !== "undefined" ? document.activeElement : null;
    if (at && at.closest && at.closest("[data-tp-root]") && at.getAttribute("data-tp")) ui.focus = at.getAttribute("data-tp") + "|" + (at.getAttribute("data-uid") || "");
    return '<section class="tm-info-sec tp" data-tp-root>' + innerHtml(team, data, t) + "</section>";
  }

  // ---- making it work ----
  function bind(el, team, reload, call) {
    var box = el && el.querySelector("[data-tp-root]");
    if (!box || !last) return;
    var id = team.team_id, url = "/teams/" + encodeURIComponent(id);
    var mine = function () { return ui.team === id && box.isConnected; };

    function refocus() {
      var want = ui.focus.split("|"), all = Array.prototype.slice.call(box.querySelectorAll("[data-tp]"));
      var was = ui.focus, at = document.activeElement;
      ui.focus = "";
      if (!was || (at && at !== document.body && !box.contains(at))) return;      // they are somewhere else by now
      var to = all.filter(function (e) { return e.getAttribute("data-tp") === want[0] && (e.getAttribute("data-uid") || "") === (want[1] || "") && !e.disabled; })[0] ||
        all.filter(function (e) { return e.getAttribute("data-tp") === "add" && !e.disabled; })[0] || null;
      if (!to) return;
      to.focus({ preventScroll: true });
      if (want[0] === "find" && to.setSelectionRange) to.setSelectionRange(to.value.length, to.value.length);
    }
    function draw(focus) {
      if (!mine()) return;
      if (focus) ui.focus = focus;
      box.innerHTML = innerHtml(last.team, last.data, last.t);
      refocus();
    }
    function step(name, who, focus) {
      ui.step = name; ui.err = ""; ui.said = "";
      ui.uid = who ? who.user_id : ""; ui.name = who ? who.name : "";
      draw(focus);
    }
    // What is asked of the server for the step that is open.
    function request() {
      if (ui.step === "add") return call("POST", url + "/people", { user_id: ui.uid });
      if (ui.step === "out") return call("DELETE", url + "/people/" + encodeURIComponent(ui.uid));
      if (ui.step === "detach") return call("POST", url + "/business-team", { detach: true });
      return call("PATCH", url, { status: "archived" });
    }
    function done(was, name) {
      var t = last.t;
      ui.step = ""; ui.err = "";
      ui.said = was === "add" ? t("teams.people_added", { name: name }) : was === "out" ? t("teams.people_taken", { name: name })
        : was === "detach" ? t("teams.people_detached") : "";
    }
    function yes() {
      var was = ui.step, name = ui.name, t = last.t;
      if (ui.busy || !was) return;
      ui.busy = true; ui.err = "";
      draw();
      var end = function (then) {
        if (ui.team !== id) return;
        ui.busy = false;
        then();
        ui.focus = ui.step ? "yes" : "add";
        draw();
        reload();
      };
      request().then(function (r) {
        end(function () { if (r.code === 200) done(was, name); else ui.err = (r.j && r.j.error) || t("teams.err_generic"); });
      }, function () { end(function () { ui.err = t("teams.people_unsure"); }); });
    }

    refocus();
    box.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("[data-tp]") : null, act = b && b.getAttribute("data-tp");
      if (!act || act === "find") return;
      if (act === "staff") {
        if (root.JavisNav && root.JavisNav.go) { e.preventDefault(); root.JavisNav.go("ext:" + STAFF); }
      } else if (act === "yes") yes();
      else if (act === "no") step("", null, "add");
      else if (act === "add") { ui.find = ""; step(ui.step === "pick" ? "" : "pick", null, "add"); if (ui.step) reload(); }
      else if (act === "pick") { step("add", find(last.data.candidates, b.getAttribute("data-uid")), "yes"); reload(); }
      else if (act === "out") step("out", find(inside(last.data), b.getAttribute("data-uid")), "yes");
      else step(act, null, "yes");
    });
    box.addEventListener("input", function (e) {
      if (e.target.getAttribute("data-tp") !== "find") return;
      ui.find = e.target.value;
      var hits = 0;
      Array.prototype.forEach.call(box.querySelectorAll('[data-tp="pick"]'), function (b) {
        b.hidden = fold(b.querySelector("span:not(.tm-ava)").textContent).indexOf(fold(ui.find)) < 0;
        if (!b.hidden) hits++;
      });
      box.querySelector("[data-tp-nomatch]").hidden = hits > 0;
    });
    box.addEventListener("keydown", function (e) {
      if (e.key !== "Escape" || !ui.step || ui.busy || e.isComposing) return;
      e.preventDefault(); e.stopPropagation();
      step("", null, "add");
    });
  }

  var api = { blockHtml: blockHtml, bind: bind, confirmText: confirmText, composerNote: composerNote, rows: rows, split: split, overCap: overCap,
    headNote: headNote, answerHtml: answerHtml, ASKED_MAX: ASKED_MAX };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisTeamPeople = api;
})(typeof window !== "undefined" ? window : null);
