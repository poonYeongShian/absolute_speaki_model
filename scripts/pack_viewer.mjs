// Run with Node after replacing the model or editing scripts/viewer.js:
//   npm install && node scripts/pack_viewer.mjs
// Embeds models/speaki.glb and the bundled viewer into index.html, so the page works offline.
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { build } from "esbuild";

const root = new URL("../", import.meta.url);
const require = createRequire(import.meta.url);
const page = new URL("index.html", root);
const glb = readFileSync(new URL("models/speaki.glb", root));
if (glb.toString("ascii", 0, 4) !== "glTF") throw Error("models/speaki.glb is not a binary glTF");

// Every import of three, including the loaders', must share the WebGPU build's core.
const webgpu = require.resolve("three/webgpu");
const oneThree = { name: "one-three", setup(b) { b.onResolve({ filter: /^three$/ }, () => ({ path: webgpu })); } };
const result = await build({
  entryPoints: [new URL("scripts/viewer.js", root).pathname.replace(/^\/(\w:)/, "$1")],
  bundle: true, minify: true, format: "iife", target: "es2022", write: false, legalComments: "none",
  plugins: [oneThree], logLevel: "warning",
});
const code = result.outputFiles[0].text.replace(/<\/script/gi, "<\\/script");

let html = readFileSync(page, "utf8");
const swap = (pattern, text, what) => {
  if (!pattern.test(html)) throw Error("index.html has no " + what);
  html = html.replace(pattern, () => text);
};
swap(/<script type="application\/octet-stream" id="model">[\s\S]*?<\/script>/,
  '<script type="application/octet-stream" id="model">' + glb.toString("base64") + "</script>", "model block");
html = html.replace(/\n?<script type="application\/octet-stream" id="occlusion">[\s\S]*?<\/script>/, "");
swap(/<script( id="viewer")?>[\s\S]*?<\/script>\s*<\/body>/, '<script id="viewer">' + code + "</script>\n</body>", "viewer script");
writeFileSync(page, html);
console.log(`Packed ${(glb.length / 1e6).toFixed(1)} MB of model and ${(code.length / 1e6).toFixed(2)} MB of viewer into index.html.`);
