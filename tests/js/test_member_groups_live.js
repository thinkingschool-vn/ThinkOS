/* The Groups page while things happen at once: messages that come in any order, a lost connection, two groups, a slow
   answer, a scrolled page (dashboard/member-groups.js, member-groups-log.js, member-groups-write.js, 2027-01-02).

       node tests/js/test_member_groups_live.js */
"use strict";
const { assert, vi, t, L, range, settle, NOW, said, own, group, PEOPLE, AGENTS, open, inGroup, check, run } = require("./_groups_page.js");

const many = (a, b) => range(a, b).map((i) => said(i));
const shown = (p) => p.$$(".gchat-msg").map((e) => Number(/tin (\d+)/.exec(e.textContent)[1]));
const live = (p, m, id) => p.emit({ type: "team_message", team_id: id || "t1", message: m });
const state = (id, status, more) => ({ type: "team_answers", team_id: "t1", message_id: id, answers: [Object.assign({ slot: 0, agent_name: "Lan", asker_name: "An", mine: true, status, can_stop: status === "running", can_retry: status === "failed" }, more)] });
const running = (id) => own(id, { answers: state(id, "running").answers });
const TWO = () => [group("t1"), group("t2")];
const marks = (p) => p.calls.filter((c) => c.path.endsWith("/read")).map((c) => c.body.message_id);

// ---- nothing goes missing (I1) ----
check("a message that comes while the first page loads is not lost", async () => {
  const p = await open({ msgs: many(1, 3), hold: /messages/ });
  await p.tap('[data-open="t1"]');
  await live(p, said(4));
  await p.arrive();
  assert.deepEqual(shown(p), [1, 2, 3, 4]);
});
check("a message that comes before the gap is read does not hide the gap", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  p.sv.msgs = many(1, 80);
  p.sv.hold = /teams$/;                                  // the list is slow: the message is first
  const back = p.emit({ type: "team_resync" });
  await live(p, said(80));
  await p.arrive(); await back; await settle();
  assert.deepEqual(shown(p), range(1, 80));
});
check("a resync that failed stays owed: a live message does not settle it, and it is tried again by itself", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  p.sv.msgs = many(1, 80);
  p.sv.bad = /messages/;
  await p.emit({ type: "team_resync" });
  await live(p, said(80));
  p.sv.bad = null;
  await p.later();
  assert.deepEqual(shown(p), range(1, 80));
});
check("a message that came live while the gap was read stays, and what came between is fetched", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  let reads = 0;
  Object.defineProperty(p.sv, "msgs", { get: () => many(1, reads++ ? 12 : 9) });      // 10 and 11 were written after the page was
  p.sv.hold = /messages/;
  await p.emit({ type: "team_resync" });
  await live(p, said(12));
  await p.arrive();
  assert.deepEqual(shown(p), range(1, 12));
});
check("a live message that no page ever shows does not make it ask for ever", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  await live(p, said(12));
  const before = p.asked(/messages/);
  await p.emit({ type: "team_resync" });
  assert.ok(p.asked(/messages/) - before <= 3 && shown(p).includes(12));
});
check("nothing is marked read while a part may be missing", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  p.sv.msgs = many(1, 80);
  p.sv.bad = /messages/;
  await p.emit({ type: "team_resync" });
  await live(p, said(80));
  assert.deepEqual(marks(p), [5]);
  p.sv.bad = null;
  await p.later();
  assert.deepEqual(marks(p), [5, 80]);
});

