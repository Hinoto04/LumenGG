/**
 * 카드 연출 스크린샷: 개발 서버의 픽스처 판에 카드를 놓고 실제 재생기로 연출을 돌리며 찍는다.
 *
 *   node scripts/capture_play_fx.mjs <할 일.json> <저장 폴더> [주소=http://localhost:5178] [탭 수=4]
 *
 * 할 일 파일: { cards: {id: 카드 정보}, shots: [{ name, card_id, character: {id, name}, moment, side?, states?, rival_id?, moves?, at? }] }
 * spends: 효과가 없애는 카운터·토큰, hits: 효과가 주는 데미지, moves: 효과가 카드를 옮기는 도착 영역들(발동에 이어 실제로 옮긴다), at: 이 장면만 찍는 때를 바꾼다("hit+180"은 데미지 숫자가 나온 순간부터)
 * 사진 하나는 저장 폴더/<name>.png로, 연출이 처음 그려진 때부터 AT(ms ×1) 시점들을 가로로 이어 붙이기 전의 낱장(-0, -1, -2)이다.
 * 브라우저는 ~/AppData/Local/ms-playwright의 헤드리스 크로미움이나 CHROME 환경 변수를 쓴다.
 */
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import path from "node:path";

const [jobFile, outDir, origin = "http://localhost:5178", tabs = "4"] = process.argv.slice(2);
const job = JSON.parse(readFileSync(jobFile, "utf8"));
mkdirSync(outDir, { recursive: true });

// 화면의 시계(타이머·프레임·CSS 애니메이션)를 통째로 이 배속으로 늦춰, 실제와 같은 타이밍을 또렷이 찍는다
const SPEED = 0.3;
const AT = (process.env.AT ?? "110,270,440").split(",").map(Number);
// 6번째 인자로 화면 크기(예: 1280x720)를 바꿀 수 있다
const [viewW, viewH] = (process.argv[6] ?? "460x800").split("x").map(Number);
const VIEW = { width: viewW, height: viewH };

function browserPath() {
  if (process.env.CHROME) return process.env.CHROME;
  const root = path.join(homedir(), "AppData/Local/ms-playwright");
  for (const dir of existsSync(root) ? readdirSync(root) : []) {
    const file = path.join(root, dir, "chrome-headless-shell-win64/chrome-headless-shell.exe");
    if (existsSync(file)) return file;
  }
  throw new Error("브라우저를 찾지 못했습니다. CHROME 환경 변수에 경로를 주세요.");
}

const port = 9333 + Math.floor(Math.random() * 500);
const child = spawn(browserPath(), [
  `--remote-debugging-port=${port}`,
  `--user-data-dir=${mkdtempSync(path.join(tmpdir(), "fxshot-"))}`,
  "--hide-scrollbars",
  "--mute-audio",
  "--ignore-gpu-blocklist",
  "--use-angle=d3d11",
  "--enable-unsafe-swiftshader",
  "about:blank",
], { stdio: "ignore" });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function api(pathname, method = "GET") {
  for (let i = 0; ; i++) {
    try {
      return await (await fetch(`http://127.0.0.1:${port}${pathname}`, { method })).json();
    } catch (error) {
      if (i > 60) throw error;
      await sleep(150);
    }
  }
}

async function open() {
  const target = await api("/json/new?about:blank", "PUT");
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
  let id = 0;
  const waiting = new Map();
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.id) {
      waiting.get(message.id)?.(message);
      waiting.delete(message.id);
    } else if (message.method === "Runtime.consoleAPICalled" && ["warning", "error"].includes(message.params.type)) {
      const text = message.params.args.map((arg) => arg.value ?? arg.description ?? "").join(" ");
      if (text.includes("[fx]")) warnings.add(text);
    } else if (message.method === "Runtime.exceptionThrown") warnings.add(message.params.exceptionDetails.exception?.description ?? "예외");
  };
  const send = (method, params = {}) => new Promise((resolve) => {
    waiting.set(++id, resolve);
    socket.send(JSON.stringify({ id, method, params }));
  });
  const run = async (expression) => {
    const { result } = await send("Runtime.evaluate", { expression: expression.replaceAll("setTimeout(", "__realTimeout("), awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? "실행 오류");
    return result.result.value;
  };
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { ...VIEW, deviceScaleFactor: 1, mobile: false });
  // 빛 그림(WebGL)·파티클이 처음 그려진 때를 안다
  await send("Page.addScriptToEvaluateOnNewDocument", {
    source: `{
      const real = performance.now.bind(performance), raf = requestAnimationFrame.bind(window), timeout = setTimeout.bind(window);
      let rate = 1, baseReal = real(), base = baseReal;
      const now = () => base + (real() - baseReal) * rate;
      window.__realNow = real;
      window.__realTimeout = timeout;
      window.__setRate = (next) => { base = now(); baseReal = real(); rate = next; };
      performance.now = now;
      window.requestAnimationFrame = (fn) => raf(() => fn(now()));
      window.setTimeout = (fn, ms = 0, ...rest) => timeout(fn, ms / rate, ...rest);
    }
    for (const [proto, key] of [[WebGLRenderingContext.prototype, "drawArrays"], [CanvasRenderingContext2D.prototype, "drawImage"]]) {
      const own = proto[key];
      proto[key] = function (...args) { window.__fxFirst ??= window.__realNow(); return own.apply(this, args); };
    }`,
  });
  // 날아가는 데미지 숫자(anim/stats.ts)가 처음 나온 때를 안다
  await send("Page.addScriptToEvaluateOnNewDocument", {
    source: `new MutationObserver((list) => {
      for (const { addedNodes } of list) for (const node of addedNodes) if (node.classList?.contains("tone-damage")) window.__fxHit ??= window.__realNow();
    }).observe(document, { childList: true, subtree: true });`,
  });
  await send("Page.navigate", { url: `${origin}/?fixtures&capture#step=20&role=p1` });
  for (let i = 0; i < 100; i++) {
    await sleep(200);
    if (await run(`!!(window.__fxCapture && document.querySelector(".battle-zone [data-instance-id]"))`).catch(() => false)) break;
  }
  await run(`window.__cards = ${JSON.stringify(job.cards)}; window.__fxCapture.ready(window.__cards)`);
  await run(`document.head.insertAdjacentHTML("beforeend", "<style>.fx-preview,.fixture-bar{display:none!important}</style>")`);
  await send("Animation.enable");
  await send("Animation.setPlaybackRate", { playbackRate: SPEED });
  await run(`window.__setRate(${SPEED})`);
  return { send, run };
}

