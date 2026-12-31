#!/usr/bin/env python3
"""Build every ThinkOS logo and icon file from the Thinking School brand originals in tools/brand/.

    python tools/gen_brand_assets.py        (needs Pillow; the outputs are committed, so nobody else does)

The brand rule: the logo is never redrawn, recoloured or stretched. This script only resizes the originals and centres
them on a square or a solid panel.

- tks-app-icon.png   -> logo.png, logo.svg (the same picture in an SVG wrapper), favicon.png, tab-icon.png, icon-*.png,
                        icon-maskable-*.png, packaging/assets/javis.ico, javis.icns, wizard-small-*.bmp
- tks-logo-white.png -> dashboard/tks-logo-white.png (sign-in and start-up screens), wizard-*.bmp
- tks-logo-color.png -> dashboard/tks-logo-color.png (light surfaces)

After a new original: run this, then raise the `?v=` of the icons in dashboard/manifest.json and of the manifest link in
dashboard/index.html, because browsers keep both for a year.
"""
from __future__ import annotations

import base64
import io
import math
import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "brand"
DASH = ROOT / "dashboard"
PACK = ROOT / "packaging" / "assets"
APP_BUNDLE = ROOT / "JAVIS OS.app" / "Contents" / "Resources"

BLUE_NIGHT = (0, 19, 160)              # #0013A0, the brand's large dark surface
WHITE = (255, 255, 255)
WORDMARK_WIDTH = 640                   # sharp at 3x on the widest place it is shown
MASK_SAFE_RADIUS = 0.395               # Android keeps a centred circle of radius 40% of the side
WIZARD_BIG, WIZARD_SMALL = (164, 314), (55, 55)     # Inno Setup sizes at 100%
WIZARD_SCALES = (100, 125, 150, 175, 200, 225, 250)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def load(name: str) -> Image.Image:
    return Image.open(SRC / name).convert("RGBA")


def fit_square(img: Image.Image, side: int) -> Image.Image:
    """The picture whole on a transparent square."""
    scale = side / max(img.size)
    small = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.alpha_composite(small, ((side - small.width) // 2, (side - small.height) // 2))
    return canvas


def maskable(icon: Image.Image, side: int) -> Image.Image:
    """The app icon whole inside the safe zone, on solid white to every corner."""
    square = fit_square(icon, 512)
    alpha = square.getchannel("A").load()
    reach = max(math.hypot(x - 255.5, y - 255.5) for y in range(512) for x in range(512) if alpha[x, y] > 8) / 512
    inner = round(side * MASK_SAFE_RADIUS / reach)
    canvas = Image.new("RGBA", (side, side), WHITE + (255,))
    canvas.alpha_composite(fit_square(icon, inner), ((side - inner) // 2, (side - inner) // 2))
    return canvas


def on_panel(img: Image.Image, size: tuple[int, int], background: tuple[int, int, int], width: float,
             top: float | None = None) -> Image.Image:
    """The picture at `width` (share of the panel's width) on a solid panel, centred unless `top` is given."""
    w = round(size[0] * width)
    small = img.resize((w, round(img.height * w / img.width)), Image.LANCZOS)
    panel = Image.new("RGB", size, background)
    y = (size[1] - small.height) // 2 if top is None else round(size[1] * top)
    panel.paste(small, ((size[0] - w) // 2, y), small)
    return panel


def write_dashboard(icon: Image.Image) -> None:
    for name, side in (("logo.png", 512), ("favicon.png", 64), ("tab-icon.png", 128), ("icon-192.png", 192),
                       ("icon-512.png", 512)):
        fit_square(icon, side).save(DASH / name, optimize=True)
    for side in (192, 512):
        maskable(icon, side).save(DASH / f"icon-maskable-{side}.png", optimize=True)
    buf = io.BytesIO()
    fit_square(icon, 256).save(buf, "PNG", optimize=True)
    data = base64.b64encode(buf.getvalue()).decode("ascii")
    (DASH / "logo.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="512" height="512">'
        f'<image width="256" height="256" href="data:image/png;base64,{data}"/></svg>\n', encoding="utf-8", newline="\n")
    for name in ("tks-logo-white.png", "tks-logo-color.png"):
        logo = load(name)
        logo.resize((WORDMARK_WIDTH, round(logo.height * WORDMARK_WIDTH / logo.width)), Image.LANCZOS).save(
            DASH / name, optimize=True)


def write_packaging(icon: Image.Image) -> None:
    square = fit_square(icon, 512)
    square.save(PACK / "javis.ico", sizes=[(s, s) for s in ICO_SIZES])
    square.save(PACK / "javis.icns")
    shutil.copyfile(PACK / "javis.icns", APP_BUNDLE / "javis.icns")
    white = load("tks-logo-white.png")
    for pct in WIZARD_SCALES:
        big = tuple(round(v * pct / 100) for v in WIZARD_BIG)
        small = tuple(round(v * pct / 100) for v in WIZARD_SMALL)
        on_panel(white, big, BLUE_NIGHT, 0.74, top=0.12).save(PACK / f"wizard-{pct}.bmp")
        on_panel(square, small, WHITE, 0.88).save(PACK / f"wizard-small-{pct}.bmp")


def main() -> int:
    icon = load("tks-app-icon.png")
    write_dashboard(icon)
    write_packaging(icon)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