// ---- the state of an answer (I2) ----
check("an answer that is done does not go back to being written when something new comes", async () => {
  const p = await inGroup({ msgs: [own(1)] });
  await p.emit(state(1, "running"));
  p.sv.msgs = [own(1, { answers: state(1, "done").answers })];      // the end of it was missed, the page knows
  await p.emit({ type: "team_resync" });
  assert.equal(p.$(".gchat-ans"), null);
  await live(p, said(2));
  assert.equal(p.$(".gchat-ans"), null);
});
check("the end of an answer was missed and its question is no longer on the newest page: it is read back to", async () => {
  const p = await inGroup({ msgs: [running(1)].concat(many(2, 70)) });
  for (let i = 0; i < 3; i++) await p.tap("[data-older]").catch(() => {});
  assert.ok(p.$(".gchat-ans [data-stop]"));
  p.sv.msgs = [own(1, { answers: state(1, "done").answers })].concat(many(2, 71));
  await p.emit({ type: "team_resync" });
  assert.equal(p.$(".gchat-ans"), null);
  assert.deepEqual(shown(p), range(1, 71));
});
check("... no further than the cap, and what is here stays here", async () => {
  const P = require("../../dashboard/member-groups-model.js"), list = many(1, 2000), asked = [];
  const read = async (before) => { const end = before ? before.id - 1 : 2001; asked.push(end); return { messages: many(Math.max(1, end - 29), end), has_more: end > 30 }; };
  const got = await P.fillGap(list, 2000, await read(null), read, 10, false, 3);
  assert.deepEqual([asked.length, got.messages.length, got.messages[0].id, got.more], [10, 2001, 1, false]);
  asked.length = 0;
  await P.fillGap(list, 2000, await read(null), read, 10, false, 0);
  assert.equal(asked.length, 1, "nothing is waited for: no page more than the gap");
});
check("a frame that came after the page was asked for wins over that page", async () => {
  const p = await inGroup({ msgs: [running(1)] });
  p.sv.hold = /messages/;
  await p.emit({ type: "team_resync" });
  await p.emit(state(1, "done"));
  await p.arrive();
  assert.equal(p.$(".gchat-ans"), null);
});
check("... and the newest frame over an older one", async () => {
  const p = await inGroup({ msgs: [own(1)] });
  await p.emit(state(1, "waiting")); await p.emit(state(1, "running"));
  assert.ok(p.text(".gchat-ans").includes("đang trả lời") && p.$$(".gchat-ans").length === 1);
});

// ---- two groups (I3) ----
check("words written in another group while one is sent stay; the sent ones are gone when one comes back", async () => {
  let done;
  const p = await inGroup({ teams: TWO(), post: () => new Promise((r) => { done = () => r({ ok: true, message_id: 9, created: true, notes: [] }); }) });
  p.type("gửi đi");
  p.$(".gchat-send").click(); await settle();
  await p.tap('[data-open="t2"]');
  p.type("của nhóm hai");
  await p.tap('[data-open="t1"]');
  assert.ok(p.$(".gchat-in").readOnly && p.$(".gchat-send").disabled, "still on its way");
  done(); await settle();
  assert.equal(p.$(".gchat-in").value, "");
  assert.ok(!p.$(".gchat-in").readOnly && !p.$(".gchat-send").disabled);
  await p.tap('[data-open="t2"]');
  assert.equal(p.$(".gchat-in").value, "của nhóm hai");
});
check("a send that fails while another group is open keeps its words", async () => {
  let fail;
  const p = await inGroup({ teams: TWO(), post: () => new Promise((r) => { fail = () => r({ drop: true }); }) });
  p.type("gửi đi");
  p.$(".gchat-send").click(); await settle();
  await p.tap('[data-open="t2"]');
  fail(); await settle();
  assert.ok(!p.text(".gchat-note").includes(vi["mg.err_send"]), "not said in the other group");
  await p.tap('[data-open="t1"]');
  assert.equal(p.$(".gchat-in").value, "gửi đi");
});
check("a late answer of another group is not drawn in this one", async () => {
  const p = await open({ teams: TWO(), msgs: [said(1)], hold: /t1\/messages/ });
  await p.tap('[data-open="t1"]');
  const first = p.sv.held.slice();
  p.sv.hold = null;
  await p.tap('[data-open="t2"]');
  p.sv.msgs = [said(99)];
  first.forEach((r) => r()); await settle();
  assert.deepEqual(shown(p), [1]);
});

