// Opens a viewer page in headless Chrome, the way a double-clicked file opens, and saves a screenshot.
//   node viewer/check.mjs speaki/index.html shot.png
// Exits 0 only if the model loaded and the Download button's fallback link, used when the
// viewer cannot run, points at a file that exists. Once loaded, the viewer serves the embedded model.
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { launch } from "./cdp.mjs";

const [pagePath, shot] = process.argv.slice(2);
if (!pagePath || !shot) { console.error("usage: node viewer/check.mjs <page.html> <screenshot.png>"); process.exit(1); }
const page = resolve(pagePath);
if (!existsSync(page)) { console.error(pagePath + " not found"); process.exit(1); }

const sleep = ms => new Promise(r => setTimeout(r, ms));
const profile = mkdtempSync(join(tmpdir(), "viewer-check-"));
const c = await launch({ profile });
let ok = false;
try {
  await c.send("Page.navigate", { url: pathToFileURL(page).href });
  let ready;
  for (let i = 0; i < 80 && ready !== "yes" && ready !== "error"; i++) {
    await sleep(250);
    ready = await c.evaluate("document.body?.dataset.ready").catch(() => undefined);
  }
  console.log("READY", ready ?? "timeout");
  const href = readFileSync(page, "utf8").match(/<a id="download"[^>]*\shref="([^"]*)"/)?.[1] ?? "";
  const found = !!href && existsSync(join(dirname(page), href));
  console.log("DOWNLOAD", href || "(none)", found ? "ok" : "missing");
  await sleep(500);
  const { data } = await c.send("Page.captureScreenshot", { format: "png" });
  writeFileSync(shot, Buffer.from(data, "base64"));
  ok = ready === "yes" && found;
} finally {
  c.close();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch {}
}
process.exit(ok ? 0 : 1);
