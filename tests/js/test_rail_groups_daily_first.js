/* The menu (left rail): seven sections in a fixed order, the daily ones first, Settings always in sight.

       node tests/js/test_rail_groups_daily_first.js

   2026-12-13 and 14 pinned five groups that fold, one open at a time. The 2027-01-01 design replaces them: seven
   sections that do not fold (docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md, section 3). What the old
   test protected is kept in its new shape: the daily pages come first, no page sits in two places, the five group ids
   stay the contract of voice commands and plugins, the last choice is remembered, and the foot never scrolls away. */
const fs = require("fs");
const path = require("path");
const N = require("../../dashboard/nav-map.js");

const R = (f) => fs.readFileSync(path.join(__dirname, "..", "..", f), "utf8").replace(/\r\n/g, "\n");
const CON = R("dashboard/console.js"), HTML = R("dashboard/index.html"), CSS = R("dashboard/app-shell.css"), SHELL = R("dashboard/app-shell.js");

const fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}

// ---- the sections, in order -----------------------------------------------------------------------------------
check("the daily sections come first and Settings last", N.SECTIONS.map(s => s.id).join() === "today,chat,work,customers,team,knowledge,settings");
const all = N.SECTIONS.flatMap(s => s.tabs).concat(N.ADVANCED);
check("no page sits in two places", new Set(all).size === all.length);
check("console.js keeps no second list of groups", !/RAIL_GROUPS|RAIL_TOP|RAIL_AN\b/.test(CON));

// ---- the same ids for voice commands, plugins and the server ----------------------------------------------------
const want = "viec,bo_nao,nang_luc,ket_noi,he_thong";
const flat = (s) => s.replace(/["'\s]/g, "");
check("nav-map.js understands the five groups", Object.keys(N.LEGACY_GROUP).join() === want);
check("... and each leads to a section", Object.values(N.LEGACY_GROUP).every(id => N.SECTIONS.some(s => s.id === id)));
check("ui-actions.js lists the same groups in the same order", flat((R("dashboard/ui-actions.js").match(/var GROUPS = \[([^\]]*)\]/) || [])[1] || "") === want);
check("server/ui_targets.py lists the same groups in the same order", flat((R("server/ui_targets.py").match(/^GROUPS = \(([^)]*)\)/m) || [])[1] || "") === want);

// ---- nothing folds: what is remembered is the tab used last (run for real in test_app_shell.js) -----------------
check("the folding state is gone", !/javis_rail_open/.test(CON + SHELL + HTML) && !/toggleGroup|isOpen\(/.test(CON + HTML));
check("the last tab of each section is remembered", /"javis_section_tab\."/.test(SHELL));

// ---- Settings stays on screen when the menu is longer than the window --------------------------------------------
const nav = HTML.slice(HTML.indexOf('<div class="rail-nav">'), HTML.indexOf("</nav>", HTML.indexOf('<div class="rail-nav">')));
check("Settings is drawn on its own at the foot, the rest above it", /s\.id !== 'settings'[\s\S]*<div class="rail-end">[\s\S]*s\.id === 'settings'/.test(nav));
const end = (CSS.match(/\.rail-end \{([^}]*)\}/) || [])[1] || "";
check("the foot sticks to the bottom of the list", /position: sticky/.test(end) && /bottom:/.test(end) && /margin-top: auto/.test(end));
check("... with a solid background, so the list does not show through", /background: var\(--bg\)/.test(end));

if (fails.length) { console.log("\nFAILED: " + fails.length); process.exit(1); }
console.log("\nALL PASS");