check("a group left while it loads asks for nothing more, and its refusal does not close the one open now", async () => {
  const p = await open({ teams: TWO(), msgs: many(1, 90), read: 1, hold: /t1\/messages/ });
  await p.tap('[data-open="t1"]');
  await p.tap('[data-open="t2"]');
  await p.arrive();
  assert.equal(p.asked(/t1\/messages/), 1);
  p.sv.hold = /t1\/messages/;
  await p.tap('[data-open="t1"]');
  await p.tap('[data-open="t2"]');
  p.sv.teams = [group("t2")];
  await p.arrive();
  assert.ok(p.view() === "chat" && p.text("h2").includes("Nhóm t2"));
});

// ---- the place on the screen (I4, I7) ----
check("the keyboard takes room: who was at the end stays at the end, who was not stays there", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  const log = p.box(1000, 600, 400);
  log.clientHeight = 300;
  await p.resize();
  assert.equal(log.scrollTop, 1000);
  p.box(1000, 600, 100).clientHeight = 300;
  await p.resize();
  assert.equal(log.scrollTop, 100);
});
check("scrolled up: nothing is marked read, a button says there is something new and goes there", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  p.box(1000, 300, 0);
  await live(p, said(6));
  assert.deepEqual(marks(p), [5]);
  assert.equal(p.$(".gchat-log").scrollTop, 0);
  assert.ok(p.text("[data-down]").includes(vi["mg.new_below"]));
  await p.tap("[data-down]");
  assert.equal(p.$(".gchat-log").scrollTop, 1000);
  assert.ok(!p.$("[data-down]"));
  assert.deepEqual(marks(p), [5, 6]);
});
check("one's own message goes to the end, wherever one was", async () => {
  const p = await inGroup({ msgs: many(1, 5) });
  p.box(1000, 300, 0);
  await live(p, own(6));
  assert.deepEqual([p.$(".gchat-log").scrollTop, p.$("[data-down]")], [1000, null]);
});
check("older messages come in above and the place stays; they join without a double", async () => {
  const p = await inGroup({ msgs: many(1, 50), read: 50 });
  assert.deepEqual(shown(p), range(21, 50));
  const log = p.box(1000, 300, 200), real = log.insertBefore.bind(log);
  log.insertBefore = (c, n) => { log.scrollHeight = 1700; return real(c, n); };
  await p.tap("[data-older]");
  assert.deepEqual(shown(p), range(1, 50));
  assert.equal(log.scrollTop, 900);
  assert.equal(p.$("[data-older]"), null);
});
check("the New mark stands before the first one not read, not before one's own", async () => {
  const p = await inGroup({ msgs: [said(1), own(2), said(3), said(4)], read: 1 });
  const rows = p.$(".gchat-log").children.map((e) => e.dataset.k);
  assert.equal(rows[rows.indexOf("new") + 1], "m3");
  assert.ok(!(await inGroup({ msgs: many(1, 3), read: 3 })).$(".gchat-day.new"));
});

