/* Making a group and its info panel, on the Groups page of an account that is not the owner (dashboard/member-group-info.js,
   member-group-panel.js, 2027-01-02). Section 9 of docs/superpowers/specs/2027-01-02-thinkos-business-chang-2-design.md.

       node tests/js/test_member_group_info.js

   The page runs in _groups_page.js with its real panels; `groupServer` below answers as server/group_manage.py does. */
"use strict";
const { assert, read, vi, en, t, FILES, settle, group, open, check, run } = require("./_groups_page.js");
const P = require("../../dashboard/member-group-info.js");

const person = (id, name) => ({ user_id: id, name }), agent = (slug, name) => ({ slug, name });
const AN = person("an", "An"), HA = person("ha", "Hà"), BINH = person("binh", "Bình"), VY = person("vy", "Vy");
const brain = (id, agents) => ({ id, name: id, agents: agents || [] });
const team = (id, brains, people) => ({ business_team: id, name: "Team " + id, brains, people: people || [] });
const LIMITS = { people: 50, agents: 10 };
const ONE = { teams: [team("u1", [brain("Shop", [agent("viet-bai", "Viết bài"), agent("video", "Video")])], [BINH, HA])], limits: LIMITS };
const TWO = { teams: [team("u1", [brain("Shop", [agent("viet-bai", "Viết bài")]), brain("Kho", [agent("viet-bai", "Viết bài"), agent("kho", "Coi kho")])], [BINH, HA]),
  team("u2", [brain("Lop")], [HA, VY])], limits: LIMITS };
const many = (n) => Array.from({ length: n }, (_, i) => person("p" + i, "Người " + i));

// A group and its routes. `g` is the truth; `say(tail, body)` may answer instead of it.
function groupServer(more) {
  const sv = Object.assign({ manage: true, inside: true, name: "Nội dung", status: "active", muted: false, people: [AN, HA], agents: [{ ref: "viet-bai", name: "Viết bài", mine: true }],
    team: [AN, HA, BINH, VY], all: [agent("viet-bai", "Viết bài"), agent("video", "Video")], say: () => null, got: [] }, more);
  const no = (status, error, code, who) => ({ ok: false, status, error, code, who });
  sv.post = async (body, p) => {
    const tail = p.split("/").pop();
    sv.got.push([tail, body]);
    const said = await sv.say(tail, body);
    if (said) return said;
    if (tail === "mute") { sv.muted = body.on; return { ok: true, muted: body.on }; }
    if (!sv.manage) return no(403, "Chỉ quản lý của team này sửa được nhóm.");
    if (sv.status === "archived") return no(409, "Nhóm đã lưu trữ. Chỉ chủ máy mở lại được.", "archived");
    if (tail === "update") { if (body.name) sv.name = body.name; if (body.archived) sv.status = "archived"; return { ok: true }; }
    if (tail === "people") {
      const bad = body.remove.filter((id) => !sv.people.some((x) => x.user_id === id)).concat(body.add.filter((id) => !sv.team.some((x) => x.user_id === id)));
      if (bad.length) return no(400, "Có người không chọn được.", "bad_people", bad.slice(0, 20));
      sv.people = sv.people.filter((x) => !body.remove.includes(x.user_id)).concat(sv.team.filter((x) => body.add.includes(x.user_id)));
      sv.inside = sv.people.includes(AN);
      return { ok: true, people: sv.people };
    }
    const bad = body.add.filter((s) => !sv.all.some((a) => a.slug === s));
    if (bad.length) return no(400, "Có trợ lý không chọn được.", "bad_agents", bad);
    sv.agents = sv.agents.filter((a) => !body.remove.includes(a.ref)).concat(sv.all.filter((a) => body.add.includes(a.slug)).map((a) => ({ ref: a.slug, name: a.name, mine: true })));
    return { ok: true, agents: sv.agents };
  };
  Object.defineProperty(sv, "teams", { enumerable: true, get: () => (sv.inside || sv.manage) && !sv.gone ? [group("t1", { name: sv.name, inside: sv.inside, can_manage: sv.manage, status: sv.status })] : [] });
  Object.defineProperty(sv, "detail", { enumerable: true, get: () => Object.assign({ team: { team_id: "t1", name: sv.name, status: sv.status, muted: sv.muted, business_team_name: "Kinh doanh", inside: sv.inside, can_manage: sv.manage },
    people: sv.people, agents: sv.agents }, sv.manage && sv.status === "active" ? { options: { people: sv.team.filter((x) => !sv.people.includes(x)),
      agents: sv.all.filter((a) => !sv.agents.some((b) => b.ref === a.slug)), limits: LIMITS } } : {}) });
  return sv;
}
// The harness copies what it is given; `sv` must stay the one object, so its getters are put on the copy.
async function page(sv, more) {
  const p = await open(sv, Object.assign({ plug: "real" }, more));
  ["teams", "detail"].forEach((k) => { const d = Object.getOwnPropertyDescriptor(sv, k); if (d && d.get) Object.defineProperty(p.sv, k, d); });
  const doc = p.doc, q = (s) => doc.querySelector(s);
  return Object.assign(p, { q, qq: (s) => doc.querySelectorAll(s), up: () => !!q(".gchat-panel"), asked2: () => q(".gchat-ask"),
    press: async (s) => { const e = typeof s === "string" ? q(s) : s; assert.ok(e, "nothing to press: " + s); e.click(); await settle(); },
    write: async (s, words) => { q(s).type(words); await settle(); },
    part: (kind) => q('[data-part="' + kind + '"]'),
    names: (kind, out) => q('[data-part="' + kind + '"]').querySelectorAll(".gchat-one").filter((e) => e.classList.contains("out") === !!out).map((e) => e.querySelector("b").textContent),
    can: (kind) => q('[data-part="' + kind + '"]').querySelectorAll(".gchat-put").map((e) => e.querySelector("b").textContent),
    pick: async (kind, id) => { const part = q('[data-part="' + kind + '"]'), add = part.querySelector(".gchat-add"); if (add && add.getAttribute("aria-expanded") === "false") add.click();
      await p.press(part.querySelector('[data-put="' + id + '"]')); },
    out: async (kind, id) => p.press(q('[data-part="' + kind + '"]').querySelector('[data-take="' + id + '"]')),
    radio: async (what, id) => { const i = q('[data-radio="' + what + '"]').querySelector('input[value="' + id + '"]'); i.checked = true; i.fire("change"); await settle(); },
    key2: async (k, more) => { const e = (doc.activeElement || doc.body).fire("keydown", Object.assign({ key: k }, more)); await settle(); return e; },
    save: async () => p.press("[data-save]"), panel: () => q(".gchat-panel").textContent, bad: (kind) => q("#gchat-" + kind + "E").textContent });
}
async function info(sv, more) { const p = await page(sv, more); await p.tap('[data-open="t1"]'); await p.tap("[data-info]"); return p; }
async function creating(options, make, more) {
  const p = await page({ may_create: true, teams: [], options, make: make || (() => ({ ok: true, team_id: "t9" })) }, more);
  p.made = () => p.calls.filter((c) => c.path === "/me/teams" && c.body).map((c) => c.body);
  p.actions.teams(); await settle();
  return p;
}

