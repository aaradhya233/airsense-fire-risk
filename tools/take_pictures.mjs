/* Photographs the running app for the README, with a local Chrome and no extra packages.

     python app.py                      (in one terminal)
     node tools/take_pictures.mjs       (Node 22 or newer; set CHROME if it is somewhere else)

   Writes docs/app_*.jpg and docs/frames/*.png (joined into docs/week.gif by tools/make_figures.py). */
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const URL_ = process.env.APP ?? "http://localhost:7860/";
const PORT = 9333, only = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), "airsense-"));
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, "--hide-scrollbars", "--no-first-run", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page;
for (let i = 0; i < 40 && !page; i++) {
  await sleep(250);
  page = await fetch(`http://127.0.0.1:${PORT}/json`).then((r) => r.json()).then((l) => l.find((t) => t.type === "page")).catch(() => null);
}
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0;
const waiting = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id) { waiting.get(m.id)?.(m); waiting.delete(m.id); } };
const send = (method, params = {}) => new Promise((r) => { waiting.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const run = async (code) => {
  const r = await send("Runtime.evaluate", { expression: `(async()=>{${code}})()`, awaitPromise: true, returnByValue: true });
  if (r.result.exceptionDetails) throw new Error(r.result.exceptionDetails.exception.description);
  return r.result.result.value;
};
/* wait until two pictures in a row are the same, apart from the slow glow of the fires */
async function settle(least = 1500, most = 15000) {
  await sleep(least);
  const small = async () => (await send("Page.captureScreenshot", { format: "jpeg", quality: 20 })).result.data.length;
  const until = Date.now() + most;
  for (let last = await small(); Date.now() < until;) {
    await sleep(700);
    const now = await small();
    if (Math.abs(now - last) < last * 0.004) return;
    last = now;
  }
}
async function open(width, height, scale, mobile = false) {
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile });
  await send("Page.navigate", { url: URL_ });
  await sleep(1500);
  await run(`for (let i = 0; i < 100 && !document.querySelector(".day .n i"); i++) await new Promise(r => setTimeout(r, 200));`);
  await settle(3000);
}
async function save(name, format = "jpeg") {
  const r = await send("Page.captureScreenshot", format === "png" ? { format } : { format, quality: 88 });
  writeFileSync(`docs/${name}`, Buffer.from(r.result.data, "base64"));
  console.log(name);
}
const click = (sel) => run(`document.querySelector(${JSON.stringify(sel)}).click();`);
/* yesterday: the newest day that all satellites have seen */
const yesterday = () => run(`const d = [...document.querySelectorAll(".day:not(.ahead)")]; d[d.length - 2].click();`);
const want = (name) => !only.length || only.includes(name);

await send("Page.enable");
try {
  if (want("photo")) { await open(1360, 850, 1.5); await yesterday(); await click("#b-sat"); await settle(3000); await save("app_photo.jpg"); }
  if (want("weather")) { await open(1360, 850, 1.5); await yesterday(); await settle(); await save("app_weather.jpg"); }
  if (want("3d")) { await open(1360, 850, 1.5); await yesterday(); await click("#b-tilt"); await settle(4000, 25000); await save("app_3d.jpg"); }
  if (want("steady")) { await open(1360, 850, 1.5); await click("#k-steady"); await settle(3000); await save("app_steady.jpg"); }
  if (want("place")) {
    await open(1360, 850, 1.5);
    await run(`const q = document.querySelector("#q"); q.value = "Kaziranga"; q.dispatchEvent(new Event("input")); for (let i = 0; i < 40 && !document.querySelector("#hits button"); i++) await new Promise(r => setTimeout(r, 200)); document.querySelector("#hits button").click();`);
    await settle(4000); await save("app_place.jpg");
  }
  if (want("phone")) { await open(390, 844, 2, true); await yesterday(); await settle(); await save("app_phone.jpg"); await click("#b-sat"); await settle(3000); await save("app_phone_photo.jpg"); }
  if (want("week")) {
    mkdirSync("docs/frames", { recursive: true });
    await open(1200, 750, 1);
    const n = await run(`return document.querySelectorAll(".day").length;`);
    for (let i = 0; i < n; i++) { await run(`document.querySelectorAll(".day")[${i}].click(); document.activeElement.blur();`); await settle(900, 6000); await save(`frames/${String(i).padStart(2, "0")}.png`, "png"); }
  }
} finally {
  await send("Browser.close").catch(() => {});
  chrome.kill();
  await sleep(800);
  try { rmSync(profile, { recursive: true, force: true }); } catch { /* Windows may still hold the folder */ }
}
process.exit(0);
