/* nav-map.js - which of the seven menu sections and which tab each page belongs to. Pure data, draws nothing; tested in
   node (tests/js/test_nav_map.js). Page ids are unchanged. "workspace:workflow" is the workflow mode of the partners
   page and "advanced" is the list of the ADVANCED pages. Needs rail-layout.js. No em dash. */
(function (root) {
  "use strict";

  var SECTIONS = [
    { id: "today", icon: "sun", tabs: ["today"] },
    { id: "chat", icon: "message-circle", tabs: ["chat"] },
    { id: "work", icon: "list-checks", tabs: ["tasks"] },
    { id: "customers", icon: "headset", tabs: ["conversations"] },
    { id: "team", icon: "users", tabs: ["workspace", "teams", "workspace:workflow", "skills", "plugins"] },
    { id: "knowledge", icon: "brain", tabs: ["files", "home", "learn", "share"] },
    { id: "settings", icon: "sliders-horizontal", tabs: ["settings", "models", "mcp", "channels", "packs", "account", "advanced"] },
  ];
  // For an account that is not the owner the group chats stand alone, right after Chat: they are where its people talk.
  var MEMBER_GROUPS = { id: "groups", icon: "messages-square", tabs: ["teams"] };
  // The five groups of server/plugin_menu.py (and of voice commands) -> the section that stands for each.
  var LEGACY_GROUP = { viec: "work", bo_nao: "knowledge", nang_luc: "team", ket_noi: "settings", he_thong: "settings" };
  var ADVANCED = ["webhooks", "logins", "terminal", "browser", "resources"];
  // Pages with no tab of their own light the tab they were reached from.
  var UNDER = { usage: "settings", pet: "settings", logs: "settings", chatbots: "conversations", coding: "chat" };
  ADVANCED.forEach(function (id) { UNDER[id] = "advanced"; });
  // Tabs whose word differs from the page's own name.
  var TAB_KEY = { today: "nav.section.today", settings: "settings.tab.general", models: "nav.tab.ai",
    packs: "nav.tab.store", "workspace:workflow": "ws.tab_workflow", advanced: "nav.tab.advanced" };

  var rail = function () {
    return root ? root.JavisRailLayout : require("./rail-layout.js");
  };
  var ordered = function (ids, order) { return rail().applyOrder([{ id: "", ids: ids }], order)[0].ids; };
  // A saved order is made of page ids, so it never names the workflow mode: that tab follows Partners.
  function teamOrder(ids, order) {
    if (!Array.isArray(order) || !order.length || ids.indexOf("workspace:workflow") < 0) return ordered(ids, order);
    var out = ordered(ids.filter(function (id) { return id !== "workspace:workflow"; }), order);
    out.splice(out.indexOf("workspace") + 1, 0, "workspace:workflow");
    return out;
  }

  function pluginTab(p) {
    var tab = { id: p.id, label: p.label };
    if (p.labelKey) tab.labelKey = p.labelKey;
    return tab;
  }

  // plugins: rail-layout.js pluginItems(); locked: lockedItems(); order: the account's menu_order or null.
  // Returns the sections this account sees, each with its tabs; an empty one is left out.
  function build(opts) {
    var member = !!opts.member, plugins = opts.plugins || [];
    var open = function (id) {
      if (id === "today") return !member && !!opts.hasToday;
      if (id === "advanced") return ADVANCED.some(opts.canOpen);
      return opts.canOpen(id.split(":")[0]);
    };
    // A locked item is a tab of Settings right after General, and so is the plugin that unlocks it.
    var extra = {};
    (member ? [] : opts.locked || []).forEach(function (l) {
      extra[l.id] = { id: l.id, labelKey: "lock." + l.slot + ".label", locked: true };
    });
    var afterGeneral = Object.keys(extra), last = {}, own = [];
    plugins.forEach(function (p) {
      if (!opts.canOpen(p.id)) return;
      extra[p.id] = pluginTab(p);
      var section = LEGACY_GROUP[p.group];
      if (p.unlocks) afterGeneral.push(p.id);
      else if (section === "work") own.push(p);   // Tasks has no page tabs: the plugin stands alone
      else (last[section] = last[section] || []).push(p.id);
    });

    var out = [];
    (member ? [].concat(SECTIONS.slice(0, 2), MEMBER_GROUPS, SECTIONS.slice(2)) : SECTIONS).forEach(function (s) {
      var ids = s.tabs.filter(function (id) { return open(id) && !(member && id === "teams" && s !== MEMBER_GROUPS); });
      if (s.id === "settings") ids.splice.apply(ids, [ids[0] === "settings" ? 1 : 0, 0].concat(afterGeneral));
      var tail = last[s.id] || [];
      // In Team the plugins stay last, whatever the saved order says.
      ids = s.id === "team" ? teamOrder(ids, opts.order).concat(ordered(tail, opts.order)) : ordered(ids.concat(tail), opts.order);
      if (ids.length) {
        out.push({ id: s.id, icon: s.icon, labelKey: "nav.section." + s.id,
          tabs: ids.map(function (id) { return extra[id] || { id: id, labelKey: s === MEMBER_GROUPS ? "nav.section.groups" : TAB_KEY[id] || "page." + id + ".label" }; }) });
      }
      if (s.id !== "customers") return;
      ordered(own.map(function (p) { return p.id; }), opts.order).forEach(function (id) {
        var p = own.filter(function (x) { return x.id === id; })[0], section = pluginTab(p);
        section.icon = p.icon;
        section.tabs = [pluginTab(p)];
        out.push(section);
      });
    });
    return out;
  }

  // The section and tab to light for a page, or null when this account's menu has neither.
  function sectionOf(pageId, sections) {
    var find = function (tabId) {
      for (var i = 0; i < sections.length; i++) {
        if (sections[i].tabs.some(function (t) { return t.id === tabId; })) return { section: sections[i].id, tab: tabId };
      }
      return null;
    };
    return find(pageId) || (Object.prototype.hasOwnProperty.call(UNDER, pageId) ? find(UNDER[pageId]) : null);
  }

  var api = { SECTIONS: SECTIONS, LEGACY_GROUP: LEGACY_GROUP, ADVANCED: ADVANCED, build: build, sectionOf: sectionOf };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisNavMap = api;
})(typeof window !== "undefined" ? window : null);
