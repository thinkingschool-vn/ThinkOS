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
    chuNguoiGo: (x) => x, _hideOpenNotice() {}, _showOpenNotice() {}, Date, Map, JSON, Promise, encodeURIComponent, String, setTimeout: () => 0, clearTimeout() {}, window: {}, drawn: [],
    fetch: (url) => new Promise((ok) => reads.push({ url, answer: (text) => ok({ json: async () => ({ brain: "b", messages: [{ id: 1, ts: 1, role: "assistant", content: text, content_sha: text }] }) }) })) };
  vm.createContext(ctx);
  ["_PHIEN_CACHE_MAX", "_PHIEN_CACHE_TTL", "_PREFETCH_TUOI", "_OPEN_SLOW_MS", "_phienCache", "_phienDangTai", "sessionOpenSeq", "_opening"].forEach((n) => vm.runInContext(line(n), ctx));
  vm.runInContext("var _phienMoLuc = null, _keptChatsLoading = null;", ctx);
  ["_isOpening", "_urlPhien", "_ghiCachePhien", "_docCachePhien", "_vanTayPhien", "_taiPhien", "_quenPhienNeuDoi", "_chuanTinSo", "openStoredSession", "_dongBoNeuLech"].forEach((n) => vm.runInContext(fn(n), ctx));
  ctx._veLaiPhien = (id, sess) => { ctx.drawn.push(id); ctx.savedSessionId = id; ctx.convo = sess.messages.map((m) => ({ role: "javis", text: m.content })); };
  return { ctx, read: (id, last) => reads.filter((r) => r.url.includes("/" + id + "?") && /limit=1$/.test(r.url) === !!last)[0] };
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

  // A workflow's turn ends without a `response`: its text must reach the copy this browser keeps.
  const keep = /\n( *if \(isActive && t && t\.text && !t\.rec[^\n]*)\n/.exec(APP);
  const kept = (t, isActive) => { const c = { t, isActive, out: [], recordTurn: (role, text) => c.out.push([role, text]) }; vm.createContext(c); vm.runInContext(keep ? keep[1] : "", c); return c.out.length; };
  check("the text of a turn without a response is kept", kept({ text: "Đã gửi" }, true) === 1);
  check("not twice, not for another chat, not after an error or Stop", kept({ text: "a", rec: {} }, true) + kept({ text: "a" }, false) + kept({ text: "a", errored: true }, true) + kept({ text: "a", cancelPending: true }, true) === 0);
  process.exit(failed ? 1 : 0);
})();
