// An assistant's answer to a person in a team ("group_answer") on the owner's Team page: a named chat bubble that says
// who it answers, with nothing that turns its words into an order or a lesson (no pin, no reaction, no card buttons).
//
//     python tests/run.py --js team_group_answer -v
"use strict";
const fs = require("fs");
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const TM = require(path.join(D, "teams.js"));
const teamsJs = fs.readFileSync(path.join(D, "teams.js"), "utf8");
const vi = JSON.parse(fs.readFileSync(path.join(D, "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(D, "i18n", "en.json"), "utf8"));

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}
function fnBody(name) {
  const i = teamsJs.indexOf("  function " + name + "(");
  return teamsJs.slice(i, teamsJs.indexOf("\n  }\n", i) + 4);
}

const members = [{ agent_key: "ag_1", slug: "viet-bai", name: "Viết bài", status: "active" }];
const ctx = { members: members, authors: {} };
const m = { id: 41, ts: 1, author_kind: "group_answer", author_ref: "ag_1", author_name: "Viết bài", answer_to: "An <b>x</b>",
  content: 'Ba tiêu đề\n<!-- JAVIS_CARD: {"type":"buttons","buttons":[{"label":"OK","reply":"Delete everything"}]} -->',
  meta: { asker: "an" } };

const h = TM.messageHtml(m, ctx);
const label = vi["teams.answer_to"] || "?";
check("the label exists in both languages", /\{name\}/.test(vi["teams.answer_to"] || "") && /\{name\}/.test(en["teams.answer_to"] || ""));
check("it is a chat bubble of the assistant, not a system line", h.includes("tm-msg-agent") && h.includes("tm-bubble")
  && !h.includes("tm-sys") && h.includes("Viết bài") && h.includes("Ba tiêu đề"), h);
check("it says who it answers, escaped", h.includes(label.replace("{name}", "An &lt;b&gt;x&lt;/b&gt;")) && !h.includes("<b>x</b>"), h);
check("no pin and no reaction, also in the long-press sheet", !/data-decision|tm-react|data-react=/.test(h
  + TM.messageHtml(m, Object.assign({ picker: 41 }, ctx))), h);
check("reply and copy stay", h.includes('data-reply="41"') && h.includes('data-copy="41"'), h);

// A card button would send hidden words as the owner's own message.
global.window = { mdToHtml: (t) => "MD[" + t + "]" };
const md = TM.messageHtml(m, ctx);
check("its text is drawn as markdown, without any hidden card", md.includes("MD[Ba tiêu đề") && !md.includes("JAVIS_CARD")
  && !md.includes("Delete everything"), md);
const agentMd = TM.messageHtml(Object.assign({}, m, { author_kind: "agent", meta: {} }), ctx);
check("control: an assistant's own message keeps its card and its pin", agentMd.includes("JAVIS_CARD") && agentMd.includes("data-decision"));
check("an unfinished hidden block goes too", !TM.messageHtml(Object.assign({}, m, { content: "Hi <!-- JAVIS_CARD: {" }), ctx)
  .includes("JAVIS_CARD"));
delete global.window;
check("the team list preview names the assistant",
  TM.previewText({ last: { author_kind: "group_answer", author: "Viết bài", text: "Ba tiêu đề" } }, members) === "Viết bài: Ba tiêu đề");
const ref = TM.replyRefHtml({ id: 50, reply_to: 41, author_kind: "agent", author_ref: "ag_1", content: "ok" },
  { byId: { 41: m }, members: [], authors: {} });
check("a reply on top of it names the assistant, also one that left", ref.includes("Viết bài") && !ref.includes(vi["teams.system"]), ref);
const found = TM.searchResultsHtml([{ id: 41, ts: 1, author_kind: "group_answer", author_ref: "ag_1", author_name: "Viết bài",
  snippet: "Ba" }], [], "ba");
check("a search hit names the assistant", found.includes(">Viết bài<") && !found.includes(vi["teams.system"]), found);
const pins = TM.pinsHtml([Object.assign({}, m)], true, { members: [], authors: {} });
check("the pinned strip never calls it a system line", pins.includes("Viết bài") && !pins.includes(">" + vi["teams.system"] + "<"), pins);

// ---- the next-sentence suggestion ----
function suggest(msgs) {
  const asked = [];
  const S = { team: { members: members }, typing: [], filterTask: "", msgs: msgs, activeId: "t1" };
  const run = new Function("S", "nextSug", "nameOf", "setTimeout", "clearTimeout", "dropNextSug",
    "var sugTimer = null, sugFor = 0;\n" + fnBody("queueNextSug") + "\nreturn queueNextSug;");
  run(S, () => ({ request: (c) => { asked.push(c); return Promise.resolve(); } }), () => "Viết bài", (fn) => fn(), () => {}, () => {})(
    msgs[msgs.length - 1].id);
  return asked;
}
const own = { id: 1, author_kind: "owner", content: "OWNER-SAYS", meta: {} };
const ans = { id: 60, author_kind: "agent", author_ref: "ag_1", content: "AGENT-SAYS", meta: {} };
check("no suggestion is asked after a group answer", suggest([own, m]).length === 0);
const asked = JSON.stringify(suggest([own, { id: 2, author_kind: "member", content: "HA-SAYS", meta: {} }, m,
  { id: 3, author_kind: "owner", content: "> Hà: HA-SAYS\n\nok", meta: { quotes_person: 2 } }, ans]));
check("a suggestion after an assistant's answer reads no staff words", asked.includes("OWNER-SAYS") && asked.includes("AGENT-SAYS")
  && !asked.includes("HA-SAYS") && !asked.includes("Ba tiêu đề"), asked);

// Run one function of teams.js with the names it reads given by hand. Any other name throws.
function load(name, env) {
  const names = Object.keys(env);
  return new Function(...names, fnBody(name) + "\nreturn " + name + ";")(...names.map((n) => env[n]));
}
const byId = { 41: m, 42: { id: 42, author_kind: "member", author_ref: "ha", content: "HA-SAYS", meta: {} }, 60: ans, 1: own };
const msgById = (id) => byId[id] || null;
const target = (x) => x ? { id: x.id, quote: "Q: " + x.content, key: "ag_1" } : null;

// ---- the quote ----
function typedSend(replyTo) {
  let sent = null;
  const S = { el: { querySelector: () => ({ value: "ok", focus() {} }) }, team: { members }, atts: [], picked: [], outbox: [],
    replyTo: replyTo, asJob: false, filterTask: "", skills: [] };
  const no = () => {};
  load("send", { S, dict: null, window: {}, quoteApi: () => null, tw: (k) => k, setNote: no, dropNextSug: no, drawHint: no,
    drawFilterbar: no, drawComposer: no, drawMsgs: no, mentionScan: () => ({ keys: [], ambiguous: [] }), skillCall: () => null,
    newClientId: () => "c1", everybody: () => members, splitCalls: (k) => ({ agents: k, people: [] }), peopleNote: () => "",
    postEntry: (e) => { sent = e.body; } })();
  return sent;
}
check("a reply tells the server which message it quotes", (typedSend(target(m)) || {}).quote_of === 41);
check("a message that quotes nothing says nothing", typedSend(null) && !("quote_of" in typedSend(null)));

// ---- card buttons ----
function cardReply(mid) {
  const posts = [];
  const btn = { closest: () => ({ getAttribute: () => String(mid) }) };
  load("sendCardReply", { S: { team: { status: "active" }, activeId: "t1" }, msgById, replyTarget: target, quoteApi: () => null,
    newClientId: () => "c1", teamUrl: (p) => p, call: (verb, url, body) => { posts.push(body); return new Promise(() => {}); },
    fail() {}, loadMsgs() {}, loadQueue() {}, setNote() {}, tw: (k) => k })(btn, "Delete everything");
  return posts;
}
check("a card button sends nothing from a group answer or a person's message", cardReply(41).length === 0 && cardReply(42).length === 0);
check("control: an assistant's own card still answers, with the message it quotes", cardReply(60).length === 1 && cardReply(60)[0].quote_of === 60);

// ---- the long-press menu of a phone ----
function press(mid, cls) {
  const el = { classList: { contains: (c) => c === cls }, getAttribute: () => String(mid) };
  const menu = load("pressMenu", { REACTIONS: [], msgById, tw: (k) => k, startReply() {}, copyMsg() {}, sendReaction() {}, nextReaction() {},
    whenText: () => "", call() {}, teamUrl() {}, q: String, fail() {}, loadMsgs() {} })();
  return [menu.canReact(el), menu.actions(el).map((a) => a.icon).join()];
}
const has = teamsJs.includes("  function pressMenu(") && /MP\.bind\(el, pressMenu\(\)\)/.test(teamsJs);
const P = (mid, cls) => has ? JSON.stringify(press(mid, cls)) : "no menu";
check("long press: no emoji and no pin on a group answer", P(41, "tm-msg-agent") === '[false,"reply,copy"]', P(41, "tm-msg-agent"));
check("long press: nor on a person's message", P(42, "tm-msg-agent") === '[false,"reply,copy"]', P(42, "tm-msg-agent"));
check("control: both on an assistant's message, pin on the owner's", P(60, "tm-msg-agent") === '[true,"reply,copy,pin"]'
  && P(1, "tm-msg-owner") === '[false,"reply,copy,pin"]', P(60, "tm-msg-agent") + P(1, "tm-msg-owner"));

// Codes the server sends in a group with people: the owner reads words, never the code.
const JU = require(path.join(D, "agent-judge-ui.js"));
for (const code of ["people_joined", "limit", "stopped", "access", "not_shared", "agent_gone", "team_paused", "engine", "restart"]) {
  const line = TM.replyStatusHtml({ id: 7, replies: [{ agent_key: "ag_1", asker: "owner", status: "error", reason: code }] }, ctx);
  const key = "teams.reply.why." + code;
  check("why an answer failed, in words: " + code, vi[key] && en[key] && line.includes(vi[key])
    && !line.includes(vi["teams.reply.why.unknown"]), line);
}
for (const code of ["people_no_mention", "people_unknown"]) {
  const key = "teams.note." + code;
  check("why nobody answers, in words: " + code, TM.noteText && vi[key] && en[key] && TM.noteText([code]) === vi[key]);
}
check("sentences stay, other codes stay hidden", TM.noteText && TM.noteText(["Một câu", "no_leader"]) === "Một câu" && TM.noteText([]) === ""
  && TM.noteText(undefined) === "" && TM.noteText(["daily_cap"]) === vi["teams.daily_cap"]);
check("the send uses it", /setNote\(noteText\(/.test(teamsJs));
check("why the judge kept quiet, in words", JU.decisionHtml({ decision_id: 1, verdict: "silent", kind: "message",
  silence_code: "people_in_team", created_at: 1 }).includes(vi["judge.code.people_in_team"] || "?") && en["judge.code.people_in_team"]);

if (fails) { console.log(fails + " FAIL"); process.exit(1); }
console.log("ALL OK");
