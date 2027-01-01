/* ai.js - AI accounts of ThinkOS Business on the Models page: window.JBAI, called by dashboard/ai-share-slot.js.

   The owner's page (`decorate`) says who uses each account and leads to the Staff page, where rights are given. A person's
   page (`decorateStaff`) marks what is theirs and what is shared, and signs in, signs in again and removes their own
   plans. The sign-in itself is the core's (the hooks of ai-share-slot.js). Loaded into the dashboard, so it uses the
   dashboard's classes; what comes from people only ever becomes text. Tested in node (tests/js/test_business_ai.js). */
(function (root) {
  "use strict";

  var BASE = "/ext/thinkos-business/", PAGE = "ext:thinkos-business";
  var WORDS = { vi: {
    only_you: "Chỉ bạn dùng", one_user: "1 người dùng được", users: "{n} người dùng được", of: "Của {name}",
    who: "Ai được dùng", who_sub: "Xem và sửa ở trang Nhân viên", and_more: "và {n} người nữa",
    mine: "Của bạn", shared: "Được chia sẻ", unnamed: "Tài khoản của bạn",
    again: "Đăng nhập lại", remove: "Gỡ khỏi máy", remove_go: "Gỡ", keep: "Giữ lại", cancel: "Hủy", done: "Xong",
    add_title: "Thêm gói của bạn", add_note: "Gói này chỉ bạn dùng.", again_title: "Đăng nhập lại: {name}",
    name_label: "Tên gọi, ví dụ Gói của tôi", get_link: "Lấy link đăng nhập",
    open_link: "Mở trang đăng nhập", code_step: "Đăng nhập ở trang đó, rồi dán mã hiện ra vào đây.", code_label: "Mã đăng nhập",
    code_needed: "Dán mã từ trang đăng nhập vào ô này đã.", web_step: "Đăng nhập ở trang đó, rồi quay lại đây bấm Xong.",
    working: "Đang làm...", remove_ask: "Gỡ {name} khỏi máy này? Việc đang dùng tài khoản này sẽ chuyển sang tài khoản khác, nếu bạn có. Sau này bạn đăng nhập lại được.",
    err: "Chưa làm được. Hãy thử lại.",
  }, en: {
    only_you: "Only you", one_user: "1 person can use it", users: "{n} people can use it", of: "{name}'s own",
    who: "Who may use it", who_sub: "See and change it on the Staff page", and_more: "and {n} more",
    mine: "Yours", shared: "Shared with you", unnamed: "Your account",
    again: "Sign in again", remove: "Remove from this machine", remove_go: "Remove", keep: "Keep", cancel: "Cancel", done: "Done",
    add_title: "Add your plan", add_note: "Only you use this plan.", again_title: "Sign in again: {name}",
    name_label: "A name, for example My plan", get_link: "Get a sign-in link",
    open_link: "Open the sign-in page", code_step: "Sign in on that page, then paste the code it shows here.", code_label: "Sign-in code",
    code_needed: "Paste the code from the sign-in page here first.", web_step: "Sign in on that page, then come back and press Done.",
    working: "Working...", remove_ask: "Remove {name} from this machine? Work on this account moves to another one, if you have one. You can sign in again later.",
    err: "It did not work. Try again.",
  } };
  var NAMES_SHOWN = 3;
  var NEEDS_CODE = { "anthropic-cli": true };
  var flows = {};             // card -> the form open on it: the page is drawn anew while a sign-in is under way
  var ended = Promise.resolve();      // the sign-ins that were left: the core takes one at a time, so a new one waits,
  var END_WAIT_MS = 5000;             // but not for ever: then it starts, and the server says what is in the way

  function w(key, vars) {
    var table = root.JavisI18n && root.JavisI18n.lang() !== "vi" ? WORDS.en : WORDS.vi;
    return table[key].replace(/\{(\w+)\}/g, function (hole, name) { return vars && name in vars ? String(vars[name]) : hole; });
  }
  function el(tag, attrs) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    Array.prototype.slice.call(arguments, 2).forEach(function (c) { if (c) n.append(c); });
    return n;
  }
  function button(label, kind, run) {
    var b = el("button", { type: "button", "class": "uk-btn" + (kind ? " uk-btn-" + kind : "") }, label);
    b.addEventListener("click", run);
    return b;
  }
  function ask(path, body) {
    return fetch(BASE + path, body === undefined ? { credentials: "same-origin" } : { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json(); }).then(function (d) { return d || {}; }, function () { return {}; });
  }

  function load() {
    return ask("api/ai").then(function (d) { return d.ok ? d : { supported: false, accounts: [], may_add: [] }; });
  }
  function rowsOf(data, pid) { return (data.accounts || []).filter(function (a) { return a.provider === pid; }); }
  // fn(row of the page, account) for every account of this card the plugin knows.
  function eachRow(sec, pid, data, fn) {
    sec.querySelectorAll("li[data-id]").forEach(function (li) {
      var a = rowsOf(data, pid).find(function (x) { return x.key === pid + "|" + li.getAttribute("data-id"); });
      if (a) fn(li, a);
    });
  }
  function write(li, what, text) {
    var n = li.querySelector("[data-share-" + what + "]");
    if (!n) return;
    n.textContent = text;
    n.hidden = !text;
  }

  // ---- the owner's Models page ----

  function usedBy(a) {
    if (a.of) return w("of", { name: a.of });
    return !a.users.length ? w("only_you") : a.users.length === 1 ? w("one_user") : w("users", { n: a.users.length });
  }
  function names(a) {
    var more = a.users.length - NAMES_SHOWN;
    return !a.users.length ? "" : " · " + (a.teams.length ? a.teams.join(", ") + ": " : "") + a.users.slice(0, NAMES_SHOWN).join(", ")
      + (more > 0 ? " " + w("and_more", { n: more }) : "");
  }
  function openStaff(sec, at) {
    // Out of the card's popup first: on a phone it holds a step of the browser's Back.
    for (var n = sec; n; n = n.parentElement) if (n._ordUi && root.JavisModelsPanel) { root.JavisModelsPanel.close(n); break; }
    root.JavisExtHash = { id: PAGE, hash: at || "" };
    root.Alpine.store("nav").go(PAGE);
  }
  function decorate(sec, pid, data) {
    eachRow(sec, pid, data, function (li, a) {
      write(li, "tag", usedBy(a));
      write(li, "sub", names(a));
      li._shareMenu = [{ ic: "users", label: w("who"), sub: w("who_sub"), run: function () { openStaff(sec, a.at); } }];
    });
  }

  // ---- a person's own Models page ----

  function decorateStaff(sec, pid, data, opts) {
    var may = !!(opts && opts.signin) && (data.may_add || []).indexOf(pid) >= 0;
    var again = (opts && opts.again) || function () {};
    eachRow(sec, pid, data, function (li, a) {
      write(li, "tag", w(a.mine ? "mine" : "shared"));
      if (!a.mine) return;
      var name = a.own_name || w("unnamed"), id = a.key.slice(pid.length + 1);
      li._shareMenu = [may && { ic: "log-in", label: w("again"), run: function () { signIn(sec, pid, again, { id: id, name: name }); } },
        { ic: "trash-2", label: w("remove"), danger: true, run: function () { removing(sec, pid, again, id, name); } }].filter(Boolean);
    });
    var add = sec.querySelector("[data-addacc]");
    if (add && may) add.addEventListener("click", function () { signIn(sec, pid, again, null); });
    if (flows[pid]) { flows[pid].again = again; put(sec, flows[pid]); }
  }

  // One form at a time on a card. `flow`: {node, again, leave()}; end() also ends what it began on the server.
  function put(sec, flow) {
    var slot = sec.querySelector("[data-share-form]");
    if (slot) slot.replaceChildren(flow.node);
  }
  function open(sec, pid, again, title) {
    if (flows[pid]) flows[pid].end();
    var says = el("p", { role: "alert", "class": "ord-sfmsg" }), body = el("div", { "class": "ord-sform" }), busy = false;
    var node = el("div", { role: "group", "aria-label": title }, el("h5", { "class": "uk-row-main" }, title), body, says);
    var flow = flows[pid] = { node: node, again: again, leave: function () { if (flows[pid] === flow) delete flows[pid]; node.remove(); } };
    flow.end = flow.leave;
    flow.show = function () { body.replaceChildren.apply(body, Array.prototype.filter.call(arguments, Boolean)); };
    flow.say = function (text) { says.textContent = text; };
    // One press at a time. What goes wrong is said, and the buttons work again.
    flow.press = function (b, work) {
      if (busy) return;
      var label = b.textContent;
      busy = true;
      flow.say("");
      b.disabled = true;
      b.textContent = w("working");
      Promise.resolve().then(work).then(null, function (e) { flow.say((e && e.message) || w("err")); }).then(function () {
        busy = false;
        b.disabled = false;
        b.textContent = label;
      });
    };
    flow.done = function () { flow.leave(); flow.again(); };
    put(sec, flow);
    return flow;
  }
  function field(label, attrs) { return el("input", Object.assign({ "class": "js-input", "aria-label": label, placeholder: label, autocomplete: "off", spellcheck: "false" }, attrs)); }
  function actions() { return el.apply(null, ["div", { "class": "ord-btns" }].concat(Array.prototype.slice.call(arguments))); }

  // `old`: {id, name} of an own account signed in again, null for a new one.
  function signIn(sec, pid, again, old) {
    var flow = open(sec, pid, again, old ? w("again_title", { name: old.name }) : w("add_title"));
    var code = el("p", { "class": "ais-code" }), hooks = root.JavisAiSlot.hooks(pid, code, function () { flow.done(); });
    var linking = Promise.resolve();      // a link that is being made has to be there before it can be stopped
    code.hidden = true;
    function cancel() { return button(w("cancel"), "", function () { flow.end(); }); }
    flow.end = function () {
      flow.leave();
      var stopped = linking.then(function () { return hooks.stop(); }).then(null, function () {});
      ended = Promise.all([ended, stopped]);
    };
    function start(name) {
      var enough = new Promise(function (go) { setTimeout(go, END_WAIT_MS); });
      return Promise.race([ended, enough]).then(function () { return flows[pid] === flow ? begin(name) : null; });
    }
    function begin(name) {
      var link = hooks.link(old ? { account_id: old.id, choice: { name: name } } : { choice: { name: name } });
      linking = link.then(null, function () {});
      return link.then(function (d) {
        if (flows[pid] !== flow) return;          // left while the link was being made: end() stops it
        if (!/^https:\/\//.test(String((d && d.url) || ""))) { if (flows[pid]) hooks.stop(); throw new Error(w("err")); }
        second(d.url);
      });
    }
    function second(url) {
      var key = NEEDS_CODE[pid] ? field(w("code_label"), {}) : null;
      var ready = button(w("done"), "pri", function () {
        var typed = key ? key.value.trim() : "";
        if (key && !typed) { flow.say(w("code_needed")); key.focus(); return; }
        flow.press(ready, function () { return hooks.finish(typed); });
      });
      var link = el("a", { href: url, target: "_blank", rel: "noopener noreferrer", "class": "uk-btn" }, w("open_link"));
      flow.show(actions(link), code, el("p", {}, w(key ? "code_step" : "web_step")), key, actions(cancel(), ready));
      flow.node.scrollIntoView({ block: "nearest" });
      link.focus({ preventScroll: true });
    }
    if (old) {
      var retry = button(w("get_link"), "pri", function () { flow.press(retry, function () { return start(old.name); }); });
      flow.show(actions(cancel(), retry));
      flow.press(retry, function () { return start(old.name); });
      return;
    }
    var name = field(w("name_label"), { maxlength: "60" });
    var go = button(w("get_link"), "pri", function () { flow.press(go, function () { return start(name.value.trim()); }); });
    flow.show(el("p", {}, w("add_note")), name, actions(cancel(), go));
    flow.node.scrollIntoView({ block: "nearest" });
    name.focus();
  }

  function removing(sec, pid, again, id, name) {
    var flow = open(sec, pid, again, w("remove"));
    var go = button(w("remove_go"), "danger", function () {
      flow.press(go, function () {
        return ask("api/ai-remove", { provider: pid, account: id }).then(function (d) {
          if (!d.ok) throw new Error((d.code && d.error) || w("err"));
          flow.done();
        });
      });
    });
    var keep = button(w("keep"), "", function () { flow.leave(); });
    flow.show(el("p", {}, w("remove_ask", { name: name })), actions(keep, go));
    flow.node.scrollIntoView({ block: "nearest" });
    keep.focus();
  }

  // A dashboard that cannot let a plugin write on its rows: a list to read.
  function accounts(box, pid, data) {
    function redraw() {
      box.replaceChildren();
      rowsOf(data, pid).forEach(function (a) {
        box.append(el("p", {}, (a.own_name || a.name || w("unnamed")) + " · " + (data.role === "owner" ? usedBy(a) : w(a.mine ? "mine" : "shared"))));
      });
    }
    redraw();
    return { redraw: redraw };
  }

  root.JBAI = { load: load, accounts: accounts, decorate: decorate, decorateStaff: decorateStaff, WORDS: WORDS };
})(window);
