/**
 * 오프라인 3D 모델(scripts/nia_3d_studio.html) → 2D 셀셰이드 투명 WebP 스프라이트 추출기.
 *
 *   node scripts/render_nia_3d.mjs
 *
 * 런타임(play.js)에는 Three.js가 전혀 들어가지 않는다.
 * 새 각도·포즈가 필요하면 scripts/nia_3d_studio.html의 POSES에 1줄 추가 후 이 스크립트를 다시 실행하면 된다.
 */
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "..");
const HTML = path.join(ROOT, "scripts", "nia_3d_studio.html");
const TEMP = path.join(ROOT, ".temp", "nia3d");
mkdirSync(TEMP, { recursive: true });

const POSES = ["fist", "screw", "shield", "cannon", "blast", "chop", "grab", "drill"];
const SIZE = 512;

const server = createServer((req, res) => {
  res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  res.end(readFileSync(HTML));
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const httpPort = server.address().port;

const bin = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const port = 9640 + Math.floor(Math.random() * 100);
const child = spawn(bin, [
  "--headless=new",
  "--enable-webgl",
  "--ignore-gpu-blocklist",
  "--use-gl=angle",
  "--use-angle=swiftshader",
  "--enable-unsafe-swiftshader",
  `--remote-debugging-port=${port}`,
  `--user-data-dir=${mkdtempSync(path.join(tmpdir(), "nia3d-"))}`,
  `--window-size=${SIZE},${SIZE}`,
  "--no-sandbox",
  "about:blank",
]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let i = 0; i < 40; i++) {
  try {
    targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    if (targets.length) break;
  } catch {}
  await sleep(100);
}
const ws = new WebSocket((targets.find((t) => t.type === "page") ?? targets[0]).webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let seq = 0;
const pending = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) {
    pending.get(m.id)(m);
    pending.delete(m.id);
  }
});
const send = (method, params = {}) =>
  new Promise((r) => {
    const id = ++seq;
    pending.set(id, r);
    ws.send(JSON.stringify({ id, method, params }));
  });

await send("Page.enable");
await send("Runtime.enable");
await send("Emulation.setDefaultBackgroundColorOverride", { color: { r: 0, g: 0, b: 0, a: 0 } });
await send("Page.navigate", { url: `http://127.0.0.1:${httpPort}/?headless=1&size=${SIZE}` });

for (let i = 0; i < 60; i++) {
  const r = await send("Runtime.evaluate", { expression: "Boolean(window.__ready)", returnByValue: true });
  if (r.result?.result?.value) break;
  await sleep(150);
}

for (const pose of POSES) {
  await send("Runtime.evaluate", { expression: `window.__setPose(${JSON.stringify(pose)})`, returnByValue: true });
  await sleep(120);
  const res = await send("Runtime.evaluate", {
    expression: `document.querySelector("canvas").toDataURL("image/png")`,
    returnByValue: true,
  });
  const dataUrl = res.result?.result?.value;
  if (!dataUrl?.startsWith("data:image/png;base64,")) {
    throw new Error(`Render failed for pose=${pose}`);
  }
  const pngPath = path.join(TEMP, `cut_nia_${pose}.png`);
  writeFileSync(pngPath, Buffer.from(dataUrl.slice(22), "base64"));
  console.log(`Rendered ${pose} -> ${pngPath}`);
}

ws.close();
child.kill();
server.close();
