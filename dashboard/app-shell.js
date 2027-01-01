/* app-shell.js - the menu's sections and the header above each page: the section's name, the page's main button and the
   tabs. Which page belongs where is nav-map.js; changing page stays navigateTo in console.js, which hands over what this
   file needs through connect(). Design: docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md, sections 3, 4. */
(function () {
  "use strict";

  var M = window.JavisNavMap, UK = window.JavisUiKit;
  var LAST_TAB = "javis_section_tab.";   // + section id: the tab used last there, in this browser
  var KIND = "javis_ws_loai";            // workspace.js: "agent" or "workflow"
  var FLOW = "workspace:workflow";
  var BARE = ["today", "chat"];          // sections with no header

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
    return s && s !== x.labelKey ? s : x.label || s;
  }
  function pageWord(id, part) { return word({ labelKey: "page." + id + "." + part }); }
  function byId(list, id) { return list.filter(function (x) { return x.id === id; })[0]; }

  function sections() { return host ? M.build(Object.assign({ hasToday: false }, host.env())) : []; }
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
      }), at.tab, "data-tab");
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
    window.Alpine.nextTick(function () {
      UK.revealTab(el);
      var to = back && el.querySelector(back);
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

  document.addEventListener("click", function (e) {
    var near = function (sel) { return e.target.closest ? e.target.closest(sel) : null; }, b;
    if ((b = near(".sec-head [data-tab]"))) openTab(b.dataset.tab);
    else if (near(".sec-head [data-back]")) openTab("advanced");
    else if ((b = near(".adv-list [data-adv]"))) host.nav.go(b.dataset.adv);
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

  function connect(h) {
    host = h;
    window.Alpine.effect(relocate);
  }

  window.JavisShell = { connect: connect, sections: sections, menu: menu, word: word, lit: lit, landing: landing, savedKind: savedKind,
    tabUnread: tabUnread, openTab: openTab, openSection: openSection, setAction: setAction, mainButton: mainButton,
    relocate: relocate, renderAdvanced: renderAdvanced };
})();
