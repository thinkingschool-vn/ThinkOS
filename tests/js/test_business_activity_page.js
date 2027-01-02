/* The Activity tab of the Staff page, and the same numbers on a person's own page.

       node tests/js/test_business_activity_page.js

   - numbers and what they mean: no percent without a time before, unread is said and never 0, no ranking;
   - one sentence and one button for each thing that needs attention, and where each button leads;
   - one address per view, and Back from a person to the view they were opened from;
   - a slow answer never replaces a newer one, what is on the screen stays until the next is there;
   - names go in as text, every view in Vietnamese and English. */
"use strict";
const assert = require("node:assert/strict");
const { read, settle, copy, server, around, open } = require("./_business_page.js");
const WORDS = require("../../system/plugins/thinkos-business/page-words.js");
const vi = WORDS.vi;

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); } catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

// ---- made-up answers in the shapes of api/activity and api/activity-team ----
const READ = { usage: true, connections: true, groups: true, background: true };
const SUMS = { members: 3, active: 2, asks: 312, asks_before: 264, cost_usd: 6.4, cost_before: 5.71, estimated: true, plan_asks: 12, unpriced_asks: 3 };
const ZERO = { members: 2, active: 0, asks: 0, asks_before: null, cost_usd: 0, cost_before: null, estimated: false, plan_asks: 0, unpriced_asks: 0 };
const KINDS = [
  { kind: "limit_today", action: "limit" }, { kind: "limit_days", count: 3, action: "limit" }, { kind: "jobs", count: 2, action: "person" },
  { kind: "connection", count: 6, connection: "Bán hàng", action: "person" }, { kind: "not_joined", since: "2026-12-28", action: "new_link" },
  { kind: "never_used", since: "2026-12-20", action: "person" }, { kind: "quiet", count: 20, since: "2026-12-10", action: "person" }, { kind: "quiet", action: "person" },
];
const lines = (...kinds) => kinds.map((k) => ({ person: { id: "an", name: "An" }, team: "kd", ...k }));
const overview = (more) => ({ ok: true, days: 7, from: "2026-12-24", to: "2026-12-30", readable: READ, compare: true, untold: 0,
  teams: [{ id: "kt", name: "Kế toán", ...SUMS, asks: 900 }, { id: "kd", name: "Kinh doanh", ...SUMS }, { id: "zz", name: "An ninh", ...SUMS, asks: 1 }],
  loose: { ...ZERO, members: 1 }, total: { ...SUMS, members: 7, active: 6, asks: 1213 }, gone: { asks: 0, cost_usd: 0 }, no_record: 0,
  attention: [], attention_more: 0, ...more });
const empty = (more) => overview({ compare: false, teams: [{ id: "kd", name: "Kinh doanh", ...ZERO }], loose: ZERO, total: ZERO, ...more });
const JOBS = { running: 2, waiting: 0, failed: 1, asks: 0, stopped_loops: 0 };
const member = (more) => ({ id: "an", name: "An", asks: 140, plan_asks: 12, unpriced_asks: 3, cost_usd: 3.1, calls: 24, failed: 1, other_connections: false, jobs: JOBS,
  last_day: "2026-12-30", last_at: null, also_elsewhere: false, seen_from: "", ...more });
const week = (asks) => [24, 25, 26, 27, 28, 29, 30].map((d, i) => ({ day: "2026-12-" + d, asks: asks ? asks[i] : null }));
const team = (more) => ({ ok: true, id: "kd", name: "Kinh doanh", from: "2026-12-24", to: "2026-12-30", readable: READ, untold: 0, days: week([4, 0, 45, 9, 9, 1, 2]),
  people: [member({ id: "ha", name: "Hà", asks: 900 }), member()], connections: [{ label: "Bán hàng", reads: 20, writes: 4, failed: 1 }], connections_from: "",
  groups: [{ name: "Nội dung tuần", messages: 84, asks: 21, last_day: "2026-12-30" }], ...more });
const alone = (more, one) => { const a = team({ days: week([1, 1, 1, 1, 1, 1, 1]), people: [member(one)], ...more }); delete a.groups; return a; };

const answers = (a) => (url) => ({ body: /person=/.test(url) ? a.person || alone() : /activity-team/.test(url) ? a.team || team() : { ...(a.all || overview()), days: Number(/days=(\d+)/.exec(url)[1]) } });
function made(a = {}, change) { const s = server(); s.activity = answers(a); if (change) change(s.state); return s; }
function runs(st) {             // the same server, asked by a manager
  st.role = "manager";
  st.people = st.people.slice(0, 2).map(({ record, manages, spend_usd, grants, sources, ...p }) => ({ ...p, elsewhere: false }));
  delete st.teams.kt;
}
const text = (p) => p.host.textContent;
const key = (p, k) => p.host.querySelectorAll("button").concat(p.host.querySelectorAll("h2")).concat(p.host.querySelectorAll("h3")).find((n) => n.attrs["data-k"] === k);
const press = async (p, k) => { assert.ok(key(p, k), "no button " + k); key(p, k).focus(); key(p, k).click(); await settle(); };
const focus = (p) => p.doc.activeElement && p.doc.activeElement.attrs["data-k"];
const words = (p, k, vars) => p.P.word(k, vars, "vi");
const rowTexts = (p, n = 0) => p.host.querySelectorAll("table").filter((t) => /st-table/.test(t.attrs.class))[n].querySelectorAll("tr").map((r) => r.textContent);
const acts = (p) => p.s.asked.filter((u) => /activity/.test(u));

