/* E2 (2026-12-17): plugins' items in the side menu (dashboard/rail-layout.js), and the member mode they need.

       node tests/js/test_rail_layout.js

   - pluginItems keeps only items worth drawing: an id "ext:<slug>", a page under that plugin's /ext/<slug>/, one of
     the five groups (else System), at most one per plugin, a short label.
   - nav-map.js puts each item after the app's own tabs of its section; with no plugin the menu is unchanged.
   - account-mode.js reads a signed-in account that is not the owner as a member, everything else as the owner.
   - console.js opens a plugin item's page in a frame inside Javis, not a new tab.
   - the i18n table takes a plugin's words only under "plugin.". */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const L = require("../../dashboard/rail-layout.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

const N = require("../../dashboard/nav-map.js");
const menu = (plugins) => N.build({ member: false, canOpen: () => true, plugins, locked: [], order: null });
const tabs = (sections, id) => sections.find(s => s.id === id).tabs.map(x => x.id);
const item = (o) => Object.assign({ id: "ext:team", path: "/ext/team/", label: "members", icon: "users", group: "he_thong" }, o);

check("no plugin: the menu is the app's own", () => {
  assert.deepEqual(menu([]).map(s => s.id), N.SECTIONS.map(s => s.id).filter(id => id !== "today"));
  assert.deepEqual(menu(L.pluginItems(null)), menu([]));
});
check("a plugin's item goes after the app's pages of its section", () => {
  const got = menu(L.pluginItems([item({ group: "nang_luc" })]));
  assert.deepEqual(tabs(got, "team"), tabs(menu([]), "team").concat("ext:team"));
  assert.deepEqual(tabs(got, "settings"), tabs(menu([]), "settings"));
});
check("an unknown group lands in System", () => {
  const p = L.pluginItems([item({ group: "tien_ich" })]);
  assert.equal(p[0].group, "he_thong");
  assert.equal(tabs(menu(p), "settings").at(-1), "ext:team");
});
check("one item per plugin, ordered by slug", () => {
  const p = L.pluginItems([item({ id: "ext:zeta", path: "/ext/zeta/" }), item(), item({ label: "second" })]);
  assert.deepEqual(p.map(x => x.id), ["ext:team", "ext:zeta"]);
  assert.equal(p[0].label, "members");
});
check("an item opening another plugin's page, or climbing out, is dropped", () => {
  assert.equal(L.pluginItems([item({ path: "/ext/other/" })]).length, 0);
  assert.equal(L.pluginItems([item({ path: "/ext/team/../../brains" })]).length, 0);
  assert.equal(L.pluginItems([item({ path: "https://evil.example/" })]).length, 0);
  assert.equal(L.pluginItems([item({ id: "team" })]).length, 0);
  assert.equal(L.pluginItems([item({ path: "/ext/team/settings" })])[0].path, "/ext/team/settings");
});
check("a missing or long label drops the item; a bad icon becomes the puzzle", () => {
  assert.equal(L.pluginItems([item({ label: "" })]).length, 0);
  assert.equal(L.pluginItems([item({ label: "x".repeat(41) })]).length, 0);
  assert.equal(L.pluginItems([item({ icon: "<svg onload=x>" })])[0].icon, "puzzle");
  assert.equal(L.pluginItems([item({ label_key: "settings.title" })])[0].labelKey, "", "a key outside plugin. is not used");
  assert.equal(L.pluginItems([item({ label_key: "plugin.team.members" })])[0].labelKey, "plugin.team.members");
});
check("member mode: a signed-in account that is not the owner", () => {
  assert.deepEqual(A.modeOf({ authed: true, user: "lan" }), { user: "lan", owner: false, member: true });
  assert.equal(A.modeOf({ authed: true, user: "owner" }).member, false);
  assert.equal(A.modeOf({ authed: false, user: "" }).member, false);
  assert.equal(A.modeOf(null).owner, true, "no answer reads as the owner, as before");
});
check("console.js draws plugin items and opens their page inside Javis", () => {
  const src = read("console.js");
  assert.ok(/fetch\("\/ui\/plugin-menu"/.test(src), "the items come from the server");
  assert.ok(/String\(id\)\.indexOf\("ext:"\) === 0\) return renderPluginPage\(el, id\)/.test(src));
  assert.ok(/<iframe class="plugin-frame" src="' \+ esc\(item\.path\)/.test(src), "a frame inside the page, not a new tab");
  assert.ok(/addEventListener\("javis-theme-change", passTheme\)/.test(src), "the theme follows the dashboard");
  assert.ok(/const item = _railPlugins\.find\(x => x\.id === id\);/.test(src), "the page is found by its item");
});
check("the dictionary takes plugin words only under plugin.", () => {
  const src = read("i18n/index.js");
  assert.ok(src.includes('k.indexOf(PLUGIN_PREFIX) === 0 && typeof words[k] === "string"'));
  assert.ok(src.includes('var PLUGIN_PREFIX = "plugin.";'));
});
check("both files load before console.js and brains-ui.js", () => {
  const html = read("index.html");
  const at = (f) => html.indexOf("/static/" + f + "?v=");
  assert.ok(at("account-mode.js") > 0 && at("account-mode.js") < at("brains-ui.js"));
  assert.ok(at("rail-layout.js") > 0 && at("rail-layout.js") < at("console.js"));
});
process.exit(failed ? 1 : 0);
