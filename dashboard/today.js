/* today.js - the Today page: what waits for the owner, today's schedule, what runs now, what just finished, and a box that
 * gives work in a new chat. Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md; the styles are in
 * today.css, what is shown is worked out in today-model.js.
 *
 * - A card of "Needs you" is the one of an assistant's Jobs tab (agent-jobs.js askHtml) and decides the same way
 *   (ask-actions.js). A decision cannot be taken back: the card then becomes one line that says what was decided.
 * - Everything belongs to one brain. What a person typed, and a decision on its way, is kept per brain (`desks`), so
 *   switching brain or leaving the page loses neither, and a late answer never lands on another brain's page.
 * - A workflow that waits is approved or stopped on its card (workflow-approval.js), by the id of its run.
 * - A refresh replaces only what changed, and never a box somebody types in.
 * - A source that fails keeps what it gave last time, with a line that says so.
 */
(function () {
  "use strict";

  var TM = window.JavisTaskModel, MODEL = window.JavisTodayModel, AJ = window.JavisAgentJobs, WA = window.JavisWorkflowApproval, UK = window.JavisUiKit;
  var BUSY_MS = 5000, QUIET_MS = 30000, CALENDAR_MS = 300000;
  var GATHER_MS = 800;        // events that come in a burst are answered by one refresh,
  var NEWS_MS = 5000;         // and news (not a decision) by no more than one in this time
  var NEED_SHOWN = 10;
  var CORE = "javis-core";

  var S = null;        // the open page
  var desks = {};      // brain -> what outlives a visit: see desk()
  var runStarts = {};  // run of a Kanban job -> when it started, 0 when it could not be read
  var zone = null;     // the owner's time zone, asked once

  function t(key, vars) { return window.t(key, vars); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function ic(name) { return window.ic(name); }
  function now() { return Date.now() / 1000; }
  function enc(s) { return encodeURIComponent(s); }

  // `clock` orders requests and decisions: a list asked for before a decision still has the thing decided.
  function desk(brain) {
    if (!desks[brain]) {
      desks[brain] = { brain: brain, text: "", clock: 0, decided: {}, waits: {},
        ui: { busy: {}, askErr: {}, askDraft: {}, askBox: {}, askPick: {}, askMore: {}, askDetail: {} } };
      desks[brain].asks = decisions(desks[brain]);
    }
    return desks[brain];
  }
  function onDesk(d) { return !!S && S.desk === d; }

  // ---------- loading ----------
  async function getJson(url) {
    var r = await fetch(url, { cache: "no-store" });
    var j = r.ok ? await r.json() : null;
    if (!j || j.ok === false) throw new Error((j && j.error) || "HTTP " + r.status);
    return j;
  }
  async function postJson(url, body) {
    try {
      var r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      var j = await r.json().catch(function () { return {}; });
      return r.ok && j.ok !== false ? { ok: true } : { ok: false, error: j.error || "HTTP " + r.status };
    } catch (e) { return { ok: false, error: AJ.tw("ajobs.net_err") }; }
  }

  // One group of sources at a time on screen: an answer counts only for the page that asked, and only when no newer one
  // of its group has come.
  function turn(st, group) {
    var mine = st.asked[group] = (st.asked[group] || 0) + 1;
    return function () {
      if (S !== st || mine < (st.taken[group] || 0)) return false;
      st.taken[group] = mine;
      return true;
    };
  }

  async function loadNeed(st) {
    var mine = turn(st, "need"), clock = ++st.desk.clock, got = null, why = "";
    try { got = await getJson("/attention?brain=" + enc(st.brain)); } catch (e) { why = String((e && e.message) || e); }
    if (!mine()) return;
    if (got) { st.attention = got; st.attentionClock = clock; delete st.errors.attention; settleCards(st); loadWaits(st); }
    else st.errors.attention = why;
    draw();
  }

  // What each waiting workflow asks to approve. Read again when its card says it waits since another moment: that is its next step.
  function loadWaits(st) {
    var waits = st.desk.waits;
    st.attention.items.forEach(async function (i) {
      if (!i.job || i.job.source !== "workflow" || (i.job.next || {}).code !== "wf_review" || (waits[i.key] || {}).since === i.since) return;
      var mine = waits[i.key] = { since: i.since, wait: null };
      try { mine.wait = (await WA.load({ brain: st.brain, run_id: i.open.run_id }))[0] || null; }
      catch (e) { if (waits[i.key] === mine) delete waits[i.key]; }   // its card opens the workflow; the next refresh asks again
      if (S === st) draw();
    });
  }

  // Keeps the last good answer of a source that fails now.
  function take(st, got) {
    Object.keys(got.data).forEach(function (name) {
      if (got.data[name]) { st.data[name] = got.data[name]; delete st.errors[name]; }
      else st.errors[name] = got.errors[name];
    });
  }
  async function loadTasks(st) {
    var mine = turn(st, "tasks"), clock = ++st.desk.clock, want = ["kanban", "viec", "rems", "loopLog", "my"];
    ["agents", "bots"].forEach(function (name) { if (!st.data[name]) want.push(name); });
    var got = await TM.loadSources(st.brain, want);
    if (((got.data.loopLog || {}).entries || []).length && zone === null) await readZone();
    var starts = await readStarts(st.brain, got.data.kanban);
    if (!mine()) return;
    take(st, got);
    Object.assign(runStarts, starts);
    // A tick counts until a list asked for after it was saved has come.
    Object.keys(st.ticked).forEach(function (id) { if (st.ticked[id].saved && st.ticked[id].saved < clock) delete st.ticked[id]; });
    model(st);
    draw();
  }
  // The loop log says its times in the time zone of Settings.
  async function readZone() {
    try { zone = ((await getJson("/settings")).locale_fmt || {}).tz || ""; } catch (e) { /* asked again next time */ }
  }
  // When each running Kanban job started: the board does not say, its run does. Each run is asked about once.
  async function readStarts(brain, kanban) {
    var out = {}, jobs = (((kanban || {}).operations || {}).active || []).filter(function (c) { return c.current_run_id && !(c.current_run_id in runStarts); });
    await Promise.all(jobs.map(async function (c) {
      try {
        var runs = (await getJson("/kanban/task/show?id=" + enc(c.id) + "&brain=" + enc(brain))).runs || [];
        out[c.current_run_id] = Number((runs.filter(function (r) { return r.id === c.current_run_id; })[0] || {}).started_at) || 0;
      } catch (e) { /* the job shows without its start */ }
    }));
    return out;
  }
  async function loadCalendar(st) {
    if (st.calendarAt && Date.now() - st.calendarAt < CALENDAR_MS && !st.errors.calendar) return;
    st.calendarAt = Date.now();
    var mine = turn(st, "calendar"), got = await TM.loadSources(st.brain, ["calendar"]);
    if (!mine()) return;
    take(st, got);
    model(st);
    draw();
  }
  // What the steps for a new user need: whether this brain ever had a chat, and whether an AI was seen to answer. Asked
  // once per visit, again only when one of them could not be read.
  async function loadStart(st) {
    if (st.startRead) return;
    st.startRead = true;
    var mine = turn(st, "start"), got = await Promise.all([
      // Every kind of chat: with a partner, a workflow or a team, by a bot, archived. Opening a partner makes an empty one.
      getJson("/sessions?brain=" + enc(st.brain) + "&channel=*&limit=20").then(function (j) {
        var all = j.sessions || [], full = all.length >= 20;   // a full list may leave out an older chat that is not empty
        return (full ? all.length : all.filter(function (s) { return s.msg_count !== 0; }).length) + (j.archived_count || 0);
      }, function () { return null; }),
      getJson("/connect/health").then(function (j) { return Object.keys(j.engines || {}).some(function (k) { return j.engines[k].ok === true; }); }, function () { return null; })]);
    if (!mine()) return;
    st.chats = got[0];
    st.aiSeen = !!got[1];
    st.startRead = got.indexOf(null) < 0;
    draw();
  }

  function model(st) {
    var d = st.data, c = MODEL.clock(now());
    if (!d.kanban && !d.viec && !d.my && !st.taken.tasks) return;
    st.tasks = TM.model({ kanban: d.kanban || {}, viec: d.viec || {}, rems: d.rems || {}, loopLog: d.loopLog || {}, brain: st.brain, tz: zone || "",
      bots: d.bots || {}, agents: agents(st) }, Math.floor(now()));
    st.mine = TM.mineModel({ tasks: (d.my || {}).tasks || [], gcal: (d.calendar || {}).events || [] }, c.day, c.time);
  }
  function agents(st) { return ((st.data.agents || {}).agents || []).filter(function (a) { return a && a.slug; }); }

  function refresh() {
    var st = S;
    if (!st || document.hidden) return;
    clearTimeout(st.timer);
    clearTimeout(st.soon);
    st.soon = null;
    st.askedAt = Date.now();
    loadCalendar(st);   // a calendar may take minutes to answer: nothing waits for it
    loadStart(st);
    Promise.all([loadNeed(st), loadTasks(st)]).then(function () { if (S === st) rhythm(st); });
  }
  // The rhythm of the Tasks page. A hidden browser tab asks nothing; it refreshes when it is looked at again.
  function rhythm(st) {
    clearTimeout(st.timer);
    st.timer = setTimeout(refresh, view(st).running.length ? BUSY_MS : QUIET_MS);
  }
  function soon(ms) {
    if (!S || document.hidden) return;
    clearTimeout(S.soon);
    S.soon = setTimeout(refresh, ms);
  }

  // ---------- what is on the page ----------
  // The last list without the things decided since it was asked for.
  function waiting(st) {
    var att = st.attention;
    if (!att) return null;
    var items = att.items.filter(function (i) { return !st.desk.decided[i.key]; });
    return Object.assign({}, att, { items: items, count: att.count - (att.items.length - items.length) });
  }
  function view(st) {
    return MODEL.build({ attention: waiting(st), tasks: st.tasks, mine: st.mine, errors: st.errors, starts: runStarts, now: now() });
  }
  // A new list has come. What was decided before it was asked for and is in it waits again. A card that is gone stays when
  // somebody is writing in it, and becomes a line when a decision on it was refused: it was handled elsewhere.
  function settleCards(st) {
    var d = st.desk, here = {};
    st.attention.items.forEach(function (i) {
      here[i.key] = true;
      if (d.decided[i.key] && d.decided[i.key].clock < st.attentionClock) delete d.decided[i.key];
    });
    st.kept = st.shown.filter(function (i) {
      if (here[i.key] || d.decided[i.key]) return false;
      if (d.ui.askDraft[i.key] || typingIn(i.key)) { d.ui.askErr[i.key] = t("today.gone_typing"); return true; }
      if (d.ui.askErr[i.key]) decided(d, i, t("today.gone", { title: i.title }), "info");
      delete d.ui.askErr[i.key];
      return false;
    });
  }
  function typingIn(key) {
    var at = document.activeElement, li = at && at.tagName === "TEXTAREA" && at.closest("[data-key]");
    return !!li && li.dataset.key === key;
  }
  // As the server sorts them: what has waited longest first, an unknown time last.
  function byWait(a, b) { return (a.since <= 0) - (b.since <= 0) || a.since - b.since || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0); }

  // ---------- decisions ----------
  var DECIDED = { answer: "ajobs.ask.ok.answer", fix: "ajobs.ask.ok.fix", change: "ajobs.ask.ok.change", accept: "ajobs.ask.ok.accept",
    approve: "ajobs.ask.ok.approve", grant: "ajobs.ask.ok.grant", retry: "ajobs.ask.ok.retry" };

  function decided(d, item, text, icon) {
    d.decided[item.key] = { key: item.key, since: item.since, text: text, icon: icon, clock: ++d.clock };
  }
  function decisions(d) {
    return window.JavisAskActions.create({ brain: function () { return d.brain; }, ui: d.ui,
      draw: function () { if (onDesk(d)) draw(); },
      needText: function (job) { var box = card(job.id); box = box && box.querySelector("textarea"); if (box) box.focus(); },
      done: function (job, what, res) {
        // With self-driving off an answered job only waits in the queue.
        var idle = res.j && res.j.orchestration === "off" && what !== "accept" && what !== "approve";
        var item = find(job.id) || { key: job.id, since: 0 };
        finish(d, item, t(DECIDED[what], { title: AJ.cleanTitle(AJ.titleText(job), item.who && item.who.name) }) + (idle ? " " + t("today.queued_only") : ""));
      } });
  }
  function finish(d, item, text) {
    decided(d, item, text, "circle-check");
    if (!onDesk(d)) return;
    var at = document.activeElement, li = card(item.key), lost = !at || at === document.body || (li && li.contains(at));
    draw();
    if (lost && (li = card(item.key))) li.focus({ preventScroll: true });
  }
  function decide(job, what) {
    var d = S.desk;
    d.asks.run(job, what).then(function (ok) {
      var why = d.ui.askErr[job.id];
      if (ok || !why) return;
      if (!onDesk(d)) UK.toast(AJ.titleText(job) + ": " + why);
      else if (why !== t("ajobs.ask.need_text")) {
        var at = document.activeElement, li = card(job.id), to = li && li.querySelector("textarea, button");
        if (to && (!at || at === document.body)) to.focus();   // its button was locked and lost the keyboard
        soon(0);   // perhaps it was handled in another window
      }
    });
  }
  async function resolve(item) {
    var d = S.desk, key = item.key;
    if (d.ui.busy[key]) return;
    d.ui.busy[key] = true; delete d.ui.askErr[key]; draw();
    var res = await postJson("/incidents/resolve", { id: item.incident.id });
    delete d.ui.busy[key];
    if (res.ok) {
      finish(d, item, t("today.resolved", { title: item.title }));
      window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed"));
      return;
    }
    d.ui.askErr[key] = t("ajobs.action_err", { e: res.error });
    if (onDesk(d)) { draw(); soon(0); } else UK.toast(item.title + ": " + d.ui.askErr[key]);
  }
  async function decideRun(key, what) {
    var d = S.desk, item = find(key), w = (d.waits[key] || {}).wait;
    if (!item || !w || d.ui.busy[key]) return;
    d.ui.busy[key] = true; delete d.ui.askErr[key]; draw();
    var res = await WA.decide(w, what);
    delete d.ui.busy[key];
    if (res.ok || res.late) delete d.waits[key];
    if (res.ok) {
      finish(d, item, WA.said(w, what));
      window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed"));
      return;
    }
    d.ui.askErr[key] = res.error;
    if (!onDesk(d)) { UK.toast(item.title + ": " + res.error); return; }
    var at = document.activeElement, lost = !at || at === document.body;
    draw();
    var li = card(key), to = li && (li.querySelector('[data-wfa="' + what + '"]') || li.querySelector("button"));
    if (lost && to) to.focus({ preventScroll: true });   // its button was locked and lost the keyboard
    soon(0);
  }
  async function selfDriving() {
    var d = S.desk;
    if (d.ui.busy.orch) return;
    d.ui.busy.orch = true; draw();
    var res = await window.JavisAskActions.post("/kanban/orchestration", { mode: "auto", brain: d.brain }).catch(function () { return { ok: false, j: {} }; });
    delete d.ui.busy.orch;
    UK.toast(res.ok ? t("nv.orch.on_ok") : t("ajobs.action_err", { e: (res.j && res.j.error) || "" }));
    if (onDesk(d)) { draw(); soon(0); }
  }
  async function tick(id) {
    var st = S, row = view(st).schedule.filter(function (r) { return r.id === id; })[0];
    if (!row || id in st.ticked) return;
    var on = !row.done, body = { brain: st.brain, id: row.ref, date: row.occ };
    st.ticked[id] = { on: on, saved: 0 }; draw();
    var res = await postJson(on ? "/my-tasks/check" : "/my-tasks/uncheck", body);
    if (!res.ok) { delete st.ticked[id]; UK.toast(t("ajobs.action_err", { e: res.error })); if (S === st) draw(); return; }
    if (st.ticked[id]) st.ticked[id].saved = ++st.desk.clock;
    // The Tasks page may hold an older copy of this list.
    var told = function () { if (window.JavisTasks) window.JavisTasks.invalidateMine(body.brain); soon(0); };
    told();
    if (on) UK.toast(t("nv.ok.done", { t: row.title }), { undo: function () { postJson("/my-tasks/uncheck", body).then(told); } });
  }

  // ---------- opening things ----------
  function go(page) { window.JavisNav.go(page); }
  function openItem(item) {
    var open = item.open || {}, ask = item.ask || {};
    if (ask.task_id || open.kind === "work") { window.JavisOpenTask("k:" + (ask.task_id || open.task_id)); return; }
    if (open.kind === "team") window.JavisNapCham.goi(["congviec", "teams"], function () { window.JavisTeams.open(open.team_id, open.task_id); });
    else if (open.kind === "workflow" || open.kind === "chat") window.JavisNapCham.goi("congviec", function () {
      if (open.kind === "workflow") window.JavisWorkspace.openRun(open.slug, open.session_id || "", open.run_id);
      else window.JavisWorkspace.openCommand("agent", item.who.slug, open.session_id || "");
    });
    else go("selfimprove");   // a loop: the recurring list of the Tasks page
  }
  function fix(item) {
    var inc = item.incident, to = MODEL.fixTarget(inc);
    if (to.hash) window.JavisOpenTask(to.hash.slice("#task=".length));
    else if (to.page === "workspace") window.JavisShell.openTab("workspace:workflow");
    else go(inc.source === "loop" && to.page === "tasks" ? "selfimprove" : to.page);
  }
  function seeAllDone() {
    try { localStorage.setItem("javis.nv.view", "done"); } catch (e) { /* it opens on the list used last */ }   // once: tasks.js mount
    go("tasks");
  }
  // A new chat with exactly these words (app.js). They leave this page only once the chat has taken them.
  function giveWork() {
    var box = S.el.querySelector(".td-ask textarea"), text = box.value.trim();
    if (!text) { box.focus(); return; }
    if (!window.JavisChatApi.sendNew(text)) { UK.toast(t("today.not_sent")); return; }
    S.desk.text = box.value = "";
    go("chat");
  }

  // ---------- drawing ----------
  function whoName(st, slug) {
    if (slug === "me") return t("today.mine");
    var a = agents(st).filter(function (x) { return x.slug === slug; })[0];
    if (a) return a.name || a.slug;
    if (slug === CORE) return "ThinkOS Core";
    var bot = ((st.data.bots || {}).bots || []).filter(function (x) { return "bot:" + x.id === slug; })[0];
    return bot ? bot.name || slug : slug;
  }
  var SOURCE = { attention: "today.src.attention", kanban: "today.src.kanban", team: "today.src.team", workflow: "today.src.workflow", auto: "today.src.auto",
    loops: "today.src.loops", incidents: "today.src.incidents", chat: "today.src.chat", agents: "today.src.agents", marks: "today.src.marks",
    my: "today.src.my", calendar: "today.src.calendar", viec: "today.src.viec", rems: "today.src.rems", loopLog: "today.src.loop_log" };
  function failedHtml(st, names) {
    if (!names.length) return "";
    var said = names.map(function (n) {
      var slug = n.indexOf("agent:") === 0 ? n.slice(6) : "";
      return slug ? whoName(st, slug) : SOURCE[n] ? t(SOURCE[n]) : n;
    });
    return UK.error({ text: t("today.failed") + ": " + said.join(", "), retryAttr: "data-retry" });
  }

  function button(attr, key, main) {
    return '<button type="button" class="ws-btn ' + (main ? "primary " : "") + '"' + attr + ">" + esc(t(key)) + "</button>";
  }
  function incidentHtml(item, ui) {
    var to = MODEL.fixTarget(item.incident), key = esc(item.key), wait = AJ.waitText(item.since);
    var label = to.page === "models" ? "today.fix_ai" : to.page === "mcp" ? "today.fix_apps" : to.hash || item.incident.source === "loop" ? "today.open_job" : "today.details";
    return '<li class="aj-job aj-ask td-incident"><div class="aj-ask-top"><span class="aj-ask-kind">' + ic("triangle-alert") + esc(t("today.incident")) + "</span>" +
      (wait ? '<span class="aj-ask-wait">' + esc(t("ajobs.ask.waited", { when: wait })) + "</span>" : "") + "</div>" +
      '<div class="aj-title">' + esc(item.title) + "</div>" +
      (item.incident.message ? '<div class="aj-ask-body"><div class="aj-ask-q">' + esc(AJ.shortPaths(item.incident.message)) + "</div></div>" : "") +
      (ui.askErr[item.key] ? '<div class="aj-err" role="alert">' + esc(ui.askErr[item.key]) + "</div>" : "") +
      '<div class="aj-acts aj-ask-acts">' + button(' data-fix="' + key + '"', label, true) +
      button(' data-resolve="' + key + '"' + (ui.busy[item.key] ? " disabled" : ""), "today.resolve") + "</div></li>";
  }
  function cardHtml(item, ui, first) {
    var job = item.job, html, w = (S.desk.waits[item.key] || {}).wait;
    if (item.incident) html = incidentHtml(item, ui);
    else {
      var open = ' data-open="' + esc(item.key) + '"', fixes = job.fix === "models";
      if (w) job = Object.assign({}, job, { result: "" });   // the card shows the whole text to approve instead
      html = AJ.askHtml(job, Object.assign({}, ui, { name: item.who.name }), { title: AJ.titleText(job), lines: [item.who.name],
        why: job.last_error || "", link: w ? WA.bodyHtml(w) : (job.ask || {}).wait ? WA.jobHtml(S.brain, job.ask.wait) : "", roles: "", resume: "", prio: "", cancel: "",
        fix: w ? WA.buttonsHtml(w, !!ui.busy[item.key]) : fixes ? button(' data-go="models"', "today.fix_ai") : "",
        open: item.ask || w ? button(open, "today.view_job") : button(open, "today.open_to_decide", !fixes) });
    }
    if (!first) html = html.replace(/(class="ws-btn )primary /g, "$1");   // one solid button on the page
    return html.replace("<li ", '<li data-key="' + esc(item.key) + '" ');
  }
  function lineHtml(line) {
    return '<li class="td-line" data-key="' + esc(line.key) + '" tabindex="-1">' + ic(line.icon) + "<span>" + esc(line.text) + "</span></li>";
  }

  // Draws into `root` and puts the keyboard, and the caret, back where they were.
  function keepFocus(root, write) {
    var at = document.activeElement, sel = "", from = 0, to = 0;
    if (at && at !== document.body && root.contains(at)) {
      sel = at.id ? "#" + at.id : Object.keys(at.dataset).map(function (k) {
        return "[data-" + k.replace(/[A-Z]/g, function (c) { return "-" + c.toLowerCase(); }) + '="' + String(at.dataset[k]).replace(/["\\]/g, "\\$&") + '"]';
      }).join("");
      if (at.tagName === "TEXTAREA") { from = at.selectionStart; to = at.selectionEnd; }
    }
    write();
    var again = sel && !root.contains(document.activeElement) && root.querySelector(sel);
    if (!again) return;
    again.focus({ preventScroll: true });
    if (again.tagName === "TEXTAREA") again.setSelectionRange(from, to);
  }
  function put(st, el, name, html) {
    if (st.drawn[name] === html) return;
    st.drawn[name] = html;
    keepFocus(el, function () { el.innerHTML = html; });
  }
  function card(key) {
    return S && Array.prototype.filter.call(S.el.querySelectorAll("[data-key]"), function (li) { return li.dataset.key === key; })[0];
  }

  // Each card is replaced on its own, when its own words changed. The box being typed in is left alone unless the card
  // has something to say (an error, a request on its way).
  // `solid`: the first card has the page's one solid button.
  function drawCards(st, ul, list, solid) {
    var ui = st.desk.ui, blank = Object.assign({}, ui, { askDraft: {} }), have = {}, want = {}, first = solid;
    list.forEach(function (x) { want[x.key] = true; });
    Array.prototype.slice.call(ul.children).forEach(function (li) {
      if (want[li.dataset.key]) have[li.dataset.key] = li;
      else li.remove();
    });
    list.forEach(function (x, i) {
      var key = x.key, html, sig, li = have[key];
      if (x.text) html = sig = lineHtml(x);
      else { html = cardHtml(x, ui, first); sig = cardHtml(x, blank, first); first = false; }
      var news = (ui.askErr[key] || "") + "|" + !!ui.busy[key] + "|" + (ui.askBox[key] || "");
      var old = st.cards[key], typing = li && typingIn(key) && !x.text && old && old.news === news;
      if (!li || (old.sig !== sig && !typing && !(st.composing && typingIn(key)))) {
        var fresh = document.createElement("ul");
        fresh.innerHTML = html;
        fresh = fresh.firstElementChild;
        if (li) keepFocus(ul, function () { li.replaceWith(fresh); });
        li = fresh;
        st.cards[key] = { sig: sig, news: news };
      }
      if (ul.children[i] !== li) ul.insertBefore(li, ul.children[i] || null);
    });
  }
  function drawNeed(st, v, start) {
    var ui = st.desk.ui, root = part(st, "need"), loading = v.headline.kind === "loading";
    var items = v.need.concat(st.kept), lines = Object.keys(st.desk.decided).map(function (k) { return st.desk.decided[k]; });
    var all = items.concat(lines).sort(byWait), shown = st.all ? all : all.slice(0, NEED_SHOWN);
    st.items = items;
    st.shown = shown.filter(function (x) { return !x.text; });
    put(st, root.querySelector(".td-need-top"), "needTop", (loading ? UK.skeleton(3) : "") + failedHtml(st, v.errors.need) + (v.boardOff
      ? '<div class="td-off">' + ic("power") + "<span>" + esc(t("nv.orch.waiting", { n: v.boardOff })) + "</span>" +
        button(" data-orch" + (ui.busy.orch ? " disabled" : ""), "nv.orch.on") + "</div>" : ""));
    drawCards(st, root.querySelector(".td-list"), shown, !start);
    put(st, root.querySelector(".td-need-end"), "needEnd", all.length > shown.length
      ? '<button type="button" class="uk-btn" data-more>' + esc(t("today.more", { n: all.length - shown.length })) + "</button>"
      : v.headline.kind === "clear" && !all.length ? '<p class="td-none">' + esc(t("today.need_none")) + "</p>" : "");
  }
  function find(key) { return ((S && S.items) || []).filter(function (i) { return i.key === key; })[0]; }

  function section(st, name, inner, failed, none) {
    var loading = !st.tasks;
    put(st, part(st, name).querySelector(".td-body"), name,
      failedHtml(st, failed) + (loading ? UK.skeleton(2) : inner || (failed.length ? "" : '<p class="td-none">' + esc(t(none)) + "</p>")));
  }
  function scheduleHtml(st, v) {
    var hm = MODEL.clock(now()).time, marked = false, mark = '<li class="td-now"><span>' + esc(t("today.now", { time: hm })) + "</span></li>";
    var html = v.schedule.map(function (r) {
      var on = r.id in st.ticked ? st.ticked[r.id].on : r.done, before = "", id = esc(r.id);
      if (!marked && (!r.time || r.time > hm)) { marked = true; before = mark; }
      var who = r.src === "gcal" ? t("nv.g.src") : r.src === "mine" ? t("today.mine") : whoName(st, r.who) + (r.rep ? ", " + r.rep : "");
      var words = "<b>" + esc(r.title) + "</b><small>" + esc(who) + "</small>";
      return before + '<li class="' + (r.past || on ? "is-past" : "") + (on && r.tick ? " is-done" : "") + '"><time>' + esc(r.time) + "</time>" +
        (r.src !== "gcal" ? '<button type="button" class="td-open" data-task="' + id + '">' + words + "</button>"
          : /^https:\/\//.test(r.link) ? '<a class="td-open" href="' + esc(r.link) + '" target="_blank" rel="noopener">' + words + "</a>" : '<div class="td-open">' + words + "</div>") +
        (r.tick ? '<button type="button" class="td-tick" data-tick="' + id + '" aria-pressed="' + !!on + '" aria-label="' + esc(t("today.tick", { title: r.title })) + '">' + ic(on ? "circle-check" : "circle") + "</button>" : "") + "</li>";
    }).join("");
    if (html) html = '<ol class="td-time">' + html + (marked ? "" : mark) + "</ol>";
    return html;
  }
  function runningHtml(st, v) {
    return v.running.map(function (r) {
      var bar = "", steps = "";
      if (r.steps) {
        for (var i = 0; i < r.steps.total; i++) bar += i < r.steps.done ? '<i class="on"></i>' : "<i></i>";
        bar = '<span class="td-steps" aria-hidden="true">' + bar + "</span>";
        steps = t("today.step", { done: r.steps.done, total: r.steps.total }) + ", ";
      }
      return '<button type="button" class="td-row" data-task="' + esc(r.id) + '"><span class="td-main"><b>' + esc(AJ.cleanTitle(r.title, whoName(st, r.who))) + "</b>" + bar + "<small>" +
        esc(steps + whoName(st, r.who) + (r.since ? ", " + t("today.since", { time: clockOf(r.since) }) : "")) + "</small></span></button>";
    }).join("");
  }
  function doneHtml(st, v) {
    return v.done.map(function (r) {
      var said = String(r.text).replace(/[#*_`>|]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 160);
      var inner = ic("circle-check") + '<span class="td-main"><b>' + esc(AJ.cleanTitle(r.title, whoName(st, r.who))) + "</b><small>" + esc(whoName(st, r.who) + (said ? ": " + said : "")) +
        "</small></span><time>" + esc(clockOf(r.at)) + "</time>";
      return r.ref ? '<button type="button" class="td-row" data-task="' + esc(r.ref) + '">' + inner + "</button>" : '<div class="td-row">' + inner + "</div>";
    }).join("");
  }
  // "08:05", with the word for yesterday when it was not today.
  function clockOf(at) {
    var c = MODEL.clock(at);
    return c.day === MODEL.clock(now()).day ? c.time : t("today.yesterday", { time: c.time });
  }

  function stepsHtml(st, aiDown) {
    // No failure known is no proof: an AI counts as connected once one was seen to answer, or has finished a job here.
    var works = !aiDown && (st.aiSeen || !!(st.tasks && st.tasks.log.some(function (e) { return e.ok && (!e.ref || e.ref.indexOf("k:") === 0); })));
    var used = !!st.chats || count(st) > 0, main = true;
    return [["today.start_ai", "today.start_ai_sub", "today.start_ai_go", "models", works],
      ["today.start_apps", "today.start_apps_sub", "today.start_apps_go", "mcp", !!(st.data.calendar && st.data.calendar.connected !== false)],
      ["today.start_work", "today.start_work_sub", "today.start_work_go", "chat", used]].map(function (s) {
      var html = '<li class="td-step' + (s[4] ? " is-done" : "") + '"><div><h3>' + (s[4] ? ic("circle-check") : "") + esc(t(s[0])) + "</h3><p>" + esc(t(s[1])) + "</p></div>" +
        (s[4] ? '<span class="td-ok">' + esc(t("today.start_done")) + "</span>" : button(' data-go="' + s[3] + '"', s[2], main)) + "</li>";
      if (!s[4]) main = false;
      return html;
    }).join("");
  }
  // How many jobs and own tasks the brain has or had; null while that is not known.
  function count(st) {
    if (!st.tasks || !st.data.kanban || !st.data.viec || !st.data.my) return null;
    return st.tasks.items.length + st.tasks.recurring.length + st.mine.items.length;
  }

  var HEAD = { loading: "today.h_loading", unknown: "today.h_unknown", clear: "today.h_clear" };
  function headText(h) { return h.kind === "count" ? t(h.partial ? "today.h_partial" : "today.h_count", { n: h.n }) : t(HEAD[h.kind]); }
  function dateText() {
    var s = new Date().toLocaleDateString(window.JavisI18n.locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  function part(st, name) { return st.el.querySelector('[data-part="' + name + '"]'); }
  function draw() {
    var st = S;
    if (!st) return;
    window.JavisAttention.set(st.errors.attention ? null : waiting(st), st.brain);   // the menu shows this page's number
    var v = view(st), aiDown = window.JavisAiHealth.down(), start = MODEL.isNewUser({ sessions: st.chats, tasks: count(st) });
    var failed = Object.keys(v.errors).some(function (k) { return v.errors[k].length; });
    // A page with nothing on it but the three steps; work that waits is never hidden by them.
    var bare = start && !!st.tasks && v.headline.kind === "clear" && !failed && !(v.schedule.length + v.running.length + v.done.length + v.boardOff + st.kept.length);
    st.el.querySelector(".td-start").hidden = !start;
    st.el.querySelector(".td-ask").hidden = start;
    st.el.querySelector(".td-cols").hidden = bare;
    put(st, st.el.querySelector("h1"), "head", esc(bare ? t("today.start_head") : headText(v.headline)).replace(/\d+/, "<em>$&</em>"));
    put(st, st.el.querySelector(".td-sub"), "sub", esc(bare ? t("today.start_sub") : dateText()));
    put(st, st.el.querySelector(".td-start"), "start", start ? stepsHtml(st, aiDown) : "");
    drawNeed(st, v, start);
    var cal = st.data.calendar, rows = scheduleHtml(st, v);
    // The calendar is often the slowest to answer: until it has, a day without rows is not an empty day.
    section(st, "schedule", rows || (cal || st.errors.calendar ? "" : UK.skeleton(1)), v.errors.schedule, "today.schedule_none");
    put(st, part(st, "schedule").querySelector(".td-invite"), "invite", cal && cal.connected === false
      ? '<button type="button" class="uk-btn uk-btn-txt" data-go="mcp">' + ic("calendar") + esc(t("today.connect_calendar")) + "</button>" : "");
    section(st, "running", runningHtml(st, v), v.errors.running, "today.running_none");
    section(st, "done", doneHtml(st, v), v.errors.done, "today.done_none");
  }

  // What never changes while the page is open, so the box that gives work is never redrawn.
  function frame(st) {
    var sec = function (name, title, inner, extra) {
      return '<section class="td-sec td-' + name + '" data-part="' + name + '" aria-labelledby="td-h-' + name + '"><header><h2 id="td-h-' + name + '">' + esc(t(title)) + "</h2>" +
        (extra || "") + "</header>" + inner + "</section>";
    };
    st.drawn = {}; st.cards = {};
    st.el.innerHTML = '<header class="td-lead"><h1></h1><p class="td-sub"></p></header><ol class="td-start" hidden></ol>' +
      '<form class="td-ask"><textarea rows="1" aria-label="' + esc(t("today.ask_ph")) + '" placeholder="' + esc(t("today.ask_ph")) + '"></textarea>' +
      '<button type="submit" class="td-send" aria-label="' + esc(t("today.send")) + '" title="' + esc(t("today.send")) + '">' + ic("arrow-up") + "</button></form>" +
      '<div class="td-cols"><div class="td-col">' +
      sec("need", "today.need", '<div class="td-need-top"></div><ul class="td-list"></ul><div class="td-need-end"></div>') +
      sec("done", "today.done", '<div class="td-body"></div>', '<button type="button" class="uk-btn uk-btn-txt" data-all>' + esc(t("today.see_all")) + "</button>") +
      '</div><div class="td-col">' +
      sec("schedule", "today.schedule", '<div class="td-body"></div><div class="td-invite"></div>') +
      sec("running", "today.running", '<div class="td-body"></div>') + "</div></div>";
    var box = st.el.querySelector(".td-ask textarea");
    if (st.desk.text) { box.value = st.desk.text; grow(box); }
  }
  function grow(box) { box.style.height = "auto"; box.style.height = box.scrollHeight + "px"; }

  // ---------- what a person does ----------
  function onClick(e) {
    var b = e.target.closest("button");
    if (!S || !b || b.disabled || !S.el.contains(b)) return;
    var d = b.dataset, ui = S.desk.ui, has = function (k) { return d[k] !== undefined; };
    if (has("retry")) { S.calendarAt = 0; refresh(); }
    else if (has("orch")) selfDriving();
    else if (has("more")) {
      var next = S.shown.length ? S.el.querySelectorAll("[data-key]").length : 0;
      S.all = true; draw();
      var li = S.el.querySelectorAll("[data-key]")[next], to = li && li.querySelector("button, textarea");
      if (to) to.focus();
    }
    else if (has("all")) seeAllDone();
    else if (has("go")) go(d.go);
    else if (has("task")) window.JavisOpenTask(d.task);
    else if (has("tick")) tick(d.tick);
    else if (has("open")) openItem(find(d.open));
    else if (has("fix")) fix(find(d.fix));
    else if (has("resolve")) resolve(find(d.resolve));
    else if (has("wfa")) decideRun("workflow:" + d.run, d.wfa);
    else if (has("ajAskMore")) { ui.askMore[d.ajAskMore] = !ui.askMore[d.ajAskMore]; draw(); }
    else if (has("ajAskDetail")) { ui.askDetail[d.ajAskDetail] = !ui.askDetail[d.ajAskDetail]; draw(); }
    else if (has("ajAskClose")) { delete ui.askBox[d.ajAskClose]; delete ui.askErr[d.ajAskClose]; draw(); }
    else if (has("ajAskBox")) {
      var item = find(d.ajAskBox);
      ui.askBox[item.key] = AJ.askKind(item.job) === "check" ? "fix" : "change";
      delete ui.askErr[item.key]; draw();
      card(item.key).querySelector("textarea").focus();
    } else {
      [["ajAskSend", "send"], ["ajAskAccept", "accept"], ["ajAskApprove", "approve"], ["ajAskGrant", "grant"], ["ajAskRedo", "redo"], ["ajAskRetry", "retry"]].forEach(function (x) {
        if (has(x[0])) decide(find(d[x[0]]).job, x[1]);
      });
    }
  }
  function onInput(e) {
    var el = e.target, d = el.dataset;
    if (!S) return;
    if (d.ajAskTa !== undefined) S.desk.ui.askDraft[d.ajAskTa] = el.value;
    else if (el.closest(".td-ask")) { S.desk.text = el.value; grow(el); }
  }
  function onChange(e) {
    var el = e.target, key = el.dataset.ajPt, ui = S && S.desk.ui;
    if (!S || key === undefined) return;
    var i = Number(el.dataset.i), picked = (ui.askPick[key] || []).filter(function (x) { return x !== i; });
    ui.askPick[key] = (el.checked ? picked.concat(i) : picked).sort(function (a, b) { return a - b; });
    draw();
  }
  function onKey(e) {
    var el = e.target, key = el.dataset && el.dataset.ajAskTa;
    if (!S || e.isComposing || e.keyCode === 229) return;
    if (key !== undefined) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); decide(find(key).job, "send"); }
      else if (e.key === "Escape" && S.desk.ui.askBox[key]) { delete S.desk.ui.askBox[key]; draw(); }
    } else if (e.key === "Enter" && !e.shiftKey && el.tagName === "TEXTAREA" && el.closest(".td-ask")) { e.preventDefault(); giveWork(); }
  }

  function onVisible() { if (!document.hidden) refresh(); }
  function onChanged() { soon(0); }
  function onNews(e) { if (S && !S.soon && !(e.detail && e.detail.reason === "open")) soon(Math.max(GATHER_MS, S.askedAt + NEWS_MS - Date.now())); }   // "open": only which chat is on screen changed
  function onLanguage() { if (S) { frame(S); model(S); draw(); } }
  var WINDOW = { "javis:agent-jobs-changed": onChanged, "javis:team-event": onNews, "javis:resonance-agents-changed": onNews, "javis:sessions-changed": onNews,
    "javis:ai-health": draw, "javis:i18n": onLanguage };

  // console.js calls it again, without unmount(), when the brain changes.
  function mount(host) {
    unmount();
    host.innerHTML = '<div class="today uk-page"></div>';
    var brain = window.currentBrainPath(), el = host.firstElementChild;
    S = { el: el, brain: brain, desk: desk(brain), attention: window.JavisAttention.held(brain), attentionClock: 0, tasks: null, mine: null, chats: null, aiSeen: false, startRead: false, data: {}, errors: {}, asked: {}, taken: {},
      drawn: {}, cards: {}, ticked: {}, items: [], shown: [], kept: [], all: false, composing: false, calendarAt: 0, askedAt: 0, timer: null, soon: null };
    S.desk.decided = {};
    frame(S);
    el.addEventListener("click", onClick);
    el.addEventListener("input", onInput);
    el.addEventListener("change", onChange);
    el.addEventListener("keydown", onKey);
    el.addEventListener("submit", function (e) { e.preventDefault(); if (S) giveWork(); });
    el.addEventListener("compositionstart", function () { if (S) S.composing = true; });
    el.addEventListener("compositionend", function () { if (S) S.composing = false; });
    Object.keys(WINDOW).forEach(function (n) { window.addEventListener(n, WINDOW[n]); });
    document.addEventListener("visibilitychange", onVisible);
    draw();
    refresh();
  }
  function unmount() {
    if (!S) return;
    clearTimeout(S.timer);
    clearTimeout(S.soon);
    Object.keys(WINDOW).forEach(function (n) { window.removeEventListener(n, WINDOW[n]); });
    document.removeEventListener("visibilitychange", onVisible);
    S = null;
  }

  window.JavisToday = { mount: mount, unmount: unmount };
})();