const warnings = new Set();
const queue = [...job.shots];
let done = 0;

async function worker() {
  const { send, run } = await open();
  // 첫 장면이 비지 않게, 찍기 전에 한 번 돌려 연출 묶음과 그림을 받아 둔다
  if (job.shots[0]) {
    const { card_id, character, moment, side, states } = job.shots[0];
    await run(`(async () => {
      window.__fxCapture.play({ ...${JSON.stringify({ character, moment, side, states, speed: 1 })}, card: { ...window.__cards[${card_id}], card_id: ${card_id} } });
      await new Promise((r) => setTimeout(r, 4000));
      for (let i = 0; i < 80 && window.__fxFirst == null; i++) { // PC가 바쁘면 묶음을 받는 데 더 걸린다
        if (i % 20 === 19) window.__fxCapture.play({ ...${JSON.stringify({ character, moment, side, states, speed: 1 })}, card: { ...window.__cards[${card_id}], card_id: ${card_id} } });
        await new Promise((r) => setTimeout(r, 200));
      }
    })()`);
  }
  for (let shot = queue.shift(); shot; shot = queue.shift()) {
    const input = { card: { card_id: shot.card_id }, character: shot.character, moment: shot.moment, side: shot.side, states: shot.states, moves: shot.moves, spends: shot.spends, hits: shot.hits, speed: 1 };
    await run(`(async () => {
      const shot = ${JSON.stringify(input)};
      const meta = (id) => ({ ...window.__cards[id], card_id: Number(id) });
      shot.card = meta(shot.card.card_id);
      ${shot.rival_id ? `shot.rival = meta(${shot.rival_id});` : ""}
      window.__fxCapture.play({ ...shot, moment: "none" }); // 판을 먼저 놓고 그림을 받는다
      await new Promise((r) => setTimeout(r, 60));
      await Promise.all([...document.images].filter((i) => !i.complete).map((i) => new Promise((r) => { i.onload = i.onerror = r; setTimeout(r, 2500); })));
      window.__fxFirst = window.__fxHit = undefined;
      window.__fxCapture.play(shot);
    })()`);
    // 처음 그려질 때까지. 아무것도 안 그려지면 판정이 끝날 무렵을 찍는다
    let first = null;
    for (let i = 0; i < 220 && first == null; i++) {
      first = await run(`window.__fxFirst ?? null`);
      if (first == null) await sleep(25);
    }
    if (first == null) warnings.add(`${shot.name}: 아무것도 그려지지 않음`);
    const at = shot.at ?? AT;
    for (let k = 0; k < at.length; k++) {
      const onHit = /^hit\+(\d+)$/.exec(at[k]);
      if (onHit) {
        for (let i = 0; i < 600 && (await run(`window.__fxHit == null`)); i++) await sleep(12);
        if (await run(`window.__fxHit == null`)) warnings.add(`${shot.name}: 데미지 숫자가 나오지 않음`);
        else await run(`new Promise((r) => setTimeout(r, Math.max(0, window.__fxHit + ${Number(onHit[1]) / SPEED} - window.__realNow())))`);
      } else
      if (first != null) await run(`new Promise((r) => setTimeout(r, Math.max(0, window.__fxFirst + ${at[k] / SPEED} - window.__realNow())))`);
      const { result } = await send("Page.captureScreenshot", { format: "jpeg", quality: 88 });
      writeFileSync(path.join(outDir, `${shot.name}-${k}.jpg`), Buffer.from(result.data, "base64"));
    }
    if (++done % 20 === 0) console.log(`${done}/${job.shots.length}`);
  }
}

try {
  await Promise.all(Array.from({ length: Math.min(Number(tabs), job.shots.length) }, worker));
  console.log(`${done}장면`);
  for (const warning of warnings) console.log(`! ${warning}`);
} finally {
  child.kill();
}
