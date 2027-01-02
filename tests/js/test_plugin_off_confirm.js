// Plugins page: turning off or removing the plugin that holds other accounts asks first.
//   node tests/js/test_plugin_off_confirm.js
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const JS = read("console.js");
const vi = JSON.parse(read("i18n/vi.json"));
const en = JSON.parse(read("i18n/en.json"));

let fails = 0;
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && detail ? "  [" + String(detail).slice(0, 400) + "]" : ""));
  if (!cond) fails++;
}

// The functions of renderPlugins under test, cut out of console.js and run against stubs.
const page = JS.slice(JS.indexOf("async function renderPlugins(el) {"));
function cut(head) {
  const from = page.indexOf(head);
  const to = page.indexOf("\n    }\n", from);
  if (from < 0 || to < 0) throw new Error("not found in console.js: " + head);
  return page.slice(from, to + 6);
}
const line = (head) => page.slice(page.indexOf(head), page.indexOf("\n", page.indexOf(head)));
const SOURCE = [line("const menuAgain ="), cut("function confirmSheet("), cut("function holderSheet("), cut("async function toggle("),
  cut("async function setRemoved("), cut("function onClick(")].join("\n");

const fill = (s, o) => s.replace(/\{(\w+)\}/g, (m, k) => (o && k in o ? o[k] : m));
function translate(dict) {
  return (k, o) => {
    const key = dict[k] !== undefined ? k : k + (o && o.count === 1 ? ".one" : ".other");
    return dict[key] === undefined ? k : fill(dict[key], o);
  };
}

function world(plugin, dict) {
  const w = { calls: [], sheet: "", closed: 0, menu: 0 };
  const deps = {
    tt: translate(dict || vi),
    esc: (s) => String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;"),
    ic: (n) => `<i data-ic="${n}"></i>`,
    openLayer: (html) => { w.sheet = html; },
    closeLayer: () => { w.sheet = ""; w.closed++; },
    post: async (url, fields) => { w.calls.push([url, fields]); return {}; },
    toast: () => {}, load: async () => {}, alert: () => {}, ui: {},
    window: { JavisReloadPluginMenu: () => { w.menu++; } },
    findP: (slug) => (slug === plugin.slug ? plugin : undefined),
  };
  const api = new Function(...Object.keys(deps), SOURCE + "\nreturn { toggle, setRemoved, onClick };")(...Object.values(deps));
  Object.assign(w, api);
  w.click = async (attr, value) => {
    const button = { dataset: { [attr]: value } };
    w.onClick({ target: { closest: () => button } });
    await new Promise((r) => setImmediate(r));
  };
  return w;
}
const holder = { slug: "thinkos-business", name: "ThinkOS Business", enabled: true, holds_accounts: true, accounts_count: 3 };
const plain = { ...holder, holds_accounts: false, accounts_count: 0 };
const WARN = "3 tài khoản sẽ không đăng nhập được cho tới khi bật lại. Nhắc hẹn và vòng lặp của họ tới giờ trong lúc tắt sẽ tạm dừng, từng người phải tự bật lại. Không mất dữ liệu.";

(async () => {
  // Turn off
  let w = world(holder);
  await w.click("sw", holder.slug);
  check("turning off the holder asks first, no request yet", w.calls.length === 0 && w.sheet.includes("alertdialog"), w.sheet);
  check("title and text", w.sheet.includes("Tắt ThinkOS Business?") && w.sheet.includes(WARN), w.sheet);
  check("the danger button has no bin icon", w.sheet.includes("pl-btn danger") && !w.sheet.includes("trash"), w.sheet);
  check("cancel takes the focus", /data-close data-autofocus/.test(w.sheet));
  await w.click("offYes", holder.slug);
  check("after the yes it calls once", w.calls.length === 1 && w.calls[0][0] === "/plugins/toggle"
    && w.calls[0][1].enabled === "0" && w.sheet === "", JSON.stringify(w.calls));

  w = world(plain);
  await w.click("sw", plain.slug);
  check("any other plugin is switched off at once", w.calls.length === 1 && w.calls[0][1].enabled === "0" && w.sheet === "");

  w = world({ ...holder, enabled: false });
  await w.click("sw", holder.slug);
  check("turning on never asks", w.calls.length === 1 && w.calls[0][1].enabled === "1" && w.sheet === "");
  check("the menu is read again, so the plugin's page is in it without a reload", w.menu === 1, w.menu);

  // Remove
  w = world(holder);
  await w.click("rm", holder.slug);
  check("removing the holder asks once, naming the accounts", w.calls.length === 0 && w.sheet.includes(WARN)
    && w.sheet.includes(vi["cs.pl_rm_body"]) && w.sheet.includes("data-drop-yes"), w.sheet);
  await w.click("dropYes", holder.slug);
  check("after the yes it removes, with no second sheet", w.calls.length === 1 && w.calls[0][0] === "/plugins/remove"
    && w.calls[0][1].removed === "1" && w.sheet === "", JSON.stringify(w.calls) + w.sheet);

  w = world(holder);
  await w.setRemoved(holder, true);
  check("setRemoved of the holder asks first", w.calls.length === 0 && w.sheet.includes(WARN));

  w = world(plain);
  await w.setRemoved(plain, true);
  check("setRemoved of any other plugin calls at once", w.calls.length === 1 && w.sheet === "");

  w = world(plain);
  await w.click("rm", plain.slug);
  check("the usual remove sheet stays as it was", w.sheet.includes("data-rm-yes") && w.sheet.includes("trash-2")
    && !w.sheet.includes("tài khoản sẽ không"), w.sheet);
  await w.click("rmYes", plain.slug);
  check("and removes after its yes", w.calls.length === 1 && w.calls[0][1].removed === "1");
  check("removing takes its page out of the menu", w.menu === 1, w.menu);

  w = world(holder);
  await w.setRemoved(holder, false);
  check("restoring never asks", w.calls.length === 1 && w.calls[0][1].removed === "0" && w.sheet === "");

  w = world({ ...holder, accounts_count: 1 }, en);
  await w.click("sw", holder.slug);
  check("english, one account", w.sheet.includes("Turn off ThinkOS Business?")
    && w.sheet.includes("1 account will not be able to sign in until it is on again. Their reminders and loops that come due meanwhile are paused, and each person has to turn them on again. No data is lost."), w.sheet);
  w = world(holder, en);
  await w.click("sw", holder.slug);
  check("english, several", w.sheet.includes("3 accounts will not be able to sign in until it is on again. Their reminders and loops that come due meanwhile are paused, and each person has to turn them on again. No data is lost."), w.sheet);

  console.log(fails ? `\nFAIL ${fails}` : "\nALL OK");
  process.exit(fails ? 1 : 0);
})();
