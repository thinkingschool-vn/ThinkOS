/* New notices and appointments about to start (status-line.js).

       node tests/js/test_status_line.js

   They ran on a line in the old top bar until 2027-01-02; now they are toasts (design of 2027-01-01, section 4). The
   rules for WHICH notices show did not change. What this pins:
     - which inbox items show (rule 1: unread and not filtered; rule 2: not the chat on screen; each judged once);
     - three or more at once become one toast (rule 3);
     - appointments not started yet, soonest first, minutes rounded up;
     - the wiring: loaded lazily, a reminder from "Mine" opens its task on the Tasks page;
     - the words exist in both languages, with no long dash.
   tests/js/test_shell_relocated.js runs the toasts themselves: shown, waiting, opened, seen, told once. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

const SL = require(path.join(ROOT, "dashboard/status-line.js"));

// ---- which notices slide down ----
const seen = new Set();
const items = [
  { id: "a", read: false, session_id: "s1", title: "Reel RV-46 posted" },
  { id: "b", read: true, title: "Already read" },
  { id: "c", read: false, filtered: true, title: "Kept quiet by Javis Core" },
  { id: "d", read: false, session_id: "open", title: "Result of the chat on screen" },
  { id: "e", read: false, hidden: true, title: "An answer shown by the chat's own dot" },
  { id: "f", read: false, source: "mytask", dedup: "appt:m_1:2026-11-29", title: "15 minutes: K9 call" },
];
const got = SL.pickNew(items, seen, "open").map((x) => x.id);
check("only unread, unfiltered notices of other chats slide down", JSON.stringify(got) === '["a","f"]', got);
check("every item is judged once", SL.pickNew(items, seen, "").length === 0 && seen.size === items.length);
check("no chat on screen: a chat's result slides down too",
  SL.pickNew([{ id: "g", read: false, session_id: "open" }], new Set(), "").length === 1);

// ---- rule 3: gather ----
let q = [{ id: 1 }, { id: 2 }];
let p = SL.plan(q);
check("one or two waiting: shown one at a time", p.kind === "one" && p.items[0].id === 1 && q.length === 1);
q = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }, { id: 5 }];
p = SL.plan(q);
check("three or more waiting: one line for all of them", p.kind === "group" && p.items.length === 5 && q.length === 0);
check("nothing waiting: nothing to show", SL.plan([]) === null);
check("the group starts at three", SL.GROUP_AT === 3);

// ---- countdown ----
const NOW = 1_800_000_000_000;
check("minutes left round up", SL.minutesLeft(NOW / 1000 + 61, NOW) === 2 && SL.minutesLeft(NOW / 1000 + 720, NOW) === 12);
check("never below zero", SL.minutesLeft(NOW / 1000 - 30, NOW) === 0);
const appts = [{ id: "x", start_ts: NOW / 1000 - 10 }, { id: "late", start_ts: NOW / 1000 + 900 }, { id: "soon", start_ts: NOW / 1000 + 300 }];
check("appointments not started yet, soonest first", SL.upcoming(appts, NOW).map((a) => a.id).join() === "soon,late");
check("none left: nothing to tell", SL.upcoming([{ start_ts: NOW / 1000 - 1 }], NOW).length === 0 && SL.upcoming(null, NOW).length === 0);

// ---- wiring ----
const html = read("dashboard/index.html");
check("no status line is left in the page", !/statusLine|statusNotice|statusAppt|bgStrip/.test(html));
const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
check("status-line.js loads lazily, not at start-up",
  (lazy.statusline || []).some((u) => /\/static\/status-line\.js/.test(u)) && !/<script src="\/static\/status-line\.js/.test(html));
const sl = read("dashboard/status-line.js");
const noti = read("dashboard/notifications.js");
const css = read("dashboard/style.css");
check("a group opens the bell", /if \(p\.kind === "group"\) \{ if \(box\.open\) box\.open\(\); \}/.test(sl));
check("what comes while the bell is open is seen there", /if \(bellOpen\(\)\) \{ markSeen\(fresh\); return; \}/.test(sl));

// ---- the latest news is not lost before it is seen (30/11/2026) ----
const unread = [
  { id: "old", read: false, ts: 100, title: "Older" },
  { id: "new", read: false, ts: 300, title: "Newest unread" },
  { id: "rd", read: true, ts: 400, title: "Newest but read" },
  { id: "flt", read: false, filtered: true, ts: 500, title: "Quieted" },
  { id: "chat", read: false, ts: 600, session_id: "open", title: "Chat on screen" },
];
check("opening the app shows the newest unread notice", (SL.latestUnread(unread, 0, "open") || {}).id === "new");
check("not one the owner has already seen", SL.latestUnread(unread, 300, "open") === null
  && (SL.latestUnread(unread, 99, "open") || {}).id === "new");
check("no chat on screen: the chat's own result counts", (SL.latestUnread(unread, 0, "") || {}).id === "chat");
check("the owner is here only with the tab on screen and its window in front",
  /function away\(\) \{\s*if \(document\.hidden\) return true;[\s\S]*?document\.hasFocus\(\)/.test(sl));
check("the open bell counts as seen", /function sync\(\) \{ if \(bellOpen\(\)\) markSeen\(inboxItems\(\)\); \}/.test(sl));
check("the bell tells it when something was read", /window\.JavisStatusLine\.sync\(\);/.test(noti));
// The bell's filter menu was cut off when the list was short (owner, 30/11/2026): it scrolls, and the panel grows.
const bp = read("dashboard/bell-panel.js");
check("the filter menu scrolls inside the panel, which takes its full height while it is open",
  /\.noti-menu \{[^}]*overflow-y: auto;/.test(css) && /\.notification-panel\.menu-open \{ min-height:/.test(css)
  && /classList\.toggle\("menu-open", !menu\.hidden\)/.test(bp) && /menu\.style\.maxHeight = Math\.floor\(room\)/.test(bp));
check("the filter menu is as wide as the panel", /\.noti-menu \{[^}]*left: 14px; right: 14px;/.test(css));
check("the server is asked for appointments once a minute", /fetch\("\/my-tasks\/next"/.test(sl) && /APPT_POLL_MS = 60000/.test(sl));

check("the inbox tells it what it loaded", /new CustomEvent\("javis:inbox", \{ detail: \{ items: state\.thu \} \}\)/.test(noti));
const ref = (noti.match(/var m = (\/\^\(\?:appt\|task\|habit\):[^;]+\/)\.exec/) || [])[1];
const re = ref ? new Function("return " + ref)() : null;
check("a reminder from Mine names its task (#task=m:<id>)", !!re && re.exec("appt:m_12ab:2026-11-29")[1] === "m_12ab"
  && re.exec("habit:m_x:2026-11-29")[1] === "m_x" && re.exec("agenda:2026-11-29") === null, ref);
check("a reminder from Mine opens the Tasks page, not Javis Core",
  /var my = myTaskRef\(item\);\s*if \(my\) \{/.test(noti) && noti.indexOf("var my = myTaskRef(item);") < noti.indexOf('hoiCore("inbox", item.id)'));
check("it opens the task once the lazy Tasks page has its data", /nv\.ready\(\) && typeof nv\.openItem === "function"/.test(noti));

check("the bell is a row with its name in words", /id="notificationTrigger"[\s\S]{0,400}data-i18n="noti\.label"/.test(html));

// ---- words ----
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));
const keys = ["sl.more", "sl.left_min", "sl.left_now", "sl.open"];
check("every word in both languages", keys.every((k) => vi[k] && en[k]), keys.filter((k) => !vi[k] || !en[k]));
check("counted words have a Vietnamese .one, so a single item never falls back to English",
  ["sl.more", "um.unread"].every((k) => vi[k + ".one"] && en[k + ".one"]));
check("no long dash in the new words", keys.every((k) => !/[–—]/.test(vi[k] + en[k])));

console.log("");
if (fails.length) { console.log("FAIL - test_status_line: " + fails.length); process.exit(1); }
console.log("OK - test_status_line: all pass");
