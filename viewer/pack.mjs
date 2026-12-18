// Packs one character's viewer page so it works offline: embeds <name>/models/<name>.glb and the bundled
// viewer into <name>/index.html. Run from the top folder after replacing the model or editing viewer/viewer.js:
//   npm install && npm run pack -- speaki
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { build } from "esbuild";

const name = process.argv[2];
if (!/^[a-z0-9-]+$/i.test(name ?? "")) {
  console.error("usage: npm run pack -- <character>   (a folder name, such as speaki)");
  process.exit(1);
}
const root = new URL("../", import.meta.url);
const require = createRequire(import.meta.url);
const pageName = `${name}/index.html`, glbName = `${name}/models/${name}.glb`;
const page = new URL(pageName, root), glbFile = new URL(glbName, root);
const missing = [[glbFile, glbName + " not found: export the character's model there first."],
  [page, pageName + ' not found: copy another character\'s page there first. See "Adding a character" in README.md.']];
for (const [file, message] of missing) if (!existsSync(file)) { console.error(message); process.exit(1); }
const glb = readFileSync(glbFile);
if (glb.toString("ascii", 0, 4) !== "glTF") throw Error(glbName + " is not a binary glTF");

// Every import of three, including the loaders', must share the WebGPU build's core.
const webgpu = require.resolve("three/webgpu");
const oneThree = { name: "one-three", setup(b) { b.onResolve({ filter: /^three$/ }, () => ({ path: webgpu })); } };
const result = await build({
  entryPoints: [new URL("viewer/viewer.js", root).pathname.replace(/^\/(\w:)/, "$1")],
  bundle: true, minify: true, format: "iife", target: "es2022", write: false, legalComments: "none",
  plugins: [oneThree], logLevel: "warning",
});
const code = result.outputFiles[0].text.replace(/<\/script/gi, "<\\/script");

let html = readFileSync(page, "utf8");
const swap = (pattern, text, what) => {
  if (!pattern.test(html)) throw Error(pageName + " has no " + what);
  html = html.replace(pattern, () => text);
};
swap(/<script type="application\/octet-stream" id="model">[\s\S]*?<\/script>/,
  '<script type="application/octet-stream" id="model">' + glb.toString("base64") + "</script>", "model block");
html = html.replace(/\n?<script type="application\/octet-stream" id="occlusion">[\s\S]*?<\/script>/, "");
swap(/<script( id="viewer")?>[\s\S]*?<\/script>\s*<\/body>/, '<script id="viewer">' + code + "</script>\n</body>", "viewer script");
writeFileSync(page, html);
console.log(`Packed ${(glb.length / 1e6).toFixed(1)} MB of model and ${(code.length / 1e6).toFixed(2)} MB of viewer into ${pageName}.`);