// ---- the rules ----
check("one team and one brain are picked already; with two nothing is", () => {
  assert.deepEqual(P.start(ONE), { team: "u1", brain: "Shop" });
  assert.deepEqual(P.start(TWO), { team: "", brain: "" });
  assert.deepEqual(P.start({ teams: [] }), { team: "", brain: "" });
});
check("changing the brain drops assistants of the other, and keeps the people", () => {
  const after = P.pickBrain({ name: "x", team: "u1", brain: "Shop", people: ["ha"], agents: ["viet-bai"] }, "Kho");
  assert.deepEqual([after.agents, after.people, after.brain], [[], ["ha"], "Kho"]);
  const same = { name: "", team: "u1", brain: "Shop", people: [], agents: ["viet-bai"] };
  assert.deepEqual(P.pickBrain(same, "Shop").agents, ["viet-bai"]);
});
check("changing the team keeps only who is in the new one too", () => {
  const after = P.pickTeam({ name: "x", team: "u1", brain: "Shop", people: ["ha", "binh"], agents: ["viet-bai"] }, TWO, "u2");
  assert.deepEqual([after.team, after.brain, after.people, after.agents], ["u2", "Lop", ["ha"], []]);
});
check("nothing chosen but a name is enough", () => {
  const body = P.createBody({ req: "r1", name: "  Nội dung ", team: "u1", brain: "Shop", people: [], agents: [] });
  assert.deepEqual(body, { client_req_id: "r1", name: "Nội dung", business_team: "u1", brain: "Shop", people: [], agents: [] });
});
check("only what changed is sent", () => {
  assert.deepEqual(P.changes(["a", "b"], ["b", "c"]), { add: ["c"], remove: ["a"] });
  assert.deepEqual(P.changes(["a"], ["a"]), { add: [], remove: [] });
});
check("a newer group under a draft: what has happened drops out, the rest stays", () => {
  const draft = { name: "Mới", people: { add: ["binh", "vy"], remove: ["ha"] }, agents: { add: ["video", "moi"], remove: ["viet-bai"] } };
  const now = { team: { name: "Nội dung" }, people: [AN, BINH], agents: [{ ref: "video" }, { ref: "viet-bai" }, { ref: "moi" }], options: { people: [VY], agents: [agent("moi", "Mới")] } };
  // "moi" is in the group and offered too: the one in it was deleted, the one offered was made again.
  assert.deepEqual(P.rebase(draft, now), { name: "Mới", people: { add: ["vy"], remove: [] }, agents: { add: ["moi"], remove: ["viet-bai"] } });
  assert.equal(P.rebase(Object.assign({}, draft, { name: "Nội dung" }), now).name, null);
});

check("an assistant made again under its old slug is only added", () => {
  const now = { team: { name: "A" }, people: [AN], agents: [{ ref: "moi" }], options: { people: [], agents: [agent("moi", "Mới")] } };
  assert.deepEqual(P.calls({ name: null, people: { add: [], remove: [] }, agents: { add: ["moi"], remove: ["moi"] } }, now), [{ what: "agents", tail: "/agents", body: { add: ["moi"], remove: [] } }]);
});