(async () => {
  const held = (s) => { const wait = []; s.activity = (url) => new Promise((r) => wait.push([url, (more, status) => r({ status, body: more })])); return wait; };
  // ---- the tab ----
  await check("the tab stands between teams and settings, for a manager too", async () => {
    const tabs = (p) => p.host.querySelectorAll("button").filter((b) => b.attrs.role === "tab").map((b) => b.attrs["data-k"]);
    assert.deepEqual(tabs(await open(made())), ["tab-people", "tab-teams", "tab-activity", "tab-settings"]);
    assert.deepEqual(tabs(await open(made({}, runs))), ["tab-people", "tab-teams", "tab-activity"]);
  });
  await check("one address per view", async () => {
    const p = await open(made(), "#activity");
    assert.deepEqual(copy(p.P.routeOf("#activity")), { tab: "activity", id: "" }); assert.deepEqual(copy(p.P.routeOf("#activity/kd")), { tab: "activity", id: "kd" });
    assert.deepEqual(copy(p.P.routeOf("#activity/-")), { tab: "activity", id: "-" }, "people in no team"); assert.deepEqual(copy(p.P.routeOf("#teams/-")), { tab: "people", id: "" });
    await press(p, "activity-kd"); assert.equal(p.win.location.hash, "#activity/kd"); assert.equal(focus(p), "detail");
    await press(p, "act-close"); assert.equal(p.win.location.hash, "#activity"); assert.equal(focus(p), "activity-kd");
    await press(p, "activity--"); assert.equal(p.win.location.hash, "#activity/-"); assert.match(acts(p).pop(), /activity-team\?id=&days=7$/);
  });
  await check("opening the tab asks the server, the other tabs do not", async () => {
    const p = await open(made(), "#teams"); assert.deepEqual(acts(p), []);
    await press(p, "tab-activity"); assert.deepEqual(acts(p), ["api/activity?days=7"]);
    await press(p, "tab-teams"); assert.equal(acts(p).length, 1); await press(p, "tab-activity"); assert.equal(acts(p).length, 2);
    await p.timers[0][0](); await settle(); assert.equal(acts(p).length, 3, "the quiet look asks as well");
    await press(p, "tab-teams"); await p.timers[0][0](); await settle(); assert.equal(acts(p).length, 3);
  });

  // ---- numbers ----
  await check("no percent without a time before, with its sign else", async () => {
    const { P } = await open(made());
    assert.deepEqual([P.change(5, null), P.change(5, 0), P.change(null, 5), P.change(312, 264), P.change(95, 100), P.change(5, 5), P.change(999, 1000)], ["", "", "", "+18%", "-5%", "0%", "0%"]);
    assert.deepEqual([P.change(312, 4, 5), P.change(312, 5, 5), P.change(50, 5, 5), P.change(51, 5, 5), P.change(6, 0.009, 0.01), P.change(0.02, 0.01, 0.01)], ["", "hơn 10 lần", "+900%", "hơn 10 lần", "", "+100%"], "a tiny base says nothing, a huge change only that it is huge");
    const p = await open(made({ all: overview({ teams: [{ id: "kd", name: "Kinh doanh", ...SUMS, asks_before: 4, cost_before: 0.009 }] }) }), "#activity"); assert.ok(!/%|hơn 10/.test(rowTexts(p).find((t) => /^Kinh doanh/.test(t))));
  });
  await check("more and less look the same but for the sign", async () => {
    const look = async (before) => { const p = await open(made({ all: overview({ teams: [{ id: "kd", name: "Kinh doanh", ...SUMS, asks_before: before }] }) }), "#activity"); return p.host.querySelector(".st-delta"); };
    const more = await look(264), less = await look(400); assert.match(more.textContent, /^\+18%/); assert.match(less.textContent, /^-22%/); assert.equal(more.attrs.class, less.attrs.class);
  });
  await check("teams and people by name, whatever their numbers", async () => {
    const p = await open(made(), "#activity/kd");
    assert.deepEqual(rowTexts(p).slice(1, 4).map((t) => t.slice(0, 7)), ["An ninh", "Kế toán", "Kinh do"]); assert.deepEqual(rowTexts(p, 1).slice(1).map((t) => t.slice(0, 2)), ["An", "Hà"]);
  });
  await check("cost is an estimate, and plan and unpriced turns stand beside it", async () => {
    const p = await open(made(), "#activity"); assert.match(text(p), /Chi phí ước tính/);
    const row = rowTexts(p).find((t) => /^Kinh doanh/.test(t)); assert.match(row, /2\/3/); assert.match(row, /312\+18%/); assert.match(row, /6,40 USD\+12%.*12 lượt bằng gói.*3 lượt chưa có giá/);
    assert.match(text(p), /Tổng/); assert.match(text(p), /Chưa vào team/);
  });
  await check("unread is said, not zero", async () => {
    const none = Object.fromEntries(Object.keys(SUMS).map((k) => [k, null]));
    const p = await open(made({ all: overview({ readable: { usage: false, connections: false, groups: false, background: false }, compare: false, teams: [{ id: "kd", name: "Kinh doanh", ...none, members: 3 }], loose: { ...none, members: 0 }, total: { ...none, members: 3 }, gone: { asks: null, cost_usd: null } }),
      team: team({ readable: { usage: false, connections: false, groups: false, background: false }, days: week(), people: [member({ asks: null, plan_asks: null, unpriced_asks: null, cost_usd: null, calls: null, failed: null, other_connections: null, jobs: null, last_day: null })], connections: null, groups: null }) }), "#activity/kd");
    assert.ok(text(p).includes(vi.act_unreadable)); assert.ok(!/(^|[^\d/])0([^\d/]|$)/.test(text(p)), text(p)); assert.ok(!text(p).includes(vi.act_none7)); assert.ok(!text(p).includes(vi.act_calm)); assert.ok(text(p).includes(vi.act_partial)); assert.ok(!text(p).includes(vi.act_never), "the last day is not known either");
    assert.equal(p.host.querySelectorAll(".st-bar").length, 0);
  });
  await check("nobody used it yet: one sentence, and only when that is known", async () => {
    assert.ok(text(await open(made({ all: empty() }), "#activity")).includes(vi.act_none7));
    for (const more of [{ untold: 1 }, { no_record: 1 }, { gone: { asks: 3, cost_usd: 0 } }]) assert.ok(!text(await open(made({ all: empty(more) }), "#activity")).includes(vi.act_none7), JSON.stringify(more));
    const p = await open(made({ all: empty() }), "#activity"); await press(p, "days-30"); assert.ok(text(p).includes(vi.act_none30));
  });
  await check("days held back from a manager: never said to be unused, and why is said once under the table", async () => {
    const all = (held) => { const a = empty({ teams: [{ id: "kd", name: "Kinh doanh", ...ZERO, held_back: held }] }); delete a.loose; delete a.total; delete a.gone; delete a.no_record; return a; };
    const t = team({ days: week([0, 0, 0, 0, 0, 0, 0]), people: [member({ last_day: null, held_back: true }), member({ id: "b", name: "Bảo", last_day: null, held_back: false })] });
    const p = await open(made({ all: all(true), team: t }, runs), "#activity/kd"); assert.ok(!text(p).includes(vi.act_none7)); assert.equal(text(p).split(vi.act_held).length, 2);
    assert.ok(rowTexts(p, 1)[1].endsWith(vi.act_never_since), rowTexts(p, 1)[1]); assert.ok(rowTexts(p, 1)[2].endsWith(vi.act_never));
    const q = await open(made({ all: all(false) }, runs), "#activity"); assert.ok(text(q).includes(vi.act_none7)); assert.ok(!text(q).includes(vi.act_held));
  });
  await check("locked before they were told: said, and then it is not certain that nobody used AI or needs help", async () => {
    const p = await open(made({ all: empty({ untold_locked: 1 }), team: team({ people: [], untold_locked: 2 }) }), "#activity/kd"), t = text(p);
    assert.ok(t.includes(vi.act_untold_locked_one.replace("{n}", "1"))); assert.ok(t.includes(vi.act_untold_locked.replace("{n}", "2"))); assert.ok(!t.includes(vi.act_none7)); assert.ok(!t.includes(vi.act_calm)); assert.ok(t.includes(vi.act_not_looked));
    assert.ok(text(await open(made({ person: alone({ people: [], untold_locked: 1 }) }), "#people/an")).includes(vi.act_untold_locked_one.replace("{n}", "1")));
  });
  await check("no use in the days that were read is not a never", async () => {
    const p = await open(made({ team: team({ people: [member({ last_day: null, none_in_days: 60, held_back: true }), member({ id: "b", name: "Bảo", last_day: null, none_in_days: 0 })] }) }), "#activity/kd");
    assert.ok(rowTexts(p, 1)[1].endsWith("Không có trong 60 ngày qua")); assert.ok(rowTexts(p, 1)[2].endsWith(vi.act_never));
  });
  await check("somebody in two teams: said under the table, and only then", async () => {
    assert.ok(!text(await open(made(), "#activity")).includes(vi.act_twice));
    assert.ok(text(await open(made({}, (st) => { st.people[0].teams = ["kd", "kt"]; }), "#activity")).includes(vi.act_twice));
  });
  await check("who is missing from the numbers, only when somebody is", async () => {
    const calm = text(await open(made(), "#activity")); assert.ok(!/Chưa báo được|chưa có vai trò|đã nghỉ/i.test(calm));
    const p = await open(made({ all: overview({ untold: 1, no_record: 2, gone: { asks: 12, cost_usd: 0.3 } }) }), "#activity");
    assert.match(text(p), /Chưa báo được cho 1 người/); assert.match(text(p), /2 tài khoản chưa có vai trò/); assert.match(text(p), /Người đã nghỉ: 12 lượt AI, 0,30 USD/);
  });
  await check("bars have a table for a screen reader, one line a day", async () => {
    const p = await open(made(), "#activity/kd"), fig = p.host.querySelector("figure"); assert.equal(fig.querySelector("tbody").querySelectorAll("tr").length, 7); assert.match(fig.querySelector("tbody").textContent, /26\/12.*45/);
    const bars = fig.querySelectorAll(".st-bar"); assert.equal(bars.length, 7); assert.equal(bars[2].style["--h"], "100%"); assert.equal(bars[1].style["--h"], "0%"); assert.equal(fig.querySelector(".st-bars").attrs["aria-hidden"], "true");
    assert.deepEqual(copy(p.P.bars(week([0, 0, 0, 0, 0, 0, 0]))).map((b) => b.height), [0, 0, 0, 0, 0, 0, 0]); assert.deepEqual(copy(p.P.bars(week())), []);
  });

  await check("the number of a day stands over its bar; of thirty days they are in a table anybody can open, and it stays open", async () => {
    const p = await open(made(), "#activity/kd"); assert.deepEqual(p.host.querySelectorAll(".st-bar").map((b) => b.textContent), ["4", "0", "45", "9", "9", "1", "2"]); assert.equal(p.host.querySelector("figure").querySelectorAll("details").length, 0);
    const days = Array.from({ length: 30 }, (_, i) => ({ day: "2026-12-" + String(i + 1).padStart(2, "0"), asks: i })), q = await open(made({ team: team({ days }) }), "#activity/kd");
    const more = () => q.host.querySelector("figure").querySelector("details"); assert.ok(more().querySelector("summary").textContent.includes(vi.act_by_day)); assert.equal(more().querySelector("tbody").querySelectorAll("tr").length, 30); assert.equal(q.host.querySelector("figure").querySelectorAll("div.st-sr").length, 0);
    more().open = true; more().fire("toggle"); q.P.redraw(); await settle(); assert.ok("open" in more().attrs);
  });
  await check("the help stays open when the numbers change", async () => {
    const p = await open(made(), "#activity"), help = () => p.host.querySelector(".st-help"); assert.ok(!("open" in help().attrs)); help().open = true; help().fire("toggle"); await press(p, "days-30"); assert.ok("open" in help().attrs);
  });
  await check("people in no team: for the owner, and only when there is somebody", async () => {
    assert.ok(text(await open(made(), "#activity")).includes(vi.act_loose)); assert.ok(!text(await open(made({ all: overview({ loose: { ...ZERO, members: 0 } }) }), "#activity")).includes(vi.act_loose));
    const q = await open(made({}, runs), "#activity/-"); assert.ok(text(q).includes(vi.team_gone)); assert.ok(!acts(q).some((u) => /team/.test(u)));
  });
  await check("a last use on another day where the reader is: that day and hour together", async () => {
    const at = Date.UTC(2026, 11, 20, 12) / 1000, p = await open(made({ team: team({ people: [member({ last_at: at })] }) }), "#activity/kd"); assert.match(rowTexts(p, 1)[1], /20\/12\/2026/); assert.ok(!/hôm nay/.test(rowTexts(p, 1)[1]));
  });
  await check("one heading under the other", async () => {
    const order = (p) => p.host.all().filter((n) => /^h[1-4]$/.test(n.tag)).map((n) => Number(n.tag[1]));
    for (const at of ["#activity", "#activity/kd", "#people/an"]) { const found = order(await open(made(), at)); assert.equal(found[0], 2, at); found.forEach((n, i) => assert.ok(!i || n <= found[i - 1] + 1, at + " " + found)); }
  });

  // ---- one team ----
  await check("a team: people, group chats, connections", async () => {
    const p = await open(made(), "#activity/kd"), an = rowTexts(p, 1)[1];
    assert.match(an, /140.*3,10 USD.*12 lượt bằng gói.*25 lần gọi.*có 1 lần không thành.*2 đang chạy, 1 lỗi.*hôm nay/); assert.match(text(p), /Nội dung tuần.*84 tin, 21 lượt AI, hôm nay/); assert.match(text(p), /Bán hàng.*20 lần đọc, 4 lần ghi, 1 lần không thành/);
    assert.ok(!text(p).includes(vi.act_elsewhere)); assert.ok(!text(p).includes(vi.act_other)); assert.ok(!text(p).includes("chỉ có từ ngày"));
  });
  await check("... what is known only in part is said", async () => {
    const at = Date.UTC(2026, 11, 29, 5) / 1000;
    const p = await open(made({ team: team({ connections_from: "2026-12-26", untold: 1, connections: [{ label: "", reads: 1, writes: 0, failed: 0 }],
      people: [member({ also_elsewhere: true, other_connections: true, seen_from: "2026-12-28", last_day: "2026-12-29", last_at: at }), member({ id: "moi", name: "Mới", asks: 0, jobs: null, calls: 0, failed: 0, last_day: null, seen_from: "2026-12-31" })] }) }), "#activity/kd");
    const [, an, moi] = rowTexts(p, 1);
    assert.ok(an.includes(vi.act_elsewhere)); assert.ok(an.includes(vi.act_other)); assert.match(an, /Tính từ 28\/12/); assert.match(an, /hôm qua, \d\d:\d\d/);
    assert.match(moi, /Số liệu bắt đầu từ 31\/12/); assert.ok(!/0|Chưa đọc/.test(moi.replace("31/12", "")), moi);
    assert.match(text(p), /Kết nối: chỉ có từ ngày 26\/12/); assert.match(text(p), /Chưa báo được cho 1 người/); assert.ok(text(p).includes(vi.act_conn_gone));
  });
  await check("calls that all failed are calls, and said to have failed, in the team and on the person's page", async () => {
    const none = { calls: 0, failed: 6 }, conns = [{ label: "", reads: 0, writes: 0, failed: 6 }];
    for (const [lang, all, gone] of [["vi", /6 lần gọiđều không thành/, "Kết nối đã xóa: 6 lần không thành"], ["en", /6 callsall failed/, "A deleted connection: 6 failed calls"]]) {
      for (const at of ["#activity/kd", "#people/an"]) {
        const p = await open(made({ team: team({ people: [member(none)], connections: conns }), person: alone({ connections: conns }, none) }), at);
        p.win.JavisI18n = { lang: () => lang, ready: () => true, locale: () => (lang === "vi" ? "vi-VN" : "en-US") }; p.P.redraw(); await settle();
        assert.match(text(p), all, at); assert.ok(!/0 (lần gọi|calls)/.test(text(p)), at); if (at === "#people/an") assert.ok(text(p).includes(gone), text(p));
      }
    }
    const p = await open(made({ team: team({ people: [member({ failed: 0 })] }) }), "#activity/kd"); assert.match(rowTexts(p, 1)[1], /24 lần gọi/); assert.ok(!/không thành/.test(rowTexts(p, 1)[1]));
    const q = await open(made({ team: team({ people: [member({ calls: 0, failed: 1 })] }) }), "#activity/kd"); assert.match(rowTexts(q, 1)[1], /1 lần gọikhông thành/);
  });
  await check("no log of connections: no 0 calls, and it is said, for a team and a person", async () => {
    const none = { connections: [], connections_log: false }, row = { calls: 0, failed: 0 };
    for (const at of ["#activity/kd", "#people/an"]) {
      const p = await open(made({ team: team({ ...none, people: [member(row)] }), person: alone(none, row) }), at);
      assert.ok(text(p).includes(vi.act_conn_no_log), at); assert.ok(!/0 lần gọi/.test(text(p)), at);
    }
  });
  await check("no group chat, no connection, nobody: no empty headings", async () => {
    const p = await open(made({ team: team({ groups: [], connections: [], people: [], days: week([0, 0, 0, 0, 0, 0, 0]) }) }), "#activity/kd");
    assert.ok(!text(p).includes(vi.act_groups)); assert.ok(text(p).includes(vi.act_nobody)); assert.equal(p.host.querySelectorAll("figure").length, 0);
  });

  // ---- what needs attention ----
  await check("each line has its words and its button", async () => {
    const p = await open(made({ all: overview({ attention: lines(...KINDS), attention_more: 4 }) }), "#activity"), li = p.host.querySelector(".st-attn").querySelectorAll("li");
    assert.deepEqual(li.map((n) => n.querySelector("p").textContent), ["An đã hết hạn mức hôm nay.", "An chạm hạn mức 3 ngày trong kỳ này, theo hạn mức hiện tại.", "An có 2 việc nền bị lỗi hoặc đang chờ trả lời.", "An gọi kết nối Bán hàng không thành 6 lần.",
      "An chưa nhận lời mời từ 28/12.", "An vào từ 20/12 nhưng chưa dùng AI lần nào.", "An không dùng AI đã 20 ngày, lần cuối là 10/12.", "Ít nhất 14 ngày nay An chưa dùng AI."]);
    assert.deepEqual(li.map((n) => n.querySelector("button").textContent), ["Xem hạn mức", "Xem hạn mức", "Xem người này", "Xem người này", "Tạo link mới", "Xem người này", "Xem người này", "Xem người này"]);
    li.forEach((n) => assert.equal(n.querySelector("button").attrs["aria-describedby"], n.querySelector("p").attrs.id)); assert.match(text(p), /và 4 việc nữa/); assert.ok(!text(p).includes(vi.act_calm));
    assert.ok(text(await open(made(), "#activity")).includes(vi.act_calm));
    assert.deepEqual(["vi", "en"].map((lang) => { p.win.JavisI18n = { lang: () => lang, ready: () => true, locale: () => "en-US" }; return p.P.line({ ...lines(KINDS[3])[0], connection: "" }).text; }),
      ["An gọi một kết nối đã xóa không thành 6 lần.", "6 calls of An to a deleted connection failed."], "a connection without a name");
    assert.match(p.P.line(lines(KINDS[1])[0]).text, /by the limit of now/); assert.match(p.P.line(lines(KINDS[4])[0]).text, /has not come in since 12\/28/);
    for (const more of [{ untold: 1 }, { no_record: 1 }]) { const q = text(await open(made({ all: overview(more) }), "#activity")); assert.ok(!q.includes(vi.act_calm)); assert.ok(q.includes(vi.act_not_looked)); }
    assert.ok(!text(await open(made(), "#activity")).includes(vi.act_not_looked));
  });
  await check("connections without a name are one line with their sum, and each line has a button of its own", async () => {
    const gone = { ...KINDS[3], connection: "" }, p = await open(made({ all: overview({ attention: lines(gone, gone) }), team: team({ connections: [{ label: "", reads: 2, writes: 0, failed: 6 }, { label: "", reads: 1, writes: 3, failed: 0 }, { label: "Bán hàng", reads: 1, writes: 0, failed: 0 }] }) }), "#activity/kd");
    assert.equal(text(p).split(vi.act_conn_gone).length, 2); assert.match(text(p), /Kết nối đã xóa 3 lần đọc, 3 lần ghi, 6 lần không thành/);
    const keys = p.host.querySelector(".st-attn").querySelectorAll("button").map((b) => b.attrs["data-k"]); assert.equal(new Set(keys).size, 2);
  });
  await check("the kinds are those of the server", () => {
    const kinds = /^KINDS = \(([^)]*)\)/m.exec(read("attention.py"))[1].match(/\w+/g); assert.deepEqual([...new Set(KINDS.map((k) => k.kind))], kinds);
  });
  await check("the limit: its form opens there, and the focus comes back", async () => {
    const p = await open(made({ all: overview({ attention: lines(KINDS[0]) }) }), "#activity"); await press(p, "attn-limit_today-an-");
    assert.match(p.dlg().textContent, /Quyền và hạn mức: An/); assert.equal(p.doc.activeElement.attrs.type, "radio"); let n = p.doc.activeElement; while (n.attrs.class !== "st-part") n = n.parent; assert.match(n.textContent, /^Hạn mức/);
    assert.equal(p.win.location.hash, "#activity"); p.doc.activeElement = p.doc.body; await p.press("Hủy"); assert.equal(focus(p), "attn-limit_today-an-");
  });
  await check("... and when the line is gone by then, to the heading over the lines", async () => {
    const s = made({ all: overview({ attention: lines(KINDS[0]) }) }), p = await open(s, "#activity"); await press(p, "attn-limit_today-an-");
    s.activity = answers({}); p.tick("Đặt một số"); p.type(p.dlg().querySelectorAll("input").find((i) => i.attrs.inputmode === "decimal"), "9"); p.doc.activeElement = p.doc.body; await p.press("Lưu");
    assert.equal(p.dlg(), null); assert.ok(text(p).includes(vi.act_calm), "asked again after the change"); assert.equal(focus(p), "attn");
  });
  await check("a new link is made for that person", async () => {
    const p = await open(made({ all: overview({ attention: lines(KINDS[4]) }) }), "#activity"); await press(p, "attn-not_joined-an-");
    assert.deepEqual(p.last(), ["api/invite-again", { rev: 5, id: "an" }]); assert.match(p.dlg().textContent, /Link mời cho An/);
  });
  await check("the person: their page, and the way back to the same line", async () => {
    const p = await open(made({ all: overview({ attention: lines(KINDS[2]) }) }), "#activity"); await press(p, "attn-jobs-an-");
    assert.equal(p.win.location.hash, "#people/an"); assert.equal(focus(p), "detail"); assert.match(acts(p).pop(), /^api\/activity-team\?id=kd&person=an&days=7$/);
    const back = p.host.querySelector(".st-back"); assert.match(back.attrs.class, /st-back-on/); assert.match(back.textContent, /Hoạt động/);
    back.querySelector("button").click(); await settle(); assert.equal(p.win.location.hash, "#activity"); assert.equal(focus(p), "attn-jobs-an-");
  });
  await check("from a team to a person and back to that team", async () => {
    const p = await open(made(), "#activity/kd"); await press(p, "act-person-ha"); assert.equal(p.win.location.hash, "#people/ha");
    const q = await open(made(), "#activity/kd"); await press(q, "act-person-an"); q.host.querySelector(".st-back").querySelector("button").click(); await settle(); assert.equal(q.win.location.hash, "#activity/kd"); assert.equal(focus(q), "act-person-an");
    await press(q, "tab-people"); assert.ok(!/st-back-on/.test(q.host.querySelector(".st-back").attrs.class), "opened from the list: nothing to go back to");
  });
  await check("Back on a phone goes the same way, one view at a time", async () => {
    const d = around(), p = await open(made(), "#activity", d); await press(p, "activity-kd"); assert.equal(d.at, 1); await press(p, "act-person-an"); assert.equal(d.at, 2); assert.equal(p.win.location.hash, "#people/an");
    await d.back(); assert.equal(p.win.location.hash, "#activity/kd"); assert.equal(focus(p), "act-person-an"); await d.back(); assert.equal(p.win.location.hash, "#activity"); assert.equal(d.at, 0);
  });
  await check("... and in a page of its own, through the browser's history", async () => {
    const d = { win: { matchMedia: () => ({ matches: true }) }, later: [] }, p = await open(made(), "#activity", d), kept = []; const go = async () => { [p.win.history.state, p.win.location.hash] = kept.pop(); p.win.on.popstate.forEach((f) => f({})); await settle(); };
    kept.push([null, "#activity"]); await press(p, "activity-kd"); kept.push([copy(p.win.history.state), "#activity/kd"]); await press(p, "act-person-an"); assert.equal(p.win.pushed, 2); assert.equal(p.win.history.state.steps, 2);
    await go(); assert.equal(p.P.S.route.tab, "activity"); assert.equal(p.P.S.route.id, "kd"); assert.equal(focus(p), "act-person-an"); assert.ok(p.P.S.stepped); await go(); assert.equal(p.P.S.route.id, ""); assert.ok(!p.P.S.stepped);
  });

  await check("the focus after trying again, after Forward, and after Back to numbers that are not there yet", async () => {
    const s = made(), bad = () => ({ status: 500, body: { ok: false, code: "failed", error: "-" } }); s.activity = bad; const p = await open(s, "#activity"); s.activity = answers({});
    const again = p.host.querySelectorAll("button").find((b) => b.textContent === "Thử lại"); again.focus(); again.click(); await settle(); assert.equal(focus(p), "days-7"); assert.ok(p.host.contains(p.doc.activeElement));
    s.activity = (url) => (/team/.test(url) ? bad() : answers({})(url)); await press(p, "activity-kd"); s.activity = answers({}); const b = p.host.querySelector(".st-act-team").querySelectorAll("button").find((n) => n.textContent === "Thử lại"); b.focus(); b.click(); await settle(); assert.equal(focus(p), "detail");
    const d = { win: { matchMedia: () => ({ matches: true }) }, later: [] }, q = await open(made(), "#activity", d); q.win.history.state = { via: null, steps: 1 }; q.win.location.hash = "#activity/kd"; q.win.on.popstate.forEach((f) => f({})); await settle(); assert.equal(focus(q), "detail", "Forward");
    const t = made(), wait = held(t), r = await open(t, "#people/an", null, { via: { from: "#activity", key: "attn-jobs-an-", team: "kd" }, steps: 0 }); wait.length = 0; r.host.querySelector(".st-back").querySelector("button").click(); await settle();
    assert.equal(r.win.location.hash, "#activity"); assert.equal(focus(r), "tab-activity", "something, while it loads"); wait.pop()[1](overview({ attention: lines(KINDS[2]) })); await settle(); assert.equal(focus(r), "attn-jobs-an-");
  });
  await check("... but not when the reader went somewhere else meanwhile", async () => {
    const t = made(), wait = held(t), r = await open(t, "#people/an", null, { via: { from: "#activity", key: "attn-jobs-an-", team: "kd" }, steps: 0 }); wait.length = 0; r.host.querySelector(".st-back").querySelector("button").click(); await settle();
    key(r, "tab-teams").focus(); wait.pop()[1](overview({ attention: lines(KINDS[2]) })); await settle(); assert.equal(focus(r), "tab-teams");
  });
  await check("a page loaded again on a phone still knows the views under it", async () => {
    const d = { win: { matchMedia: () => ({ matches: true }) }, later: [] }, p = await open(made(), "#people/an", d, { via: { from: "#activity/kd", key: "act-person-an", team: "kd" }, steps: 2 }); let back = 0; p.win.history.back = () => back++;
    p.host.querySelector(".st-back").querySelector("button").click(); assert.equal(back, 1);
  });
  await check("somebody or a team no longer there: the focus is on the way out, which a computer has too", async () => {
    const p = await open(made({ team: team({ people: [member({ id: "weg", name: "Weg" }), member()] }) }), "#activity/kd"); await press(p, "act-person-weg"); assert.match(text(p), /không còn/); assert.ok(p.doc.activeElement === p.host.querySelector(".st-back").querySelector("button"));
    p.doc.activeElement.click(); await settle(); assert.equal(focus(p), "act-person-weg"); p.s.activity = answers({}); await press(p, "act-person-an"); p.s.activity = answers({ team: team({ people: [] }) }); p.host.querySelector(".st-back").querySelector("button").click(); await settle(); assert.equal(focus(p), "detail", "the row is gone: the heading of the team");
    const q = await open(made(), "#activity/zz"); assert.ok(text(q).includes(vi.team_gone)); await press(q, "act-close"); assert.equal(q.win.location.hash, "#activity");
    for (const at of ["#activity/constructor", "#teams/constructor"]) { const r = await open(made(), at); assert.ok(text(r).includes(vi.team_gone), at); assert.ok(!acts(r).some((u) => /team/.test(u))); }
  });

  // ---- which answer counts ----
  const asks = (n) => overview({ teams: [{ id: "kd", name: "Kinh doanh", ...SUMS, asks: n }] });
  await check("a slow answer of 30 days does not replace the 7 days asked later", async () => {
    const s = made(), wait = held(s), p = await open(s, "#activity"); wait.shift()[1](asks(701)); await settle(); await press(p, "days-30"); await press(p, "days-7");
    assert.match(wait[0][0], /30$/); assert.match(wait[1][0], /7$/); wait[1][1](asks(702)); await settle(); wait[0][1](asks(3000)); await settle(); assert.match(text(p), /702/); assert.ok(!/3\.000/.test(text(p)));
  });
  await check("what is on the screen stays until the next answer, and says it is loading", async () => {
    const s = made(), wait = held(s), p = await open(s, "#activity"); assert.ok(p.host.querySelector(".uk-skel")); wait.shift()[1](asks(701)); await settle(); await press(p, "days-30");
    assert.match(text(p), /701/); assert.equal(p.host.querySelector(".st-act-part").attrs["aria-busy"], "true"); assert.equal(key(p, "days-30").attrs["aria-pressed"], "true"); assert.equal(focus(p), "days-30");
    wait.shift()[1](asks(3000)); await settle(); assert.match(text(p), /3\.000/); assert.equal(p.host.querySelector(".st-act-part").attrs["aria-busy"], "false");
  });
  await check("another team never shows the numbers of the one before", async () => {
    const s = made(), p = await open(s, "#activity/kd"); assert.match(text(p), /Nội dung tuần/); held(s); await press(p, "activity-kt"); assert.ok(!/Nội dung tuần/.test(text(p))); assert.match(p.host.querySelector(".st-detail").textContent, /Kế toán/);
  });
  await check("7 or 30 days stay for all views", async () => {
    const p = await open(made(), "#activity"); await press(p, "days-30"); await press(p, "activity-kd"); await press(p, "act-person-an"); assert.match(acts(p).pop(), /person=an&days=30$/); await press(p, "tab-activity"); assert.match(acts(p).pop(), /days=30$/);
  });
  await check("a server that stumbles: the words, a way to try again, and what was there", async () => {
    const s = made(), bad = { status: 500, body: { ok: false, code: "failed", error: "Chưa làm được." } }; s.activity = () => bad; const p = await open(s, "#activity"); assert.match(text(p), /Chưa làm được/);
    s.activity = answers({}); await p.press("Thử lại"); assert.match(text(p), /312/); s.activity = () => bad; await p.timers[0][0](); await settle(); assert.ok(!/Chưa làm được/.test(text(p)), "nobody asked for this look");
    await press(p, "days-30"); assert.match(text(p), /Chưa làm được/); assert.match(text(p), /312/);
  });
  await check("the rights are gone while it is open: the page says so and the numbers go", async () => {
    const p = await open(made(), "#activity/kd"); p.s.status = 403; await p.timers[0][0](); await settle(); assert.ok(!/Kinh doanh|312/.test(text(p))); assert.match(text(p), /không có quyền/);
    const s = made({}, runs), q = await open(s, "#activity/kd"); s.activity = (url) => (/team/.test(url) ? { status: 404, body: { ok: false, code: "unknown_team", error: "-" } } : { body: overview({ teams: [] }) }); await q.timers[0][0](); await settle();
    assert.match(q.host.querySelector(".st-detail").textContent, /Team này không còn/); assert.ok(!/140/.test(text(q)));
    s.activity = () => ({ status: 500, body: { ok: false, code: "failed", error: "-" } }); await q.reload(); assert.ok(!/140/.test(text(q)), "a later stumble does not bring them back");
    const t = made(), r = await open(t, "#activity"); t.activity = () => ({ status: 403, body: { ok: false, code: "forbidden", error: "Không được." } }); const n = acts(r).length; await r.timers[0][0](); await settle(); assert.ok(!/312/.test(text(r))); assert.ok(acts(r).length - n < 4, "it does not ask in circles");
  });

  await check("a refusal or a team that is gone asks for the rest of the page again, a stumble does not", async () => {
    for (const [status, times] of [[401, 1], [403, 1], [404, 1], [500, 0]]) {
      const s = made(), p = await open(s, "#activity"), state = () => s.asked.filter((u) => /api\/state/.test(u)).length, n = state();
      s.activity = () => ({ status, body: { ok: false, code: "x", error: "-" } }); await press(p, "days-30"); assert.equal(state() - n, times, String(status));
    }
  });
  await check("numbers seen before the rights went do not come back with the page", async () => {
    const s = made(), p = await open(s, "#activity"); await press(p, "tab-settings"); s.status = 403; await p.reload(); s.status = 200; held(s); await p.reload(); p.P.go({ tab: "activity", id: "" }); await settle(); assert.ok(!/312/.test(text(p))); assert.ok(p.host.querySelector(".uk-skel"));
  });
  await check("only what is on the screen is asked for", async () => {
    const q = await open(made({}, runs), "#activity/kt"); assert.ok(!acts(q).some((u) => /team/.test(u)), "not their team"); assert.match(text(q), /Team này không còn/);
    const p = await open(made(), "#activity/kd", around()); assert.deepEqual(acts(p), ["api/activity-team?id=kd&days=7"], "a phone shows one view at a time");
  });

  // ---- on the page of a person ----
  await check("a person's own page has their numbers, and asks only while it is open", async () => {
    const p = await open(made(), "#people/an"); assert.deepEqual(acts(p), ["api/activity-team?id=kd&person=an&days=7"]); const part = p.host.querySelector(".st-act-person").textContent; assert.match(part, /^Mức dùng AI/); assert.match(part, /140/); assert.match(part, /2 đang chạy, 1 lỗi/); assert.match(part, /25 lần gọicó 1 lần không thànhBán hàng: 20 lần đọc, 4 lần ghi, 1 lần không thành/); assert.ok(!part.includes(vi.act_groups));
    const d = around(), q = await open(made(), "#people", d); assert.deepEqual(acts(q), [], "a phone shows the list only");
  });
  await check("... not again every half minute, but after a change and for another period", async () => {
    const p = await open(made(), "#people/an"); await p.timers[0][0](); await settle(); assert.equal(acts(p).length, 1); await press(p, "days-30"); assert.equal(acts(p).length, 2); await p.reload(); assert.equal(acts(p).length, 3);
  });
  await check("... with what is not whole about them", async () => {
    const one = (st) => { st.role = "manager"; st.people[0].teams = ["kd"]; st.people.forEach((x) => { delete x.sources; delete x.record; delete x.manages; }); };
    const part = async (change) => (await open(made({ person: alone({ connections_from: "2026-12-26" }, { also_elsewhere: true, seen_from: "2026-12-28" }) }, change), "#people/an")).host.querySelector(".st-act-person").textContent;
    const seen = await part(one); assert.ok(seen.includes(vi.act_elsewhere)); assert.match(seen, /Tính từ 28\/12/); assert.match(seen, /Kết nối: chỉ có từ ngày 26\/12/); assert.ok(!(await part(() => {})).includes(vi.act_elsewhere), "the owner sees all of it anyway");
  });
  await check("... and no section when it may not be seen, or there is nothing yet", async () => {
    const s = server(), p = await open(s, "#people/an"); assert.equal(p.host.querySelector(".st-act-person").textContent, ""); assert.ok(!/undefined|null/.test(text(p)));
    for (const change of [(st) => { st.people[0].joined = false; }, (st) => { st.people[0].record = false; }]) { const q = await open(made({}, change), "#people/an"); assert.deepEqual(acts(q), []); assert.equal(q.host.querySelectorAll(".st-act-person").length, 0); }
    const r = await open(made({ person: alone({ people: [], untold: 1 }) }), "#people/an"); assert.match(text(r), /Chưa báo được cho 1 người/);
  });
  await check("... for a manager the team it was opened from counts, and is named", async () => {
    const two = (st) => { st.role = "manager"; st.people[0].teams = ["kd", "kt"]; st.people.forEach((x) => { delete x.sources; delete x.record; delete x.manages; }); };
    const p = await open(made({}, two), "#activity/kd"); await press(p, "act-person-an"); assert.match(acts(p).pop(), /id=kd&person=an/); assert.match(p.host.querySelector(".st-act-person").textContent, /Theo team Kinh doanh/);
    const other = await open(made({}, two), "#people/an"); assert.match(acts(other).pop(), /id=kt&person=an/, "from the list: the first by name");
    assert.ok(!/Theo team/.test(text(await open(made({}, (st) => { st.people[0].teams = ["kd", "kt"]; }), "#people/an"))), "for the owner they are the same in each");
  });

  // ---- text ----
  await check("names go in as text", async () => {
    const evil = "<b>An</b>{n}", p = await open(made({ all: overview({ teams: [{ id: "kd", name: evil, ...SUMS }], attention: lines({ ...KINDS[3], connection: evil, person: { id: "an", name: evil } }) }), team: team({ people: [member({ name: evil })], groups: [{ name: evil, messages: 1, asks: 1, last_day: "2026-12-30" }], connections: [{ label: evil, reads: 1, writes: 0, failed: 0 }] }) }), "#activity/kd");
    assert.equal(p.host.querySelectorAll("b").length, 0); assert.ok(text(p).split(evil).length >= 6);
  });
  await check("both languages, with nothing left open", async () => {
    const all = overview({ untold: 1, no_record: 1, gone: { asks: 1, cost_usd: 1 }, attention: lines(...KINDS, { ...KINDS[2], count: 1 }), attention_more: 1 });
    for (const lang of ["vi", "en"]) {
      const p = await open(made({ all }, (st) => { st.people[0].teams = ["kd", "kt"]; }), "#activity/kd"); p.win.JavisI18n = { lang: () => lang, ready: () => true, locale: () => (lang === "vi" ? "vi-VN" : "en-US") }; p.P.redraw(); await settle();
      assert.ok(!/\{\w+\}|undefined|NaN|null/.test(text(p)), lang); if (lang === "en") { assert.ok(!/lượt|ngày|người/i.test(text(p)), text(p)); assert.match(text(p), /12\/28/); assert.match(text(p), /1 background job that failed/); }
    }
  });
  console.log(failed ? failed + " FAILED" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
