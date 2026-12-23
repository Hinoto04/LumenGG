/**
 * 캔버스 파티클: 불티, 불꽃, 얼음 조각, 눈송이, 깃털, 빛 고리, 별빛 같은 작은 알갱이를 실제로 뿌린다.
 *
 * 화면 전체를 덮는 캔버스 하나(pointer-events 없음)에 그리고, 알갱이가 남아 있을 때만 프레임을 돈다.
 * 빛 알갱이(glow·spark·star·ring)는 'lighter'로 더해 겹칠수록 밝아지고, 조각·깃털·연기는 보통 합성이다.
 * 크기·속도의 단위는 vmin(화면 짧은 변의 1%)이라 화면 크기와 상관없이 같은 느낌이다.
 *
 *   burst("impact", x, y)                       // 한 점에서 터진다
 *   burst("ice", x, y, { scale: 1.6, hue: 195 }) // 크기·색 바꾸기
 *   along("beam", a, b)                          // 선을 따라 뿌린다
 *   const stop = stream(() => points, "ember", 3) // 계속 피어오른다(초당 점마다 3개)
 *   missile(a, b, { onHit })                     // 연기 꼬리를 끌며 휘어 날아가 터진다
 *   snowstorm(1800)                              // 화면을 쓸고 지나가는 눈보라
 *   bolt(a, b)                                   // 번개가 내리꽂힌다
 */

type Rgb = [number, number, number];
type Shape = "fire" | "glow" | "spark" | "shard" | "flake" | "ring" | "star" | "feather" | "smoke" | "dot" | "note" | "heart" | "card";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  /** 아래로 당기는 힘(px/s²), 음수면 떠오른다 */
  g: number;
  /** 초당 속도 감쇠(클수록 빨리 멈춘다) */
  drag: number;
  life: number;
  age: number;
  size0: number;
  size1: number;
  rot: number;
  vrot: number;
  shape: Shape;
  c0: Rgb;
  c1: Rgb;
  alpha: number;
  /** 좌우로 흔들리는 폭(px)·빠르기 */
  wobble: number;
  wobbleHz: number;
  phase: number;
  /** spark 꼬리 길이(속도 × 초) */
  trail: number;
  /** 시간 배속 */
  ts: number;
  delay: number;
}

export interface EmitOptions {
  /** 크기·속도 배율 */
  scale?: number;
  /** 개수 배율 */
  amount?: number;
  /** 색상각(도). 주면 프리셋의 색 대신 이 색으로 물든다 */
  hue?: number;
  /** 이 색으로 물든다(hue보다 먼저). 흰빛·은빛처럼 색상각으로 못 적는 색에 쓴다 */
  color?: Rgb;
  /** 뿜는 방향(도, 0 = 오른쪽, 90 = 아래). 없으면 사방 */
  angle?: number;
  /** 방향 주위로 퍼지는 각(도) */
  spread?: number;
  /** 재생 배속(빨리 감기면 알갱이도 빨리 사라진다) */
  speed?: number;
  /** 시작을 늦춘다(ms, ×1) */
  delay?: number;
}

const MAX_PARTICLES = 2600;
const particles: Particle[] = [];
let canvas: HTMLCanvasElement | null = null;
let ctx: CanvasRenderingContext2D | null = null;
let frame = 0;
let last = 0;
let dpr = 1;

const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const unit = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const rand = (a: number, b: number) => a + Math.random() * (b - a);
const pick = <T,>(items: T[]) => items[Math.floor(Math.random() * items.length)];
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

function hsl(h: number, s: number, l: number): Rgb {
  const k = (n: number) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [Math.round(f(0) * 255), Math.round(f(8) * 255), Math.round(f(4) * 255)];
}

// ---------------------------------------------------------------------------- 캔버스

function surface(): CanvasRenderingContext2D | null {
  if (typeof document === "undefined") return null;
  if (canvas?.isConnected && ctx) return ctx;
  canvas = document.createElement("canvas");
  canvas.className = "fx-particles";
  canvas.setAttribute("aria-hidden", "true");
  document.body.appendChild(canvas);
  ctx = canvas.getContext("2d");
  fit();
  window.addEventListener("resize", fit);
  return ctx;
}

function fit() {
  if (!canvas) return;
  dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(window.innerWidth * dpr);
  canvas.height = Math.round(window.innerHeight * dpr);
}

/** 색마다 한 번 만들어 두는 부드러운 빛 알갱이 그림 */
const glowCache = new Map<string, HTMLCanvasElement>();
function glowSprite(c: Rgb, soft = false): HTMLCanvasElement {
  const key = `${c[0] >> 3},${c[1] >> 3},${c[2] >> 3},${soft ? 1 : 0}`;
  const found = glowCache.get(key);
  if (found) return found;
  const size = 64;
  const sprite = document.createElement("canvas");
  sprite.width = sprite.height = size;
  const g = sprite.getContext("2d")!;
  const gradient = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  const [r, gg, b] = c;
  if (soft) {
    gradient.addColorStop(0, `rgba(${r},${gg},${b},0.55)`);
    gradient.addColorStop(0.5, `rgba(${r},${gg},${b},0.22)`);
    gradient.addColorStop(1, `rgba(${r},${gg},${b},0)`);
  } else {
    gradient.addColorStop(0, `rgba(255,255,255,1)`);
    gradient.addColorStop(0.18, `rgba(${r},${gg},${b},0.95)`);
    gradient.addColorStop(0.45, `rgba(${r},${gg},${b},0.35)`);
    gradient.addColorStop(1, `rgba(${r},${gg},${b},0)`);
  }
  g.fillStyle = gradient;
  g.fillRect(0, 0, size, size);
  if (glowCache.size > 256) glowCache.clear();
  glowCache.set(key, sprite);
  return sprite;
}

/** 충격파: 바깥 가장자리가 밝고 안쪽으로 옅게 번지며, 둘레가 고르지 않다 */
function waveSprite(c: Rgb): HTMLCanvasElement {
  const key = `w${c[0] >> 4},${c[1] >> 4},${c[2] >> 4}`;
  const found = glowCache.get(key);
  if (found) return found;
  const size = 256;
  const half = size / 2;
  const sprite = document.createElement("canvas");
  sprite.width = sprite.height = size;
  const g = sprite.getContext("2d")!;
  const [r, gg, b] = c;
  const gradient = g.createRadialGradient(half, half, half * 0.35, half, half, half);
  gradient.addColorStop(0, `rgba(${r},${gg},${b},0)`);
  gradient.addColorStop(0.62, `rgba(${r},${gg},${b},0.16)`);
  gradient.addColorStop(0.83, `rgba(${r},${gg},${b},0.6)`);
  gradient.addColorStop(0.88, `rgba(${(r + 255) >> 1},${(gg + 255) >> 1},${(b + 255) >> 1},0.85)`);
  gradient.addColorStop(0.925, `rgba(${r},${gg},${b},0.5)`);
  gradient.addColorStop(1, `rgba(${r},${gg},${b},0)`);
  g.fillStyle = gradient;
  g.fillRect(0, 0, size, size);
  // 둘레를 고르지 않게 깎는다
  g.globalCompositeOperation = "destination-out";
  for (let i = 0; i < 46; i++) {
    const a = Math.random() * Math.PI * 2;
    const d = half * (0.7 + Math.random() * 0.36);
    const w = half * (0.06 + Math.random() * 0.2);
    const hole = g.createRadialGradient(half + Math.cos(a) * d, half + Math.sin(a) * d, 0, half + Math.cos(a) * d, half + Math.sin(a) * d, w);
    hole.addColorStop(0, `rgba(0,0,0,${0.25 + Math.random() * 0.45})`);
    hole.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = hole;
    g.fillRect(0, 0, size, size);
  }
  glowCache.set(key, sprite);
  return sprite;
}

function start() {
  if (frame) return;
  last = performance.now();
  frame = requestAnimationFrame(tick);
}

/** 파티클 시간 배율(역경직 0, 슬로 모션 0.3 등). anim/timeWarp.ts가 바꾼다 */
let timeScale = 1;
export function setParticleTimeScale(scale: number) {
  timeScale = Math.max(0, scale);
}

function tick(now: number) {
  frame = 0;
  const g = ctx;
  if (!g || !canvas) return;
  const dt = Math.min(0.05, (now - last) / 1000) * timeScale;
  last = now;
  emitStreams(dt);
  stepMissiles(dt);
  stepBolts(dt);
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.clearRect(0, 0, canvas.width, canvas.height);
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  // 보통 합성(조각·깃털·연기)을 먼저, 빛은 그 위에 더한다
  for (const additive of [false, true]) {
    g.globalCompositeOperation = additive ? "lighter" : "source-over";
    for (const p of particles) {
      if (p.delay > 0 || isAdditive(p.shape) !== additive) continue;
      draw(g, p);
    }
    if (additive) {
      drawMissiles(g);
      drawBolts(g);
    }
  }
  g.globalCompositeOperation = "source-over";
  g.globalAlpha = 1;
  // 움직이고 다 된 것은 버린다
  let write = 0;
  for (const p of particles) {
    const step = dt * p.ts;
    if (p.delay > 0) {
      p.delay -= step;
      particles[write++] = p;
      continue;
    }
    p.age += step;
    if (p.age >= p.life) continue;
    const damp = Math.exp(-p.drag * step);
    p.vx *= damp;
    p.vy = p.vy * damp + p.g * step;
    p.x += p.vx * step;
    p.y += p.vy * step;
    p.rot += p.vrot * step;
    particles[write++] = p;
  }
  particles.length = write;
  if (frame) return;
  if (particles.length || streams.size || missiles.length || bolts.length) frame = requestAnimationFrame(tick);
  else g.clearRect(0, 0, canvas.width, canvas.height);
}

const isAdditive = (shape: Shape) => shape !== "shard" && shape !== "feather" && shape !== "smoke" && shape !== "dot";