// ---- making a group ----
check("the form: one team and brain as words, the owner's sentence, nobody picked", async () => {
  const p = await creating(ONE);
  assert.ok(p.panel().includes(vi["mg.owner_reads"]) && p.panel().includes("Team u1") && p.panel().includes("Shop"));
  assert.equal(p.qq("[data-radio]").length, 0);
  assert.deepEqual([p.names("people"), p.names("agents"), p.can("people")], [[vi["mg.you"]], [], ["Bình", "Hà"]], "the maker is always in it");
  assert.equal(p.doc.activeElement.tagName, "H2");
});
check("made: the body, then the list is read and the group is opened", async () => {
  const p = await creating(ONE, () => { p.sv.teams = [group("t9", { name: "Nội dung" })]; return { ok: true, team_id: "t9" }; });
  await p.write("#gchatName", "Nội dung");
  await p.pick("people", "binh");
  await p.pick("agents", "viet-bai");
  await p.press("[data-make]");
  const [body] = p.made();
  assert.ok(body.client_req_id);
  assert.deepEqual(Object.assign({}, body, { client_req_id: "" }), { client_req_id: "", name: "Nội dung", business_team: "u1", brain: "Shop", people: ["binh"], agents: ["viet-bai"] });
  assert.ok(!p.up() && p.view() === "chat" && p.text(".gchat-head h2") === "Nội dung");
});
check("pressing twice sends one id, and once", async () => {
  let go; const p = await creating(ONE, () => new Promise((r) => { go = r; }));
  await p.write("#gchatName", "A");
  p.q("[data-make]").click(); p.q("[data-make]").click(); await settle();
  assert.equal(p.made().length, 1);
  go({ drop: true }); await settle();
  await p.press("[data-make]");
  assert.equal(p.made().length, 2);
  assert.equal(new Set(p.made().map((b) => b.client_req_id)).size, 1, "no answer came: the same id");
});
check("each form that is opened has an id of its own", async () => {
  const p = await creating(ONE);
  await p.write("#gchatName", "A"); await p.press("[data-make]");
  p.actions.teams(); await settle();
  await p.write("#gchatName", "B"); await p.press("[data-make]");
  assert.equal(new Set(p.made().map((b) => b.client_req_id)).size, 2);
});
check("a name, a team and a brain are asked for at their field, and nothing is sent", async () => {
  const p = await creating(TWO);
  await p.press("[data-make]");
  assert.equal(p.q("#gchatNameE").textContent, vi["mg.need_name"]);
  assert.equal(p.q("#gchatName").getAttribute("aria-invalid"), "true");
  assert.equal(p.doc.activeElement.id, "gchatName");
  await p.write("#gchatName", "A");
  assert.equal(p.q("#gchatNameE").textContent, "");
  await p.press("[data-make]");
  assert.ok(p.q("#gchat-teamE").textContent === vi["mg.need_team"]);
  await p.radio("team", "u1");
  await p.press("[data-make]");
  assert.ok(p.q("#gchat-brainE").textContent === vi["mg.need_brain"] && !p.made().length);
  await p.radio("brain", "Kho");
  assert.deepEqual(p.can("agents"), ["Viết bài", "Coi kho"]);
});
check("a refusal names who, and keeps the form", async () => {
  const p = await creating(ONE, () => ({ ok: false, status: 400, error: "Có người không chọn được.", code: "bad_people", who: ["binh", "ai-do"] }));
  await p.write("#gchatName", "Nội dung"); await p.pick("people", "binh"); await p.pick("people", "ha");
  await p.press("[data-make]");
  assert.ok(p.up() && p.q("#gchatName").value === "Nội dung" && p.names("people").length === 3);
  assert.ok(p.bad("people").includes("Bình") && p.bad("people").endsWith(t("mg.who", { names: "Bình" })), "no id alone: " + p.bad("people"));
  assert.ok(p.qq(".gchat-one.bad").length === 1 && p.q(".gchat-one.bad").textContent.includes(vi["mg.cannot"]));
  await p.out("people", "binh");
  assert.equal(p.bad("people"), "");
  await p.press("[data-make]");
  assert.deepEqual(p.made()[1].people, ["ha"]);
  assert.equal(p.made()[0].client_req_id, p.made()[1].client_req_id);
});
check("`who` cut at 20 does not read as everybody", async () => {
  const all = many(25), p = await creating({ teams: [team("u1", [brain("Shop")], all)], limits: LIMITS },
    (b) => ({ ok: false, status: 400, error: "x", code: "bad_people", who: b.people.slice(0, 20) }));
  await p.write("#gchatName", "A");
  for (const x of all) await p.pick("people", x.user_id);
  await p.press("[data-make]");
  assert.ok(p.bad("people").includes(vi["mg.who_more"].split("{")[0]), p.bad("people"));
});
check("sent without an answer, then changed: the brain is held, and a group made before says so", async () => {
  const answers = [{ drop: true }, { ok: false, status: 400, error: "Có người không chọn được.", code: "bad_people", who: ["binh"] }, { ok: true, team_id: "t9", duplicate: true }];
  const p = await creating(TWO, () => answers.shift());
  await p.write("#gchatName", "A"); await p.radio("team", "u1"); await p.radio("brain", "Shop"); await p.pick("people", "binh");
  await p.press("[data-make]");
  assert.ok(p.panel().includes(vi["mg.err_make"]));
  assert.ok(p.qq("[data-radio] input").every((i) => i.disabled), "in another brain the same id would make a second group");
  await p.press("[data-make]");
  assert.ok(p.qq("[data-radio] input").every((i) => i.disabled), "a refusal now says nothing about the first try");
  await p.out("people", "binh");
  await p.press("[data-make]");
  assert.equal(new Set(p.made().map((b) => b.client_req_id)).size, 1);
  assert.ok(p.up() && p.panel().includes(vi["mg.made_before"]), "the server gives back the first one, whatever was sent now");
  p.sv.teams = [group("t9")];
  await p.press("[data-open-made]");
  assert.ok(!p.up() && p.view() === "chat");
});
check("the first try never arrived: the group made now is this one, and is opened", async () => {
  const answers = [{ drop: true }, { ok: true, team_id: "t9" }], p = await creating(ONE, () => answers.shift());
  await p.write("#gchatName", "A"); await p.press("[data-make]");
  p.sv.teams = [group("t9")];
  await p.write("#gchatName", "B"); await p.press("[data-make]");
  assert.ok(!p.up() && p.view() === "chat", "nothing of before is there to explain");
});
check("sent without an answer, the same again: nothing to explain", async () => {
  const answers = [{ drop: true }, { ok: true, team_id: "t9", duplicate: true }], p = await creating(ONE, () => answers.shift());
  await p.write("#gchatName", "A"); await p.press("[data-make]"); await p.press("[data-make]");
  assert.ok(!p.up());
});
check("closed while it is not known: says so, and the list is read again", async () => {
  const p = await creating(ONE, () => ({ drop: true }));
  await p.write("#gchatName", "A"); await p.press("[data-make]");
  const before = p.asked(/^\/me\/teams$/);
  await p.press(".gchat-ph [data-shut]");
  assert.ok(p.asked2().textContent.includes(vi["mg.unsure_p"]));
  await p.press("[data-yes]");
  assert.ok(!p.up() && p.asked(/^\/me\/teams$/) > before);
});
check("closed while it is on its way: the list is read once the answer is in", async () => {
  let go; const p = await creating(ONE, () => new Promise((r) => { go = r; }));
  await p.write("#gchatName", "A"); await p.press("[data-make]");
  await p.key2("Escape"); await p.press("[data-yes]");
  const before = p.asked(/^\/me\/teams$/);
  p.sv.teams = [group("t9")];
  go({ ok: true, team_id: "t9" }); await settle();
  assert.ok(p.asked(/^\/me\/teams$/) > before && p.view() === "list");
});
check("Enter in the name sends, but not while letters are being put together", async () => {
  const p = await creating(ONE);
  await p.write("#gchatName", "A");
  await p.key2("Enter", { isComposing: true });
  assert.equal(p.made().length, 0);
  await p.key2("Enter");
  assert.equal(p.made().length, 1);
});
check("nobody to add, no assistant, no brain: said in words, and a group can still be made", async () => {
  const p = await creating({ teams: [team("u1", [brain("Shop")])], limits: LIMITS });
  assert.ok(p.panel().includes(vi["mg.no_people_new"]) && p.panel().includes(vi["mg.no_agents_new"]) && p.q("[data-make]"));
  const none = await creating({ teams: [], limits: LIMITS });
  assert.ok(none.panel().includes(vi["mg.no_brain"]) && !none.q("[data-make]") && none.q(".gchat-pf [data-shut]"));
});
check("many people: a search without accents; few: none", async () => {
  const p = await creating({ teams: [team("u1", [brain("Shop")], many(30).concat(BINH))], limits: LIMITS });
  assert.ok(!p.part("people").querySelector(".gchat-find").hidden);
  p.part("people").querySelector("[data-find]").type("binh");
  assert.deepEqual(p.can("people"), ["Bình"]);
  p.part("people").querySelector("[data-find]").type("zzz");
  assert.ok(p.part("people").textContent.includes(vi["mg.no_match"]));
  assert.ok((await creating(ONE)).part("people").querySelector(".gchat-find").hidden);
});
check("the limit counts the maker; at it nobody more is offered", async () => {
  const p = await creating({ teams: [team("u1", [brain("Shop")], many(5))], limits: { people: 3, agents: 10 } });
  await p.pick("people", "p0"); await p.pick("people", "p1");
  assert.ok(p.can("people").length === 0 && p.part("people").textContent.includes(t("mg.full_people", { n: 3 })));
  await p.out("people", "p0");
  assert.equal(p.can("people").length, 4);
});
check("two of one name say which is which, also in a refusal", async () => {
  const p = await creating({ teams: [team("u1", [brain("Shop")], [person("lan-1", "Lan"), person("lan-2", "Lan")])], limits: LIMITS },
    () => ({ ok: false, status: 400, error: "x", code: "bad_people", who: ["lan-2"] }));
  assert.ok(p.part("people").textContent.includes("lan-1"));
  await p.write("#gchatName", "A"); await p.pick("people", "lan-2"); await p.press("[data-make]");
  assert.ok(p.bad("people").includes("Lan (lan-2)"));
});

