// The stylesheet only gets simpler: the number of distinct font sizes and corner radii may go down, never up.
//   node tests/js/test_ui_ratchet.js
const fs = require("fs");
const path = require("path");
const DASH = path.join(__dirname, "..", "..", "dashboard");
const base = JSON.parse(fs.readFileSync(path.join(__dirname, "ui_ratchet.json"), "utf8"));
const SCALE = [13, 14, 16, 20, 28, 36];
let fails = 0;
function check(name, cond, them) {
  console.log((cond ? "ok   " : "FAIL ") + name + (them === undefined ? "" : "  [" + String(them).slice(0, 300) + "]"));
  if (!cond) fails++;
}

const read = (file) => fs.readFileSync(path.join(DASH, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const values = (css, re) => [...css.matchAll(re)].map((m) => m[1].replace(/!important/, "").replace(/\s+/g, " ").trim());
const fontSizes = (css) => values(css, /font-size\s*:\s*(\d*\.?\d+)px/g).map(Number);
// Corner longhands count too, so a new radius cannot slip in through border-top-left-radius.
const radii = (css) => values(css, /border(?:-[a-z]+-[a-z]+)?-radius\s*:\s*([^;}]+)/g);

const all = fs.readdirSync(DASH).filter((f) => f.endsWith(".css")).map(read).join("\n");
const count = { fontSizes: new Set(fontSizes(all)).size, radii: new Set(radii(all)).size };
check("the counters see the stylesheets", count.fontSizes > 0 && count.radii > 0);
check("font sizes do not grow", count.fontSizes <= base.fontSizes, count.fontSizes + " / " + base.fontSizes);
check("radius values do not grow", count.radii <= base.radii, count.radii + " / " + base.radii);

const kit = read("ui-kit.css");
// The `font:` shorthand would dodge the count above, so the kit is checked for it as well.
const kitSizes = fontSizes(kit).concat(values(kit, /\bfont\s*:[^;}]*?(\d*\.?\d+)px/g).map(Number));
check("kit uses the scale only", kitSizes.length > 0 && kitSizes.every((s) => SCALE.includes(s)), kitSizes);
check("kit corners are 4px, 8px or round dots", radii(kit).every((r) => /^(4px|8px|50%)$/.test(r)), radii(kit));
check("kit takes every colour from style.css variables", !/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i.test(kit));
const theme = read("style.css") + read("vendor/lucide-icons.css") + kit;
const missing = [...new Set(values(kit, /var\((--[a-z0-9-]+)/g))].filter((v) => !theme.includes(v + ":"));
check("every variable the kit uses exists", missing.length === 0, missing);

process.exit(fails ? 1 : 0);
