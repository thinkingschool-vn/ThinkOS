/* "See all" on Today opens the Tasks page on its finished list, on a computer and on a phone, and the list the person used
   last stays remembered (dashboard/today.js seeAllDone, dashboard/tasks.js mount).

       node tests/js/test_tasks_open_on_list.js */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
const TODAY = read("today.js"), TASKS = read("tasks.js");
let failed = 0;
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok ? "" : "  -> " + JSON.stringify(more))); if (!ok) failed++; };
const cut = (src, from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); if (a < 0 || b < 0) throw new Error("no longer there: " + from); return src.slice(a, b); };

const data = { "javis.nv.view.ai": "week" }, went = [];
const box = { localStorage: { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = v; }, removeItem: (k) => { delete data[k]; } }, go: (id) => went.push(id), Date };
vm.createContext(box);
vm.runInContext(cut(TODAY, "  function seeAllDone() {", "  // A new chat with exactly") + `
  var S = null, LS = "javis.nv.", isoOf = () => "", lsGet = (k, d) => { const v = localStorage.getItem(LS + k); return v === null ? d : v; };
  ` + cut(TASKS, "  async function mount(el) {", '    el.classList.add("nv-root");') + "}", box);
const open = () => { box.S = null; vm.runInContext("S = null; mount({})", box); return vm.runInContext("({ view: S.view, tab: S.tab, phone: S.phone })", box); };

box.seeAllDone();
check("it goes to the Tasks page", went.join() === "tasks");
let p = open();
check("a computer opens on the finished list", p.view === "done" && p.tab === "ai", p);
check("so does a phone", p.phone.screen === "list" && p.phone.list === "done", p);
p = open();
check("once only: next time the list used last is back", p.view === "week" && p.phone.screen === "home" && data["javis.nv.view.ai"] === "week", [p, data]);
data["javis.nv.view"] = "rep"; p = open();
check("the old Scheduled link still opens the recurring list", p.view === "rep" && p.phone.list === "rep", p);
data["javis.nv.view"] = "nonsense"; p = open();
check("any other word is ignored", p.view === "week" && p.phone.screen === "home" && !("javis.nv.view" in data), p);
process.exit(failed ? 1 : 0);