function draw(g: CanvasRenderingContext2D, p: Particle) {
  const t = p.age / p.life;
  const fadeIn = Math.min(1, t / 0.08);
  const fadeOut = p.shape === "ring" ? (1 - t) ** 1.6 : Math.min(1, (1 - t) / 0.45);
  const alpha = p.alpha * fadeIn * fadeOut;
  if (alpha <= 0.01) return;
  const size = mix(p.size0, p.size1, t);
  const c: Rgb = [mix(p.c0[0], p.c1[0], t) | 0, mix(p.c0[1], p.c1[1], t) | 0, mix(p.c0[2], p.c1[2], t) | 0];
  const x = p.x + (p.wobble ? Math.sin(p.phase + p.age * p.wobbleHz * Math.PI * 2) * p.wobble : 0);
  const y = p.y;
  g.globalAlpha = alpha;
  switch (p.shape) {
    case "fire": {
      // 흰 심 없는 부드러운 빛: 여럿이 겹쳐(더하기) 이어진 불길이 된다
      const sprite = glowSprite(c, true);
      g.drawImage(sprite, x - size, y - size, size * 2, size * 2);
      break;
    }
    case "glow":
    case "smoke": {
      const sprite = glowSprite(c, p.shape === "smoke");
      g.drawImage(sprite, x - size, y - size, size * 2, size * 2);
      break;
    }
    case "spark": {
      // 꼬리는 머리에서 멀수록 옅어진다
      const tx = x - p.vx * p.trail;
      const ty = y - p.vy * p.trail;
      // 머리는 밝고 꼬리로 갈수록 가늘어지는 빛줄기(끝에 점을 찍으면 핀처럼 보인다)
      const length = Math.hypot(x - tx, y - ty) || 1;
      const nx = ((ty - y) / length) * size * 0.62;
      const ny = ((x - tx) / length) * size * 0.62;
      const line = g.createLinearGradient(x, y, tx, ty);
      line.addColorStop(0, "rgba(255,255,255,0.95)");
      line.addColorStop(0.22, `rgba(${c[0]},${c[1]},${c[2]},0.95)`);
      line.addColorStop(1, `rgba(${c[0]},${c[1]},${c[2]},0)`);
      g.fillStyle = line;
      g.beginPath();
      g.moveTo(x + ((x - tx) / length) * size * 0.9, y + ((y - ty) / length) * size * 0.9);
      g.lineTo(x + nx, y + ny);
      g.lineTo(tx, ty);
      g.lineTo(x - nx, y - ny);
      g.closePath();
      g.fill();
      break;
    }
    case "ring": {
      // 선이 아니라 안쪽으로 번지는 충격파. 퍼질수록 얇아진다
      const sprite = waveSprite(c);
      const r = size * 1.12;
      g.drawImage(sprite, x - r, y - r, r * 2, r * 2);
      break;
    }
    case "star": {
      g.save();
      g.translate(x, y);
      g.rotate(p.rot);
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.beginPath();
      for (let i = 0; i < 8; i++) {
        const r = i % 2 ? size * 0.16 : size;
        const a = (i * Math.PI) / 4;
        g.lineTo(Math.cos(a) * r, Math.sin(a) * r);
      }
      g.closePath();
      g.fill();
      g.restore();
      const sprite = glowSprite(c);
      g.globalAlpha = alpha * 0.6;
      g.drawImage(sprite, x - size * 0.6, y - size * 0.6, size * 1.2, size * 1.2);
      break;
    }
    case "shard": {
      g.save();
      g.translate(x, y);
      g.rotate(p.rot);
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.beginPath();
      g.moveTo(size, 0);
      g.lineTo(-size * 0.5, size * 0.42);
      g.lineTo(-size * 0.7, -size * 0.3);
      g.closePath();
      g.fill();
      g.strokeStyle = "rgba(255,255,255,0.85)";
      g.lineWidth = Math.max(0.6, size * 0.12);
      g.stroke();
      g.restore();
      break;
    }
    case "flake": {
      g.save();
      g.translate(x, y);
      g.rotate(p.rot);
      g.strokeStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.lineWidth = Math.max(0.8, size * 0.14);
      g.lineCap = "round";
      g.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = (i * Math.PI) / 3;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        g.moveTo(0, 0);
        g.lineTo(ca * size, sa * size);
        // 가지
        const bx = ca * size * 0.55;
        const by = sa * size * 0.55;
        for (const s of [-1, 1]) {
          const b = a + s * 0.7;
          g.moveTo(bx, by);
          g.lineTo(bx + Math.cos(b) * size * 0.3, by + Math.sin(b) * size * 0.3);
        }
      }
      g.stroke();
      g.restore();
      break;
    }
    case "feather": {
      g.save();
      g.translate(x, y);
      g.rotate(p.rot + Math.sin(p.phase + p.age * 3) * 0.5);
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.beginPath();
      g.ellipse(0, 0, size, size * 0.28, 0, 0, Math.PI * 2);
      g.fill();
      // 깃대: 밝은 깃털은 흰 줄, 검은 깃털은 은빛 줄
      g.strokeStyle = c[0] + c[1] + c[2] < 200 ? "rgba(170,160,200,0.7)" : "rgba(255,255,255,0.8)";
      g.lineWidth = Math.max(0.5, size * 0.06);
      g.beginPath();
      g.moveTo(-size * 1.15, 0);
      g.lineTo(size * 0.9, 0);
      g.stroke();
      g.restore();
      break;
    }
    case "dot": {
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.beginPath();
      g.arc(x, y, size, 0, Math.PI * 2);
      g.fill();
      break;
    }
    case "note": {
      // 음표(♪): 기울어진 동그란 머리, 기둥, 깃발. 살짝 흔들리며 떠오른다
      g.save();
      g.translate(x, y);
      g.rotate(Math.sin(p.phase + p.age * 4) * 0.25);
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.strokeStyle = g.fillStyle;
      g.beginPath();
      g.ellipse(0, size * 0.55, size * 0.42, size * 0.3, -0.45, 0, Math.PI * 2);
      g.fill();
      g.lineWidth = Math.max(0.8, size * 0.13);
      g.lineCap = "round";
      g.beginPath();
      g.moveTo(size * 0.36, size * 0.5);
      g.lineTo(size * 0.36, -size * 0.85);
      g.quadraticCurveTo(size * 0.9, -size * 0.55, size * 0.75, -size * 0.1);
      g.stroke();
      g.restore();
      const sprite = glowSprite(c);
      g.globalAlpha = alpha * 0.5;
      g.drawImage(sprite, x - size, y - size, size * 2, size * 2);
      break;
    }
    case "card": {
      // 빈 카드 조각(키스 예고장): 뒤집히듯 가로로 줄었다 늘며 팔랑인다
      g.save();
      g.translate(x, y);
      g.rotate(p.rot);
      g.scale(Math.cos(p.phase + p.age * 5), 1);
      g.fillStyle = `rgba(${c[0]},${c[1]},${c[2]},0.35)`;
      g.strokeStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.lineWidth = Math.max(0.6, size * 0.1);
      g.beginPath();
      g.roundRect(-size * 0.5, -size * 0.72, size, size * 1.44, size * 0.12);
      g.fill();
      g.stroke();
      g.restore();
      break;
    }
    case "heart": {
      g.save();
      g.translate(x, y);
      g.rotate(Math.sin(p.phase + p.age * 2.5) * 0.3);
      g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      g.beginPath();
      g.moveTo(0, size * 0.75);
      g.bezierCurveTo(-size * 1.1, 0, -size * 0.55, -size * 0.85, 0, -size * 0.3);
      g.bezierCurveTo(size * 0.55, -size * 0.85, size * 1.1, 0, 0, size * 0.75);
      g.fill();
      g.restore();
      const sprite = glowSprite(c);
      g.globalAlpha = alpha * 0.45;
      g.drawImage(sprite, x - size, y - size, size * 2, size * 2);
      break;
    }
  }
}

// ---------------------------------------------------------------------------- 뿌리기

export interface Spec {
  shape: Shape;
  count: number;
  /** 속도(vmin/s) 범위 */
  speed: [number, number];
  life: [number, number];
  /** 크기(vmin) 시작·끝 */
  size: [number, number];
  sizeEnd?: [number, number];
  colors: [Rgb, Rgb][];
  /** 중력(vmin/s²) */
  g?: number;
  drag?: number;
  alpha?: number;
  /** 시작 위치를 흩는 반지름(vmin) */
  jitter?: number;
  wobble?: number;
  spin?: number;
  trail?: number;
  /** 이 방향(도)으로만. 없으면 옵션의 angle, 그것도 없으면 사방 */
  angle?: number;
  spread?: number;
  /** 안쪽으로 모여든다(바깥 반지름에서 출발) */
  implode?: boolean;
  /** 늦게 나오는 범위(초) */
  stagger?: number;
}

const WHITE: Rgb = [255, 255, 255];
const FIRE_HOT: Rgb = [255, 236, 170];
const FIRE: Rgb = [255, 140, 40];
const FIRE_DEEP: Rgb = [230, 40, 10];
const SMOKE: Rgb = [40, 30, 30];
const ICE: Rgb = [170, 230, 255];
const ICE_DEEP: Rgb = [70, 150, 255];
const GOLD: Rgb = [255, 215, 110];

