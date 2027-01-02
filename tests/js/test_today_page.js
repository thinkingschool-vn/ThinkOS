/* The Today page (dashboard/today.js): what waits for the owner, today's schedule, what runs, what just finished.
   Section 5 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md.

       node tests/js/test_today_page.js

   Runs the real today.js with the real models, card (agent-jobs.js), decisions (ask-actions.js) and shared components, in
   a small document (_dom.js). Only the server, the clock's timers and the other pages are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8").replace(/\r\n/g, "\n");
const VI = JSON.parse(read("dashboard/i18n/vi.json")), EN = JSON.parse(read("dashboard/i18n/en.json"));
const t = (k, v) => String(VI[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 700)));
  if (!cond) failed++;
}
const turn = () => new Promise((r) => setImmediate(r));
async function settle() { for (let i = 0; i < 12; i++) await turn(); }

const NOW = Date.now() / 1000;
const askJob = (id, kind, more) => Object.assign({ id: "kanban:" + id, source: "chat", title: "Việc " + id, bucket: "needs_you", updated_at: NOW - 3600, roles: ["worker"],
  ask: Object.assign({ kind, task_id: id, text: kind === "question" ? "Hai ngày hay bốn buổi?" : "", via: "answer" }, more), open: { kind: "work", task_id: id } });
const item = (job, more) => Object.assign({ key: job.id, source: "kanban", title: job.title, who: { slug: "lan", name: "Lan" }, since: job.updated_at, ask: job.ask || null, open: job.open, job, incident: null }, more);
const asking = (id, kind, more) => item(askJob(id, kind, more));
const flow = { id: "workflow:w1", source: "workflow", title: "Đăng bài", bucket: "needs_you", updated_at: NOW - 60, roles: ["worker"], next: { code: "wf_review" }, result: "Bài nháp", open: { kind: "workflow", slug: "dang-bai", session_id: "s1" } };
const incident = (id, source, ref, message) => ({ key: "incident:" + id, source: "incident", title: "Sự cố " + id, who: { slug: "javis-core", name: "ThinkOS Core" }, since: NOW - 7200, ask: null, open: { kind: "incident", id }, job: null,
  incident: { id, source, ref, message } });
const answer = (items, errors = []) => ({ ok: true, count: items.length, at: NOW, errors, items });
const card = (id, status, more) => Object.assign({ id, title: "Việc " + id, status, created_at: NOW - 9000, updated_at: NOW - 600, metadata: {} }, more);

// One open page. `routes`: url start -> the answer, or a function of (url, body) that gives one (or a promise, or throws).
async function open({ routes = {}, brain = "B", hidden = false, aiDown = false, wait = true, refuse = false } = {}) {
  const doc = makeDocument(), on = {}, calls = [], went = [], timers = [], toasts = [];
  const r = { "/attention": answer([]), "/kanban?": { ok: true, orchestration: "auto", operations: {} }, "/viec/all": { ok: true, brains: [] }, "/reminders": { ok: true, history: [] },
    "/loops/log": { entries: [] }, "/agents": { agents: [{ slug: "lan", name: "Lan" }, { slug: "javis-core", name: "ThinkOS Core" }] }, "/my-tasks?": { ok: true, tasks: [], projects: [] },
    "/my-tasks/calendar": { ok: true, connected: true, events: [] }, "/tasks/bots": { ok: true, bots: [], jobs: {} }, "/sessions": { sessions: [{ id: "s" }] }, "/connect/health": { engines: {} }, "/settings": { locale_fmt: { tz: "Asia/Ho_Chi_Minh" } }, ...routes };
  doc.hidden = hidden;
  const box = { console, Promise, JSON, Object, Array, String, Number, Date, Math, Intl, Set, Map, RegExp, Error, encodeURIComponent, isNaN, parseInt, document: doc, location: { hash: "" },
    setTimeout: (f, ms) => { const x = { f, ms: ms || 0 }; timers.push(x); return x; }, clearTimeout: (x) => { if (x) x.off = true; },
    FormData: class { constructor() { this.f = {}; } append(k, v) { this.f[k] = v; } }, CustomEvent: class { constructor(type, o) { this.type = type; this.detail = o && o.detail; } },
    addEventListener(n, f) { (on[n] = on[n] || []).push(f); }, removeEventListener(n, f) { on[n] = (on[n] || []).filter((x) => x !== f); },
    dispatchEvent(e) { (on[e.type] || []).slice().forEach((f) => f(e)); return true; }, confirm: () => true, innerHeight: 800,
    fetch(url, o) {
      const body = o && o.body ? (o.body.f || JSON.parse(o.body)) : null;
      calls.push({ url, body, method: (o && o.method) || "GET" });
      const k = Object.keys(r).filter((x) => url.startsWith(x)).sort((a, b) => b.length - a.length)[0];
      if (!k) return Promise.reject(new Error("no route " + url));
      return Promise.resolve().then(() => (typeof r[k] === "function" ? r[k](url, body) : r[k])).then((j) => (j && j.http ? { ok: false, status: j.http, json: () => Promise.resolve({}) } : { ok: true, status: 200, json: () => Promise.resolve(JSON.parse(JSON.stringify(j))) }));
    } };
  box.window = box;
  box.t = t; box.ic = (n) => `<svg data-i="${n}"></svg>`;
  box.JavisI18n = { locale: () => "vi-VN", lang: () => "vi" };
  const env = { brain, aiDown, refuse };
  box.currentBrainPath = () => env.brain;
  box.JavisAttention = { held: () => null, set() {} };   // the number in the menu: tests/js/test_attention_badge.js
  box.JavisAiHealth = { down: () => env.aiDown };
  box.JavisNav = { go: (id) => went.push(id) };
  box.JavisShell = { openTab: (id) => went.push("tab:" + id) };
  box.JavisChatApi = { sendNew: (text) => { went.push("new-chat:" + text); return !env.refuse; } };
  box.JavisOpenTask = (id) => went.push("task:" + id);
  box.JavisNapCham = { goi: (group, fn) => Promise.resolve(fn()) };
  box.JavisWorkspace = { openCommand: (k, slug, sid) => went.push([k, slug, sid].join("/")), openRun: (slug, sid) => went.push(["workflow", slug, sid].join("/")) };
  box.JavisTeams = { open: (a, b) => went.push("team/" + a + "/" + b) };
  vm.createContext(box);
  ["ui-kit.js", "task-model.js", "ask-actions.js", "agent-jobs.js", "workflow-approval.js", "today-model.js", "today.js"].forEach((f) => vm.runInContext(read("dashboard/" + f), box, { filename: f }));
  box.JavisUiKit.toast = (text, o) => toasts.push({ text, undo: o && o.undo });
  const el = doc.body.appendChild(doc.createElement("div"));
  const p = { box, doc, el, r, env, calls, went, timers, toasts,
    mount() { box.JavisToday.mount(el); },
    $: (s) => el.querySelector(s), $$: (s) => el.querySelectorAll(s), text: () => el.textContent, head: () => el.querySelector("h1").textContent,
    part: (n) => el.querySelector('[data-part="' + n + '"]'), card: (key) => el.querySelector('[data-key="' + key + '"]'),
    gets: (s) => calls.filter((c) => c.method === "GET" && c.url.startsWith(s)).length, posts: (s) => calls.filter((c) => c.method === "POST" && c.url.startsWith(s)),
    // Timers up to `ms` run now, in order; longer ones are the page's rhythm.
    async run(ms = 0) { for (let n = 0; n < 5; n++) { const upTo = n ? Math.min(ms, 1000) : ms, due = timers.splice(0).filter((x) => !x.off && (x.ms <= upTo || (timers.push(x), false))); due.forEach((x) => x.f()); await settle(); } },
    async emit(type, detail) { box.dispatchEvent({ type, detail }); await p.run(1000); },
    rhythm: () => timers.filter((x) => !x.off && x.ms >= 5000).map((x) => x.ms) };
  p.mount();
  if (wait) await settle();
  return p;
}

(async function () {
  // ───────────── the states of the headline ─────────────
  let hold, p = await open({ routes: { "/attention": () => new Promise((res) => { hold = res; }) } });
  check("while loading: no number, a waiting frame", !/\d/.test(p.head()) && p.head() !== t("today.h_clear") && !!p.part("need").querySelector(".uk-skel"), p.head());
  hold(answer([asking("1", "review"), asking("2", "question")])); await settle();
  check("then the number that waits", p.head() === t("today.h_count", { n: 2 }), p.head());
  p = await open();
  check("nothing waits and every source answered: clear", p.head() === t("today.h_clear") && p.part("need").textContent.includes(t("today.need_none")), p.head());
  p = await open({ routes: { "/attention": { http: 500 } } });
  check("the list failed: no clear, the part says so with a button to try again", p.head() === t("today.h_unknown") && p.part("need").textContent.includes(t("today.failed"))
    && !p.text().includes(t("today.need_none")) && !!p.part("need").querySelector("[data-retry]"), p.part("need").innerHTML);
  p.r["/attention"] = answer([]);
  p.part("need").querySelector("[data-retry]").click(); await p.run();
  check("try again", p.head() === t("today.h_clear"), p.head());
  p = await open({ routes: { "/attention": answer([], [{ source: "loops", error: "x" }, { source: "agent:lan", error: "y" }]) } });
  check("a source behind the list failed: not clear, and it is named in words", p.head() === t("today.h_unknown") && p.part("need").textContent.includes(t("today.src.loops"))
    && p.part("need").textContent.includes("Lan"), p.part("need").textContent);
  p = await open({ routes: { "/attention": answer([asking("1", "review")], [{ source: "moi", error: "x" }]), "/kanban?": () => { throw new Error("offline"); } } });
  check("with some found the number is a lower bound; the other parts still show", p.head() === t("today.h_partial", { n: 1 }) && !!p.card("kanban:1")
    && p.part("running").textContent.includes(t("today.failed")) && p.part("done").textContent.includes(t("today.failed")) && p.part("schedule").textContent.includes(t("today.src.kanban")), p.head());

  // ───────────── the cards ─────────────
  const many = [incident("i1", "reminder", "r1", "Google Calendar token expired"), asking("1", "review"), asking("2", "question"), item(flow, { source: "workflow" }), asking("3", "check", { points: ["Sai giá"] })];
  p = await open({ routes: { "/attention": answer(many) } });
  const solid = () => p.$$(".ws-btn.primary, .uk-btn-pri");
  check("one solid button, on the first card", solid().length === 1 && !!solid()[0].closest('[data-key="incident:i1"]'), solid().map((x) => x.outerHTML));
  const labels = (key) => p.card(key).querySelectorAll(".ws-btn").map((x) => x.textContent);
  check("unsupported kinds open the right place", labels("workflow:w1")[0] === t("today.open_to_decide"), labels("workflow:w1"));
  p.card("workflow:w1").querySelector(".ws-btn").click(); await settle();
  check("... the workflow's own chat", p.went.join() === "workflow/dang-bai/s1", p.went);
  check("who asks is on the card", p.card("kanban:1").textContent.includes("Lan"));
  check("incident has fix and mark handled", labels("incident:i1").join() === [t("today.fix_apps"), t("today.resolve")].join(), labels("incident:i1"));
  p.went.length = 0;
  p.card("incident:i1").querySelector(".ws-btn").click();
  check("fix opens the page where it is put right", p.went.join() === "mcp", p.went);
  p.r["/incidents/resolve"] = { ok: true };
  p.r["/attention"] = answer(many.filter((x) => x.source !== "incident"));
  p.card("incident:i1").querySelectorAll(".ws-btn")[1].click(); p.card("incident:i1").querySelectorAll(".ws-btn")[1].click(); await p.run();
  check("mark handled: one request, then a line", p.posts("/incidents/resolve").length === 1 && p.posts("/incidents/resolve")[0].body.id === "i1"
    && p.card("incident:i1").classList.contains("td-line") && !p.card("incident:i1").querySelector("button"), p.card("incident:i1").outerHTML);

  const goal = { id: "goal:g1", source: "auto", title: "Mục tiêu", bucket: "needs_you", updated_at: NOW - 9000, roles: ["worker"], next: { code: "engine" }, fix: "models", open: { kind: "chat", session_id: "s9" } };
  p = await open({ routes: { "/attention": answer([item(goal, { source: "auto" }), asking("1", "review")]) } });
  check("a goal whose AI is not connected: one solid button, the one that fixes it; Open is a plain one", solid().length === 1 && solid()[0].dataset.go === "models"
    && p.card("goal:g1").querySelectorAll("[data-open]").length === 1 && !p.card("goal:g1").querySelector("[data-open]").classList.contains("primary"), solid().map((x) => x.outerHTML));
  p = await open({ aiDown: true, routes: { "/sessions": { sessions: [] }, "/attention": answer([item(goal, { source: "auto" }), asking("1", "review")]) } });
  check("the steps are shown: theirs is the only solid button of the page", solid().length === 1 && !!solid()[0].closest(".td-step"), solid().map((x) => x.outerHTML));

  // ───────────── a decision on the card ─────────────
  let release;
  p = await open({ routes: { "/attention": answer([asking("1", "review"), asking("2", "review")]), "/kanban/task/move": () => new Promise((res) => { release = res; }) } });
  let told = 0;
  p.box.addEventListener("javis:agent-jobs-changed", () => told++);
  const approve = () => p.card("kanban:1").querySelector(".aj-ask-approve");
  approve().click(); await settle();
  check("the buttons are locked while it is sent", approve().disabled === true);
  p.box.dispatchEvent({ type: "visibilitychange" }); await settle();
  release({ ok: true }); await settle();
  check("a decided card becomes one result line", p.card("kanban:1").classList.contains("td-line") && p.card("kanban:1").textContent.includes(t("ajobs.ask.ok.approve", { title: "Việc 1" })), p.card("kanban:1").outerHTML);
  check("no undo after approve", !p.part("need").innerHTML.includes("data-undo") && !p.toasts.some((x) => x.undo) && !p.part("need").textContent.includes(t("common.undo")));
  check("the number goes down at once, though the last answer still had it", p.head() === t("today.h_count", { n: 1 }), p.head());
  check("the keyboard is on the line, so Tab goes on to the next card", p.doc.activeElement === p.card("kanban:1"), p.doc.activeElement.outerHTML.slice(0, 200));
  check("the other pages are told once", told === 1, told);
  check("the next card has the solid button now", p.$$(".ws-btn.primary").length === 1 && !!p.$$(".ws-btn.primary")[0].closest('[data-key="kanban:2"]'));
  await p.run();
  check("an answer asked for after the decision that still has it: it waits again", !p.card("kanban:1").classList.contains("td-line") && p.head() === t("today.h_count", { n: 2 }), p.head());
  p.r["/attention"] = answer([asking("2", "review")]);
  p.r["/kanban/task/move"] = { ok: false, error: "đã xong" };
  approve().click(); await p.run();
  check("refused because it was handled elsewhere: the card says so instead of vanishing", p.card("kanban:1").classList.contains("td-line")
    && p.card("kanban:1").textContent.includes(t("today.gone", { title: "Việc 1" })), p.part("need").textContent);
  p.card("kanban:2").querySelector(".aj-ask-approve").click(); await p.run();
  check("refused and still waiting: the card stays with the reason", p.card("kanban:2").textContent.includes("đã xong") && !p.card("kanban:2").classList.contains("td-line"));

  // ───────────── a refresh while the person types ─────────────
  p = await open({ routes: { "/attention": answer([asking("2", "question"), asking("3", "check", { points: [{ text: "Sai giá", detail: "ở trang 2" }] })]) } });
  const ta = () => p.card("kanban:2").querySelector("textarea");
  ta().type("đang gõ"); ta().setSelectionRange(4, 4);
  p.r["/attention"] = answer([asking("1", "review"), item(Object.assign(askJob("2", "question"), { updated_at: NOW - 7200 })), asking("3", "check", { points: [{ text: "Sai giá", detail: "ở trang 2" }] })]);
  p.card("kanban:3").querySelector("[data-aj-ask-detail]").click();
  ta().focus(); ta().setSelectionRange(4, 4);
  await p.emit("javis:agent-jobs-changed");
  check("refresh keeps the draft and the caret", ta().value === "đang gõ" && ta().selectionStart === 4 && p.doc.activeElement === ta(), [ta().value, ta().selectionStart, p.doc.activeElement.tagName]);
  check("what was folded open stays open", p.card("kanban:3").textContent.includes("ở trang 2"));
  check("new cards came in around it", !!p.card("kanban:1") && p.head() === t("today.h_count", { n: 3 }));
  p.r["/attention"] = answer([asking("1", "review")]);
  await p.emit("javis:agent-jobs-changed");
  check("answered elsewhere while typing: the words stay, and the card says so", ta().value === "đang gõ" && p.doc.activeElement === ta() && p.card("kanban:2").textContent.includes(t("today.gone_typing"))
    && p.head() === t("today.h_count", { n: 1 }), p.card("kanban:2") && p.card("kanban:2").textContent);
  p.$(".td-ask textarea").type("Việc mới");
  await p.emit("javis:agent-jobs-changed");
  check("the box that gives work is never redrawn", p.$(".td-ask textarea").value === "Việc mới" && p.doc.activeElement === p.$(".td-ask textarea"));
  p.box.JavisToday.unmount(); p.mount(); await settle();
  check("words not sent are there after a visit to another page", p.$(".td-ask textarea").value === "Việc mới" && p.card("kanban:1") !== null, p.$(".td-ask textarea").value);

  // ───────────── switching brain, leaving, two requests on their way ─────────────
  const gates = {};
  p = await open({ wait: false, brain: "A", routes: { "/attention": (u) => new Promise((res) => { (gates[u] = gates[u] || []).push(res); }) } });
  await settle();
  p.env.brain = "B"; p.mount(); await settle();      // console.js redraws the page when the brain changes
  gates["/attention?brain=B"][0](answer([asking("b1", "review")])); await settle();
  gates["/attention?brain=A"][0](answer([item(Object.assign(askJob("a1", "review"), { title: "việc của A" }))])); await settle();
  check("late answer of the old brain is dropped", !!p.card("kanban:b1") && !p.text().includes("việc của A"), p.text());
  await p.emit("javis:agent-jobs-changed"); await p.emit("javis:agent-jobs-changed");
  const [, second, third] = gates["/attention?brain=B"];
  third(answer([asking("new", "review")])); await settle(); second(answer([asking("old", "review")])); await settle();
  check("of two answers on their way the one asked for last wins", !!p.card("kanban:new") && !p.card("kanban:old"));
  let late;
  p = await open({ brain: "A", routes: { "/attention": (u) => answer(u.endsWith("A") ? [asking("1", "review")] : []), "/kanban/task/move": () => new Promise((res, rej) => { late = rej; }) } });
  p.card("kanban:1").querySelector(".aj-ask-approve").click();
  p.env.brain = "B"; p.mount(); await settle();
  late(new Error("offline")); await settle();
  check("a decision that fails after the page moved on is told, and changes nothing here", p.posts("/kanban/task/move")[0].body.brain === "A" && p.toasts.length === 1
    && p.toasts[0].text.includes("Việc 1") && p.head() === t("today.h_clear"), p.toasts);
  const before = p.calls.length;
  p.box.JavisToday.unmount(); await p.emit("javis:agent-jobs-changed"); await p.run(60000);
  check("after leaving it asks nothing more", p.calls.length === before);

  // ───────────── the rhythm ─────────────
  p = await open();
  check("nothing runs: every 30 seconds", p.rhythm().join() === "30000", p.rhythm());
  p = await open({ routes: { "/kanban?": { ok: true, orchestration: "auto", operations: { active: [card("r", "running", { current_run_id: "run1" })] } }, "/kanban/task/show": { ok: true, runs: [{ id: "run1", started_at: NOW - 3600 }] } } });
  check("something runs: every 5 seconds", p.rhythm().join() === "5000", p.rhythm());
  check("since when it runs comes from its run, asked once", p.part("running").textContent.includes(t("today.since", { time: p.box.JavisTodayModel.clock(NOW - 3600).time })), p.part("running").textContent);
  await p.run(5000);
  check("... not at every refresh", p.gets("/kanban/task/show") === 1 && p.gets("/kanban?") === 2, [p.gets("/kanban/task/show"), p.gets("/kanban?")]);
  check("one failed refresh keeps what was there", await (async () => { p.r["/kanban?"] = { http: 500 }; await p.run(5000); return p.part("running").textContent.includes("Việc r") && p.part("running").textContent.includes(t("today.failed")); })());
  p.doc.hidden = true; const quiet = p.calls.length; await p.run(60000); await p.emit("javis:agent-jobs-changed");
  check("a hidden tab asks nothing", p.calls.length === quiet, p.calls.slice(quiet));
  p.doc.hidden = false; p.doc.on.visibilitychange.forEach((f) => f()); await p.run();
  check("and asks at once when it is looked at again", p.calls.length > quiet);

  // ───────────── giving work ─────────────
  p = await open();
  const give = p.$(".td-ask textarea");
  give.type("  Tóm tắt email "); give.fire("keydown", { key: "Enter", isComposing: true });
  check("Enter that ends a word of the keyboard tool sends nothing", p.went.length === 0);
  give.fire("keydown", { key: "Enter" }); await settle();
  check("give work opens a new chat with the same words, no Kanban job", p.went.join() === "new-chat:Tóm tắt email,chat" && p.posts("/").length === 0, p.went);
  give.type("   "); give.fire("keydown", { key: "Enter" });
  check("nothing typed, nothing sent", p.went.length === 2);
  p = await open({ refuse: true });
  p.$(".td-ask textarea").type("Tóm tắt email"); p.$(".td-send").click(); await settle();
  check("the chat did not take it: the words stay here, the page too, and it is said", p.$(".td-ask textarea").value === "Tóm tắt email" && p.went.join() === "new-chat:Tóm tắt email"
    && p.toasts.length === 1 && p.toasts[0].text === t("today.not_sent"), [p.went, p.toasts]);
  p.box.JavisToday.unmount(); p.mount(); await settle();
  check("... after a visit elsewhere as well", p.$(".td-ask textarea").value === "Tóm tắt email");

  // ───────────── schedule ─────────────
  const day = p.box.JavisTodayModel.clock(NOW).day;
  const own = (id, more) => Object.assign({ id, title: "Của tôi " + id, status: "open", date: day, created_at: 1 }, more);
  p = await open({ routes: { "/my-tasks/calendar": { ok: true, connected: false, events: [] }, "/my-tasks?": { ok: true, tasks: [own("x", { time: "00:00" }), own("y")] }, "/my-tasks/check": { ok: true }, "/my-tasks/uncheck": { ok: true } } });
  const count = (s) => p.part("schedule").textContent.split(s).length - 1;
  check("calendar not connected: one invitation line", count(t("today.connect_calendar")) === 1 && !p.part("schedule").textContent.includes(t("today.failed")));
  check("a line marks the time now, once", p.part("schedule").querySelectorAll(".td-now").length === 1);
  p.part("schedule").querySelector('[data-tick="m:y"]').click(); await p.run();
  check("ticking an own task saves it and offers Undo", p.posts("/my-tasks/check").length === 1 && p.posts("/my-tasks/check")[0].body.id === "y" && p.posts("/my-tasks/check")[0].body.brain === "B"
    && typeof p.toasts[0].undo === "function", p.toasts);
  p.toasts[0].undo(); await p.run();
  check("Undo takes it back", p.posts("/my-tasks/uncheck").length === 1);
  p.r["/my-tasks/check"] = { http: 500 };
  p.part("schedule").querySelector('[data-tick="m:y"]').click(); await p.run();
  check("a tick that was not saved is said", p.toasts.length === 2 && !p.toasts[1].undo && p.part("schedule").querySelector('[data-tick="m:y"]').getAttribute("aria-pressed") === "false", p.toasts[1]);

  let cal;
  p = await open({ routes: { "/my-tasks/calendar": () => new Promise((res) => { cal = res; }) } });
  check("the calendar has not answered: it does not say that the day is empty", !p.part("schedule").textContent.includes(t("today.schedule_none")) && !!p.part("schedule").querySelector(".uk-skel"), p.part("schedule").textContent);
  cal({ ok: true, connected: true, events: [] }); await settle();
  check("... it does once it has", p.part("schedule").textContent.includes(t("today.schedule_none")) && !p.part("schedule").querySelector(".uk-skel"));
  p = await open({ routes: { "/my-tasks/calendar": { http: 500 }, "/my-tasks?": { ok: true, tasks: [own("x", { time: "00:00" })] } } });
  check("the calendar failed: its line, and what the others gave", p.part("schedule").textContent.includes(t("today.src.calendar")) && p.part("schedule").textContent.includes("Của tôi x") && !p.part("schedule").querySelector(".uk-skel"));

  let saved, older, n = 0;
  p = await open({ routes: { "/my-tasks?": () => (++n === 2 ? new Promise((res) => { older = res; }) : { ok: true, tasks: [own("y", n > 2 ? { status: "done" } : {})] }),
    "/my-tasks/check": () => new Promise((res) => { saved = res; }) } });
  const ticked = () => p.part("schedule").querySelector('[data-tick="m:y"]').getAttribute("aria-pressed");
  await p.emit("javis:agent-jobs-changed");      // asked for before the tick
  p.part("schedule").querySelector('[data-tick="m:y"]').click(); await settle();
  older({ ok: true, tasks: [own("y")] }); await settle();
  check("a list asked for before the tick does not show the task as not done", ticked() === "true", ticked());
  saved({ ok: true }); await settle();
  check("... nor once the tick is saved", ticked() === "true");
  await p.run();
  check("the list asked for after it says so itself", ticked() === "true" && n === 3, [ticked(), n]);

  // ───────────── self-driving off ─────────────
  p = await open({ routes: { "/kanban?": { ok: true, orchestration: "off", operations: { queue: [card("q", "ready")] } }, "/kanban/orchestration": { ok: true } } });
  check("jobs that only wait because self-driving is off: one line with a button", p.part("need").textContent.includes(t("nv.orch.waiting", { n: 1 })) && p.head() === t("today.h_clear"));
  p.r["/kanban?"] = { ok: true, orchestration: "auto", operations: {} };
  p.$("[data-orch]").click(); p.$("[data-orch]").click(); await p.run();
  check("it turns it on, once, for this brain", p.posts("/kanban/orchestration").length === 1 && p.posts("/kanban/orchestration")[0].body.mode === "auto" && p.posts("/kanban/orchestration")[0].body.brain === "B"
    && !p.$("[data-orch]"));

  // ───────────── a new user ─────────────
  p = await open({ routes: { "/sessions": { sessions: [] } } });
  check("never used: three steps in place of an empty page", p.$$(".td-step").length === 3 && p.head() === t("today.start_head") && p.$(".td-cols").hidden
    && p.$$(".ws-btn.primary, .uk-btn-pri").length === 1);
  check("a step already done is ticked and has no button", p.$$(".td-step")[1].classList.contains("is-done") && !p.$$(".td-step")[1].querySelector("button") && !!p.$$(".td-step")[2].querySelector("button"));
  check("no failure known is no proof that an AI works: step 1 is not ticked", !p.$$(".td-step")[0].classList.contains("is-done") && !!p.$$(".td-step")[0].querySelector("button"));
  p = await open({ routes: { "/sessions": { sessions: [] }, "/connect/health": { engines: { claude: { ok: true } } } } });
  check("the AI was seen to answer: ticked, and the next step is the solid one", p.$$(".td-step")[0].classList.contains("is-done") && !!p.$$(".td-step")[2].querySelector(".primary"));
  // A calendar connector may take minutes: the rest of the page goes on.
  p = await open({ routes: { "/my-tasks/calendar": () => new Promise(() => {}), "/sessions": () => new Promise(() => {}), "/attention": answer([asking("1", "review")]) } });
  check("a calendar that never answers does not stop the refresh", p.rhythm().length === 1 && p.head() === t("today.h_count", { n: 1 }), p.rhythm());
  p.r["/attention"] = answer([asking("1", "review"), asking("2", "review")]); await p.run(30000);
  check("... the next one comes, and the one after that is set", p.gets("/attention") === 2 && p.head() === t("today.h_count", { n: 2 }) && p.rhythm().length === 1, [p.gets("/attention"), p.rhythm()]);
  p = await open(); for (let i = 0; i < 5; i++) p.box.dispatchEvent({ type: "javis:team-event", detail: {} });
  const news = p.timers.filter((x) => !x.off && x.ms < 30000).map((x) => x.ms);
  check("news waits until 5 seconds after the last question, once", news.length === 1 && news[0] > 4000 && news[0] <= 5000, news);
  p.box.dispatchEvent({ type: "javis:agent-jobs-changed" });
  check("a decision does not wait", p.timers.some((x) => !x.off && x.ms === 0), p.timers.map((x) => x.ms));

  // An AI the health signal does not cover is never "seen": that is no reason to ask at every refresh.
  p = await open(); await p.emit("javis:agent-jobs-changed"); await p.emit("javis:agent-jobs-changed");
  check("what the steps need is asked once per visit", p.gets("/sessions") === 1 && p.gets("/connect/health") === 1 && p.gets("/attention") === 3, [p.gets("/sessions"), p.gets("/connect/health"), p.gets("/attention")]);
  p.box.JavisToday.unmount(); p.mount(); await settle();
  check("... and again at the next visit", p.gets("/sessions") === 2 && p.gets("/connect/health") === 2);
  p = await open({ routes: { "/connect/health": { http: 500 } } }); await p.emit("javis:agent-jobs-changed");
  check("... or when it could not be read", p.gets("/connect/health") === 2, p.gets("/connect/health"));
  p = await open({ routes: { "/sessions": { http: 500 } } });
  check("not known whether it was used: not called new", p.$$(".td-step").length === 0 && p.head() === t("today.h_clear"));
  // 2027-01-02: the steps are for a brain never used. With the AI down the warning strip alone says so.
  p = await open({ aiDown: true, routes: { "/attention": answer([asking("1", "review")]) } });
  check("no AI in a used brain: the normal page with the box to give work", p.$$(".td-step").length === 0 && !p.$(".td-ask").hidden && !!p.card("kanban:1") && p.head() === t("today.h_count", { n: 1 }), p.head());
  p = await open({ aiDown: true, routes: { "/sessions": { sessions: [] }, "/attention": answer([asking("1", "review")]) } });
  check("no AI in a new brain: the steps, and the work that waits", p.$$(".td-step").length === 3 && !!p.card("kanban:1") && !p.$(".td-cols").hidden && p.$(".td-ask").hidden, p.head());
  p = await open({ routes: { "/sessions": (url) => ({ sessions: /[?&]channel=(\*|%2A)(&|$)/.test(url) ? [{ id: "a", channel: "agent:lan" }] : [] }) } });
  check("a brain used only with partners or workflows is not new", p.$$(".td-step").length === 0 && !p.$(".td-ask").hidden);
  const blank = (n) => Array.from({ length: n }, (x, i) => ({ id: "e" + i, msg_count: 0 }));
  p = await open({ routes: { "/sessions": { sessions: blank(3) } } });
  check("partners opened but never written to: still new", p.$$(".td-step").length === 3);
  p = await open({ routes: { "/sessions": { sessions: blank(20) } } });
  check("a full list of empty chats may hide an older real one: not called new", p.$$(".td-step").length === 0);
  p = await open({ routes: { "/sessions": { sessions: [], archived_count: 2 } } });
  check("nor one whose chats are all archived", p.$$(".td-step").length === 0);

  // ───────────── text from jobs, people and errors ─────────────
  const bad = '<img src=x onerror=alert(1)>"\'';
  p = await open({ routes: { "/attention": answer([item(Object.assign(askJob("1", "question"), { title: bad, ask: { kind: "question", task_id: "1", via: "answer", text: bad } }), { who: { slug: bad, name: bad } }),
    Object.assign(incident("i", "kanban", bad, bad), { title: bad })], [{ source: bad, error: bad }]), "/my-tasks?": { ok: true, tasks: [own("x", { title: bad, time: "00:00" }), own('"q', { title: bad })] },
    "/kanban?": { ok: true, orchestration: "auto", operations: { active: [card("r", "running", { title: bad })], history: [card("d", "done", { title: bad, result: bad })] } }, "/agents": { agents: [{ slug: "javis-core", name: bad }] },
    "/kanban/task/show": { ok: false, error: bad } } });
  check("is shown as text everywhere", p.$$("img").length === 0 && p.text().split(bad).length >= 9, p.text().split(bad).length);

  // ───────────── long lists ─────────────
  const fifty = Array.from({ length: 50 }, (_, i) => asking("n" + (i + 10), "review"));
  p = await open({ routes: { "/attention": answer(fifty) } });
  check("50 wait: the number says 50, ten are drawn, the rest one press away", p.head() === t("today.h_count", { n: 50 }) && p.$$("[data-key]").length === 10 && p.$("[data-more]").textContent === t("today.more", { n: 40 }), p.$$("[data-key]").length);
  p.$("[data-more]").click();
  check("... and the keyboard goes to the first of them", p.$$("[data-key]").length === 50 && p.card("kanban:n20").contains(p.doc.activeElement), p.doc.activeElement.outerHTML.slice(0, 100));

  // ───────────── language ─────────────
  p = await open({ routes: { "/attention": answer([asking("2", "question")]) } });
  p.card("kanban:2").querySelector("textarea").type("chữ của tôi"); p.$(".td-ask textarea").type("việc");
  p.box.t = (k, v) => String(EN[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));
  p.box.dispatchEvent({ type: "javis:i18n" }); await settle();
  check("a change of language redraws the page and keeps the words typed", p.part("schedule").textContent.includes(EN["today.schedule"]) && p.card("kanban:2").querySelector("textarea").value === "chữ của tôi"
    && p.$(".td-ask textarea").value === "việc");
  const keys = [...new Set([...read("dashboard/today.js").matchAll(/["'](today\.[\w.]+)["']/g)].map((m) => m[1]))].filter((k) => !k.endsWith("."));
  check("every word is in both dictionaries", keys.length > 30 && keys.every((k) => VI[k] && EN[k]), keys.filter((k) => !VI[k] || !EN[k]));

  // ───────────── the page in the app ─────────────
  const con = read("dashboard/console.js"), lazy = JSON.parse(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/.exec(read("dashboard/index.html"))[1]);
  const names = (lazy.today || []).map((u) => u.split("?")[0].replace("/static/", ""));
  check("its code loads with the page, in order", names.join() === "today.css,task-model.js,ask-actions.js,agent-jobs.js,workflow-approval.css,workflow-approval.js,today-model.js,today.js", names);
  check("the same files in the same version as the other groups", (lazy.today || []).every((u) => Object.keys(lazy).every((g) => lazy[g].every((v) => v.split("?")[0] !== u.split("?")[0] || v === u))));
  check("console.js waits for it, draws it and takes it down", /today: \["today"\]/.test(con) && /JavisToday\.mount\(el\)/.test(con) && /JavisToday\.unmount\(\)/.test(con));

  console.log(failed ? `\n${failed} FAILED` : "\nall passed");
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
