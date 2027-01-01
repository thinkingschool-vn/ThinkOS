/* Nothing is lent to the menu on a phone and left behind on a computer.

       node tests/js/test_dai_he_thong_mo_coi.js

   Until 2027-01-02 mobile-chat.js built a "System" group in the menu on a narrow screen and lent it three things from
   the top bar; coming back to a wide one left the group's label standing over an empty space. The group is gone: the
   sound and the theme are rows of the user menu at every width, and the brain picker moves between two places that are
   both in index.html (app-shell.js placeTop). tests/js/test_shell_relocated.js runs that move both ways. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const MOBILE = read("mobile-chat.js"), SHELL = read("app-shell.js"), HTML = read("index.html");
const CSS = read("style.css") + read("console.css") + read("app-shell.css");

const fails = [];
const check = (name, cond) => { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); };

check("no System group is built in the menu", !/rail-sys|sysHost|placeSystem/.test(MOBILE + SHELL + CSS));
check("mobile-chat.js moves nothing between the menu and a header", !/insertBefore|navbar-brain|notificationTrigger/.test(MOBILE));
const place = (SHELL.match(/function placeTop\(\)[\s\S]*?\n  \}/) || [""])[0];
check("the brain picker's two places are both drawn by index.html, so no box is made for it", place.length > 50
  && !/createElement/.test(place) && HTML.includes('id="phoneTop"') && HTML.includes('class="rail-top"'));
check("it is moved only when it is not there yet", /el\.parentNode !== to/.test(place));
check("a width that changes moves it again", /phone\.addEventListener\("change", placeTop\)/.test(SHELL));

if (fails.length) { console.log("\nFAIL " + fails.length + ": " + fails.join("; ")); process.exit(1); }
console.log("\nOK - test_dai_he_thong_mo_coi: all pass");
