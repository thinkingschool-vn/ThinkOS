/* Old navigation targets must select the right Settings tab, including while already
   on Settings. Moving between tabs must preserve the static controls and their handlers. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
// 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
// "settings"); what this test pins about them is read from both files together.
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/console.js"), "utf8") + "\n" +
  fs.readFileSync(path.join(__dirname, "../../dashboard/console-settings.js"), "utf8");
// 2027-01-01: the menu is the sections of nav-map.js; the old targets have no tab of their own and light General.
const NAV = require("../../dashboard/nav-map.js");
const menu = NAV.build({ member: false, canOpen: () => true, plugins: [], locked: [], order: null });
const tabs = menu.flatMap(s => s.tabs.map(x => x.id));
for (const id of ["pet", "usage", "logs"]) {
  assert.ok(!tabs.includes(id), id + " must not reappear in the menu");
  assert.deepEqual(NAV.sectionOf(id, menu), { section: "settings", tab: "settings" });
}
assert.ok(!tabs.includes("chatbots"));
function fn(name) {
  const start = src.search(new RegExp("  (?:async )?function " + name + "\\("));
  assert.ok(start >= 0, "missing " + name);
  return src.slice(start, src.indexOf("\n  }", start) + 4);
}
const nav = { active: "home", settingsTab: "general" };
const rendered = [];
const ctx = {
  Alpine: { store: () => nav }, TRANG_GOP: { runtime: "usage" },
  rememberPage() {},   // tests/js/test_start_page.js
  window: {}, document: { body: { classList: { toggle() {} } } },
  _pageLeave: null, renderPage: id => rendered.push([id, nav.settingsTab]),
  refreshModelUi() {}, parkQuickSet() {}, recomputeGraph() {}, _tabHoiThoaiCho: "",
  // The owner: every page is open (member dashboard, 2026-12-17; members in tests/js/test_member_dashboard.js).
  pageOpen: () => true, OWNER_ONLY_PAGE: "owner-only",
};
vm.createContext(ctx);
vm.runInContext(fn("navigateTo"), ctx);
for (const [target, tab] of [["usage", "usage"], ["pet", "pet"], ["logs", "updates"], ["runtime", "usage"]]) {
  ctx.navigateTo(target);
  assert.equal(nav.active, "settings", target + " must highlight Settings in the sidebar");
  assert.equal(nav.settingsTab, tab);
  assert.deepEqual(rendered.at(-1), ["settings", tab]);
}
ctx.navigateTo("settings", true, "voice");
assert.equal(nav.settingsTab, "voice");
const count = rendered.length;
ctx.navigateTo("settings", true, "voice");
assert.equal(rendered.length, count, "clicking the current tab must not reset its form");
ctx.navigateTo("settings");
assert.equal(nav.settingsTab, "general", "sidebar Settings opens General");
ctx.navigateTo("settings", true, "invalid");
assert.equal(nav.settingsTab, "general", "unknown tab falls back to General");
for (const target of ["share", "account"]) {
  ctx.navigateTo(target);
  assert.equal(nav.active, target, target + " stays a separate page");
}

// Clone-and-replace of cviewBody must first return borrowed controls to their holder.
// Otherwise a same-page tab switch detaches #quickSet and future visits cannot find it.
const holder = { appendChild(node) { node.parentNode = this; } };
let oldBody;
const controls = { parentNode: null, value: "unchanged", onchange: () => "still wired" };
const parent = { replaceChild(fresh) {
  assert.equal(controls.parentNode, holder, "controls were detached before being parked");
  oldBody = fresh;
} };
oldBody = { cloneNode: () => ({ parentNode: parent, removeAttribute() {} }), parentNode: parent };
controls.parentNode = oldBody;
const renderCtx = {
  body: () => oldBody, _renderGen: 0, STUDIO_PAGES: [],
  // 0.417.0: renderPage first looks up the page's lazy code group (nap-cham.js). 2026-12-13: the Settings page is drawn
  // by console-settings.js, which renderPage reaches through window.JavisConsoleSettings.
  hasWords: () => true,   // tests/js/test_page_waits_for_words.js
  NHOM_TRANG: {}, MEMBER_VIEWS: {}, window: { JavisConsoleSettings: { renderSettingsPage() {} } },
  document: { getElementById: id => id === "quickSet" ? controls : id === "quickSetHolder" ? holder : null },
  renderSettingsPage() {}, renderSettings() {},
  pageOpen: () => true, OWNER_ONLY_PAGE: "owner-only",
};
vm.createContext(renderCtx);
vm.runInContext(fn("parkQuickSet") + "\n" + fn("renderPage"), renderCtx);
(async () => {
  await renderCtx.renderPage("settings");
  assert.equal(controls.value, "unchanged");
  assert.equal(controls.onchange(), "still wired");
  // 0.65.19: the voice card no longer has its own OpenAI key field (the key lives on the Models
  // page) nor a Save button; every field saves on change (test_voice_settings_simple.js).
  assert.ok(!src.includes('getElementById("vpOaKey")') && !src.includes('getElementById("vpSave")'),
    "voice card must not keep a second OpenAI key field");
  console.log("OK - settings aliases, same-page tab navigation, and preserved controls");
})().catch(e => { console.error(e); process.exitCode = 1; });
