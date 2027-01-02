// What the marks of the menu ask the server (dashboard/rail-unread.js): one request per refresh of the owner's marks,
// however many events came, and never the groups of a staff account. That account asks for its groups and nothing of the
// owner's.
//
//     python tests/run.py --js rail_unread_requests -v
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/rail-unread.js"), "utf8");

// Timers wait for `later()`; the once-a-minute one runs with `minute()`.
function page(member) {
  const asked = [], on = {}, store = { unread: {}, active: "today", groupUnread: 0 };
  let timers = [], each = null, id = 0;
  const listen = (n, f) => { (on[n] = on[n] || []).push(f); };
  const win = { addEventListener: listen, Alpine: { store: () => store }, JavisAccount: { member: () => member },
    JavisRailLayout: { memberPage: () => member, unreadTotal: () => 3 }, JavisReloadMemberMenu() {} };
  const doc = { addEventListener: listen, visibilityState: "visible" };
  const fetch = (url) => { asked.push(url.split("?")[0]); return Promise.resolve({ ok: true, json: async () => (url.startsWith("/me/") ? { teams: [{}] } : { teams: 1 }) }); };
  vm.runInNewContext(src, { window: win, document: doc, fetch, encodeURIComponent,
    setTimeout: (f) => { timers.push({ f, id: ++id }); return id; }, clearTimeout: (x) => { timers = timers.filter((t) => t.id !== x); },
    setInterval: (f) => { each = f; } });
  const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };
  return { win, store, asked: () => asked.splice(0), fire: (n, detail) => (on[n] || []).forEach((f) => f({ detail })),
    later: async () => { timers.splice(0).forEach((t) => t.f()); await settle(); }, minute: async () => { each(); await settle(); } };
}
const TEAM_EVENTS = ["team_message", "team_changed", "team_state", "team_resync", "team_replies"];
const checks = {
  "the owner: one request when the page opens": async () => {
    const p = page(false);
    await p.later();
    assert.deepEqual(p.asked(), ["/rail/summary"]);
    assert.equal(p.store.unread.teams, true);
  },
  "the owner: many events, one request, and never the groups of staff": async () => {
    const p = page(false);
    await p.later(); p.asked();
    TEAM_EVENTS.forEach((type) => p.fire("javis:team-event", { type, team_id: "tm_1" }));
    ["javis:session-read", "javis:agent-read", "javis:chat-activity"].forEach((n) => p.fire(n));
    await p.later();
    assert.deepEqual(p.asked(), ["/rail/summary"]);
    await p.minute();
    assert.deepEqual(p.asked(), ["/rail/summary"]);
  },
  "two refreshes at once: the second waits for none and asks nothing": async () => {
    const p = page(false);
    p.win.JavisRailUnread.refresh(); p.win.JavisRailUnread.refresh();
    assert.deepEqual(p.asked(), ["/rail/summary"]);
  },
  "a staff account: its groups once for many events, nothing of the owner's": async () => {
    const p = page(true);
    await p.later(); await p.minute();
    assert.deepEqual(p.asked(), []);
    TEAM_EVENTS.forEach((type) => p.fire("javis:team-event", { type, team_id: "tm_1" }));
    await p.later();
    assert.deepEqual(p.asked(), ["/me/teams"]);
    assert.equal(p.store.groupUnread, 3);
  },
};
(async () => {
  let failed = 0;
  for (const [name, fn] of Object.entries(checks)) {
    try { await fn(); console.log("ok   " + name); } catch (e) { failed++; console.error("FAIL " + name + ": " + e.message); }
  }
  console.log(failed ? failed + " failed" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
