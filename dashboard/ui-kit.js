/* Shared dashboard components: page tabs, segmented choice, filter chips, empty, error and loading blocks, toast.
 * Section 7 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md. Styles are in ui-kit.css.
 *
 * Builders return HTML strings. Text and ids are escaped here. `attr` (the data attribute that carries the id),
 * `button.attr` and `retryAttr` are written into the tag as they are: they come from the calling code, never from data. */
(function () {
  "use strict";

  var TOAST_MS = 6000;

  function tw(key) {
    if (typeof window !== "undefined" && window.t) return window.t(key);
    try { return require("./i18n/vi.json")[key] || key; } catch (e) { return key; }
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function icon(name) {
    return typeof window !== "undefined" && typeof window.ic === "function" ? window.ic(name) : "";
  }
  function button(cls, attrs, inner) {
    return '<button type="button" class="' + cls + '"' + (attrs ? " " + attrs : "") + ">" + inner + "</button>";
  }
  function data(attr, id) { return attr + '="' + esc(id) + '"'; }

  // `panel`: the id of the element that shows the open page; the caller makes it a tabpanel named after panel-<tab id>.
  // `label` names the row.
  function tabs(items, active, attr, panel, label) {
    var stop = items.some(function (it) { return it.id === active; }) ? active : (items[0] || {}).id;
    return '<div class="uk-tabs" role="tablist" data-arrows' + (label ? ' aria-label="' + esc(label) + '"' : "") + ">" + items.map(function (it) {
      var mark = it.dot ? '<span class="uk-dot" role="img" aria-label="' + esc(tw("nav.unread")) + '"></span>' : "";
      if (it.locked) mark += '<span class="uk-lock" role="img" aria-label="' + esc(tw("common.locked")) + '">' + icon("lock") + "</span>";
      return button("uk-tab", 'role="tab" tabindex="' + (it.id === stop ? 0 : -1) + '" ' +
        (panel ? 'id="' + esc(panel + "-" + it.id) + '" ' + (it.id === active ? 'aria-controls="' + panel + '" ' : "") : "") +
        'aria-selected="' + (it.id === active) + '" ' + data(attr, it.id), esc(it.label) + (mark && " ") + mark);   // the space keeps the spoken words apart
    }).join("") + "</div>";
  }
  // Arrows, Home and End move the focus only, because leaving a page may ask about unsaved changes; Enter or Space opens.
  // The row is one tab stop: the focused tab, else the open one.
  function onTabs(e) {
    var tab = e.target.closest && e.target.closest(".uk-tabs[data-arrows] [role=\"tab\"]");
    if (!tab) return;
    var row = tab.parentElement, all = Array.prototype.slice.call(row.children), i = all.indexOf(tab), n = all.length;
    if (e.type === "keydown") {
      var to = { ArrowRight: (i + 1) % n, ArrowLeft: (i + n - 1) % n, Home: 0, End: n - 1 }[e.key];
      if (to === undefined || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
      e.preventDefault();
      all[to].focus({ preventScroll: true });
      reveal(all[to]);
      return;
    }
    if (e.type === "focusout") {
      if (e.relatedTarget && row.contains(e.relatedTarget)) return;
      tab = row.querySelector('[aria-selected="true"]') || all[0];
    }
    all.forEach(function (x) { x.setAttribute("tabindex", x === tab ? "0" : "-1"); });
  }
  if (typeof document !== "undefined" && document.addEventListener) {
    ["keydown", "focusin", "focusout"].forEach(function (name) { document.addEventListener(name, onTabs); });
  }

  function segment(items, active, attr) {
    return '<div class="uk-seg" role="group">' + items.map(function (it) {
      return button("uk-seg-btn", 'aria-pressed="' + (it.id === active) + '" ' + data(attr, it.id), esc(it.label));
    }).join("") + "</div>";
  }

  function chip(item, attr) {
    var count = item.count == null ? "" : "<b>" + esc(item.count) + "</b>";
    return button("uk-chip", 'aria-pressed="' + !!item.on + '" ' + data(attr, item.id), esc(item.label) + count);
  }

  function empty(opts) {
    var b = opts.button;
    return '<div class="uk-none">' + (opts.icon ? icon(opts.icon) : "") + "<p>" + esc(opts.text) + "</p>" +
      (b ? button("uk-btn", b.attr, esc(b.label)) : "") + "</div>";
  }

  function error(opts) {
    return '<div class="uk-error" role="alert">' + icon("triangle-alert") + "<p>" + esc(opts.text) + "</p>" +
      button("uk-btn", opts.retryAttr, esc(tw("common.retry"))) + "</div>";
  }

  function skeleton(rows) {
    return '<div class="uk-skel" role="status" aria-busy="true" aria-label="' + esc(tw("common.loading")) + '">' +
      new Array(Math.max(1, rows | 0) + 1).join('<div class="uk-skel-row"></div>') + "</div>";
  }

  // On a narrow screen the tab strip scrolls sideways. Call this after drawing tabs() into `root`: it moves the strip,
  // and only the strip, until the open tab is inside it.
  function revealTab(root) {
    var tab = root.querySelector('[role="tab"][aria-selected="true"]');
    if (tab) reveal(tab);
  }
  function reveal(tab) {
    var strip = tab.parentElement, box = strip.getBoundingClientRect(), at = tab.getBoundingClientRect();
    if (at.right > box.right) strip.scrollLeft += at.right - box.right;
    else if (at.left < box.left) strip.scrollLeft -= box.left - at.left;
  }

  var host = null, current = null, timer = 0;

  function closeToast(why) {
    clearTimeout(timer);
    var was = current;
    current = null;
    if (!was) return;
    was.box.remove();
    watchScreen(false);
    if (was.onEnd) was.onEnd(why);
  }

  // --toast-low: how high a toast at the foot of the screen has to stand to clear the chat box and the keyboard
  // (app-shell.css). Measured when it appears, and again when the keyboard or the window changes under it.
  function liftToast() {
    var h = window.innerHeight, v = window.visualViewport, low = v ? Math.max(0, h - v.offsetTop - v.height) : 0;
    var top = h - low - 90 - current.box.offsetHeight;   // what the toast may reach: its height, its margin, the phone's bar
    document.querySelectorAll("#hudVoice, .tm-composer, .ib-cin").forEach(function (el) {
      var r = el.getBoundingClientRect();
      // The graph page's own box stays in place under every other page.
      var seen = document.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2).filter(function (x) { return !host.contains(x); })[0];
      if (r.bottom > top && seen && el.contains(seen)) low = Math.max(low, h - r.top);
    });
    host.style.setProperty("--toast-low", low + "px");
  }
  // The pages move their chat box in answer to the same event (mobile-chat.js): measured once that is done.
  function screenMoved() { setTimeout(function () { if (current) liftToast(); }, 250); }
  function watchScreen(on) { (window.visualViewport || window)[on ? "addEventListener" : "removeEventListener"]("resize", screenMoved); }

  // One toast at a time, inside a live region that is always in the page. It leaves by itself after TOAST_MS, counted again
  // from the start once neither the pointer nor the keyboard is on it. Options:
  //   undo     a function: an "Undo" button. action: {label, run}, a button with other words.
  //   onEnd    told once why it left: "time", "x", "action" or "replaced" (by another toast).
  function toast(text, opts) {
    var o = opts || {}, act = o.undo ? { label: tw("common.undo"), run: o.undo } : o.action;
    host = document.getElementById("toastHost");   // in index.html: a live region filled as it is made may not be read out
    closeToast("replaced");
    var box = document.createElement("div");
    box.className = "uk-toast";
    var msg = document.createElement("span");
    msg.textContent = text;
    box.appendChild(msg);
    if (act) {
      var back = document.createElement("button");
      back.type = "button";
      back.className = "uk-toast-undo";
      back.textContent = act.label;
      back.addEventListener("click", function () { closeToast("action"); act.run(); });
      box.appendChild(back);
    }
    var x = document.createElement("button");
    x.type = "button";
    x.className = "uk-toast-x";
    x.setAttribute("aria-label", tw("common.close"));
    x.innerHTML = icon("x") || "&times;";
    x.addEventListener("click", function () { closeToast("x"); });
    box.appendChild(x);
    host.appendChild(box);
    current = { box: box, onEnd: o.onEnd };
    liftToast();
    watchScreen(true);
    var held = { pointer: false, keyboard: false };
    var hold = function (what, on) {
      return function () {
        held[what] = on;
        if (!current || current.box !== box) return;
        clearTimeout(timer);
        if (!held.pointer && !held.keyboard) timer = setTimeout(function () { closeToast("time"); }, TOAST_MS);
      };
    };
    // Pointer events, not mouse ones: a tap on a touch screen sends both of them, so it holds only while it lasts.
    box.addEventListener("pointerenter", hold("pointer", true));
    box.addEventListener("pointerleave", hold("pointer", false));
    box.addEventListener("focusin", hold("keyboard", true));
    box.addEventListener("focusout", hold("keyboard", false));
    hold("pointer", false)();
  }
  function toastOpen() { return !!current; }

  var api = { tabs: tabs, segment: segment, chip: chip, empty: empty, error: error, skeleton: skeleton,
    toast: toast, toastOpen: toastOpen, endToast: closeToast, revealTab: revealTab };
  if (typeof window !== "undefined") window.JavisUiKit = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
