/* A small document for tests that need real elements: HTML in, queries, events that bubble, focus and the caret. Not a
   test file itself (no `test_` prefix): the CI loop does not run it. Only what the dashboard's pages use; a selector or
   a tag it does not know throws, so a test never passes on a query that was not understood. */
"use strict";
const VOID = new Set(["br", "hr", "img", "input", "path", "circle", "line", "rect"]);
const decode = (s) => s.replace(/&(lt|gt|quot|#39|amp);/g, (m, n) => ({ lt: "<", gt: ">", quot: '"', "#39": "'", amp: "&" }[n]));
const encode = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const camel = (s) => s.replace(/-(\w)/g, (m, c) => c.toUpperCase());
const kebab = (s) => s.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());

module.exports = function makeDocument() {
  const doc = { hidden: false, activeElement: null, on: {} };
  const listen = (o) => Object.assign(o, {
    addEventListener(n, f) { (o.on[n] = o.on[n] || []).includes(f) || o.on[n].push(f); },
    removeEventListener(n, f) { o.on[n] = (o.on[n] || []).filter((x) => x !== f); } });
  const COMPOUND = /^(\*|[a-z][\w-]*)?((?:[.#][\w-]+|\[[\w-]+(?:="[^"]*")?\]|:not\([^)]*\)|:checked|:disabled)*)$/i;
  function simple(el, sel) {
    const m = COMPOUND.exec(sel);
    if (!m) throw new Error("selector not understood: " + sel);
    if (m[1] && m[1] !== "*" && el.tagName !== m[1].toUpperCase()) return false;
    return (m[2].match(/[.#][\w-]+|\[[^\]]*\]|:not\([^)]*\)|:\w+/g) || []).every((p) => {
      if (p[0] === ".") return el.classList.contains(p.slice(1));
      if (p[0] === "#") return el.id === p.slice(1);
      if (p.startsWith(":not(")) return !simple(el, p.slice(5, -1));
      if (p === ":checked") return el.checked;
      if (p === ":disabled") return el.disabled;
      const a = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(p);
      return a[1] in el.attrs && (a[2] === undefined || el.attrs[a[1]] === a[2]);
    });
  }
  const words = (sel) => sel.trim().match(/(?:\[[^\]]*\]|[^\s\[])+/g);
  function matches(el, sel) {
    return sel.split(/,(?![^\[]*\])/).some((one) => {
      const parts = words(one);
      if (!simple(el, parts.pop())) return false;
      let up = el.parentNode;
      while (parts.length) {
        const p = parts.pop();
        if (p === ">") { if (!up || !simple(up, parts.pop())) return false; up = up.parentNode; continue; }
        while (up && !simple(up, p)) up = up.parentNode;
        if (!up) return false;
        up = up.parentNode;
      }
      return true;
    });
  }
  function drop(el) {   // leaving the page takes the focus away
    if (doc.activeElement && el.contains(doc.activeElement)) doc.activeElement = doc.body;
    if (el.parentNode) el.parentNode.childNodes = el.parentNode.childNodes.filter((c) => c !== el);
    el.parentNode = null;
  }
  class El {
    constructor(tag) { this.tagName = tag.toUpperCase(); this.attrs = {}; this.childNodes = []; this.parentNode = null; this.style = {}; this.scrollTop = 0; this.on = {}; listen(this);
      this.dataset = new Proxy({}, { get: (t, k) => this.attrs["data-" + kebab(String(k))], set: (t, k, v) => { this.attrs["data-" + kebab(k)] = String(v); return true; },
        has: (t, k) => "data-" + kebab(String(k)) in this.attrs, ownKeys: () => Object.keys(this.attrs).filter((a) => a.startsWith("data-")).map((a) => camel(a.slice(5))),
        getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }) });
      const list = () => (this.attrs.class || "").split(/\s+/).filter(Boolean);
      this.classList = { contains: (c) => list().includes(c), add: (...c) => { this.attrs.class = [...new Set(list().concat(c))].join(" "); },
        remove: (...c) => { this.attrs.class = list().filter((x) => !c.includes(x)).join(" "); },
        toggle: (c, on) => this.classList[(on === undefined ? !list().includes(c) : on) ? "add" : "remove"](c) };
    }
    get id() { return this.attrs.id || ""; } set id(v) { this.attrs.id = String(v); }
    get className() { return this.attrs.class || ""; } set className(v) { this.attrs.class = v; }
    get children() { return this.childNodes.filter((c) => c instanceof El); }
    get firstElementChild() { return this.children[0] || null; }
    get nextElementSibling() { const all = this.parentNode ? this.parentNode.children : []; return all[all.indexOf(this) + 1] || null; }
    get parentElement() { return this.parentNode; }
    get isConnected() { return this === doc.body || !!(this.parentNode && this.parentNode.isConnected); }
    get disabled() { return "disabled" in this.attrs; } set disabled(v) { if (v) this.attrs.disabled = ""; else delete this.attrs.disabled; }
    get hidden() { return "hidden" in this.attrs; } set hidden(v) { if (v) this.attrs.hidden = ""; else delete this.attrs.hidden; }
    get checked() { return this._checked !== undefined ? this._checked : "checked" in this.attrs; } set checked(v) { this._checked = !!v; }
    get value() { return this._value !== undefined ? this._value : this.tagName === "TEXTAREA" ? this.textContent : this.attrs.value || ""; }
    set value(v) { this._value = String(v); this.selectionStart = this.selectionEnd = this._value.length; }
    setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; }
    setAttribute(k, v) { this.attrs[k] = String(v); } getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } removeAttribute(k) { delete this.attrs[k]; }
    hasAttribute(k) { return k in this.attrs; }
    get textContent() { return this.childNodes.map((c) => (c instanceof El ? c.textContent : c.text)).join(""); }
    set textContent(v) { this.innerHTML = encode(v); }
    get innerHTML() { return this.childNodes.map((c) => (c instanceof El ? c.outerHTML : encode(c.text))).join(""); }
    get outerHTML() {
      const a = Object.keys(this.attrs).map((k) => " " + k + '="' + encode(this.attrs[k]) + '"').join(""), t = this.tagName.toLowerCase();
      return "<" + t + a + ">" + (VOID.has(t) ? "" : this.innerHTML + "</" + t + ">");
    }
    set innerHTML(html) {
      this.children.forEach(drop);
      this.childNodes = [];
      let at = this;
      const re = /<\/([\w-]+)\s*>|<([\w-]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/gy;
      let m;
      re.lastIndex = 0;
      while (re.lastIndex < html.length) {
        const from = re.lastIndex;
        m = re.exec(html);
        if (!m) throw new Error("html not understood at: " + html.slice(from, from + 80));
        if (m[5] !== undefined) { at.childNodes.push({ text: decode(m[5]) }); continue; }
        if (m[1]) {
          if (at === this || at.tagName !== m[1].toUpperCase()) throw new Error("</" + m[1] + "> closes " + at.tagName + ": " + html.slice(Math.max(0, from - 80), from + 20));
          at = at.parentNode; continue;
        }
        const el = new El(m[2]);
        (m[3].match(/[\w:-]+(?:="[^"]*")?/g) || []).forEach((a) => { const i = a.indexOf("="); el.attrs[i < 0 ? a : a.slice(0, i)] = i < 0 ? "" : decode(a.slice(i + 2, -1)); });
        el.parentNode = at; at.childNodes.push(el);
        if (!VOID.has(m[2]) && !m[4]) at = el;
      }
      if (at !== this) throw new Error("left open: " + at.tagName);
    }
    appendChild(c) { return this.insertBefore(c, null); }
    removeChild(c) { if (c.parentNode !== this) throw new Error("removeChild: not a child"); drop(c); return c; }
    insertBefore(c, next) {
      drop(c);
      const i = next ? this.childNodes.indexOf(next) : this.childNodes.length;
      if (i < 0) throw new Error("insertBefore: not a child");
      this.childNodes.splice(i, 0, c); c.parentNode = this;
      return c;
    }
    replaceWith(c) { this.parentNode.insertBefore(c, this); drop(this); }
    remove() { drop(this); }
    contains(c) { for (; c; c = c.parentNode) if (c === this) return true; return false; }
    matches(sel) { return matches(this, sel); }
    closest(sel) { for (let e = this; e; e = e.parentNode) if (matches(e, sel)) return e; return null; }
    querySelectorAll(sel) { const out = []; (function walk(e) { e.children.forEach((c) => { if (matches(c, sel)) out.push(c); walk(c); }); })(this); return out; }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    getClientRects() { return this.isConnected ? [1] : []; }
    getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
    get offsetHeight() { return 0; } get offsetTop() { return 0; } get scrollHeight() { return 0; } get clientHeight() { return 0; }
    scrollIntoView() {}
    focus() {
      if (!this.isConnected || this.disabled) return;
      if (!/^(INPUT|TEXTAREA|BUTTON|SELECT|A)$/.test(this.tagName) && !("tabindex" in this.attrs)) return;
      const was = doc.activeElement;
      if (was === this) return;
      doc.activeElement = this;
      if (was && was !== doc.body && was.isConnected) was.fire("focusout", { relatedTarget: this });
      this.fire("focusin", { relatedTarget: was });
    }
    blur() { if (doc.activeElement === this) doc.activeElement = doc.body; }
    // What a person does. `fire` goes from the element up to the document, as the browser hands an event on.
    fire(type, more) {
      const e = Object.assign({ type, target: this, prevented: false, stopped: false, preventDefault() { e.prevented = true; }, stopPropagation() { e.stopped = true; } }, more);
      for (let n = this; n && !e.stopped; n = n.parentNode) (n.on[type] || []).slice().forEach((f) => f(e));
      if (!e.stopped) (doc.on[type] || []).slice().forEach((f) => f(e));
      return e;
    }
    click() { if (this.disabled) return; if (this.tagName === "BUTTON") this.focus(); this.fire("click"); if (this.attrs.type === "submit") { const f = this.closest("form"); if (f) f.fire("submit"); } }
    type(text) { this.focus(); this.value = text; this.fire("input"); }
  }
  listen(doc);
  doc.body = new El("body"); doc.documentElement = doc.body; doc.activeElement = doc.body;
  doc.createElement = (t) => new El(t);
  doc.querySelector = (s) => doc.body.querySelector(s); doc.querySelectorAll = (s) => doc.body.querySelectorAll(s);
  doc.getElementById = (id) => doc.body.querySelectorAll("*").filter((e) => e.id === id)[0] || null;
  return doc;
};
