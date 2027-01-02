/* go-to.js - "go to page", the box Ctrl K opens. It lists the pages this account may open, finds one by its name, an
   old name or a spoken alias, with or without accents, and goes there. It does not search content. Fetched on first use
   (javis-lazy "goto"); the key and the search buttons are in app-shell.js. The aliases are page-aliases.json, the table
   voice commands use (server/ui_targets.py). Design: docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md,
   section 4. */
(function () {
  "use strict";

  var ALIAS_URL = "/static/page-aliases.json";
  var FLOW = "workspace:workflow";
  var FLOW_WORDS = ["quy trinh", "workflow", "workflows"];   // in the table they name the partners page; here, its tab
  var HIDDEN = ["chatbots", "usage", "pet", "logs", "coding"];   // pages with no tab of their own

  var aliases = {};     // word -> page id, once fetched
  var fetching = null;
  var box = null;       // the open box: {scrim, input, list, none, from, shown, at}

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // Lower case, no accents, single spaces: the same folding as khong_dau in server/ui_targets.py.
  function fold(s) {
    return String(s || "").toLowerCase().replace(/\u0111/g, "d").normalize("NFKD").replace(/\p{M}/gu, "")
      .replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }

  // How well a page fits: the lower the better, -1 for not at all. Its own name comes before its aliases.
  function rank(page, q) {
    var label = fold(page.label), words = (page.aliases || []).map(fold), section = fold(page.section);
    var at = function (s) { return (" " + s).indexOf(" " + q) >= 0; };   // at the start of a word
    var tests = [
      label === q, label.indexOf(q) === 0, at(label), label.indexOf(q) >= 0,
      words.indexOf(q) >= 0, words.some(at), words.some(function (w) { return w.indexOf(q) >= 0; }),
      section.indexOf(q) >= 0,
    ];
    var best = tests.indexOf(true);
    if (best >= 0) return best;
    var all = [label, section].concat(words).join(" ");
    return q.split(" ").every(function (w) { return all.indexOf(w) >= 0; }) ? tests.length : -1;
  }
  function match(query, pages) {
    var q = fold(query);
    if (!q) return pages.slice();
    return pages.map(function (page, i) { return { page: page, rank: rank(page, q), i: i }; })
      .filter(function (x) { return x.rank >= 0; })
      .sort(function (a, b) { return a.rank - b.rank || a.i - b.i; })
      .map(function (x) { return x.page; });
  }

  // The pages this account may open, in menu order, then the Advanced pages and the hidden ones.
  // {id, label, section, aliases}; `table` is page-aliases.json.
  function pages(table) {
    var S = window.JavisShell, M = window.JavisNavMap, sections = S.sections(), out = [], seen = {}, names = {};
    Object.keys(table || {}).forEach(function (word) { (names[table[word]] = names[table[word]] || []).push(word); });
    var own = function (id) {   // the page's own name, which the menu may have replaced
      var key = "page." + id + ".label", s = window.t(key);
      return s === key ? "" : s;
    };
    function add(id, label, section) {
      if (seen[id]) return;
      seen[id] = true;
      var words = id === FLOW ? FLOW_WORDS.slice() : [id, own(id)].concat((names[id] || []).filter(function (w) {
        return id !== "workspace" || FLOW_WORDS.indexOf(w) < 0;
      })).filter(Boolean);
      out.push({ id: id, label: label || own(id) || id, section: section === label ? "" : section, aliases: words });
    }
    sections.forEach(function (s) {
      var name = S.word(s), alone = s.tabs.length === 1;
      s.tabs.forEach(function (tab) { add(tab.id, alone ? name : S.word(tab), name); });
    });
    var under = function (id) {
      var at = M.sectionOf(id, sections);
      return at ? S.word(sections.filter(function (s) { return s.id === at.section; })[0]) : "";
    };
    if (seen.advanced) M.ADVANCED.filter(S.canOpen).forEach(function (id) { add(id, own(id), window.t("nav.tab.advanced")); });
    HIDDEN.filter(S.canOpen).forEach(function (id) { add(id, own(id), under(id)); });
    return out;
  }

  // A failed fetch leaves the names working and is tried again the next time the box opens.
  function loadAliases() {
    if (!fetching) {
      fetching = window.fetch(ALIAS_URL, { cache: "no-cache" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      }).then(function (table) {
        aliases = table;
        if (box) draw();
      }).catch(function (e) {
        fetching = null;
        console.warn("page aliases unavailable", e);
      });
    }
  }

  function select(at) {
    var n = box.shown.length;
    box.at = n ? (at + n) % n : 0;
    var rows = box.list.querySelectorAll(".pal-row");
    for (var i = 0; i < rows.length; i++) {
      rows[i].classList.toggle("on", i === box.at);
      rows[i].setAttribute("aria-selected", String(i === box.at));
      if (i === box.at && rows[i].scrollIntoView) rows[i].scrollIntoView({ block: "nearest" });
    }
    if (n) box.input.setAttribute("aria-activedescendant", "pal-" + box.at);
    else box.input.removeAttribute("aria-activedescendant");
  }
  function draw() {
    box.shown = match(box.input.value, pages(aliases));
    box.list.innerHTML = box.shown.map(function (p, i) {
      return '<button type="button" class="pal-row" role="option" tabindex="-1" id="pal-' + i + '" data-id="' + esc(p.id) +
        '">' + esc(p.label) + (p.section ? "<span>" + esc(p.section) + "</span>" : "") + "</button>";
    }).join("");
    // Always on the page and only its words change, so a screen reader announces them.
    box.none.textContent = box.shown.length ? "" : window.t("goto.none");
    select(0);
  }
  // What the account may open has changed (a member's answer arrived): console.js calls this.
  function refresh() { if (box) draw(); }

  function focusOn(el) { if (el && el.isConnected && el.focus) el.focus({ preventScroll: true }); }
  function shut() {
    var from = box.from;
    window.removeEventListener("keydown", onEsc, true);
    box.scrim.remove();
    box.stepOut();
    box = null;
    return from;
  }
  // Closing without a choice gives the cursor back. A choice does not: the field belongs to the page that was left, and
  // on a phone it would bring the keyboard up.
  function close() { if (box) focusOn(shut()); }
  function go(id) {
    shut();
    window.JavisShell.openTab(id);
  }

  function composing(e) { return e.isComposing || e.keyCode === 229; }
  // The box is the top layer, so it takes Esc before anything else: on window, in capture, ahead of the file editors'
  // own capture listeners. Only while the box is open.
  function onEsc(e) {
    if (e.key !== "Escape") return;
    e.stopImmediatePropagation();   // nothing under the box closes, also when the Esc only cancels typed letters
    if (composing(e)) return;
    e.preventDefault();
    close();
  }
  function onKey(e) {
    if (composing(e)) return;
    var step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step) select(box.at + step);
    else if (e.key === "Enter") {
      if (document.activeElement === box.x) close();
      else if (box.shown[box.at]) go(box.shown[box.at].id);
    } else if (e.key === "Tab") {
      focusOn(document.activeElement === box.input ? box.x : box.input);
    } else return;
    e.preventDefault();
  }

  // A layer that holds the screen: a <dialog>, anything that says it is modal and is in the middle of the screen or in a
  // corner, or anything fixed over all of it (setup, the forced new password, a long paste, a dimmed sheet). Found by what is at the corners and the middle, so a new dialog needs no entry anywhere.
  function blocked() {
    if (document.querySelector("dialog[open]")) return true;
    var w = window.innerWidth, h = window.innerHeight;   // whole numbers: display scaling can round them past the layer
    var holds = function (el) {
      if (el.getAttribute("aria-modal") === "true") return true;
      var r = el.getBoundingClientRect();
      return r.left <= 1 && r.top <= 1 && r.right >= w - 1 && r.bottom >= h - 1 && window.getComputedStyle(el).position === "fixed";
    };
    return [[1, 1], [w - 2, 1], [1, h - 2], [w - 2, h - 2], [w / 2, h / 2]].some(function (point) {
      for (var el = document.elementFromPoint(point[0], point[1]); el && el !== document.body; el = el.parentElement) {
        if (holds(el)) return true;
      }
      return false;
    });
  }

  function open() {
    if (box || blocked()) return;
    var scrim = document.createElement("div"), title = esc(window.t("goto.open")), from = document.activeElement;
    scrim.className = "goto-scrim";
    scrim.innerHTML = '<div class="pal" role="dialog" aria-modal="true" aria-label="' + title + '">' +
      '<div class="pal-q">' + window.ic("search") + '<input type="text" class="pal-in" role="combobox" aria-expanded="true"' +
      ' aria-controls="palList" aria-autocomplete="list" autocomplete="off" spellcheck="false" aria-label="' +
      esc(window.t("goto.input")) + '" placeholder="' + esc(window.t("goto.ph")) + '">' +
      '<button type="button" class="pal-x" aria-label="' + esc(window.t("common.close")) + '">' + window.ic("x") +
      '</button></div><div class="pal-list" id="palList" role="listbox" aria-label="' + title + '"></div>' +
      '<p class="pal-none" role="status"></p></div>';
    document.body.appendChild(scrim);
    box = { scrim: scrim, from: from, shown: [], at: 0, input: scrim.querySelector(".pal-in"),
      x: scrim.querySelector(".pal-x"), list: scrim.querySelector(".pal-list"), none: scrim.querySelector(".pal-none") };
    box.stepOut = window.JavisShell.backCloses(close);
    if (window.JavisStatusLine) window.JavisStatusLine.sync();   // a notice on screen waits
    window.addEventListener("keydown", onEsc, true);
    scrim.addEventListener("keydown", onKey);
    // A press on something that cannot take the cursor (an icon, the list's edge, the note) leaves it where it is.
    scrim.addEventListener("mousedown", function (e) { if (e.target !== box.input) e.preventDefault(); });
    scrim.addEventListener("click", function (e) {
      var row = e.target.closest && e.target.closest(".pal-row");
      if (row) go(row.dataset.id);
      else if (e.target === scrim || (e.target.closest && e.target.closest(".pal-x"))) close();
    });
    box.input.addEventListener("input", draw);
    draw();
    focusOn(box.input);
    loadAliases();
  }
  function toggle() { if (box) close(); else open(); }

  window.JavisGoTo = { open: open, close: close, toggle: toggle, refresh: refresh, match: match, pages: pages };
})();
