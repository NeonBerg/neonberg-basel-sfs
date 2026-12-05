// Production-bundle guard, run after `vite build` (part of `npm run build`).
// Fails if dist/ contains mock fixtures, absolute asset paths, dev-only URLs, CDN references,
// external URLs outside a short allow-list of inert namespace/doc strings, source maps, or secret/path markers.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { resolve } from "node:path";

// Optional argument: another build directory (used to prove the guard rejects a mock build).
const DIST = process.argv[2]
  ? resolve(process.argv[2])
  : new URL("../dist/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const files = [];
(function walk(d) {
  for (const f of readdirSync(d)) {
    const p = join(d, f);
    statSync(p).isDirectory() ? walk(p) : files.push(p);
  }
})(DIST);

// Inert strings inside libraries (XML namespaces, error-message doc links). Never fetched at runtime.
const ALLOWED_URL_PREFIXES = [
  "http://www.w3.org/",
  "https://www.w3.org/",
  "https://react.dev/errors/",
  "https://reactjs.org/docs/error-decoder",
  "https://github.com/remarkjs/",
  "https://github.com/micromark/",
  "https://github.com/syntax-tree/",
  "https://github.com/rehypejs/",
  "https://github.com/wooorm/",
  "https://github.com/vfile/",
  "https://github.com/unifiedjs/",
  "https://motion.dev/troubleshooting/",
  "https://tailwindcss.com", // license banner comment in the CSS
  "http://schemas.openxmlformats.org/", // XML namespace identifiers written into exported .xlsx files
];
const FORBIDDEN = [
  [/NEONBERG_SYNTHETIC_MOCK_FIXTURE/, "mock fixtures in production bundle (built with VITE_MOCK=1?)"],
  [/synthetic\/product-sheet/, "mock fixture data in production bundle"],
  [/localhost:8800/, "dev proxy target in bundle"],
  [/fonts\.googleapis|fonts\.gstatic|unpkg\.com|jsdelivr|cdnjs|esm\.sh|skypack/i, "CDN reference"],
  // built from fragments so this file never contains the private path names themselves
  [new RegExp(["SFS_Hack" + "Apertus_Basel", "neonberg" + "-private"].join("|"), "i"), "private dataset/report path"],
  [/LLM_API_KEY|APERTUS_API_KEY|gateway\.keera|Bearer\s+[A-Za-z0-9]|sk-[A-Za-z0-9]{16,}/, "credential marker"],
];

let fail = false;
const report = (f, msg) => {
  console.error(`check-bundle: ${relative(DIST, f)}: ${msg}`);
  fail = true;
};

const html = readFileSync(join(DIST, "index.html"), "utf8");
for (const m of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
  if (!m[1].startsWith("./")) report(join(DIST, "index.html"), `non-relative asset reference ${m[1]}`);
}

const external = new Map();
let bytes = 0;
for (const f of files) {
  bytes += statSync(f).size;
  if (f.endsWith(".map")) report(f, "source map in production bundle");
  if (!/\.(js|css|html|svg|json|txt)$/.test(f)) continue;
  const text = readFileSync(f, "utf8");
  for (const [re, msg] of FORBIDDEN) if (re.test(text)) report(f, msg);
  for (const m of text.matchAll(/https?:\/\/[^\s"'`)<>\\]+/g)) {
    if (!ALLOWED_URL_PREFIXES.some((p) => m[0].startsWith(p))) external.set(m[0], relative(DIST, f));
  }
  if (f.endsWith(".css")) {
    for (const m of text.matchAll(/url\(\s*['"]?(?!data:|\.\/|\.\.\/|#)([^'")]+)/g)) report(f, `non-relative url(${m[1]})`);
  }
}
for (const [u, f] of external) report(join(DIST, f), `external URL ${u}`);

console.log(`check-bundle: ${files.length} files, ${(bytes / 1024).toFixed(0)} KiB in dist/`);
if (fail) {
  console.error("check-bundle: FAILED");
  process.exit(1);
}
console.log("check-bundle: OK (relative assets, no mock data, no CDN/external URLs, no secrets)");
