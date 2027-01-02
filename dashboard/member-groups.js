/* member-groups.js - the Groups page of an account that is not the owner (2027-01-02): the group chats they are in, with
   people and assistants in one chat. Section 9 of docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

   The list on the left, the open group on the right; on a phone one of the two, and an open group takes the whole
   screen. The server decides everything: who is in, what each may read, who may call which assistant. This page only
   draws what it was given, on the routes /me/teams* (server/team_api.py, group_routes.py).

   Live: `javis:team-event` (app.js) hands on the frames of the socket. After a lost connection (team_resync) the page
   reads again and fills the gap. Words of people are text; an assistant's answer is drawn by chat-render.js as an answer
   in a chat, so a picture from outside waits for a tap.

   Plugged in when it is loaded: window.JavisMemberGroupInfo {openCreate(options, done), openInfo(team_id, done), close()}
   (member-group-info.js). Without it there is no button for either. Lazy group "membergroups": the rules without a page
   (member-groups-model.js), the messages of a group (member-groups-log.js), the writing box (member-groups-write.js).
   No em dash. */
(function (root) {
  "use strict";

  var M = root.JavisMemberGroupsModel;
  var PAGE = 30, LONG_PAGE = 100, SEND_MS = 30000, NEWS_MS = 600, NEAR_END = 80, RELOAD_MS = 60000, RELOAD_KEY = "javis.groups.reloaded";

  function t(k, o) { return root.t ? root.t(k, o) : k; }
  function ic(name) { return root.ic ? root.ic(name) : ""; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function info() { return root.JavisMemberGroupInfo || null; }
  function me() { return root.JavisAccount && root.JavisAccount.user ? root.JavisAccount.user() : ""; }
  function oneColumn() { return !!(root.matchMedia && root.matchMedia("(max-width: 767px)").matches); }

  // {ok, status, data}; status 0: no answer came.
  async function call(url, body) {
    var stop = typeof AbortController === "function" ? new AbortController() : null;
    var timer = stop && setTimeout(function () { stop.abort(); }, SEND_MS);
    try {
      var init = { credentials: "same-origin", cache: "no-store", signal: stop ? stop.signal : undefined };
      if (body) Object.assign(init, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      var r = await fetch(url, init), d = await r.json().catch(function () { return null; });
      return { ok: r.ok && !!d && d.ok !== false, status: r.status, data: d || {} };
    } catch (e) { return { ok: false, status: 0, data: {} }; } finally { clearTimeout(timer); }
  }
  function teamUrl(id, tail) { return "/me/teams/" + encodeURIComponent(id) + (tail || ""); }
  // S: the page on screen. `chat`: the open group, null for none; a new one for each opening, so a late answer for
  // another one finds itself out of date. `want`: a group asked for that no list has shown yet.
  var S = null, want = "", listTimer = 0, atFoot = null;

  function alive() { return !!(S && document.body.contains(S.host)); }
  function here(chat) { return alive() && S.chat === chat; }
  function at(sel) { return S.host.querySelector(sel); }
  function rowOf(id) { return (S.list || []).filter(function (g) { return g.team_id === id; })[0] || null; }

  function mount(el) {
    leave();
    S = { host: el, list: null, mayCreate: false, failed: false, said: "", chat: null };
    el.innerHTML = '<div class="gchat"><div class="gchat-side"><p class="gchat-said" role="status" tabindex="-1"></p><div class="gchat-list"></div></div>' +
      '<section class="gchat-main"></section></div>';
    el.querySelector(".gchat").addEventListener("click", onClick);
    drawList();
    drawChat();
    return loadList();
  }
  // console.js: another page comes in its place.
  function leave() {
    if (S && info() && info().close) info().close();
    if (S && S.chat) { closeStep(S.chat); S.chat.log.stop(); }
    S = null;
  }
  // Somebody else is signed in here now (from another tab): nothing of the one before stays, and the page starts again.
  function isMine(r) {
    if (r.status !== 400 && (!r.data.you || !me() || r.data.you === me())) return true;      // 400: the owner asks
    var host = S.host;
    host.innerHTML = "";
    leave();
    write.forget();
    want = "";
    if (!reloadOnce()) startAgain(host);
    return false;
  }
  // At most once a minute, as in account-mode.js: when loading again does not help, it must not go on for ever.
  function reloadOnce() {
    try {
      var at = Number(root.sessionStorage.getItem(RELOAD_KEY) || 0);
      if (Date.now() - at < RELOAD_MS) return false;
      root.sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
    } catch (e) { return false; }
    root.location.reload();
    return true;
  }
  function startAgain(host) {
    host.innerHTML = root.JavisUiKit.error({ text: t("mg.err_load"), retryAttr: "data-start-again" });
    host.querySelector("[data-start-again]").addEventListener("click", function () { root.location.reload(); });
  }

  // ---- the list ----
  async function loadList() {
    var s = S, mine = s.asked = (s.asked || 0) + 1;
    var r = await call("/me/teams");
    if (!alive() || S !== s || s.asked !== mine || !isMine(r)) return;
    s.failed = !r.ok;
    if (r.ok) {
      s.list = M.inOrder(r.data.teams);
      s.mayCreate = !!r.data.may_create;
      tellMenu();
      plugCreate();
      if (s.chat) {
        var now = rowOf(s.chat.id);
        if (!now) return gone();
        if (!!now.inside !== s.chat.inside) return openGroup(s.chat.id);     // put in, or out but still running it
        var brain = s.chat.row.brain;
        s.chat.row = now;
        drawHead();
        write.draw();
        if (brain !== now.brain) drawLog("");
        if (s.chat.detailDue) loadDetail(s.chat);
      }
      if (want) return openGroup(want);
    } else if (want) {           // not opened by surprise by a later read
      want = "";
      S.said = t("mg.not_found");
    }
    drawList();
  }
  function tellMenu() {
    if (root.JavisRailUnread && root.JavisRailUnread.groups) root.JavisRailUnread.groups({ teams: S.list, may_create: S.mayCreate });
  }
  function plugCreate() {
    if (!root.JavisShell || !root.JavisShell.setAction) return;
    root.JavisShell.setAction("teams", S.mayCreate && info() ? function () {
      return root.JavisShell.mainButton("plus", t("mg.create"));
    } : "", create);
  }
  async function create() {
    if (S.creating) return;
    var s = S;
    s.creating = true;
    var r = await call("/me/teams/options");
    s.creating = false;
    if (!alive() || S !== s) return;
    if (!r.ok) { S.said = r.data.error || t("mg.err_load"); return drawList(); }
    info().openCreate(r.data, function (id) { if (alive()) loadList().then(function () { if (id) openGroup(id); }); });
  }

  function preview(g) {
    var m = g.last;
    if (!m) return t("mg.no_message");
    var words = (m.author_kind === "agent" ? M.oneLine(m.content) : String(m.content || "").replace(/\s+/g, " ").trim()).slice(0, 120);
    return m.author_kind === "system" || m.hidden ? words : (m.mine ? t("mg.you") : m.author_name) + ": " + words;
  }
  function clock(ts) { var d = new Date(Number(ts) * 1000); return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2); }
  function dayText(ts) {
    var now = Date.now() / 1000, day = M.dayOf(ts);
    if (day === M.dayOf(now)) return t("mg.today");
    if (day === M.dayOf(now - 86400)) return t("mg.yesterday");
    return day.split("-").reverse().map(function (x) { return ("0" + x).slice(-2); }).join("/").replace(/\d\d$/, day.slice(0, 4));
  }
  function when(ts) { return M.dayOf(ts) === M.dayOf(Date.now() / 1000) ? clock(ts) : dayText(ts); }

  function rowHtml(g) {
    var on = S.chat && S.chat.id === g.team_id, n = g.inside && g.unread ? g.unread.n : 0;
    var under = g.inside ? preview(g) : t("mg.outside_short");
    return '<button type="button" class="gchat-row' + (n ? " unread" : "") + '" data-open="' + esc(g.team_id) + '"' + (on ? ' aria-current="true"' : "") + ">" +
      '<span class="gchat-row-top"><b>' + esc(g.name) + "</b>" +
      (g.muted ? '<span class="gchat-mark" role="img" aria-label="' + esc(t("mg.muted")) + '">' + ic("bell-off") + "</span>" : "") +
      (g.last ? "<time>" + esc(when(g.last.ts)) + "</time>" : "") + "</span>" +
      (g.business_team_name ? '<small class="gchat-team">' + esc(g.business_team_name) + "</small>" : "") +
      '<span class="gchat-row-sub"><span>' + esc(g.status === "archived" ? t("mg.archived_short") : under) + "</span>" +
      (n ? '<span class="gchat-n" aria-hidden="true">' + n + '</span><span class="gchat-words">' + esc(t("mg.unread", { n: n })) + "</span>" : "") + "</span></button>";
  }
  function drawList() {
    if (!alive()) return;
    var UK = root.JavisUiKit, list = S.list, rows, row = function (g) { return { key: "g" + g.team_id, html: rowHtml(g) }; };
    var one = function (html) { return [{ key: "one", html: "<div>" + html + "</div>" }]; };
    at(".gchat-said").textContent = S.said;
    if (!list) rows = one(S.failed ? UK.error({ text: t("mg.err_load"), retryAttr: "data-again" }) : UK.skeleton(4));
    else if (!list.length) rows = one(UK.empty({ icon: "messages-square", text: t(S.mayCreate && info() ? "mg.none_create" : "mg.none") }));
    else {
      var inside = list.filter(function (g) { return g.inside; }), outside = list.filter(function (g) { return !g.inside; });
      rows = inside.map(row).concat(outside.length ? [{ key: "cap", html: '<h2 class="gchat-cap">' + esc(t("mg.outside_cap")) + "</h2>" }] : [], outside.map(row));
    }
    patch(at(".gchat-list"), rows);
  }

  // ---- an open group ----
  // One that is not in the list on screen is looked for in the newest one first; not there either: one line says so.
  function openGroup(id) {
    if (!alive()) { want = id; return; }
    var row = rowOf(id), was = S.chat, asked = want === id;
    if (!row) {
      want = asked && S.list ? "" : id;
      if (want) return loadList();
      S.said = t("mg.not_found");
      return drawList();
    }
    want = "";
    if (was) was.log.stop();
    var chat = S.chat = { id: id, row: row, inside: !!row.inside, step: was ? was.step : null, people: [], agents: [], detail: "", readId: 0,
      note: null, below: false, pop: null, end: true };
    chat.log = root.JavisMemberGroupsLog.create(readPage(chat), function (how) { drawLog(how); }, function () { return here(chat); });
    S.said = "";
    if (!chat.step && oneColumn() && root.JavisShell && root.JavisShell.backCloses) chat.step = root.JavisShell.backCloses(closeGroup);
    drawList();
    drawChat();
    at(".gchat-main h2").focus({ preventScroll: true });
    loadDetail(chat);
    if (chat.inside) return chat.log.sync();
  }
  function closeStep(chat) { var step = chat.step; chat.step = null; if (step) step(); }
  function closeGroup() {
    if (!alive() || !S.chat) return;
    var id = S.chat.id;
    closeStep(S.chat);
    S.chat.log.stop();
    S.chat = null;
    drawChat();
    drawList();
    (S.said ? at(".gchat-said") : at('.gchat-row[data-open="' + id + '"]') || at(".gchat-said")).focus({ preventScroll: true });
  }
  // Taken out while it was open (or the group is no more): back to the list, with a line that says so.
  function gone() {
    write.forget(S.chat.id);
    S.said = t("mg.gone");
    closeGroup();
    loadList();
  }

  async function loadDetail(chat) {
    chat.detailDue = false;
    var r = await call(teamUrl(chat.id));
    if (!here(chat)) return;
    chat.detail = r.ok ? "ok" : "failed";
    if (r.ok) { chat.people = r.data.people || []; chat.agents = r.data.agents || []; }
    drawHead();
    write.draw();
    if (document.activeElement && document.activeElement === at(".gchat-in")) write.typing();      // an "@" may wait for them
  }

  function readPage(chat) {
    return async function (before) {
      var r = await call(teamUrl(chat.id, "/messages?limit=" + (before && chat.reach !== "near" ? LONG_PAGE : PAGE) +
        (before ? "&before_ts=" + before.ts + "&before_id=" + before.id : "")));
      if (here(chat) && r.status === 404) { gone(); return null; }
      if (r.ok && !before) chat.readId = Math.max(chat.readId, r.data.read_msg_id || 0);
      return r.ok ? r.data : null;
    };
  }
  async function older(chat) {
    if (chat.older || !chat.log.msgs || !chat.log.msgs.length) return;
    chat.older = true;
    chat.reach = chat.log.olderUnread ? "" : "near";
    var ok = await chat.log.older();
    chat.older = false;
    chat.reach = "";
    if (!here(chat)) return;
    if (!ok) write.note(chat, t("mg.err_load"), true);
    drawLog("older");
  }

  function atEnd() { var log = at(".gchat-log"); return !log || log.scrollHeight - log.scrollTop - log.clientHeight < NEAR_END; }
  function toEnd() { var log = at(".gchat-log"); if (log) { log.scrollTop = log.scrollHeight; S.chat.end = true; } }
  // For a change that takes room from the messages: whoever was at the end of them stays there.
  function keepEnd(change) {
    var end = atEnd();
    change();
    if (end) toEnd();
  }
  // What they have seen: the newest message, once it is on a screen somebody looks at and none before it is missing.
  async function markRead(chat) {
    var last = chat.inside ? chat.log.last() : 0;
    if (!last || last <= chat.readId || chat.reading || chat.readWait || document.hidden || !chat.log.whole() || !atEnd()) return;
    if (await readUpTo(chat, last)) { if (here(chat)) markRead(chat); return; }       // what came while it was on its way
    var steps = root.JavisMemberGroupsLog.AGAIN_MS, n = chat.readFails = (chat.readFails || 0) + 1;
    chat.readWait = true;
    setTimeout(function () { chat.readWait = false; if (here(chat)) markRead(chat); }, steps[Math.min(n, steps.length) - 1]);
  }
  // Tells the server; false when it did not take it.
  async function readUpTo(chat, id) {
    chat.reading = true;
    var r = await call(teamUrl(chat.id, "/read"), { message_id: id });
    chat.reading = false;
    if (!r.ok) return false;
    chat.readFails = 0;
    chat.readId = Math.max(chat.readId, id);
    if (!alive()) return true;
    S.list = (S.list || []).map(function (g) { return g.team_id === chat.id ? Object.assign({}, g, { unread: { n: 0, at: 0 } }) : g; });
    tellMenu();
    drawList();
    return true;
  }
  // More unread ones than are loaded: one press calls all of them read.
  async function markAll(chat) {
    if (chat.reading) return;
    var last = chat.log.last(), ok = await readUpTo(chat, last);
    if (ok) chat.log.seen(last);
    if (!here(chat)) return;
    write.note(chat, ok ? "" : t("mg.err_do"), true);
    drawLog("");
  }

  // ---- drawing the open group ----
  function button(cls, attrs, icon, label, words) {
    return '<button type="button" class="' + cls + '" ' + attrs + ' title="' + esc(label) + '" aria-label="' + esc(label) + '">' + ic(icon) +
      (words ? "<span>" + esc(label) + "</span>" : "") + "</button>";
  }
  function drawChat() {
    var chat = S.chat, main = at(".gchat-main");
    at(".gchat").classList.toggle("open", !!chat);
    if (chat) chat.pop = null;
    if (!chat) {
      main.innerHTML = '<div class="gchat-pick">' + ic("messages-square") + "<p>" + esc(t("mg.pick")) + "</p></div>";
      return;
    }
    main.innerHTML = '<header class="gchat-head"></header>' + (chat.inside
      ? '<div class="gchat-log" role="log" tabindex="0" aria-label="' + esc(t("mg.messages")) + '"></div>' +
        '<div class="gchat-foot"></div>'
      : '<div class="gchat-pick">' + ic("lock") + "<p>" + esc(t("mg.outside")) + "</p></div>");
    drawHead();
    if (!chat.inside) return;
    var log = at(".gchat-log");
    log.addEventListener("scroll", function () {
      if (!here(chat)) return;
      chat.end = atEnd();
      if (!chat.end) return;
      if (chat.below) { chat.below = false; write.drawNote(); }
      markRead(chat);
    }, { passive: true });
    // A phone's keyboard, a turned screen, a longer text below: the end stays in sight for who was there.
    if (atFoot) atFoot.disconnect();
    atFoot = root.ResizeObserver ? new root.ResizeObserver(function () { if (here(chat) && chat.end) toEnd(); }) : null;
    if (atFoot) atFoot.observe(log);
    write.draw();
    drawLog("open");
  }
  function drawHead() {
    var chat = S.chat, head = at(".gchat-head"), g = chat.row;
    var failed = chat.detail === "failed";
    var about = failed ? t("mg.err_detail") : [g.business_team_name, chat.people.length ? t("mg.count", { people: chat.people.length, agents: chat.agents.length }) : ""].filter(Boolean).join(" · ");
    var held = head.contains(document.activeElement) && document.activeElement.tagName === "H2";
    patch(head, [{ key: "back", html: button("gchat-ic gchat-back", "data-back", "arrow-left", t("mg.back")) },
      { key: "name", html: '<div class="gchat-name"><h2 tabindex="-1">' + esc(g.name) + "</h2>" + (about ? "<small>" + esc(about) + "</small>" : "") + "</div>" }]
      .concat(failed ? [{ key: "again", html: '<button type="button" class="gchat-do" data-detail>' + esc(t("common.retry")) + "</button>" }] : [], info() ? [{ key: "info", html: button("gchat-ic", "data-info", "info", t("mg.info")) }] : []));
    if (held) head.querySelector("h2").focus({ preventScroll: true });
  }

  function textHtml(m, brain) {
    if (m.hidden) return '<p class="gchat-hid">' + ic("lock") + "<span>" + esc(m.content) + "</span></p>";
    if (m.author_kind !== "agent" || !root.mdToHtml) return '<div class="gchat-text">' + esc(m.content) + "</div>";
    return '<div class="msg-javis gchat-ai"><div class="bubble">' + root.mdToHtml(m.content, brain || "-", { chat: true }) + "</div></div>";
  }
  // A picture of the group's brain is shown in an answer when the server says which brain that is. Of anything else only
  // the name: the server gives this account no other file (GET /files/raw), and the pages a link opens are the owner's.
  var LEADS_AWAY = "a.jv-fdownload, video, audio, a.jv-floc, a.jv-wikilink, a.jv-flocal, a.jv-cs, a.jv-ht, a.jv-task, .jv-mt";
  function plainLinks(el, brain) {
    var name = function (x, words) { var b = document.createElement("span"); b.className = "gchat-name-only"; b.textContent = words; x.replaceWith(b); };
    Array.prototype.forEach.call(el.querySelectorAll(LEADS_AWAY + (brain ? "" : ", a.jv-img-link")), function (a) {
      var img = a.querySelector("img");
      name(a, a.textContent.trim() || (img && img.getAttribute("alt")) || a.getAttribute("data-vault-path") || "");
    });
  }
  // How far each answer is: rows of their own, so a change is told without the question.
  function answerRows(m, busy) {
    return (m.answers || []).map(function (a) {
      var line = M.answerLine(a, t), key = m.id + ":" + a.slot, off = busy[key] ? " disabled" : "";
      if (!line) return null;
      var act = a.can_stop ? ["data-stop", "mg.stop"] : a.can_retry ? ["data-retry", "common.retry"] : null;
      return { key: "a" + key, html: '<div class="gchat-ans ' + esc(a.status) + '">' + (a.status === "running" ? '<i class="gchat-run" aria-hidden="true"></i>' : "") + "<span>" + esc(line) + "</span>" +
        (act ? '<button type="button" class="gchat-do" ' + act[0] + '="' + esc(key) + '"' + off + ">" + esc(t(act[1])) + "</button>" : "") + "</div>" };
    }).filter(Boolean);
  }
  function messageHtml(m, run, brain) {
    var body = textHtml(m, brain) + ((m.meta && m.meta.files) || []).map(function (f) {
      return '<p class="gchat-file">' + ic("paperclip") + "<span>" + esc(f.name) + "</span></p>";
    }).join("");
    if (m.author_kind === "system") return '<div class="gchat-sys">' + esc(m.content) + "</div>";
    var ai = m.author_kind === "agent", name = m.mine ? t("mg.you") : m.author_name || t(ai ? "mg.assistant" : "mg.owner");
    var named = m.meta && (m.meta.people || []).indexOf(me()) >= 0;
    var face = ai ? ic("bot") : esc((Array.from(m.author_name || name)[0] || "").toUpperCase());
    return '<div class="gchat-msg' + (run ? " run" : "") + (m.mine ? " mine" : "") + (ai ? " ai" : "") + (named ? " named" : "") + '">' +
      (run ? "" : '<span class="gchat-face" aria-hidden="true">' + face + "</span>" +
        '<div class="gchat-who"><b>' + esc(name) + "</b>" + (m.answer_to ? "<span>" + esc(t("mg.answer_to", { name: m.answer_to })) + "</span>" : "") +
        "<time>" + esc(clock(m.ts)) + "</time></div>") + body + "</div>";
  }
  function logRows(chat) {
    var out = [], prev = null, log = chat.log, brain = chat.row.brain || "";
    if (log.more) out.push({ key: "more", html: '<div class="gchat-more"><button type="button" class="uk-btn" data-older>' + esc(t(log.olderUnread ? "mg.older_unread" : "mg.older")) + "</button>" +
      (log.olderUnread ? '<button type="button" class="gchat-do" data-allread>' + esc(t("mg.mark_read")) + "</button>" : "") + "</div>" });
    log.msgs.forEach(function (m) {
      var day = !prev || M.dayOf(prev.ts) !== M.dayOf(m.ts), mark = m.id === log.newFrom;
      if (day) out.push({ key: "day" + M.dayOf(m.ts), html: '<div class="gchat-day"><span>' + esc(dayText(m.ts)) + "</span></div>" });
      if (mark) out.push({ key: "new", html: '<div class="gchat-day new"><span>' + esc(t("mg.new")) + "</span></div>" });
      out.push({ key: "m" + m.id, html: messageHtml(m, !day && !mark && M.sameRun(prev, m), brain), made: m.author_kind === "agent" ? function (el) { plainLinks(el, brain); } : null });
      out.push.apply(out, answerRows(m, chat.busy || {}));
      prev = m;
    });
    return out;
  }
  // `how`: "open" (to the first new message, else the end), "older" (the words on screen stay), "own" (to the end), ""
  // (to the end for who was there).
  function drawLog(how) {
    var chat = S.chat, log = at(".gchat-log"), UK = root.JavisUiKit, msgs = chat.log.msgs;
    if (!log) return;
    if (!msgs) {
      patch(log, [{ key: "wait", html: "<div>" + (chat.log.failed ? UK.error({ text: t("mg.err_load"), retryAttr: "data-again" }) : UK.skeleton(5)) + "</div>" }]);
      return;
    }
    var stay = atEnd(), fromEnd = log.scrollHeight - log.scrollTop, was = log.scrollTop, held = log.contains(document.activeElement);
    patch(log, msgs.length ? logRows(chat) : [{ key: "none", html: "<div>" + UK.empty({ icon: "message-circle", text: t("mg.first") }) + "</div>" }]);
    if (held && !log.contains(document.activeElement)) log.focus({ preventScroll: true });     // its button is gone
    var mark = how === "open" && log.querySelector(".gchat-day.new");
    if (mark) log.scrollTop = Math.max(0, mark.offsetTop - 12);
    else if (how === "older") log.scrollTop = log.scrollHeight - fromEnd;
    else log.scrollTop = how || stay ? log.scrollHeight : was;
    chat.end = atEnd();
    markRead(chat);
  }

  // Makes the children of `box` the rows [{key, html, made}], each html one element; `made` changes it once it is made. One that did not change stays as it is:
  // an opened picture, a selection, and what a screen reader was told already.
  function patch(box, rows) {
    var old = {}, next = null;
    Array.prototype.slice.call(box.children).forEach(function (el) { if (el.dataset.k) old[el.dataset.k] = el; else el.remove(); });
    for (var i = rows.length - 1; i >= 0; i--) {
      var el = old[rows[i].key];
      if (!el || el.drawn !== rows[i].html) {
        var made = document.createElement("div");
        made.innerHTML = rows[i].html;
        made = made.firstElementChild;
        made.dataset.k = rows[i].key;
        made.drawn = rows[i].html;
        if (rows[i].made) rows[i].made(made);
        if (el) el.replaceWith(made);
        el = made;
      }
      delete old[rows[i].key];
      if (el.parentNode !== box || el.nextElementSibling !== next) box.insertBefore(el, next);
      next = el;
    }
    Object.keys(old).forEach(function (k) { old[k].remove(); });
  }

  // ---- writing ----
  var write = root.JavisMemberGroupsWrite.create({ t: t, ic: ic, esc: esc, me: me, button: button, patch: patch, at: at, call: call, url: teamUrl,
    keepEnd: keepEnd, gone: gone, chat: function () { return S ? S.chat : null; },
    sent: async function (chat) {
      chat.log.newFrom = 0;
      await chat.log.sync();
      if (here(chat)) drawLog("own");
    } });

  async function answerDo(chat, what, key) {
    var ids = key.split(":");
    chat.busy = Object.assign({}, chat.busy);
    chat.busy[key] = true;
    drawLog("");
    var r = await call(teamUrl(chat.id, "/messages/" + ids[0] + "/answers/" + ids[1] + "/" + what), {});
    delete chat.busy[key];
    if (!here(chat)) return;
    if (!r.ok) write.note(chat, r.status === 429 ? t("mg.full") : r.data.error || t("mg.err_do"), true);
    drawLog("");
    return chat.log.sync();
  }

  // ---- what people press, and what the server tells ----
  function onClick(e) {
    var near = function (sel) { return e.target.closest(sel); }, chat = S.chat, b;
    if ((b = near("[data-open]"))) openGroup(b.dataset.open);
    else if (near("[data-again]")) { if (near(".gchat-list")) { S.failed = false; drawList(); loadList(); } else { chat.log.failed = false; drawLog("open"); chat.log.sync(); } }
    else if (near("[data-back]")) closeGroup();
    else if (near("[data-detail]")) { chat.detail = ""; drawHead(); at(".gchat-main h2").focus({ preventScroll: true }); loadDetail(chat); }
    else if (near("[data-info]")) info().openInfo(chat.id, function () { if (alive()) loadList(); if (here(chat)) loadDetail(chat); });
    else if (near("[data-older]")) older(chat);
    else if (near("[data-allread]")) markAll(chat);
    else if (near("[data-down]")) { chat.below = false; drawLog("own"); write.drawNote(); }
    else if (near("[data-send]")) write.send();
    else if (near("[data-at]")) write.typeAt();
    else if ((b = near("[data-pick]"))) write.pick(Number(b.dataset.pick));
    else if ((b = near("[data-stop]"))) answerDo(chat, "stop", b.dataset.stop);
    else if ((b = near("[data-retry]"))) answerDo(chat, "retry", b.dataset.retry);
  }

  function listSoon() {
    clearTimeout(listTimer);
    listTimer = setTimeout(function () { if (alive()) loadList(); }, NEWS_MS);
  }
  function onEvent(e) {
    if (!alive()) return;
    var d = e.detail || {}, chat = S.chat, open = !!chat && chat.id === d.team_id;
    if (d.type === "team_message") {
      if (open && chat.inside) {
        var end = atEnd(), own = !!d.message.mine;
        chat.log.message(d.message);
        if (chat.log.msgs) {
          chat.below = chat.below && !own || !end && !own;
          drawLog(own ? "own" : "");
          write.drawNote();
        }
      }
      listSoon();
    } else if (d.type === "team_answers") {
      if (!open || !chat.inside) return;
      chat.log.answers(d.message_id, d.answers || []);
      if (chat.log.msgs) drawLog("");
    } else if (d.type === "team_changed") {
      if (open) chat.detailDue = true;
      listSoon();
    } else if (d.type === "team_resync") {
      // Frames may have been missed: said before anything is asked. The list says first whether the group is still theirs.
      if (chat) { chat.detailDue = true; chat.log.owe(); }
      loadList().then(function () { if (chat && chat.inside && here(chat)) chat.log.sync(); });
    } else if (d.type === "team_read") listSoon();
  }

  root.addEventListener("javis:team-event", onEvent);
  root.addEventListener("javis:i18n", function () {
    if (!alive()) return;
    plugCreate();
    drawList();
    drawChat();
  });
  document.addEventListener("visibilitychange", function () { if (!document.hidden && alive() && S.chat && S.chat.inside) markRead(S.chat); });

  // `kit`: what the panels of member-group-info.js use too.
  root.JavisMemberGroups = Object.assign({}, M, { kit: { t: t, ic: ic, esc: esc, me: me, button: button, patch: patch, call: call, url: teamUrl },
    mount: mount, render: mount, leave: leave, openGroup: openGroup, shown: alive,
    refresh: function () { return alive() ? loadList() : undefined; } });
})(window);
