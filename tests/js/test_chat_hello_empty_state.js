/* The greeting of a new, empty chat on the Chat page: the logo, two lines and the composer right under them, on a plain
   page (Thinking School brand: no scenery, no gradient).

       node tests/js/test_chat_hello_empty_state.js

   The whole thing is CSS, and nothing of it runs or loads at start-up. What this pins:

     - #chatHello is built with the Chat page only, ahead of the chat nodes, and is hidden unless its rule matches;
     - every rule that changes the layout sits behind ":has(> #chatArea:empty)", so the first message puts the chat back
       exactly as it was, and a browser without :has() never sees half of it;
     - it stays off while a file is edited beside the chat; with the phone keyboard up it takes only the room left;
     - no picture but the logo, on this screen and on the other empty screens;
     - no new script file or lazy group: one line of markup in the Chat page, the words from both dictionaries. */
const fs = require("fs");
const path = require("path");
const DASH = path.join(__dirname, "..", "..", "dashboard");
const read = (f) => fs.readFileSync(path.join(DASH, f), "utf8");
const HTML = read("index.html"), CSS = read("console.css"), JS = read("console.js"), BASE = read("style.css");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// ---- 1. The element ----
// It is built with the Chat page, inside the slot and ahead of the borrowed chat nodes, so no other page carries it.
const built = (JS.match(/'<div class="chatpage-slot" id="chatPageSlot">(<div class="chat-hello" id="chatHello">[\s\S]*?<\/div>)<\/div>' \+/) || [])[1] || "";
check("the Chat page builds #chatHello inside its slot", built.length > 0);
check("its two lines come from the dictionary, and follow a language change", /data-i18n="chat\.hello_title">' \+ esc\(window\.t\("chat\.hello_title"\)\)/.test(built)
  && /data-i18n="chat\.hello_sub">' \+ esc\(window\.t\("chat\.hello_sub"\)\)/.test(built), built.slice(0, 200));
check("the picture is the app's logo", /<img src="\/static\/logo\.svg" alt="">/.test(built));
check("index.html does not carry it, so no other page does", !/chat-?hello/i.test(HTML));
["vi", "en"].forEach((lang) => {
  const d = JSON.parse(read("i18n/" + lang + ".json"));
  check(lang + ".json has both lines", !!d["chat.hello_title"] && !!d["chat.hello_sub"]);
});
check("the borrowed chat nodes are the same five as before", /const CHAT_NODE_IDS = \["callBar", "chatArea", "goalBar", "modelBar", "hudVoice"\];/.test(JS));

// ---- 2. The rules ----
const start = CSS.indexOf("/* ===== Empty chat greeting");
check("console.css has the greeting block", start > 0);
const part = start > 0 ? CSS.slice(start) : "";
const noComments = part.replace(/\/\*[\s\S]*?\*\//g, "");
const rules = [];
noComments.replace(/([^{}]+)\{([^{}]*)\}/g, (m, sel, body) => { rules.push({ sel: sel.replace(/@media[^{]*\{/, "").trim(), body: body.trim() }); return m; });
const hidden = rules.find((r) => r.sel === ".chat-hello");
check("hidden by default, everywhere", !!hidden && /^display: none;$/.test(hidden.body), hidden && hidden.body);
const GATE = ":has(> #chatArea:empty)", GATE_MAIN = ":has(> .chatpage-slot > #chatArea:empty)";
// A rule that moves or shows something: anything that is not just the look of the greeting's own parts.
const layout = rules.filter((r) => /\.chatpage-(main|slot)/.test(r.sel));
check("there are layout rules to judge", layout.length >= 6, layout.length);
const loose = layout.filter((r) => r.sel.indexOf(GATE) < 0 && r.sel.indexOf(GATE_MAIN) < 0);
check("every layout rule waits for an empty #chatArea", loose.length === 0, loose.map((r) => r.sel).join(" || "));
const noEdit = layout.filter((r) => r.sel.indexOf(".chatpage-main:not(.edit-on)") < 0);
check("and stays off while a file is edited beside the chat", noEdit.length === 0, noEdit.map((r) => r.sel).join(" || "));
const shows = rules.find((r) => /> \.chat-hello$/.test(r.sel) && /display: flex/.test(r.body));
check("the greeting shows only through that gate", !!shows && shows.sel.indexOf(GATE) > 0, shows && shows.sel);
const hides = rules.find((r) => /> #chatArea$/.test(r.sel) && /display: none/.test(r.body));
check("the empty message list steps aside so the composer rises", !!hides && hides.sel.indexOf(GATE) > 0);
const kbRules = rules.filter((r) => /^body\.kb-open /.test(r.sel));
check("the phone keyboard never hides the greeting", kbRules.length >= 3 && !kbRules.some((r) => /display: none/.test(r.body)));
const kbSize = (re) => (kbRules.find((r) => re.test(r.sel)) || { body: "" }).body;
check("with the keyboard up, the space under the composer and the logo are sized from the room left",
  /padding-bottom: clamp\(0px, calc\(var\(--vv-h, 100vh\) - \d+px\), \d+px\)/.test(kbSize(/:has\(> #chatArea:empty\)$/))
  && /height: clamp\(0px, calc\(\(var\(--vv-h, 100vh\) - \d+px\) \* \d+\), \d+px\)/.test(kbSize(/\.chat-hello img$/)));
// The numbers, worked out: on a small phone nothing is taken from typing, on a tall one the logo shows.
const num = (s, re) => { const m = s.match(re); return m ? m.slice(1).map(Number) : []; };
const [padFrom, padMax] = num(kbSize(/:has\(> #chatArea:empty\)$/), /- (\d+)px\), (\d+)px\)/);
const [starFrom] = num(kbSize(/\.chat-hello img$/), /- (\d+)px\)/);
const strip = (h) => Math.max(0, Math.min(padMax, h - padFrom));
check("a small phone (330px left above the keyboard) gives the logo no room at all", strip(330) === 0 && 330 < starFrom);
check("a tall phone (520px left) shows the logo", strip(520) >= 80 && 520 > starFrom);
check("the logo comes in only where the space under the composer is already full", starFrom >= padFrom + padMax);
check("a short window without the keyboard takes the logo away",
  /@media \(max-height: 560px\) \{[\s\S]*body:not\(\.kb-open\) \.chat-hello img \{ display: none; \}/.test(part));

// ---- 3. A plain page ----
check("no scenery, no gradient and no drawn layer on any empty screen",
  !/--scene-|chat-scene|chat-stars/.test(CSS + BASE) && !/\.chat-hello::(before|after)/.test(CSS)
  && !/url\(|gradient/.test(rules.filter((r) => /chat-hello|#chatArea:empty|tm-empty-chat|ht-thread-empty/.test(r.sel)).map((r) => r.body).join("\n")));
check("the picture files are gone", ["chat-scene-light.svg", "chat-scene-dark.svg", "chat-stars.svg"].every((f) => !fs.existsSync(path.join(DASH, f))));

// ---- 4. Nothing new at start-up ----
check("no script file and no lazy group was added for it", !/<script[^>]*chat-?hello/i.test(HTML));
check("console.js only builds the element, it draws and decides nothing", (JS.match(/chatHello|chat-hello/g) || []).length === 2);

console.log(fails.length ? "\n" + fails.length + " FAILED: " + fails.join("; ") : "\nall ok");
process.exit(fails.length ? 1 : 0);