const PRESETS: Record<string, Spec[]> = {
  /** 맞는 순간: 섬광, 퍼지는 고리, 튀는 불티, 남아 떠오르는 잔불 */
  impact: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.2], size: [6, 7], sizeEnd: [16, 18], colors: [[WHITE, FIRE]], alpha: 0.9 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.32, 0.36], size: [2, 2], sizeEnd: [13, 15], colors: [[FIRE_HOT, FIRE]], alpha: 0.8 },
    { shape: "spark", count: 22, speed: [45, 120], life: [0.22, 0.5], size: [0.35, 0.6], colors: [[FIRE_HOT, FIRE], [WHITE, FIRE_HOT]], g: 60, drag: 3.2, trail: 0.035 },
    { shape: "glow", count: 8, speed: [8, 26], life: [0.5, 0.95], size: [0.9, 1.5], sizeEnd: [0.2, 0.4], colors: [[FIRE_HOT, FIRE_DEEP]], g: -14, drag: 2, wobble: 0.6 },
  ],
  /** 맞부딪침: 희고 푸른 불꽃이 양쪽으로 크게 튄다 */
  clash: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.24], size: [8, 9], sizeEnd: [22, 24], colors: [[WHITE, [120, 190, 255]]], alpha: 1 },
    { shape: "ring", count: 2, speed: [0, 0], life: [0.3, 0.45], size: [2, 3], sizeEnd: [16, 22], colors: [[WHITE, [120, 190, 255]]], alpha: 0.8 },
    { shape: "spark", count: 36, speed: [60, 150], life: [0.25, 0.55], size: [0.35, 0.65], colors: [[WHITE, [130, 200, 255]], [WHITE, FIRE_HOT]], g: 50, drag: 3, trail: 0.04 },
  ],
  /** 막아 냄: 푸른 방패 고리와 짧은 불티 */
  guard: [
    { shape: "ring", count: 2, speed: [0, 0], life: [0.32, 0.42], size: [5, 6], sizeEnd: [12, 15], colors: [[[200, 240, 255], ICE_DEEP]], alpha: 0.9 },
    { shape: "spark", count: 14, speed: [30, 70], life: [0.2, 0.38], size: [0.3, 0.5], colors: [[WHITE, ICE]], drag: 4, trail: 0.03 },
  ],
  /** 피해 숫자가 날아가며 남기는 붉은 부스러기 */
  wound: [
    { shape: "spark", count: 9, speed: [25, 70], life: [0.25, 0.5], size: [0.3, 0.5], colors: [[[255, 220, 200], [255, 50, 40]]], g: 50, drag: 3, trail: 0.03 },
    { shape: "glow", count: 4, speed: [5, 16], life: [0.4, 0.7], size: [0.8, 1.3], sizeEnd: [0.2, 0.3], colors: [[[255, 140, 120], [200, 20, 20]]], g: -8, drag: 2 },
  ],
  /** 체력이 닳는 자리(초상) */
  drain: [
    { shape: "ring", count: 1, speed: [0, 0], life: [0.3, 0.32], size: [1.5, 1.5], sizeEnd: [7, 8], colors: [[[255, 170, 150], [255, 40, 40]]], alpha: 0.8 },
    { shape: "spark", count: 12, speed: [20, 55], life: [0.25, 0.45], size: [0.25, 0.45], colors: [[[255, 200, 180], [255, 50, 40]]], g: 40, drag: 3, trail: 0.03 },
  ],
  /** 회복: 초록 빛 알갱이와 별이 떠오른다 */
  heal: [
    { shape: "glow", count: 12, speed: [4, 14], life: [0.7, 1.2], size: [0.7, 1.3], sizeEnd: [0.2, 0.4], colors: [[[220, 255, 220], [60, 220, 110]]], g: -22, drag: 1.5, jitter: 3, wobble: 0.8, angle: -90, spread: 120 },
    { shape: "star", count: 4, speed: [6, 14], life: [0.6, 1], size: [1, 1.6], sizeEnd: [0.2, 0.4], colors: [[WHITE, [90, 230, 140]]], g: -12, drag: 2, jitter: 2.5, spin: 2 },
  ],
  /** FP: 푸른 별빛 */
  fp: [
    { shape: "star", count: 6, speed: [8, 22], life: [0.4, 0.75], size: [0.8, 1.4], sizeEnd: [0.2, 0.3], colors: [[WHITE, [90, 170, 255]]], drag: 3, spin: 3 },
    { shape: "glow", count: 5, speed: [6, 18], life: [0.4, 0.7], size: [0.6, 1], sizeEnd: [0.1, 0.2], colors: [[[200, 230, 255], [60, 120, 255]]], drag: 2.5 },
  ],
  /** 잔불 하나(불씨 위로 피어오름) */
  ember: [
    { shape: "glow", count: 1, speed: [2, 6], life: [0.9, 1.6], size: [0.35, 0.7], sizeEnd: [0.05, 0.15], colors: [[FIRE_HOT, FIRE_DEEP]], g: -16, drag: 1.2, wobble: 0.7, angle: -90, spread: 50, jitter: 0.6 },
  ],
  /** 불길: 위로 솟는 불꽃 덩어리와 연기 */
  fire: [
    { shape: "glow", count: 26, speed: [6, 18], life: [0.45, 0.85], size: [2, 3.4], sizeEnd: [0.4, 0.8], colors: [[FIRE_HOT, FIRE_DEEP], [FIRE, FIRE_DEEP]], g: -40, drag: 2, jitter: 2.2, wobble: 0.6 },
    { shape: "smoke", count: 6, speed: [4, 9], life: [0.9, 1.4], size: [2.5, 3.5], sizeEnd: [6, 8], colors: [[SMOKE, [20, 15, 15]]], g: -14, drag: 1.4, jitter: 2, alpha: 0.6 },
    { shape: "glow", count: 10, speed: [10, 30], life: [0.8, 1.4], size: [0.3, 0.55], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -18, drag: 1.4, wobble: 0.8 },
  ],
  /** 대폭발: 섬광, 이중 충격파, 사방의 불티, 불덩이, 연기, 오래 남는 잔불 */
  explosion: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.28, 0.3], size: [12, 12], sizeEnd: [34, 36], colors: [[WHITE, FIRE]], alpha: 1 },
    { shape: "ring", count: 2, speed: [0, 0], life: [0.45, 0.65], size: [3, 4], sizeEnd: [28, 38], colors: [[FIRE_HOT, FIRE_DEEP]], alpha: 0.85 },
    { shape: "spark", count: 70, speed: [50, 140], life: [0.35, 0.8], size: [0.4, 0.75], colors: [[FIRE_HOT, FIRE], [WHITE, FIRE_HOT]], g: 45, drag: 3.2, trail: 0.06 },
    { shape: "glow", count: 46, speed: [20, 70], life: [0.5, 1], size: [2.4, 4.2], sizeEnd: [0.6, 1.2], colors: [[FIRE_HOT, FIRE_DEEP], [FIRE, FIRE_DEEP]], g: -22, drag: 2.6 },
    { shape: "smoke", count: 14, speed: [10, 28], life: [1.1, 1.8], size: [3, 4], sizeEnd: [9, 12], colors: [[SMOKE, [15, 10, 10]]], g: -10, drag: 1.8, alpha: 0.65, stagger: 0.12 },
    { shape: "glow", count: 26, speed: [10, 40], life: [1.2, 2.2], size: [0.3, 0.6], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -14, drag: 1.2, wobble: 1, stagger: 0.25 },
  ],
  /** 얼음이 깨짐: 조각이 튀어 떨어지고 냉기·눈송이가 번진다 */
  ice: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [6, 7], sizeEnd: [16, 18], colors: [[WHITE, ICE]], alpha: 0.9 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.42], size: [2, 2], sizeEnd: [16, 17], colors: [[WHITE, ICE_DEEP]], alpha: 0.85 },
    { shape: "shard", count: 22, speed: [30, 85], life: [0.6, 1.1], size: [0.7, 1.6], colors: [[[235, 250, 255], [120, 190, 240]]], g: 110, drag: 1.4, spin: 9, alpha: 0.95 },
    { shape: "smoke", count: 10, speed: [6, 18], life: [0.9, 1.4], size: [2, 3], sizeEnd: [5, 7], colors: [[[190, 235, 255], [120, 190, 255]]], drag: 1.6, alpha: 0.5 },
    { shape: "flake", count: 10, speed: [10, 30], life: [0.9, 1.5], size: [0.6, 1.1], colors: [[WHITE, ICE]], g: 14, drag: 1.8, spin: 2, wobble: 0.8 },
  ],
  /** 깃털 베기: 깃털이 흩날리고 바람 줄기 */
  feather: [
    { shape: "feather", count: 8, speed: [14, 40], life: [0.8, 1.3], size: [0.9, 1.5], colors: [[[240, 248, 255], [170, 200, 240]]], g: 22, drag: 2.4, spin: 3, wobble: 0.6, alpha: 0.95 },
    { shape: "spark", count: 12, speed: [50, 110], life: [0.18, 0.32], size: [0.2, 0.35], colors: [[WHITE, [150, 200, 255]]], drag: 4, trail: 0.05 },
  ],
  /** 쇠붙이 불꽃(스핀 드릴): 노란 불티가 길게 튀어 떨어진다 */
  metal: [
    { shape: "spark", count: 24, speed: [60, 140], life: [0.3, 0.7], size: [0.3, 0.55], colors: [[WHITE, [255, 200, 80]], [[255, 250, 210], [255, 130, 30]]], g: 160, drag: 1.6, trail: 0.05 },
    { shape: "glow", count: 1, speed: [0, 0], life: [0.12, 0.14], size: [4, 4], sizeEnd: [9, 10], colors: [[WHITE, [255, 200, 90]]], alpha: 0.9 },
  ],
  /** 빔이 지나가며 흩뿌리는 불꽃(방향이 있다) */
  beam: [
    { shape: "spark", count: 3, speed: [40, 110], life: [0.2, 0.45], size: [0.3, 0.55], colors: [[WHITE, [255, 220, 140]]], drag: 3, trail: 0.04, spread: 80 },
    { shape: "glow", count: 2, speed: [6, 20], life: [0.3, 0.6], size: [0.8, 1.6], sizeEnd: [0.2, 0.4], colors: [[WHITE, [255, 190, 90]]], drag: 2.5, jitter: 1.5 },
  ],
  /** 베기 줄기를 따라 남는 하얀 불티 */
  slash: [
    { shape: "spark", count: 2, speed: [30, 90], life: [0.2, 0.4], size: [0.25, 0.45], colors: [[WHITE, [180, 220, 255]]], drag: 3.5, trail: 0.04, spread: 50 },
    { shape: "glow", count: 1, speed: [2, 8], life: [0.3, 0.5], size: [0.6, 1.1], sizeEnd: [0.1, 0.2], colors: [[WHITE, [140, 200, 255]]], drag: 2 },
  ],
  /** 성스러운 빛(요한): 금빛 알갱이가 떠오르고 별이 반짝인다 */
  holy: [
    { shape: "ring", count: 2, speed: [0, 0], life: [0.6, 0.8], size: [6, 8], sizeEnd: [26, 34], colors: [[WHITE, GOLD]], alpha: 0.7, stagger: 0.15 },
    { shape: "glow", count: 30, speed: [10, 36], life: [0.9, 1.6], size: [0.5, 1.1], sizeEnd: [0.1, 0.2], colors: [[[255, 250, 220], GOLD]], g: -20, drag: 1.8, jitter: 6, wobble: 0.8 },
    { shape: "star", count: 12, speed: [10, 40], life: [0.6, 1.1], size: [1, 2], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD]], drag: 2.4, spin: 2, jitter: 4 },
  ],
  /** 저주·실패(붉은 금): 붉은 불티와 검붉은 연기 */
  curse: [
    { shape: "spark", count: 26, speed: [40, 110], life: [0.3, 0.6], size: [0.3, 0.55], colors: [[[255, 190, 170], [200, 10, 30]]], g: 60, drag: 2.8, trail: 0.04 },
    { shape: "smoke", count: 10, speed: [6, 20], life: [0.9, 1.4], size: [2.5, 3.5], sizeEnd: [6, 8], colors: [[[90, 10, 20], [30, 0, 5]]], drag: 1.6, alpha: 0.7 },
  ],
  /** 독·거미줄(이제벨): 보랏빛 포자와 검은 연기 */
  venom: [
    { shape: "glow", count: 18, speed: [10, 34], life: [0.6, 1.1], size: [0.6, 1.2], sizeEnd: [0.1, 0.2], colors: [[[230, 160, 255], [130, 20, 160]]], g: 12, drag: 2.2, wobble: 0.6 },
    { shape: "smoke", count: 8, speed: [5, 14], life: [0.9, 1.4], size: [2.5, 3.5], sizeEnd: [6, 8], colors: [[[60, 10, 60], [20, 0, 25]]], drag: 1.6, alpha: 0.6 },
    { shape: "dot", count: 12, speed: [20, 60], life: [0.4, 0.8], size: [0.25, 0.45], colors: [[[200, 120, 255], [90, 0, 120]]], g: 90, drag: 1.5 },
  ],
  /** 보라 다트(비올라): 보랏빛 불티와 검은 파편 */
  dart: [
    { shape: "spark", count: 20, speed: [50, 130], life: [0.25, 0.5], size: [0.3, 0.55], colors: [[WHITE, [190, 100, 255]]], g: 40, drag: 3, trail: 0.04 },
    { shape: "shard", count: 8, speed: [25, 65], life: [0.5, 0.9], size: [0.6, 1.1], colors: [[[80, 40, 110], [30, 10, 40]]], g: 120, drag: 1.4, spin: 8 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.3, 0.32], size: [1.5, 1.5], sizeEnd: [10, 11], colors: [[WHITE, [170, 90, 255]]], alpha: 0.8 },
  ],
  /** 발톱(울프): 푸른 불티 */
  claw: [
    { shape: "spark", count: 3, speed: [40, 100], life: [0.2, 0.42], size: [0.3, 0.5], colors: [[WHITE, [90, 180, 255]]], g: 30, drag: 3, trail: 0.045, spread: 70 },
    { shape: "glow", count: 1, speed: [3, 10], life: [0.3, 0.55], size: [0.6, 1.1], sizeEnd: [0.1, 0.2], colors: [[[200, 235, 255], [60, 130, 255]]], drag: 2 },
  ],
  /** 조립(핀프): 쇳빛 알갱이가 사방에서 빨려 들어온 뒤 번쩍 */
  assemble: [
    { shape: "spark", count: 30, speed: [70, 110], life: [0.32, 0.36], size: [0.3, 0.5], colors: [[[160, 230, 255], WHITE]], trail: 0.05, implode: true },
    { shape: "glow", count: 16, speed: [50, 80], life: [0.34, 0.38], size: [0.8, 1.2], sizeEnd: [0.3, 0.5], colors: [[[120, 200, 255], WHITE]], implode: true },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.35, 0.4], size: [2, 2], sizeEnd: [14, 15], colors: [[WHITE, [90, 200, 255]]], alpha: 0.9, stagger: 0.001 },
  ],
  /** 음표·색(CMYK): 색 별빛이 흩어진다(hue로 물든다) */
  notes: [
    { shape: "note", count: 12, speed: [14, 40], life: [0.8, 1.3], size: [1.4, 2.4], sizeEnd: [0.9, 1.4], colors: [[WHITE, [255, 120, 220]]], g: -18, drag: 2.2, wobble: 0.6 },
    { shape: "star", count: 6, speed: [14, 44], life: [0.5, 0.9], size: [0.8, 1.3], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 120, 220]]], drag: 2.4, spin: 3 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [2, 2], sizeEnd: [16, 18], colors: [[WHITE, [255, 120, 220]]], alpha: 0.7 },
    { shape: "glow", count: 14, speed: [8, 30], life: [0.6, 1.2], size: [0.6, 1.1], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 120, 220]]], g: -10, drag: 2, wobble: 0.8 },
  ],
  /** 도장(미녕이): 잉크 방울이 튀고 분홍 별 */
  stamp: [
    { shape: "dot", count: 18, speed: [30, 80], life: [0.35, 0.6], size: [0.3, 0.7], colors: [[[255, 110, 150], [210, 40, 90]]], g: 140, drag: 2 },
    { shape: "star", count: 6, speed: [16, 36], life: [0.5, 0.8], size: [1, 1.6], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 140, 190]]], drag: 2.4, spin: 3 },
  ],
  /** 발바닥(타오): 분홍 빛과 별 */
  paw: [
    { shape: "glow", count: 10, speed: [10, 30], life: [0.5, 0.9], size: [0.8, 1.4], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 150, 190]]], g: -8, drag: 2.4 },
    { shape: "star", count: 6, speed: [16, 36], life: [0.5, 0.8], size: [1, 1.6], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 190, 120]]], drag: 2.4, spin: 3 },
  ],
  /** 불씨 불길(린): 밑에서 솟아 줄어드는 불꽃 덩어리. 계속 뿜어 불꽃 모양을 이룬다 */
  flame: [
    { shape: "fire", count: 1, speed: [5, 9], life: [0.3, 0.5], size: [1.7, 2.3], sizeEnd: [0.3, 0.6], colors: [[[255, 220, 120], FIRE_DEEP], [[255, 190, 90], [200, 30, 10]]], g: -40, drag: 2.6, wobble: 0.25, angle: -90, spread: 14, jitter: 0.35, alpha: 1 },
  ],
  /** 미사일 분사(핀프): 짧은 불꽃과 오래 남는 회색 연기 */
  exhaust: [
    { shape: "glow", count: 1, speed: [2, 8], life: [0.16, 0.3], size: [1, 1.5], sizeEnd: [0.2, 0.4], colors: [[FIRE_HOT, FIRE]], drag: 4 },
    { shape: "smoke", count: 1, speed: [1, 5], life: [0.45, 0.8], size: [0.7, 1], sizeEnd: [2.2, 3.2], colors: [[[200, 200, 210], [110, 110, 125]]], g: -4, drag: 2, alpha: 0.4, jitter: 0.3 },
  ],
  /** 브레이크: 카드가 조각나 떨어지고 먼지가 번진다(카드 크기만큼 scale을 준다) */
  shatter: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.18], size: [5, 6], sizeEnd: [12, 13], colors: [[WHITE, [255, 236, 210]]], alpha: 0.7 },
    { shape: "shard", count: 28, speed: [18, 58], life: [0.6, 1.1], size: [0.8, 1.9], colors: [[[245, 240, 230], [150, 140, 130]], [WHITE, [180, 192, 210]]], g: 120, drag: 1.5, spin: 10, jitter: 4, alpha: 0.95 },
    { shape: "spark", count: 10, speed: [40, 90], life: [0.2, 0.35], size: [0.25, 0.4], colors: [[WHITE, [255, 230, 200]]], drag: 3.5, trail: 0.03, jitter: 2 },
    { shape: "smoke", count: 9, speed: [4, 14], life: [0.8, 1.3], size: [2, 3], sizeEnd: [5, 7], colors: [[[205, 200, 195], [120, 115, 110]]], g: -4, drag: 1.6, jitter: 3.5, alpha: 0.32, stagger: 0.05 },
  ],
  /** 회피: 비켜 선 자리를 스치는 바람 줄기(along으로 뿌린다) */
  wind: [
    { shape: "spark", count: 2, speed: [30, 70], life: [0.22, 0.42], size: [0.2, 0.35], colors: [[WHITE, [160, 220, 255]]], drag: 3, trail: 0.07, spread: 16, jitter: 3, alpha: 0.85 },
    { shape: "smoke", count: 1, speed: [6, 16], life: [0.4, 0.7], size: [1.6, 2.3], sizeEnd: [3.5, 5], colors: [[[225, 238, 255], [150, 180, 225]]], drag: 2, jitter: 3, alpha: 0.2 },
  ],
  /** 캐치: 화면 가장자리에서 가운데로 빨려 드는 속도선 */
  rush: [
    { shape: "spark", count: 46, speed: [150, 240], life: [0.26, 0.36], size: [0.22, 0.42], colors: [[WHITE, GOLD], [WHITE, [255, 245, 220]]], trail: 0.08, implode: true, alpha: 0.9 },
  ],
  /** 캐치가 모인 순간: 섬광과 고리 */
  rushHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [8, 9], sizeEnd: [20, 22], colors: [[WHITE, GOLD]], alpha: 0.75 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.36, 0.4], size: [3, 3], sizeEnd: [24, 26], colors: [[WHITE, GOLD]], alpha: 0.7 },
  ],
  /** FP가 0이 됨: 푸른 별빛이 흩어져 떨어진다 */
  fpScatter: [
    { shape: "ring", count: 1, speed: [0, 0], life: [0.34, 0.36], size: [1, 1], sizeEnd: [7, 8], colors: [[[200, 230, 255], [60, 120, 255]]], alpha: 0.7 },
    { shape: "star", count: 14, speed: [20, 55], life: [0.5, 0.9], size: [0.8, 1.5], sizeEnd: [0.1, 0.2], colors: [[WHITE, [90, 170, 255]]], g: 40, drag: 2.4, spin: 4 },
    { shape: "glow", count: 10, speed: [10, 30], life: [0.5, 0.9], size: [0.6, 1], sizeEnd: [0.1, 0.15], colors: [[[200, 230, 255], [60, 120, 255]]], g: 30, drag: 2 },
  ],
  /** 불티 꼬리(린): 날아가는 불씨가 남기는 작은 불꽃과 잔불 */
  cinder: [
    { shape: "fire", count: 1, speed: [2, 6], life: [0.18, 0.32], size: [0.9, 1.3], sizeEnd: [0.2, 0.3], colors: [[FIRE_HOT, FIRE_DEEP]], drag: 3 },
    { shape: "glow", count: 1, speed: [6, 16], life: [0.4, 0.8], size: [0.25, 0.45], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -10, drag: 1.5, wobble: 0.5 },
  ],
  /** 불씨가 켜짐(린) */
  kindle: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [3, 3], sizeEnd: [7, 8], colors: [[FIRE_HOT, FIRE]], alpha: 0.9 },
    { shape: "glow", count: 8, speed: [8, 22], life: [0.4, 0.8], size: [0.3, 0.6], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -20, drag: 2 },
  ],
  /** CMYK 흰색(K) 음표: 색을 입히지 않은 은빛 */
  notesMono: [
    { shape: "note", count: 12, speed: [14, 40], life: [0.8, 1.3], size: [1.4, 2.4], sizeEnd: [0.9, 1.4], colors: [[WHITE, [200, 210, 230]]], g: -18, drag: 2.2, wobble: 0.6 },
    { shape: "star", count: 6, speed: [14, 44], life: [0.5, 0.9], size: [0.8, 1.3], sizeEnd: [0.2, 0.3], colors: [[WHITE, [210, 220, 240]]], drag: 2.4, spin: 3 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [2, 2], sizeEnd: [16, 18], colors: [[WHITE, [190, 200, 220]]], alpha: 0.6 },
  ],
  /** 타오 방어 물결: 푸른 고리가 겹겹이 퍼지고 물방울 같은 빛이 소용돌이친다 */
  ripple: [
    { shape: "ring", count: 3, speed: [0, 0], life: [0.55, 0.7], size: [3, 4], sizeEnd: [20, 26], colors: [[[220, 245, 255], [80, 170, 255]]], alpha: 0.85, stagger: 0.3 },
    { shape: "glow", count: 22, speed: [14, 34], life: [0.5, 0.9], size: [0.5, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, [90, 180, 255]]], drag: 1.6, wobble: 1.2, jitter: 3 },
    { shape: "spark", count: 12, speed: [30, 60], life: [0.3, 0.5], size: [0.25, 0.4], colors: [[WHITE, [140, 210, 255]]], drag: 3, trail: 0.05 },
  ],
  /** 매혹(비올라): 분홍 연기와 하트가 피어오른다(계속 뿜는다) */
  charm: [
    { shape: "smoke", count: 1, speed: [3, 8], life: [1.2, 1.9], size: [1.6, 2.4], sizeEnd: [4, 5.5], colors: [[[255, 150, 210], [160, 60, 150]]], g: -9, drag: 1.2, wobble: 0.8, jitter: 1.6, alpha: 0.5 },
    { shape: "heart", count: 1, speed: [3, 8], life: [1, 1.6], size: [0.8, 1.3], sizeEnd: [0.3, 0.5], colors: [[[255, 220, 240], [255, 90, 170]]], g: -12, drag: 1.4, wobble: 0.7, jitter: 1.2, alpha: 0.9 },
  ],
  /** 번개가 닿은 자리 */
  voltHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.18], size: [7, 8], sizeEnd: [16, 18], colors: [[WHITE, [120, 210, 255]]], alpha: 0.95 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.3, 0.34], size: [2, 2], sizeEnd: [16, 18], colors: [[WHITE, [120, 210, 255]]], alpha: 0.8 },
    { shape: "spark", count: 30, speed: [50, 140], life: [0.15, 0.35], size: [0.25, 0.45], colors: [[WHITE, [130, 220, 255]], [WHITE, [255, 240, 150]]], drag: 4, trail: 0.05 },
  ],
  /** 승리: 금빛·여러 색 꽃가루가 쏟아진다(위에서 뿌린다) */
  confetti: [
    { shape: "card", count: 1, speed: [10, 40], life: [2.2, 3.2], size: [0.6, 1], colors: [[[255, 220, 110], GOLD], [[255, 130, 190], [220, 60, 140]], [[130, 220, 255], [60, 140, 230]], [[180, 255, 170], [70, 190, 90]]], g: 30, drag: 1.4, spin: 6, wobble: 1.2, angle: 90, spread: 50 },
    { shape: "star", count: 1, speed: [10, 30], life: [1, 1.6], size: [0.8, 1.4], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD]], g: 20, drag: 2, spin: 3, angle: 90, spread: 60 },
  ],
  /** 큰 한 방(1000 이상): 초상에서 충격파와 파편 */
  heavyHit: [
    { shape: "ring", count: 2, speed: [0, 0], life: [0.35, 0.45], size: [2, 2], sizeEnd: [18, 24], colors: [[WHITE, [255, 120, 80]]], alpha: 0.85, stagger: 0.08 },
    { shape: "shard", count: 14, speed: [40, 100], life: [0.4, 0.7], size: [0.6, 1.1], colors: [[[255, 230, 210], [200, 70, 50]]], g: 80, drag: 1.8, spin: 10 },
    { shape: "spark", count: 20, speed: [70, 150], life: [0.2, 0.4], size: [0.25, 0.45], colors: [[WHITE, [255, 160, 90]]], drag: 3, trail: 0.05 },
  ],
  // ---- 날아가는 빛의 꼬리와 착탄(anim/looks.ts). 색은 부르는 쪽이 입힌다
  /** 빛 덩이: 밝은 심, 뒤에 남는 빛 안개, 흩날리는 알갱이 */
  comet: [
    { shape: "glow", count: 1, speed: [2, 8], life: [0.18, 0.34], size: [0.95, 1.5], sizeEnd: [0.15, 0.3], colors: [[WHITE, GOLD]], drag: 4 },
    { shape: "fire", count: 1, speed: [1, 5], life: [0.4, 0.75], size: [1.1, 1.6], sizeEnd: [2.2, 3.2], colors: [[GOLD, GOLD]], g: -3, drag: 2, alpha: 0.3, jitter: 0.4 },
    { shape: "glow", count: 1, speed: [4, 22], life: [0.45, 1], size: [0.16, 0.36], sizeEnd: [0.03, 0.06], colors: [[WHITE, GOLD]], g: 5, drag: 1.8, wobble: 0.5, jitter: 0.8 },
  ],
  /** 불길 꼬리 */
  fireTrail: [
    { shape: "fire", count: 1, speed: [2, 7], life: [0.24, 0.45], size: [1.3, 2], sizeEnd: [0.3, 0.6], colors: [[FIRE_HOT, FIRE_DEEP]], g: -10, drag: 3 },
    { shape: "glow", count: 1, speed: [5, 20], life: [0.5, 1.1], size: [0.2, 0.42], sizeEnd: [0.04, 0.08], colors: [[FIRE_HOT, FIRE]], g: -12, drag: 1.6, wobble: 0.6, jitter: 0.6 },
    { shape: "smoke", count: 1, speed: [1, 4], life: [0.5, 0.9], size: [0.8, 1.2], sizeEnd: [2.4, 3.4], colors: [[[70, 60, 60], [30, 25, 25]]], g: -6, drag: 2, alpha: 0.35, jitter: 0.4 },
  ],
  /** 칼날: 길게 그어지는 은빛 줄과 쇳가루 */
  bladeTrail: [
    { shape: "spark", count: 1, speed: [8, 26], life: [0.14, 0.26], size: [0.22, 0.42], colors: [[WHITE, ICE]], drag: 2, trail: 0.12, spread: 14 },
    { shape: "fire", count: 1, speed: [0, 2], life: [0.18, 0.3], size: [0.7, 1], sizeEnd: [0.2, 0.3], colors: [[ICE, ICE_DEEP]], drag: 3, alpha: 0.55 },
  ],
  /** 주먹·빔: 공기를 밀며 지나간 두꺼운 빛과 바람 줄기 */
  forceTrail: [
    { shape: "fire", count: 1, speed: [1, 5], life: [0.2, 0.36], size: [2, 2.9], sizeEnd: [0.7, 1.1], colors: [[GOLD, FIRE]], drag: 3, alpha: 0.75 },
    { shape: "spark", count: 1, speed: [20, 60], life: [0.14, 0.28], size: [0.18, 0.34], colors: [[WHITE, GOLD]], drag: 2.4, trail: 0.08, spread: 40, jitter: 1.4 },
    { shape: "smoke", count: 1, speed: [2, 6], life: [0.35, 0.6], size: [1.2, 1.8], sizeEnd: [3, 4], colors: [[[210, 205, 200], [120, 115, 110]]], drag: 2, alpha: 0.2, jitter: 0.8 },
  ],
  /** 깃털·꽃잎·음표: 살랑이며 남는 옅은 빛 */
  driftTrail: [
    { shape: "fire", count: 1, speed: [0, 3], life: [0.35, 0.6], size: [0.9, 1.3], sizeEnd: [0.3, 0.5], colors: [[GOLD, GOLD]], drag: 2, alpha: 0.42 },
    { shape: "glow", count: 1, speed: [3, 12], life: [0.6, 1.2], size: [0.16, 0.34], sizeEnd: [0.03, 0.06], colors: [[WHITE, GOLD]], g: 9, drag: 1.4, wobble: 0.9, jitter: 0.9 },
  ],
  frostTrail: [
    { shape: "fire", count: 1, speed: [0, 3], life: [0.4, 0.7], size: [1, 1.5], sizeEnd: [2, 2.8], colors: [[ICE, ICE_DEEP]], drag: 2, alpha: 0.28 },
    { shape: "glow", count: 1, speed: [3, 14], life: [0.5, 1.1], size: [0.18, 0.36], sizeEnd: [0.04, 0.07], colors: [[WHITE, ICE]], g: 14, drag: 1.6, wobble: 0.5, jitter: 0.8 },
  ],
  voltTrail: [
    { shape: "glow", count: 1, speed: [2, 8], life: [0.12, 0.22], size: [0.9, 1.4], sizeEnd: [0.1, 0.2], colors: [[WHITE, ICE_DEEP]], drag: 4 },
    { shape: "spark", count: 1, speed: [40, 110], life: [0.08, 0.18], size: [0.18, 0.32], colors: [[WHITE, ICE]], drag: 3, trail: 0.05, spread: 360 },
  ],
  metalTrail: [
    { shape: "spark", count: 1, speed: [30, 80], life: [0.2, 0.42], size: [0.2, 0.36], colors: [[WHITE, [255, 200, 80]]], g: 120, drag: 1.6, trail: 0.045, spread: 90 },
    { shape: "smoke", count: 1, speed: [1, 4], life: [0.3, 0.5], size: [0.7, 1], sizeEnd: [1.8, 2.4], colors: [[[190, 190, 200], [100, 100, 115]]], drag: 2, alpha: 0.22 },
  ],
  venomTrail: [
    { shape: "fire", count: 1, speed: [0, 3], life: [0.35, 0.6], size: [0.8, 1.2], sizeEnd: [1.6, 2.2], colors: [[[190, 40, 120], [90, 0, 60]]], drag: 2, alpha: 0.35 },
    { shape: "glow", count: 1, speed: [4, 14], life: [0.4, 0.8], size: [0.18, 0.34], sizeEnd: [0.03, 0.06], colors: [[WHITE, [230, 60, 150]]], g: 16, drag: 1.6, jitter: 0.6 },
  ],
  bloodTrail: [
    { shape: "fire", count: 1, speed: [1, 4], life: [0.25, 0.45], size: [0.7, 1.05], sizeEnd: [0.2, 0.3], colors: [[[230, 20, 40], [120, 0, 15]]], g: 10, drag: 2, alpha: 0.8 },
    { shape: "dot", count: 1, speed: [4, 18], life: [0.35, 0.6], size: [0.12, 0.28], sizeEnd: [0.05, 0.1], colors: [[[230, 25, 45], [120, 0, 15]]], g: 60, drag: 1, jitter: 0.5 },
  ],
  /** 빛 착탄: 섬광, 충격파, 튀는 빛줄기, 오래 남는 빛가루와 빛 안개 */
  magicHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [4.5, 5], sizeEnd: [12, 13], colors: [[WHITE, GOLD]], alpha: 1 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.32, 0.38], size: [1.5, 1.5], sizeEnd: [11, 13], colors: [[WHITE, GOLD]], alpha: 0.8 },
    { shape: "spark", count: 16, speed: [40, 105], life: [0.2, 0.42], size: [0.25, 0.48], colors: [[WHITE, GOLD]], g: 30, drag: 3.2, trail: 0.045 },
    { shape: "fire", count: 7, speed: [8, 24], life: [0.4, 0.75], size: [1.8, 2.8], sizeEnd: [3.5, 5], colors: [[GOLD, GOLD]], g: -6, drag: 2.4, alpha: 0.32 },
    { shape: "glow", count: 18, speed: [10, 46], life: [0.6, 1.3], size: [0.22, 0.5], sizeEnd: [0.04, 0.08], colors: [[WHITE, GOLD]], g: 10, drag: 2, wobble: 0.5 },
  ],
  /** 베임: 날카로운 줄기가 사방으로, 쇳불티가 떨어진다 */
  bladeHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.12, 0.14], size: [4, 4.5], sizeEnd: [9, 10], colors: [[WHITE, ICE]], alpha: 0.95 },
    { shape: "spark", count: 9, speed: [90, 190], life: [0.12, 0.24], size: [0.3, 0.55], colors: [[WHITE, ICE]], drag: 3, trail: 0.08 },
    { shape: "spark", count: 14, speed: [30, 90], life: [0.3, 0.6], size: [0.2, 0.36], colors: [[WHITE, [255, 220, 170]]], g: 130, drag: 1.8, trail: 0.03 },
  ],
  /** 주먹·빔 착탄: 큰 충격파와 먼지 */
  forceHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [6, 7], sizeEnd: [17, 19], colors: [[WHITE, GOLD]], alpha: 1 },
    { shape: "ring", count: 2, speed: [0, 0], life: [0.34, 0.5], size: [2, 3], sizeEnd: [16, 23], colors: [[WHITE, GOLD]], alpha: 0.9, stagger: 0.06 },
    { shape: "spark", count: 24, speed: [60, 150], life: [0.22, 0.48], size: [0.32, 0.6], colors: [[WHITE, GOLD]], g: 60, drag: 3, trail: 0.05 },
    { shape: "smoke", count: 8, speed: [16, 40], life: [0.5, 0.9], size: [2, 3], sizeEnd: [5, 7], colors: [[[215, 205, 195], [110, 100, 95]]], drag: 2.6, alpha: 0.34 },
    { shape: "shard", count: 8, speed: [40, 95], life: [0.4, 0.75], size: [0.4, 0.9], colors: [[[240, 235, 225], [130, 120, 115]]], g: 150, drag: 1.4, spin: 10 },
  ],
  frostHit: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.18], size: [4, 4.5], sizeEnd: [11, 12], colors: [[WHITE, ICE]], alpha: 0.95 },
    { shape: "shard", count: 12, speed: [24, 70], life: [0.45, 0.85], size: [0.5, 1.1], colors: [[[235, 250, 255], [120, 190, 240]]], g: 110, drag: 1.5, spin: 9 },
    { shape: "fire", count: 7, speed: [8, 22], life: [0.5, 0.95], size: [1.8, 2.6], sizeEnd: [4, 5.4], colors: [[ICE, ICE_DEEP]], drag: 2, alpha: 0.32 },
    { shape: "glow", count: 14, speed: [10, 40], life: [0.6, 1.2], size: [0.2, 0.42], sizeEnd: [0.04, 0.08], colors: [[WHITE, ICE]], g: 20, drag: 1.8, wobble: 0.4 },
  ],
  bloodHit: [
    { shape: "dot", count: 16, speed: [24, 80], life: [0.35, 0.7], size: [0.16, 0.5], sizeEnd: [0.06, 0.14], colors: [[[235, 25, 45], [110, 0, 12]]], g: 150, drag: 1.4 },
    { shape: "fire", count: 5, speed: [6, 18], life: [0.35, 0.6], size: [1.6, 2.4], sizeEnd: [3.2, 4.4], colors: [[[220, 20, 40], [90, 0, 12]]], drag: 2.4, alpha: 0.5 },
  ],
  // ---- 그림이 지나간 자리에서 떨어져 나가는 것(한 자리에 하나씩)
  slashSpark: [{ shape: "spark", count: 1, speed: [30, 100], life: [0.16, 0.4], size: [0.2, 0.42], colors: [[WHITE, ICE]], g: 50, drag: 2.8, trail: 0.05, spread: 70 }],
  mote: [{ shape: "glow", count: 1, speed: [3, 16], life: [0.5, 1.2], size: [0.22, 0.48], sizeEnd: [0.04, 0.08], colors: [[WHITE, GOLD]], g: -10, drag: 1.5, wobble: 0.7, jitter: 0.8 }],
  mist: [{ shape: "fire", count: 1, speed: [3, 11], life: [0.5, 1], size: [1.6, 2.6], sizeEnd: [3.6, 5.4], colors: [[GOLD, GOLD]], g: -6, drag: 1.8, alpha: 0.26, jitter: 1 }],
  flameLick: [
    { shape: "fire", count: 1, speed: [4, 12], life: [0.3, 0.6], size: [1.2, 2.1], sizeEnd: [0.2, 0.5], colors: [[FIRE_HOT, FIRE_DEEP]], g: -46, drag: 2, wobble: 0.4, alpha: 0.75 },
    { shape: "glow", count: 1, speed: [6, 20], life: [0.6, 1.3], size: [0.18, 0.4], sizeEnd: [0.03, 0.07], colors: [[FIRE_HOT, FIRE]], g: -22, drag: 1.3, wobble: 0.8 },
  ],
  voltSpark: [{ shape: "spark", count: 1, speed: [50, 130], life: [0.08, 0.22], size: [0.2, 0.36], colors: [[WHITE, ICE]], drag: 3, trail: 0.05 }],
  debris: [
    { shape: "shard", count: 1, speed: [16, 60], life: [0.45, 0.9], size: [0.4, 0.95], colors: [[[240, 238, 235], [130, 125, 130]]], g: 130, drag: 1.3, spin: 10 },
    { shape: "glow", count: 1, speed: [8, 30], life: [0.4, 0.8], size: [0.2, 0.4], sizeEnd: [0.04, 0.08], colors: [[WHITE, GOLD]], g: 20, drag: 2 },
  ],
  frostBit: [
    { shape: "shard", count: 1, speed: [10, 40], life: [0.5, 1], size: [0.35, 0.8], colors: [[[240, 252, 255], [130, 195, 240]]], g: 90, drag: 1.5, spin: 8 },
    { shape: "fire", count: 1, speed: [3, 10], life: [0.5, 1], size: [1.2, 1.8], sizeEnd: [2.8, 3.8], colors: [[ICE, ICE_DEEP]], drag: 1.6, alpha: 0.2 },
  ],
  petal: [{ shape: "feather", count: 1, speed: [6, 24], life: [0.8, 1.6], size: [0.45, 0.85], colors: [[[255, 200, 225], [230, 90, 150]]], g: 12, drag: 1.6, spin: 3, wobble: 1.1, alpha: 0.95 }],
  /** 짧은 섬광(폭발 그림의 가운데) */
  flare: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.24], size: [3, 3.5], sizeEnd: [10, 11], colors: [[WHITE, GOLD]], alpha: 0.95 },
    { shape: "spark", count: 13, speed: [50, 130], life: [0.18, 0.4], size: [0.25, 0.48], colors: [[WHITE, GOLD]], g: 40, drag: 3, trail: 0.05 },
    { shape: "fire", count: 5, speed: [10, 26], life: [0.35, 0.65], size: [1.6, 2.4], sizeEnd: [3.4, 4.6], colors: [[GOLD, GOLD]], drag: 2.4, alpha: 0.32 },
  ],
  /** 미사일 착탄: 작은 폭발 */
  blast: [
    { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [5, 5], sizeEnd: [13, 14], colors: [[WHITE, FIRE]], alpha: 1 },
    { shape: "ring", count: 1, speed: [0, 0], life: [0.3, 0.34], size: [1.5, 1.5], sizeEnd: [11, 12], colors: [[FIRE_HOT, FIRE_DEEP]], alpha: 0.8 },
    { shape: "spark", count: 18, speed: [40, 100], life: [0.22, 0.45], size: [0.3, 0.55], colors: [[FIRE_HOT, FIRE], [WHITE, FIRE_HOT]], g: 70, drag: 3.2, trail: 0.04 },
    { shape: "glow", count: 12, speed: [12, 36], life: [0.35, 0.65], size: [1.4, 2.4], sizeEnd: [0.3, 0.6], colors: [[FIRE_HOT, FIRE_DEEP]], g: -16, drag: 2.8 },
    { shape: "smoke", count: 6, speed: [6, 16], life: [0.8, 1.2], size: [1.8, 2.4], sizeEnd: [4.5, 6], colors: [[[120, 115, 120], [50, 45, 50]]], g: -8, drag: 2, alpha: 0.5, stagger: 0.08 },
  ],
};

