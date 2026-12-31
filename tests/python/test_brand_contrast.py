"""The brand colours stay readable: every text colour keeps 4.5:1 on every surface it is used on, in both themes.

    python tests/python/test_brand_contrast.py

Reads the tokens straight from dashboard/style.css, so a changed token is checked as it will be painted. A see-through
colour (a wash) is laid over the page first. Also pins what the brand rules say outright: the accent, no gradient in the
tokens, the dark blue screens, and no leftover of the old orange and violet palette in any stylesheet.
"""
import re

from _paths import ROOT  # noqa: E402

DASH = ROOT / "dashboard"
STYLE = re.sub(r"/\*[\s\S]*?\*/", "", (DASH / "style.css").read_text(encoding="utf-8"))
MIN_TEXT = 4.5
fails = []


def check(name, ok, extra=""):
    print(("PASS: " if ok else "FAIL: ") + name + (f"  [{extra}]" if extra and not ok else ""))
    if not ok:
        fails.append(name)


def tokens(selector: str) -> dict:
    body = STYLE[STYLE.index(selector) + len(selector):]
    body = body[body.index("{") + 1:body.index("}")]
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


DARK = tokens(":root")
LIGHT = {**DARK, **tokens(':root[data-theme="light"]')}


def rgba(value: str):
    v = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)) + (1.0,)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", v)
    parts = [float(x) for x in m.group(1).split(",")]
    return tuple(parts[:3]) + ((parts[3] if len(parts) > 3 else 1.0),)


def over(top, under):
    a = top[3]
    return tuple(t * a + u * (1 - a) for t, u in zip(top[:3], under[:3])) + (1.0,)


def luminance(c):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def ratio(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


PAGES = ("--bg", "--bg2", "--bg3")
# (text, wash laid over the page or None)
ON_PAGE = [(t, None) for t in ("--text", "--text2", "--text3", "--text-hi", "--accent", "--accent-ink", "--accent2-ink",
                               "--link-ink", "--info-ink", "--warn-ink", "--danger-ink", "--green", "--red", "--yellow",
                               "--tok-c", "--tok-s", "--tok-n", "--tok-k", "--tok-t", "--tok-a")]
ON_WASH = [("--text", "--surface-3"), ("--text2", "--surface-2"), ("--text3", "--surface-1"), ("--accent", "--accent-wash"),
           ("--accent-ink", "--accent-wash-2"), ("--accent2-ink", "--accent2-wash-2"), ("--info-ink", "--info-wash"),
           ("--warn-ink", "--warn-wash"), ("--danger-ink", "--danger-wash"), ("--green", "--ok-wash"), ("--red", "--danger-wash")]
ON_SOLID = [("--on-accent", s) for s in ("--accent", "--accent-solid", "--accent2-ink", "--green", "--red", "--yellow", "--danger-ink")]
ON_SOLID += [("--on-insight", "--insight"), ("--on-night", "--blue-night")]

for name, theme in (("light", LIGHT), ("dark", DARK)):
    low = []
    for text, wash in ON_PAGE + ON_WASH:
        for page in (PAGES if wash is None else PAGES[:2]):
            surface = rgba(theme[page])
            if wash:
                surface = over(rgba(theme[wash]), surface)
            r = ratio(rgba(theme[text]), surface)
            if r < MIN_TEXT:
                low.append(f"{text} on {wash or ''} {page}: {r:.2f}")
    for text, solid in ON_SOLID:
        r = ratio(rgba(theme[text]), rgba(theme[solid]))
        if r < MIN_TEXT:
            low.append(f"{text} on {solid}: {r:.2f}")
    check(f"{name}: every text colour reads at {MIN_TEXT}:1 or better", not low, "; ".join(low))
    check(f"{name}: no gradient in the tokens", not any("gradient" in v for v in theme.values()))
check("CANARY: the check sees a poor pair", ratio(rgba("#ffb21a"), rgba("#ffffff")) < MIN_TEXT)

check("the accent is the brand blue", LIGHT["--accent"] == "#0041ff" and DARK["--accent"] == "#5c85ff")
check("the sign-in and start-up screens are the brand's dark blue with the white logo",
      DARK["--blue-night"] == "#0013a0" and "#authOverlay { background: var(--blue-night)" in STYLE
      and re.search(r"\.boot-splash \{[^}]*background: var\(--blue-night\)", (DASH / "console.css").read_text(encoding="utf-8"))
      and (DASH / "index.html").read_text(encoding="utf-8").count("/brand-logo?on=night&v=5") == 3)

OLD = re.compile(r"#(?:ff7a3c|e85d1f|c2410c|fd6100|ec5408|f97316|8b5cf6|7c3aed|7c5cf5|6d28d9)\b|"
                 r"rgba?\((?:255, ?122, ?60|232, ?93, ?31|255, ?107, ?43|124, ?58, ?237|124, ?92, ?245)", re.I)
left = [f"{p.name}: {m.group(0)}" for p in sorted(DASH.glob("*.css")) if p.name != "star-nudge.css"
        for m in OLD.finditer(re.sub(r"/\*[\s\S]*?\*/", "", p.read_text(encoding="utf-8")))]
check("no stylesheet still types the old orange or violet", not left, "; ".join(left))

if fails:
    raise SystemExit(f"\nFAIL - test_brand_contrast: {len(fails)}")
print("\nOK - test_brand_contrast")
