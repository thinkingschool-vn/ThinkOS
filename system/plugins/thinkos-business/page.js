/* page.js - what the Staff page works out without touching the page: money, links, states, where a right comes from, and
   the rights form as data. Pure, tested in node (tests/js/test_business_page.js).

   The page's files share window.ThinkStaff. This one comes after page-words.js and before the files that draw. */
(function (root) {
  "use strict";

  var WORDS = root ? root.ThinkStaffWords : require("./page-words.js");
  var UNLIMITED = "unlimited", MAX_LIMIT = 10000, ID_MAX = 40;
  var STATES = ["active", "invited", "expired", "reset", "capped", "locked", "leaving", "none"];
  var TABS = ["people", "teams", "activity", "settings"];
  var LOOSE = "-";            // in the address, where the id of a team stands: people in no team. Activity tab only.
  var BRAIN_LEVELS = ["view", "edit"], CONNECTION_LEVELS = ["readonly", "safe", "full"], BACKGROUND_LEVELS = ["reminder", "loop"];
  var PROVIDERS = {
    "anthropic-cli": "Claude Code", "openai-oauth": "ChatGPT", "grok-cli": "Grok Build", "antigravity-cli": "Antigravity",
    openrouter: "OpenRouter", openai: "OpenAI API", "anthropic-api": "Anthropic API", gemini: "Google Gemini", groq: "Groq",
    deepseek: "DeepSeek", ollama: "Ollama Cloud", "ollama-local": "Ollama", "openai-compat": "OpenAI Compatible",
    "anthropic-compat": "Anthropic Compatible", muse: "Muse",
  };
  var CHANNELS = { telegram: "Telegram", zalo: "Zalo" };

  function has(obj, key) { return Object.prototype.hasOwnProperty.call(obj || {}, key); }

  // One word or sentence. `vars` fill its {holes}, each once: a name with braces in it stays as it was typed.
  function word(key, vars, lang) {
    var table = String(lang || "vi").slice(0, 2) === "vi" ? WORDS.vi : WORDS.en;
    return String(has(table, key) ? table[key] : "").replace(/\{(\w+)\}/g, function (hole, name) {
      return has(vars, name) ? String(vars[name]) : hole;
    });
  }

  // ---- money ----

  function number(value, lang, decimals) {
    return Number(value).toLocaleString(lang, { minimumFractionDigits: decimals, maximumFractionDigits: 2 });
  }
  function isOpen(limit) { return limit === null || limit === undefined || limit === UNLIMITED; }
  // Rounded down: 0.999 of 1 USD is not used up yet.
  function spent(value, lang) {
    var v = Number(value) || 0;
    return v > 0 && v < 0.01 ? "< " + number(0.01, lang, 2) : number(Math.floor(v * 100 + 1e-6) / 100, lang, 2);
  }
  function money(value, limit, lang) {
    return isOpen(limit) ? word("money_open", { spent: spent(value, lang) }, lang)
      : spent(value, lang) + " / " + number(limit, lang, 0) + " USD";
  }
  function limitText(limit, lang) {
    return isOpen(limit) ? word("limit_open", null, lang) : word("limit_day", { usd: number(limit, lang, 0) }, lang);
  }
  // A typed limit, or null. A dot or a comma before the decimals; "1.000" could be one or a thousand, so it is refused.
  function parseLimit(text) {
    var typed = String(text).trim();
    if (!/^\d{1,5}([.,]\d{1,2})?$/.test(typed)) return null;
    var value = Number(typed.replace(",", "."));
    return value <= MAX_LIMIT ? value : null;
  }

  // A limit as it is typed: no thousands, and a comma before the decimals in Vietnamese.
  function limitInput(limit, lang) { return typeof limit !== "number" ? "" : String(limit).replace(".", lang === "vi" ? "," : "."); }

  // ---- links and names ----

  function inviteUrl(origin, urlPath) {
    return /^\/[^/\\]/.test(String(urlPath || "")) ? String(origin).replace(/\/+$/, "") + urlPath : "";
  }
  // An address that works on this computer only. One that cannot be read counts as such.
  function isLocalOrigin(origin) {
    var host;
    try { host = new URL(origin).hostname.toLowerCase(); } catch (e) { return true; }
    return host === "localhost" || /\.localhost$/.test(host) || host === "[::1]" || host === "0.0.0.0" || /^127(\.\d{1,3}){3}$/.test(host);
  }
  function suggestId(name) {
    return String(name || "").replace(/[đĐ]/g, "d").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, ID_MAX).replace(/-+$/, "");
  }
  function idProblem(id, people) {
    if (!id) return "id_empty";
    if (!/^[a-z0-9][a-z0-9_-]{0,39}$/.test(id)) return "id_bad";
    return id === "owner" || (people || []).some(function (p) { return p.id === id; }) ? "id_taken" : "";
  }

  // ---- the address of the page ----

  function routeOf(hash) {
    var m = /^#([a-z]+)(?:\/([a-z0-9][a-z0-9_-]{0,63}|-))?$/.exec(String(hash || ""));
    return m && TABS.indexOf(m[1]) >= 0 && (m[2] !== LOOSE || m[1] === "activity") ? { tab: m[1], id: m[2] || "" } : { tab: "people", id: "" };
  }
  function hashOf(route) { return "#" + route.tab + (route.id ? "/" + route.id : ""); }

  // ---- people ----

  function stateOf(person) {
    var waiting = !!person.invite && person.invite.expires > Date.now() / 1000;
    if (person.leaving) return "leaving";
    if (person.status !== "active") return "locked";
    if (person.record === false) return "none";
    if (!person.joined) return waiting ? "invited" : "expired";
    if (waiting) return "reset";
    return !isOpen(person.limit) && person.spent_today >= person.limit ? "capped" : "active";
  }
  // Why a manager has fewer buttons for this person: the key of a sentence, "" when nothing is missing.
  function whyNot(person) {
    var can = person.can;
    if (person.leaving) return "why_leaving";
    if (!can.lock && !can.unlock) {
      if (person.role !== "member") return "why_manager";
      return person.elsewhere ? "why_elsewhere" : "why_locked";
    }
    if (can.unlock || can.invite_again) return "";
    return person.joined ? "why_joined" : "why_link";
  }

  // ---- rights, and where each comes from ----

  function accountKey(a) { return a.provider + "|" + a.account + "|" + a.added_at; }
  function accountOf(key) {
    var parts = key.split("|");
    return { provider: parts[0], account: parts.slice(1, -1).join("|"), added_at: Number(parts[parts.length - 1]) };
  }
  function providerName(id) { return has(PROVIDERS, id) ? PROVIDERS[id] : id; }

  // The rights of some places ({source: shown grants}) in the shape of a person's `sources`.
  function sourcesOf(places) {
    var out = { brains: {}, connections: {}, ai_accounts: [], models: {}, background: {}, channels: {} };
    var accounts = {};
    function put(table, key, source, value) { (table[key] = table[key] || {})[source] = value; }
    Object.keys(places).forEach(function (source) {
      var g = places[source], cards = {};
      Object.keys(g.brains).forEach(function (id) { put(out.brains, id, source, g.brains[id].level); });
      Object.keys(g.connections).forEach(function (id) { put(out.connections, id, source, g.connections[id].level); });
      g.ai_accounts.forEach(function (a) {
        var key = accountKey(a);
        if (!accounts[key]) out.ai_accounts.push(accounts[key] = { provider: a.provider, account: a.account, added_at: a.added_at, from: [] });
        accounts[key].from.push(source);
        cards[a.provider] = true;
      });
      Object.keys(cards).forEach(function (card) { put(out.models, card, source, has(g.models, card) ? g.models[card] : null); });
      if (g.background) out.background[source] = g.background;
      g.channels.forEach(function (c) { (out.channels[c] = out.channels[c] || []).push(source); });
    });
    return out;
  }

  // The name of every brain, connection and account something on the page speaks of.
  function labels(person, ctx) {
    var seen = { brains: {}, connections: {}, ai: {} };
    function shown(g) {
      if (!g) return;
      Object.keys(g.brains).forEach(function (id) { seen.brains[id] = g.brains[id]; });
      Object.keys(g.connections).forEach(function (id) { seen.connections[id] = g.connections[id]; });
      g.ai_accounts.forEach(function (a) { seen.ai[accountKey(a)] = a; });
    }
    if (ctx.company_brain) seen.brains[ctx.company_brain.name] = ctx.company_brain;
    Object.keys(ctx.teams || {}).forEach(function (id) { shown(ctx.teams[id].grants); });
    shown(person.grants);
    return seen;
  }

  function rowsOf(sources, seen, ctx) {
    var lang = ctx.lang, rows = [];
    function place(source) {
      if (source === "person" || source === "company" || source === "default") return word("from_" + source, null, lang);
      return ctx.teams && ctx.teams[source] ? ctx.teams[source].name : source;
    }
    function add(kind, id, about, level, from) {
      rows.push({ kind: kind, id: id, label: about.label || id, level: level, from: from, missing: !!about.missing });
    }
    // The highest level counts. Each place is named, with its own level when that is lower.
    function levelled(kind, id, about, by, levels) {
      var places = Object.keys(by).sort(function (a, b) { return levels.indexOf(by[b]) - levels.indexOf(by[a]); });
      var best = by[places[0]];
      add(kind, id, about, word(kind + "_" + best, null, lang), places.map(function (s) {
        return place(s) + (by[s] === best ? "" : " (" + word(kind + "_" + by[s], null, lang) + ")");
      }).join(", "));
    }
    Object.keys(sources.brains || {}).forEach(function (id) {
      levelled("brain", id, seen.brains[id] || {}, sources.brains[id], BRAIN_LEVELS);
    });
    Object.keys(sources.connections || {}).forEach(function (id) {
      levelled("connection", id, seen.connections[id] || {}, sources.connections[id], CONNECTION_LEVELS);
    });
    (sources.ai_accounts || []).forEach(function (a) {
      var key = accountKey(a), about = seen.ai[key] || {};
      add("ai", key, { label: about.label || providerName(a.provider), missing: about.missing },
        providerName(a.provider) + ": " + modelsText((sources.models || {})[a.provider], lang), a.from.map(place).join(", "));
    });
    if (Object.keys(sources.background || {}).length) {
      levelled("background", "background", { label: word("grp_background", null, lang) }, sources.background, BACKGROUND_LEVELS);
    }
    Object.keys(sources.channels || {}).forEach(function (c) {
      add("channel", c, { label: CHANNELS[c] || c }, word("channel_on", null, lang), sources.channels[c].map(place).join(", "));
    });
    return rows;
  }
  function modelsText(by, lang) {
    var names = [], places = Object.keys(by || {});
    var every = !places.length || places.some(function (s) { return by[s] === null; });
    if (every) return word("models_every", null, lang);
    places.forEach(function (s) { by[s].forEach(function (n) { if (names.indexOf(n) < 0) names.push(n); }); });
    return names.sort().join(", ");
  }

  // `ctx`: api/state and api/options in one, and `lang`. A manager gets no sources: what they see comes from their teams.
  function grantRows(person, ctx) {
    var places = {};
    if (!person.sources) person.teams.forEach(function (t) { if (ctx.teams[t]) places[t] = ctx.teams[t].grants; });
    return rowsOf(person.sources || sourcesOf(places), labels(person, ctx), ctx);
  }
  function teamRows(teamId, ctx) {
    var place = {};
    place[teamId] = ctx.teams[teamId].grants;
    return rowsOf(sourcesOf(place), labels({}, ctx), ctx);
  }
  // What a person has from their teams whatever their own rights say, by the keys of a draft: "Kinh doanh: Ghi nháp".
  // `limit`: what counts for them without a limit of their own.
  function givenByTeams(person, ctx) {
    var lang = ctx.lang, out = {}, places = {}, best = null;
    person.teams.forEach(function (id) {
      var team = ctx.teams[id], usd = team ? team.spend_usd : null;
      if (!team) return;
      places[id] = team.grants;
      if (usd !== null && (!best || rank(usd) > rank(best.usd))) best = { usd: usd, name: team.name };
    });
    var all = sourcesOf(places);
    function rank(usd) { return isOpen(usd) ? Infinity : usd; }
    function say(key, by, level) {
      out[key] = Object.keys(by).map(function (id) { return ctx.teams[id].name + ": " + level(by[id], id); }).join("; ");
    }
    function named(kind) { return function (level) { return word(kind + "_" + level, null, lang); }; }
    function asTable(list) { var by = {}; list.forEach(function (id) { by[id] = true; }); return by; }
    Object.keys(all.brains).forEach(function (id) { say("brain:" + id, all.brains[id], named("brain")); });
    Object.keys(all.connections).forEach(function (id) { say("conn:" + id, all.connections[id], named("connection")); });
    all.ai_accounts.forEach(function (a) {
      say("ai:" + accountKey(a), asTable(a.from), function (_on, id) {
        return modelsText({ one: all.models[a.provider][id] }, lang);
      });
    });
    if (Object.keys(all.background).length) say("background", all.background, named("background"));
    Object.keys(all.channels).forEach(function (c) {
      say("channel:" + c, asTable(all.channels[c]), function () { return word("channel_on", null, lang); });
    });
    out.limit = (best ? best.name : word("from_default", null, lang)) + ": " + limitText(best ? best.usd : ctx.default_spend_usd, lang);
    return out;
  }
  function limitFrom(person, ctx) {
    var source = person.sources && person.sources.spend_usd;
    if (!source) return "";
    if (source === "person" || source === "default") return word("from_" + source, null, ctx.lang);
    return ctx.teams[source] ? ctx.teams[source].name : source;
  }

  // ---- the rights form: one flat table, so two versions of it can be compared field by field ----

  function draftOf(shown, spend) {
    var draft = { background: shown.background || "", limit: spend === undefined ? null : spend };
    Object.keys(shown.brains).forEach(function (id) { draft["brain:" + id] = shown.brains[id].level; });
    Object.keys(shown.connections).forEach(function (id) { draft["conn:" + id] = shown.connections[id].level; });
    shown.ai_accounts.forEach(function (a) { draft["ai:" + accountKey(a)] = true; });
    Object.keys(shown.models).forEach(function (card) { draft["models:" + card] = shown.models[card].slice(); });
    shown.channels.forEach(function (c) { draft["channel:" + c] = true; });
    return draft;
  }
  function each(draft, kind, fn) {
    Object.keys(draft).forEach(function (key) {
      if (key.indexOf(kind + ":") === 0) fn(key.slice(kind.length + 1), draft[key]);
    });
  }
  // The `grants` and `spend_usd` of a request.
  function bodyOf(draft) {
    var g = { brains: {}, connections: {}, ai_accounts: [], models: {}, background: draft.background, channels: [] }, cards = {};
    each(draft, "brain", function (id, level) { g.brains[id] = level; });
    each(draft, "conn", function (id, level) { g.connections[id] = level; });
    each(draft, "ai", function (key) { var a = accountOf(key); cards[a.provider] = true; g.ai_accounts.push(a); });
    each(draft, "models", function (card, names) { if (cards[card]) g.models[card] = names; });
    each(draft, "channel", function (c) { g.channels.push(c); });
    return { grants: g, spend_usd: draft.limit };
  }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  function differs(a, b) {
    return Object.keys(a).concat(Object.keys(b)).some(function (key) { return !same(a[key], b[key]); });
  }
  // Can this still be given? Ids of brains, connections and accounts go away; the rest stays.
  function exists(key, options) {
    var at = key.indexOf(":"), kind = key.slice(0, at), id = key.slice(at + 1);
    if (kind === "brain") return options.brains.some(function (b) { return b.name === id; });
    if (kind === "conn") return options.connections.some(function (c) { return c.id === id; });
    if (kind === "ai") return options.ai_accounts.some(function (a) { return accountKey(a) === id; });
    return true;
  }
  // `base` is what the form was opened with, `mine` what is typed, `now` what the server has by this time.
  function mergeDraft(base, mine, now, options) {
    var out = Object.assign({}, now);
    Object.keys(Object.assign({}, base, mine)).forEach(function (key) {
      if (same(base[key], mine[key])) return;
      if (!has(mine, key)) delete out[key];
      else if (has(now, key) || exists(key, options)) out[key] = mine[key];
    });
    return out;
  }
  // The same for a list of ticks: what is there now, without what was unticked here, with what was ticked here. `may(id)`:
  // can it still be ticked.
  function mergeList(base, mine, now, may) {
    return now.filter(function (x) { return base.indexOf(x) < 0 || mine.indexOf(x) >= 0; })
      .concat(mine.filter(function (x) { return base.indexOf(x) < 0 && now.indexOf(x) < 0 && may(x); }));
  }
  function sameList(a, b) { return a.slice().sort().join() === b.slice().sort().join(); }
  // Personal plans this form shares that the place did not have: each needs a yes of its own.
  function newPlans(base, draft, options) {
    return options.ai_accounts.filter(function (a) {
      var key = "ai:" + accountKey(a);
      return a.kind === "plan" && has(draft, key) && !has(base, key);
    }).map(accountKey);
  }

  // Has this model no price, by the server's own check? People with a limit are refused on it.
  function isUnpriced(options, card, model) {
    var names = has(options.unpriced, card) ? options.unpriced[card] : [];
    return names.indexOf(model) >= 0;
  }

  // May the page load again on its own now? A manager invites and people spend while the owner looks. Not while a dialog is
  // open, something is typed or an action runs: drawing anew would take it away. The settings are a form.
  function looksAgain(now) {
    return !!now.state && !now.hidden && !now.dialog && !now.typing && !now.busy && now.tab !== "settings";
  }

  // The dashboard around this page keeps its own list of brains: a brain made here is asked for again there.
  function reloadBrains(view) {
    try { view.parent.JavisBrains.reload(); } catch (e) { /* the page stands on its own: nobody to tell */ }
  }

  var api = {
    STATES: STATES, TABS: TABS, LOOSE: LOOSE, UNLIMITED: UNLIMITED, MAX_LIMIT: MAX_LIMIT, CHANNELS: CHANNELS,
    BRAIN_LEVELS: BRAIN_LEVELS, CONNECTION_LEVELS: CONNECTION_LEVELS, BACKGROUND_LEVELS: BACKGROUND_LEVELS,
    word: word, has: has, isOpen: isOpen, spent: spent, money: money, limitText: limitText, parseLimit: parseLimit, limitInput: limitInput, inviteUrl: inviteUrl,
    isLocalOrigin: isLocalOrigin, suggestId: suggestId, idProblem: idProblem, routeOf: routeOf, hashOf: hashOf, stateOf: stateOf,
    whyNot: whyNot, accountKey: accountKey, accountOf: accountOf, providerName: providerName, grantRows: grantRows,
    teamRows: teamRows, givenByTeams: givenByTeams, limitFrom: limitFrom, draftOf: draftOf, bodyOf: bodyOf, differs: differs, mergeDraft: mergeDraft,
    mergeList: mergeList, sameList: sameList, newPlans: newPlans, reloadBrains: reloadBrains, looksAgain: looksAgain, isUnpriced: isUnpriced,
  };
  if (root) root.ThinkStaff = api;
  else module.exports = api;
})(typeof window === "undefined" ? null : window);