/** 처음부터 있는 공통 프리셋(묶음·편집기가 덮어쓰지 못한다) */
const COMMON_PRESETS = new Set(Object.keys(PRESETS));

/** 색상각으로 프리셋의 색을 바꾼다(밝은 쪽은 거의 흰색, 끝 색은 그 색) */
function retint(pair: [Rgb, Rgb], hue: number): [Rgb, Rgb] {
  const bright = pair[0][0] + pair[0][1] + pair[0][2] > 700;
  return [bright ? hsl(hue, 1, 0.92) : hsl(hue, 0.9, 0.62), hsl(hue, 0.95, 0.55)];
}

/** 프리셋의 색을 이 색으로 바꾼다. 연기는 그 색이 살짝 도는 어두운 색 */
function dye(pair: [Rgb, Rgb], color: Rgb, shape: Shape): [Rgb, Rgb] {
  const toward = (to: number, k: number): Rgb => [mix(color[0], to, k) | 0, mix(color[1], to, k) | 0, mix(color[2], to, k) | 0];
  if (shape === "smoke") {
    const dark = pair[0][0] + pair[0][1] + pair[0][2] < 330;
    return dark ? [toward(20, 0.72), toward(8, 0.88)] : [toward(170, 0.35), toward(60, 0.45)];
  }
  const bright = pair[0][0] + pair[0][1] + pair[0][2] > 700;
  return [toward(255, bright ? 0.82 : 0.45), toward(0, 0.12)];
}

