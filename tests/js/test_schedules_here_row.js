// The row of the Recurring view that says whether scheduled jobs run on this machine: what it says and what its button
// does, also while another server has the same brains. Run: node tests/js/test_schedules_here_row.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "tasks.js"), "utf8");

let fails = 0;
function check(name, cond, got) { console.log((cond ? "ok   " : "FAIL ") + name + (cond ? "" : " -> " + got)); if (!cond) fails++; }

const from = src.indexOf("function hereRow()");
const row = src.slice(from, src.indexOf("\n  }", from) + 4);
function draw(S) {
  const box = { S: S, esc: (x) => String(x).replace(/</g, "&lt;"), ic: (name) => "[" + name + "]", tw: (key) => key };
  vm.createContext(box);
  return vm.runInContext(row + "\nhereRow();", box);
}

const on = draw({ runsHere: true, hereWhy: "" });
check("on: says so, can be switched off", on.includes("nv.here.on") && on.includes('data-v="0"') && on.includes("nv.here.stop"), on);
const off = draw({ runsHere: false, hereWhy: "" });
check("off: says so, can be switched on", off.includes("nv.here.off") && off.includes('data-v="1"') && off.includes("nv.here.start"), off);
const waits = draw({ runsHere: false, hereWhy: "another <server>" });
check("waiting: the reason of the server and nothing else", waits.includes("another &lt;server>") && !waits.includes("nv.here.on")
  && !waits.includes("nv.here.off") && waits.includes("[pause]"), waits);
check("waiting: can be switched off", waits.includes('data-v="0"') && waits.includes("nv.here.stop"), waits);
check("switched on but waiting: the message does not say that it runs", src.includes('"1" ? S.hereWhy || tw("nv.here.start_ok")'));

process.exit(fails ? 1 : 0);
