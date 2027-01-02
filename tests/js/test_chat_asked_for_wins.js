/* The chat a link, a click or a notice asks for wins over the one this browser remembers (dashboard/app.js).

       node tests/js/test_chat_asked_for_wins.js

   After the socket says hello, _dongBoNeuLech compares the chat on screen with the server and reads it again when they
   differ. Runs the real functions; only the server and the drawing are stand-ins. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const APP = fs.readFileSync(path.join(__dirname, "../../dashboard/app.js"), "utf8").replace(/\r\n/g, "\n");
let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
const fn = (name) => { const s = APP.search(new RegExp("^(async )?function " + name + "\\(", "m")); return s < 0 ? "" : APP.slice(s, APP.indexOf("\n}", s) + 2).replace(/^(.*\}) *(\/\/.*)?\n[\s\S]*$/m, (all, one) => (/^(async )?function .*\}$/.test(one) ? one : all)); };
const line = (name) => (new RegExp("^(?:const|let) " + name + " = [^\\n]*$", "m").exec(APP) || [""])[0].replace(/^(const|let) /, "var ");

// The page after a reload: chat "old" is on screen from this browser's copy, which is behind the server.
function page() {
  const reads = [], ctx = { savedSessionId: "old", convo: [{ role: "user", text: "chạy" }], turns: {}, handsFree: false, TIN_MOI_LUOT: 30, currentBrainPath: () => "b", tatRanhTay() {}, boViecPhienCu() {},
    chuNguoiGo: (x) => x, _hideOpenNotice() {}, _showOpenNotice: (id, kind) => ctx.notices.push(kind), notices: [], NOW: 1e6, Map, JSON, Promise, encodeURIComponent, String, setTimeout: () => 0, clearTimeout() {}, window: {}, drawn: [],
    fetch: (url) => new Promise((ok, no) => reads.push({ url, fail: () => no(new Error("Load failed")), answer: (text) => ok({ json: async () => ({ brain: "b", messages: [{ id: 1, ts: 1, role: "assistant", content: text, content_sha: text }] }) }) })) };
  ctx.Date = { now: () => ctx.NOW };
  vm.createContext(ctx);
  ["_PHIEN_CACHE_MAX", "_PHIEN_CACHE_TTL", "_PREFETCH_TUOI", "_OPEN_SLOW_MS", "_phienCache", "_phienDangTai", "sessionOpenSeq", "_opening"].forEach((n) => vm.runInContext(line(n), ctx));
  vm.runInContext("var _phienMoLuc = null, _keptChatsLoading = null;", ctx);
  ["_isOpening", "_urlPhien", "_ghiCachePhien", "_docCachePhien", "_vanTayPhien", "_taiPhien", "_quenPhienNeuDoi", "_chuanTinSo", "openStoredSession", "_dongBoNeuLech"].forEach((n) => vm.runInContext(fn(n), ctx));
  ctx._veLaiPhien = (id, sess) => { ctx.drawn.push(id); ctx.savedSessionId = id; ctx.convo = sess.messages.map((m) => ({ role: "javis", text: m.content })); };
  return { ctx, reads: () => reads, read: (id, last) => reads.filter((r) => r.url.includes("/" + id + "?") && /limit=1$/.test(r.url) === !!last)[0] };
}

(async function () {
  for (const first of ["the check", "the chat"]) {
    for (const began of ["before", "after"]) {
      const { ctx, read } = page();
      let asked;
      const open = () => { asked = ctx.openStoredSession("link", () => true); };
      if (began === "after") open();
      ctx._dongBoNeuLech();
      if (began === "before") open();
      await settle();
      const answers = [() => { const r = read("old", true); if (r) r.answer("bản mới"); }, () => read("link").answer("cuộc được hỏi")];
      for (const a of first === "the check" ? answers : answers.reverse()) { a(); await settle(); }
      await settle();
      const over = read("old"); if (over) { over.answer("bản mới"); await settle(); }
      await asked;
      check(`the check began ${began} the open, ${first} answers first: the chat asked for is on screen`, ctx.savedSessionId === "link" && ctx.drawn.join() === "link", ctx.drawn);
    }
  }
  let { ctx, read } = page();
  ctx._dongBoNeuLech(); await settle(); read("old", true).answer("bản mới"); await settle();
  check("with no other chat asked for, one that is behind is read again", !!read("old"));
  ({ ctx, read } = page());
  ctx.openStoredSession("link", () => false); await settle(); read("link").answer("x"); await settle();
  ctx._dongBoNeuLech(); await settle();
  check("an open that was given up does not switch the check off", !!read("old", true));

  // ───────────── the phone slept while the chat asked for was on its way, and that read never answers ─────────────
  const wake = (p, force) => { const c = p.ctx; Object.assign(c, { ws: { readyState: 1 }, WebSocket: { OPEN: 1 }, _unackedOverdue: () => false, _dropDeadSocket() {}, _pingNow() {}, connect() {}, _hiddenAt: 1 });
    vm.runInContext(fn("_resumeSauNgu") + "; _resumeSauNgu(" + force + ");", c); };
  for (const force of [true, false]) {
    const p = page(); let over = false;
    const asked = p.ctx.openStoredSession("link", () => true).then(() => { over = true; });
    await settle(); p.ctx.NOW += 60000;
    wake(p, force); await settle();
    const all = p.reads().filter((r) => r.url.includes("/link?"));
    check("waking up asks again for the chat on its way, not for the remembered one", all.length === 2 && !p.read("old"), p.reads().map((r) => r.url));
    all[0].fail(); await settle();
    check("... the dead read's own error changes nothing", !over && !p.ctx.notices.length, p.ctx.notices);
    if (all[1]) all[1].answer("cuộc được hỏi"); await settle();
    check("... and the same open ends with it", p.ctx.savedSessionId === "link" && over, p.ctx.drawn);
    void asked;
  }
  {
    const p = page();
    p.ctx.openStoredSession("link", () => true); await settle();
    p.ctx.NOW += 9000; p.ctx._dongBoNeuLech(); await settle();
    check("for 10 s the check stands aside for it", !p.read("old", true));
    p.ctx.NOW += 2000; p.ctx._dongBoNeuLech(); await settle();
    check("then it checks the chat on screen again", !!p.read("old", true));
  }

  // ───────────── the end of a turn, through the real stream, turn_done and stopCurrent ─────────────
  const HM = fn("handleMessage"), from = HM.indexOf('} else if (data.type === "stream") {'), upTo = HM.indexOf('} else if (data.type === "response") {');
  const endOf = HM.indexOf('} else if (data.type === "turn_done") {');
  const open = (kind) => {
    const any = () => new Proxy(function () {}, { get: (o, k) => (k === Symbol.toPrimitive ? () => "" : any()), apply: () => any(), set: () => true });
    const c = { savedSessionId: "s", turns: {}, convo: [{ role: "user", text: "chào" }], _luotDaDung: {}, asked: 0, sent: [], _unacked: [], isProcessing: true, adaptiveCurrent: new Map(), adaptiveCancelled: new Set(), WebSocket: { OPEN: 1 },
      recordTurn: (role, text) => { c.convo.push({ role, text }); }, chatSuggest: { request: () => { c.asked++; return Promise.resolve(); } }, handsFreeActive: () => false, _tinChoLuot: null, console, Promise, JSON, String, Object };
    c.ws = { readyState: 1, send: (m) => c.sent.push(JSON.parse(m).action) };
    c.window = { t: (k) => k, dispatchEvent() {} }; c.voice = { ttsEnabled: false, stopSpeaking() {} };
    const src = "function frame(data) { const sid = data.session_id, isActive = sid === savedSessionId, t = turns[sid] || (turns[sid] = { text: '', bubble: null, running: true });\n if (0) {\n  " + HM.slice(from, upTo) + HM.slice(endOf) + "\n" + fn("stopCurrent");
    vm.createContext(new Proxy(c, { has: () => true, get: (o, k) => (k in o ? o[k] : k in globalThis ? globalThis[k] : k === Symbol.unscopables ? undefined : any()) }));
    return Object.assign(c, vm.runInNewContext("(function (env) { with (env) { " + src + "; return { frame, stop: stopCurrent }; } })", {})(new Proxy(c, { has: (o, k) => typeof k === "string", get: (o, k) => (k in o ? o[k] : k in globalThis ? globalThis[k] : k === Symbol.unscopables ? undefined : any()), set: (o, k, v) => { o[k] = v; return true; } })));
  };
  const last = (c) => c.convo[c.convo.length - 1];
  let c = open();
  c.frame({ type: "stream", session_id: "s", content: "nửa câu" }); c.stop(); c.frame({ type: "turn_done", session_id: "s" });
  check("Stop in an ordinary or partner chat: the half answer is not kept", c.sent.join() === "stop" && c.convo.length === 1, [c.sent, c.convo]);
  c = open();
  c.frame({ type: "stream", session_id: "s", content: "nửa câu" }); c.frame({ type: "turn_done", session_id: "s" });
  check("stopped from another tab: the same", c.convo.length === 1, c.convo);
  c = open();
  c.frame({ type: "stream", session_id: "s", content: "Lần chạy #1", whole: true }); c.frame({ type: "turn_done", session_id: "s" });
  check("a workflow's whole answer is kept, and asks for no suggested message", last(c).text === "Lần chạy #1" && last(c).role === "javis" && !c.asked, [c.convo, c.asked]);
  c = open(); c.convo.push({ role: "javis", text: "Lần chạy #1" });
  c.frame({ type: "stream", session_id: "s", content: "Lần chạy #1", whole: true }); c.frame({ type: "turn_done", session_id: "s" });
  check("not twice", c.convo.length === 2, c.convo);
  c = open(); c.frame({ type: "stream", session_id: "khac", content: "x", whole: true }); c.frame({ type: "turn_done", session_id: "khac" });
  check("not into another chat", c.convo.length === 1);
  process.exit(failed ? 1 : 0);
})();