function spawn(spec: Spec, x: number, y: number, options: EmitOptions, count: number, angleOverride?: number) {
  const u = unit() * (options.scale ?? 1);
  const ts = Math.max(1, options.speed ?? 1);
  const baseDelay = (options.delay ?? 0) / 1000;
  const dirDeg = spec.angle ?? angleOverride ?? options.angle;
  const spread = ((spec.spread ?? options.spread ?? (dirDeg == null ? 360 : 70)) * Math.PI) / 180;
  for (let i = 0; i < count; i++) {
    if (particles.length >= MAX_PARTICLES) return;
    const dir = dirDeg == null ? Math.random() * Math.PI * 2 : (dirDeg * Math.PI) / 180 + rand(-spread / 2, spread / 2);
    const speed = rand(...spec.speed) * u;
    const life = rand(...spec.life);
    let px = x;
    let py = y;
    let vx = Math.cos(dir) * speed;
    let vy = Math.sin(dir) * speed;
    if (spec.jitter) {
      const r = Math.sqrt(Math.random()) * spec.jitter * u;
      const a = Math.random() * Math.PI * 2;
      px += Math.cos(a) * r;
      py += Math.sin(a) * r;
    }
    if (spec.implode) {
      // 바깥에서 출발해 수명 끝에 가운데에 닿는다
      px = x + Math.cos(dir) * speed * life;
      py = y + Math.sin(dir) * speed * life;
      vx = -vx;
      vy = -vy;
    }
    const pair = options.color ? dye(pick(spec.colors), options.color, spec.shape) : options.hue == null ? pick(spec.colors) : retint(pick(spec.colors), options.hue + rand(-12, 12));
    const size0 = rand(...spec.size) * u;
    particles.push({
      x: px,
      y: py,
      vx,
      vy,
      g: (spec.g ?? 0) * u,
      drag: spec.drag ?? 0,
      life,
      age: 0,
      size0,
      size1: spec.sizeEnd ? rand(...spec.sizeEnd) * u : size0,
      rot: Math.random() * Math.PI * 2,
      vrot: spec.spin ? rand(-spec.spin, spec.spin) : 0,
      shape: spec.shape,
      c0: pair[0],
      c1: pair[1],
      alpha: spec.alpha ?? 1,
      wobble: (spec.wobble ?? 0) * u,
      wobbleHz: rand(0.6, 1.4),
      phase: Math.random() * Math.PI * 2,
      trail: spec.trail ?? 0,
      ts,
      delay: baseDelay + (spec.stagger ? Math.random() * spec.stagger : 0),
    });
  }
}

