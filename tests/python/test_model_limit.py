"""A permission provider may hold an account to the models it was granted (the declared kind "model_limit").

    python tests/run.py model_limit      (no network, no vendor sign-in)

Contract:
1. Without that kind (or with no provider, and for the owner) nothing changes: the install's default model runs for a
   staff account, granted or not.
2. With it, every turn of the account, chat and background, runs a granted model: the card keeps its model when that is
   granted, else takes its first granted one, else is passed over; the account's own granted pick still wins.
3. The final card is asked again, by the name the engine really sends (defaults, retired names, ChatGPT's swap); a
   turn with nothing granted is refused.
4. No other model describes pictures for such an account.
5. The account's Models page shows no model outside the list, and says what a turn would really run.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import copy
import os
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-model-limit-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import config as cfgmod   # noqa: E402

_s = cfgmod.read_settings()
_s["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), cfgmod.hash_password("matkhau-chu-1")))}
cfgmod.write_settings(_s)

import access             # noqa: E402
import accounts           # noqa: E402
import engine             # noqa: E402
import identity           # noqa: E402
import main               # noqa: E402
import member_models      # noqa: E402
import model_routing      # noqa: E402
import user_prefs         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


INSTALL_DEFAULT = ("openrouter", "owner/big")
CARDS = ["openrouter", "groq", "deepseek"]


def set_model(**change):
    with cfgmod._SETTINGS_LOCK:
        cfg = cfgmod.read_settings()
        cfg["model"].update(copy.deepcopy(change))
        cfgmod.write_settings(cfg)


def install_defaults(**extra):
    set_model(**{"main": {"provider": "openrouter", "model": "owner/big"}, "order": list(CARDS),
                 "profiles": {"openrouter": {"model": "owner/big", "reasoning": "high"},
                              "groq": {"model": "g-owner", "reasoning": "off"},
                              "deepseek": {"model": "ds-owner", "reasoning": "low"}},
                 "catalog": {"openrouter": ["owner/big", "cheap/model"], "groq": ["g-owner", "g-two"],
                             "deepseek": ["ds-owner", "deepseek-chat"], "openai-oauth": ["gpt-big"]},
                 "auxiliary": {"provider": "groq", "model": "g-owner"}, **extra})


with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    for prov, field, key in (("openrouter", "openrouter_key", "sk-or-v1-owner000000001"),
                             ("groq", "groq_api_key", "gsk_owner0000001"),
                             ("deepseek", "deepseek_api_key", "sk-deep0000000001")):
        model_routing.save_accounts(cfg["model"], prov, [
            {"id": f"acc_{prov}", "label": prov, "enabled": True, "key": key}], field)
    cfgmod.write_settings(cfg)
install_defaults()
accounts.create("lan", "Lan")
accounts.set_password("lan", "matkhau-lan-1")

CONNECTED = list(CARDS)
main._routing_connected_ids = lambda s: list(CONNECTED)

FULL: set = set()        # cards whose every model is granted (the "" question too)
ONLY: set = set()        # single (card, model) grants
LIMIT = {"lan": True}


def provider(q):
    kind = q.get("kind")
    if kind == "model":
        return q.get("provider") in FULL or (q.get("provider"), q.get("model")) in ONLY
    if kind == "model_limit":
        return LIMIT.get(q.get("user_id"), False)
    if kind == "background":
        return True
    return kind in ("route", "socket")


def use_provider(*kinds):
    access.clear_provider()
    access.set_provider(provider, name="fake", kinds=kinds)


def grant(*only, full=()):
    ONLY.clear()
    ONLY.update(only)
    FULL.clear()
    FULL.update(full)


def engine_of(**kw):
    """(card, model, why) of a turn of lan, from the function the chat and the background both ask."""
    _cfg, prov, _kind, _key, model, why = main._member_engine("lan", cfgmod.read_settings(), **kw)
    return prov, model, why


def rest(*provs, seconds=600):
    for p in provs:
        model_routing.mark_rest(p, f"acc_{p}", seconds=seconds)


def wake():
    for p in CARDS:
        model_routing.clear_rest(p, f"acc_{p}")


NOT_GRANTED = main._member_model_not_granted()
OUT = ("Các model bạn được dùng đang tạm hết lượt hoặc chưa kết nối. Thử lại sau, hoặc nhờ chủ máy.")

# ---- 1. a provider that declares no limit ----
use_provider("background")
grant(("openrouter", "cheap/model"))
legacy = engine_of()
check("1. provider without model_limit: as today", legacy == (*INSTALL_DEFAULT, ""), legacy)
use_provider("background", "model_limit")

# ---- 2. the limit ----
picked = engine_of()
check("2. the install's model is replaced by the first granted one", picked == ("openrouter", "cheap/model", ""), picked)
grant(("deepseek", "deepseek-chat"))
picked = engine_of()
check("2. a card with nothing granted is passed over", picked == ("deepseek", "deepseek-chat", ""), picked)
grant(("openrouter", "cheap/model"), ("deepseek", "deepseek-chat"))
rest("openrouter")
picked = engine_of()
check("2. the fallback card keeps to the list", picked == ("deepseek", "deepseek-chat", ""), picked)
rest("deepseek")
picked = engine_of()          # groq is ready and not granted
check("2. every granted card resting: the held lead stays, and says they are out",
      picked == ("openrouter", "cheap/model", OUT), picked)
wake()
grant(("deepseek", "deepseek-chat"))
CONNECTED.remove("deepseek")
prov, model, why = engine_of()
check("2. the only granted card is not signed in: out, not ungranted", why == OUT, (prov, model, why))
CONNECTED.append("deepseek")
grant(("openrouter", "cheap/model"), ("deepseek", "deepseek-chat"))
CONNECTED.remove("openrouter")
picked = engine_of()
check("2. a granted lead not signed in: another granted card runs", picked == ("deepseek", "deepseek-chat", ""), picked)
CONNECTED.insert(0, "openrouter")
set_model(order=["openrouter"])
rest("openrouter")
picked = engine_of()
check("2. a granted card signed in since the order was saved is reached", picked == ("deepseek", "deepseek-chat", ""),
      picked)
wake()
install_defaults()
grant()
prov, model, why = engine_of()
check("2. nothing granted: refused, ask the owner", "nhờ chủ máy" in why.lower() and why == NOT_GRANTED, why)
grant(("openrouter", "cheap/model"))
picked = engine_of(background=True)
check("2. background work keeps to the list", picked == ("openrouter", "cheap/model", ""), picked)
grant(("groq", "g-two"), ("openrouter", "cheap/model"))
picked = engine_of(background=True)
check("2. the install's background card takes its first granted model", picked == ("groq", "g-two", ""), picked)
grant(full=("openrouter",))
picked = engine_of()
check("2. a fully granted card keeps the install's model", picked == (*INSTALL_DEFAULT, ""), picked)
grant(("openrouter", "cheap/model"), ("deepseek", "deepseek-chat"))
user_prefs.update("lan", {"main_model": {"provider": "deepseek", "model": "deepseek-chat"}})
picked = engine_of()
check("2. the person's own granted pick still wins", picked == ("deepseek", "deepseek-chat", ""), picked)
user_prefs.update("lan", {"main_model": None})

# ---- 3. judged by the real name ----
install_defaults(profiles={"groq": {"model": "", "reasoning": "off"}}, order=["groq"],
                 main={"provider": "groq", "model": ""})
grant(("groq", engine.DEFAULT_MODELS["groq"]))
set_model(catalog={"groq": [engine.DEFAULT_MODELS["groq"]]})
picked = engine_of()
check("3. default granted by name: the name is pinned", picked == ("groq", engine.DEFAULT_MODELS["groq"], ""), picked)
grant(full=("groq",))
picked = engine_of()
check("3. a fully granted card keeps the engine's default", picked == ("groq", "", ""), picked)
grant(("groq", "something-else"))
prov, model, why = engine_of()
check("3. a default that is not granted does not run", why == NOT_GRANTED, (prov, model, why))

CONNECTED.append("openai-oauth")
install_defaults(order=["openai-oauth"], main={"provider": "openai-oauth", "model": "gpt-5-mini"},
                 profiles={"openai-oauth": {"model": "gpt-5-mini", "reasoning": "off"}})
set_model(catalog={"openai-oauth": ["gpt-big"]})
grant(("openai-oauth", "gpt-5-mini"))
prov, model, why = engine_of()
check("3. ChatGPT would swap the granted name for an ungranted one: refused", why == NOT_GRANTED, (prov, model, why))
grant(("openai-oauth", "gpt-big"))
picked = engine_of()
check("3. ... the swapped name granted: it is the one that runs", picked == ("openai-oauth", "gpt-big", ""), picked)
set_model(catalog={"openai-oauth": []})
grant(("openai-oauth", "gpt-5-mini"))
prov, model, why = engine_of()
check("3. ... no catalog, the engine picks unknown: refused", why == NOT_GRANTED, (prov, model, why))
CONNECTED.remove("openai-oauth")

# ---- 3b. a retired name, and OpenRouter's older model field ----
grant(("gemini", engine.gemini_models.DEFAULT_MODEL))
check("3. a retired name is judged by its successor",
      main._member_runs_granted("lan", {}, "gemini", "gemini-2.0-flash") is True)
grant(("gemini", "gemini-2.0-flash"))
check("3. ... a grant of the retired name does not cover the successor",
      main._member_runs_granted("lan", {}, "gemini", "gemini-2.0-flash") is False)
install_defaults(order=["openrouter"], main={"provider": "openrouter", "model": ""},
                 profiles={"openrouter": {"model": "", "reasoning": "off"}})
set_model(openrouter_model="cheap/model")
grant(("openrouter", "cheap/model"))
picked = engine_of()
check("3. an empty OpenRouter card runs openrouter_model: judged by it", picked == ("openrouter", "cheap/model", ""),
      picked)
grant(("openrouter", engine.DEFAULT_MODELS["openrouter"]))
prov, model, why = engine_of()
check("3. ... not by the card's built-in default", bool(why), (prov, model, why))
set_model(openrouter_model="")

# ---- the pure function ----
m = {"order": list(CARDS), "main": {"provider": "openrouter", "model": "owner/big"},
     "profiles": {p: {"model": f"{p}-own", "reasoning": "high"} for p in CARDS}}
m_before = copy.deepcopy(m)
out = member_models.limited(m, lambda p, x: p != "openrouter" and x.endswith("-own") or (p, x) == ("openrouter", "z"),
                            lambda p: "z" if p == "openrouter" else "")
check("limited: order kept, cards and models within the list", out["order"] == CARDS
      and out["profiles"]["openrouter"]["model"] == "z" and out["main"] == {"provider": "openrouter", "model": "z"}
      and out["reasoning"] == "high", out)
out = member_models.limited(m, lambda p, x: p == "deepseek" and x == "deepseek-own", lambda p: "")
check("limited: a card with nothing granted is left out", out["order"] == ["deepseek"]
      and model_routing.main_provider(out) == "deepseek", out)
check("limited: nothing left is None", member_models.limited(m, lambda p, x: False, lambda p: "") is None)
check("m is not changed", m == m_before, m)

# ---- 4. pictures ----
install_defaults()
grant(("openrouter", "cheap/model"))
seen = {"helper": 0, "text": ""}


async def helper(*a, **k):
    seen["helper"] += 1
    return "a cat", "x", ""


async def stream(prov, key, model, messages, *a, **k):
    seen["text"] = messages[-1]["content"]
    yield {"type": "text", "content": "ok"}


async def no_tools(*a, **k):
    return [], {}


main._bot_xem_ho, main._member_stream, main.mcp_hub.discover_all = helper, stream, no_tools
main.vision_input.supported = lambda prov: False
main.vision_input.upload_image_paths = lambda text, own: ["a.png"]
main.build_system_prompt = lambda *a, **k: ""


def turn():
    mcfg, prov, _kind, key, model, _why = main._member_engine("lan", cfgmod.read_settings())
    root = str(main._default_brain_dir())
    store = main.get_store()
    sid = store.create_session(brain=main._brain_key(root), engine=prov, model=model, user_id="lan")
    mid = store.append_message(sid, "user", "look")
    asyncio.run(main._member_answer(identity.user("lan"), sid, "look", root, mid, "t", prov, key, model, mcfg))


turn()
check("4. no other model describes pictures for them", seen["helper"] == 0 and "cannot see the 1 attached" in seen["text"],
      seen)
LIMIT["lan"] = False
turn()
check("4. without the limit it still does", seen["helper"] == 1 and "a cat" in seen["text"], seen)
LIMIT["lan"] = True

# ---- 5. the Models page ----
install_defaults()
grant(("openrouter", "cheap/model"))
view = main._member_models_view("lan")
got = {c["id"]: c for c in view["cards"]}
check("5. the card that runs shows the granted model", view["chat"] == "openrouter"
      and got["openrouter"]["model"] == "cheap/model" and view["background"]["card"] == "openrouter", view)
check("5. a default outside the list is not named", got["openrouter"]["default"] == "", got["openrouter"])
check("5. a stand-in is marked as taken from the granted models",
      got["openrouter"]["substitute"] is True and got["openrouter"]["none_granted"] is False, got["openrouter"])
others = [c for c in view["cards"] if c["id"] != "openrouter"]
check("5. a card with nothing granted shows no model", all(c["model"] == "" and c["default"] == "" for c in others), view)
check("5. ... and says so", bool(others) and all(c["none_granted"] is True and c["substitute"] is False
                                                 for c in others), others)
grant(full=("openrouter",))
got = {c["id"]: c for c in main._member_models_view("lan")["cards"]}
check("5. the owner's model, granted, is no stand-in",
      got["openrouter"]["model"] == "owner/big" and got["openrouter"]["substitute"] is False, got["openrouter"])
grant(("openrouter", "cheap/model"))
user_prefs.update("lan", {"main_model": {"provider": "openrouter", "model": "cheap/model"}})
got = {c["id"]: c for c in main._member_models_view("lan")["cards"]}
check("5. their own granted pick is no stand-in", got["openrouter"]["substitute"] is False, got["openrouter"])
user_prefs.update("lan", {"main_model": None})
grant()
view = main._member_models_view("lan")
check("5. nothing granted: nothing runs now", view["chat"] == "" and view["background"]["card"] == ""
      and all(c["model"] == "" for c in view["cards"]), view)
use_provider("background")
view = main._member_models_view("lan")
got = {c["id"]: c for c in view["cards"]}.get("openrouter") or {}
check("5. without the limit the page is as before",
      (got.get("model"), got.get("substitute"), got.get("none_granted")) == ("owner/big", False, False), view)

# ---- 6. the question ----
use_provider("model_limit")
check("6. asked about an account", access.model_limited("lan") is True)
check("6. the owner is never limited", access.model_limited(identity.OWNER_ID) is False)
LIMIT["lan"] = False
check("6. the provider's no", access.model_limited("lan") is False)
LIMIT["lan"] = True
use_provider()
check("6. not declared: no limit", access.model_limited("lan") is False)
access.clear_provider()
check("6. no provider: as before", access.model_limited("lan") is False)


def broken(q):
    raise RuntimeError("boom")


access.set_provider(broken, name="broken", kinds=("model_limit",))
check("6. a provider that raises: limited", access.model_limited("lan") is True)

# 7. What the owner picks from (ctx.ai_accounts): the names a turn really sends. A retired name runs its successor, so a
# grant of it would refuse every turn.
import ai_accounts        # noqa: E402

set_model(catalog={"openrouter": ["google/gemini-2.0-flash", "cheap/model", "google/gemini-3.5-flash-lite"],
                   "anthropic-cli": ["claude-opus-5-6", "opus"]})
check("7. a retired name is offered as its successor, once",
      ai_accounts.models("openrouter") == ["google/gemini-3.5-flash-lite", "cheap/model"], ai_accounts.models("openrouter"))
check("7. any other name stays as it is", ai_accounts.models("anthropic-cli")
      == main._card_models(cfgmod.read_settings()["model"], "anthropic-cli") != [], ai_accounts.models("anthropic-cli"))

# 8. To staff a "bộ não" is a place for notes, and so are its rights: a model is called a model.
import localefmt          # noqa: E402

_was = localefmt.dat_ngon_ngu_yeu_cau("vi")
said = [main._member_model_not_granted(), main._member_model_refusal("lan", {"model": {}}, "no-such-card"),
        main._member_model_refusal("lan", cfgmod.read_settings(), "openai-oauth")]
check("8. a refusal of a model does not speak of a brain", not any("bộ não" in s.lower() for s in said)
      and all("model" in s.lower() for s in said), said)

# 9. What a person reads names the page where rights are given, not a "user management" nobody finds in the menu.
import mcp_hub            # noqa: E402
import member_chat        # noqa: E402

for source in (main, mcp_hub, member_chat):
    text = Path(source.__file__).read_text(encoding="utf-8")
    check(f"9. {source.__name__} names the Staff page", "phần quản lý người dùng" not in text
          and "in user management" not in text and "turn user management" not in text)
check("9. the two refusals", "trang Nhân viên" in mcp_hub._NOT_GRANTED[0] and "the Staff page" in mcp_hub._NOT_GRANTED[1])

print()
if _fails:
    print("FAIL:", len(_fails), _fails)
    raise SystemExit(1)
print("ALL OK")
