/* Brain backup on the signed-in GitHub account (backup-link.js, owner 20/11/2026).

       node tests/js/test_backup_link.js

Once GitHub is connected, the sync box on the Self-learning page links a repo in one tap instead of asking for a URL
and a hand-made token. This pins the four states of the box, the repo name shown, and the wiring around it.
*/
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const html = read("dashboard/index.html");
const js = read("dashboard/backup-link.js");
const ghJs = read("dashboard/github-connect.js");
const consoleJs = read("dashboard/console.js");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));
const bl = require(path.join(ROOT, "dashboard/backup-link.js"));
const fails = [];
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); }

// ---- the four states ----
check("no GitHub, no repo: connect", bl.phase({}, { connected: false }) === "connect");
check("GitHub connected, no repo: pick", bl.phase({ repo_url: "" }, { connected: true }) === "pick");
check("repo synced through GitHub: linked", bl.phase({ repo_url: "https://github.com/a/b", token_source: "github" }, { connected: true }) === "linked");
check("repo with a pasted token: linked even without GitHub",
  bl.phase({ repo_url: "https://github.com/a/b", token_source: "token" }, { connected: false }) === "linked");
check("repo but no token from anywhere: lost", bl.phase({ repo_url: "https://github.com/a/b", token_source: "" }, { connected: false }) === "lost");
// 22/11/2026: no GitHub answer is "could not check", not "connect" (tests/js/test_github_status_unknown.js).
check("missing answers do not throw, and say the check failed", bl.phase(null, null) === "unknown");

// ---- repo name ----
check("GitHub URL shows owner/repo", bl.repoName("https://github.com/acme/javis-brain-backup") === "acme/javis-brain-backup");
check(".git and a trailing slash are dropped", bl.repoName("https://github.com/acme/x.git/") === "acme/x");
check("ssh URL shows owner/repo", bl.repoName("git@github.com:acme/x.git") === "acme/x");
check("other hosts show the last part", bl.repoName("https://git.example.com/team/brain") === "brain");
check("GitHub repos link to their page", bl.repoWeb("https://github.com/acme/x.git") === "https://github.com/acme/x");
check("other hosts get no link", bl.repoWeb("https://git.example.com/team/brain") === "");

// ---- wiring ----
// 2026-12-13: backup-link.js left the start-up code. Only the Self-learning page draws it, so it loads with the lazy
// group "learn" and that page waits for the group (the place of the tag used to be pinned here).
check("backup-link.js loads with the Self-learning page, not when the app opens",
  /"learn": \[\s*"\/static\/backup-link\.js\?v=\d+"\s*\]/.test(html) && !/<script src="\/static\/backup-link\.js/.test(html)
  && /learn: \["learn"\]/.test(consoleJs));
