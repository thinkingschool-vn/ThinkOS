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

  function tabs(items, active, attr) {
    return '<div class="uk-tabs" role="tablist">' + items.map(function (it) {
      var mark = it.dot ? '<span class="uk-dot" role="img" aria-label="' + esc(tw("nav.unread")) + '"></span>' : "";
      if (it.locked) mark += '<span class="uk-lock" role="img" aria-label="' + esc(tw("common.locked")) + '">' + icon("lock") + "</span>";
      return button("uk-tab", 'role="tab" aria-selected="' + (it.id === active) + '" ' + data(attr, it.id), esc(it.label) + mark);
    }).join("") + "</div>";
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
    var tab = root.querySelector('.uk-tab[aria-selected="true"]');
    if (!tab) return;
    var strip = tab.parentElement, box = strip.getBoundingClientRect(), at = tab.getBoundingClientRect();
    if (at.right > box.right) strip.scrollLeft += at.right - box.right;
    else if (at.left < box.left) strip.scrollLeft -= box.left - at.left;
  }

  var host = null, current = null, timer = 0;

  function closeToast() {
    clearTimeout(timer);
    if (current) current.remove();
    current = null;
  }

  // One toast at a time, inside a live region that stays in the page. It leaves by itself after TOAST_MS.
  function toast(text, opts) {
    var undo = opts && opts.undo;
    if (!host) {
      host = document.createElement("div");
      host.setAttribute("role", "status");
      document.body.appendChild(host);
    }
    closeToast();
    var box = document.createElement("div");
    box.className = "uk-toast";
    var msg = document.createElement("span");
    msg.textContent = text;
    box.appendChild(msg);
    if (undo) {
      var back = document.createElement("button");
      back.type = "button";
      back.className = "uk-toast-undo";
      back.textContent = tw("common.undo");
      back.addEventListener("click", function () { closeToast(); undo(); });
      box.appendChild(back);
    }
    var x = document.createElement("button");
    x.type = "button";
    x.className = "uk-toast-x";
    x.setAttribute("aria-label", tw("common.close"));
    x.innerHTML = icon("x") || "&times;";
    x.addEventListener("click", closeToast);
    box.appendChild(x);
    current = host.appendChild(box);
    timer = setTimeout(closeToast, TOAST_MS);
  }

  var api = { tabs: tabs, segment: segment, chip: chip, empty: empty, error: error, skeleton: skeleton,
    toast: toast, revealTab: revealTab };
  if (typeof window !== "undefined") window.JavisUiKit = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
