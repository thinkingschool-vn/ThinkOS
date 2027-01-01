// Tasks page: the Add button. Until 2027-01-01 a round + floated over the list, and on a phone it covered the last row's
// switch. It is now the main button of the section header (app-shell.js), so nothing floats over the list any more.
//
//     node tests/js/test_nut_them_viec_dien_thoai.js
"use strict";
const fs = require("fs");
const path = require("path");
const css = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "tasks.css"), "utf8");
let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}
const js = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "tasks.js"), "utf8");
const shell = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "app-shell.css"), "utf8");
const phone = (/@media \(max-width: 860px\) \{([\s\S]*?)\n\}/.exec(shell) || [])[1] || "";
check("no button floats over the list", !/nv-fab/.test(css) && !/nv-fab/.test(js));
check("the header's main button opens the new task form",
  /shell\.setAction\("tasks", function \(\) \{ return shell\.mainButton\("plus", tw\("nv\.f\.add_any"\)\); \}, function \(\) \{ if \(S\) openForm\(null\); \}\)/.test(js));
check("phone: a square of 44px that keeps its name for screen readers", /\.sec-act \.uk-btn-pri \{ width: 44px;/.test(phone)
  && /aria-label="' \+ esc\(label\)/.test(fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "app-shell.js"), "utf8")));
check("phone: the last row still clears the iPhone home bar", /\.nv-pbody \{ padding-bottom: calc\(\d+px \+ env\(safe-area-inset-bottom/.test(css));
process.exit(fails ? 1 : 0);