check("the Connect button opens the same dialog as the Apps page", /JavisGithubRepos\.connect\(\)/.test(js) && /connect: connect/.test(ghJs));
check("a sign-in anywhere tells the backup box", (ghJs.match(/announceConnected\(\)/g) || []).length >= 3 && /javis:github-connected/.test(consoleJs));
check("console.js mounts the box", /JavisBackupLink\.mount\(/.test(consoleJs) && /id="bkLink"/.test(consoleJs));
check("a fresh link syncs right away", /onLinked:[^\n]*bkSyncNow/.test(consoleJs));
check("the pasted-token form stays, hidden by default", /id="bkManual" hidden/.test(consoleJs) && /id="bkToken"/.test(consoleJs));
check("switches save at once, no separate Save", /bkAutoBtn\.onclick = async[^\n]*bkSaveCfg\(\)/.test(consoleJs) && /bkAnhBtn\.onclick = async[^\n]*bkSaveCfg\(\)/.test(consoleJs));
check("only the routes of the server are called",
  ["/backup/github/repos", "/backup/github/link", "/backup/github/create", "/backup/github/unlink"].every(u => js.includes(u)));

// ---- files that are not in the backup (2027-01-02) ----
// The line is built here and not in console.js, which every page loads.
const box = { window: { t: (k, v) => k + (v ? " " + v.so : ""), ic: (n) => "<i>" + n + "</i>" }, document: {} };
new Function("window", "document", "module", js)(box.window, box.document, undefined);
const line = box.window.JavisBackupLink.notCopied;
check("a sync that copied everything says nothing more", line({ ok: true }) === "" && line({ not_copied: 0 }) === "");
check("files that could not be read are counted and named, and their names are escaped",
  /<i>triangle-alert<\/i> cs\.bk_not_copied 2: Main\/a&lt;b&gt;\.md, c\.md<\/div>$/.test(line({ not_copied: 2, not_copied_sample: ["Main/a<b>.md", "c.md"] })));
check("more than three end in dots", /a, b, c\.\.\.<\/div>$/.test(line({ not_copied: 9, not_copied_sample: ["a", "b", "c", "d"] })));
check("the result of a sync on the page carries that line", /bk_sync_done[^\n]*JavisBackupLink\?\.notCopied\(r\)/.test(consoleJs));
check("the line exists in vi and en", vi["cs.bk_not_copied"] && en["cs.bk_not_copied"]);

// ---- a sync that waits before it deletes very many files (2027-01-02, server/sync_brake.py) ----
function page() {
  const made = [], sent = [], asked = [];
  const element = () => {
    const buttons = [{}, {}], msg = {};
    return { set innerHTML(v) { this.html = v; }, get innerHTML() { return this.html; }, querySelectorAll: () => buttons, querySelector: () => msg,
      setAttribute() {}, appendChild(x) { made.push(x); }, buttons, msg };
  };
  const host = element();
  host.querySelector = () => null;
  const win = { t: (k, v) => k + JSON.stringify(v || {}), ic: () => "", confirm: (q) => { asked.push(q); return win.yes; }, alert: (q) => asked.push(q), yes: true };
  const reply = { ok: true, waiting: [] };
  class Form { constructor() { this.d = {}; } append(k, v) { this.d[k] = v; } }
  new Function("window", "document", "module", "fetch", "FormData", js)(win, { createElement: element }, undefined,
    async (url, opt) => { sent.push([url, opt.body.d]); return { json: async () => reply }; }, Form);
  return { made, sent, asked, host, win, reply, link: win.JavisBackupLink };
}
const question = { brain: "Shop", label: "My <shop>", id: "abc", here: 40, there: 0, total: 40, sample: ["Shop/a<b>.md", "Shop/c.md"] };
const linked = { repo_url: "https://github.com/a/b", token_source: "github" };
(async () => {
  const p = page();
  let changed = 0;
  const draw = (waiting) => { p.made.length = 0; p.link.mount(p.host, { ...linked, waiting }, { connected: true }, { onChange: () => changed++ }); return p.made; };
  check("nothing waits: no block", draw([]).length === 0 && draw(undefined).length === 0);
  const [box] = draw([question]);
  check("the block names the brain, the numbers and some files, escaped", /bl\.wait_here/.test(box.html) && /My &lt;shop&gt;/.test(box.html)
    && /40/.test(box.html) && /a&lt;b&gt;\.md/.test(box.html) && !/<shop>|a<b>/.test(box.html));
  check("files lost here are taken back, files deleted on GitHub are kept", /bl\.wait_back/.test(box.html)
    && /bl\.wait_there/.test(draw([{ ...question, here: 0, there: 40 }])[0].html) && /bl\.wait_keep/.test(p.made[0].html));
  await box.buttons[0].onclick();
  check("taking back needs no second question", p.asked.length === 0 && changed === 1
    && JSON.stringify(p.sent.pop()) === JSON.stringify(["/backup/deletions", { brain: "Shop", id: "abc", delete: "0" }]));
  const both = draw([{ ...question, here: 1, there: 30 }])[0];
  p.win.yes = false;
  await both.buttons[1].onclick();
  check("losses on both sides are both named, also in the second question", /wait_both.*&quot;n&quot;:1.*&quot;m&quot;:30/.test(both.html)
    && /wait_q_both.*"n":1.*"m":30/.test(p.asked.pop()) && p.sent.length === 0);
  p.win.yes = false;
  await box.buttons[1].onclick();
  check("no to the second question sends nothing", p.asked.length === 1 && p.sent.length === 0);
  p.win.yes = true;
  p.reply.waiting = [{ ...question, id: "new" }];
  await box.buttons[1].onclick();
  check("a deletion is confirmed for the files shown, and a changed list is said", p.sent.pop()[1].delete === "1"
    && /wait_changed/.test(p.asked.pop()));
  draw([]);
  p.link.notCopied({ ok: true, waiting: [question] });
  check("a sync that has just ended with a question shows it at once", p.made.length === 1);

// ---- words ----
const keys = (js.match(/tw\("(bl\.[a-z_]+)"/g) || []).map(m => m.slice(4, -1));
keys.push("bl.info_fast");
check("every bl.* key used exists in vi and en", keys.length > 10 && keys.every(k => vi[k] && en[k]));
check("no em dash or en dash in the new words", keys.every(k => !/[—–]/.test(vi[k] + en[k])) && !/[—–]/.test(js));
check("short lines on the box stay under 100 characters", keys.filter(k => k !== "bl.info_fast" && k !== "bl.unlink_q")
  .every(k => vi[k].length <= 100 && en[k].length <= 100));

if (fails.length) { console.log(`\n${fails.length} FAILED`); process.exit(1); }
console.log("\nall ok");
})();
