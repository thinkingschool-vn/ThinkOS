/* member-groups-write.js - the writing box of an open group: the words not sent yet, the list under "@", sending
   (member-groups.js draws the rest). Which words call whom is member-groups-model.js. Tested through the page:
   tests/js/test_member_groups.js, test_member_groups_live.js. No em dash. */
(function (root) {
  "use strict";

  var M = root.JavisMemberGroupsModel;

  function newId() {
    var c = root.crypto;
    if (c && c.randomUUID) return c.randomUUID();        // only where the page is served safely
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
  }

  // page: {t, ic, esc, me, button, patch, at(selector), chat(), call(url, body), url(id, tail), keepEnd(fn), gone(chat),
  // sent(chat)}. What is written outlives the page on screen; `forget` drops it (a group that is closed to them, another
  // account).
  function create(page) {
    var drafts = {}, sending = {};      // by group: words not sent yet; is a message on its way
    var t = page.t, esc = page.esc, at = page.at;
    var box = function () { return at(".gchat-in"); };

    function draftOf(id) { return drafts[id] || { text: "", picks: [], key: "", cmid: "" }; }
    function setDraft(id, next) { drafts[id] = Object.assign({}, draftOf(id), next); }

    function draw() {
      var chat = page.chat(), foot = at(".gchat-foot");
      if (!foot) return;
      if (chat.row.status === "archived") {
        foot.innerHTML = '<p class="gchat-shut">' + page.ic("archive") + "<span>" + esc(t("mg.archived")) + "</span></p>";
        return;
      }
      if (!box()) make(foot);
      var el = box(), hint = t(chat.agents.some(function (a) { return a.mine; }) ? "mg.write" : "mg.write_people"), busy = !!sending[chat.id];
      if (el.value !== draftOf(chat.id).text) el.value = draftOf(chat.id).text;
      at(".gchat-pop").setAttribute("aria-label", t("mg.call"));
      el.setAttribute("placeholder", hint);
      el.setAttribute("aria-label", hint);
      el.readOnly = busy;
      at(".gchat-send").disabled = busy;
      grow();
      drawNote();
    }
    function make(foot) {
      foot.innerHTML = '<div class="gchat-note" role="status"></div><div class="gchat-pop" id="gchatPop" role="listbox" hidden></div>' +
        '<div class="gchat-box"><textarea class="gchat-in" rows="1" aria-autocomplete="list" aria-haspopup="listbox"></textarea>' +
        page.button("gchat-ic", "data-at", "at-sign", t("mg.call")) + page.button("gchat-ic gchat-send", "data-send", "send", t("mg.send")) + "</div>";
      var el = box();
      el.addEventListener("input", onInput);
      el.addEventListener("keydown", onKey);
      el.addEventListener("click", typing);
      el.addEventListener("blur", closePop);
      // A press on the list leaves the focus in the box, however long it lasts.
      at(".gchat-pop").addEventListener("mousedown", function (e) { e.preventDefault(); });
    }
    function grow() {
      var el = box();
      page.keepEnd(function () { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 180) + "px"; });
    }

    // One line over the box: what went wrong, else that something new is below, else who will answer.
    function drawNote() {
      var chat = page.chat(), el = at(".gchat-note");
      if (!el) return;
      var n = chat.note, d = draftOf(chat.id), body = M.bodyOf(d);
      var names = d.picks.filter(function (p) { return p.kind === "agent" && body.agents.indexOf(p.id) >= 0; }).map(function (p) { return p.name; });
      if (!n && body.agents.length > M.ASSISTANTS_MAX) n = { text: t("mg.too_many", { n: M.ASSISTANTS_MAX }), bad: true };
      var html = n ? '<div class="' + (n.bad ? "bad" : "") + '"><span>' + esc(n.text) + "</span>" +
          (n.again ? '<button type="button" class="gchat-do" data-send>' + esc(t("mg.send_again")) + "</button>" : "") + "</div>"
        : chat.below ? '<div><button type="button" class="uk-btn" data-down>' + page.ic("arrow-down") + esc(t("mg.new_below")) + "</button></div>"
        : names.length ? "<div><span>" + esc(t("mg.will_answer", { names: names.join(", ") })) + "</span></div>" : "";
      page.keepEnd(function () { page.patch(el, html ? [{ key: "n", html: html }] : []); });
    }
    function note(chat, text, bad, again) {
      chat.note = text ? { text: text, bad: bad, again: again } : null;
      if (page.chat() === chat) drawNote();
    }

    function onInput() {
      var chat = page.chat(), el = box();
      setDraft(chat.id, M.editDraft(draftOf(chat.id), el.value, el.selectionStart));
      chat.note = null;
      grow();
      drawNote();
      typing();
    }

    // ---- the list under "@": open while what stands before the caret could be a name ----
    function typing() {
      var chat = page.chat(), el = box();
      var typed = el.selectionStart === el.selectionEnd ? M.mentionAt(el.value, el.selectionStart, draftOf(chat.id).picks) : null;
      var people = chat.people.filter(function (p) { return p.user_id !== page.me(); });
      var items = typed ? M.mentionItems(people, chat.agents, typed.query) : [];
      if (!items.length) return closePop();
      chat.pop = { typed: typed, items: items, on: 0 };
      drawPop();
    }
    function closePop() {
      var chat = page.chat();
      if (chat && chat.pop) { chat.pop = null; drawPop(); }
    }
    function drawPop() {
      var pop = page.chat().pop, el = at(".gchat-pop"), input = box();
      if (!el) return;
      el.hidden = !pop;
      if (!pop) {
        el.innerHTML = "";
        input.removeAttribute("aria-activedescendant");
        input.removeAttribute("aria-controls");
        return;
      }
      el.innerHTML = ["person", "agent"].map(function (kind) {
        var rows = pop.items.map(function (x, i) {
          return x.kind !== kind ? "" : '<div class="gchat-opt" role="option" id="gchatOpt' + i + '" data-pick="' + i + '" aria-selected="' + (i === pop.on) + '">' +
            '<span class="gchat-face" aria-hidden="true">' + (kind === "agent" ? page.ic("bot") : esc((Array.from(x.name)[0] || "").toUpperCase())) + "</span><span>" + esc(x.name) +
            (x.hint ? "<small>" + esc(x.hint) + "</small>" : "") + "</span></div>";
        }).join("");
        return rows ? '<div role="group" aria-labelledby="gchatCap_' + kind + '"><div class="gchat-cap" id="gchatCap_' + kind + '">' +
          esc(t(kind === "agent" ? "mg.assistants" : "mg.people")) + "</div>" + rows + "</div>" : "";
      }).join("");
      input.setAttribute("aria-controls", "gchatPop");
      input.setAttribute("aria-activedescendant", "gchatOpt" + pop.on);
      var on = el.querySelector('[aria-selected="true"]');
      if (on) on.scrollIntoView({ block: "nearest" });
    }
    function pick(i) {
      var chat = page.chat(), pop = chat.pop, el = box();
      if (!pop || !pop.items[i]) return;
      var done = M.pickInto(draftOf(chat.id), pop.typed, pop.items[i]);
      setDraft(chat.id, done.draft);
      el.value = done.draft.text;
      el.focus({ preventScroll: true });
      el.setSelectionRange(done.caret, done.caret);
      chat.note = null;
      closePop();
      grow();
      drawNote();
    }
    function onKey(e) {
      var pop = page.chat().pop;
      if (e.isComposing) return;
      if (pop && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        pop.on = (pop.on + (e.key === "ArrowDown" ? 1 : pop.items.length - 1)) % pop.items.length;
        drawPop();
      } else if (pop && (e.key === "Enter" || e.key === "Tab")) pick(pop.on);
      else if (pop && e.key === "Escape") { e.stopPropagation(); closePop(); }
      else if (e.key === "Enter" && !e.shiftKey && !(root.matchMedia && root.matchMedia("(pointer: coarse)").matches)) send();
      else return;
      e.preventDefault();
    }
    function typeAt() {
      var el = box(), from = el.selectionStart, head = el.value.slice(0, from);
      var said = head && !/\s$/.test(head) ? " @" : "@";
      el.focus({ preventScroll: true });
      el.value = head + said + el.value.slice(el.selectionEnd);
      el.setSelectionRange(from + said.length, from + said.length);
      onInput();
    }

    // The same words sent again carry the same id, so the server keeps one message, one answer and one cost. Other
    // words are another message. The group may be closed, or opened anew, before the answer is in.
    async function send() {
      var chat = page.chat(), id = chat.id, body = M.bodyOf(draftOf(id)), key = JSON.stringify(body);
      if (!body.text || sending[id]) return;
      if (body.agents.length > M.ASSISTANTS_MAX) return note(chat, t("mg.too_many", { n: M.ASSISTANTS_MAX }), true);
      if (draftOf(id).key !== key) setDraft(id, { key: key, cmid: newId() });
      var was = draftOf(id);
      sending[id] = true;
      chat.note = null;
      closePop();
      box().focus({ preventScroll: true });       // the button that was pressed is switched off now
      draw();
      var r = await page.call(page.url(id, "/messages"), Object.assign({ client_msg_id: was.cmid }, body));
      delete sending[id];
      var now = draftOf(id);
      if (r.ok && now.cmid === was.cmid && now.text === was.text) delete drafts[id];
      chat = page.chat();
      if (!chat || chat.id !== id) return;
      if (r.status === 404) return page.gone(chat);
      if (r.ok) note(chat, (r.data.notes || []).join(" "));
      else note(chat, r.status === 429 ? t("mg.full") : (r.status && r.status < 500 && r.data.error) || t("mg.err_send"), true, true);
      draw();
      if (r.ok) await page.sent(chat);
    }

    return { draw: draw, drawNote: drawNote, note: note, pick: pick, typing: typing, typeAt: typeAt, send: send,
      forget: function (id) { if (id) delete drafts[id]; else drafts = {}; } };
  }

  root.JavisMemberGroupsWrite = { create: create };
})(window);
