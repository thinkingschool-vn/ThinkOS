/* The map from the dashboard's pages to the seven-section menu (dashboard/nav-map.js).

       node tests/js/test_nav_map.js */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const L = require("../../dashboard/rail-layout.js");
const N = require("../../dashboard/nav-map.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}

const RAIL_IDS = JSON.parse("[" + read("console.js").match(/const RAIL_ITEMS = \[([\s\S]*?)\]\.map/)[1].replace(/,\s*$/, "") + "]");
const o = { member: false, canOpen: () => true, plugins: [], locked: [], order: null, hasToday: true };
const ids = (list) => list.map(x => x.id);
const tabs = (id, list) => (list.find(s => s.id === id) || { tabs: [] }).tabs;
const owner = N.build(o);

check("seven sections", ids(owner).join() === "today,chat,work,customers,team,knowledge,settings", ids(owner));
check("no today before it exists", !N.build({ ...o, hasToday: false }).some(s => s.id === "today"));
const WANT = {
  today: "today", chat: "chat", work: "tasks", customers: "conversations",
  team: "workspace,teams,workspace:workflow,skills,plugins",
  knowledge: "files,home,learn,share",
  settings: "settings,models,mcp,channels,packs,account,advanced",
};
for (const s in WANT) check("tabs of " + s, ids(tabs(s, owner)).join() === WANT[s], ids(tabs(s, owner)));
check("SECTIONS lists the same tabs", N.SECTIONS.every(s => s.tabs.join() === WANT[s.id]) && N.SECTIONS.length === 7);

check("the rail's pages were read", RAIL_IDS.length > 20 && RAIL_IDS.includes("pet"), RAIL_IDS);
for (const id of RAIL_IDS) check("reachable: " + id, N.sectionOf(id, owner) !== null);
check("advanced pages are the five", N.ADVANCED.join() === "webhooks,logins,terminal,browser,resources");
for (const id of N.ADVANCED) check("advanced page lights its tab: " + id,
  N.sectionOf(id, owner).section === "settings" && N.sectionOf(id, owner).tab === "advanced");
check("hidden pages", ["usage", "pet", "logs"].every(id => N.sectionOf(id, owner).tab === "settings")
  && N.sectionOf("chatbots", owner).section === "customers" && N.sectionOf("chatbots", owner).tab === "conversations"
  && N.sectionOf("coding", owner).section === "chat");
check("workspace is the partners tab, workflows their own",
  N.sectionOf("workspace", owner).tab === "workspace" && N.sectionOf("workspace:workflow", owner).tab === "workspace:workflow");
check("an unknown page belongs nowhere", N.sectionOf("nope", owner) === null && N.sectionOf("constructor", owner) === null);
check("the old groups map to sections", JSON.stringify(N.LEGACY_GROUP) ===
  JSON.stringify({ viec: "work", bo_nao: "knowledge", nang_luc: "team", ket_noi: "settings", he_thong: "settings" }));

const mem = N.build({ ...o, member: true, canOpen: id => ["chat", "account"].includes(id) });
check("member: chat and settings only", ids(mem).join() === "chat,settings" && mem[1].tabs.length === 1, mem);
check("member: a hidden page whose tab is gone belongs nowhere", N.sectionOf("usage", mem) === null && N.sectionOf("terminal", mem) === null);
L.setMemberExtra(["workspace", "tasks"]);
const mem2 = N.build({ ...o, member: true, canOpen: L.memberPage });
check("member with partners and tasks", ids(mem2).join() === "chat,work,team,settings"
  && ids(tabs("team", mem2)).join() === "workspace,workspace:workflow", mem2);
L.setMemberExtra([]);

const plugin = (group, slug = "x", more = {}) => L.pluginItems([Object.assign(
  { id: "ext:" + slug, path: "/ext/" + slug + "/", label: "Members", label_key: "plugin." + slug + ".m", icon: "users", group }, more)]);
const viec = N.build({ ...o, plugins: plugin("viec") });
check("plugin in viec is its own section after customers", ids(viec).indexOf("ext:x") === ids(viec).indexOf("customers") + 1, ids(viec));
const own = viec.find(s => s.id === "ext:x");
check("its section keeps the plugin's icon, words and one tab", own.icon === "users" && own.label === "Members"
  && own.labelKey === "plugin.x.m" && ids(own.tabs).join() === "ext:x" && own.tabs[0].label === "Members", own);
check("it lights its own section", N.sectionOf("ext:x", viec).section === "ext:x");
const noCustomers = N.build({ ...o, plugins: plugin("viec"), canOpen: id => id !== "conversations" });
check("without customers it still sits before team", ids(noCustomers).join() === "today,chat,work,ext:x,team,knowledge,settings", ids(noCustomers));
for (const [group, section] of [["bo_nao", "knowledge"], ["nang_luc", "team"], ["ket_noi", "settings"], ["he_thong", "settings"]]) {
  const got = tabs(section, N.build({ ...o, plugins: plugin(group) }));
  check("plugin in " + group + " is the last " + section + " tab", got.at(-1).id === "ext:x", ids(got));
}

const locked = L.lockedItems([{ id: "lock:staff", group: "he_thong", after: "account" }], []);
const withStaff = N.build({ ...o, locked });
const staff = tabs("settings", withStaff)[1];
check("locked staff sits after general", staff.id === "lock:staff" && staff.locked === true && staff.labelKey === "lock.staff.label",
  ids(tabs("settings", withStaff)));
const unlocked = N.build({ ...o, plugins: plugin("he_thong", "x", { unlocks: "staff", after: "account" }) });
check("the plugin that unlocks it takes the same spot", tabs("settings", unlocked)[1].id === "ext:x", ids(tabs("settings", unlocked)));
check("a member never gets a locked tab", !N.build({ ...o, member: true, locked }).some(s => s.tabs.some(x => x.locked)));

const ordered = N.build({ ...o, order: ["share", "files"] });
check("saved order applies inside a section", ids(tabs("knowledge", ordered)).join() === "share,files,home,learn", ids(tabs("knowledge", ordered)));
check("the seven sections keep their places", ids(ordered).join() === ids(owner).join());
const two = plugin("viec", "a").concat(plugin("viec", "b"));
const moved = ids(N.build({ ...o, plugins: two, order: ["ext:b", "ext:a"] }));
check("saved order applies to the plugin sections", moved.join() === "today,chat,work,customers,ext:b,ext:a,team,knowledge,settings", moved);
check("build leaves its inputs alone", N.SECTIONS.find(s => s.id === "settings").tabs.join() === WANT.settings);

// Every label is a word both dictionaries have, every icon one the dashboard ships.
const words = ["vi", "en"].map(l => JSON.parse(read("i18n/" + l + ".json")));
const keys = [].concat(...owner.map(s => [s.labelKey].concat(s.tabs.map(x => x.labelKey))), staff.labelKey);
const missing = keys.filter(k => !k || words.some(w => !w[k]));
check("every label key is in vi and en", !missing.length, missing);
const shipped = [].concat(...Object.values(JSON.parse(read("icons.manifest.json")).groups).filter(Array.isArray));
check("every section icon is shipped", owner.every(s => shipped.includes(s.icon)), owner.map(s => s.icon));
const html = read("index.html");
check("index.html loads nav-map.js after rail-layout.js and before console.js",
  html.indexOf("/static/nav-map.js?v=") > html.indexOf("/static/rail-layout.js?v=")
  && html.indexOf("/static/nav-map.js?v=") < html.indexOf("/static/console.js?v="));

console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
process.exit(failed ? 1 : 0);
