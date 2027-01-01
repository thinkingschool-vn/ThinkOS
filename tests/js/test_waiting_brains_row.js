// The rows of the Tasks page for brains whose work waits for the owner. Run: node tests/js/test_waiting_brains_row.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const dash = path.join(__dirname, "..", "..", "dashboard");
const src = fs.readFileSync(path.join(dash, "tasks.js"), "utf8");

let fails = 0;
function check(name, cond, got) { console.log((cond ? "ok   " : "FAIL ") + name + (cond ? "" : " -> " + got)); if (!cond) fails++; }

const from = src.indexOf("function waitRows()");
const fn = src.slice(from, src.indexOf("\n  }", from) + 4);
function draw(waiting, lang) {
  const words = JSON.parse(fs.readFileSync(path.join(dash, "i18n", lang + ".json"), "utf8"));
  const box = { S: { waiting: waiting }, ic: () => "", esc: (x) => String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;"),
    tw: (key, v) => Object.keys(v || {}).reduce((text, k) => text.replace("{" + k + "}", v[k]), words[key]) };
  vm.createContext(box);
  return vm.runInContext(fn + "\nwaitRows();", box);
}

check("no waiting brain: nothing", draw(undefined, "vi") === "" && draw([], "vi") === "");
const two = [{ label: "Shop <b>", path: '/b/"Shop', count: 4 }, { label: "Cũ", path: "/b/old", count: 1 }];
for (const lang of ["vi", "en"]) {
  const html = draw(two, lang);
  check(lang + ": a row and a button for each", (html.match(/data-act="allow"/g) || []).length === 2, html);
  check(lang + ": the name, the number, and no markup of a name", html.includes("Shop &lt;b>") && html.includes("4") && !html.includes("<b>"), html);
  check(lang + ": the button carries the folder", html.includes('data-v="/b/&quot;Shop"'), html);
}
check("the button asks the server for that brain", src.includes('case "allow": return act(postForm("/brains/allow-background", { brain: el.dataset.v })'));
check("every list of the page has the rows", /overBtn\(\) : ""\) \+ "<\/div>" \+ waitRows\(\);/.test(src));
process.exit(fails ? 1 : 0);