// ---- a lot that is unread (11) ----
check("more unread than one page: read back to the last one seen, and the mark is right", async () => {
  const p = await inGroup({ msgs: many(1, 90), read: 10 });
  const rows = p.$(".gchat-log").children.map((e) => e.dataset.k);
  assert.equal(rows[rows.indexOf("new") + 1], "m11");
  assert.deepEqual(marks(p), [90]);
});
check("far too many: it says there are older unread ones, and claims none of them", async () => {
  const p = await inGroup({ msgs: many(1, 2000), read: 10 });
  assert.ok(!p.$(".gchat-day.new"));
  assert.equal(p.text("[data-older]"), vi["mg.older_unread"]);
  assert.deepEqual(marks(p), []);
  p.sv.msgs = many(1500, 2000);                            // as if the rest were not that many
  await p.tap("[data-older]"); await p.tap("[data-older]").catch(() => {});
  assert.deepEqual(marks(p), [2000], "once everything unread is there");
});
check("... and one press calls all of them read", async () => {
  const p = await inGroup({ msgs: many(1, 2000), read: 10 });
  assert.equal(p.text("[data-allread]"), vi["mg.mark_read"]);
  p.sv.bad = /\/read/;
  await p.tap("[data-allread]");
  assert.ok(p.$("[data-allread]") && p.text(".gchat-note").includes(vi["mg.err_do"]), "not done: it stays");
  p.sv.bad = null;
  await p.tap("[data-allread]");
  assert.deepEqual(marks(p), [2000, 2000]);
  assert.ok(!p.$("[data-allread]") && p.text("[data-older]") === vi["mg.older"] && !p.$(".gchat-n"));
  await live(p, said(2001));
  assert.equal(marks(p).at(-1), 2001, "and from then on as always");
});
check("a read mark the server keeps refusing is tried less and less often", async () => {
  const p = await open({ msgs: many(1, 3), bad: /\/read/ }), steps = [];
  await p.tap('[data-open="t1"]');
  for (let i = 0; i < 3; i++) { steps.push(Math.max(...p.waits().filter((ms) => ms < 30000))); await p.later(); }
  assert.deepEqual(steps, [2000, 5000, 15000]);
  const before = marks(p).length;
  await live(p, said(4)); await live(p, said(5));
  assert.equal(marks(p).length, before, "what comes meanwhile does not hurry it");
});
check("a read mark that did not arrive is sent again", async () => {
  const p = await open({ msgs: many(1, 3), bad: /\/read/ });
  await p.tap('[data-open="t1"]');
  p.sv.bad = null;
  await p.later();
  assert.deepEqual(marks(p), [3, 3]);
});

// ---- the list and the open group (I6, 1, 3, 6, 10) ----
check("a group asked for while the list loads opens with the newest list", async () => {
  const p = await open({ teams: [group("t2")] });
  p.sv.hold = /teams$/;
  p.page.openGroup("t1");
  p.page.refresh();
  p.sv.teams = TWO();
  await p.arrive();
  assert.ok(p.view() === "chat" && p.text("h2").includes("Nhóm t1"));
});
check("... also before the page is there; one that is not theirs is said in one line", async () => {
  const p = await open({ teams: [group("t2")] });
  p.page.openGroup("gone"); await settle();
  assert.deepEqual([p.view(), p.text(".gchat-said")], ["list", vi["mg.not_found"]]);
  await p.tap('[data-open="t2"]');
  assert.equal(p.text(".gchat-said"), "");
  p.page.leave();
  p.page.openGroup("t2");
  p.page.mount(p.host); await settle();
  assert.equal(p.view(), "chat");
});
check("... and when the list cannot be read it is not opened by surprise later", async () => {
  const p = await open({ teams: [group("t2")] });
  p.sv.bad = /teams$/;
  p.page.openGroup("t1"); await settle();
  assert.equal(p.text(".gchat-said"), vi["mg.not_found"]);
  p.sv.bad = null; p.sv.teams = TWO();
  await p.page.refresh(); await settle();
  assert.equal(p.view(), "list");
});
check("twenty changes at once are one read of the list and one of the group", async () => {
  const p = await inGroup();
  const before = p.calls.length;
  for (let i = 0; i < 20; i++) p.emit({ type: "team_changed", team_id: "t1" });
  await new Promise((r) => setTimeout(r, 20)); await settle();
  assert.deepEqual(p.calls.slice(before).map((c) => c.path), ["/me/teams", "/me/teams/t1"]);
});
check("who is in it and which assistants there are is read again after a change", async () => {
  const p = await inGroup();
  p.sv.detail = { people: PEOPLE.slice(0, 2), agents: [{ ref: "moi", name: "Mới", mine: true }] };
  await p.emit({ type: "team_changed", team_id: "t1" });
  assert.ok(p.text(".gchat-head").includes(t("mg.count", { people: 2, agents: 1 })));
  p.type("@m");
  assert.ok(p.text(".gchat-pop").includes("Mới"));
});
check("people and assistants that could not be read are said, and asked for again on a press", async () => {
  const p = await open({ bad: /t1$/ });
  await p.tap('[data-open="t1"]');
  assert.ok(p.text(".gchat-head").includes(vi["mg.err_detail"]));
  p.sv.bad = null;
  await p.tap("[data-detail]");
  assert.ok(p.text(".gchat-head").includes(t("mg.count", { people: 3, agents: 5 })) && !p.$("[data-detail]"));
});
check("put in while looking from outside: the group opens with its messages and the focus stays in it", async () => {
  const out = { team_id: "t1", name: "Kín", description: "", status: "active", avatar_image: "", business_team_name: "", inside: false, can_manage: true };
  const p = await inGroup({ teams: [out] });
  assert.ok(p.$(".gchat-main").contains(p.doc.activeElement), "opened from outside: the focus is in it too");
  p.sv.teams = [group("t1")];
  await p.emit({ type: "team_changed", team_id: "t1" });
  assert.ok(p.$(".gchat-in") && shown(p).length === 1 && p.$(".gchat-main").contains(p.doc.activeElement));
});
check("taken out: the words written there are dropped, and the focus goes to the line that says so", async () => {
  const p = await inGroup({ teams: TWO() });
  p.type("nháp");
  p.sv.teams = [group("t2")];
  await p.emit({ type: "team_changed", team_id: "t1" });
  assert.equal(p.doc.activeElement, p.$(".gchat-said"));
  p.sv.teams = TWO();
  await p.emit({ type: "team_changed", team_id: "t1" });
  await p.tap('[data-open="t1"]');
  assert.equal(p.$(".gchat-in").value, "");
});
check("after Stop the focus is not lost", async () => {
  const p = await inGroup({ msgs: [running(1)], post: () => ({ ok: true }) });
  await p.tap("[data-stop]");
  await p.emit(state(1, "failed", { can_retry: false }));
  assert.ok(p.$(".gchat-main").contains(p.doc.activeElement));
});
check("after Send the focus is in the box, for the next words", async () => {
  const p = await inGroup();
  p.type("một");
  await p.tap(".gchat-send");
  assert.equal(p.doc.activeElement, p.$(".gchat-in"));
});
check("429 on Try again says the group is full", async () => {
  const p = await inGroup({ msgs: [own(1, { answers: state(1, "failed").answers })], post: () => ({ status: 429, ok: false, error: "x" }) });
  await p.tap("[data-retry]");
  assert.ok(p.text(".gchat-note").includes(vi["mg.full"]));
});
check("two quick presses on New group open one form", async () => {
  const forms = [], p = await open({ may_create: true }, { plug: { openCreate: (o, done) => forms.push(done), openInfo() {} } });
  p.actions.teams(); p.actions.teams(); await settle();
  assert.equal(forms.length, 1);
  p.actions.teams(); await settle();
  assert.equal(forms.length, 2, "closed without a word: it opens again");
});

