/* Work given from the Today page opens a new chat with exactly those words (app.js sendNew).

       node tests/js/test_send_new_chat.js

   What is being written in the chat box, its attachments and its quote belong to another message: they are neither sent
   along nor lost. Runs the real sendNew, sendMessage, newChat's reset and clearAttachments of app.js; everything they
   touch besides is a stand-in that does nothing. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const APP = fs.readFileSync(path.join(__dirname, "../../dashboard/app.js"), "utf8").replace(/\r\n/g, "\n");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 500)));
  if (!cond) failed++;
}
function cut(name) {
  const from = APP.indexOf("\nfunction " + name + "("), to = APP.indexOf("\n}\n", from);
  return from < 0 ? "" : APP.slice(from, to + 3);
}
const CODE = ["sendMessage", "sendNew", "clearAttachments", "recordTurn"].map(cut).join("\n");

// A name nobody cares about here: callable, and every property of it is the same again. Its value is never true.
const nothing = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : nothing), apply: () => undefined });

function load({ draft = "", attachments = [], quote = null, paused = false, online = true, slash, cloudRefuses = false } = {}) {
  const sent = [];
  const vars = {
    chatInput: { value: draft, style: {}, focus() {} }, pendingAttachments: attachments, _quote: quote, attachNote: "", _accountPaused: paused,
    ws: { readyState: online ? 1 : 3, send: (m) => sent.push(JSON.parse(m)) }, WebSocket: { OPEN: 1 },
    savedSessionId: "old", turns: {}, convo: [{ role: "user", text: "cũ" }], handsFree: false, _tuGiong: false, voiceMode: "", _choNapLenh: null, _choTaiLen: null,
    _pinWait: null, _partnerCodeLoad: null, _luotDaDung: {}, _gocCongSu: {}, _luotSeq: 0, _sendEpoch: 0, _unacked: [], URL: { revokeObjectURL() {} },
    newSid: () => "new", boiNguCanh: (m) => m, memberMustWait: () => false, escapeHtml: String, tinDocFile: (a, m) => "FILES " + a.map((x) => x.path).join() + " " + m,
    newChat() { vars.savedSessionId = null; vars.convo = []; },
    giuTinKhiDutMang() { vars.chatInput.value = ""; },
    document: { body: { classList: { contains: () => false } } },
    window: { t: (k) => k, JavisQuote: { ghep: (q, m) => "> " + q + "\n" + m }, JavisAsk: { freezeAll() {} },
      JavisSlash: slash && { route: slash, coLenhLa: () => false },
      JavisExecution: { more: () => undefined, skipped: () => null, beforeSend: () => (cloudRefuses ? false : undefined) } },
    JSON, Object, Array, String, Number, Date, Promise, Math, Set, Map, Symbol, undefined, console,
  };
  const scope = new Proxy(vars, { has: () => true, get: (t, k) => (k === Symbol.unscopables ? undefined : k in t ? t[k] : nothing), set: (t, k, v) => { t[k] = v; return true; } });
  const sendNew = new Function("scope", "with (scope) {" + CODE + "\nreturn sendNew; }")(scope);
  return { vars, sent, send: (text) => sendNew(text), words: () => vars.convo.map((x) => x.text).join("|") };
}
const file = (more) => Object.assign({ name: "a.pdf", path: "/tmp/a.pdf", kind: "file", url: "/upload/raw?name=a.pdf", preview: "blob:1" }, more);

let p = load({ draft: "câu đang viết dở", attachments: [file()], quote: { text: "đoạn trích" } });
check("taken: a new chat with exactly these words", p.send("Tóm tắt email") === true && p.words() === "Tóm tắt email" && p.vars.savedSessionId === "new", [p.words(), p.vars.savedSessionId]);
check("no file of the other draft goes along, in the bubble or to the AI", p.vars.convo[0].atts.length === 0 && !JSON.stringify(p.sent).includes("FILES") && !JSON.stringify(p.sent).includes("a.pdf"), p.sent);
check("nor its quote", !JSON.stringify(p.sent).includes("đoạn trích") && !p.words().includes("đoạn trích"));
check("the draft, its file and its quote are back in the box", p.vars.chatInput.value === "câu đang viết dở" && p.vars.pendingAttachments.length === 1
  && p.vars.pendingAttachments[0].path === "/tmp/a.pdf" && p.vars._quote.text === "đoạn trích", [p.vars.chatInput.value, p.vars.pendingAttachments, p.vars._quote]);

p = load({ attachments: [file({ path: "", failed: true })] });
check("a file of the other draft that failed to upload does not hold it back", p.send("Việc") === true && p.words() === "Việc" && p.vars.pendingAttachments.length === 1);
p = load({ attachments: [file({ path: "", uploading: true, xong: new Promise(() => {}) })] });
check("nor one that is still uploading", p.send("Việc") === true && p.words() === "Việc" && p.vars.pendingAttachments[0].uploading === true);

p = load({ paused: true, draft: "nháp" });
check("a paused account: not taken, the draft is not overwritten, the open chat stays", p.send("Việc") === false && p.vars.chatInput.value === "nháp" && p.vars.savedSessionId === "old" && p.sent.length === 0);
p = load({ online: false, draft: "nháp" });
check("no connection: not taken, nothing is queued behind the person's back", p.send("Việc") === false && p.vars.chatInput.value === "nháp" && p.vars.savedSessionId === "old");
p = load({ cloudRefuses: true, draft: "nháp", attachments: [file()] });
check("refused on the way: not taken, and the box is as it was", p.send("Việc") === false && p.vars.chatInput.value === "nháp" && p.vars.pendingAttachments.length === 1 && p.sent.length === 0);
p = load({ slash: () => ({ type: "session", cmd: "new" }) });
check("words that look like a command are words", p.send("/new báo cáo") === true && p.words() === "/new báo cáo", p.words());

check("the Today page finds it", /JavisChatApi = \{[\s\S]*?sendNew: sendNew,[\s\S]*?\};/.test(APP));
process.exit(failed ? 1 : 0);
