// Minimal CDP helper: launch a private headless Chrome and talk to one page.
import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";

export async function launch({ width = 1280, height = 800, profile, headless = true }) {
  mkdirSync(profile, { recursive: true });
  const args = [
    `--remote-debugging-port=9333`, `--user-data-dir=${profile}`, `--window-size=${width},${height}`,
    "--no-first-run", "--no-default-browser-check", "--enable-unsafe-webgpu", "--hide-scrollbars", "--mute-audio",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
  ];
  if (headless) args.push("--headless=new");
  const proc = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", [...args, "about:blank"], { stdio: "ignore" });
  let targets;
  for (let i = 0; i < 60; i++) {
    try { targets = await (await fetch("http://127.0.0.1:9333/json")).json(); if (targets.some(t => t.type === "page")) break; } catch {}
    await new Promise(r => setTimeout(r, 250));
  }
  const page = targets.find(t => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const pending = new Map(), listeners = new Map();
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result); }
    else if (m.method && listeners.has(m.method)) for (const f of listeners.get(m.method)) f(m.params);
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
  const on = (method, f) => { if (!listeners.has(method)) listeners.set(method, []); listeners.get(method).push(f); };
  const evaluate = async expr => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails)); return r.result.value; };
  await send("Page.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  const close = () => { try { ws.close(); } catch {} proc.kill(); };
  return { send, on, evaluate, close };
}