function countOf(spec: Spec, options: EmitOptions): number {
  const amount = (options.amount ?? 1) * (reduced() ? 0.35 : 1);
  const n = spec.count * amount;
  // 고리·섬광(1~2개)은 줄이지 않는다
  return spec.count <= 2 ? spec.count : Math.max(1, Math.round(n));
}

/**
 * 캐릭터 연출 묶음(fx/packs)이 가진 프리셋을 더한다. 이미 있는 이름은 덮어쓰지 않는다(공통 프리셋 보호).
 * 더하지 못한 이름을 돌려준다.
 */
export function registerPresets(presets: Record<string, Spec[]>): string[] {
  const skipped: string[] = [];
  for (const [name, specs] of Object.entries(presets)) {
    if (name in PRESETS) skipped.push(name);
    else PRESETS[name] = specs;
  }
  return skipped;
}

/** 개발용(연출 편집기): 묶음 프리셋을 바로 바꾼다(다시 넣어도 덮어쓴다). 공통 프리셋 이름은 건너뛰고 돌려준다 */
export function setStudioPresets(presets: Record<string, Spec[]>): string[] {
  const skipped: string[] = [];
  for (const [name, specs] of Object.entries(presets)) {
    if (COMMON_PRESETS.has(name)) skipped.push(name);
    else PRESETS[name] = specs;
  }
  return skipped;
}