// ---- the info panel ----
const edits = (p) => p.qq(".gchat-pb input, .gchat-pb [data-add], .gchat-pb [data-take], .gchat-pb [data-put], [data-save], [data-archive]").length;
check("a member sees who is in it, the owner's sentence and mute; no editing control", async () => {
  const p = await info(groupServer({ manage: false, agents: [{ ref: "viet-bai", name: "Viết bài", mine: false }] }));
  assert.equal(edits(p), 0);
  assert.deepEqual(p.names("people"), ["An (bạn)", "Hà"]);
  assert.ok(p.panel().includes(vi["mg.owner_reads"]) && p.q("[data-mute]") && p.panel().includes("Nội dung"));
  assert.ok(p.part("agents").querySelector(".gchat-one").textContent.includes(vi["mg.not_yours"]), "an assistant they may not use is marked");
});
check("the owner can read this is always there", async () => {
  for (const more of [{}, { inside: false, people: [HA] }, { status: "archived" }, { manage: false }]) {
    assert.ok((await info(groupServer(more))).panel().includes(vi["mg.owner_reads"]), JSON.stringify(more));
  }
});
check("adding says what they will see before it is sent; only the change goes out", async () => {
  const sv = groupServer(), p = await info(sv);
  assert.ok(!p.q("[data-save]") && !p.panel().includes(vi["mg.from_now"]));
  await p.pick("people", "binh");
  assert.ok(p.panel().includes(vi["mg.from_now"]) && !sv.got.length);
  await p.save();
  assert.deepEqual(sv.got, [["people", { add: ["binh"], remove: [] }]]);
  assert.ok(p.names("people").includes("Bình") && !p.q("[data-save]") && p.panel().includes(vi["mg.saved"]));
});
check("taking out asks first and names who; no means nothing was sent", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.out("people", "ha");
  assert.deepEqual(p.names("people", true), ["Hà"]);
  await p.save();
  assert.ok(p.asked2().textContent.includes("Hà") && !sv.got.length);
  await p.press(".gchat-ask [data-shut]");
  assert.ok(!sv.got.length && p.q("[data-save]"), "the choice is still there");
  await p.save(); await p.press("[data-yes]");
  assert.deepEqual(sv.got, [["people", { add: [], remove: ["ha"] }]]);
});
check("name, people and assistants: three calls, each only when it changed", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Nội dung 2"); await p.pick("people", "vy"); await p.pick("agents", "video"); await p.out("agents", "viet-bai");
  await p.save();
  assert.deepEqual(sv.got, [["update", { name: "Nội dung 2" }], ["people", { add: ["vy"], remove: [] }], ["agents", { add: ["video"], remove: ["viet-bai"] }]]);
  assert.equal(p.text(".gchat-head h2"), "Nội dung 2", "the page behind it follows");
});
check("one saved and one refused: said as it is, and only the rest is sent again", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.pick("people", "binh"); await p.pick("people", "vy"); await p.pick("agents", "video");
  sv.team = [AN, HA, VY];
  await p.save();
  assert.ok(p.panel().includes(t("mg.saved_some", { done: vi["mg.part_agents"], left: vi["mg.part_people"] })), p.panel());
  assert.ok(p.bad("people").includes("Bình") && !p.bad("people").includes("Vy"));
  assert.ok(p.names("people").includes("Bình") && p.names("people").includes("Vy"), "what was picked stays");
  sv.got.length = 0;
  await p.out("people", "binh"); await p.save();
  assert.deepEqual(sv.got, [["people", { add: ["vy"], remove: [] }]]);
});
check("no answer, but it was saved: the group is read again and says so", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.pick("people", "binh");
  sv.say = () => { sv.people = [AN, HA, BINH]; return { drop: true }; };
  await p.save();
  assert.ok(!p.q("[data-save]") && p.panel().includes(vi["mg.saved"]) && p.names("people").includes("Bình"));
});
check("no answer and not saved: it stays, to be sent again", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.pick("people", "binh");
  sv.say = () => ({ drop: true });
  await p.save();
  assert.ok(p.q("[data-save]") && p.panel().includes(vi["mg.err_save"]) && p.names("people").includes("Bình"));
});
check("the last person cannot be taken out", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.out("people", "ha"); await p.out("people", "an");
  assert.deepEqual([p.names("people"), p.bad("people")], [["An (bạn)"], vi["mg.last_person"]]);
  await p.press('[data-back="ha"]');
  assert.equal(p.bad("people"), "");
  await p.out("people", "an"); await p.pick("people", "vy"); await p.out("people", "ha"); await p.out("people", "vy");
  assert.deepEqual(p.names("people"), ["Vy"], "nor the one who was to come in their place");
});
check("archiving asks first, and says who can open it again and that answers stop", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.press("[data-archive]");
  assert.deepEqual(sv.got, []);
  assert.ok(p.asked2().textContent.includes(vi["mg.archive_p"]));
  await p.press(".gchat-ask [data-shut]");
  assert.deepEqual(sv.got, []);
  await p.press("[data-archive]"); await p.press("[data-yes]");
  assert.deepEqual(sv.got, [["update", { archived: true }]]);
  assert.ok(edits(p) === 0 && p.panel().includes(vi["mg.archived_owner"]));
});
check("a manager outside finds themselves, and reads what that means", async () => {
  const sv = groupServer({ inside: false, people: [HA] }), p = await info(sv);
  assert.ok(p.panel().includes(vi["mg.outside"]) && !p.q("[data-mute]"));
  await p.press("[data-join]");
  assert.ok(p.panel().includes(vi["mg.self_in"]) && !p.panel().includes(vi["mg.from_now"]) && !sv.got.length);
  await p.save();
  assert.deepEqual(sv.got, [["people", { add: ["an"], remove: [] }]]);
  assert.ok(p.q("[data-mute]") && !p.panel().includes(vi["mg.outside"]));
});
check("mute works at once, for a member too, and shows what the server says", async () => {
  const sv = groupServer({ manage: false }), p = await info(sv), on = () => p.q("[data-mute]").getAttribute("aria-checked");
  assert.equal(on(), "false");
  await p.press("[data-mute]");
  assert.deepEqual([on(), sv.got], ["true", [["mute", { on: true }]]]);
  sv.say = () => ({ drop: true });
  await p.press("[data-mute]");
  assert.ok(on() === "true" && p.q("#gchatMuteE").textContent === vi["mg.err_do"]);
});

