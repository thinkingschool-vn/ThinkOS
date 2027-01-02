/* On a phone one Back closes one layer: the top one (dashboard/file-editor.js, chat-render.js, models-panel.js).

       node tests/js/test_one_back_one_layer.js

   Each layer puts a step of its own in the history. The file editor and the picture viewer closed at ANY popstate, so a
   Back that closed the notices panel above an open file closed the file too and left the file's step behind: the next
   Back did nothing. Runs the real files with a history that behaves as a browser's (_history.js). */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const makeDocument = require("./_dom.js");
const fakeHistory = require("./_history.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8").replace(/\r\n/g, "\n");
let failed = 0;
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || more === undefined ? "" : "  -> " + JSON.stringify(more))); if (!ok) failed++; };
const cut = (src, from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); if (a < 0 || b < 0) throw new Error("no longer there: " + from); return src.slice(a, b + to.length); };

// One page on a phone. `left`: the state of the history entry the page was reloaded on.
function load(left) {
  const doc = makeDocument(), pops = [];
  doc.head = doc.body.appendChild(doc.createElement("div"));
  const h = fakeHistory((state) => { let stop = false; for (const f of pops.slice()) { f({ state, stopImmediatePropagation() { stop = true; } }); if (stop) break; } });
  if (left) h.history.pushState(left);
  const box = { console, Promise, JSON, Object, Array, String, Number, Date, Math, RegExp, encodeURIComponent, document: doc, history: h.history, setTimeout: h.setTimeout, clearTimeout() {},
    navigator: { platform: "iPhone" }, innerWidth: 390, innerHeight: 800, t: (k) => k, ic: (n) => `<i data-i="${n}"></i>`, localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: true, addEventListener() {} }), addEventListener(n, f) { if (n === "popstate") pops.push(f); }, removeEventListener() {},
    fetch: () => new Promise(() => {}), JavisAccount: { member: () => true, ready: new Promise(() => {}) }, Alpine: { effect() {}, nextTick: (f) => f() } };
  box.window = box;
  vm.createContext(box);
  ["rail-layout.js", "nav-map.js", "ui-kit.js", "app-shell.js"].forEach((f) => vm.runInContext(read(f), box, { filename: f }));
  vm.runInContext(read("file-editor.js"), box, { filename: "file-editor.js" });
  // The picture viewer's own open, close and Back, without its drawing.
  const R = read("chat-render.js");
  vm.runInContext(`(function () {
    var _lb = null, _lbUrl = "", _lbTen = "", _lbDs = [], _lbI = 0, _lbChuyen = null, _lbTep = null, _lbDayLichSu = false;
    ${cut(R, "  function _goLopPhu() {", "\n  }\n")}
    ${cut(R, "  function dongLightbox() {", "\n  }\n")}
    window.__pic = { open: function () { _goLopPhu(); _lb = document.body.appendChild(document.createElement("div"));
      ${cut(R, "    if (!_lbDayLichSu) {", "\n    }\n")} }, close: dongLightbox, isOpen: function () { return !!_lb; } };
    ${cut(R, '    window.addEventListener("popstate", function (', "\n    });")}
  })();`, box);
  const bell = { open: false, show() { bell.open = true; bell.out = box.JavisShell.backCloses(bell.hide); }, hide() { if (!bell.open) return; bell.open = false; bell.out(); } };
  const file = () => !!doc.querySelector(".jvfe-modal.open");
  return { h, box, bell, file, pic: box.__pic, edit: () => box.JavisFileEditor.open("a.md"), shut: () => doc.querySelector(".jvfe-modal").fire("click"),
    now: () => [bell.open && "bell", file() && "file", box.__pic.isOpen() && "picture"].filter(Boolean).join() };
}

let p = load();
p.edit(); p.bell.show();
check("a file under the notices: two layers, two steps", p.now() === "bell,file" && p.h.depth() === 2, [p.now(), p.h.depth()]);
p.h.back();
check("Back closes the notices, the file stays", p.now() === "file" && p.h.depth() === 1, [p.now(), p.h.depth()]);
p.h.back();
check("the next Back closes the file and leaves no step", p.now() === "" && p.h.depth() === 0 && !p.h.left(), [p.now(), p.h.depth()]);

p = load(); p.edit(); p.bell.show(); p.bell.hide(); p.h.settle();
check("the notices closed with their button: the file stays", p.now() === "file" && p.h.depth() === 1, [p.now(), p.h.depth()]);
p.shut(); p.h.settle();
check("the file closed with its button: no step is left", p.now() === "" && p.h.depth() === 0, [p.now(), p.h.depth()]);

p = load(); p.bell.show(); p.edit(); p.h.back();
check("a file above the notices: Back closes the file only", p.now() === "bell" && p.h.depth() === 1, [p.now(), p.h.depth()]);

p = load(); p.pic.open(); p.bell.show(); p.h.back();
check("a picture under the notices: Back closes the notices only", p.now() === "picture", p.now());
p.h.back();
check("... then the picture", p.now() === "" && p.h.depth() === 0, [p.now(), p.h.depth()]);

p = load(); p.edit(); p.pic.open(); p.h.back();
check("a picture above a file: Back closes the picture only", p.now() === "file" && p.h.depth() === 1, [p.now(), p.h.depth()]);
p.pic.open(); p.pic.close(); p.h.settle();
check("... and so does its button", p.now() === "file" && p.h.depth() === 1, [p.now(), p.h.depth()]);
p.h.back();
check("... then Back closes the file", p.now() === "" && p.h.depth() === 0, [p.now(), p.h.depth()]);

// The page was reloaded with the layer open: its step is still in the history, the layer is not.
for (const [name, state, open] of [["file", { jvfe: 1 }, (q) => q.edit()], ["picture", { jvlb: 1 }, (q) => q.pic.open()]]) {
  p = load(state); open(p); p.h.back();
  check("after a reload on the " + name + "'s step, one Back still closes it", p.now() === "" && p.h.depth() === 0, [p.now(), p.h.depth()]);
}

// The popup of the AI tab already leaves its step to the layer above; after a reload it takes over the old one.
const M = read("models-panel.js");
{
  const h = fakeHistory(() => {});
  h.history.pushState({ jvmp: 1 });
  const push = new Function("root", "phone", "var step = false, skip = 0;" + cut(M, "  function pushStep() {", "\n  }\n") + "pushStep(); return step;");
  check("the AI tab's popup takes over a step left by a reload", push({ history: h.history }, () => true) === true && h.depth() === 1, h.depth());
}
check("... and ignores a Back that ends on its own step", /ev\.state && ev\.state\.jvmp/.test(M));

console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
process.exit(failed ? 1 : 0);
