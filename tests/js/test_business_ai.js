/* AI accounts of ThinkOS Business on the Models page (ai.js, the window.JBAI of dashboard/ai-share-slot.js).

       node tests/js/test_business_ai.js

   - the owner's page: how many people use each account, who they are, and the way to the Staff page; nothing to share there;
   - a person's page: theirs or shared, sign in, sign in again and remove for their own only, never a share button;
   - the form: what the sign-in asks for, what goes wrong in words, and a redraw of the page does not lose it;
   - names go in as text, every word is in vi and en. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const FILE = path.resolve(__dirname, "../../system/plugins/thinkos-business/ai.js");
const SRC = fs.readFileSync(FILE, "utf8");

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };

// ---- a small document: what ai.js needs of it and nothing more ----
function el(tag) {
  const n = { tag, attrs: {}, kids: [], on: {}, hidden: false, disabled: false, value: "", parent: null, text: "",
    setAttribute(k, v) { n.attrs[k] = String(v); }, getAttribute: (k) => (k in n.attrs ? n.attrs[k] : null),
    addEventListener(t, f) { n.on[t] = f; }, focus() { doc.activeElement = n; }, scrollIntoView() {},
    append(...c) { c.forEach((k) => { const x = typeof k === "string" ? Object.assign(el("#text"), { text: k }) : k; if (x.parent) x.parent.kids.splice(x.parent.kids.indexOf(x), 1); x.parent = n; n.kids.push(x); }); },
    replaceChildren(...c) { n.kids.forEach((k) => { k.parent = null; }); n.kids = []; n.text = ""; n.append(...c); },
    remove() { if (n.parent) n.parent.kids.splice(n.parent.kids.indexOf(n), 1); n.parent = null; },
    contains: (x) => { for (; x; x = x.parent) if (x === n) return true; return false; },
    all: () => [].concat(...n.kids.map((k) => [k, ...k.all()])),
    querySelectorAll: (q) => n.all().filter((x) => q.split(",").some((one) => fits(x, one.trim()))),
    querySelector: (q) => n.querySelectorAll(q)[0] || null };
  Object.defineProperty(n, "textContent", { get: () => n.text + n.kids.map((k) => k.textContent).join(""), set: (v) => { n.kids = []; n.text = String(v); } });
  Object.defineProperty(n, "innerHTML", { set() { throw new Error("innerHTML is not allowed"); } });
  return n;
}
function fits(x, q) {
  const m = /^([a-z]*)(?:\.([\w-]+))?(?:\[([\w-]+)(?:="([^"]*)")?\])?$/.exec(q);
  return !!m && (!m[1] || x.tag === m[1]) && (!m[2] || (x.attrs.class || "").split(" ").includes(m[2]))
    && (!m[3] || (m[3] in x.attrs && (m[4] === undefined || x.attrs[m[3]] === m[4])));
}
let doc;
const mark = (tag, attr, value = "") => { const n = el(tag); n.setAttribute(attr, value); return n; };
function section(ids, add = true) {
  const sec = el("section"), list = mark("ol", "class", "ord-accts");
  ids.forEach((id) => { const li = mark("li", "data-id", id);
    const tag = mark("span", "data-share-tag"); tag.hidden = true; tag.setAttribute("class", "ord-tag");
    li.append(mark("span", "data-share-name"), tag, mark("span", "data-share-sub")); list.append(li); });
  sec.append(list);
  if (add) sec.append(mark("button", "data-addacc", "x"));
  sec.append(mark("div", "data-share-form"));
  return sec;
}
function load(answers = {}, lang = "vi", slot = {}, timer = setTimeout) {
  const calls = [], went = [];
  doc = { createElement: el, activeElement: null };
  const root = { JavisI18n: { lang: () => lang }, Alpine: { store: () => ({ go: (id) => went.push([id, root.JavisExtHash]) }) }, JavisAiSlot: slot };
  vm.runInNewContext(SRC, { window: root, document: doc, Promise, encodeURIComponent, console, setTimeout: timer,
    fetch: (url, o) => { calls.push([url, o && o.body ? JSON.parse(o.body) : null]);
      const a = answers[url]; return Promise.resolve({ ok: !a || a.ok !== false, json: () => Promise.resolve(a || { ok: true }) }); } });
  return { J: root.JBAI, calls, went, root };
}
const text = (sec, id, what) => { const li = sec.querySelector(`[data-id="${id}"]`), n = li.querySelector(`[data-share-${what}]`); return n.hidden ? "" : n.textContent; };
const button = (sec, words) => sec.querySelectorAll("button").find((b) => b.textContent.trim() === words && !b.hidden);
const P = "anthropic-cli";
const OWNER = { supported: true, role: "owner", may_add: [], accounts: [
  { provider: P, key: P + "|main", users: [], teams: [], at: "" },
  { provider: P, key: P + "|acc_1", users: ["An", "<img src=x>", "Chi"], teams: ["Kinh doanh"], at: "#teams/kinh-doanh" },
  { provider: P, key: P + "|acc_2", users: ["An"], teams: [], at: "#people/an" },
  { provider: P, key: P + "|acc_3", users: [], teams: [], of: "Lan Anh", at: "#people/lan-anh" }] };
const MEMBER = { supported: true, role: "member", own_accounts: true, may_add: [P, "openai-oauth", "grok-cli"], accounts: [
  { provider: P, key: P + "|main", name: "Gói chung", mine: false },
  { provider: P, key: P + "|acc_me", name: "", own_name: "Gói của tôi", mine: true }] };

(async () => {
  await check("load asks the plugin and gives what the page needs", async () => {
    const { J, calls } = load({ "/ext/thinkos-business/api/ai": { ok: true, ...MEMBER } });
    const d = await J.load();
    assert.deepEqual([d.supported, d.own_accounts, [...d.may_add].includes("antigravity-cli"), calls[0][0]], [true, true, false, "/ext/thinkos-business/api/ai"]);
  });
  await check("a refusal is no data, not a broken page", async () => {
    const { J } = load({ "/ext/thinkos-business/api/ai": { ok: false, error: "x" } });
    assert.equal((await J.load()).supported, false);
  });

  // ---- the owner ----
  await check("the owner sees who uses each account", async () => {
    const { J } = load(), sec = section(["main", "acc_1", "acc_2", "acc_3"]);
    J.decorate(sec, P, OWNER, { signin: true, again() {} });
    assert.deepEqual(["main", "acc_1", "acc_2", "acc_3"].map((id) => text(sec, id, "tag")),
      ["Chỉ bạn dùng", "3 người dùng được", "1 người dùng được", "Của Lan Anh"]);
    assert.equal(text(sec, "acc_1", "sub"), " · Kinh doanh: An, <img src=x>, Chi");
    assert.equal(text(sec, "acc_2", "sub"), " · An");
    assert.equal(text(sec, "main", "sub"), "");
  });
  await check("... and goes to the Staff page at the right place, where rights are given", async () => {
    const { J, went } = load(), sec = section(["main", "acc_1", "acc_2"]);
    J.decorate(sec, P, OWNER, { signin: true, again() {} });
    const rows = (id) => sec.querySelector(`[data-id="${id}"]`)._shareMenu;
    ["main", "acc_1", "acc_2"].forEach((id) => assert.equal(rows(id).length, 1));
    rows("acc_1")[0].run(); rows("main")[0].run();
    assert.equal(JSON.stringify(went), JSON.stringify([["ext:thinkos-business", { id: "ext:thinkos-business", hash: "#teams/kinh-doanh" }],
      ["ext:thinkos-business", { id: "ext:thinkos-business", hash: "" }]]));
    assert.equal(sec.querySelectorAll("input").length, 0, "no form to share here");
  });
  await check("the same rows drawn twice say it once", async () => {
    const { J } = load(), sec = section(["acc_2"]);
    J.decorate(sec, P, OWNER, {}); J.decorate(sec, P, OWNER, {});
    assert.equal(text(sec, "acc_2", "sub"), " · An");
  });

  // ---- a person ----
  await check("a person sees what is theirs and what is shared", async () => {
    const { J } = load(), sec = section(["main", "acc_me"]);
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    assert.deepEqual([text(sec, "main", "tag"), text(sec, "acc_me", "tag")], ["Được chia sẻ", "Của bạn"]);
    assert.equal(sec.querySelector('[data-id="main"]')._shareMenu, undefined, "nothing to do with somebody else's");
    assert.equal(sec.querySelector('[data-id="acc_me"]')._shareMenu.map((r) => r.label).join(), "Đăng nhập lại,Gỡ khỏi máy");
    assert.ok(!/chia sẻ cho|Ai được dùng/.test(sec.textContent), "no share button");
  });
  await check("a card they may not add to has no sign in again", async () => {
    const { J } = load(), sec = section(["acc_g"], false);
    J.decorateStaff(sec, "antigravity-cli", { ...MEMBER, accounts: [{ provider: "antigravity-cli", key: "antigravity-cli|acc_g", mine: true, own_name: "G" }] }, { signin: false, again() {} });
    assert.equal(sec.querySelector('[data-id="acc_g"]')._shareMenu.map((r) => r.label).join(), "Gỡ khỏi máy");
  });
  const slot = (log, over = {}) => ({ hooks: (pid, codeEl, done) => ({
    link: (a) => { log.push(["link", pid, JSON.parse(JSON.stringify(a))]); return over.link ? over.link() : Promise.resolve({ url: "https://vendor.example/go" }); },
    finish: (code) => { log.push(["finish", code]); return over.finish ? over.finish() : Promise.resolve().then(done); },
    stop: () => { log.push(["stop"]); return Promise.resolve(); } }) });
  await check("signing in to Claude: a name, the vendor's page, its code", async () => {
    const log = [], { J } = load({}, "vi", slot(log)), sec = section([]);
    let again = 0;
    J.decorateStaff(sec, P, MEMBER, { signin: true, again: () => { again++; } });
    sec.querySelector("[data-addacc]").on.click();
    sec.querySelector("input").value = " Gói riêng ";
    button(sec, "Lấy link đăng nhập").on.click(); await settle();
    assert.deepEqual(log[0], ["link", P, { choice: { name: "Gói riêng" } }]);
    const a = sec.querySelector("a");
    assert.deepEqual([a.attrs.href, a.attrs.target, a.attrs.rel], ["https://vendor.example/go", "_blank", "noopener noreferrer"]);
    button(sec, "Xong").on.click(); await settle();
    assert.equal(log.length, 1, "nothing is sent without the code");
    assert.match(sec.textContent, /Dán mã/);
    sec.querySelector("input").value = " abc#1 ";
    button(sec, "Xong").on.click(); await settle();
    assert.deepEqual(log[1], ["finish", "abc#1"]);
    assert.equal(again, 1, "the page is read again");
    assert.equal(sec.querySelector("[data-share-form]").kids.length, 0);
  });
  await check("ChatGPT and Grok ask for no code", async () => {
    const log = [], { J } = load({}, "vi", slot(log)), sec = section([]);
    J.decorateStaff(sec, "openai-oauth", MEMBER, { signin: true, again() {} });
    sec.querySelector("[data-addacc]").on.click();
    button(sec, "Lấy link đăng nhập").on.click(); await settle();
    assert.equal(sec.querySelectorAll("input").length, 0);
    button(sec, "Xong").on.click(); await settle();
    assert.equal(log[1][0], "finish");
  });
  await check("sign in again names the account", async () => {
    const log = [], { J } = load({}, "vi", slot(log)), sec = section(["acc_me"]);
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    sec.querySelector('[data-id="acc_me"]')._shareMenu[0].run(); await settle();
    assert.deepEqual(log[0], ["link", P, { account_id: "acc_me", choice: { name: "Gói của tôi" } }]);
  });
  await check("what goes wrong is said, and the form stays", async () => {
    const log = [], { J } = load({}, "vi", slot(log, { link: () => Promise.reject(new Error("Đang có người khác đăng nhập.")) })), sec = section([]);
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    sec.querySelector("[data-addacc]").on.click();
    button(sec, "Lấy link đăng nhập").on.click(); await settle();
    assert.match(sec.querySelector('[role="alert"]').textContent, /Đang có người khác đăng nhập/);
    assert.equal(button(sec, "Lấy link đăng nhập").disabled, false);
  });
  await check("a link that is not a web address is not offered", async () => {
    const { J } = load({}, "vi", slot([], { link: () => Promise.resolve({ url: "javascript:alert(1)" }) })), sec = section([]);
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    sec.querySelector("[data-addacc]").on.click();
    button(sec, "Lấy link đăng nhập").on.click(); await settle();
    assert.equal(sec.querySelectorAll("a").length, 0);
    assert.ok(sec.querySelector('[role="alert"]').textContent);
  });
  await check("a page drawn again keeps a sign-in under way, cancelling stops it", async () => {
    const log = [], { J } = load({}, "vi", slot(log)), one = section([]), two = section([]);
    J.decorateStaff(one, P, MEMBER, { signin: true, again() {} });
    one.querySelector("[data-addacc]").on.click();
    button(one, "Lấy link đăng nhập").on.click(); await settle();
    J.decorateStaff(two, P, MEMBER, { signin: true, again() {} });
    assert.ok(two.querySelector("a"), "the vendor's link is still there");
    button(two, "Hủy").on.click(); await settle();
    assert.deepEqual(log[log.length - 1], ["stop"]);
    assert.equal(two.querySelector("[data-share-form]").kids.length, 0);
  });
  // The core lets a person sign in to one account at a time: one left open blocks the next for up to 20 minutes.
  await check("another form in its place ends the sign-in first, and a new one waits for that", async () => {
    for (const other of ["add", "again", "remove"]) {
      const log = [], sec = section(["acc_me"]);
      let ended; const gate = new Promise((r) => { ended = r; });
      const { J } = load({}, "vi", { hooks: (pid, codeEl, done) => ({ link: () => { log.push("link"); return Promise.resolve({ url: "https://vendor.example/go" }); },
        finish: () => Promise.resolve().then(done), stop: () => { log.push("stop"); return gate.then(() => { log.push("stopped"); }); } }) });
      J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
      const menu = sec.querySelector('[data-id="acc_me"]')._shareMenu;
      sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
      if (other === "add") { sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); }
      if (other === "again") menu[0].run();
      if (other === "remove") { menu[1].run(); button(sec, "Giữ lại").on.click(); menu[0].run(); }
      await settle(); assert.deepEqual(log, ["link", "stop"], other);
      ended(); await settle(); assert.deepEqual(log, ["link", "stop", "stopped", "link"], other);
    }
  });
  await check("... also when its link is still being made", async () => {
    const log = [], sec = section([]); let made;
    const { J } = load({}, "vi", slot(log, { link: () => (made ? Promise.resolve({ url: "https://vendor.example/2" }) : new Promise((r) => { made = r; })) }));
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
    sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
    assert.equal(log.filter((x) => x[0] === "link").length, 1, "the second waits");
    made({ url: "https://vendor.example/1" }); await settle();
    assert.deepEqual(log.map((x) => x[0]).filter((x, i, a) => x !== a[i - 1]), ["link", "stop", "link"]);
    assert.equal(sec.querySelector("a").attrs.href, "https://vendor.example/2");
  });
  await check("... but not for ever: after 5 seconds the new one starts and the server answers", async () => {
    for (const hung of ["stop", "link"]) {
      const log = [], timers = [], sec = section([]); let first = true;
      const never = new Promise(() => {});
      const { J } = load({}, "vi", { hooks: () => ({ stop: () => never,
        link: () => { log.push("link"); if (first) { first = false; return hung === "link" ? never : Promise.resolve({ url: "https://vendor.example/go" }); }
          return Promise.reject(new Error("Bạn đang đăng nhập một tài khoản khác.")); } }) }, (fn, ms) => { timers.push([fn, ms]); });
      J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
      sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
      sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
      assert.equal(log.length, 1, hung); assert.ok(timers.length && timers.every((t) => t[1] === 5000), hung);
      timers.forEach((t) => t[0]()); await settle();
      assert.equal(log.length, 2, hung); assert.match(sec.querySelector('[role="alert"]').textContent, /đăng nhập một tài khoản khác/);
    }
  });
  await check("... a finished one is not stopped", async () => {
    const log = [], { J } = load({}, "vi", slot(log)), sec = section([]);
    J.decorateStaff(sec, "openai-oauth", MEMBER, { signin: true, again() {} });
    sec.querySelector("[data-addacc]").on.click(); button(sec, "Lấy link đăng nhập").on.click(); await settle();
    button(sec, "Xong").on.click(); await settle();
    assert.ok(!log.some((x) => x[0] === "stop"), JSON.stringify(log));
  });
  await check("removing asks first, then removes that one", async () => {
    const { J, calls } = load(), sec = section(["acc_me"]);
    let again = 0;
    J.decorateStaff(sec, P, MEMBER, { signin: true, again: () => { again++; } });
    sec.querySelector('[data-id="acc_me"]')._shareMenu[1].run();
    assert.match(sec.textContent, /Gói của tôi/);
    assert.equal(calls.length, 0);
    button(sec, "Gỡ").on.click(); await settle();
    assert.deepEqual(calls[0], ["/ext/thinkos-business/api/ai-remove", { provider: P, account: "acc_me" }]);
    assert.equal(again, 1);
  });
  await check("... and says when it could not", async () => {
    const { J } = load({ "/ext/thinkos-business/api/ai-remove": { ok: false, code: "failed", error: "Chưa gỡ được." } }), sec = section(["acc_me"]);
    J.decorateStaff(sec, P, MEMBER, { signin: true, again() {} });
    sec.querySelector('[data-id="acc_me"]')._shareMenu[1].run();
    button(sec, "Gỡ").on.click(); await settle();
    assert.match(sec.querySelector('[role="alert"]').textContent, /Chưa gỡ được/);
  });
  await check("a core that only knows lists gets one", async () => {
    const { J } = load(), box = el("div");
    J.accounts(box, P, MEMBER, {});
    assert.match(box.textContent, /Gói chung.*Được chia sẻ.*Gói của tôi.*Của bạn/);
  });

  // ---- words ----
  await check("every word is in vi and en, and used", async () => {
    const { J } = load(), vi = J.WORDS.vi, en = J.WORDS.en;
    assert.deepEqual(Object.keys(vi).sort(), Object.keys(en).sort());
    const holes = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.deepEqual(Object.keys(vi).filter((k) => holes(vi[k]) !== holes(en[k])), []);
    const asked = [...SRC.matchAll(/\bw\("([a-z_]+)"/g)].map((m) => m[1]);
    assert.deepEqual(asked.filter((k) => !vi[k]), []);
    assert.deepEqual(Object.keys(vi).filter((k) => !SRC.includes('"' + k + '"')), []);
  });
  await check("English when the page is", async () => {
    const { J } = load({}, "en"), sec = section(["main"]);
    J.decorate(sec, P, OWNER, {});
    assert.equal(text(sec, "main", "tag"), "Only you");
  });
  await check("no HTML from data, no em dash", async () =>
    assert.ok(!/innerHTML|insertAdjacentHTML|outerHTML|\u2014|localStorage|alert\(/.test(SRC)));

  console.log(failed ? failed + " FAILED" : "ALL OK");
  process.exit(failed ? 1 : 0);
})();