export const isCommonPreset = (name: string) => COMMON_PRESETS.has(name);

/** 개발용(연출 편집기): 프리셋 내용(복사해서 새 프리셋을 시작할 때) */
export function presetSpecs(name: string): Spec[] | undefined {
  return PRESETS[name];
}

export type { Rgb as SpecRgb, Shape as SpecShape };

/** 개발용(연출 편집기): 지금 쓸 수 있는 프리셋 이름 */
export function presetNames(): string[] {
  return Object.keys(PRESETS)
    .filter((name) => !name.startsWith("__"))
    .sort();
}

export function hasPreset(name: string): boolean {
  return name in PRESETS;
}

/** 한 점에서 터뜨린다 */
export function burst(preset: keyof typeof PRESETS, x: number, y: number, options: EmitOptions = {}) {
  const specs = PRESETS[preset];
  if (!specs || !surface()) return;
  for (const spec of specs) spawn(spec, x, y, options, countOf(spec, options));
  start();
}

/** 사각형(카드) 가운데에서 터뜨린다 */
export function burstAt(preset: keyof typeof PRESETS, rect: DOMRect | null | undefined, options: EmitOptions = {}) {
  if (!rect) return;
  burst(preset, rect.left + rect.width / 2, rect.top + rect.height / 2, options);
}

/**
 * a에서 b까지 선을 따라 뿌린다. 알갱이는 선과 같은 방향(어긋남은 프리셋의 spread)으로 날아간다.
 * delayMs가 있으면 a에서 b로 그만큼에 걸쳐 차례로 나온다(그어지는 획을 따라가듯).
 */
export function along(
  preset: keyof typeof PRESETS,
  a: { x: number; y: number },
  b: { x: number; y: number },
  options: EmitOptions & { density?: number; delayMs?: number } = {},
) {
  const specs = PRESETS[preset];
  if (!specs || !surface()) return;
  const length = Math.hypot(b.x - a.x, b.y - a.y);
  const steps = Math.max(2, Math.round((length / (unit() * 3)) * (options.density ?? 1) * (reduced() ? 0.35 : 1)));
  const angle = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
  const ts = Math.max(1, options.speed ?? 1);
  for (let i = 0; i < steps; i++) {
    const t = i / (steps - 1);
    const delay = (options.delay ?? 0) + ((options.delayMs ?? 0) * t) / ts;
    for (const spec of specs) spawn(spec, mix(a.x, b.x, t), mix(a.y, b.y, t), { ...options, delay }, spec.count, options.angle ?? angle);
  }
  start();
}

/** 눈보라 층: 멀수록 작고 느리고 옅다 */
const SNOW_LAYERS: { spec: Spec; share: number }[] = [
  // 먼 눈: 작은 점
  { share: 0.34, spec: { shape: "dot", count: 1, speed: [34, 60], life: [1.2, 1.9], size: [0.18, 0.32], colors: [[WHITE, ICE]], g: 6, drag: 0.3, wobble: 0.8, alpha: 0.6 } },
  // 가운데 눈: 결정
  { share: 0.3, spec: { shape: "flake", count: 1, speed: [60, 100], life: [1, 1.6], size: [0.55, 1], colors: [[WHITE, ICE]], g: 10, drag: 0.4, spin: 3, wobble: 1.2, alpha: 0.85 } },
  // 가까운 눈: 크고 빠르며 번진다
  { share: 0.1, spec: { shape: "flake", count: 1, speed: [110, 170], life: [0.8, 1.2], size: [1.4, 2.4], colors: [[WHITE, [200, 235, 255]]], g: 14, drag: 0.4, spin: 4, wobble: 1.6, alpha: 0.75 } },
  { share: 0.1, spec: { shape: "glow", count: 1, speed: [110, 170], life: [0.7, 1.1], size: [0.9, 1.6], colors: [[WHITE, ICE]], drag: 0.4, alpha: 0.5 } },
  // 바람 줄기: 길게 그어지는 하얀 선
  { share: 0.1, spec: { shape: "spark", count: 1, speed: [170, 240], life: [0.35, 0.6], size: [0.12, 0.22], colors: [[WHITE, [190, 230, 255]]], drag: 0.6, trail: 0.09, alpha: 0.55 } },
  // 냉기 안개
  { share: 0.06, spec: { shape: "smoke", count: 1, speed: [40, 70], life: [1.2, 1.8], size: [7, 10], sizeEnd: [12, 16], colors: [[[210, 240, 255], [150, 205, 255]]], drag: 0.5, alpha: 0.32 } },
];

/**
 * 눈보라(부쿠키 「설국」): 왼쪽에서 바람이 불어와 화면을 쓸고 지나간다(ms 동안, ×1).
 * 먼 눈·결정·가까운 눈·바람 줄기·냉기 안개를 겹쳐 깊이감을 낸다.
 */
export function snowstorm(ms: number, options: EmitOptions = {}) {
  if (!surface()) return;
  const w = window.innerWidth;
  const h = window.innerHeight;
  const total = Math.round(520 * (options.amount ?? 1) * (reduced() ? 0.3 : 1));
  const ts = Math.max(1, options.speed ?? 1);
  for (let i = 0; i < total; i++) {
    // 바람의 앞머리가 왼쪽에서 오른쪽으로 나아가고, 송이는 그 앞머리 근처에서 생겨 오른쪽으로 날린다
    const t = Math.pow(Math.random(), 0.8);
    const delay = (t * ms * 0.7) / ts;
    const x = (t * 1.05 - 0.2 + rand(-0.2, 0.08)) * w;
    const y = rand(-0.08, 1.05) * h;
    let r = Math.random();
    const layer = SNOW_LAYERS.find((item) => (r -= item.share) < 0) ?? SNOW_LAYERS[0];
    spawn(layer.spec, x, y, { ...options, delay, spread: 20 }, 1, rand(4, 16));
  }
  start();
}

// ---------------------------------------------------------------------------- 미사일

interface Missile {
  a: { x: number; y: number };
  c: { x: number; y: number };
  b: { x: number; y: number };
  dur: number;
  age: number;
  delay: number;
  ts: number;
  hue?: number;
  color?: Rgb;
  /** 꼬리 알갱이 사이 간격 배율(여럿을 한꺼번에 쏠 때 늘린다) */
  gap: number;
  sprite?: { image: HTMLCanvasElement; height: number; mode: "dir" | "spin" | "up"; angle: number };
  scale: number;
  last: { x: number; y: number };
  carry: number;
  heading: number;
  onHit?: () => void;
  trail: keyof typeof PRESETS;
  impact: keyof typeof PRESETS | null;
  head: number;
}

const missiles: Missile[] = [];

const bezier = (m: Missile, t: number) => ({
  x: (1 - t) * (1 - t) * m.a.x + 2 * (1 - t) * t * m.c.x + t * t * m.b.x,
  y: (1 - t) * (1 - t) * m.a.y + 2 * (1 - t) * t * m.c.y + t * t * m.b.y,
});

/**
 * 파티클로 그린 미사일: a에서 휘어 날아가며 불꽃·연기 꼬리를 남기고, b에 닿으면 터진다.
 * arc: 휘는 정도(거리 배율, 부호로 방향). 날아가는 시간(ms ×1)을 돌려준다.
 */
