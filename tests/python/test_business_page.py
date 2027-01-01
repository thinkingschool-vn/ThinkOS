"""ThinkOS Business: the Staff page as it is served, and who gets it.

    python tests/run.py business_page      (no network, no browser)

1. The owner and managers get the page and its files. Members, locked people and strangers get none of them.
2. Only the files of the fixed list are served, each with its type, and the page can stand in the dashboard's frame.
3. The page loads nothing but its own files and the dashboard's, and has no script or style written into it.
4. The menu item stands where the locked "staff" item stood, for the owner and managers only.
5. The plugin stays off until the owner turns it on.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import re
import sys

import _business            # noqa: E402

env = _business.boot()
import plugins_host         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE = "/ext/thinkos-business/"
people = {}
for uid, role, status in (("quan-ly", "manager", "active"), ("tv", "member", "active"), ("khoa", "manager", "locked")):
    account = env.accounts.create(uid, uid.title())
    people[uid] = {"since": account["created"], "joined": True, "role": role, "teams": ["kd"], "grants": {}, "spend_usd": None}
    env.accounts.set_status(uid, status)
env.store.change(lambda doc: {**doc, "people": people,
                              "teams": {"kd": {"name": "KD", "managers": ["quan-ly"], "grants": {}, "spend_usd": None}}})
WHO = {"owner": env.client(""), "manager": env.client("quan-ly"), "member": env.client("tv"),
       "locked": env.client("khoa"), "nobody": env.client(None)}
FILES = sorted(p.name for p in _business.PLUGIN_DIR.glob("page*.*") if p.suffix in (".js", ".css"))
TYPES = {".js": "text/javascript", ".css": "text/css"}

# ---- 1. who gets it ----
check("the files are there", {"page.js", "page.css"} <= set(FILES), FILES)
for name in ["", *FILES]:
    got = {who: browser.get(PAGE + name, follow_redirects=False).status_code for who, browser in WHO.items()}
    check(f"{name or 'the page'}: the owner and a manager only", got["owner"] == got["manager"] == 200
          and got["member"] == 403 and got["locked"] in (401, 403), got)
    check(f"{name or 'the page'}: nobody without signing in", got["nobody"] in (302, 303, 307, 401, 403), got)

# ---- 2. what is served ----
root = WHO["owner"].get(PAGE)
check("the page is HTML and never kept", root.headers["content-type"].startswith("text/html")
      and root.headers["cache-control"] == "no-store", root.headers)
check("it may stand in the dashboard's frame and in no other site's", "x-frame-options" not in root.headers
      and "frame-ancestors 'self'" in root.headers.get("content-security-policy", ""), root.headers)
check("no script from elsewhere, none written into the page", "script-src 'self';" in root.headers["content-security-policy"])
for name in FILES:
    r = WHO["owner"].get(PAGE + name)
    check(f"{name}: its type, asked for again each time", r.headers["content-type"].startswith(TYPES["." + name.split(".")[-1]])
          and r.headers["cache-control"] == "no-cache" and r.headers["x-content-type-options"] == "nosniff", r.headers)
    check(f"{name}: as it is on disk", r.content == (_business.PLUGIN_DIR / name).read_bytes())
for other in ("page.html", "plugin.yaml", "plugin.py", "people.py", "store.py", ".business_people.json", "page.js.bak", "%2e%2e/thinkos-business/plugin.py"):
    check(f"not served: {other}", WHO["owner"].get(PAGE + other).status_code in (400, 404))

# ---- 3. what the page loads ----
html = root.text
links = re.findall(r'(?:src|href)="([^"]+)"', html)
own = [u.split("?")[0] for u in links if not u.startswith("/")]
check("its own files, all of them", sorted(own) == FILES, (own, FILES))
shared = [u.split("?")[0] for u in links if u.startswith("/static/")]
check("else only files of the dashboard, which exist", len(own) + len(shared) == len(links)
      and all((ROOT / "dashboard" / u.removeprefix("/static/")).is_file() for u in shared), links)
check("no script, style or handler in the page", not re.search(r"<script(?![^>]*\ssrc=)|<style|\sstyle=|\son\w+=", html), html)
check("it reads the dashboard's theme, font and language", {"/static/theme.js", "/static/fonts/fonts.css", "/static/style.css",
                                                           "/static/ui-kit.css", "/static/i18n/index.js"} <= set(shared), shared)
check("no heading with the page's name", "<h1" not in html)

# ---- 4. the menu ----
menus = {who: WHO[who].get("/ui/plugin-menu").json() for who in ("owner", "manager", "member")}
mine = {who: [i for i in menu["items"] if i["slug"] == _business.SLUG] for who, menu in menus.items()}
check("the owner and a manager see the item, a member does not", [len(mine[w]) for w in ("owner", "manager", "member")] == [1, 1, 0], mine)
item = mine["owner"][0]
check("it takes the place of the locked staff item", item["unlocks"] == "staff" and item["group"] == "he_thong"
      and item["after"] == "settings" and item["icon"] == "users" and item["path"] == PAGE, item)
check("its name in both languages", [item["strings"][lang][item["label_key"]] for lang in ("vi", "en")] == ["Nhân viên", "Staff"], item)

# ---- 5. off until turned on ----
row = next(p for p in plugins_host.describe() if p["slug"] == _business.SLUG)
check("version and words of the plugin", row["version"] == "0.2.0" and row.get("page") == PAGE
      and not re.search("xây dựng|being built", str(row)), row)
manifest = (_business.PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
check("off as shipped", "\nenabled: false\n" in manifest)
_business.turn(False)
check("turned off: no page and no item", WHO["owner"].get(PAGE).status_code == 404
      and not [i for i in WHO["owner"].get("/ui/plugin-menu").json()["items"] if i["slug"] == _business.SLUG])

print("ALL OK" if not _fails else f"{len(_fails)} FAILED")
sys.exit(1 if _fails else 0)
