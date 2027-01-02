/* A staff account that is paused (the app that manages people is off) reads why, and its page goes on by itself.

       node tests/js/test_member_paused.js

   Its socket is refused, which looked like a lost connection: "reconnecting" for ever. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");
const app = read("app.js"), vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); } catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
function cut(head) {
  const from = app.indexOf(head), to = app.indexOf("\n}\n", from);
  assert.ok(from >= 0 && to > from, "not found in app.js: " + head);
  return app.slice(from, to + 3);
}
const sleep = () => new Promise((r) => setImmediate(r));

function world(answers) {
  const w = { shown: [], timers: [], sockets: 0, reloads: 0, signIn: 0, last: 0 };
  const deps = {
    _fetchAuthStatus: async () => (answers.length > 1 ? answers.shift() : answers[0]),
    showActivity: (html) => w.shown.push(html), hideActivity: () => w.shown.push(""),
    Icons: { warn: (s) => s }, chatInput: { value: "" }, location: { reload: () => { w.reloads++; } },
    setTimeout: (fn, ms) => { const id = ++w.last; w.timers.push([fn, ms, id]); return id; }, clearTimeout: (id) => { w.timers = w.timers.filter((t) => t[2] !== id); },
    WebSocket: Object.assign(function () { w.sockets++; this.readyState = 0; this.close = () => {}; }, { OPEN: 1, CONNECTING: 0 }),
    activityEl: null, window: { t: (k) => vi[k] || k, JavisI18n: { ready: () => true }, location: null }, _ghiDut: () => {}, runActions: () => {}, turn: { wsDown: () => {} },
    initAuthGate: async () => { w.signIn++; }, document: { getElementById: () => null }, authOverlay: null, WS_URL: "ws://x", WS_MO_MS: 1,
    handleMessage: () => {},
  };
  const src = "let ws = null, _wsLastFrameAt, _wsPingAt, _wsMoLuc = 0, _loginCheckAt = 0, _authedThisPage = true, _dutMangTimer = null, _dangBaoDutMang = false;\n"
    + "const PAUSE_LOOK_MS = 60000; let _accountPaused = false;\n"
    + ["function connect() {", "async function _checkLoginAfterRefusal() {", "function _pauseAccount() {", "function _sayPaused() {", "async function _lookIfStillPaused() {", "function _sayOffline() {", "function baoDutMang(dut) {"].map(cut).join("\n")
    + "\nreturn { connect, refused: _checkLoginAfterRefusal, lost: baoDutMang, close: () => { ws.readyState = 3; ws.onclose({ code: 1006 }); }, paused: () => _accountPaused, chatInput };";
  Object.assign(w, new Function(...Object.keys(deps), src)(...Object.values(deps)));
  w.run = async (ms) => { const due = w.timers.filter((t) => t[1] === ms); w.timers = w.timers.filter((t) => t[1] !== ms); due.forEach((t) => t[0]()); await sleep(); await sleep(); };
  return w;
}
const PAUSED = { auth_required: true, authed: true, paused: true }, OPEN = { auth_required: true, authed: true, paused: false };

(async () => {
  await check("the words, in both languages", () => {
    assert.equal(vi["app.account_paused"], "ThinkOS đang tạm dừng cho tài khoản của bạn. Nhờ chủ máy bật lại.");
    assert.equal(en["app.account_paused"], "ThinkOS is paused for your account. Ask the owner to turn it on again.");
  });
  await check("a paused account reads why, and the page stops knocking", async () => {
    const w = world([PAUSED]);
    w.connect(); w.close(); await sleep(); await sleep();
    assert.equal(w.shown.at(-1), vi["app.account_paused"]);
    await w.run(3000); await w.run(2500);
    assert.equal(w.sockets, 1, "no second socket");
    assert.ok(!w.shown.includes(vi["app.ws_mat_ket_noi"]), "never the words of a lost connection");
  });
  await check("... also when the refusal came before the words", () => {
    assert.match(app, /addEventListener\("javis:i18n", \(\) => \{ if \(_accountPaused\) _sayPaused\(\); \}\)/);
  });
  await check("... looks once a minute, and goes on by itself when it is back", async () => {
    const w = world([PAUSED, PAUSED, null, OPEN]);
    w.connect(); w.close(); await sleep(); await sleep();
    await w.run(60000); assert.equal(w.reloads, 0);
    await w.run(60000); assert.equal(w.reloads, 0, "no answer is not an answer");
    await w.run(60000); assert.equal(w.reloads, 1); assert.equal(w.paused(), false);
  });
  await check("... without taking away a message somebody is typing", async () => {
    const w = world([PAUSED, OPEN]);
    w.connect(); w.close(); await sleep(); await sleep();
    w.chatInput.value = "nháp"; const before = w.sockets;
    await w.run(60000);
    assert.deepEqual([w.reloads, w.sockets, w.chatInput.value], [0, before + 1, "nháp"]);
  });
  await check("a connection that is really lost keeps its words and keeps trying", async () => {
    const w = world([null]);
    w.connect(); w.close(); await sleep(); await sleep();
    await w.run(2500); assert.equal(w.shown.at(-1), vi["app.ws_mat_ket_noi"]);
    await w.run(3000); assert.equal(w.sockets, 2);
  });
  await check("a locked account gets the sign-in form, as before", async () => {
    const w = world([{ auth_required: true, authed: false, paused: false }]);
    w.connect(); w.close(); await sleep(); await sleep();
    assert.deepEqual([w.signIn, w.paused()], [1, false]);
  });

  await check("a message sent meanwhile stays in the box", () => {
    const send = app.slice(app.indexOf("\nfunction sendMessage("));
    assert.ok(/if \(_accountPaused\) \{[^}]*chatInput\.value = msg/.test(send));
  });
  console.log(failed ? failed + " FAILED" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
