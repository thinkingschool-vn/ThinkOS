// The phone menu, now the "More" sheet (the slide-in drawer of 0.216.0 is gone, design of 2027-01-01).
//
//     node tests/js/test_ngan_keo_dien_thoai.js
//
// The iPhone failures of the drawer still apply to the sheet that took its place:
//   1. No backdrop-filter and no transform on it: Safari has stopped painting such a box (0.216.0, 0.393.0).
//   2. The dim area follows the sheet's own state (body.more-open), never a `hidden` attribute of its own.
//   3. Nothing inside it may shrink (2026-11-06), and the page is never left slid.
// Opening, closing, the ghost second click and rotation are run in tests/js/test_phone_bar.js.
var fs = require("fs");
var path = require("path");
var ROOT = path.resolve(__dirname, "..", "..");
var CSS = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
var SHELL = fs.readFileSync(path.join(ROOT, "dashboard", "app-shell.css"), "utf8").replace(/\r\n/g, "\n");
var SRC = fs.readFileSync(path.join(ROOT, "dashboard", "mobile-chat.js"), "utf8");

var fails = [];
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails.push(name); }

var m = CSS.match(/@media \(max-width: 860px\) \{[\s\S]*?\n  \.rail \{([^}]*)\}/);
var rail = m ? m[1] : "";
check("found the sheet's rule for phones", !!rail);
check("no blur on the sheet (the -webkit- one too)", /\bbackdrop-filter: none;/.test(rail) && /-webkit-backdrop-filter: none;/.test(rail));
check("the sheet has a solid background", /background: var\(--bg\);/.test(rail));
check("the sheet neither slides nor transforms", !/transform|transition|will-change/.test(rail));
check("shut, it is not drawn at all", /display: none;/.test(rail) && /body\.more-open \.rail \{ display: flex; \}/.test(CSS));
check("the sheet scrolls itself, the list inside does not",
  /overflow-y: auto;/.test(rail) && /\.rail-nav \{ flex-direction: column; overflow: visible;/.test(CSS));
// 2026-11-06 (owner, iPhone 13 Safari, screenshot): the "System" group spilled over the language picker. The desktop rule
// gives the nav list `min-height: 0`, so inside the drawer (which scrolls itself) a long menu was squeezed below its
// content. Nothing in the drawer may shrink.
check("sheet: no child of it shrinks (language picker, System block, version row)",
  /\.rail > \* \{ flex-shrink: 0; \}/.test(CSS));
// Same day, same iPhone (app added to the home screen from Chrome): opened, it looked frozen, taps did nothing. On a
// slid page iOS hit-tests fixed layers away from where it draws them, so the page is slid back whenever nobody types.
check("page is slid back to the top on scroll, touch, pageshow and return from background",
  /function pageToTop\(\)/.test(SRC)
  && /addEventListener\("scroll", pageToTop/.test(SRC)
  && /addEventListener\("touchstart", pageToTop, \{ capture: true, passive: true \}\)/.test(SRC)
  && /addEventListener\("pageshow"/.test(SRC)
  && /visibilitychange[\s\S]{0,80}pageToTop/.test(SRC));
check("slide-back leaves the page alone while the keyboard is up",
  /function pageToTop\(\) \{\s*if \(!mq\.matches \|\| dangGo\(\)\) return;/.test(SRC));
check("the dim area is hidden by default", /\n\.phone-bar, \.more-backdrop \{ display: none; \}/.test(SHELL));
check("and shows only while the sheet is open", /body\.more-open \.more-backdrop \{ display: block; \}/.test(CSS));

if (fails.length) { console.log("\nFAIL " + fails.length + ": " + fails.join(", ")); process.exit(1); }
console.log("\nOK - test_ngan_keo_dien_thoai: all pass");
