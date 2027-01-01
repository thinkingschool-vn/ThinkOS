/* Two phone fixes that came out of comparing the app with the redesign sample (2026-12-13).

       node tests/js/test_phone_tab_name_and_banner_room.js

   1. Chatbot page: the page title is hidden on a phone and the four tabs were bare icons, so nothing on screen said
      which tab one is on. The tab in use now shows its name; the other three stay icons.
   2. Header: the red "no model connected" banner kept its whole sentence and squeezed what stood beside it. In the phone's
      header (2027-01-02, app-shell.css) it is always its icon, so the brain's name keeps the room.

   Source contracts on the style sheets; a browser check measured them. */
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const IC = read("dashboard/inbox-compact.css");
const CSS = read("dashboard/console.css"), SHELL = read("dashboard/app-shell.css");
const CV = read("dashboard/conversations.js");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// ---- 1. the tab in use shows its name ----
const a = IC.indexOf("@media (max-width: 640px) {\n  .ht-page .ht-tabs { display: grid;");
const phone = a < 0 ? "" : IC.slice(a, IC.indexOf("\n}\n", a));
check("the phone block of the Chatbot page is found", phone.length > 0);
// 2027-01-01: the page has no title of its own; the header above names the section, not the tab.
check("the page draws no title on a phone (why the tab must say where one is)", !/ht-title/.test(IC + CSS + CV));
check("the other tabs keep their name for screen readers only", /\.ht-page \.ht-tab-t \{ position: absolute; width: 1px; height: 1px;/.test(phone));
check("the tab in use shows its name",
  /\.ht-page \.ht-tab\.on \.ht-tab-t \{[^}]*position: static;[^}]*width: auto;[^}]*height: auto;[^}]*clip: auto;/.test(phone));
check("it comes after the rule that hides the names, so it wins",
  phone.indexOf(".ht-page .ht-tab.on .ht-tab-t") > phone.indexOf(".ht-page .ht-tab-t { position: absolute"));
check("only the tab in use spends the width, the other three share the rest equally",
  /\.ht-page \.ht-tabs \{ display: flex; \}/.test(phone) && /\.ht-page \.ht-tab \{ flex: 1 1 0; min-width: 0; \}/.test(phone)
  && /\.ht-page \.ht-tab\.on \{ flex: 0 0 auto;/.test(phone));
check("its unread badge sits after the name instead of floating over it", /\.ht-page \.ht-tab\.on \.ht-badge \{ position: static;/.test(phone));
check("the tab markup still marks the tab in use and carries the name", /class="ht-tab' \+ \(t === _tab \? " on" : ""\)/.test(CV) && /<span class="ht-tab-t">/.test(CV));

// ---- 2. the banner leaves room for the brain's name ----
const top = SHELL.slice(SHELL.indexOf("/* ---- phone: header"));
const rule = (top.match(/\.phone-top :is\(\.goto-phone, \.user-pic, \.engine-banner:not\(\[hidden\]\)\) \{[^}]*\}/) || [""])[0];
check("on a phone the banner is one 44px button like the two beside it", /flex: none;/.test(rule) && /width: 44px; height: 44px;/.test(rule), rule);
check("its sentence stays for screen readers only", /\.phone-top \.engine-banner span \{ position: absolute; width: 1px; height: 1px;/.test(top));
check("the icon keeps a real size", /\.engine-banner svg \{ width: 18px; height: 18px; flex: none; \}/.test(SHELL));
check("on a computer the sentence shows, and wraps inside the menu", !/\.engine-banner \{[^}]*white-space: nowrap/.test(SHELL));
check("hidden stays hidden although it is drawn as a flex box", /\.engine-banner\[hidden\] \{ display: none; \}/.test(SHELL));

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_phone_tab_name_and_banner_room: all pass");
