/* One line names the section, and no page names itself again.

       node tests/js/test_no_page_heading.js

   2026-12-14: the shared heading of every page (icon, name, one-line description) was removed, because the menu already
   named each page. 2027-01-01: the menu names seven sections instead of every page, so exactly one line with the
   section's name stands above the page, with the tabs under it (app-shell.js). The body of a page still draws no title:
   neither its own name nor the name of the tab that is open. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra !== undefined ? "  [" + String(extra).slice(0, 300) + "]" : ""));
  if (!ok) fails++;
}

const html = read("dashboard/index.html");
const view = html.slice(html.indexOf('<section class="cview"'), html.indexOf("</section>", html.indexOf('<section class="cview"')));
check("above the page's body there is the section header and nothing else",
  /<section class="cview"[^>]*>\s*<!--[\s\S]*?-->\s*<header class="sec-head" id="sectionHead"><\/header>\s*<div class="cview-body" id="cviewBody"><\/div>\s*$/.test(view), view);
const shell = read("dashboard/app-shell.js");
check("the header draws one heading, the section's name", (shell.match(/<h1/g) || []).length === 1 && /<h1>' \+ esc\(s\.label\) \+ "<\/h1>/.test(shell));
// The pages that carried a title inside their own layout lost it when they moved under the section header.
const titled = { "tasks.js": /nv-title"/, "conversations.js": /ht-title/, "member-inbox.js": /ht-title/, "console.js": /pl-title/, "workspace.js": /ws-seg|data-loai/ };
Object.keys(titled).forEach((f) => check("no title or second copy of the tabs in " + f, !titled[f].test(read("dashboard/" + f))));
check("no heading element is left in the page", !/cview-(head|title|sub)/.test(html));

const dash = path.join(ROOT, "dashboard");
const styled = fs.readdirSync(dash).filter((f) => /\.(css|js)$/.test(f))
  .filter((f) => /\.cview-(head|title|sub)\s*[{,]/.test(read("dashboard/" + f)) || /cview-head\s*\{/.test(read("dashboard/" + f)));
check("no stylesheet or script styles or hides a heading that is not there", styled.length === 0, styled);

const js = read("dashboard/console.js");
const meta = js.slice(js.indexOf("const VIEW_META = "), js.indexOf("const STUDIO_PAGES"));
check("the page table no longer reads a description for the heading", !/get sub\(\)/.test(meta) && /get label\(\)/.test(meta), meta.slice(0, 200));

const css = read("dashboard/console.css");
check("a page still starts with breathing room above its content",
  /\.cview-body \{ flex: 1; overflow-y: auto; padding: 24px 26px; \}/.test(css) && /\.cview-body \{ padding: 16px 14px; \}/.test(css));

// The one-line descriptions stay in the dictionaries: the mascot's menu shows them under each entry.
const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
const pet = read("dashboard/pet-menu.js");
const used = Array.from(new Set(pet.match(/"page\.[a-z_]+\.sub"/g) || [])).map((k) => k.slice(1, -1));
check("the mascot's menu keeps its one-line descriptions", used.length >= 3 && used.every((k) => vi[k] && en[k]), used.filter((k) => !vi[k] || !en[k]));

console.log(fails ? "\nFAIL - " + fails + " check(s)" : "\nOK - test_no_page_heading: all pass");
process.exit(fails ? 1 : 0);
