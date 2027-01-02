/* The approval card of a waiting workflow: on the Today page (today.js) and in the workflow's chat (workspace.js).

       node tests/js/test_workflow_approval_card.js

   Runs the real files in the small document of _dom.js; only the server is a stand-in. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const ROOT = path.resolve(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));
const t = (k, v) => String(VI[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 700)));
  if (!cond) failed++;
}
const settle = async () => { for (let i = 0; i < 14; i++) await new Promise((r) => setImmediate(r)); };
const NOW = Date.now() / 1000;
const wait = (id, more) => Object.assign({ run_id: id, task_id: "rt_" + id, slug: "dang-bai", name: "Đăng bài", session_id: "s1", started_at: NOW - 90, since: NOW - 60, node: "duyet",
  code: "code-of-" + id, prompt: "Duyệt bài này nhé", tool: "", arguments: "", inputs: [{ step: "soan", text: "Bài nháp <b>tuần này</b>" }], problem: "" }, more);

// What both pages need. `srv.waits`: what waits on the server; `srv.decide(body)`: the answer to a decision, [status, body].
function world() {
  const doc = makeDocument(), on = {}, calls = [], timers = [];
  const srv = { waits: [], items: [], decide: () => [200, { ok: true }] };
  const J = (status, j) => ({ ok: status < 400, status, json: () => Promise.resolve(JSON.parse(JSON.stringify(j))) });
  const box = { console, Promise, JSON, Object, Array, String, Number, Date, Math, Intl, Set, Map, RegExp, Error, encodeURIComponent, isNaN, isFinite, parseInt, document: doc, location: { hash: "" },
    setTimeout: (f, ms) => { const x = { f, ms: ms || 0 }; timers.push(x); return x; }, clearTimeout: (x) => { if (x) x.off = true; }, setInterval() {}, clearInterval() {},
    localStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: false }), innerHeight: 800,
    FormData: class { constructor() { this.f = {}; } append(k, v) { this.f[k] = v; } }, CustomEvent: class { constructor(type, o) { this.type = type; this.detail = o && o.detail; } },
    addEventListener(n, f) { (on[n] = on[n] || []).push(f); }, removeEventListener(n, f) { on[n] = (on[n] || []).filter((x) => x !== f); },
    dispatchEvent(e) { (on[e.type] || []).slice().forEach((f) => f(e)); return true; },
    async fetch(url, o) {
      const q = new URLSearchParams(url.split("?")[1] || ""), body = o && o.body && o.body.f;
      calls.push({ url, body, cache: o && o.cache });
      if (url.startsWith("/workflows/approval") && body) return J(...(await srv.decide(body)));
      if (url.startsWith("/workflows/approval")) return srv.down ? J(403, { ok: false }) : J(200, { ok: true, waiting: q.get("wait") ? [srv.jobWait].filter(Boolean) : srv.waits.filter((w) => w.run_id === q.get("run_id") || (q.get("session_id") && w.session_id === q.get("session_id"))) });
      if (url.startsWith("/attention")) return J(200, { ok: true, count: srv.items.length, at: NOW, errors: [], items: srv.items });
      if (srv.lists && /^\/(agents|workflows)\?/.test(url)) return J(200, await srv.lists);
      if (url.startsWith("/sessions?")) return J(200, { sessions: [{ id: "s" }] });
      return srv.chat ? new Promise(() => {}) : J(200, { ok: true });   // the chat page's own lists are not what is tested
    } };
  box.window = box; box.t = t; box.ic = (n) => `<svg data-i="${n}"></svg>`;
  box.JavisI18n = { locale: () => "vi-VN", lang: () => "vi", ready: () => true };
  box.currentBrainPath = () => "B";
  vm.createContext(box);
  const el = doc.body.appendChild(doc.createElement("div"));
  return { box, doc, el, srv, calls, timers, load: (...fs2) => fs2.forEach((f) => vm.runInContext(read(f), box, { filename: f })),
    asked: () => calls.filter((c) => c.url.startsWith("/workflows/approval") && !c.body), sent: () => calls.filter((c) => c.url === "/workflows/approval" && c.body).map((c) => c.body),
    async run(ms) { const due = timers.splice(0).filter((x) => !x.off && (x.ms <= ms || (timers.push(x), false))); due.forEach((x) => x.f()); await settle(); } };
}

async function today() {
  const p = world(), went = [];
  Object.assign(p.box, { JavisAttention: { held: () => null, set() {} }, JavisAiHealth: { down: () => false }, JavisNav: { go: (x) => went.push(x) }, JavisNapCham: { goi: (g, f) => f() },
    JavisWorkspace: { openCommand: (...a) => went.push(a.join("/")), openRun: (...a) => went.push("run:" + a.join("/")) } });
  p.load("ui-kit.js", "task-model.js", "ask-actions.js", "agent-jobs.js", "workflow-approval.js", "today-model.js", "today.js");
  const item = (w) => { const job = { id: "workflow:" + w.run_id, source: "workflow", title: w.name, bucket: "needs_you", updated_at: w.since, roles: ["worker"], next: { code: "wf_review" }, result: "Bài nháp",
    open: { kind: "workflow", slug: w.slug, session_id: w.session_id, run_id: w.run_id } };
    return { key: job.id, source: "workflow", title: w.name, who: { slug: "javis-core", name: "ThinkOS Core" }, since: w.since, ask: null, open: job.open, job, incident: null }; };
  const set = (...list) => { p.srv.waits = list; p.srv.items = list.map(item); };
  const card = (id) => p.el.querySelector(`[data-key="workflow:${id}"]`);
  const press = (id, what) => card(id).querySelector(`[data-wfa="${what}"]`).click();
  return Object.assign(p, { went, set, card, press, async open() { p.box.JavisToday.mount(p.el); await settle(); } });
}

(async function () {
  // ───────────── Today ─────────────
  let p = await today();
  p.set(wait("r1", { session_id: "" }), wait("r2", { node: "gui", prompt: "", tool: "mail_send", arguments: '{"to": "khach@vidu.com"}', inputs: [{ step: "viet", text: "Thư" }, { step: "anh", text: "Ảnh bìa" }], since: NOW - 30 }));
  await p.open();
  check("each waiting run is asked about by its id, past every cache", p.asked().map((c) => c.url).join() === "/workflows/approval?brain=B&run_id=r1,/workflows/approval?brain=B&run_id=r2"
    && p.asked().every((c) => c.cache === "no-store"), p.asked());
  let text = p.card("r1").textContent;
  check("a run without a chat shows its step, its question and the draft", text.includes(t("wfa.step", { step: "duyet" })) && text.includes("Duyệt bài này nhé") && text.includes("Bài nháp <b>tuần này</b>"), text);
  check("the draft is text, never markup", !p.card("r1").querySelector(".wfa-text b") && p.card("r1").innerHTML.includes("&lt;b&gt;tuần này"));
  check("the draft is not shown a second time", text.split("Bài nháp").length === 2, text);
  check("an outside step shows its tool and what it is given", p.card("r2").textContent.includes("mail_send") && p.card("r2").textContent.includes("khach@vidu.com"));
  check("a step fed by two others shows both, by name", p.card("r2").textContent.includes(t("wfa.content_of", { step: "viet" })) && p.card("r2").textContent.includes("Ảnh bìa"));
  check("a long text is shown whole", (() => { const el = p.doc.createElement("div"); el.innerHTML = p.box.JavisWorkflowApproval.bodyHtml(wait("x", { inputs: [{ step: "s", text: "a".repeat(50000) }] })); return el.textContent.includes("a".repeat(50000)); })());
  check("the code is nowhere on the page", !p.el.innerHTML.includes("code-of-"));
  check("Approve is the page's one solid button; Stop and View are beside it", p.el.querySelectorAll(".ws-btn.primary").length === 1 && p.el.querySelector(".ws-btn.primary").dataset.wfa === "approve"
    && p.el.querySelector(".ws-btn.primary").dataset.run === "r1" && !!p.card("r1").querySelector('[data-wfa="stop"]') && !!p.card("r1").querySelector("[data-open]"));

  p.card("r1").querySelector("[data-open]").click();
  check("View opens this run, also without a chat", p.went.join() === "run:dang-bai//r1", p.went);
  let answer; p.srv.decide = () => new Promise((r) => { answer = r; });
  p.press("r1", "approve"); await settle();
  check("while it is sent both buttons are locked", p.card("r1").querySelectorAll("[data-wfa]").every((b) => b.disabled !== false && b.hasAttribute("disabled")));
  p.press("r1", "approve"); await settle();
  check("one request, for this run, its step and its code", JSON.stringify(p.sent()) === JSON.stringify([{ run_id: "r1", node: "duyet", code: "code-of-r1", decision: "approve" }]), p.sent());
  p.set(p.srv.waits[1]); answer([200, { ok: true }]); await settle();
  check("approved: a line says so, with nothing to undo", p.card("r1").classList.contains("td-line") && p.card("r1").textContent.includes(t("wfa.approved", { step: "duyet", name: "Đăng bài" })) && !p.card("r1").querySelector("button"), p.card("r1").outerHTML);

  p.set(wait("r1", { node: "gui", since: NOW + 5, session_id: "" }), p.srv.waits[0]);
  await p.run(1000);
  check("it stops at its next step: the card is back and the new step is read", p.card("r1").textContent.includes(t("wfa.step", { step: "gui" })), p.card("r1").textContent);

  // Pressing late: another window was faster.
  p.srv.decide = () => { p.set(p.srv.waits[1]); return [409, { ok: false, code: "already_decided", error: "Bước này đã được quyết rồi." }]; };
  const gets = p.calls.filter((c) => c.url.startsWith("/attention")).length;
  p.press("r1", "approve"); await settle();
  check("late: the card says it was decided already", p.card("r1").textContent.includes("đã được quyết rồi"), p.card("r1").textContent);
  await p.run(0);
  check("and the list is read again: it is no longer among what waits", p.calls.filter((c) => c.url.startsWith("/attention")).length === gets + 1 && p.card("r1").classList.contains("td-line") && !p.card("r1").querySelector("[data-wfa]"));

  p.srv.decide = () => { p.set(); return [200, { ok: true }]; };
  p.press("r2", "stop"); await settle();
  check("stop: sent as a stop, and the line says that the step did not run", p.sent().pop().decision === "stop" && p.card("r2").textContent.includes(t("wfa.stopped", { step: "gui", name: "Đăng bài" })), p.card("r2").textContent);

  p = await today();
  p.set(wait("r3", { problem: "changed", prompt: "", inputs: [] }));
  await p.open();
  check("a run that cannot go on: the reason, and Stop only", p.card("r3").textContent.includes(t("wfa.changed")) && !p.card("r3").querySelector('[data-wfa="approve"]') && !!p.card("r3").querySelector('[data-wfa="stop"]'));
  p = await today();
  p.set(wait("r4")); p.srv.down = true;
  await p.open();
  check("its content cannot be read: nothing to approve blindly, the card opens the workflow", !p.card("r4").querySelector("[data-wfa]") && p.card("r4").querySelector(".ws-btn").textContent === t("today.open_to_decide"));

  // ───────────── the workflow's chat ─────────────
  const FLOW = { slug: "dang-bai", name: "Đăng bài", steps: [{ agent: "lan", task: "Soạn" }] };
  const chat = () => {
    const q = world();
    q.srv.chat = true;
    let current = "s1";
    Object.assign(q.box, { JavisSessions: { current: () => current, brain: () => "B" }, JavisWsSend: () => { throw new Error("the socket approves nothing"); } });
    q.load("workflow-approval.js", "workspace.js");
    const W = q.box.JavisWorkspace, S = W.state();
    q.el.innerHTML = '<div id="wsPage" class="right-open"><div id="wsSteps" tabindex="-1"></div><div id="wsWfStatus"></div><button id="wsRun"></button><div id="wsList"></div></div>';
    Object.assign(S, { el: q.el, loai: "workflow", workflows: [FLOW], agents: [] });
    S.chon.workflow = "dang-bai";
    return Object.assign(q, { W, S, show: (sid) => { current = sid; }, cards: () => q.el.querySelectorAll(".ws-wait .wfa"), btn: (run, what) => q.el.querySelector(`[data-run="${run}"][data-wfa="${what}"]`),
      event: async (ev) => { W.onWfEvent({ session_id: "s1", event: ev }); await settle(); } });
  };
  p = chat();
  p.srv.waits = [wait("r1"), wait("r2", { node: "gui" })];
  await p.W.loadWaits("s1");
  check("after a reload the chat shows both of its waiting runs", p.cards().length === 2 && p.cards()[0].textContent.includes("duyet") && p.cards()[1].textContent.includes("gui"), p.el.innerHTML);
  check("the column that holds them is shown", !p.el.querySelector("#wsPage").classList.contains("right-open"));
  p.srv.decide = (b) => { p.srv.waits = p.srv.waits.filter((w) => w.run_id !== b.run_id); return [200, { ok: true }]; };
  p.btn("r2", "approve").onclick(); await settle();
  check("approving one sends that one and leaves the other", p.sent().length === 1 && p.sent()[0].run_id === "r2" && p.sent()[0].code === "code-of-r2" && p.cards().length === 1 && !!p.btn("r1", "approve")
    && p.el.textContent.includes(t("wfa.approved", { step: "gui", name: "Đăng bài" })), p.el.innerHTML);
  p.srv.decide = () => { p.srv.waits = []; return [409, { ok: false, code: "already_decided", error: "Bước này đã được quyết rồi." }]; };
  p.btn("r1", "approve").onclick(); await settle();
  check("late: it says so and the card is gone", p.el.textContent.includes("đã được quyết rồi") && !p.cards().length, p.el.innerHTML);

  p = chat();
  p.srv.waits = [wait("r1")]; p.srv.decide = () => [409, { ok: false, code: "busy", error: "Đang bận." }];
  await p.event({ type: "wait_user", node: "duyet", run_id: "r1", prompt: "x" });
  check("a live run that stops: the card comes without a reload", p.cards().length === 1);
  p.btn("r1", "approve").onclick(); await settle();
  check("the chat is busy: the card stays, with the reason, and can be pressed again", p.cards().length === 1 && p.el.textContent.includes("Đang bận.") && !p.btn("r1", "approve").hasAttribute("disabled"), p.el.innerHTML);
  p.srv.waits = [];
  await p.event({ type: "resume" });
  check("approved on another page: the card goes and the run shows as running", !p.cards().length && p.S.tienDo.s1.trang_thai === "dang" && !p.S.tienDo.s1.cho_duyet);

  p = chat();
  p.srv.waits = [wait("r9", { session_id: "" })]; p.W.openRun("dang-bai", "", "r9");
  await p.W.loadWaits("s1");
  check("a run without a chat, opened from a card: its approval shows here", p.cards().length === 1 && !!p.btn("r9", "approve"));
  p = chat();
  p.srv.waits = [wait("r1")];
  const asking = p.W.loadWaits("s1"); p.show("s2"); await asking;
  check("another chat was opened meanwhile: nothing is drawn into it", !p.cards().length);
  p = chat(); p.srv.down = true;
  await p.event({ type: "wait_user", node: "duyet", run_id: "r1" });
  check("it cannot be read: the page says so instead of staying silent", p.el.textContent.includes(t("wfa.unread")));

  // ───────────── Retry after a link's chat did not open ─────────────
  p = chat();
  const opened = [];
  let fine = false;
  p.srv.chat = false; p.srv.lists = { agents: [], workflows: [Object.assign({ status: "active" }, FLOW)] };
  p.box.JavisSessions.open = async (id) => { opened.push(id); if (fine) p.show(id); };
  p.box.JavisSessions.new = () => p.show(null);
  p.el.innerHTML += '<div id="wsIdentity"></div>';
  p.S.el = p.el;
  p.W.openCommand("workflow", "dang-bai", "s2"); await settle();
  if (p.W.render) { p.W.render(p.el); await settle(); }
  opened.length = 0; fine = false;
  await p.W.openCommand("workflow", "dang-bai", "s2"); await settle();
  const retry = p.el.querySelector("#wsRetry");
  check("the chat of the link did not open: the page says so", opened.join() === "s2" && !!retry, [opened, p.el.innerHTML.slice(0, 300)]);
  fine = true; if (retry) retry.onclick(); await settle(); await settle();
  check("Retry opens that chat", opened.slice(-1)[0] === "s2" && p.box.JavisSessions.current() === "s2", opened);

  // ───────────── a link that comes while the page still waits for its list ─────────────
  p = chat();
  let give; const lists = new Promise((r) => { give = r; }), got = [];
  p.srv.chat = false; p.srv.lists = lists;
  p.box.JavisSessions.open = async (id) => { got.push(id); p.show(id); };
  p.W.render(p.el); await settle();
  p.W.openCommand("workflow", "dang-bai", "s2"); await settle();
  give({ agents: [], workflows: [Object.assign({ status: "active" }, FLOW)] }); await settle(); await settle();
  check("the chat of the link opens, and no other", got.join() === "s2" && p.box.JavisSessions.current() === "s2", got);

  // ───────────── a link, and the list does not load ─────────────
  p = chat(); got.length = 0;
  p.srv.chat = false; p.srv.lists = { error: "busy" };
  p.box.JavisSessions.open = async (id) => { got.push(id); p.show(id); };
  p.S.agents = []; p.W.render(p.el); p.W.openCommand("workflow", "dang-bai", "s2"); await settle(); await settle();
  check("the list failed: the page says so", !got.length && !!p.el.querySelector("#wsRetry"), got);
  p.srv.lists = { agents: [{ slug: "lan", name: "Lan" }], workflows: [Object.assign({ status: "active" }, FLOW, { slug: "khac", name: "Khác" }), Object.assign({ status: "active" }, FLOW)] };
  p.el.querySelector("#wsRetry").onclick(); await settle(); await settle();
  check("Retry opens the partner and the chat of the link", got.join() === "s2" && p.S.loai === "workflow" && p.S.chon.workflow === "dang-bai", [got, p.S.loai, p.S.chon]);

  // ───────────── the keyboard in the second of two cards ─────────────
  p = chat(); p.srv.waits = [wait("r1"), wait("r2", { node: "gui" })];
  await p.W.loadWaits("s1");
  const second = () => p.el.querySelector('[data-card="r2"]');
  second().focus(); await p.event({ type: "step_start", i: 0, agent: "Lan" });
  check("it stays in the second card", p.doc.activeElement === second());

  // ───────────── leaving the page from a tab of its header ─────────────
  p = chat();
  const tab = p.doc.body.appendChild(p.doc.createElement("button")), chatBox = p.doc.body.appendChild(p.doc.createElement("textarea"));
  p.box.JavisSessions.new = () => chatBox.focus();
  tab.focus(); p.W.roi();
  check("the keyboard stays on the tab that was pressed", p.doc.activeElement === tab);

  // ───────────── a job whose workflow waits: every box that answers it names the wait it showed ─────────────
  p = world(); p.load("chat-viec.js");
  Object.getPrototypeOf(p.doc.createElement("div")).insertAdjacentHTML = function (where, html) {
    const box = p.doc.createElement("div"); box.innerHTML = html;
    const kids = box.childNodes.slice(); kids.forEach((k) => { k.parentNode = this; });
    this.childNodes = where === "afterbegin" ? kids.concat(this.childNodes) : this.childNodes.concat(kids);
  };
  const V = p.box.JavisViec, drawn = (text) => { const msg = p.doc.createElement("div"), got = V.tach(text); msg.innerHTML = '<div class="bubble">' + got.clean + "</div>"; V.ve(msg, got.viec); return msg; };
  let m = drawn('<!-- JAVIS_VIEC: {"kind": "task", "status": "duyet", "title": "Việc 7", "id": "7"} -->\nDuyệt ở trang Hôm nay.');
  check("a step to approve, from the stored message on: its name and where, no box", m.textContent.includes(t("viec.st_duyet")) && m.textContent.includes("trang Hôm nay") && !m.querySelector("textarea"), m.innerHTML);
  m = drawn('Xong rồi.<!-- JAVIS_VIEC: {"kind": "task", "status": "hoi", "title": "Việc 7", "id": "7", "wait": "rt_1:duyet"} -->');
  check("a card written in an answer never names a wait, so it approves nothing", !!m.querySelector("textarea") && !/rt_1/.test(m.innerHTML) && !/wait/.test(read("chat-viec.js")), m.innerHTML);
  check("the answer box on the Tasks page", /data-wait="' \+ esc\(waits\)/.test(read("tasks.js")) && /wait: f\.dataset\.wait/.test(read("tasks.js")));
  p = await today();
  const posted = [], ui = { busy: {}, askErr: {}, askDraft: { "kanban:7": "Duyệt" }, askBox: {}, askPick: {} };
  await p.box.JavisAskActions.create({ brain: () => "B", ui, draw() {}, done() {}, post: async (url, f) => { posted.push([url, f]); return { ok: true, j: {} }; } })
    .run({ id: "kanban:7", ask: { kind: "question", via: "answer", task_id: "7", wait: "rt_1:duyet" } }, "send");
  check("the card on Today and in the Jobs tab", JSON.stringify(posted) === JSON.stringify([["/kanban/task/answer", { id: "7", answer: "Duyệt", brain: "B", wait: "rt_1:duyet" }]]), posted);

  // ───────────── the job's card shows what is approved ─────────────
  p = await today();
  const job = { id: "kanban:7", source: "chat", title: "Việc 7", bucket: "needs_you", updated_at: NOW - 60, roles: ["worker"], ask: { kind: "question", via: "answer", task_id: "7", text: "Duyệt nhé", wait: "rt_1:gui" }, open: { kind: "work", task_id: "7" } };
  p.srv.jobWait = wait("r7", { node: "gui", code: "", tool: "mail_send", arguments: '{"to": "khach@vidu.com"}' });
  p.srv.items = [{ key: job.id, source: "kanban", title: job.title, who: { slug: "lan", name: "Lan" }, since: NOW - 60, incident: null, ask: job.ask, open: job.open, job }];
  await p.open();
  let c = p.el.querySelector('[data-key="kanban:7"]');
  check("its tool, what it is given and the draft", c.textContent.includes("mail_send") && c.textContent.includes("khach@vidu.com") && c.textContent.includes("Bài nháp"), c.textContent);
  Object.getPrototypeOf(c).dispatchEvent = function (e) { this.fire(e.type); return true; };
  p.box.Event = class { constructor(type) { this.type = type; } };
  c.querySelector("[data-wfa-job]").click(); await settle();
  const sent7 = p.calls.filter((x) => x.url === "/kanban/task/answer").map((x) => x.body);
  check("Approve answers the job for the wait it shows", JSON.stringify(sent7) === JSON.stringify([{ id: "7", answer: t("studio.approve"), brain: "B", wait: "rt_1:gui" }]), sent7);

  // ───────────── a job that asks whether to run its workflow again ─────────────
  p = await today();
  const again = (ask) => { const j = Object.assign({}, job, { ask: Object.assign({ kind: "question", via: "answer", task_id: "7", text: "Bước gửi không xong." }, ask) });
    p.srv.items = [{ key: j.id, source: "kanban", title: j.title, who: { slug: "lan", name: "Lan" }, since: NOW - 60, incident: null, ask: j.ask, open: j.open, job: j }]; };
  again({ restart: true });
  await p.open();
  c = p.el.querySelector('[data-key="kanban:7"]');
  Object.getPrototypeOf(c).dispatchEvent = function (e) { this.fire(e.type); return true; };
  p.box.Event = class { constructor(type) { this.type = type; } };
  check("its card has the button, and no approval", c.querySelector("[data-wfa-job]").textContent === t("wfa.restart") && !c.textContent.includes(t("studio.approve")), c.innerHTML);
  c.querySelector("[data-wfa-job]").click(); await settle();
  check("it sends the command", JSON.stringify(p.calls.filter((x) => x.url === "/kanban/task/answer").map((x) => x.body)) === JSON.stringify([{ id: "7", answer: t("wfa.restart"), brain: "B", wait: "" }]));
  p = await today();
  p.srv.jobWait = wait("r7", { code: "", problem: "changed", prompt: "", inputs: [], worked: ["dang", "gui"] }); again({ wait: "rt_1:gui" });
  await p.open();
  c = p.el.querySelector('[data-key="kanban:7"]');
  check("the workflow was edited: words for a job, what a restart repeats, and that button", c.textContent.includes(t("wfa.job_changed")) && c.textContent.includes(t("wfa.worked", { steps: "dang, gui" }))
    && !c.textContent.includes(t("wfa.changed")) && c.querySelector("[data-wfa-job]").textContent === t("wfa.restart"), c.textContent);
  check("the Tasks page and the Jobs tab use the same", /jobAskHtml\(brain\(\), \{ wait: waits, restart:/.test(read("tasks.js")) && /jobAskHtml\(window\.currentBrainPath\(\), j\.ask\)/.test(read("agent-jobs.js")));

  // ───────────── two runs of one chat, one stopped ─────────────
  const st = p.box.JavisWorkspace && chat().W;
  const td = st.apDung(st.apDung(st.tienDoMoi(1), { type: "start", run_id: "r1", steps: 1 }), { type: "stopped", run_id: "r2" });
  check("stopping a waiting run leaves the one that runs", td.trang_thai === "dang");
  check("stopping the one that runs ends it", st.apDung(td, { type: "stopped" }).trang_thai === "dung");

  // ───────────── the keyboard ─────────────
  p = chat(); p.srv.waits = [wait("r1")]; p.srv.decide = () => [409, { ok: false, code: "busy", error: "Đang bận." }];
  await p.W.loadWaits("s1");
  p.doc.activeElement = p.doc.body; p.btn("r1", "approve").onclick(); await settle();
  check("refused in the chat: the keyboard is back on the button", p.doc.activeElement === p.btn("r1", "approve"));
  p.srv.decide = () => { p.srv.waits = []; return [200, { ok: true }]; };
  p.doc.activeElement = p.doc.body; p.btn("r1", "approve").onclick(); await settle();
  check("taken: it is on what was said", !!p.doc.activeElement && p.doc.activeElement.textContent.includes(t("wfa.approved", { step: "duyet", name: "Đăng bài" })));
  const steps = () => p.el.querySelector("#wsSteps"), at = () => p.doc.activeElement;
  await p.event({ type: "resume", run_id: "r1", steps: 2 }); await p.event({ type: "step_start", i: 0, agent: "Lan" });
  check("the card is drawn again while the run goes on: it stays on that line", at().textContent.includes(t("wfa.approved", { step: "duyet", name: "Đăng bài" })) && steps().contains(at()), at().outerHTML);
  p.srv.waits = [wait("r1", { node: "gui" })];
  await p.event({ type: "wait_user", node: "gui", run_id: "r1" });
  check("the next step asks: it is on that card, not on a button", at().classList.contains("ws-wait") && at().textContent.includes("gui") && !at().dataset.wfa, at().outerHTML);
  p.srv.waits = []; await p.event({ type: "done" });
  check("nothing is left to say: it keeps its place", at() === steps() || steps().contains(at()), at().outerHTML);
  p = await today(); p.set(wait("r1")); p.srv.decide = () => [409, { ok: false, code: "busy", error: "Đang bận." }];
  await p.open(); p.doc.activeElement = p.doc.body; p.press("r1", "approve"); await settle();
  check("refused on Today: the keyboard is back on the button", p.doc.activeElement === p.card("r1").querySelector('[data-wfa="approve"]'));

  const keys = [...new Set([...(read("workflow-approval.js") + read("workspace.js") + read("studio.js")).matchAll(/["'](wfa\.[\w]+)["']/g)].map((m) => m[1]))];
  check("every word is in both dictionaries", keys.length >= 10 && keys.every((k) => VI[k] && EN[k]), keys.filter((k) => !VI[k] || !EN[k]));
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
