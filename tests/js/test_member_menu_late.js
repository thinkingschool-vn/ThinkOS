/* 2026-12-27: the pages the server opens for a member (Chatbot, Partners, Tasks) are known one answer after the menu
   is drawn. What that late answer has to put right, run with console.js's own code:

       node tests/js/test_member_menu_late.js

   - the menu is drawn again with the new page in it, and the page on screen stays (2027-01-01: sections do not fold,
     so there is no group to unfold any more);
   - a link to one of these pages (#p=tasks, #task=...) says "loading" and then opens the page; a page that stays the
     owner's still says so;
   - a right given or taken while its page is open redraws the page. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const src = fs.readFileSync(path.resolve(__dirname, "../../dashboard/console.js"), "utf8");
const cut = (from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return src.slice(a, b); };

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

function page({ active = "chat", refused = "" }) {
  let extra = [];
  const el = { innerHTML: "", querySelector: () => null }, went = [], drawn = [], pages = [];
  const nav = { active, i18nTick: 0, go(id) { went.push(id); this.active = id; } };
  const answers = {};
  const ctx = { console, OWNER_ONLY_PAGE: "owner-only", esc: String, ic: () => "", body: () => el,
    Alpine: { store: () => nav }, renderPage: (id) => pages.push(id), _railTick() { nav.i18nTick++; },
    pageOpen: (id) => id === "chat" || id === "account" || extra.includes(id),
    fetch: async (url) => ({ ok: true, json: async () => (url.includes("background") ? { shown: answers.tasks }
      : url.includes("agents") ? { agents: answers.workspace ? [1] : [] } : { accounts: [] }) }) };
  ctx.window = { t: (k) => k, JavisAccount: { ready: Promise.resolve({ member: true }) }, JavisRailLayout: { setMemberExtra: (x) => { extra = x; } },
    JavisMemberBackground: { refresh: () => drawn.push(1) } };
  vm.createContext(ctx);
  vm.runInContext(cut("  const _memberHas = {};", "  // Its rights can change while it is signed in") + cut("  function renderOwnerOnly(el) {", "  // ---- The page the app opens on")
    + "\nlet _waitPage = ''; const startOver = () => false;"   // a saved page: tests/js/test_start_page.js
    + `\n_refusedPage = ${JSON.stringify(refused)};`
    + "\nthis.load = loadMemberPages; this.refusedLine = renderOwnerOnly;", ctx);
  return { nav, extra: () => extra.join(), el, went, drawn, pages, refusedLine: () => ctx.refusedLine(el), load: (has) => { Object.assign(answers, has); return ctx.load(); } };
}

(async () => {
  await check("the menu is drawn again with Tasks once the right is known, also when it comes later", async () => {
    const p = page({});
    await p.load({});
    assert.deepEqual([p.extra(), p.nav.i18nTick], ["", 1], "nothing yet");
    await p.load({ tasks: true });
    assert.deepEqual([p.extra(), p.nav.i18nTick], ["tasks", 2]);
  });
  await check("... and the page on screen stays", async () => {
    for (const active of ["chat", "account"]) {
      const p = page({ active });
      await p.load({ tasks: true });
      assert.deepEqual([p.nav.active, p.went, p.pages], [active, [], []]);
    }
  });
  await check("a link to Tasks waits for the answer, then opens the page", async () => {
    const p = page({ active: "owner-only", refused: "tasks" });
    p.refusedLine();
    assert.ok(p.el.innerHTML.includes("common.loading") && !p.el.innerHTML.includes("rail.owner_only"));
    await p.load({ tasks: true });
    assert.deepEqual(p.went, ["tasks"]);
  });
  await check("a page that stays the owner's says so once the answer is in", async () => {
    for (const refused of ["tasks", "settings"]) {
      const p = page({ active: "owner-only", refused });
      p.refusedLine();
      await p.load({ workspace: true });
      assert.deepEqual(p.went, []);
      assert.ok(p.el.innerHTML.includes("rail.owner_only"), refused);
    }
  });
  await check("a right taken or given back while Tasks is open redraws it, an unchanged one does not", async () => {
    const p = page({});
    await p.load({ tasks: true });
    p.nav.active = "tasks";
    await p.load({ tasks: true });
    assert.equal(p.drawn.length, 0);
    await p.load({ tasks: false });
    assert.equal(p.drawn.length, 1);
    await p.load({ tasks: true });
    assert.deepEqual([p.drawn.length, p.pages], [1, ["tasks"]], "given back: drawn from the start");
  });
  await check("the owner-only line is not drawn again under a finger on its button", async () => {
    const p = page({ active: "owner-only", refused: "settings" });
    await p.load({});
    p.el.innerHTML = "as it was";
    await p.load({});
    assert.equal(p.el.innerHTML, "as it was");
  });
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
})();
