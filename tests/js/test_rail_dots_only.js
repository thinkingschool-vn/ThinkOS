/* The rail marks unread things with a red dot and nothing else (owner, 2026-12-14).
   For one day (0.721.0) the Tasks entry carried a number: jobs waiting for the owner. The owner found it noise: the dot on
   Chat, Partners and Team is enough, and Tasks needs no signal at all. This pins that the number is gone from every
   layer, so it does not come back by accident.
   2027-01-02: the design of 2027-01-01 (section 5) gives ONE entry a number, Today: how many things wait for the owner.
   Tasks and every other entry still carry the dot at most (tests/js/test_attention_badge.js). */
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
let fails = 0;
const check = (name, ok, detail) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || !detail ? "" : "  " + detail)); if (!ok) fails++; };

const html = read("dashboard/index.html"), css = read("dashboard/console.css"), con = read("dashboard/console.js");
const rail = read("dashboard/rail-unread.js"), tasks = read("dashboard/tasks.js");

const at = html.indexOf('<button class="rail-item"'), item = html.slice(at, html.indexOf("</button>", at));
// 2027-01-01: an entry is a section; its dot stands for every tab in it. A locked item is a tab now, so its lock is there.
check("a menu entry is an icon, a label, the number of Today and the dot", at > 0 && /class="rail-ico"/.test(item) && /class="rail-lbl"/.test(item)
  && /class="rail-dot" x-show="\$store\.nav\.sectionUnread\(s\)"/.test(item) && (item.match(/<span /g) || []).length === 4
  && /waitsAt\(s\) \{ return s\.id === "today" &&/.test(con), item);
check("no number next to an entry, in markup or styles", !/rail-count/.test(html) && !/rail-count/.test(css));
check("the menu's state holds the dots only", /unread: \{\},\r?\n\s+tabUnread\(id\)/.test(con)
  && !/countText|countLabel|counts: \{\}/.test(con));
const code = rail.slice(rail.indexOf("(function () {"));
check("the rail script marks Chat, Partners and Team, and never Tasks",
  /chat: has\("chat"\)/.test(code) && /workspace: has\("workspace"\)/.test(code) && /teams: has\("teams"\)/.test(code)
  && !/tasks/.test(code) && !/st\.counts/.test(code));
check("the Tasks page no longer pokes the rail after an answer", !/JavisRailUnread/.test(tasks));
const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
check("the count's wording is gone, the dot's stays", !("nav.count.tasks" in vi) && !("nav.count.tasks" in en) && !!vi["nav.unread"] && !!en["nav.unread"]);
check("the server no longer counts for it", !/kanban\/waiting/.test(read("server/tasks.py")) && !/count_waiting_owner/.test(read("server/task_store.py"))
  && !/count_waiting_owner/.test(read("server/main.py")));

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nALL PASS");
