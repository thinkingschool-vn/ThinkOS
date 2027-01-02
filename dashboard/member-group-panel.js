/* member-group-panel.js - the side panel of the Groups page and what its two forms share: the panel itself (the whole
   screen on a phone), a question before something that cannot be taken back, and a list of people or assistants with who
   can still be added. member-group-info.js fills them. Lazy group "membergroups". No em dash.

   One layer is on top: it keeps the focus, Escape and a phone's Back close it and nothing below it. */
(function (root) {
  "use strict";

  var FIND_FROM = 9;            // so many to choose from and there is a search field
  var stack = [];               // open layers, the top one last: {el, close}

  function kit() { return root.JavisMemberGroups.kit; }
  function t(k, o) { return kit().t(k, o); }
  function esc(s) { return kit().esc(s); }
  function ic(name) { return kit().ic(name); }
  function top() { return stack[stack.length - 1]; }
  function backCloses(fn) { return root.JavisShell && root.JavisShell.backCloses ? root.JavisShell.backCloses(fn) : function () {}; }

  function stops(el) {
    return Array.prototype.filter.call(el.querySelectorAll("button, input"), function (x) { return !x.disabled && x.getClientRects().length > 0; });
  }
  function onKey(e) {
    var layer = top();
    if (!layer || e.isComposing) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      layer.close();
    } else if (e.key === "Tab") {
      var all = stops(layer.el), at = document.activeElement, i = all.indexOf(at);
      if (!all.length || (i > 0 && i < all.length - 1)) return;
      if (i < 0 && layer.el.contains(at) && !e.shiftKey) return;       // the heading: on to what comes after it
      var to = e.shiftKey ? (i <= 0 ? all[all.length - 1] : null) : i < 0 || i === all.length - 1 ? all[0] : null;
      if (to) { e.preventDefault(); to.focus(); }
    }
  }
  // The page below may move the focus when it draws itself again: it comes back to the layer.
  function onFocus(e) {
    var layer = top(), at = e.target;
    if (layer && at && at.closest && !layer.el.contains(at) && !at.closest("#toastHost")) (layer.last && layer.last.isConnected ? layer.last : layer.el.querySelector("h2")).focus({ preventScroll: true });
    else if (layer && layer.el.contains(at)) layer.last = at;
  }
  function put(layer) {
    if (!stack.length) {
      document.addEventListener("keydown", onKey, true);
      document.addEventListener("focusin", onFocus);
    }
    layer.from = document.activeElement;
    stack.push(layer);
    document.body.appendChild(layer.el);
  }
  function take(layer) {
    stack = stack.filter(function (x) { return x !== layer; });
    if (!stack.length) {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocus);
    }
    layer.el.remove();
    var to = layer.from && layer.from.isConnected ? layer.from : null, said = document.querySelector(".gchat-said");
    // What opened it may be gone with its group: then the line that says so, else the first group there is.
    if (!to && !stack.length) to = (said && said.textContent ? said : document.querySelector("[data-open]")) || said;
    if (to) to.focus({ preventScroll: true });
  }
  function layerOf(cls, html) {
    var el = document.createElement("div");
    el.className = "gchat-layer " + cls;
    el.innerHTML = '<div class="gchat-scrim" data-shut></div>' + html;
    return { el: el };
  }

  // A question with two answers; resolves true for `yes` only. {title, text, yes, no}
  function ask(q) {
    return new Promise(function (resolve) {
      var layer = layerOf("gchat-asks", '<div class="gchat-ask" role="alertdialog" aria-modal="true" aria-labelledby="gchatAskH" aria-describedby="gchatAskP">' +
        '<h2 id="gchatAskH" tabindex="-1">' + esc(q.title) + '</h2><p id="gchatAskP">' + esc(q.text) + '</p><div class="gchat-acts">' +
        '<button type="button" class="uk-btn" data-shut>' + esc(q.no || t("common.cancel")) + "</button>" +
        '<button type="button" class="uk-btn uk-btn-danger" data-yes>' + esc(q.yes) + "</button></div></div>");
      var end = function (yes) {
        if (stack.indexOf(layer) < 0) return;
        take(layer);
        step();
        resolve(yes);
      };
      layer.close = function () { end(false); };
      layer.el.addEventListener("click", function (e) {
        if (e.target.closest("[data-yes]")) end(true);
        else if (e.target.closest("[data-shut]")) end(false);
      });
      put(layer);
      var step = backCloses(layer.close);
      layer.el.querySelector(".uk-btn").focus({ preventScroll: true });
    });
  }

  // o: {title, unsaved() -> a question for ask() or null, closed()}. What comes back: el, draw(body rows, foot rows),
  // say(words for a screen reader), up(), leave() (asks when something is unsaved), shut() (does not).
  function open(o) {
    var layer = layerOf("gchat-side-panel", '<section class="gchat-panel" role="dialog" aria-modal="true" aria-labelledby="gchatPanelH">' +
      '<header class="gchat-ph"><h2 id="gchatPanelH" tabindex="-1"></h2>' + kit().button("gchat-ic", "data-shut", "x", t("common.close")) + "</header>" +
      '<div class="gchat-pb"></div><footer class="gchat-pf"></footer><p class="gchat-words" role="status" data-live></p></section>');
    var el = layer.el, step, asking = false;
    var up = function () { return stack.indexOf(layer) >= 0; };
    function shut() {
      if (!up()) return;
      while (top() !== layer) top().close();
      take(layer);
      step();
      if (o.closed) o.closed();
    }
    async function leave() {
      if (asking || !up()) return;
      var q = o.unsaved();
      if (q) {
        asking = true;
        var yes = await ask(q);
        asking = false;
        if (!yes) return;
      }
      shut();
    }
    // Back took our entry out of the history: with a question to ask the panel stays, so it gets a new one.
    function back() {
      step = function () {};
      if (!o.unsaved()) return shut();
      setTimeout(function () {
        if (!up()) return;
        step = backCloses(back);
        leave();
      }, 0);
    }
    layer.close = leave;
    el.addEventListener("click", function (e) { if (e.target.closest("[data-shut]")) leave(); });
    put(layer);
    step = backCloses(back);
    el.querySelector("h2").focus({ preventScroll: true });
    return { el: el, up: up, leave: leave, shut: shut,
      say: function (words) { el.querySelector("[data-live]").textContent = words; },
      draw: function (body, foot) {
        el.querySelector("h2").textContent = o.title();
        kit().patch(el.querySelector(".gchat-pb"), body);
        kit().patch(el.querySelector(".gchat-pf"), foot);
      } };
  }

  // ---- pieces of a form ----
  function line(key, cls, icon, words) {
    return { key: key, html: '<p class="gchat-line ' + cls + '">' + (icon ? ic(icon) : "") + "<span>" + esc(words) + "</span></p>" };
  }
  function nameRow() {
    return { key: "name", html: '<div class="gchat-field"><label for="gchatName">' + esc(t("mg.name")) + '</label><input type="text" class="uk-field" id="gchatName" maxlength="120" ' +
      'autocomplete="off" aria-describedby="gchatNameE"><p class="gchat-bad" id="gchatNameE" role="alert"></p></div>' };
  }
  function fillName(el, value, bad, still) {
    var box = el.querySelector("#gchatName");
    if (!box) return;
    if (box.value !== value) box.value = value;
    box.readOnly = !!still;
    box.setAttribute("aria-invalid", String(!!bad));
    el.querySelector("#gchatNameE").textContent = bad || "";
  }

  // The words and the state of a button change, the button stays: it keeps the focus.
  function fillButton(el, what, busy, words) {
    var b = el.querySelector(what);
    if (!b) return;
    b.setAttribute("aria-disabled", String(!!busy));
    b.querySelector("span").textContent = words;
  }

  var WORDS = { people: { add: "mg.add_people", find: "mg.find_people" }, agents: { add: "mg.add_agents", find: "mg.find_agents" } };
  // The list `kind` ("people", "agents") of a form. Its html never changes, fillPart() puts in what does.
  function partRow(kind, edit, toggles) {
    var id = "gchat-" + kind;
    return { key: kind, html: '<div class="gchat-part" data-part="' + kind + '" role="group" aria-labelledby="' + id + 'H" aria-describedby="' + id + 'E">' +
      '<h3 id="' + id + 'H" tabindex="-1"></h3><ul class="gchat-here"></ul><p class="gchat-bad" id="' + id + 'E" role="alert" tabindex="-1"></p>' + (!edit ? "" :
        (toggles ? '<button type="button" class="uk-btn gchat-add" data-add aria-expanded="false" aria-controls="' + id + 'M">' + ic("plus") + "<span>" + esc(t(WORDS[kind].add)) + "</span></button>" : "") +
        '<div class="gchat-can" id="' + id + 'M"><label class="gchat-find">' + ic("search") + '<input type="text" data-find autocomplete="off" spellcheck="false" placeholder="' + esc(t(WORDS[kind].find)) +
        '" aria-label="' + esc(t(WORDS[kind].find)) + '"></label><p class="gchat-none"></p><ul></ul></div>') + "</div>" };
  }
  function face(kind, name) {
    return '<span class="gchat-face" aria-hidden="true">' + (kind === "agents" ? ic("bot") : esc((Array.from(name)[0] || "").toUpperCase())) + "</span>";
  }
  // `hint` tells two of one name apart, `note` is what happens to the row, `act`: [data attribute, icon, words].
  function hereHtml(kind, x) {
    var said = [x.hint, x.note].filter(Boolean).join(" · ");
    return '<li class="gchat-one' + (x.out ? " out" : "") + (x.bad ? " bad" : "") + '">' + face(kind, x.name) + '<span class="gchat-one-t"><b>' + esc(x.name) + "</b>" +
      (said ? "<small>" + esc(said) + "</small>" : "") + "</span>" +
      (x.act ? kit().button("gchat-ic", x.act[0] + '="' + esc(x.id) + '"', x.act[1], x.act[2] + (x.hint ? " (" + x.hint + ")" : "")) : "") + "</li>";
  }
  function canHtml(kind, x) {
    return '<li><button type="button" class="gchat-put" data-put="' + esc(x.id) + '">' + face(kind, x.name) + '<span class="gchat-one-t"><b>' + esc(x.name) + "</b>" +
      (x.hint ? "<small>" + esc(x.hint) + "</small>" : "") + "</span>" + ic("plus") + '<span class="gchat-words">' + esc(t("mg.add")) + "</span></button></li>";
  }
  // o: {title, here: [row], bad, open, q, can: [{id, name, hint}], none, full}. `none`: there is nobody to choose from;
  // `full`: words for when no more fit.
  function fillPart(el, kind, o) {
    var part = el.querySelector('[data-part="' + kind + '"]'), box = part.querySelector(".gchat-can"), add = part.querySelector(".gchat-add");
    part.querySelector("h3").textContent = o.title;
    kit().patch(part.querySelector(".gchat-here"), o.here.map(function (x) { return { key: x.key, html: hereHtml(kind, x) }; }));
    part.querySelector(".gchat-bad").textContent = o.bad || "";
    if (!box) return;
    if (add) add.setAttribute("aria-expanded", String(!!o.open));
    box.hidden = !o.open;
    var find = box.querySelector("[data-find]"), shown = o.full ? [] : o.can.filter(function (x) { return root.JavisMemberGroupsModel.nameHas(x.name, o.q) || (x.hint && x.hint.indexOf(o.q) >= 0); });
    box.querySelector(".gchat-find").hidden = !!o.full || (o.can.length < FIND_FROM && !o.q);
    if (find.value !== o.q) find.value = o.q;
    var none = o.full || (!o.can.length ? o.none : shown.length ? "" : t("mg.no_match"));
    box.querySelector(".gchat-none").textContent = none;
    kit().patch(box.querySelector("ul"), shown.map(function (x) { return { key: "c" + x.id, html: canHtml(kind, x) }; }));
  }
  // After one was added its button is gone: the focus goes to the one that took its place, else to the list's name.
  function focusAfterPut(el, kind, index) {
    var part = el.querySelector('[data-part="' + kind + '"]'), all = part.querySelectorAll("[data-put]"), find = part.querySelector(".gchat-find");
    (all[Math.min(index, all.length - 1)] || (find && !find.hidden ? find.querySelector("input") : part.querySelector("h3"))).focus({ preventScroll: true });
  }

  root.JavisMemberGroupPanel = { open: open, ask: ask, line: line, nameRow: nameRow, fillName: fillName, fillButton: fillButton, partRow: partRow, fillPart: fillPart,
    focusAfterPut: focusAfterPut };
})(window);
