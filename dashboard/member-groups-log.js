/* member-groups-log.js - the messages of one open group: what is loaded, what may be missing, how far each answer is. No
   drawing (member-groups.js). Tested through the page: tests/js/test_member_groups_live.js. No em dash.

   Messages come two ways, pages that are asked for and frames of the socket, in any order, and after a lost connection
   some frames never come. So the log keeps `known`: everything up to this id is here. Only a sync that succeeded moves
   it, or a frame while no sync is owed. A sync reads back to it, so a frame that came first never hides a gap. */
(function (root) {
  "use strict";

  var M = root.JavisMemberGroupsModel;
  var FIRST_PAGES = 4, GAP_PAGES = 10;         // the first is short, the others 100 messages (member-groups.js readPage)
  var ROUNDS = 3;                              // a message no page ever shows must not be looked for without end
  var AGAIN_MS = [2000, 5000, 15000, 30000];   // a sync that failed is tried again, less and less often

  // read(before) -> {messages, has_more, read_msg_id}, or null when it failed. changed(how) draws: "open" the first time.
  // here(): is this group still the open one.
  function create(read, changed, here) {
    var log = { msgs: null, more: false, olderUnread: false, failed: false, newFrom: 0, owed: true };
    var early = [], known = 0, unreadAfter = 0, running = null, again = false, fails = 0, timer = 0;
    var tick = 0, live = {};      // message id -> {tick, answers}: the newest frame, until a page read after it came

    function lastId(list) { return list.length ? list[list.length - 1].id : 0; }
    log.last = function () { return lastId(log.msgs || []); };
    // May the newest message be called read: nothing before it is missing that they have not seen.
    log.whole = function () { return !!log.msgs && !log.owed && !log.olderUnread; };

    // The page says how far its answers are. Only a frame that came after the page was asked for knows more.
    function settleAnswers(ids, since) {
      ids.forEach(function (id) {
        if (!live[id]) return;
        if (live[id].tick > since) log.msgs = M.withAnswers(log.msgs, id, live[id].answers);
        else delete live[id];
      });
    }
    function ids(list) { return list.map(function (m) { return m.id; }); }
    // Where the unread ones begin, once everything back to the last one read is here.
    function markNew(more) {
      var oldest = log.msgs[0];
      log.olderUnread = !!(more && oldest && oldest.id > unreadAfter);
      if (log.olderUnread || !unreadAfter) return;
      var first = log.msgs.filter(function (m) { return m.id > unreadAfter && !m.mine; })[0];
      if (first && first.id <= log.newUpTo) log.newFrom = first.id;
    }

    // The oldest question here whose answer is waiting or being written, as far as this page knows.
    function unanswered() {
      var m = (log.msgs || []).filter(function (x) {
        return (x.answers || []).some(function (a) { return a.status === "waiting" || a.status === "running"; });
      })[0];
      return m ? m.id : 0;
    }
    var rounds = 0;
    async function once() {
      var since = tick, first = !log.msgs, page = await read(null);
      if (!here()) return false;
      if (page && first) unreadAfter = page.read_msg_id || 0;
      var got = page && await M.fillGap(log.msgs || [], first ? unreadAfter : known, page, read, first ? FIRST_PAGES : GAP_PAGES, log.more, unanswered());
      if (!here()) return false;
      if (!got) { log.failed = true; changed(""); return false; }
      var top = lastId(page.messages) || known;
      // What came live and is newer than the newest page stays too; what lies between is read in the next round.
      var newer = early.concat(log.msgs || []).filter(function (m) { return m.id > top; });
      log.msgs = M.mergeMessages(got.messages, newer);
      early = [];
      log.more = got.more;
      log.failed = false;
      if (newer.length && ++rounds < ROUNDS) again = true;
      known = again ? top : log.last();
      settleAnswers(ids(got.messages), since);
      newer.forEach(function (m) { settleAnswers([m.id], -1); });
      if (first) { log.newUpTo = top; markNew(got.more); }
      log.owed = again;
      changed(first ? "open" : "");
      return true;
    }

    // They called everything up to `id` read, also what was never loaded.
    log.seen = function (id) { unreadAfter = Math.max(unreadAfter, id); log.olderUnread = false; };
    // Something may be missing from now on. Said at once, before anything is asked.
    log.owe = function () { log.owed = true; };
    log.sync = function () {
      log.owed = again = true;
      clearTimeout(timer);
      if (!running) running = (async function () {
        var ok = true;
        rounds = 0;
        while (again && ok) { again = false; ok = await once(); }
        running = null;
        if (ok) fails = 0;
        else if (here()) timer = setTimeout(log.sync, AGAIN_MS[Math.min(fails++, AGAIN_MS.length - 1)]);
      })();
      return running;
    };
    log.stop = function () { clearTimeout(timer); };

    log.message = function (m) {
      if (!log.msgs) { early.push(m); return; }
      log.msgs = M.mergeMessages(log.msgs, [m]);
      settleAnswers([m.id], -1);
      if (!log.owed) known = Math.max(known, m.id);
    };
    log.answers = function (id, answers) {
      live[id] = { tick: ++tick, answers: answers };
      if (log.msgs) log.msgs = M.withAnswers(log.msgs, id, answers);
    };
    // False when it failed.
    log.older = async function () {
      var since = tick, page = await read(log.msgs[0], log.olderUnread);
      if (!page || !here()) return !!page;
      log.msgs = M.mergeMessages(log.msgs, page.messages);
      log.more = !!page.has_more;
      settleAnswers(ids(page.messages), since);
      if (log.olderUnread) markNew(log.more);
      return true;
    };
    return log;
  }

  root.JavisMemberGroupsLog = { create: create, AGAIN_MS: AGAIN_MS };
})(window);
