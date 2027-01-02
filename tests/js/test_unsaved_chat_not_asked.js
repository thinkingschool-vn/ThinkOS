/* A chat started here has an id before the server has heard of it. Nothing asks the server about it until then.

       node tests/js/test_unsaved_chat_not_asked.js

   Work given from Today opens the Chat page while its first message is on its way: the page asked for the chat's details
   and pins and got 404. app.js says which chat that is (JavisSessions.unsaved), until the first answer about it. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
let failed = 0;
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || more === undefined ? "" : "  -> " + JSON.stringify(more))); if (!ok) failed++; };
const cut = (src, from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); if (a < 0 || b < 0) throw new Error("no longer there: " + from); return src.slice(a, b + to.length); };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };

(async () => {
  const APP = read("app.js"), SESS = read("sessions-ui.js"), asked = [], on = {};
  const doc = makeDocument();
  doc.readyState = "complete";
  doc.body.innerHTML = '<div id="chatArea"></div>';
  const box = { console, Promise, JSON, Object, Array, String, Number, FormData, encodeURIComponent, document: doc, setTimeout, clearTimeout, t: (k) => k, ic: () => "",
    matchMedia: () => ({ matches: false }), addEventListener(n, f) { on[n] = f; }, MutationObserver: class { observe() {} },
    fetch: async (url) => { asked.push(url); return { ok: true, json: async () => ({ title: "Giá thuê", project_id: "p", pins: [], model: { main: {}, providers: [] } }) }; } };
  box.window = box;
  vm.createContext(box);
  // app.js: the id made for a first message, and a frame of the server about it.
  vm.runInContext(`var savedSessionId = null; ${cut(APP, "let _unsavedSid = null;", ";").replace("let", "var")}
    var newSid = () => "new1", _veLai = (id) => { ${cut(APP, "    savedSessionId = id;          // lượt gửi", "_unsavedSid = null;")} };
    var __mint = () => { ${cut(APP, "    savedSessionId = newSid();", "_unsavedSid = savedSessionId;")} };
    var __frame = (data) => { ${cut(APP, "  const sid = data.session_id || null;", "const isActive")} = 0; };
    window.JavisSessions = { brain: () => "brain", current: () => savedSessionId, ${cut(APP, "unsaved: () =>", "savedSessionId")} };
    window.JavisChatPinHost = { sid: () => savedSessionId };`, box);
  vm.runInContext(read("chat-pins.js"), box, { filename: "chat-pins.js" });
  vm.runInContext(read("model-picker.js"), box, { filename: "model-picker.js" });
  vm.runInContext(`(function () { var currentId = () => savedSessionId, curProject = () => "q", mainProject = () => "q", partnersPageOnScreen = () => false;
    ${cut(SESS, "  var phienProj = ", "\n")}
    ${cut(SESS, "  async function duAnCuaLuot() {", "\n  }\n")}
    window.__project = async () => [await duAnCuaLuot(), phienProj.title]; })();`, box);
  await settle();
  const details = () => asked.filter((u) => /^\/sessions\//.test(u));
  const all = async () => { asked.length = 0; await box.JavisChatPins.reload(); await on["javis:sessions-changed"]({ detail: {} }); const p = await box.__project(); await settle(); return p; };

  box.__mint();
  const project = await all();
  check("no row yet: nobody asks for its details or its pins", box.JavisSessions.unsaved() && details().length === 0, details());
  check("... the project shown is the one its first message goes into", project[0] === "q", project);
  box.__frame({ session_id: "other" });
  check("a frame of another chat changes nothing", box.JavisSessions.unsaved());
  box.__frame({ session_id: "new1" });
  const after = await all();
  check("the server has answered about it: details and pins are asked for", !box.JavisSessions.unsaved()
    && ["/sessions/new1/pins", "/sessions/new1/meta"].every((u) => details().includes(u)), details());
  check("... and its title is there: the first answer was not kept as 'nothing'", after.join() === "p,Giá thuê", after);
  box.__mint(); box._veLai("old");
  check("a chat opened from the list is one the server has", !box.JavisSessions.unsaved() && (await all(), details().length >= 3), details());

  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