// ---- things that happen while it is open ----
const changed = async (p) => { await p.emit({ type: "team_changed", team_id: "t1" }); await p.later(); };
check("the group changes meanwhile: new people show up, what was picked and typed stays", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Tên đang gõ"); await p.pick("people", "vy"); await p.out("people", "ha");
  sv.people = [AN, HA, BINH]; sv.name = "Tên khác";
  await changed(p);
  assert.ok(p.names("people").includes("Bình") && p.names("people").includes("Vy") && p.names("people", true).includes("Hà"));
  assert.equal(p.q("#gchatName").value, "Tên đang gõ");
  sv.people = [AN, BINH, VY];
  await changed(p);
  assert.deepEqual([p.names("people"), p.names("people", true)], [["An (bạn)", "Bình", "Vy"], []], "what has happened already is no change any more");
});
check("a frame of another group reads nothing", async () => {
  const p = await info(groupServer()), before = p.asked(/teams\/t1$/);
  await p.emit({ type: "team_changed", team_id: "t2" }); await p.later();
  assert.equal(p.asked(/teams\/t1$/), before);
});
check("no manager any more: said, and nothing to edit", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.pick("people", "binh");
  sv.manage = false;
  await changed(p);
  assert.ok(edits(p) === 0 && p.panel().includes(vi["mg.not_manager"]) && p.panel().includes(vi["mg.dropped"]));
});
check("found out by saving: the same words, and the rest is not tried", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.pick("people", "binh"); await p.pick("agents", "video");
  sv.manage = false;
  await p.save();
  assert.equal(sv.got.length, 1);
  assert.ok(edits(p) === 0 && p.panel().includes(vi["mg.not_manager"]));
});
check("taken out while it is open: one sentence, and the focus stays in the panel", async () => {
  const sv = groupServer({ manage: false }), p = await info(sv);
  sv.gone = true;
  await changed(p);
  assert.ok(p.panel().includes(vi["mg.gone"]) && !p.part("people"));
  assert.ok(p.q(".gchat-panel").contains(p.doc.activeElement), "the page below took it: " + p.doc.activeElement.className);
  await p.press(".gchat-pf [data-shut]");
  assert.ok(!p.up());
});
check("somebody else took them out first: no error about a thing that is done", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.out("people", "ha"); await p.save();
  sv.people = [AN];
  await p.press("[data-yes]");
  assert.ok(!p.q("[data-save]") && p.bad("people") === "" && p.panel().includes(vi["mg.changed_since"]));
});
check("saved, and the group cannot be read after it: what was saved is no change any more", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Mới"); await p.pick("people", "binh");
  p.sv.bad = /teams\/t1$/;
  await p.save();
  assert.ok(!p.q("[data-save]") && p.q("#gchatName").value === "Mới" && p.names("people").includes("Bình"));
});
check("an older answer does not come over a newer one", async () => {
  const sv = groupServer(), p = await info(sv), call = p.win.JavisMemberGroups.kit.call, waits = [];
  p.win.JavisMemberGroups.kit.call = (url, body) => (/t1$/.test(url) ? new Promise((r) => waits.push(async (d) => { r({ ok: true, status: 200, data: d }); await settle(); })) : call(url, body));
  const old = sv.detail;
  await changed(p); sv.people = [AN, HA, BINH]; await changed(p);
  await waits[1](sv.detail); await waits[0](old);
  assert.ok(p.names("people").includes("Bình"));
});
check("news while it is being saved is read after it, also when it comes with the last answer on its way", async () => {
  const sv = groupServer(), p = await info(sv), kit = p.win.JavisMemberGroups.kit, call = kit.call, waits = [];
  await p.pick("people", "binh");
  kit.call = (url, body) => (/t1$/.test(url) ? new Promise((r) => waits.push(async (d) => { r({ ok: true, status: 200, data: d }); await settle(); })) : call(url, body));
  await p.save();
  const then = sv.detail;
  assert.equal(waits.length, 1);
  sv.people = [AN, HA, BINH, VY]; await changed(p);
  assert.equal(waits.length, 1, "not beside the save");
  await waits[0](then);
  assert.equal(waits.length, 2);
  await waits[1](sv.detail);
  assert.ok(p.names("people").includes("Vy") && p.panel().includes(vi["mg.saved"]));
});
check("not loaded: try again, in the panel", async () => {
  const sv = groupServer(), p = await page(sv);
  await p.tap('[data-open="t1"]');
  p.sv.bad = /teams\/t1$/;
  await p.tap("[data-info]");
  assert.ok(p.panel().includes(vi["mg.err_load"]));
  p.sv.bad = null;
  await p.press("[data-reload]");
  assert.ok(p.names("people").length === 2);
});

