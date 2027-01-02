/* A file that two lazy groups list has one address: the same `?v=` in every group of <script id="javis-lazy">, and in a tag
   of its own if it has one. Two addresses are two downloads and the file runs twice.

       node tests/js/test_lazy_assets_one_version.js */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const html = fs.readFileSync(path.resolve(__dirname, "../../dashboard/index.html"), "utf8");
const lazy = JSON.parse(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/.exec(html)[1]);
const seen = {};
const add = (url, where) => { const [file, v] = url.split("?v="); (seen[file] = seen[file] || {})[v || ""] = where; };
Object.keys(lazy).forEach((g) => lazy[g].forEach((u) => add(u, g)));
html.replace(/<(?:script[^>]* src|link[^>]* href)="(\/static\/[^"]+)"/g, (m, u) => { add(u, "a tag"); return m; });
const split = Object.keys(seen).filter((f) => Object.keys(seen[f]).length > 1);
const shared = Object.values(lazy).flat().length - new Set(Object.values(lazy).flat()).size;
console.log((split.length ? "FAIL " : "ok   ") + "every file has one version" + (split.length ? "  -> " + JSON.stringify(split.map((f) => [f, seen[f]])) : ""));
console.log((shared > 0 ? "ok   " : "FAIL ") + "the page has files that more than one group lists (" + shared + ")");
process.exit(split.length || !shared ? 1 : 0);
