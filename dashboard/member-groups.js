/* member-groups.js - the Groups page of an account that is not the owner (2027-01-02): the group chats they are in, with
   people and assistants in one chat. Section 9 of docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

   The list on the left, the open group on the right; on a phone one of the two, and an open group takes the whole
   screen. The server decides everything: who is in, what each may read, who may call which assistant. This page only
   draws what it was given, on the routes /me/teams* (server/team_api.py, group_routes.py).

   Live: `javis:team-event` (app.js) hands on the frames of the socket. After a lost connection (team_resync) the page
   reads again and fills the gap. Words of people are text; an assistant's answer is drawn by chat-render.js as an answer
   in a chat, so a picture from outside waits for a tap.

   Plugged in when it is loaded: window.JavisMemberGroupInfo {openCreate(options, done), openInfo(team_id, done)}. Without
   it there is no button for either. Lazy group "membergroups". Rules without a page: member-groups-model.js. No em dash. */
(function (root) {
  "use strict";

  var M = root.JavisMemberGroupsModel;
  var PAGE = 30, SEND_MS = 30000, NEWS_MS = 600, NEAR_END = 80;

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
  function newId() {
    var c = root.crypto;
    if (c && c.randomUUID) return c.randomUUID();        // only where the page is served safely
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
  }

  // S: the page on screen. `chat`: the open group, null for none; a new one for each opening, so a late answer for
  // another one finds itself out of date. `drafts` outlive the page: words nobody sent yet.
  var S = null, want = "", drafts = {}, timers = {};

  function alive() { return !!(S && document.body.contains(S.host)); }
  function here(chat) { return alive() && S.chat === chat; }
  function at(sel) { return S.host.querySelector(sel); }
  function rowOf(id) { return (S.list || []).filter(function (g) { return g.team_id === id; })[0] || null; }
  function draftOf(id) { return drafts[id] || (drafts[id] = { text: "", picks: [], key: "", cmid: "" }); }

  function mount(el) {
    leave();
    S = { host: el, list: null, mayCreate: false, failed: false, said: "", chat: null };
    el.innerHTML = '<div class="gchat"><div class="gchat-side"><p class="gchat-said" role="status"></p><div class="gchat-list"></div></div>' +
      '<section class="gchat-main"></section></div>';
    el.querySelector(".gchat").addEventListener("click", onClick);
    drawList();
    drawChat();
    var first = loadList();
    if (want) { var id = want; want = ""; first.then(function () { openGroup(id); }); }
    return first;
  }
  // console.js: another page comes in its place.
  function leave() {
    if (S && S.chat) closeStep(S.chat);
    S = null;
  }

  // ---- the list ----
  async function loadList() {
    var s = S, mine = s.asked = (s.asked || 0) + 1;
    var r = await call("/me/teams");
    if (!alive() || S !== s || s.asked !== mine) return;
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
        s.chat.row = now;
        drawHead();
        drawWrite();
      }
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
    var r = await call("/me/teams/options");
    if (!alive()) return;
    if (!r.ok) { S.said = r.data.error || t("mg.err_load"); return drawList(); }
    info().openCreate(r.data, function (id) { loadList().then(function () { if (id) openGroup(id); }); });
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
      (n ? '<span class="gchat-n" aria-label="' + esc(t("mg.unread", { n: n })) + '">' + n + "</span>" : "") + "</span></button>";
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
  function openGroup(id) {
    if (!alive()) { want = id; return; }
    var row = rowOf(id), was = S.chat;
    if (!row) return;
    var step = was ? was.step : null;
    var chat = S.chat = { id: id, row: row, inside: !!row.inside, step: step, msgs: null, more: false, failed: false, people: [], agents: [],
      live: {}, tick: 0, readId: 0, newFrom: 0, note: null, sending: false, below: false, pop: null };
    S.said = "";
    if (!step && oneColumn() && root.JavisShell && root.JavisShell.backCloses) chat.step = root.JavisShell.backCloses(closeGroup);
    drawList();
    drawChat();
    loadDetail(chat);
    if (chat.inside) { var title = at(".gchat-main h2"); if (title) title.focus({ preventScroll: true }); return sync(chat); }
  }
  function closeStep(chat) { var step = chat.step; chat.step = null; if (step) step(); }
  function closeGroup() {
    if (!alive() || !S.chat) return;
    var id = S.chat.id;
    closeStep(S.chat);
    S.chat = null;
    drawChat();
    drawList();
    var row = at('.gchat-row[data-open="' + id + '"]');
    if (row) row.focus({ preventScroll: true });
  }
  // Taken out while it was open (or the group is no more): back to the list, with a line that says so.
  function gone() {
    delete drafts[S.chat.id];
    S.said = t("mg.gone");
    closeGroup();
    loadList();
  }

  async function loadDetail(chat) {
    var r = await call(teamUrl(chat.id));
    if (!here(chat) || !r.ok) return;
    chat.people = r.data.people || [];
    chat.agents = r.data.agents || [];
    drawHead();
    drawWrite();
  }

  function readPage(chat) {
    return async function (before) {
      var r = await call(teamUrl(chat.id, "/messages?limit=" + PAGE + (before ? "&before_ts=" + before.ts + "&before_id=" + before.id : "")));
      if (here(chat) && r.status === 404) { gone(); return null; }
      if (r.ok && !before && !chat.readId) chat.readId = r.data.read_msg_id || 0;
      return r.ok ? r.data : null;
    };
  }
  // A page read before a live frame came may know less about an answer than the frame did.
  function keepLive(chat, since) {
    Object.keys(chat.live).forEach(function (id) {
      if (chat.live[id].tick > since) chat.msgs = M.withAnswers(chat.msgs, Number(id), chat.live[id].answers);
    });
  }
  // The newest messages, and everything between them and what is on screen. One at a time; asked meanwhile, once more.
  async function sync(chat) {
    if (chat.syncing) { chat.again = true; return chat.syncing; }
    chat.syncing = (async function () {
      do {
        chat.again = false;
        var since = chat.tick, first = !chat.msgs, got = await M.fillGap(chat.msgs || [], readPage(chat), chat.more);
        if (!here(chat)) return;
        chat.failed = !got;
        if (got) {
          chat.msgs = M.mergeMessages(got.messages, newer(chat.msgs, got.messages));
          chat.more = got.more;
          keepLive(chat, since);
          if (first) chat.newFrom = firstNew(chat);
        }
        drawLog(first ? "open" : "");
      } while (chat.again);
    })();
    try { await chat.syncing; } finally { chat.syncing = null; }
  }
  // What came live while the pages were on their way.
  function newer(msgs, page) {
    var last = page.length ? page[page.length - 1].id : 0;
    return (msgs || []).filter(function (m) { return m.id > last; });
  }
  function firstNew(chat) {
    var m = chat.msgs.filter(function (x) { return x.id > chat.readId && !x.mine; })[0];
    return m && chat.readId ? m.id : 0;
  }
  async function older(chat) {
    if (chat.older || !chat.msgs || !chat.msgs.length) return;
    chat.older = true;
    var since = chat.tick, page = await readPage(chat)(chat.msgs[0]);
    chat.older = false;
    if (!here(chat)) return;
    if (page) { chat.msgs = M.mergeMessages(page.messages, chat.msgs); chat.more = !!page.has_more; keepLive(chat, since); }
    else note(chat, t("mg.err_load"), true);
    drawLog("older");
  }

  function atEnd() { var log = at(".gchat-log"); return !log || log.scrollHeight - log.scrollTop - log.clientHeight < NEAR_END; }
  // What they have seen: the newest message, once it is on a screen somebody looks at.
  async function markRead(chat) {
    var last = chat.msgs && chat.msgs[chat.msgs.length - 1];
    if (!last || last.id <= chat.readId || document.hidden || !atEnd()) return;
    chat.readId = last.id;
    var r = await call(teamUrl(chat.id, "/read"), { message_id: last.id });
    if (!alive() || !r.ok) return;
    S.list = (S.list || []).map(function (g) { return g.team_id === chat.id ? Object.assign({}, g, { unread: { n: 0, at: 0 } }) : g; });
    tellMenu();
    drawList();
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
    at(".gchat-log").addEventListener("scroll", function () {
      if (!here(chat) || !atEnd()) return;
      if (chat.below) { chat.below = false; drawNote(); }
      markRead(chat);
    }, { passive: true });
    drawWrite();
    drawLog("open");
  }
  function drawHead() {
    var chat = S.chat, head = at(".gchat-head"), g = chat.row;
    var about = [g.business_team_name, chat.people.length ? t("mg.count", { people: chat.people.length, agents: chat.agents.length }) : ""].filter(Boolean).join(" · ");
    var held = head.contains(document.activeElement) && document.activeElement.tagName === "H2";
    patch(head, [{ key: "back", html: button("gchat-ic gchat-back", "data-back", "arrow-left", t("mg.back")) },
      { key: "name", html: '<div class="gchat-name"><h2 tabindex="-1">' + esc(g.name) + "</h2>" + (about ? "<small>" + esc(about) + "</small>" : "") + "</div>" }]
      .concat(info() ? [{ key: "info", html: button("gchat-ic", "data-info", "info", t("mg.info")) }] : []));
    if (held) head.querySelector("h2").focus({ preventScroll: true });
  }

  function textHtml(m) {
    if (m.hidden) return '<p class="gchat-hid">' + ic("lock") + "<span>" + esc(m.content) + "</span></p>";
    if (m.author_kind !== "agent" || !root.mdToHtml) return '<div class="gchat-text">' + esc(m.content) + "</div>";
    return '<div class="msg-javis gchat-ai"><div class="bubble">' + root.mdToHtml(m.content, null, { chat: true }) + "</div></div>";
  }
  function answersHtml(m, busy) {
    return (m.answers || []).map(function (a) {
      var line = M.answerLine(a, t), key = m.id + ":" + a.slot, off = busy[key] ? " disabled" : "";
      if (!line) return "";
      var act = a.can_stop ? ["data-stop", "mg.stop"] : a.can_retry ? ["data-retry", "common.retry"] : null;
      return '<div class="gchat-ans ' + esc(a.status) + '">' + (a.status === "running" ? '<i class="gchat-run" aria-hidden="true"></i>' : "") + "<span>" + esc(line) + "</span>" +
        (act ? '<button type="button" class="gchat-do" ' + act[0] + '="' + esc(key) + '"' + off + ">" + esc(t(act[1])) + "</button>" : "") + "</div>";
    }).join("");
  }
  function messageHtml(m, run, chat) {
    var body = textHtml(m) + ((m.meta && m.meta.files) || []).map(function (f) {
      return '<p class="gchat-file">' + ic("paperclip") + "<span>" + esc(f.name) + "</span></p>";
    }).join("") + answersHtml(m, chat.busy || {});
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
    var out = [], prev = null;
    if (chat.more) out.push({ key: "more", html: '<button type="button" class="uk-btn gchat-more" data-older>' + esc(t("mg.older")) + "</button>" });
    chat.msgs.forEach(function (m) {
      var day = !prev || M.dayOf(prev.ts) !== M.dayOf(m.ts), mark = m.id === chat.newFrom;
      if (day) out.push({ key: "day" + M.dayOf(m.ts), html: '<div class="gchat-day"><span>' + esc(dayText(m.ts)) + "</span></div>" });
      if (mark) out.push({ key: "new", html: '<div class="gchat-day new"><span>' + esc(t("mg.new")) + "</span></div>" });
      out.push({ key: "m" + m.id, html: messageHtml(m, !day && !mark && M.sameRun(prev, m), chat) });
      prev = m;
    });
    return out;
  }
  // `how`: "open" (to the first new message, else the end), "older" (the words on screen stay), "own" (to the end), ""
  // (to the end for who was there).
  function drawLog(how) {
    var chat = S.chat, log = at(".gchat-log"), UK = root.JavisUiKit;
    if (!log) return;
    if (!chat.msgs) {
      patch(log, [{ key: "wait", html: "<div>" + (chat.failed ? UK.error({ text: t("mg.err_load"), retryAttr: "data-again" }) : UK.skeleton(5)) + "</div>" }]);
      return;
    }
    var stay = atEnd(), fromEnd = log.scrollHeight - log.scrollTop, was = log.scrollTop;
    patch(log, chat.msgs.length ? logRows(chat) : [{ key: "none", html: "<div>" + UK.empty({ icon: "message-circle", text: t("mg.first") }) + "</div>" }]);
    var mark = how === "open" && log.querySelector(".gchat-day.new");
    if (mark) log.scrollTop = Math.max(0, mark.offsetTop - 12);
    else if (how === "older") log.scrollTop = log.scrollHeight - fromEnd;
    else log.scrollTop = how || stay ? log.scrollHeight : was;
    markRead(chat);
  }

  // Makes the children of `box` the rows [{key, html}], each html one element. One that did not change stays as it is:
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
  function callable(chat) { return chat.agents.some(function (a) { return a.mine; }); }
  function drawWrite() {
    var chat = S.chat, foot = at(".gchat-foot");
    if (!foot) return;
    if (chat.row.status === "archived") { foot.innerHTML = '<p class="gchat-shut">' + ic("archive") + "<span>" + esc(t("mg.archived")) + "</span></p>"; return; }
    var hint = t(callable(chat) ? "mg.write" : "mg.write_people"), box = at(".gchat-in");
    if (!box) {
      foot.innerHTML = '<div class="gchat-note" role="status"></div><div class="gchat-pop" id="gchatPop" role="listbox" hidden></div>' +
        '<div class="gchat-box"><textarea class="gchat-in" rows="1" aria-autocomplete="list" aria-controls="gchatPop"></textarea>' +
        button("gchat-ic", "data-at", "at-sign", t("mg.call")) + button("gchat-ic gchat-send", "data-send", "send", t("mg.send")) + "</div>";
      box = at(".gchat-in");
      box.value = draftOf(chat.id).text;
      box.addEventListener("input", onInput);
      box.addEventListener("keydown", onKey);
      box.addEventListener("click", typing);
      box.addEventListener("blur", function () { setTimeout(function () { if (here(chat) && document.activeElement !== box) closePop(); }, 150); });
    }
    at(".gchat-pop").setAttribute("aria-label", t("mg.call"));
    box.setAttribute("placeholder", hint);
    box.setAttribute("aria-label", hint);
    box.readOnly = chat.sending;
    at(".gchat-send").disabled = chat.sending;
    grow(box);
    drawNote();
  }
  // The foot takes its room from the messages: whoever was at the end of them stays there.
  function keepEnd(change) {
    var end = atEnd(), log = at(".gchat-log");
    change();
    if (end && log) log.scrollTop = log.scrollHeight;
  }
  function grow(box) { keepEnd(function () { box.style.height = "auto"; box.style.height = Math.min(box.scrollHeight, 180) + "px"; }); }
  function note(chat, text, bad, again) { chat.note = text ? { text: text, bad: bad, again: again } : null; if (here(chat)) drawNote(); }
  // One line over the box: what went wrong, else who will answer, else that something new is below.
  function drawNote() {
    var chat = S.chat, el = at(".gchat-note");
    if (!el) return;
    var n = chat.note, body = M.bodyOf(draftOf(chat.id));
    var names = draftOf(chat.id).picks.filter(function (p) { return p.kind === "agent" && body.agents.indexOf(p.id) >= 0; }).map(function (p) { return p.name; });
    if (!n && body.agents.length > M.ASSISTANTS_MAX) n = { text: t("mg.too_many", { n: M.ASSISTANTS_MAX }), bad: true };
    var html = n ? '<div class="' + (n.bad ? "bad" : "") + '"><span>' + esc(n.text) + "</span>" +
        (n.again ? '<button type="button" class="gchat-do" data-send>' + esc(t("mg.send_again")) + "</button>" : "") + "</div>"
      : chat.below ? '<div><button type="button" class="uk-btn" data-down>' + ic("arrow-down") + esc(t("mg.new_below")) + "</button></div>"
      : names.length ? "<div><span>" + esc(t("mg.will_answer", { names: names.join(", ") })) + "</span></div>" : "";
    keepEnd(function () { patch(el, html ? [{ key: "n", html: html }] : []); });
  }
  function setDraft(chat, next) { drafts[chat.id] = Object.assign({}, draftOf(chat.id), next); }

  function onInput() {
    var chat = S.chat, box = at(".gchat-in"), d = draftOf(chat.id);
    setDraft(chat, M.editDraft(d, box.value, box.selectionStart));
    chat.note = null;
    grow(box);
    drawNote();
    typing();
  }
  // The list under "@": open while what stands before the caret could be a name.
  function typing() {
    var chat = S.chat, box = at(".gchat-in"), d = draftOf(chat.id);
    var typed = box.selectionStart === box.selectionEnd ? M.mentionAt(box.value, box.selectionStart, d.picks) : null;
    var people = chat.people.filter(function (p) { return p.user_id !== me(); });
    var items = typed ? M.mentionItems(people, chat.agents, typed.query) : [];
    if (!items.length) return closePop();
    chat.pop = { typed: typed, items: items, on: 0 };
    drawPop();
  }
  function closePop() { if (S.chat && S.chat.pop) { S.chat.pop = null; drawPop(); } }
  function drawPop() {
    var pop = S.chat.pop, el = at(".gchat-pop"), box = at(".gchat-in");
    if (!el) return;
    el.hidden = !pop;
    if (!pop) { el.innerHTML = ""; box.removeAttribute("aria-activedescendant"); return; }
    el.innerHTML = ["person", "agent"].map(function (kind) {
      var rows = pop.items.map(function (x, i) {
        return x.kind !== kind ? "" : '<div class="gchat-opt" role="option" id="gchatOpt' + i + '" data-pick="' + i + '" aria-selected="' + (i === pop.on) + '">' +
          '<span class="gchat-face" aria-hidden="true">' + (kind === "agent" ? ic("bot") : esc((Array.from(x.name)[0] || "").toUpperCase())) + "</span><span>" + esc(x.name) +
          (x.hint ? "<small>" + esc(x.hint) + "</small>" : "") + "</span></div>";
      }).join("");
      return rows ? '<div role="group" aria-labelledby="gchatCap_' + kind + '"><div class="gchat-cap" id="gchatCap_' + kind + '">' +
        esc(t(kind === "agent" ? "mg.assistants" : "mg.people")) + "</div>" + rows + "</div>" : "";
    }).join("");
    box.setAttribute("aria-activedescendant", "gchatOpt" + pop.on);
    var on = el.querySelector('[aria-selected="true"]');
    if (on) on.scrollIntoView({ block: "nearest" });
  }
  function pick(i) {
    var chat = S.chat, pop = chat.pop, box = at(".gchat-in");
    if (!pop || !pop.items[i]) return;
    var done = M.pickInto(draftOf(chat.id), pop.typed, pop.items[i]);
    setDraft(chat, done.draft);
    box.value = done.draft.text;
    box.focus({ preventScroll: true });
    box.setSelectionRange(done.caret, done.caret);
    chat.note = null;
    closePop();
    grow(box);
    drawNote();
  }
  function onKey(e) {
    var chat = S.chat, pop = chat.pop;
    if (e.isComposing) return;
    if (pop && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      var n = pop.items.length;
      pop.on = (pop.on + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
      drawPop();
    } else if (pop && (e.key === "Enter" || e.key === "Tab")) pick(pop.on);
    else if (pop && e.key === "Escape") { e.stopPropagation(); closePop(); }
    else if (e.key === "Enter" && !e.shiftKey && !(root.matchMedia && root.matchMedia("(pointer: coarse)").matches)) send();
    else return;
    e.preventDefault();
  }
  function typeAt() {
    var box = at(".gchat-in"), from = box.selectionStart, head = box.value.slice(0, from);
    var said = head && !/\s$/.test(head) ? " @" : "@";
    box.focus({ preventScroll: true });
    box.value = head + said + box.value.slice(box.selectionEnd);
    box.setSelectionRange(from + said.length, from + said.length);
    onInput();
  }

  // The same words sent again carry the same id, so the server keeps one message, one answer and one cost. Other words
  // are another message.
  async function send() {
    var chat = S.chat, d = draftOf(chat.id), body = M.bodyOf(d), key = JSON.stringify(body);
    if (!body.text || chat.sending) return;
    if (body.agents.length > M.ASSISTANTS_MAX) return note(chat, t("mg.too_many", { n: M.ASSISTANTS_MAX }), true);
    if (d.key !== key) setDraft(chat, { key: key, cmid: newId() });
    chat.sending = true;
    chat.note = null;
    closePop();
    drawWrite();
    var r = await call(teamUrl(chat.id, "/messages"), Object.assign({ client_msg_id: draftOf(chat.id).cmid }, body));
    chat.sending = false;
    if (r.ok) delete drafts[chat.id];
    if (!here(chat)) return;
    if (r.status === 404) return gone();
    if (r.ok) {
      at(".gchat-in").value = "";
      note(chat, (r.data.notes || []).join(" "));
    } else {
      note(chat, r.status === 429 ? t("mg.full") : (r.status && r.status < 500 && r.data.error) || t("mg.err_send"), true, true);
    }
    drawWrite();
    if (!r.ok) return;
    chat.newFrom = 0;
    await sync(chat);
    if (here(chat)) drawLog("own");
  }

  async function answerDo(chat, what, key) {
    var ids = key.split(":");
    chat.busy = Object.assign({}, chat.busy);
    chat.busy[key] = true;
    drawLog("");
    var r = await call(teamUrl(chat.id, "/messages/" + ids[0] + "/answers/" + ids[1] + "/" + what), {});
    delete chat.busy[key];
    if (!here(chat)) return;
    if (!r.ok) note(chat, r.status === 429 ? t("mg.full") : r.data.error || t("mg.err_do"), true);
    drawLog("");
    return sync(chat);
  }

  // ---- what people press, and what the server tells ----
  function onClick(e) {
    var near = function (sel) { return e.target.closest(sel); }, chat = S.chat, b;
    if ((b = near("[data-open]"))) openGroup(b.dataset.open);
    else if (near("[data-again]")) { if (near(".gchat-list")) { S.failed = false; drawList(); loadList(); } else { chat.failed = false; drawLog("open"); sync(chat); } }
    else if (near("[data-back]")) closeGroup();
    else if (near("[data-info]")) info().openInfo(chat.id, function () { loadList(); if (here(chat)) loadDetail(chat); });
    else if (near("[data-older]")) older(chat);
    else if (near("[data-down]")) { chat.below = false; drawLog("own"); drawNote(); }
    else if (near("[data-send]")) send();
    else if (near("[data-at]")) typeAt();
    else if ((b = near("[data-pick]"))) pick(Number(b.dataset.pick));
    else if ((b = near("[data-stop]"))) answerDo(chat, "stop", b.dataset.stop);
    else if ((b = near("[data-retry]"))) answerDo(chat, "retry", b.dataset.retry);
  }

  function listSoon() {
    clearTimeout(timers.list);
    timers.list = setTimeout(function () { if (alive()) loadList(); }, NEWS_MS);
  }
  function onEvent(e) {
    if (!alive()) return;
    var d = e.detail || {}, chat = S.chat, open = chat && chat.inside && (d.team_id === chat.id);
    if (d.type === "team_message") {
      if (open && chat.msgs) {
        var end = atEnd(), own = d.message.mine;
        chat.msgs = M.mergeMessages(chat.msgs, [d.message]);
        keepLive(chat, -1);
        if (!end && !own) chat.below = true;
        drawLog(own ? "own" : "");
        drawNote();
      }
      listSoon();
    } else if (d.type === "team_answers") {
      if (!open) return;
      chat.live[d.message_id] = { tick: ++chat.tick, answers: d.answers || [] };
      if (chat.msgs) { keepLive(chat, chat.tick - 1); drawLog(""); }
    } else if (d.type === "team_changed" || d.type === "team_resync") {
      // The list says first whether the open group is still theirs.
      loadList().then(function () {
        if (!chat || !here(chat) || (d.type === "team_changed" && chat.id !== d.team_id)) return;
        loadDetail(chat);
        if (d.type === "team_resync" && chat.inside) sync(chat);
      });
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

  root.JavisMemberGroups = Object.assign({}, M, { mount: mount, render: mount, leave: leave, openGroup: openGroup, shown: alive,
    refresh: function () { return alive() ? loadList() : undefined; } });
})(window);
