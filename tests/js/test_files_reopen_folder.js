/* The Files page opens the folder that was open when it was left (2027-01-01: Files and the graph are neighbouring tabs).

       node tests/js/test_files_reopen_folder.js

   Runs the real renderFiles of console.js against a stand-in server; the elements are stand-ins that only hold state. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const CON = fs.readFileSync(path.resolve(__dirname, "../../dashboard/console.js"), "utf8").replace(/\r\n/g, "\n");

let failed = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) failed++;
}
const cut = (from, to) => { const a = CON.indexOf(from), b = CON.indexOf(to, a); if (a < 0 || b < 0) throw new Error("gone: " + from); return CON.slice(a, b); };
const tick = () => new Promise((r) => setTimeout(r, 5));

function element() {
  const kids = {};
  return { innerHTML: "", value: "", style: {}, dataset: {}, isConnected: true, firstChild: {}, textContent: "",
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    querySelector(q) { return q.includes("fm-target") ? null : (kids[q] = kids[q] || element()); }, querySelectorAll: () => [],
    appendChild() {}, append() {}, replaceChildren() {}, setAttribute() {}, addEventListener() {}, insertAdjacentHTML() {} };
}

// folders: brain -> the folders that exist. `down`: the server answers with an error for these.
function files(folders, down = []) {
  const asked = [], page = { brain: "A" };
  const ctx = { console, setTimeout, clearTimeout, encodeURIComponent, Promise, isMember: () => false,
    document: { body: element(), createElement: element, getElementById: () => null, addEventListener() {} },
    fbrain: () => page.brain, esc: String, ic: () => "",
    fetch: async (url) => {
      const u = new URL(url, "http://x"), b = u.searchParams.get("brain"), p = u.searchParams.get("path");
      if (u.pathname !== "/files/list") return { ok: true, status: 200, json: async () => ({ items: [], files: [] }) };
      asked.push(b + ":" + p);
      if (down.includes(p)) return { ok: false, status: 400, json: async () => ({ error: "no" }) };
      const at = p === null ? "home" + b : folders[b].concat("home" + b).includes(p) ? p : "";
      // As server/main.py files_list: a path that is not there opens the nearest folder above it and names what is missing.
      return { ok: true, status: 200, json: async () => ({ path: at, home: "home" + b, parent: null, root: "r", items: [], missing: at || p === "" ? "" : p }) };
    } };
  ctx.window = ctx; ctx.t = (k) => k;
  const missing = ["_injectExtraCss", "_fmRoiTrang", "_vtMenu", "_returnNoteEditor", "toast"];
  missing.forEach((n) => { ctx[n] = () => {}; });
  vm.createContext(ctx);
  vm.runInContext(`var disposeFileList = null, _pageLeave = null, X_ICON = "", WARN_ICON = "", VT_TEXT_EXTS = [], VT_IMG_EXTS = [], VT_FRAME_EXTS = [], VT_DOC_EXTS = [], VT_VIDEO_EXTS = [];
    ${cut("  let _fmPending = null;", "\n")}
    ${CON.includes("  let _fmLast = null;") ? cut("  let _fmLast = null;", "\n") : "var _fmLast = null;"}
    ${cut("  async function renderFiles(el) {", "\n  }\n")}
    }
    this.open = (pend) => { if (pend) _fmPending = pend; const el = this.makeEl(); this.el = el; return renderFiles(el); };
    this.last = () => _fmLast; this.brainChanged = () => { _fmLast = null; };`, Object.assign(ctx, { makeEl: element }));
  return { page, asked, ctx,
    async open(pend) { asked.length = 0; await ctx.open(pend); await tick(); await tick(); return asked.slice(); },
    async go(target) { ctx.el.querySelector(target).onclick(); await tick(); } };
}

(async () => {
  let f = files({ A: ["homeA/notes", "homeA/x"], B: ["homeB/notes"] });
  check("the first visit opens the brain", (await f.open()).join() === "A:null", f.asked);
  await f.open({ dir: "notes", file: "" });
  check("coming back opens the folder that was open", (await f.open()).join() === "A:homeA/notes", f.asked);
  check("... again and again", (await f.open()).join() === "A:homeA/notes", f.asked);
  const link = await f.open({ dir: "x", file: "" });
  check("a link still wins, and is then the folder to come back to", link.join() === "A:null,A:homeA/x" && (await f.open()).join() === "A:homeA/x", link);
  await f.go("#fmHome");
  check("going home is remembered too", (await f.open()).join() === "A:homeA", f.asked);

  await f.open({ dir: "notes", file: "" });
  f.page.brain = "B";
  check("another brain starts at its root", (await f.open()).join() === "B:null", f.asked);

  const gone = files({ A: [] });
  await gone.open(); vm.runInContext('_fmLast = { brain: "A", path: "homeA/notes" };', gone.ctx);
  const asked = await gone.open();
  check("a folder that is gone falls back to the brain", asked.join() === "A:homeA/notes,A:null", asked);
  check("... with no message about it", gone.ctx.el.querySelector("#fmMiss").innerHTML === "");
  const err = files({ A: ["homeA/notes"] }, ["homeA/notes"]);
  await err.open(); vm.runInContext('_fmLast = { brain: "A", path: "homeA/notes" };', err.ctx);
  const e = await err.open();
  check("a folder the server refuses falls back as well", e.join() === "A:homeA/notes,A:null" && !/var\(--red\)/.test(err.ctx.el.querySelector("#fmList").innerHTML), e);

  const change = cut('    if (gs) gs.addEventListener("change", () => {', 'if (active !== "home") renderPage(active);');
  check("changing the brain forgets the folder before the page is drawn again", /_fmLast = null;/.test(change));
  check("it is kept in memory only", !/Storage[^\n]*_fmLast|_fmLast[^\n]*Storage/.test(CON));
  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
