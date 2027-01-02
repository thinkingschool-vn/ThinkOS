/* page-ui.js - building blocks of the Staff page: elements, fields, dialogs, and talking to the server.

   Everything is built from elements; text from people and from the server only ever becomes text. The classes uk-* are the
   dashboard's shared components (ui-kit.css). */
(function (root) {
  "use strict";

  var P = root.ThinkStaff;
  var SVG = "http://www.w3.org/2000/svg";
  // Lucide icons (ISC), as the dashboard draws them: each is a list of [tag, attributes].
  var ICONS = {
    plus: [["path", { d: "M5 12h14M12 5v14" }]],
    x: [["path", { d: "M18 6 6 18M6 6l12 12" }]],
    back: [["path", { d: "m12 19-7-7 7-7M19 12H5" }]],
    next: [["path", { d: "m9 18 6-6-6-6" }]],
    check: [["circle", { cx: 12, cy: 12, r: 10 }], ["path", { d: "m9 12 2 2 4-4" }]],
    clock: [["circle", { cx: 12, cy: 12, r: 10 }], ["path", { d: "M12 6v6l4 2" }]],
    warn: [["path", { d: "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3M12 9v4M12 17h.01" }]],
    lock: [["rect", { x: 3, y: 11, width: 18, height: 11, rx: 2 }], ["path", { d: "M7 11V7a5 5 0 0 1 10 0v4" }]],
    gauge: [["path", { d: "m12 14 4-4M3.34 19a10 10 0 1 1 17.32 0" }]],
    key: [["path", { d: "m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4M21 2l-9.6 9.6" }], ["circle", { cx: 7.5, cy: 15.5, r: 5.5 }]],
    out: [["path", { d: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" }]],
    none: [["circle", { cx: 12, cy: 12, r: 10 }], ["path", { d: "M8 12h8" }]],
    copy: [["rect", { x: 8, y: 8, width: 14, height: 14, rx: 2 }], ["path", { d: "M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" }]],
    info: [["circle", { cx: 12, cy: 12, r: 10 }], ["path", { d: "M12 16v-4M12 8h.01" }]],
  };
  var ids = 0;

  function lang() { return root.JavisI18n ? root.JavisI18n.lang() : "vi"; }
  function locale() { return root.JavisI18n && root.JavisI18n.ready() ? root.JavisI18n.locale() : lang() === "vi" ? "vi-VN" : "en-US"; }
  function w(key, vars) { return P.word(key, vars, lang()); }
  function newId() { return "st" + (++ids); }

  // el("p", {class, on: {click: fn}, ...attributes}, children): a child is an element, text, a list, or nothing.
  function el(tag, attrs) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      var value = attrs[key];
      if (key === "on") Object.keys(value).forEach(function (type) { node.addEventListener(type, value[type]); });
      else if (key === "value" || key === "checked" || key === "disabled") node[key] = value;
      else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : String(value));
    });
    add(node, Array.prototype.slice.call(arguments, 2));
    return node;
  }
  function add(node, children) {
    children.forEach(function (child) {
      if (Array.isArray(child)) add(node, child);
      else if (child !== null && child !== undefined && child !== false && child !== "") node.append(child);
    });
    return node;
  }
  function fill(node) {
    node.replaceChildren();
    return add(node, Array.prototype.slice.call(arguments, 1));
  }

  function icon(name) {
    var svg = document.createElementNS(SVG, "svg");
    var look = { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round",
      "stroke-linejoin": "round", "aria-hidden": "true", class: "st-ic" };
    Object.keys(look).forEach(function (k) { svg.setAttribute(k, look[k]); });
    ICONS[name].forEach(function (shape) {
      var part = document.createElementNS(SVG, shape[0]);
      Object.keys(shape[1]).forEach(function (k) { part.setAttribute(k, shape[1][k]); });
      svg.append(part);
    });
    return svg;
  }

  // kind: "" normal, "pri" primary, "txt" text only, "danger". `more`: further attributes.
  function button(label, kind, onClick, more) {
    var attrs = Object.assign({ type: "button", class: "uk-btn" + (kind ? " uk-btn-" + kind : "") }, more);
    if (onClick) attrs.on = { click: onClick };
    return el("button", attrs, label);
  }
  function iconButton(name, label, onClick, more) {
    return el("button", Object.assign({ type: "button", class: "st-icon", "aria-label": label, title: label, on: { click: onClick } }, more), icon(name));
  }

  function note(kind, text, more) {
    return el("div", { class: "st-note st-note-" + kind, role: kind === "error" ? "alert" : null },
      icon(kind === "info" ? "info" : "warn"), el("div", {}, el("p", {}, text), more));
  }
  function loading(rows) {
    var box = el("div", { class: "uk-skel", role: "status", "aria-busy": "true", "aria-label": w("loading") });
    for (var i = 0; i < rows; i++) box.append(el("div", { class: "uk-skel-row" }));
    return box;
  }
  function failed(text, again) {
    return el("div", { class: "uk-error", role: "alert" }, icon("warn"), el("p", {}, text), button(w("retry"), "", again));
  }
  function empty(text, action) { return el("div", { class: "uk-none" }, el("p", {}, text), action); }
  function toast(text) { root.JavisUiKit.toast(text); }
  function dateTime(seconds) {
    return new Date(seconds * 1000).toLocaleString(locale(), { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  // ---- fields ----

  // A label over its input, a hint under it, and a place for what is wrong: field.say(text).
  function field(label, input, hint) {
    var id = newId(), says = el("p", { class: "st-says", id: id + "s", "aria-live": "polite" });
    input.id = id;
    input.setAttribute("aria-describedby", id + "s" + (hint ? " " + id + "h" : ""));
    var box = el("div", { class: "st-field" }, el("label", { for: id }, label), input,
      hint ? el("p", { class: "st-hint", id: id + "h" }, hint) : null, says);
    return { node: box, input: input, say: function (text) {
      says.textContent = text || "";
      input.setAttribute("aria-invalid", text ? "true" : "false");
    } };
  }
  function input(attrs) { return el("input", Object.assign({ class: "uk-field", type: "text", autocomplete: "off", spellcheck: "false" }, attrs)); }

  // One of a few, as native radio buttons drawn side by side. items: [[value, label]]. onChange(value).
  function choice(legend, items, value, onChange, more) {
    var name = newId();
    return el("fieldset", Object.assign({ class: "st-choice" }, more), el("legend", {}, legend),
      el("div", { class: "st-segs" }, items.map(function (it) {
        return el("label", { class: "st-seg" },
          el("input", { type: "radio", name: name, value: it[0], checked: it[0] === value, on: { change: function () { onChange(it[0]); } } }),
          el("span", {}, it[1]));
      })));
  }
  // One of a few, one under the other.
  function radios(legend, items, value, onChange) {
    var name = newId();
    return el("fieldset", { class: "st-group" }, el("legend", {}, legend), items.map(function (it) {
      return tick("radio", it[1], it[0] === value, function () { onChange(it[0]); }, it[2], { name: name });
    }));
  }
  function check(label, on, onChange, meta) { return tick("checkbox", label, on, onChange, meta); }
  function tick(type, label, on, onChange, meta, more) {
    var box = el("input", Object.assign({ type: type, checked: on, on: { change: function () { onChange(box.checked); } } }, more));
    return el("label", { class: "st-tick" }, box, el("span", {}, el("span", { class: "st-tick-name" }, label),
      meta ? el("span", { class: "st-hint" }, meta) : null));
  }

  // ---- dialogs ----

  // A modal dialog. The browser keeps the focus inside, gives it back at the end, and makes Escape ask to close.
  // On a phone Back closes what is open here, one thing at a time, through the dashboard around this page (app-shell.js):
  // the entries of a frame that is taken away would stay behind and do nothing. Gives what to call when the thing closes by
  // itself, or null when nobody takes Back: a tab of its own, a page that may not look at the one around it, a computer.
  var outs = [];
  function backCloses(close) {
    var out, shell;
    try {
      shell = root.parent !== root && root.parent.matchMedia("(max-width: 860px)").matches && root.parent.JavisShell;
      if (!shell || typeof shell.backCloses !== "function") return null;
      out = shell.backCloses(close);
    } catch (e) { return null; }
    function done() {
      var i = outs.indexOf(done);
      if (i >= 0) { outs.splice(i, 1); out(); }
    }
    outs.push(done);
    return done;
  }
  // The dashboard opened another page. `persisted`: the browser put both aside and may bring them back as they are.
  root.addEventListener("pagehide", function (e) { if (!e.persisted) outs.slice().forEach(function (done) { done(); }); });

  // opts: title, body (nodes), action {label, kind, run(dialog)}, cancel (label), wide, onClose(), mayClose().
  // run returns a promise: true closes the dialog, a function is called once the press is over, anything else leaves it
  // open. While it runs nothing closes it.
  function dialog(opts) {
    var old = document.querySelector(".uk-toast-x");
    if (old) old.click();           // words about the action before this one
    var title = el("h2", { id: newId(), tabindex: "-1" }, opts.title), says = el("div", { class: "st-dlg-says" });
    var body = el("div", { class: "st-dlg-body" }, opts.body), foot = el("div", { class: "st-dlg-foot" });
    var busy = false, go = null, focused = null, out = null, from = document.activeElement && document.activeElement.getAttribute("data-k");
    var close = iconButton("x", w("close"), ask);
    var form = el("form", { novalidate: true, on: { submit: function (e) { e.preventDefault(); act(); } } },
      el("header", { class: "st-dlg-head" }, title, close), body, says, foot);
    var node = el("dialog", { class: "st-dlg" + (opts.wide ? " st-dlg-wide" : ""), "aria-labelledby": title.id, on: {
      cancel: function (e) { e.preventDefault(); },       // Escape, handled below: a second cancel cannot be stopped
      keydown: function (e) { if (e.key === "Escape") { e.preventDefault(); ask(); } },
      close: function () {
        node.remove();
        // The page may have been drawn again meanwhile: then the button that opened this is a new one.
        if (from && document.activeElement === document.body) P.focusOn(from);
        if (opts.onClose) opts.onClose();
      },
    } }, form);
    var me = { node: node, close: shut, say: say, foot: setFoot, body: function () { fill.apply(null, [body].concat(Array.prototype.slice.call(arguments))); },
      title: function (text) { title.textContent = text; }, act: act, busy: function () { return busy; } };

    function shut() {
      if (!node.open) return;
      node.close();
      if (out) out();
    }
    // Back has used up its entry. Still open (at work, or something typed would be lost): the next Back asks again. Not
    // at once, the dashboard is still going through what this Back closes.
    function byBack() {
      if (out) out();
      ask();
      if (node.open) setTimeout(function () { if (node.open) out = backCloses(byBack); }, 0);
    }
    function ask() { if (!busy && (!opts.mayClose || opts.mayClose(me))) shut(); }
    function say(content) {
      fill(says, typeof content === "string" && content ? note("error", content) : content);
      if (content) says.scrollIntoView({ block: "nearest" });
    }
    function setFoot(action, cancel) {
      opts.action = action;
      go = action ? button(action.label, action.kind || "pri", null, { type: "submit", disabled: !!action.disabled }) : null;
      fill(foot, cancel === null ? null : button(cancel || w("cancel"), "", ask), go);
    }
    function hold(on) {
      busy = on;
      if (on) focused = document.activeElement;
      form.setAttribute("aria-busy", on ? "true" : "false");
      [close].concat(Array.prototype.slice.call(foot.querySelectorAll("button"))).forEach(function (b) { b.disabled = on; });
      if (go) go.textContent = on ? w("working") : opts.action.label;
      if (!on && node.open && node.contains(focused)) focused.focus();
    }
    function act() {
      if (busy || !opts.action || (go && go.disabled)) return;
      say("");
      hold(true);
      var mine = opts.action;
      Promise.resolve(mine.run(me)).then(function (done) {
        hold(false);
        if (done === true) shut();
        else if (typeof done === "function") done();
      }, function () { hold(false); say(w("err_page")); });
    }
    me.enable = function (on) { if (go) go.disabled = !on; };

    setFoot(opts.action, opts.cancel);
    document.body.append(node);
    node.showModal();
    out = backCloses(byBack);
    (body.querySelector("[autofocus]") || title).focus();
    return me;
  }

  // ---- the server ----

  // Every answer as an object with `ok`; `error` is then a sentence, never a code. `spoken`: a route of the app that puts
  // a sentence into `error` when it refuses what was typed.
  function request(url, options, spoken) {
    return fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store" }, options)).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (d) {
        var answer = d && typeof d === "object" ? d : {};
        if (r.ok && answer.ok !== false) return Object.assign({}, answer, { ok: true, status: r.status });
        // Only an answer with a code comes from the plugin's own routes, with words in `error`.
        var said = answer.error && (answer.code || (spoken && r.status === 400)) ? String(answer.error) : w(r.status === 401 ? "err_session" : r.status === 403 ? "err_forbidden" : "err_server");
        return Object.assign({}, answer, { ok: false, status: r.status, code: answer.code || "", error: said });
      });
    }, function () { return { ok: false, status: 0, code: "", error: w("err_net") }; });
  }
  function get(path) { return request(path); }
  function post(path, body) {
    return request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  }

  Object.assign(P, { lang: lang, locale: locale, w: w, el: el, fill: fill, icon: icon, button: button, iconButton: iconButton,
    note: note, loading: loading, failed: failed, empty: empty, toast: toast, dateTime: dateTime, field: field, input: input,
    choice: choice, radios: radios, check: check, dialog: dialog, backCloses: backCloses, request: request, get: get, post: post });
})(window);