// ---- the layer ----
check("closing with something unsaved asks; without, it does not. The focus goes back to (i)", async () => {
  const p = await info(groupServer());
  await p.key2("Escape");
  assert.ok(!p.up() && "info" in p.doc.activeElement.dataset);
  await p.tap("[data-info]"); await p.pick("people", "binh");
  await p.key2("Escape");
  assert.ok(p.up() && p.asked2());
  await p.key2("Escape");
  assert.ok(p.up() && !p.asked2(), "Escape is a no to the question, and only to it");
  await p.press(".gchat-scrim"); await p.press("[data-yes]");
  assert.ok(!p.up());
});
check("a phone's Back closes one layer, and does not lose what is unsaved", async () => {
  const p = await info(groupServer(), { phone: true }), back = async () => { p.backs.pop()(); await settle(); await new Promise((r) => setTimeout(r, 2)); await settle(); };
  assert.equal(p.backs.length, 2, "the group, and the panel");
  await p.pick("people", "binh");
  await back();
  assert.ok(p.up() && p.asked2() && p.backs.length === 3);
  await back();
  assert.ok(p.up() && !p.asked2() && p.backs.length === 2);
  await p.press("[data-undo]");
  await back();
  assert.ok(!p.up() && p.view() === "chat" && p.backs.length === 1);
});
check("Tab stays in the panel, both ways", async () => {
  const p = await info(groupServer({ manage: false })), x = p.q(".gchat-ph [data-shut]"), last = p.q("[data-mute]");
  last.focus();
  const e = await p.key2("Tab");
  assert.ok(e.prevented && p.doc.activeElement === x);
  await p.key2("Tab", { shiftKey: true });
  assert.equal(p.doc.activeElement, last);
});
check("after a pick the focus is on the next one", async () => {
  const p = await info(groupServer());
  await p.pick("people", "binh");
  assert.equal(p.doc.activeElement.dataset.put, "vy");
  assert.equal(p.q("[data-live]").textContent, t("mg.picked", { name: "Bình" }));
  assert.ok(!p.part("people").textContent.includes(t("mg.picked", { name: "Bình" })), "said, not written over a button");
  await p.press('[data-put="vy"]');
  assert.equal(p.doc.activeElement.tagName, "H3");
  await p.out("people", "ha");
  assert.equal(p.doc.activeElement.dataset.back, "ha");
});
check("leaving the page closes the panel", async () => {
  const p = await info(groupServer());
  p.page.leave(); await settle();
  assert.ok(!p.up() && !p.q(".gchat-layer"));
});
check("nothing of a name becomes markup", async () => {
  const evil = '<img src=x onerror="1">', sv = groupServer({ name: evil, people: [AN, person("x", evil)], team: [AN, person("y", evil)], agents: [{ ref: "r", name: evil, mine: true }], all: [agent("s", evil)] }), p = await info(sv);
  p.qq("[data-add]").forEach((b) => b.click());
  await p.out("people", "x"); await p.save();
  assert.equal(p.qq("img").length, 0);
  assert.ok(p.asked2().textContent.includes(evil));
  const c = await creating({ teams: [team("u1", [Object.assign(brain("b"), { name: evil, agents: [agent("s", evil)] })], [person("y", evil)]), Object.assign(team("u2", [brain("c")]), { name: evil })], limits: LIMITS });
  await c.radio("team", "u1");
  assert.equal(c.qq("img").length, 0);
});
// ---- from the review ----
const holding = (sv, tail) => { let go; const was = sv.say; sv.say = (at, body) => (at === tail ? new Promise((done) => { go = () => { sv.say = was; done(null); }; }) : null); return () => go(); };
const on = (p) => p.doc.activeElement;
check("closed while it saves: says what is true, and the calls not sent yet stay unsent", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Mới"); await p.pick("people", "binh"); await p.pick("agents", "video");
  const go = holding(sv, "update");
  await p.save(); await p.key2("Escape");
  assert.ok(p.asked2().textContent.includes(vi["mg.saving_p"]) && !p.asked2().textContent.includes(vi["mg.unsaved_p"]), p.asked2().textContent);
  await p.press("[data-yes]");
  const before = p.asked(/^\/me\/teams$/);
  go(); await settle();
  assert.deepEqual(sv.got.map((x) => x[0]), ["update"]);
  assert.ok(!p.up() && p.asked(/^\/me\/teams$/) > before, "the page below reads what was saved");
});
check("the focus stays on Save while it saves, and on the heading once all is saved", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Mới");
  const go = holding(sv, "update"), b = p.q("[data-save]");
  await p.save();
  assert.ok(on(p) === b && p.q("[data-save]") === b && b.getAttribute("aria-disabled") === "true" && b.textContent === vi["mg.saving"]);
  go(); await settle();
  assert.ok(!p.q("[data-save]") && on(p).tagName === "H2", on(p).outerHTML.slice(0, 80));
});
check("no answer: the focus stays on Save, to press it again", async () => {
  const sv = groupServer({ say: (tail) => (tail === "update" ? { drop: true } : null) }), p = await info(sv);
  await p.write("#gchatName", "Mới"); await p.save();
  assert.ok(on(p) === p.q("[data-save]") && on(p).getAttribute("aria-disabled") === "false" && on(p).textContent === vi["common.save"]);
});
check("refused: the focus and the view go to what was refused", async () => {
  const sv = groupServer({ people: [AN].concat(many(48)) }), p = await info(sv), seen = [];
  sv.team = sv.people.concat(BINH); await changed(p);
  await p.pick("people", "binh");
  sv.say = (tail) => (tail === "people" ? { ok: false, status: 400, error: "x", code: "bad_people", who: ["binh"] } : null);
  p.q("#gchat-peopleE").scrollIntoView = () => seen.push("people");
  await p.save();
  assert.equal(on(p).id, "gchat-peopleE");
  assert.deepEqual(seen, ["people"]);
  await p.press("[data-undo]"); await p.write("#gchatName", "Mới");
  sv.say = (tail) => (tail === "update" ? { ok: false, status: 400, error: "x" } : null);
  await p.save();
  assert.equal(on(p).id, "gchatName");
});
check("making one: the button and its focus stay, a refusal is gone to, a failure is read out", async () => {
  let go; const answers = [new Promise((r) => { go = r; }), { ok: false, status: 400, error: "x", code: "bad_people", who: ["binh"] }, { ok: false, status: 409, error: "Đủ nhóm" }];
  const p = await creating(ONE, () => answers.shift());
  await p.write("#gchatName", "A"); await p.pick("people", "binh");
  const b = p.q("[data-make]");
  await p.press(b);
  assert.ok(on(p) === b && p.q("[data-make]") === b && b.textContent === vi["mg.making"]);
  go({ drop: true }); await settle();
  assert.ok(on(p) === b && b.textContent === vi["mg.send_again"]);
  assert.ok(p.q('.gchat-pf [role="alert"]').textContent.includes(vi["mg.err_make"]));
  await p.press(b);
  assert.equal(on(p).id, "gchat-peopleE");
  await p.press(p.q("[data-make]"));
  assert.ok(p.q('.gchat-pf [role="alert"]').textContent.includes("Đủ nhóm"));
});
check("a name is compared as the server keeps it", async () => {
  const now = { team: { name: "Nội dung mới" }, people: [], agents: [] }, none = { add: [], remove: [] };
  const of = (name) => ({ name, people: none, agents: none });
  assert.deepEqual(P.calls(of("  Nội   dung mới "), now), []);
  assert.equal(P.rebase(of("Nội dung mới "), now).name, null);
  assert.equal(P.calls(of(" A  B "), now)[0].body.name, "A B");
  const sv = groupServer(), p = await info(sv);
  await p.write("#gchatName", "Nội dung ");
  assert.ok(!p.q("[data-save]"), "nothing to save");
  await p.write("#gchatName", "Mới "); await p.save();
  assert.ok(!p.q("[data-save]") && p.panel().includes(vi["mg.saved"]));
});
check("no manager any more, or archived, while it asks: what was dropped is said", async () => {
  for (const more of [{ manage: false }, { status: "archived" }]) {
    const sv = groupServer(), p = await info(sv);
    await p.out("people", "ha"); await p.save();
    Object.assign(sv, more); await changed(p);
    await p.press("[data-yes]");
    assert.deepEqual(sv.got, []);
    assert.ok(p.panel().includes(vi["mg.dropped"]) && !p.panel().includes(vi["mg.saved"]) && !p.panel().includes(vi["mg.changed_since"]), p.panel());
  }
});
check("somebody else did it while it asks: changed somewhere else, not saved", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.out("people", "ha"); await p.save();
  sv.people = [AN]; await changed(p);
  await p.press("[data-yes]");
  assert.deepEqual(sv.got, []);
  assert.ok(p.panel().includes(vi["mg.changed_since"]) && !p.panel().includes(vi["mg.saved"]), p.panel());
  assert.equal(on(p).tagName, "H2");
});
check("a read from before the press does not turn mute back", async () => {
  const sv = groupServer({ manage: false }), p = await info(sv), kit = p.win.JavisMemberGroups.kit, call = kit.call, waits = [];
  kit.call = (url, body) => (/t1$/.test(url) ? new Promise((r) => { const d = sv.detail; waits.push(async () => { r({ ok: true, status: 200, data: d }); await settle(); }); }) : call(url, body));
  await changed(p);
  await p.press("[data-mute]");
  await waits[0]();
  assert.equal(p.q("[data-mute]").getAttribute("aria-checked"), "true");
  sv.muted = false; await changed(p); await waits[1]();
  assert.equal(p.q("[data-mute]").getAttribute("aria-checked"), "false", "a later read counts again");
});
check("names are compared once per draw, not each with every other", async () => {
  const sv = groupServer(); sv.team = [AN, HA].concat(many(300));
  const p = await info(sv), M = p.win.JavisMemberGroupsModel, plain = M.plain; let n = 0;
  M.plain = (s) => { n++; return plain(s); };
  await p.write("#gchatName", "Mới");
  assert.ok(n < 2000, n + " names read for one key");
});
check("gone: after closing, the focus is on the page below", async () => {
  const sv = groupServer({ manage: false }), p = await info(sv);
  sv.gone = true; await changed(p);
  await p.press(".gchat-pf [data-shut]");
  assert.ok(on(p) !== p.doc.body && p.host.contains(on(p)), on(p).tagName);
});
check("taking out says that what they asked stops", () => assert.ok(vi["mg.out_p"].includes("sẽ dừng") && /stop/.test(en["mg.out_p"])));
check("an account id is text too", async () => {
  const id = '"><b id="q">', sv = groupServer({ people: [AN, person(id, "Lan"), person("lan", "Lan")] }); sv.team = sv.people;
  const p = await info(sv);
  assert.equal(p.q("#q"), null);
  const b = p.qq("[data-take]").filter((x) => x.dataset.take === id)[0];
  assert.ok(b && b.getAttribute("aria-label").includes(id) && p.part("people").textContent.includes(id));
});
check("Escape over the archive question closes the question only", async () => {
  const sv = groupServer(), p = await info(sv);
  await p.press("[data-archive]"); await p.key2("Escape");
  assert.ok(p.up() && !p.asked2() && on(p) === p.q("[data-archive]"));
  assert.deepEqual(sv.got, []);
});
check("the fixed words", () => {
  assert.equal(vi["mg.owner_reads"], "Chủ máy đọc được nhóm này.");
  assert.equal(en["mg.owner_reads"], "The owner of this ThinkOS can read this group.");
  assert.equal(vi["mg.from_now"], "Người này chỉ đọc được tin từ bây giờ. AI cũng không còn nhắc lại các tin trước đó.");
  assert.equal(en["mg.from_now"], "They only see messages from now on. The AI will not look back past this point either.");
});
check("both files come with the page, before it, and not at start", () => {
  assert.ok(FILES.indexOf("member-group-panel.js") > 0 && FILES.indexOf("member-group-info.js") < FILES.indexOf("member-groups.js"));
  assert.equal((read("index.html").match(/member-group-(info|panel)\.js/g) || []).length, 2);
});

run();
