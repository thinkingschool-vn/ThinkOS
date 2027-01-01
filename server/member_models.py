"""The Models page of an account that is not the owner (2026-12-27): what the person chose, and the model settings
their turns run on.

The owner's Models page writes `settings["model"]`, the install's own choices. A person on the team keeps theirs in
user_prefs.py: `main_model` (the card on top) and `ai`:

    order        [card, ...]                    the usage order the person arranged; `main_model` is its first card
    cards        {card: {"model", "reasoning"}} what a card runs for them; a missing part follows the install's card
    background   card                           their background work runs on it; missing = automatic
    accounts     {card: [account id, ...]}      which of the card's AI accounts goes first (ai_accounts.keep)

All of it is a wish. `card()` asks the permission provider on every turn whether the person may pick that model, and
the card the install runs first is always theirs with the install's own model, granted or not: that is what they run on
when nothing else is theirs. Pure functions on plain dicts, `allowed(card, model)` handed in, so main.py keeps the
wiring and tests need no server.

A provider may also hold a person to their granted models (access.model_limited): `limited` then has the last word.
"""
import model_routing

ORDER_MAX = 40
ACCOUNTS_MAX = 100


def ai(prefs) -> dict:
    v = (prefs or {}).get("ai")
    return v if isinstance(v, dict) else {}


def order(prefs) -> list:
    """The person's usage order, [] when they never arranged one. `main_model` alone (set through POST /me/prefs) puts
    that card first."""
    head = str(((prefs or {}).get("main_model") or {}).get("provider") or "")
    if not head:
        return []
    return [head] + [p for p in ai(prefs).get("order") or [] if p != head]


def choice(prefs, prov) -> dict:
    """{"model", "reasoning"} the person picked on one card, "" for a part they left to the install."""
    c = (ai(prefs).get("cards") or {}).get(prov) or {}
    main = (prefs or {}).get("main_model") or {}
    model = str(c.get("model") or "")
    if main.get("provider") == prov and main.get("model"):
        model = str(main["model"])
    return {"model": model, "reasoning": str(c.get("reasoning") or "")}


def background(prefs) -> str:
    return str(ai(prefs).get("background") or "")


def account_order(prefs, prov) -> list:
    return list((ai(prefs).get("accounts") or {}).get(prov) or [])


def card(m, prefs, prov, allowed, first_of, turn=False):
    """What `prov` runs for this person: {"model", "reasoning", "follow", "granted"}, or None when the card is not
    theirs to pick. `follow`: the model is the install's, not one they picked. `granted`: they may pick another.
    `first_of()`: the first of the card's known models they may pick, "" for none; it may ask about hundreds, so it is
    called only when needed. `turn`: asked for a turn, which reads the model and the effort only."""
    want, inst = choice(prefs, prov), model_routing.profile(m, prov)
    level = want["reasoning"] or inst["reasoning"]
    if want["model"] and allowed(prov, want["model"]):
        return {"model": want["model"], "reasoning": level, "follow": False, "granted": True}
    if allowed(prov, "") or (inst["model"] and allowed(prov, inst["model"])):
        return {"model": inst["model"], "reasoning": level, "follow": True, "granted": True}
    main = prov == model_routing.main_provider(m)
    first = "" if main and turn and not want["reasoning"] else first_of()
    if main:
        return {"model": inst["model"], "reasoning": level if first else inst["reasoning"], "follow": True,
                "granted": bool(first)}
    return {"model": first, "reasoning": level, "follow": False, "granted": True} if first else None


