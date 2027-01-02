// The decisions of a "Needs you" card (dashboard/ask-actions.js), shared by an assistant's Jobs tab and later pages:
// one request per decision, the same routes and fields as the Tasks page, and one javis:agent-jobs-changed per
// accepted decision.
//
//     python tests/run.py --js ask_actions -v
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  " + JSON.stringify(extra).slice(0, 500)));
  if (!cond) fails++;
}
const T = (k, v) => String(vi[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));

let events = 0;
global.window = { dispatchEvent(e) { if (e.type === "javis:agent-jobs-changed") events++; return true; } };

const A = require(path.join(ROOT, "dashboard", "ask-actions.js"));
const AJ = require(path.join(ROOT, "dashboard", "agent-jobs.js"));
AJ.setStrings(vi);

const job = (kind, extra) => ({ id: "kanban:7", ask: Object.assign({ task_id: "7", kind }, extra || {}) });
function rig(over) {
  const r = { calls: [], done: [], draws: 0, needText: 0, asked: [],
    ui: { busy: {}, askErr: {}, askDraft: {}, askBox: {}, askPick: {} } };
  r.reply = () => Promise.resolve({ ok: true, j: {} });
  r.a = A.create(Object.assign({ brain: () => "b", ui: r.ui, draw() { r.draws++; },
    done(j, what, res) { r.done.push({ id: j.id, what, res }); },
    needText() { r.needText++; },
    post: (u, f) => { r.calls.push([u, f]); return r.reply(); },
    confirm: (t) => { r.asked.push(t); return true; } }, over || {}));
  return r;
}