// ---- writing (I5, 4, 5, 7) ----
check("a long press on the list under @ still picks; leaving the box closes it", async () => {
  const p = await inGroup();
  p.type("@v");
  assert.ok(p.$(".gchat-opt").fire("mousedown").prevented, "the box keeps the focus, so nothing closes the list");
  assert.ok(p.$(".gchat-pop").fire("mousedown").prevented, "its scrollbar too");
  await new Promise((r) => setTimeout(r, 5));
  p.$('[data-pick="1"]').click();
  assert.equal(p.$(".gchat-in").value, "@Viết bài ");
  p.type("@v");
  p.$(".gchat-in").fire("blur"); await new Promise((r) => setTimeout(r, 5));
  assert.ok(p.$(".gchat-pop").hidden);
});
check("@ typed before the people and assistants are there: the list opens when they come", async () => {
  const p = await open({ hold: /t1$/ });
  await p.tap('[data-open="t1"]');
  p.type("@v");
  assert.ok(p.$(".gchat-pop").hidden);
  await p.arrive();
  assert.ok(p.text(".gchat-pop").includes("Viết bài"));
});
check("Enter while a word is still being composed does nothing", async () => {
  const p = await inGroup();
  p.type("tiê");
  p.key("Enter", { isComposing: true }); await settle();
  assert.equal(p.sent().length, 0);
});
check("an @ followed by a space calls nobody: Enter sends", async () => {
  const p = await inGroup();
  p.type("giá @ ");
  p.key("Enter"); await settle();
  assert.deepEqual([p.sent().length, p.sent()[0].text], [1, "giá @"]);
});
check("how far an answer is stands on its own, so the question is not read out again", async () => {
  const p = await inGroup({ msgs: [running(1)] }), question = p.$(".gchat-msg");
  assert.ok(!question.querySelector(".gchat-ans") && p.$(".gchat-ans"));
  await p.emit(state(1, "failed"));
  assert.ok(p.$(".gchat-msg") === question);
});
check("the box names the list only while it is open; the count of unread has words", async () => {
  const p = await inGroup({ teams: [group("t1"), group("t2", { unread: { n: 3, at: 0 } })] }), box = p.$(".gchat-in");
  assert.ok(!box.hasAttribute("aria-controls") && !box.hasAttribute("aria-activedescendant"));
  p.type("@");
  assert.deepEqual([box.getAttribute("aria-controls"), box.getAttribute("aria-haspopup")], ["gchatPop", "listbox"]);
  p.key("Escape");
  assert.ok(!box.hasAttribute("aria-controls"));
  assert.ok(!p.$(".gchat-n").hasAttribute("aria-label") && p.text('[data-open="t2"]').includes(t("mg.unread", { n: 3 })));
});
check("an archived group does not count in the menu", () =>
  assert.equal(L.unreadTotal([group("a", { unread: { n: 2, at: 0 }, status: "archived" }), group("b", { unread: { n: 1, at: 0 } })]), 1));

