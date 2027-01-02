/* app-shell.js - the menu's sections, the header above each page (the section's name, the page's main button and the
   tabs), the user menu and, on a phone, the header's brain picker and the bottom bar's "More" sheet. Which page belongs where is nav-map.js; changing page stays navigateTo in console.js, which hands over what this
   file needs through connect(). Design: docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md, sections 3, 4. */
(function () {
  "use strict";

  var M = window.JavisNavMap, UK = window.JavisUiKit;
  var LAST_TAB = "javis_section_tab.";   // + section id: the tab used last there, in this browser
  var KIND = "javis_ws_loai";            // workspace.js: "agent" or "workflow"
  var FLOW = "workspace:workflow";
  var BARE = ["today", "chat"];          // sections with no header
  var PANEL = { sectionHead: "cviewBody", homeHead: "hudCenter" };   // what the tabs of each header lead to

  var host = null;      // console.js: {env(): the options of nav-map build(), nav: the Alpine store}
  var actions = {};     // page id -> {html, run}: its main button, for as long as the page is open
  var drawn = { page: "", tab: "", where: "", html: "" };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function read(key) { try { return localStorage.getItem(key) || ""; } catch (e) { return ""; } }
  function write(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* kept for this visit only */ } }
  // The words of a section or a tab: its dictionary key, or the plugin's own label when the key has no translation.
  function word(x) {
    var s = x.labelKey ? window.t(x.labelKey) : "";
    return s && s !== x.labelKey ? s : x.label || "";
  }
  function pageWord(id, part) { return word({ labelKey: "page." + id + "." + part }); }
  function byId(list, id) { return list.filter(function (x) { return x.id === id; })[0]; }

  function sections() { return host ? M.build(Object.assign({ hasToday: true }, host.env())) : []; }
  // The same sections as the menu template draws them.
  function menu() {
    return sections().map(function (s) { return Object.assign({}, s, { label: word(s), svg: window.ic(s.icon) }); });
  }
  // The section and tab to light; both "" for a page the menu does not have.
  function lit(page, kind, list) {
    return M.sectionOf(page === "workspace" && kind === "workflow" ? FLOW : page, list) || { section: "", tab: "" };
  }
  // Where a tap on a section leads: the tab used last there, else the first one.
  function landing(section) { return (byId(section.tabs, read(LAST_TAB + section.id)) || section.tabs[0]).id; }

  function savedKind() { return read(KIND) === "workflow" ? "workflow" : "agent"; }
  function openTab(id) {
    var nav = host.nav;
    if (id !== "workspace" && id !== FLOW) { nav.go(id); return; }
    var kind = id === FLOW ? "workflow" : "agent";
    if (nav.active !== "workspace") {
      var was = savedKind();
      write(KIND, kind);    // the page reads it when it is drawn
      nav.go("workspace");
      if (nav.active === "workspace") nav.kind = kind;
      else write(KIND, was);   // it asked about unsaved changes and the person stayed
    } else {
      write(KIND, kind);
      nav.kind = kind;
      var page = window.JavisWorkspace || window.JavisMemberAgents;   // not loaded yet: it reads KIND when it is drawn
      if (page) page.openTab(kind);
    }
  }
  function openSection(id) {
    var s = byId(sections(), id);
    if (s) openTab(landing(s));
    return !!s;
  }

  // While the partners page is open it says which of its two tabs holds an unread chat; otherwise one mark covers both.
  function tabUnread(nav, tab) {
    var own = nav.kindUnread;
    if (own && tab === "workspace") return !!own.agent;
    if (own && tab === FLOW) return !!own.workflow;
    return !!nav.unread[tab];
  }

  function headHtml(nav) {
    var at = nav.lit, s = byId(nav.sections, at.section), act = actions[nav.active];
    if (!s || BARE.indexOf(s.id) >= 0) return "";
    var html = '<div class="sec-top"><h1>' + esc(s.label) + "</h1>" + (act
      ? '<div class="sec-act">' + (typeof act.html === "function" ? act.html() : act.html) + "</div>" : "") + "</div>";
    if (s.tabs.length > 1) {
      html += UK.tabs(s.tabs.map(function (tab) {
        return { id: tab.id, label: word(tab), locked: tab.locked, dot: tabUnread(nav, tab.id) };
      }), at.tab, "data-tab", PANEL[nav.active === "home" ? "homeHead" : "sectionHead"], s.label);
    }
    if (M.ADVANCED.indexOf(nav.active) < 0) return html;
    return html + '<div class="sec-trail"><button type="button" class="uk-btn uk-btn-txt" data-back>' + window.ic("chevron-left") +
      esc(window.t("nav.tab.advanced")) + "</button><span>" + esc(pageWord(nav.active, "label")) + "</span></div>";
  }

  // Draws the header where the page on screen needs it: on top of the page area, or above the graph for "home".
  function relocate() {
    if (!host) return;
    var nav = host.nav, page = nav.active, where = page === "home" ? "homeHead" : "sectionHead", at = nav.lit;
    void nav.i18nTick;
    drawUser();
    if (drawn.page && drawn.page !== page) closeMore();
    // Every page that comes on screen becomes its section's last tab, the one restored at start-up too. Only the store's
    // first value ("home", before any page was opened) does not count.
    if (drawn.page && at.tab && at.tab !== drawn.tab) write(LAST_TAB + at.section, at.tab);
    Object.keys(actions).forEach(function (id) { if (id !== page) delete actions[id]; });
    var html = headHtml(nav), focus = document.activeElement, from = focus && focus.closest && focus.closest(".sec-head");
    var same = html === drawn.html && where === drawn.where;
    drawn = { page: page, tab: at.tab, where: where, html: html };
    if (same) return;
    var back = from ? (focus.closest(".sec-act") ? ".sec-act button"
      : focus.dataset.tab ? '[data-tab="' + focus.dataset.tab + '"]' : '[aria-selected="true"]') : "";
    document.getElementById(where === "homeHead" ? "sectionHead" : "homeHead").innerHTML = "";
    var el = document.getElementById(where);
    el.innerHTML = html;
    // What the tabs lead to is a tabpanel named after the open tab, for as long as there are tabs.
    Object.keys(PANEL).forEach(function (head) {
      var panel = document.getElementById(PANEL[head]), tab = head === where && el.querySelector('[role="tab"][aria-selected="true"]');
      if (!panel) return;
      if (tab) { panel.setAttribute("role", "tabpanel"); panel.setAttribute("aria-labelledby", tab.id); }
      else { panel.removeAttribute("role"); panel.removeAttribute("aria-labelledby"); }
    });
    window.Alpine.nextTick(function () {
      UK.revealTab(el);
      var to = back && (el.querySelector(back) || el.querySelector('[aria-selected="true"]'));
      if (to) to.focus({ preventScroll: true });
    });
  }

  // A page's main button, at the right end of the header while that page is open. `html` may be a function, drawn
  // again when the language changes. `onClick` runs when a button in it is pressed.
  function setAction(pageId, html, onClick) {
    if (html) actions[pageId] = { html: html, run: onClick };
    else delete actions[pageId];
    relocate();
  }
  function mainButton(icon, label) {
    return '<button type="button" class="uk-btn uk-btn-pri" title="' + esc(label) + '" aria-label="' + esc(label) + '">' +
      window.ic(icon) + "<span>" + esc(label) + "</span></button>";
  }

  // The Advanced tab: a list that leads to each technical page.
  function renderAdvanced(el) {
    var can = host.env().canOpen;
    el.innerHTML = '<div class="uk-read adv-list">' + M.ADVANCED.filter(can).map(function (id) {
      return '<button type="button" class="uk-row" data-adv="' + id + '"><span class="uk-row-main">' +
        esc(pageWord(id, "label")) + "<small>" + esc(pageWord(id, "sub")) + "</small></span>" +
        window.ic("chevron-right") + "</button>";
    }).join("") + "</div>";
  }

  // ---- "go to page": Ctrl K (Mac: Cmd K) or a search button; go-to.js loads on first use. ----
  function isMac() { return /Mac|iP(hone|ad)/.test((window.navigator || {}).platform); }
  function goTo(how) {
    if (!window.JavisNapCham) return;
    closeUserMenu();
    window.JavisNapCham.goi("goto", function () {
      if (window.JavisGoTo) window.JavisGoTo[how]();
      else UK.toast(window.t("goto.failed"));
    });
  }
  document.addEventListener("keydown", function (e) {
    if (!(isMac() ? e.metaKey : e.ctrlKey) || e.shiftKey || e.altKey || String(e.key).toLowerCase() !== "k") return;
    // The editor (link), terminal and remote browser keep this key.
    if (e.target.closest && e.target.closest(".ne-body, .term-host, .bw-frame")) return;
    e.preventDefault();
    if (!e.repeat) goTo("toggle");
  });

  document.addEventListener("click", function (e) {
    var near = function (sel) { return e.target.closest ? e.target.closest(sel) : null; }, b;
    if ((b = near(".sec-head [data-tab]"))) openTab(b.dataset.tab);
    else if (near(".sec-head [data-back]")) openTab("advanced");
    else if ((b = near(".adv-list [data-adv]"))) host.nav.go(b.dataset.adv);
    else if (near("[data-goto]")) goTo("open");
    else if (near(".sec-head .sec-act button") && actions[host.nav.active] && actions[host.nav.active].run) actions[host.nav.active].run(e);
  });
  // workspace.js: the tab it shows, and which of the two holds an unread chat ({kind, unread}; unread null: it closed).
  window.addEventListener("javis:workspace-tabs", function (e) {
    if (!host) return;
    host.nav.kind = e.detail.kind;
    host.nav.kindUnread = e.detail.unread;
  });
  window.addEventListener("javis:i18n", function () {
    var list = document.querySelector(".adv-list");
    if (list) renderAdvanced(list.parentNode);
  });

  // ---- phone: the bottom bar and the "More" sheet ----
  // The bar holds these and "More" holds the rest; an account with four sections or fewer has them all in the bar. "today"
  // is the owner's alone and "groups" everybody else's, so there are never more than four.
  var PHONE_BAR = ["today", "chat", "groups", "work", "customers"], BAR_ROOM = 4;
  // One touch on an iPhone can arrive as two clicks, and the second must not close what the first opened.
  var GHOST_MS = 400;
  // Open above the sheet: brain picker, reorder box, dialog, (i) note, star card, install guide.
  var ABOVE_SHEET = ".bp-pop.open, .mp-overlay.open, .modal-overlay.open, .info-pop, .sn-wrap, .inud-wrap, .goto-scrim";
  var phone = window.matchMedia ? window.matchMedia("(max-width: 860px)") : null;
  var more = { open: false, at: 0, from: null, stepOut: null };

  // On a phone Back closes the top layer (the sheet, the user menu, the bell's panel, the page finder, the brain list)
  // instead of leaving the app. Each calls backCloses(its close function) when it opens, which adds a history entry, and
  // what that returns when it closes, which takes the entry out again unless Back already did.
  var backs = [];     // what Back closes, newest last; an entry carries how many were open at it
  var owed = 0;       // entries of closed layers, taken out together: a second back() at once would replace the first
  var skipPops = 0;   // popstate events our own step back is about to cause
  function backCloses(close) {
    if (!phone || !phone.matches) return function () {};
    backs.push(close);
    if (owed) owed--;   // takes over the entry of a layer that has just closed
    else try { window.history.pushState({ jvm: backs.length }, ""); } catch (e) { backs.pop(); }   // no history: Back leaves as before
    return function () {
      var i = backs.indexOf(close);
      if (i < 0) return;
      backs.splice(i, 1);
      if (!owed++) setTimeout(stepBack, 0);
    };
  }
  function stepBack() {
    if (!owed) return;
    skipPops++;
    window.history.go(-owed);
    owed = 0;
  }
  window.addEventListener("popstate", function (e) {
    // Our own step back is not news: a page that has just opened may have a layer of its own on top by now.
    if (skipPops) { skipPops--; e.stopImmediatePropagation(); }
    else {
      var n = (e.state && e.state.jvm) || 0;
      while (backs.length > n) backs.pop()();
    }
    if (!layered()) afters.splice(0).forEach(function (fn) { fn(); });
  });
  // For a change to the history entry of the page itself: runs `fn` once no layer's entry is on top of it, ours or one of
  // the Inbox (jvi), the model panel (jvmp), the file editor (jvfe), the picture viewer (jvlb) or the picture cropper.
  var afters = [];
  function layered() { return backs.length + owed + skipPops > 0 || /"(jv\w+|aacrop)":/.test(JSON.stringify(window.history.state) || ""); }
  function afterBack(fn) { if (layered()) afters.push(fn); else fn(); }

  function phoneItems(list) {
    var all = list.length <= BAR_ROOM;
    var inBar = function (s) { return all || PHONE_BAR.indexOf(s.id) >= 0; };
    return { bar: list.filter(inBar), more: list.filter(function (s) { return !inBar(s); }) };
  }

  function drawnControls(box) {
    return Array.prototype.filter.call(box.querySelectorAll("button, select, a[href]"), function (el) { return el.getClientRects().length > 0; });
  }
  // On a phone the menu (.rail) is the sheet; console.css draws it while <body> carries "more-open".
  function showMore(open) {
    var rail = document.querySelector(".rail");
    more.open = open;
    document.body.classList.toggle("more-open", open);
    document.getElementById("moreBtn").setAttribute("aria-expanded", String(open));
    [".hud", "#cview"].forEach(function (sel) {   // nothing behind the sheet takes the keyboard or a screen reader
      var el = document.querySelector(sel);
      if (el) el.inert = open;
    });
    if (open) rail.setAttribute("role", "dialog");
    else rail.removeAttribute("role");
    return rail;
  }
  function openMore() {
    if (more.open || !phone || !phone.matches) return;
    more.from = document.activeElement;
    more.at = Date.now();
    var rail = showMore(true);
    more.stepOut = backCloses(closeMore);
    noticeAway();
    var first = drawnControls(rail)[0];   // the bar's own rows are hidden here
    if (first) first.focus({ preventScroll: true });
  }
  function closeMore() {
    if (!more.open) return;
    var at = document.activeElement, rail = showMore(false);
    more.stepOut();
    // Back to the button, unless the page that just opened already put the cursor somewhere of its own.
    if (more.from && more.from.isConnected && (!at || at === document.body || rail.contains(at))) {
      more.from.focus({ preventScroll: true });
    }
  }
  function tapClose() { if (Date.now() - more.at >= GHOST_MS) closeMore(); }

  // Esc closes the top layer only: read in capture, before that layer closes itself.
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && more.open && !document.querySelector(ABOVE_SHEET)) closeMore();
  }, true);
  // Rotating a phone keeps the sheet; a window that became a computer's has no sheet.
  if (phone && phone.addEventListener) phone.addEventListener("change", function () { if (!phone.matches) closeMore(); });
  document.addEventListener("click", function (e) {
    var near = function (sel) { return e.target.closest ? e.target.closest(sel) : null; };
    if (near("#moreBtn")) { if (more.open) tapClose(); else openMore(); }
    else if (near("#moreBackdrop")) tapClose();
    else if (near(".rail .rail-item, .phone-bar [data-page]")) closeMore();   // the row's own handler has opened the page
  });

  // ---- the user menu, and the brain picker's place ----
  // The buttons in it keep the ids and the handlers they had on the old top bar. These three leave it open, so the
  // change is seen; anything else pressed in it closes it.
  var STAYS = "#themeToggle, #soundToggle, #railLangWrap";
  var me = { from: null, at: 0, width: 0, height: 0, unread: 0, stepOut: null };   // from: the button that opened it, null while it is shut

  function userMenu() { return document.getElementById("userMenu"); }
  function drawUser() {
    var A = window.JavisAccount, name = (A && A.username && A.username()) || window.t("um.you"), photo = A && A.avatar ? A.avatar() : "";
    var spoken = [name, me.unread ? window.t("um.unread", { count: me.unread }) : ""].filter(Boolean).join(", ");
    Array.prototype.forEach.call(document.querySelectorAll("[data-user]"), function (b) {
      var words = b.querySelector(".user-name");
      b.querySelector(".user-av").innerHTML = photo ? '<img src="' + esc(photo) + '" alt="">' : esc((Array.from(name)[0] || "").toUpperCase());
      if (words) words.innerHTML = "<b>" + esc(name) + "</b><small>" + esc(window.t(A && A.member() ? "um.member" : "um.owner")) + "</small>";
      b.setAttribute("aria-label", spoken);
      b.title = spoken;
    });
  }
  // notifications.js: how many notices are unread. A dot on the picture, and words in its name.
  function setUnread(n) {
    me.unread = n;
    document.body.classList.toggle("noti-unread", n > 0);
    drawUser();
  }

  function openUserMenu(anchor) {
    var box = userMenu();
    if (me.from) return;
    closeMore();
    me.from = anchor;
    me.at = Date.now();
    me.width = window.innerWidth;
    me.height = window.innerHeight;
    me.stepOut = backCloses(closeUserMenu);
    box.hidden = false;
    noticeAway();
    anchor.setAttribute("aria-expanded", "true");
    var r = anchor.getBoundingClientRect(), below = r.bottom + 4;
    box.style.left = Math.max(8, Math.min(r.left, window.innerWidth - box.offsetWidth - 8)) + "px";
    box.style.top = Math.max(8, below + box.offsetHeight > window.innerHeight ? r.top - box.offsetHeight - 4 : below) + "px";
    window.addEventListener("keydown", userKey, true);
    drawnControls(box)[0].focus({ preventScroll: true });
  }
  function closeUserMenu() {
    var box = userMenu(), from = me.from, at = document.activeElement;
    if (!from) return;
    var back = !at || at === document.body || box.contains(at);
    me.from = null;
    box.hidden = true;
    from.setAttribute("aria-expanded", "false");
    window.removeEventListener("keydown", userKey, true);
    me.stepOut();
    if (back) from.focus({ preventScroll: true });
  }
  // The user menu is the top layer while it is open: Esc is read on window, before anything under it.
  function userKey(e) {
    if (e.key === "Escape") { e.stopImmediatePropagation(); closeUserMenu(); }
    else if (e.key === "Tab") {
      var all = drawnControls(userMenu()), i = all.indexOf(document.activeElement) + (e.shiftKey ? -1 : 1);
      all[(i + all.length) % all.length].focus({ preventScroll: true });
    } else return;
    e.preventDefault();
  }
  document.addEventListener("pointerdown", function (e) {
    if (!(e.target.closest && e.target.closest("#userMenu, [data-user]"))) closeUserMenu();
  }, true);
  document.addEventListener("click", function (e) {
    var near = function (sel) { return e.target.closest ? e.target.closest(sel) : null; }, b = near("[data-user]");
    if (b) {
      if (!me.from) openUserMenu(b);
      else if (Date.now() - me.at >= GHOST_MS) closeUserMenu();
    } else if (near("#userMenu button") && !near(STAYS)) {
      closeUserMenu();
      if (near("[data-account]")) openTab("account");
    }
  });
  // The button it hangs on has moved. A phone also reports a new height when its address bar slides away or a keyboard
  // opens; its button is at the top and stays.
  window.addEventListener("resize", function () {
    if (window.innerWidth !== me.width || (window.innerHeight !== me.height && !(phone && phone.matches))) closeUserMenu();
  });
  // status-line.js: a notice waits while one of the menus is open, at the top of a phone it would cover them.
  function noticeAway() { if (window.JavisStatusLine) window.JavisStatusLine.sync(); }
  function menuOpen() { return more.open || !!me.from; }
  // notifications.js: the bell's panel closed, the keyboard goes back to the button that leads to it.
  function focusUser() {
    Array.prototype.filter.call(document.querySelectorAll("[data-user]"), function (b) { return b.getClientRects().length > 0; })
      .forEach(function (b) { b.focus({ preventScroll: true }); });
  }

  // The brain picker: the top of the side menu, or the phone's header. One of it, moved, so what other files wired on
  // it keeps working.
  function placeTop() {
    var to = phone && phone.matches ? document.getElementById("phoneTop") : document.querySelector(".rail-top");
    if (!to) return;
    var el = document.querySelector(".navbar-brain");
    if (el && el.parentNode !== to) to.insertBefore(el, to.querySelector("[data-goto]"));
    if (window.JavisBrainPicker && window.JavisBrainPicker.replace) window.JavisBrainPicker.replace();   // its open list
  }
  if (phone && phone.addEventListener) phone.addEventListener("change", placeTop);
  placeTop();
  if (window.JavisAccount && window.JavisAccount.ready) window.JavisAccount.ready.then(drawUser);   // its name arrives with the answer

  // ---- how much waits for the owner: the number at Today in the menu ----
  // The count of GET /attention for the brain in use. The Today page reads that list itself and hands over what it shows
  // (set), so the list is not asked for twice and the two numbers are one. On every other page it is asked for once a
  // minute and when something changed. A count that is not known is null and draws no number; a member never asks.
  // News in a burst is answered by one request, and by no more than one in NEWS_MS; a decision at once.
  var WAIT_MS = 60000, BURST_MS = 800, NEWS_MS = 5000;
  var wait = { answer: null, brain: "", asked: 0, askedAt: 0, timer: null, due: 0 };

  function held(brain) { return wait.brain === brain ? wait.answer : null; }
  function count() {
    var a = held(window.currentBrainPath());
    return a && (a.count || !(a.errors || []).length) ? a.count : null;
  }
  function setWait(answer, brain) {
    wait.asked++;   // a request still on its way is older than this
    wait.answer = answer || null;
    wait.brain = brain === undefined ? window.currentBrainPath() : brain;
    var n = count(), was = host.nav.waits, partial = n !== null && (wait.answer.errors || []).length > 0;
    if (n === null ? was : !was || was.n !== n || was.partial !== partial) host.nav.waits = n === null ? null : { n: n, partial: partial };
  }
  // A later event never puts off what is due sooner.
  function askIn(ms) {
    var due = Date.now() + ms;
    if (wait.timer && wait.due <= due) return;
    clearTimeout(wait.timer);
    wait.timer = setTimeout(ask, ms);
    wait.due = due;
  }
  function ask() {
    clearTimeout(wait.timer);
    wait.timer = null;
    var A = window.JavisAccount;
    if (document.hidden || A.member()) return;   // hidden: asked again when it is looked at
    askIn(WAIT_MS);
    if (!A.user() || host.nav.active === "today") return;
    wait.askedAt = Date.now();
    var mine = ++wait.asked, brain = window.currentBrainPath();
    fetch("/attention?brain=" + encodeURIComponent(brain), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (j) { if (mine === wait.asked) setWait(j && j.ok ? j : null, brain); });
  }
  function watchWaiting() {
    window.addEventListener("javis:agent-jobs-changed", function () { askIn(0); });
    ["javis:team-event", "javis:resonance-agents-changed", "javis:sessions-changed"].forEach(function (name) {
      window.addEventListener(name, function (e) {
        var d = e.detail || {};
        if (d.reason !== "open" && d.type !== "team_typing" && d.type !== "team_read") askIn(Math.max(BURST_MS, wait.askedAt + NEWS_MS - Date.now()));
      });
    });
    document.addEventListener("visibilitychange", ask);
    document.getElementById("graphSource").addEventListener("change", function () { setWait(null); ask(); });
    window.JavisAccount.ready.then(ask);
  }

  function connect(h) {
    host = h;
    watchWaiting();
    if (isMac()) document.getElementById("goToKey").textContent = "Cmd K";
    window.Alpine.effect(relocate);
  }

  window.JavisShell = { connect: connect, sections: sections, menu: menu, word: word, lit: lit, landing: landing, savedKind: savedKind,
    tabUnread: tabUnread, openTab: openTab, openSection: openSection, setAction: setAction, mainButton: mainButton,
    canOpen: function (id) { return !!host && host.env().canOpen(id); },
    relocate: relocate, renderAdvanced: renderAdvanced, phoneItems: phoneItems, closeMore: closeMore, backCloses: backCloses, afterBack: afterBack,
    openUserMenu: openUserMenu, closeUserMenu: closeUserMenu, setUnread: setUnread, focusUser: focusUser, menuOpen: menuOpen };
  window.JavisAttention = { set: setWait, held: held };   // today.js
})();