(async function () {
  // ───────────── one request per decision ─────────────
  let r = rig(), release;
  const gate = new Promise((res) => { release = res; });
  r.reply = () => gate;
  const first = r.a.run(job("review"), "approve"), second = r.a.run(job("review"), "approve");
  check("double click sends once", r.calls.length === 1, r.calls);
  check("the card is busy while the request is in flight", r.ui.busy["kanban:7"] === true && r.draws === 1);
  check("the second run resolves false", (await second) === false);
  check("approve route", r.calls[0][0] === "/kanban/task/move" && r.calls[0][1].id === "7" && r.calls[0][1].status === "done"
    && r.calls[0][1].brain === "b", r.calls[0]);
  check("nothing is announced before the server answers", events === 0 && r.done.length === 0);
  release({ ok: true, j: { status: "done" } });
  check("an accepted decision resolves true", (await first) === true);
  check("announced exactly once", events === 1, events);
  check("done is called once with the job, the decision and the answer", r.done.length === 1 && r.done[0].id === "kanban:7"
    && r.done[0].what === "approve" && r.done[0].res.j.status === "done" && !r.ui.busy["kanban:7"], r.done);

  // ───────────── a refusal or a lost connection keeps the card as it was ─────────────
  events = 0;
  r = rig();
  r.ui.askDraft["kanban:7"] = "giữ tôi"; r.ui.askBox["kanban:7"] = "change"; r.ui.askPick["kanban:7"] = [0];
  r.reply = () => Promise.resolve({ ok: false, j: { error: "x" } });
  check("a refusal resolves false", (await r.a.run(job("review"), "send")) === false);
  check("failure keeps the draft", r.ui.askDraft["kanban:7"] === "giữ tôi" && r.ui.askBox["kanban:7"] === "change"
    && r.ui.askPick["kanban:7"].length === 1 && r.ui.askErr["kanban:7"] === T("ajobs.action_err", { e: "x" })
    && !r.ui.busy["kanban:7"], r.ui);
  r.reply = () => Promise.reject(new Error("offline"));
  check("a lost connection resolves false", (await r.a.run(job("review"), "send")) === false);
  check("...says so, keeps the draft and frees the card", r.ui.askErr["kanban:7"] === T("ajobs.net_err")
    && r.ui.askDraft["kanban:7"] === "giữ tôi" && !r.ui.busy["kanban:7"]);
  check("a failure is never announced and never done", events === 0 && r.done.length === 0);

  // ───────────── the guards ─────────────
  r = rig();
  check("empty answer is not sent", (await r.a.run(job("question", { via: "answer" }), "send")) === false
    && r.calls.length === 0 && r.ui.askErr["kanban:7"] === T("ajobs.ask.need_text") && r.needText === 1);
  r = rig({ confirm: () => false });
  check("grant asks first", (await r.a.run(job("permission"), "grant")) === false && r.calls.length === 0 && !r.ui.busy["kanban:7"]);
  r = rig();
  await r.a.run(job("permission"), "grant");
  check("grant asks with the confirm text, then calls its route", r.asked[0] === T("kanban.confirm_grant")
    && r.calls[0][0] === "/kanban/task/grant", r.calls);
  r = rig();
  check("no task id, or send with no box open: nothing happens",
    (await r.a.run({ id: "kanban:7", ask: { kind: "review" } }, "approve")) === false
    && (await r.a.run(job("review"), "send")) === false && r.calls.length === 0 && !r.ui.busy["kanban:7"]);

  // ───────────── two surfaces on the same job (an assistant's Jobs tab and Today) ─────────────
  events = 0;
  const tab = rig(), today = rig(), elsewhere = rig({ brain: () => "other" });
  let answer;
  tab.reply = () => new Promise((res) => { answer = res; });
  const sent = tab.a.run(job("review"), "approve"), again = today.a.run(job("review"), "approve");
  check("the second surface sends nothing while the first one is sending", tab.calls.length === 1 && today.calls.length === 0, today.calls);
  check("and its card is held too", today.ui.busy["kanban:7"] === true && today.draws === 1);
  await elsewhere.a.run(job("review"), "approve");
  check("the same id in another brain is another job", elsewhere.calls.length === 1);
  await today.a.run({ id: "kanban:8", ask: { task_id: "8", kind: "review" } }, "approve");
  check("another job of the brain is free", today.calls.length === 1 && today.calls[0][1].id === "8");
  answer({ ok: true, j: {} });
  check("only the sender is told", (await sent) === true && (await again) === false && tab.done.length === 1 && today.done.length === 1
    && today.done[0].id === "kanban:8");
  check("both cards are free again, and the job can be decided again", !tab.ui.busy["kanban:7"] && !today.ui.busy["kanban:7"]
    && (await today.a.run(job("review"), "approve")) === true);
  const cut = rig(), after = rig();
  cut.reply = () => Promise.reject(new Error("offline"));
  await cut.a.run(job("review"), "approve");
  check("a lost connection frees it for the other surface", (await after.a.run(job("review"), "approve")) === true);

  // ───────────── every decision, its route and fields ─────────────
  const cases = [
    ["question", { via: "answer" }, "send", "answer", "/kanban/task/answer", { id: "7", answer: "chữ", brain: "b", wait: "" }],
    ["question", { via: "followup" }, "send", "answer", "/kanban/task/followup", { id: "7", text: "chữ", brain: "b" }],
    ["review", {}, "send", "change", "/kanban/task/followup", { id: "7", text: "chữ", brain: "b" }],
    ["check", {}, "send", "fix", "/kanban/task/acceptance", { id: "7", decision: "fix", note: "chữ", brain: "b" }],
    ["check", {}, "redo", "fix", "/kanban/task/acceptance", { id: "7", decision: "fix", note: "", brain: "b" }],
    ["check", {}, "accept", "accept", "/kanban/task/acceptance", { id: "7", decision: "accept", brain: "b" }],
    ["stuck", {}, "retry", "retry", "/kanban/task/retry", { id: "7", brain: "b" }],
  ];
  for (const [kind, extra, asked, what, url, fields] of cases) {
    r = rig();
    r.ui.askDraft["kanban:7"] = "  chữ  ";
    r.ui.askBox["kanban:7"] = kind === "check" ? "fix" : "change";
    await r.a.run(job(kind, extra), asked);
    check(asked + " on a " + kind + " card: " + url, r.calls.length === 1 && r.calls[0][0] === url
      && JSON.stringify(r.calls[0][1]) === JSON.stringify(fields) && r.done[0].what === what
      && !r.ui.askDraft["kanban:7"] && !r.ui.askBox["kanban:7"], r.calls);
  }

  // ───────────── the page loads it ─────────────
  const html = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  const group = lazy.congviec.map((u) => u.split("?")[0]);
  check("ask-actions.js loads before agent-jobs.js", group.indexOf("/static/ask-actions.js") >= 0
    && group.indexOf("/static/ask-actions.js") < group.indexOf("/static/agent-jobs.js"), group);

  console.log(fails ? `\nĐỎ ${fails} mục` : "\nXANH");
  process.exit(fails ? 1 : 0);
})();
