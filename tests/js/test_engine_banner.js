/* Test dai bao "chua ket noi Model AI" tren thanh trang thai.
       node tests/js/test_engine_banner.js

   Vi sao co file nay: ban cu ghep ten engine + cau bao loi cua server + huong dan sua,
   ra mot chuoi dai hon ca thanh trang thai nen bi cat cut giua chung - va phan bi cat lai
   dung la phan noi PHAI LAM GI. No con chi sai cho ("mo terminal go /login") vi gio ket noi
   o trang Models. Nguoi dung cung khong can biet "bo nao claude" la gi.

   Kiem tren SOURCE that cua console.js, khong doc thuoc long: doi loi ma quen rao thi CI do. */
const fs = require("fs");
const path = require("path");

const SRC = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard", "console.js"), "utf8");
// Chu trong dai bao da doi vao tu dien i18n o 0.55.14: console.js goi window.t("cs.eng_*"),
// cau tieng Viet nam o dashboard/i18n/vi.json. Nen moi khang dinh ve loi chu phai kiem DU HAI
// VE - giao dien goi DUNG khoa, va khoa do mang DUNG cau - chu kiem mot ve la test ho.
const VI = JSON.parse(fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard", "i18n", "vi.json"), "utf8"));

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// Lay dung than ham refreshEngineBanner de khong bat nham chuoi o cho khac.
// 2026-12-13: the function takes `shared` (the read at start-up shares the + menu's request).
const start = SRC.indexOf("async function refreshEngineBanner(shared)");
const end = SRC.indexOf("\n  function boot()", start);
check("tim thay refreshEngineBanner", start !== -1 && end > start);
const FN = SRC.slice(start, end);

// ---- 1. Khong duoc nhac ten engine hay bat mo terminal ----
check("khong noi 'Bo nao' trong dai bao", FN.indexOf('"Bộ não') === -1);
check("khong bat mo terminal go /login", FN.indexOf("/login") === -1);
// Checked on the drawn HTML in part 7: the server's message is in the tooltip, not in the words on screen.

// ---- 2. Phai noi dung viec can lam ----
// 2027-01-02 (design of 2027-01-01, section 6): one sentence and one button over the content, not a pressable label.
check("noi ro la mat ket noi AI", FN.indexOf('"cs.ai_down_title"') !== -1 && (VI["cs.ai_down_title"] || "").indexOf("Mất kết nối AI") !== -1);
check("moi nguoi dung bam", FN.indexOf('"cs.ai_reconnect"') !== -1 && (VI["cs.ai_reconnect"] || "").indexOf("Kết nối lại") !== -1);

// ---- 3. Do dai: phai ngan ----
const text = [VI["cs.ai_down_title"], VI["cs.ai_down_text"]].join(" ").trim();
check(`dai bao du ngan (${text.length} ky tu, tran 60)`, text.length > 0 && text.length <= 60);
check("dai bao khong con noi chuoi dai", FN.indexOf('+ " " + (ENGINE_FIX_UI') === -1);

// ---- 4. Chi tiet ky thuat chuyen vao tooltip, khong bo di ----
// Van can khi di hoi, chi la khong dang chiem cho tren dai.
check("van giu chi tiet ky thuat trong tooltip", FN.indexOf('<p title="') !== -1 && FN.indexOf('"cs.eng_dead"') !== -1);

// ---- 5. Bam duoc va dan toi dung cho ----
// Bao "chua ket noi" ma khong dua duoc nguoi ta toi cho ket noi thi chi la than phien.
check("nut cua dai bao co gan su kien bam", SRC.indexOf('bar.addEventListener("click"') !== -1);
check("bam thi sang trang Models", SRC.indexOf('navigateTo("models")') !== -1);
check("nut la nut that (uk-btn)", FN.indexOf('<button type="button" class="uk-btn">') !== -1);

// ---- 6. Bang chung day la loi THAT tung xay ra ----
check("khong con bang tra ENGINE_FIX_UI cu", SRC.indexOf("ENGINE_FIX_UI") === -1);

// ---- 7. The banner never shows a raw dictionary key ----
// On a cold load the health answer often lands before the dictionary. Nothing is drawn until the words are there (the
// strip is read out aloud), and the dictionary event then draws it from the kept answer, without a second request.
(async function () {
  const from = SRC.indexOf("  let _engineDead = [];");
  check("the kept health answer and the draw function sit right before boot()", from !== -1 && from < end);
  const listeners = {};
  let fetches = 0;
  let dict = null;   // null = the dictionary has not arrived yet
  const banner = { innerHTML: "", offsetHeight: 0 };
  const win = {
    t: (k, v) => ((dict && dict[k]) || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? v[n] : m)),
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent() {},
  };
  const doc = { getElementById: (id) => (id === "aiBanner" ? banner : null), documentElement: { style: { setProperty() {} } } };
  const fetchFake = async () => {
    fetches++;
    return { ok: true, json: async () => ({ engines: { claude: { ok: false, message: "not signed in" } } }) };
  };
  const make = new Function("window", "document", "fetch", "WARN_ICON", "esc", "CustomEvent", "Event",
    SRC.slice(from !== -1 ? from : start, end) + "\nreturn { refreshEngineBanner: refreshEngineBanner };");
  const api = make(win, doc, fetchFake, "<i></i>", (x) => String(x), function () {}, function () {});
  await api.refreshEngineBanner();
  check("before the dictionary nothing is drawn", banner.innerHTML === "" && fetches === 1, banner.innerHTML);
  dict = VI;
  (listeners["javis:i18n"] || []).forEach((fn) => fn());
  check("the dictionary event draws the banner with the real sentence",
    banner.innerHTML.indexOf("Mất kết nối AI") !== -1 && banner.innerHTML.indexOf("cs.ai_") === -1, banner.innerHTML);
  check("the tooltip is drawn with words too", banner.innerHTML.indexOf("cs.eng_") === -1 && banner.innerHTML.indexOf('title="Chưa') !== -1,
    banner.innerHTML);
  check("the redraw asks the server nothing", fetches === 1);
  const tip = (banner.innerHTML.match(/ title="([^"]*)"/) || [])[1] || "";
  const seen = banner.innerHTML.replace(/<[^>]*>/g, " ");
  check("khong ghep cau bao loi cua server vao dai bao",
    tip.indexOf("not signed in") !== -1 && seen.indexOf("not signed in") === -1 && seen.indexOf("Mất kết nối AI") !== -1,
    banner.innerHTML);

  console.log();
  if (fails.length) {
    console.log("THAT BAI " + fails.length + ": " + fails.join(", "));
    process.exit(1);
  }
  console.log("OK - test_engine_banner: tat ca pass");
})();
