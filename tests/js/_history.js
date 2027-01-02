/* A browser's history for tests. Not a test file itself (no `test_` prefix): the CI loop does not run it.

   back() and go() land later, and the page hears popstate then. As in Chrome, a second go() before the first has landed
   takes its place, so code that needs two steps has to ask for them at once. `fire(state)` tells the page. */
module.exports = function fakeHistory(fire) {
  const entries = [null], pending = [];
  let at = 0, left = false, traversal = null;
  const history = {
    get state() { return entries[at]; },
    pushState(state) { entries.splice(at + 1); entries.push(state); at++; },
    go(n) {
      const mine = traversal = {};
      pending.push(() => {
        if (traversal !== mine) return;
        traversal = null;
        if (at + n < 0) { left = true; return; }
        at += n;
        fire(entries[at]);
      });
    },
    back() { history.go(-1); },
  };
  const settle = () => { while (pending.length) pending.shift()(); };
  return { history, settle,
    setTimeout: (f, ms) => (ms ? setTimeout(f, ms) : pending.push(f)),   // a timer of 0 runs before the next landing is over
    depth: () => at, left: () => left,
    back() { history.back(); settle(); } };
};