def settings_for(m, prefs, card_of, can_lead, top="") -> dict:
    """The `model` section a turn of this person runs on: the install's (`m` itself when they chose nothing), with
    their order and what each card runs for them. `card_of(prov)` is `card`; `can_lead(prov, model)` says the card can
    take a turn here at all (signed in, a confined path for accounts). `top`: a card to put first (background work).

    Cards of the install the person did not place stay behind theirs, as before: a turn that finds none of its own
    cards ready still gets an answer on the install's choice."""
    mine = order(prefs)
    if top:
        mine = [top] + [p for p in mine or model_routing.order(m) if p != top]
    chosen = set(ai(prefs).get("cards") or {})
    if not mine and not chosen:
        return m
    got = {}
    for p in dict.fromkeys(mine + sorted(chosen)):
        c = card_of(p)
        if c and can_lead(p, "" if c["follow"] else c["model"]):
            got[p] = c
    mine = [p for p in mine if p in got]
    if not mine and not got:
        return m
    line = mine + [p for p in model_routing.order(m) if p not in mine]
    out = dict(m)
    # Every card's profile is written down before the order changes: one never edited borrows the old MAIN's fields.
    out["profiles"] = {**(m.get("profiles") or {}), **{p: model_routing.profile(m, p) for p in line},
                       **{p: {"model": c["model"], "reasoning": c["reasoning"]} for p, c in got.items()}}
    out["order"] = line
    model_routing.sync_main(out)
    return out


def limited(m, allowed, first_of, line=None, name_of=lambda _p, model: model):
    """The `model` section `m` held to granted models: a copy whose usage order is the cards of `line` (default: the
    order of `m`) that have one, each on a model within the list; None when no card has. `m` is not changed.

    A card keeps its model when `allowed(card, name)` says yes to the name it really sends (`name_of(card, model)`,
    "" when only the engine knows it), else it takes `first_of(card)`. A card left on the engine's default keeps it
    when the whole card is granted (`allowed(card, "")`); granted by name only, the name is written down."""
    line = model_routing.order(m) if line is None else list(line)
    kept = {}
    for p in line:
        now = model_routing.profile(m, p)
        has, real = now["model"], name_of(p, now["model"])
        if not (has and real) and allowed(p, ""):
            model = has
        elif real and allowed(p, real):
            model = real
        else:
            model = first_of(p)
            if not model:
                continue
        kept[p] = {"model": model, "reasoning": now["reasoning"]}
    if not kept:
        return None
    out = dict(m)
    # Written down before the order changes, as in `settings_for`.
    out["profiles"] = {**(m.get("profiles") or {}),
                       **{p: model_routing.profile(m, p) for p in [*model_routing.order(m), *line]}, **kept}
    out["order"] = list(kept)
    model_routing.sync_main(out)
    return out


def moved(prefs, line, cards) -> dict:
    """The patch that saves a new usage order. `line`: the cards from the top, `cards(prov)` as `card`."""
    c, was = cards(line[0]) or {}, (prefs or {}).get("main_model") or {}
    kept = with_card(prefs, was["provider"], was["model"])["ai"] if was.get("model") else ai(prefs)
    return {"main_model": {"provider": line[0], "model": "" if c.get("follow") else c.get("model") or ""},
            "ai": {**kept, "order": list(line)}}


def with_card(prefs, prov, model=None, reasoning=None) -> dict:
    """The patch that saves what one card runs. "" gives that part back to the install."""
    a = dict(ai(prefs))
    cards = dict(a.get("cards") or {})
    now = choice(prefs, prov)
    if model is not None:
        now["model"] = str(model or "")
    if reasoning is not None:
        now["reasoning"] = str(reasoning or "")
    cards[prov] = {k: v for k, v in now.items() if v}
    a["cards"] = {p: c for p, c in cards.items() if c}
    out = {"ai": a}
    if ((prefs or {}).get("main_model") or {}).get("provider") == prov:
        out["main_model"] = {"provider": prov, "model": now["model"]}
    return out


def with_background(prefs, prov) -> dict:
    a = {k: v for k, v in ai(prefs).items() if k != "background"}
    return {"ai": {**a, "background": prov} if prov else a}


def with_accounts(prefs, prov, ids) -> dict:
    a = dict(ai(prefs))
    accs = {p: x for p, x in (a.get("accounts") or {}).items() if p != prov}
    if ids:
        accs[prov] = list(ids)
    a["accounts"] = accs
    return {"ai": a}
