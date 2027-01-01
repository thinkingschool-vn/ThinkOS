/* The Staff page of ThinkOS Business: what its pure helpers say, and rules its source files keep.

       node tests/js/test_business_page.js

   - money, links, states, and where a right comes from;
   - the rights form: what is typed goes out as the server wants it, and a change somebody else made meanwhile does not
     lose it;
   - text from people goes in as text, every word is in vi and en, colours and sizes are the dashboard's. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const PLUGIN = path.resolve(__dirname, "../../system/plugins/thinkos-business");
const P = require(path.join(PLUGIN, "page.js"));
const WORDS = require(path.join(PLUGIN, "page-words.js"));
const read = (f) => fs.readFileSync(path.join(PLUGIN, f), "utf8");
const SCRIPTS = fs.readdirSync(PLUGIN).filter((f) => /^page.*\.js$/.test(f));
const source = SCRIPTS.map(read).join("\n");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

// ---- made-up data in the shapes of api/state and api/options ----
const NOW = Date.now() / 1000;
const KEY = { provider: "openrouter", account: "acc_a", added_at: 5.5 };
const PLAN = { provider: "anthropic-cli", account: "main", added_at: 7 };
const NONE = { brains: {}, connections: {}, ai_accounts: [], models: {}, background: "", channels: [] };
const SALES = { ...NONE, brains: { Shop: { level: "edit", label: "Shop" } },
  connections: { c1: { level: "safe", label: "POS" } },
  ai_accounts: [{ ...KEY, label: "Key chung", kind: "api" }], models: { openrouter: ["m1", "m2"] },
  background: "loop", channels: ["telegram"] };
const TEAMS = { "kinh-doanh": { name: "Kinh doanh", managers: [], grants: SALES, spend_usd: null } };
const AN = {
  id: "an", name: "An", status: "active", role: "member", joined: true, invite: null, spent_today: 0.42, limit: 2,
  locked_by: null, leaving: false, can: { lock: true, unlock: false, invite_again: false }, record: true,
  teams: ["kinh-doanh"], manages: [], spend_usd: 2, grants: { ...NONE, brains: { Gone: { level: "view", label: "Gone", missing: true } } },
  sources: {
    brains: { Shop: { "kinh-doanh": "edit" }, Gone: { person: "view" }, "Cong-ty": { company: "view", person: "edit" } },
    connections: { c1: { "kinh-doanh": "safe" } },
    ai_accounts: [{ ...KEY, from: ["kinh-doanh"] }], models: { openrouter: { "kinh-doanh": ["m1", "m2"] } },
    background: { "kinh-doanh": "loop" }, channels: { telegram: ["kinh-doanh"] }, spend_usd: "person" },
};
const OPT = {
  lang: "vi", teams: TEAMS, company_brain: { name: "Cong-ty", label: "Công ty" },
  brains: [{ name: "Shop", label: "Shop" }, { name: "Cong-ty", label: "Công ty" }],
  connections: [{ id: "c1", label: "POS", enabled: true }],
  ai_accounts: [{ ...KEY, label: "Key chung", kind: "api" }, { ...PLAN, label: "Claude", kind: "plan" }],
  models: { openrouter: ["m1", "m2", "m3"], "anthropic-cli": [] },
};
const PEOPLE = [
  AN,
  { ...AN, joined: false, invite: { created: NOW, expires: NOW + 600 } },
  { ...AN, joined: false, invite: null },
  { ...AN, spent_today: 2 },
  { ...AN, status: "locked", locked_by: "owner", spent_today: 2 },
];

// ---- money, links, states ----
check("limit text", () => assert.equal(P.money(0.42, 2, "vi"), "0,42 / 2 USD"));
check("no limit", () => assert.equal(P.money(0.42, null, "vi"), "0,42 USD, không giới hạn"));
check("no limit, as the server says it", () => assert.equal(P.money(0.42, "unlimited", "en"), "0.42 USD, no limit"));
check("money is never rounded up to the limit", () => {
  assert.equal(P.money(0.999, 1, "vi"), "0,99 / 1 USD");
  assert.equal(P.money(0.29, 1, "vi"), "0,29 / 1 USD");
  assert.equal(P.money(0, 1.5, "vi"), "0,00 / 1,5 USD");
  assert.equal(P.money(0.004, 1, "en"), "< 0.01 / 1 USD");
});
check("a typed limit", () => {
  assert.equal(P.parseLimit("2"), 2);
  assert.equal(P.parseLimit(" 2,5 "), 2.5);
  assert.equal(P.parseLimit("0.01"), 0.01);
  assert.equal(P.parseLimit("10000"), 10000);
  ["", "-1", "abc", "1.000", "1e3", "10001", "2 USD"].forEach((x) => assert.equal(P.parseLimit(x), null, x));
});
check("a limit goes into its box as it can be typed", () => {
  [0, 1, 2.5, 1500, 0.01].forEach((n) => ["vi", "en"].forEach((l) => assert.equal(P.parseLimit(P.limitInput(n, l)), n, n + l)));
  assert.equal(P.limitInput(2.5, "vi"), "2,5");
  assert.equal(P.limitInput(null, "vi") + P.limitInput("unlimited", "vi"), "");
});
check("a local address is warned about", () => assert.ok(P.isLocalOrigin("http://127.0.0.1:7787")));
check("which addresses are local", () => {
  ["http://localhost:7777", "http://[::1]:7777", "http://app.localhost", "http://127.9.0.1", "http://0.0.0.0:80", "nonsense"]
    .forEach((o) => assert.ok(P.isLocalOrigin(o), o));
  ["https://os.example.com", "http://192.168.1.9:7777", "https://localhost.example.com", "https://127.example.com"]
    .forEach((o) => assert.ok(!P.isLocalOrigin(o), o));
});
check("the invite link is made from the page's address", () => {
  assert.equal(P.inviteUrl("https://os.example.com", "/invite#abc"), "https://os.example.com/invite#abc");
  assert.equal(P.inviteUrl("https://os.example.com/", "/invite#abc"), "https://os.example.com/invite#abc");
  ["//evil.example/x", "https://evil.example", "", null].forEach((p) => assert.equal(P.inviteUrl("https://os.example.com", p), ""));
});
check("states", () => assert.deepEqual(PEOPLE.map(P.stateOf), ["active", "invited", "expired", "capped", "locked"]));
check("more states", () => {
  assert.equal(P.stateOf({ ...AN, status: "locked", leaving: true }), "leaving");
  assert.equal(P.stateOf({ ...AN, invite: { created: NOW, expires: NOW + 9 } }), "reset", "waits for a new password");
  assert.equal(P.stateOf({ ...AN, joined: false, invite: { created: 1, expires: 2 } }), "expired");
  assert.equal(P.stateOf({ ...AN, record: false }), "none", "an account nobody gave a record");
  assert.equal(P.stateOf({ ...AN, limit: "unlimited", spent_today: 99 }), "active");
  P.STATES.forEach((s) => assert.ok(WORDS.vi["state_" + s] && WORDS.en["state_" + s], s));
});

// ---- names ----
check("a sign-in name is made from the name", () => {
  assert.equal(P.suggestId("Nguyễn Thị Ánh Đào"), "nguyen-thi-anh-dao");
  assert.equal(P.suggestId("  Đỗ  (Kho) "), "do-kho");
  assert.equal(P.suggestId("张伟"), "");
  assert.ok(P.suggestId("a".repeat(39) + " b").length <= 40);
  assert.ok(!/-$/.test(P.suggestId("a".repeat(39) + " b")));
});
check("a sign-in name is checked while typing", () => {
  const people = [{ id: "an" }];
  assert.equal(P.idProblem("binh", people), "");
  assert.equal(P.idProblem("", people), "id_empty");
  assert.equal(P.idProblem("an", people), "id_taken");
  assert.equal(P.idProblem("owner", people), "id_taken");
  ["Binh", "bình", "-a", "a b", "a".repeat(41), "<img>"].forEach((x) => assert.equal(P.idProblem(x, people), "id_bad", x));
});

// ---- rights and where they come from ----
check("where a grant comes from", () => assert.equal(P.grantRows(AN, OPT)[0].from, "Kinh doanh"));
const row = (rows, kind, id) => rows.find((r) => r.kind === kind && r.id === id);
check("every right, with its level in words", () => {
  const rows = P.grantRows(AN, OPT);
  assert.equal(row(rows, "brain", "Shop").level, "Sửa");
  assert.equal(row(rows, "connection", "c1").label, "POS");
  assert.equal(row(rows, "connection", "c1").level, "Ghi nháp");
  assert.equal(row(rows, "ai", P.accountKey(KEY)).label, "Key chung");
  assert.equal(row(rows, "ai", P.accountKey(KEY)).level, "OpenRouter: m1, m2");
  assert.equal(row(rows, "background", "background").level, "Nhắc hẹn và vòng lặp");
  assert.equal(row(rows, "channel", "telegram").label, "Telegram");
});
check("the highest level counts, and each place is named with its own", () => {
  const r = row(P.grantRows(AN, OPT), "brain", "Cong-ty");
  assert.equal(r.level, "Sửa");
  assert.equal(r.from, "Riêng, Mọi người (Xem)");
});
check("what is gone is shown as gone", () => {
  assert.equal(row(P.grantRows(AN, OPT), "brain", "Gone").missing, true);
  assert.equal(row(P.grantRows(AN, OPT), "brain", "Gone").from, "Riêng");
});
check("every model, when one place gives every model", () => {
  const p = { ...AN, sources: { ...AN.sources, models: { openrouter: { "kinh-doanh": ["m1"], person: null } } } };
  assert.equal(row(P.grantRows(p, OPT), "ai", P.accountKey(KEY)).level, "OpenRouter: mọi model");
});
check("a manager sees what the teams they run give", () => {
  const { sources, grants, record, manages, spend_usd, ...seen } = AN;
  const rows = P.grantRows(seen, { lang: "vi", teams: TEAMS });
  assert.deepEqual(rows.map((r) => r.kind), ["brain", "connection", "ai", "background", "channel"]);
  assert.ok(rows.every((r) => r.from === "Kinh doanh"));
});
check("the rights of one team", () => assert.equal(P.teamRows("kinh-doanh", OPT).length, 5));
check("nobody without a record has rights", () => assert.deepEqual(P.grantRows({ ...AN, sources: {}, teams: [] }, OPT), []));
check("where the limit comes from", () => {
  assert.equal(P.limitFrom(AN, OPT), "Riêng");
  assert.equal(P.limitFrom({ ...AN, sources: { ...AN.sources, spend_usd: "default" } }, OPT), "Mức chung");
  assert.equal(P.limitFrom({ ...AN, sources: { ...AN.sources, spend_usd: "kinh-doanh" } }, OPT), "Kinh doanh");
});

check("what the teams give anyway, for the form", () => {
  const given = P.givenByTeams(AN, OPT);
  assert.equal(given["conn:c1"], "Kinh doanh: Ghi nháp");
  assert.equal(given["brain:Shop"], "Kinh doanh: Sửa");
  assert.equal(given["ai:" + P.accountKey(KEY)], "Kinh doanh: m1, m2");
  assert.equal(given.background, "Kinh doanh: Nhắc hẹn và vòng lặp");
  assert.equal(given["channel:telegram"], "Kinh doanh: Được dùng");
  assert.equal(given["brain:Gone"], undefined, "their own right is in the form itself");
});
check("... and the limit without one of their own", () => {
  const at = (...limits) => {
    const teams = {};
    limits.forEach((usd, i) => { teams["t" + i] = { name: "T" + i, managers: [], grants: NONE, spend_usd: usd }; });
    return P.givenByTeams({ ...AN, teams: Object.keys(teams) }, { ...OPT, teams, default_spend_usd: 1 }).limit;
  };
  assert.equal(at(), "Mức chung: 1 USD mỗi ngày");
  assert.equal(at(null), "Mức chung: 1 USD mỗi ngày");
  assert.equal(at(2, 5, null), "T1: 5 USD mỗi ngày", "the highest counts");
  assert.equal(at(2, "unlimited"), "T1: Không giới hạn");
  assert.equal(at(0.5), "T0: 0,5 USD mỗi ngày", "a team's limit counts also when it is lower");
});

// ---- the rights form ----
const SENT = { brains: { Shop: "edit" }, connections: { c1: "safe" }, ai_accounts: [KEY], models: { openrouter: ["m1", "m2"] },
  background: "loop", channels: ["telegram"] };
check("what a place has goes back as it came", () =>
  assert.deepEqual(P.bodyOf(P.draftOf(SALES, null)), { grants: SENT, spend_usd: null }));
check("an account goes back with exactly three keys", () => {
  const shown = { ...NONE, ai_accounts: [{ ...PLAN, label: "x", kind: "plan", by: "owner", at: 9 }] };
  assert.deepEqual(P.bodyOf(P.draftOf(shown, "unlimited")).grants.ai_accounts, [PLAN]);
});
check("models of a card without an account are not sent", () => {
  const draft = P.draftOf(SALES, null);
  delete draft["ai:" + P.accountKey(KEY)];
  assert.deepEqual(P.bodyOf(draft).grants.models, {});
});
check("somebody else's change and mine both stay", () => {
  const base = P.draftOf(SALES, 1);
  const mine = { ...base, "brain:Cong-ty": "view", limit: 3 };
  delete mine["conn:c1"];
  const theirs = P.draftOf({ ...SALES, background: "", brains: { ...SALES.brains, Kho: { level: "view", label: "Kho" } } }, 1);
  const merged = P.mergeDraft(base, mine, theirs, { ...OPT, brains: [...OPT.brains, { name: "Kho", label: "Kho" }] });
  assert.deepEqual(P.bodyOf(merged), { spend_usd: 3, grants: { ...SENT, connections: {}, background: "",
    brains: { Shop: "edit", Kho: "view", "Cong-ty": "view" } } });
});
check("what I gave that is gone meanwhile is dropped", () => {
  const base = P.draftOf(NONE, null);
  const mine = { ...base, "brain:Cu": "view", ["ai:" + P.accountKey({ ...KEY, added_at: 9 })]: true, "conn:c9": "full", "brain:Shop": "view" };
  const merged = P.mergeDraft(base, mine, base, OPT);
  assert.deepEqual(P.bodyOf(merged).grants.brains, { Shop: "view" });
  assert.deepEqual(P.bodyOf(merged).grants.ai_accounts, []);
  assert.deepEqual(P.bodyOf(merged).grants.connections, {});
});
check("only a plan that is newly shared needs a yes", () => {
  const plan = "ai:" + P.accountKey(PLAN), base = P.draftOf(NONE, null);
  assert.deepEqual(P.newPlans(base, { ...base, [plan]: true }, OPT), [P.accountKey(PLAN)]);
  assert.deepEqual(P.newPlans({ ...base, [plan]: true }, { ...base, [plan]: true }, OPT), []);
  assert.deepEqual(P.newPlans(base, { ...base, ["ai:" + P.accountKey(KEY)]: true }, OPT), []);
});
check("the drafts are never changed in place", () => {
  const base = Object.freeze(P.draftOf(SALES, 1));
  P.mergeDraft(base, base, base, OPT);
  P.bodyOf(base);
});

// ---- the address of the page ----
check("the open tab and person are in the address", () => {
  assert.deepEqual(P.routeOf("#people/an"), { tab: "people", id: "an" });
  assert.deepEqual(P.routeOf("#teams/kinh-doanh"), { tab: "teams", id: "kinh-doanh" });
  assert.deepEqual(P.routeOf("#settings"), { tab: "settings", id: "" });
  ["", "#nope/an", "#people/<img>", "#__proto__"].forEach((h) => assert.deepEqual(P.routeOf(h), { tab: "people", id: "" }, h));
  assert.equal(P.hashOf({ tab: "teams", id: "kd" }), "#teams/kd");
  assert.equal(P.hashOf({ tab: "people", id: "" }), "#people");
});

// ---- why a manager cannot press something ----
check("a missing button is explained", () => {
  const no = { lock: false, unlock: false, invite_again: false };
  const seen = (more) => P.whyNot({ ...AN, can: no, elsewhere: false, ...more });
  assert.equal(seen({ leaving: true, status: "locked", locked_by: "owner" }), "why_leaving");
  assert.equal(seen({ status: "locked", locked_by: "owner" }), "why_locked");
  assert.equal(seen({ role: "manager" }), "why_manager");
  assert.equal(seen({ elsewhere: true }), "why_elsewhere");
  assert.equal(P.whyNot({ ...AN, can: { ...no, lock: true } }), "why_joined");
  assert.equal(P.whyNot({ ...AN, joined: false, can: { lock: true, unlock: false, invite_again: false }, elsewhere: false }), "why_link");
  assert.equal(P.whyNot({ ...AN, joined: false, can: { lock: true, unlock: false, invite_again: true } }), "");
});

// ---- what the files may not do ----
check("names go in as text", () => assert.ok(!/innerHTML/.test(source)));
check("no other way to write HTML or run text", () =>
  assert.ok(!/outerHTML|insertAdjacentHTML|document\.write|DOMParser|srcdoc|\beval\b|new Function|javascript:/.test(source)));
check("no alert, and nothing is kept in the browser", () =>
  assert.ok(!/\b(alert|prompt|confirm)\(|localStorage\.(set|remove)|sessionStorage|indexedDB|document\.cookie|console\./.test(source)));
check("no address outside this server", () => {
  const all = source + read("page.html") + read("page.css");
  const found = (all.match(/(https?:)?\/\/[a-z0-9.-]+\.[a-z]{2,}/gi) || []).filter((u) => !/^http:\/\/www\.w3\.org$/.test(u));
  assert.deepEqual(found, []);
});
check("files stay small", () => SCRIPTS.forEach((f) =>
  f === "page-words.js" || assert.ok(read(f).split("\n").length <= 400, f + " " + read(f).split("\n").length)));
check("no em dash", () => assert.ok(!/\u2014/.test(source + read("page.html") + read("page.css") + read("plugin.yaml"))));

// ---- words ----
const code = SCRIPTS.filter((f) => f !== "page-words.js").map(read).join("\n");
const used = new Set([...code.matchAll(/"([a-z][a-z0-9]*(?:_[a-z0-9]+)*)"/g)].map((m) => m[1]));
const asked = [...code.matchAll(/\bw\("([a-z0-9_]+)"(\s*\+)?/g)];
const missingWords = [];
asked.filter((m) => !m[2]).forEach((m) => ["vi", "en"].forEach((l) => { if (!WORDS[l][m[1]]) missingWords.push(l + ":" + m[1]); }));
Object.keys({ ...WORDS.vi, ...WORDS.en }).forEach((k) => ["vi", "en"].forEach((l) => { if (!WORDS[l][k]) missingWords.push(l + ":" + k); }));
check("every word has vi and en", () => assert.deepEqual(missingWords, []));
check("vi and en fill in the same things", () => {
  const holes = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
  assert.deepEqual(Object.keys(WORDS.vi).filter((k) => holes(WORDS.vi[k]) !== holes(WORDS.en[k])), []);
});
check("no word is left over", () => {
  // Keys put together from a kind and a level of the register, and those asked for by a helper of page.js.
  const prefixes = [...asked.filter((m) => m[2]).map((m) => m[1]), "from_", "brain_", "connection_", "background_"];
  assert.deepEqual(Object.keys(WORDS.vi).filter((k) => !used.has(k) && !prefixes.some((p) => k.startsWith(p))), []);
});
check("words of the design", () => {
  assert.equal(WORDS.vi.tab_people, "Người");
  assert.equal(WORDS.vi.warn_brain, "Người này sẽ đọc được mọi ghi chú và trí nhớ trong bộ não {name}.");
  assert.equal(WORDS.vi.warn_plan, "Nhiều người dùng chung một gói cá nhân nằm ngoài cách dùng thông thường của nhà cung cấp. Tài khoản có thể bị khóa.");
  assert.equal(WORDS.vi.warn_limit, "Hạn mức chỉ tính tiền API. Lượt chạy bằng gói cá nhân không bị chặn.");
  assert.ok(!/trần(?![a-zà-ỹ])/i.test(JSON.stringify(WORDS.vi)), "one word for it: hạn mức");
});
check("a word is filled in as text", () => assert.equal(P.word("warn_brain", { name: "<b>{name}</b>" }, "vi"),
  "Người này sẽ đọc được mọi ghi chú và trí nhớ trong bộ não <b>{name}</b>."));

// ---- the look: the dashboard's own colours, sizes and corners ----
const css = read("page.css").replace(/\/\*[\s\S]*?\*\//g, "");
check("colours come from the dashboard's variables", () => {
  assert.ok(!/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(|gradient/i.test(css));
  const theme = ["style.css", "ui-kit.css"].map((f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8")).join("\n");
  assert.deepEqual([...new Set([...css.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]))].filter((v) => !(theme + css).includes(v + ":")), []);
});
check("text sizes and corners are those of the kit", () => {
  const sizes = [...css.matchAll(/font-size:\s*([\d.]+)px/g)].map((m) => Number(m[1]));
  assert.ok(sizes.every((s) => [13, 14, 16, 20, 28, 36].includes(s)), String(sizes));
  const corners = [...css.matchAll(/border-radius:\s*([^;}]+)/g)].map((m) => m[1].trim());
  assert.ok(corners.every((r) => ["0", "4px", "8px", "50%"].includes(r)), String(corners));
});

check("a model without a price is marked", () => {
  assert.equal(WORDS.vi.model_unpriced, "Chưa có giá: người có hạn mức không dùng được");
  assert.equal(WORDS.en.model_unpriced, "No price yet: not for people with a limit");
  const opt = { ...OPT, unpriced: { openrouter: ["m2"] } };
  assert.deepEqual([P.isUnpriced(opt, "openrouter", "m2"), P.isUnpriced(opt, "openrouter", "m1"), P.isUnpriced(opt, "anthropic-cli", "m2"),
    P.isUnpriced(OPT, "openrouter", "m2")], [true, false, false, false]);
  assert.match(read("page-rights.js"), /P\.isUnpriced\(P\.S\.options, card, item\.label\) \? w\("model_unpriced"\)/);
});

// ---- beside the dashboard ----
check("an open page looks again by itself, but never under somebody who is doing something", () => {
  const calm = { state: true, hidden: false, dialog: false, typing: false, busy: false, tab: "people" };
  assert.equal(P.looksAgain(calm), true);
  assert.equal(P.looksAgain({ ...calm, tab: "teams" }), true);
  [{ state: false }, { hidden: true }, { dialog: true }, { typing: true }, { busy: true }, { tab: "settings" }]
    .forEach((now) => assert.equal(P.looksAgain({ ...calm, ...now }), false, JSON.stringify(now)));
  assert.match(read("page-app.js"), /setInterval\(/);
});
check("a list of models says where the missing ones come from", () => {
  assert.equal(WORDS.vi.models_more, "Thiếu model? Ở trang Models, mở thẻ {card} và bấm vào ô model để tải danh sách mới, rồi quay lại đây.");
  ["models_more", "models_unknown"].forEach((k) => assert.match(read("page-rights.js"), new RegExp(`w\\("${k}", \\{ card: `)));
});
check("a brain made here is in the dashboard's brain list at once", () => {
  let asked = 0;
  P.reloadBrains({ parent: { JavisBrains: { reload: () => { asked++; } } } });
  assert.equal(asked, 1);
  P.reloadBrains({ parent: {} });                                                     // opened on its own
  P.reloadBrains({ get parent() { throw new Error("another site"); } });
  assert.match(read("page-setup.js"), /made = r\.name;[\s\S]{0,120}P\.reloadBrains\(root\)/);
});

console.log(failed ? failed + " FAILED" : "ALL OK");
process.exit(failed ? 1 : 0);
