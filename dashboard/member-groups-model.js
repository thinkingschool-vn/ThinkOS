/* member-groups-model.js - the rules of the Groups page that need no page: the order of messages, filling a gap, who a
   message calls, the words under a question. Everything here is pure and is tested in node
   (tests/js/test_member_groups.js); member-groups.js draws with it. Needs rail-layout.js. No em dash. */
(function (root) {
  "use strict";

  var ASSISTANTS_MAX = 3;       // one message calls at most this many (server/group_queue.py ASKED_MAX)
  var RUN_S = 300;              // messages of one writer this close together share one name

  var rail = function () { return root ? root.JavisRailLayout : require("./rail-layout.js"); };

  // ---- messages ----
  // Both lists as one, oldest first, each message once. The later copy wins, but a live frame carries no `answers`: then
  // the ones already known stay.
  function mergeMessages(list, page) {
    var byId = {};
    (list || []).concat(page || []).forEach(function (m) { if (m) byId[m.id] = Object.assign({}, byId[m.id], m); });
    return Object.keys(byId).map(function (id) { return byId[id]; }).sort(function (a, b) { return a.id - b.id; });
  }
  function withAnswers(list, messageId, answers) {
    return list.map(function (m) { return m.id === messageId ? Object.assign({}, m, { answers: answers }) : m; });
  }

  // `page` is the newest page. Reads older ones until one reaches back to `known`, the last message `list` has without a
  // hole before it, so nothing is missing in between. `read(before)` gives {messages, has_more}, or null when it failed
  // (then so does this). After `most` pages the newest stand alone, with the older ones to be asked for. `more`: is there
  // anything older than `list`. `waits`: a message of `list` whose answer is not done as far as is known here (0: none);
  // its end may have been missed, so the pages go on to it, as far as `most` lets them.
  async function fillGap(list, known, page, read, most, more, waits) {
    var got = page.messages;
    for (var n = 1; ; n++) {
      var oldest = page.messages[0], reached = !page.has_more || !oldest || oldest.id <= known;
      if (reached && list.length && (n >= most || !page.has_more || !oldest || !waits || oldest.id <= waits)) return { messages: mergeMessages(list, got), more: more };
      if ((reached && !list.length) || n >= most) return { messages: got, more: !!page.has_more };
      page = await read(oldest);
      if (!page) return null;
      got = mergeMessages(got, page.messages);
    }
  }

  function dayOf(ts) { var d = new Date(Number(ts) * 1000); return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate(); }
  function writer(m) { return m.author_kind + ":" + (m.author_ref || m.author_name); }
  // Is `m` drawn under the name that stands over `prev`. An answer always says whom it answers.
  function sameRun(prev, m) {
    return !!prev && prev.author_kind !== "system" && !m.answer_to && !prev.answer_to && writer(prev) === writer(m) &&
      dayOf(prev.ts) === dayOf(m.ts) && m.ts - prev.ts < RUN_S;
  }

  // ---- calling people and assistants ----
  function plain(s) {
    return String(s == null ? "" : s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[\u0111\u0110]/g, "d").toLowerCase();
  }
  // Does one of the words of `name`, or all of it, start with `query`. Without accents.
  function nameHas(name, query) {
    var q = plain(query).trim(), n = plain(name);
    return n.indexOf(q) === 0 || n.split(/\s+/).some(function (w) { return w.indexOf(q) === 0; });
  }
  // What "@query" offers: people, then the assistants this person may use. Somebody whose name somebody else has too
  // gets a `hint` that tells them apart.
  function mentionItems(people, agents, query) {
    var hit = function (x) { return nameHas(x.name, query); };
    var part = function (kind, rows) {
      var names = rows.map(function (x) { return plain(x.name); });
      return rows.filter(hit).map(function (x) {
        var twice = names.indexOf(plain(x.name)) !== names.lastIndexOf(plain(x.name));
        return { kind: kind, id: x.id, name: x.name, hint: twice ? x.id : "" };
      });
    };
    return part("person", (people || []).map(function (p) { return { id: p.user_id, name: p.name }; }))
      .concat(part("agent", (agents || []).filter(function (a) { return a.mine; }).map(function (a) { return { id: a.ref, name: a.name }; })));
  }
  // The "@..." being typed right before the caret: {at, query}, null when there is none.
  function mentionAt(text, caret, picks) {
    var head = String(text).slice(0, caret), at = head.lastIndexOf("@");
    if (at < 0 || (at && !/[\s(,.;:!?]/.test(head[at - 1]))) return null;
    var query = head.slice(at + 1);
    if (query.length > 40 || /^\s|\n/.test(query)) return null;
    return (picks || []).some(function (p) { return p.at === at; }) ? null : { at: at, query: query };
  }

  function endOf(p) { return p.at + p.name.length + 1; }
  // The draft once its words became `text`: what was picked moves along with the words around it, and a name that was
  // touched is a name no more. `caret`: where it stands after the edit, which says what went when the words alone cannot
  // (the first or the second of two equal names).
  function editDraft(draft, text, caret) {
    var was = draft.text, head = 0, tail = 0, least = Math.min(was.length, text.length);
    var upTo = typeof caret === "number" ? Math.min(least, caret) : least;
    var after = typeof caret === "number" ? text.length - caret : least;
    while (head < upTo && was[head] === text[head]) head++;
    while (tail < Math.min(after, least - head) && was[was.length - 1 - tail] === text[text.length - 1 - tail]) tail++;
    var by = text.length - was.length, from = was.length - tail;
    return { text: text, picks: draft.picks.filter(function (p) { return endOf(p) <= head || p.at >= from; })
      .map(function (p) { return p.at >= from && p.at >= head ? Object.assign({}, p, { at: p.at + by }) : p; })
      .filter(function (p) { return text.substr(p.at, p.name.length + 1) === "@" + p.name; }) };
  }
  // The draft with `item` in the place of the "@..." that `typed` (mentionAt) found, and where the caret goes.
  function pickInto(draft, typed, item) {
    var said = "@" + item.name + " ", end = typed.at + 1 + typed.query.length;
    var next = editDraft(draft, draft.text.slice(0, typed.at) + said + draft.text.slice(end).replace(/^ /, ""), typed.at + said.length);
    var pick = { kind: item.kind, id: item.id, name: item.name, at: typed.at };
    return { draft: { text: next.text, picks: next.picks.concat(pick).sort(function (a, b) { return a.at - b.at; }) },
      caret: typed.at + said.length };
  }

  // What is sent: the words, and the ids of those who were picked and whose "@name" is still there. Never looked up by
  // name: two can have the same one. A pick without a place counts as long as the words hold its name often enough.
  function bodyOf(draft) {
    var left = String(draft.text || ""), kept = [];
    (draft.picks || []).map(function (p, i) { return { p: p, i: i }; })
      .sort(function (a, b) { return b.p.name.length - a.p.name.length || a.i - b.i; })
      .forEach(function (x) {
        var said = "@" + x.p.name, at = typeof x.p.at === "number" ? x.p.at : left.indexOf(said);
        if (at < 0 || left.substr(at, said.length) !== said) return;
        left = left.slice(0, at) + new Array(said.length + 1).join("\u0000") + left.slice(at + said.length);
        kept.push(x);
      });
    kept.sort(function (a, b) { return a.i - b.i; });
    var ids = function (kind) {
      return kept.filter(function (x) { return x.p.kind === kind; }).map(function (x) { return x.p.id; })
        .filter(function (id, i, all) { return all.indexOf(id) === i; });
    };
    return { text: String(draft.text || "").trim(), people: ids("person"), agents: ids("agent") };
  }

  // ---- the list ----
  // Groups they are in, the newest talk first, then the archived ones, then those they only run.
  function inOrder(teams) {
    var rank = function (g) { return g.inside ? (g.status === "archived" ? 1 : 0) : 2; };
    return (teams || []).map(function (g, i) { return { g: g, i: i }; }).sort(function (a, b) {
      return rank(a.g) - rank(b.g) || (b.g.last ? b.g.last.ts : 0) - (a.g.last ? a.g.last.ts : 0) || a.i - b.i;
    }).map(function (x) { return x.g; });
  }
  // The first words of an answer as one line, without the marks of its markdown.
  function oneLine(text) {
    return String(text || "").replace(/<!--[\s\S]*?-->/g, " ").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/(\*\*|__|`+|~~)/g, "")
      .replace(/^\s*(#{1,6}|>|[-*+])\s+/gm, "").replace(/\s+/g, " ").trim();
  }

  // ---- words ----
  // One line under a question: who answers whom, and how far it is. "" when there is nothing to say: the answer itself
  // is in the chat. Why one failed comes only to its asker (the server sends `reason` to nobody else).
  function answerLine(a, t) {
    var who = { agent: a.agent_name, asker: a.asker_name };
    if (a.status === "waiting") return t(a.mine ? "mg.waiting_me" : "mg.waiting", who);
    if (a.status === "running") return t(a.mine ? "mg.running_me" : "mg.running", who);
    if (a.status === "failed") return a.mine ? t("mg.failed_me", who) + (a.reason ? " " + a.reason : "") : t("mg.failed", who);
    return a.mine && a.text_only ? t("mg.text_only", who) : "";
  }
  // The messages waiting in every group they are in: the number at Groups in the menu.
  function unreadTotal(teams) { return rail().unreadTotal(teams); }

  var api = { ASSISTANTS_MAX: ASSISTANTS_MAX, mergeMessages: mergeMessages, withAnswers: withAnswers, fillGap: fillGap, dayOf: dayOf,
    sameRun: sameRun, plain: plain, nameHas: nameHas, mentionItems: mentionItems, mentionAt: mentionAt, editDraft: editDraft, pickInto: pickInto,
    bodyOf: bodyOf, inOrder: inOrder, oneLine: oneLine, answerLine: answerLine, unreadTotal: unreadTotal };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisMemberGroupsModel = api;
})(typeof window !== "undefined" ? window : null);