export function missile(
  a: { x: number; y: number },
  b: { x: number; y: number },
  options: EmitOptions & {
    ms?: number;
    arc?: number;
    onHit?: () => void;
    /** 꼬리 프리셋(기본 분사 연기) */
    trail?: keyof typeof PRESETS;
    /** 닿을 때 터뜨릴 프리셋(기본 작은 폭발, null이면 없음) */
    impact?: keyof typeof PRESETS | null;
    /** 솟는 높이(거리 배율, 기본 0.12) */
    lift?: number;
    /** 머리 크기 배율 */
    head?: number;
    gap?: number;
    /** 머리에 얹는 그림(anim/art.ts의 tinted) */
    sprite?: Missile["sprite"];
  } = {},
): number {
  if (!surface()) return 0;
  const ms = options.ms ?? 520;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const length = Math.hypot(dx, dy) || 1;
  const arc = options.arc ?? rand(-0.35, 0.35);
  // 중간점을 진행 방향의 옆으로 밀어 휘게 한다(조금 위로 솟는다)
  const c = { x: a.x + dx * 0.45 - (dy / length) * length * arc, y: a.y + dy * 0.45 + (dx / length) * length * arc - length * (options.lift ?? 0.12) };
  missiles.push({
    a, b, c,
    dur: ms / 1000,
    age: 0,
    delay: (options.delay ?? 0) / 1000,
    ts: Math.max(1, options.speed ?? 1),
    hue: options.hue,
    color: options.color,
    gap: options.gap ?? 1,
    sprite: options.sprite,
    scale: options.scale ?? 1,
    last: { ...a },
    carry: 0,
    heading: Math.atan2(dy, dx),
    onHit: options.onHit,
    trail: options.trail ?? "exhaust",
    impact: options.impact === undefined ? "blast" : options.impact,
    head: options.head ?? 1,
  });
  start();
  return ms;
}

function stepMissiles(dt: number) {
  let write = 0;
  for (const m of missiles) {
    const step = dt * m.ts;
    if (m.delay > 0) {
      m.delay -= step;
      missiles[write++] = m;
      continue;
    }
    m.age += step;
    const t = Math.min(1, m.age / m.dur);
    // 처음엔 느리게 떠올랐다가 가속한다
    const head = bezier(m, t * t * (0.4 + 0.6 * t) + t * (1 - t) * 0.6);
    // 지나온 길을 따라 촘촘히 분사 연기를 남긴다
    const gap = unit() * 0.7 * m.scale * m.gap;
    const dist = Math.hypot(head.x - m.last.x, head.y - m.last.y);
    m.carry += dist;
    const n = Math.floor(m.carry / gap);
    if (n > 0) {
      m.carry -= n * gap;
      const back = (Math.atan2(m.last.y - head.y, m.last.x - head.x) * 180) / Math.PI;
      for (let i = 0; i < n; i++) {
        const k = (i + 1) / n;
        const px = mix(m.last.x, head.x, k);
        const py = mix(m.last.y, head.y, k);
        for (const spec of PRESETS[m.trail] ?? []) {
          if (reduced() && Math.random() > 0.4) continue;
          spawn(spec, px, py, { scale: m.scale, hue: m.hue, color: m.color, speed: m.ts, angle: back, spread: 60 }, 1);
        }
      }
    }
    if (dist > 0.5) m.heading = Math.atan2(head.y - m.last.y, head.x - m.last.x);
    m.last = head;
    if (t >= 1) {
      if (m.impact) burst(m.impact, m.b.x, m.b.y, { scale: m.scale, hue: m.hue, color: m.color, speed: m.ts, amount: 1 / Math.sqrt(m.gap) });
      m.onHit?.();
      continue;
    }
    missiles[write++] = m;
  }
  missiles.length = write;
}

function drawMissiles(g: CanvasRenderingContext2D) {
  for (const m of missiles) {
    if (m.delay > 0 || !m.age) continue;
    const u = unit() * m.scale * m.head;
    const x = m.last.x;
    const y = m.last.y;
    const own = m.color;
    const hot: Rgb = own ? [mix(own[0], 255, 0.6) | 0, mix(own[1], 255, 0.6) | 0, mix(own[2], 255, 0.6) | 0] : m.hue == null ? FIRE_HOT : hsl(m.hue, 1, 0.85);
    const deep = own ?? (m.hue == null ? FIRE : hsl(m.hue, 0.95, 0.55));
    g.globalAlpha = m.sprite ? 0.75 : 1;
    g.drawImage(glowSprite(deep), x - u * 3, y - u * 3, u * 6, u * 6);
    g.drawImage(glowSprite(hot), x - u * 1.3, y - u * 1.3, u * 2.6, u * 2.6);
    g.fillStyle = "#fff";
    g.beginPath();
    g.arc(x, y, u * 0.45, 0, Math.PI * 2);
    if (!m.sprite) g.fill();
    else {
      const { image, height, mode, angle } = m.sprite;
      const w = (height * image.width) / image.height;
      // 나는 동안 살짝 커졌다가 제 크기로
      const k = 0.7 + 0.3 * Math.min(1, (m.age / m.dur) * 3);
      g.save();
      g.translate(x, y);
      g.rotate(mode === "dir" ? m.heading + Math.PI / 2 + angle : mode === "spin" ? angle + m.age * 14 : angle);
      g.scale(k, k);
      g.globalAlpha = 1;
      g.drawImage(image, -w / 2, -height / 2, w, height);
      g.restore();
    }
  }
}

// ---------------------------------------------------------------------------- 번개

interface Bolt {
  paths: { x: number; y: number }[][];
  life: number;
  age: number;
  delay: number;
  ts: number;
  width: number;
  glow: Rgb;
  b: { x: number; y: number };
  hit: boolean;
  onHit?: () => void;
}

const bolts: Bolt[] = [];

/** a→b를 가운데 점 밀기로 꺾은 번개 줄기 */
function jagged(a: { x: number; y: number }, b: { x: number; y: number }, roughness: number, depth: number) {
  let points = [a, b];
  let spread = Math.hypot(b.x - a.x, b.y - a.y) * roughness;
  for (let d = 0; d < depth; d++) {
    const next = [points[0]];
    for (let i = 1; i < points.length; i++) {
      const p = points[i - 1];
      const q = points[i];
      const len = Math.hypot(q.x - p.x, q.y - p.y) || 1;
      const off = rand(-spread, spread);
      next.push({ x: (p.x + q.x) / 2 - ((q.y - p.y) / len) * off, y: (p.y + q.y) / 2 + ((q.x - p.x) / len) * off }, q);
    }
    points = next;
    spread *= 0.5;
  }
  return points;
}

/**
 * 번개: a에서 b로 꺾이며 내리꽂혀 두 번 번쩍이고, 닿은 자리에서 전기 불티가 튄다. 길이(ms ×1)를 돌려준다.
 */
export function bolt(
  a: { x: number; y: number },
  b: { x: number; y: number },
  options: EmitOptions & { ms?: number; onHit?: () => void; branches?: number } = {},
): number {
  if (!surface()) return 0;
  const ms = options.ms ?? 420;
  const main = jagged(a, b, 0.22, 6);
  const paths = [main];
  // 줄기 중간에서 갈라지는 잔가지
  for (let i = 0; i < (options.branches ?? 3); i++) {
    const from = main[Math.floor(rand(0.2, 0.75) * main.length)];
    const angle = Math.atan2(b.y - a.y, b.x - a.x) + rand(-0.9, 0.9);
    const len = Math.hypot(b.x - a.x, b.y - a.y) * rand(0.15, 0.35);
    paths.push(jagged(from, { x: from.x + Math.cos(angle) * len, y: from.y + Math.sin(angle) * len }, 0.3, 4));
  }
  bolts.push({
    paths,
    life: ms / 1000,
    age: 0,
    delay: (options.delay ?? 0) / 1000,
    ts: Math.max(1, options.speed ?? 1),
    width: unit() * 0.55 * (options.scale ?? 1),
    glow: options.hue == null ? [120, 200, 255] : hsl(options.hue, 1, 0.65),
    b,
    hit: false,
    onHit: options.onHit,
  });
  start();
  return ms;
}

function stepBolts(dt: number) {
  let write = 0;
  for (const item of bolts) {
    const step = dt * item.ts;
    if (item.delay > 0) {
      item.delay -= step;
      bolts[write++] = item;
      continue;
    }
    item.age += step;
    if (!item.hit) {
      item.hit = true;
      burst("voltHit", item.b.x, item.b.y, { speed: item.ts, scale: item.width / (unit() * 0.55) });
      item.onHit?.();
    }
    if (item.age < item.life) bolts[write++] = item;
  }
  bolts.length = write;
}

function drawBolts(g: CanvasRenderingContext2D) {
  for (const item of bolts) {
    if (item.delay > 0) continue;
    const t = item.age / item.life;
    // 번쩍 → 잠깐 꺼짐 → 다시 번쩍 → 사그라짐
    const flash = t < 0.18 ? 1 : t < 0.3 ? 0.25 : t < 0.45 ? 0.95 : Math.max(0, 1 - (t - 0.45) / 0.55);
    const flicker = flash * (0.75 + Math.random() * 0.25);
    const [r, gg, bb] = item.glow;
    item.paths.forEach((path, index) => {
      const thin = index ? 0.5 : 1;
      for (const [width, color, a] of [
        [item.width * 7 * thin, `rgb(${r},${gg},${bb})`, 0.18],
        [item.width * 2.6 * thin, `rgb(${r},${gg},${bb})`, 0.6],
        [item.width * thin, "#ffffff", 1],
      ] as const) {
        g.globalAlpha = flicker * a;
        g.strokeStyle = color;
        g.lineWidth = width;
        g.lineJoin = "round";
        g.lineCap = "round";
        g.beginPath();
        path.forEach((point, i) => (i ? g.lineTo(point.x, point.y) : g.moveTo(point.x, point.y)));
        g.stroke();
      }
    });
  }
}

// ---------------------------------------------------------------------------- 계속 뿜기

interface Stream {
  points: () => { x: number; y: number; scale?: number }[];
  preset: keyof typeof PRESETS;
  rate: number;
  carry: number;
  options: EmitOptions;
}

const streams = new Set<Stream>();

/** points가 돌려주는 자리마다 초당 rate개씩 뿜는다. 멈추는 함수를 돌려준다 */
export function stream(points: () => { x: number; y: number; scale?: number }[], preset: keyof typeof PRESETS, rate: number, options: EmitOptions = {}): () => void {
  if (reduced() || !surface()) return () => {};
  const item: Stream = { points, preset, rate, carry: 0, options };
  streams.add(item);
  start();
  return () => {
    streams.delete(item);
  };
}

function emitStreams(dt: number) {
  for (const item of streams) {
    item.carry += dt * item.rate;
    if (item.carry < 1) continue;
    const n = Math.floor(item.carry);
    item.carry -= n;
    const points = item.points();
    if (!points.length) continue;
    for (let i = 0; i < n; i++) {
      for (const point of points) {
        if (Math.random() > 0.6) continue;
        const options = point.scale == null ? item.options : { ...item.options, scale: (item.options.scale ?? 1) * point.scale };
        for (const spec of PRESETS[item.preset] ?? []) spawn(spec, point.x, point.y, options, 1);
      }
    }
  }
}

export function clearParticles() {
  bolts.length = 0;
  particles.length = 0;
  missiles.length = 0;
  if (ctx && canvas) ctx.clearRect(0, 0, canvas.width, canvas.height);
}