// ---- files of an answer (K1), another account (9) ----
const FILE = "[bao-cao.pdf](exports/bao-cao.pdf) và [[Ghi chú]] và [ý](notes/y.md) và [web](https://a.example/x) và ![h](attachments/h.png)";
check("a picture in an answer is one of the group's brain; any other file, and what opens another page, is only a name", async () => {
  const p = await inGroup({ teams: [group("t1", { brain: "/brains/Shop" })], msgs: [said(1, { content: FILE, author_kind: "agent", answer_to: "An" })] });
  const links = p.$$(".gchat-ai a").map((a) => a.getAttribute("href"));
  assert.ok(links.includes("https://a.example/x") && !links.some((h) => h.startsWith("#") || h.includes(".pdf")), links.join());
  assert.ok(p.text(".gchat-ai").includes("bao-cao.pdf") && p.text(".gchat-ai").includes("Ghi chú") && p.text(".gchat-ai").includes("ý"));
  assert.ok(p.$(".gchat-ai img").getAttribute("src").includes("brain=%2Fbrains%2FShop"));
});
check("no brain told: a file is only a name, never one of the brain picked at the top", async () => {
  const p = await inGroup({ msgs: [said(1, { content: FILE, author_kind: "agent", answer_to: "An" })] });
  assert.deepEqual(p.$$(".gchat-ai a").map((a) => a.getAttribute("href")), ["https://a.example/x"]);
  assert.ok(p.text(".gchat-ai").includes("bao-cao.pdf") && !p.$(".gchat-ai img"));
});
check("the answer is for another account: everything of this one is dropped and the page loads again", async () => {
  const p = await inGroup({ you: "an" });
  p.type("bí mật");
  p.sv.you = "ha";
  await p.emit({ type: "team_resync" });
  assert.equal(p.reloaded, 1);
  assert.ok(!p.html().includes("tin 1") && !p.html().includes("bí mật"));
  p.sv.you = "an"; p.page.mount(p.host); await settle();
  await p.tap('[data-open="t1"]');
  assert.equal(p.$(".gchat-in").value, "");
});
check("... but not over and over: the second time within a minute it is said, with a button", async () => {
  const p = await inGroup({ you: "an" });
  p.sv.you = "ha";
  await p.emit({ type: "team_resync" });
  p.page.mount(p.host); await settle();
  assert.equal(p.reloaded, 1);
  assert.ok(p.html().includes(vi["mg.err_load"]) && !p.$(".gchat-row"));
  p.$("[data-start-again]").click();
  assert.equal(p.reloaded, 2);
});

run();
