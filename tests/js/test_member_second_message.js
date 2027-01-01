/* A staff account's second message while an answer runs stays in the box, with the reason.

       node tests/js/test_member_second_message.js

   A staff account cannot add to a running answer (server/member_chat.py ACTIONS). The composer sent it all the same: the
   server refused it and the text was lost. The owner's chat still takes a message in the middle. */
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
(async () => {
  await check("the words, in both languages", () => {
    assert.equal(vi["app.wait_for_answer"], "Chờ câu trả lời này xong rồi gửi tiếp.");
    assert.equal(en["app.wait_for_answer"], "Wait for this answer, then send it.");
  });
  function waits(member, running, input, over) {
    const notes = [], box = { value: input };
    const fn = new Function("window", "turns", "savedSessionId", "_tuGiong", "handsFree", "chatInput", "ghiChuThoang",
      cut("function memberMustWait(msg) {") + "\nreturn memberMustWait;")(
      { t: (k) => vi[k], JavisAccount: { member: () => member } }, { s: { running } }, "s", (over || {}).mic || false, (over || {}).call || false, box, (t) => notes.push(t));
    return [fn("câu hai"), box.value, notes];
  }
  await check("a member's second message stays in the box with the reason", () => {
    assert.deepEqual(waits(true, true, "câu hai"), [true, "câu hai", [vi["app.wait_for_answer"]]]);
    assert.deepEqual(waits(true, true, ""), [true, "câu hai", [vi["app.wait_for_answer"]]], "one that came from a button");
    assert.deepEqual(waits(true, false, "câu hai"), [false, "câu hai", []]);
  });
  await check("the owner still adds to a running answer, and the microphone is as before", () => {
    assert.equal(waits(false, true, "câu hai")[0], false);
    assert.equal(waits(true, true, "câu hai", { mic: true })[0], false);
    assert.equal(waits(true, true, "câu hai", { call: true })[0], false);
  });
  await check("asked before anything of the message is used up", () => {
    const send = app.slice(app.indexOf("\nfunction sendMessage("));
    const at = send.indexOf("if (memberMustWait(msg)) return;");
    assert.ok(at > 0 && at < send.indexOf("window.JavisQuote.ghep(") && at < send.indexOf("guiBoSung(msg"));
  });
  console.log(failed ? failed + " FAILED" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
