/* Logo, icons and the default mascot are ONE picture: the ThinkOS app icon of Thinking School.

       node tests/js/test_logo_linh_vat.js

   The brand rule: the logo is never redrawn or recoloured. Every file here is built from the originals in tools/brand/ by
   tools/gen_brand_assets.py, so this test checks what that script promises: the sizes, a see-through canvas, the brand
   blue, an SVG that only wraps the picture, and a mascot whose default look is the app icon itself. */
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const { readPng } = require("./png.js");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const pet = read("dashboard/pet.js");
const svg = read("dashboard/logo.svg");

check("the default mascot is the square in the ThinkOS blue", /var MAC_DINH = \{[^}]*shape: "square", palette: "tks"/.test(pet));
check("and it is drawn as the app icon", /var BRAND_PICTURE = "\/static\/icon-192\.png";/.test(pet)
  && /isBrandLook\(cfg\) && !brandStar\(\) \? BRAND_PICTURE/.test(pet));
check("Reset goes back to it", /P\.setCfg\(\{ shape: "square", palette: "tks",/.test(read("dashboard/console-settings.js")));

check("logo.svg only wraps the original picture, nothing is redrawn",
  /^<svg [^>]*><image [^>]*href="data:image\/png;base64,/.test(svg) && !/<(path|ellipse|circle|rect|g)\b/.test(svg));
check("the brand originals are kept in the repo",
  ["tks-app-icon.png", "tks-logo-color.png", "tks-logo-white.png"].every((f) => fs.existsSync(path.join(ROOT, "tools", "brand", f))));

for (const [name, px] of [["logo.png", 512], ["icon-512.png", 512], ["icon-192.png", 192], ["favicon.png", 64], ["tab-icon.png", 128]]) {
  const img = readPng(path.join(ROOT, "dashboard", name));
  const at = (x, y) => [...img.px.subarray((Math.round(y * (px - 1)) * px + Math.round(x * (px - 1))) * 4).subarray(0, 4)];
  check(name + " is a " + px + "x" + px + " PNG", img.width === px && img.height === px, img.width + "x" + img.height);
  check(name + " has see-through corners", at(0, 0)[3] < 40 && at(1, 0)[3] < 40, at(0, 0).join());
  const body = at(0.08, 0.5);
  check(name + " is the blue app icon", body[0] < 40 && body[2] > 140 && body[3] === 255, body.join());
}

// The wordmark of the dark blue screens: wide, never squeezed.
const shape = (p) => { const b = fs.readFileSync(path.join(ROOT, p)); return b.readUInt32BE(16) / b.readUInt32BE(20); };
for (const f of ["tks-logo-white.png", "tks-logo-color.png"])
  check(f + " keeps the proportions of its original", Math.abs(shape("dashboard/" + f) - shape("tools/brand/" + f)) < 0.02);

console.log(fails.length ? "\nFAIL: " + fails.join(", ") : "\nAll OK");
process.exit(fails.length ? 1 : 0);
