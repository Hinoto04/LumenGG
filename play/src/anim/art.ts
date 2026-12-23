/**
 * 빛 그림 연출(fx 단계 art): 흑백 그림(play/public/effects/fx_*.webp, scripts/draw_effects.py)에
 * 카드마다 색을 입혀 그린다. 그림은 밝기만 담고, 나타나는 방향·쓸려 지나가는 꼬리·흩어지며 사라지는 모습은 여기서 만든다.
 *
 * 화면 전체를 덮는 WebGL 캔버스 하나에 모두 그린다(그림이 있을 때만 돈다). WebGL을 못 쓰면 img로 단순하게 보여 준다.
 * 길이는 ×1 기준(ms)이고, 부르는 쪽이 배속(speed)을 넘긴다. 역경직·슬로 모션(timeWarp)도 함께 받는다.
 */

export type Rgb = [number, number, number];
/** 나타나는 방향(그림 기준). right 왼쪽→오른쪽, up 아래→위, out 가운데→바깥, turn 시계 방향으로 한 바퀴 */
export type ArtWipe = "none" | "right" | "left" | "up" | "down" | "out" | "turn";

export interface ArtOptions {
  /** 그림 이름(effects/fx_<name>.webp의 <name>) */
  name: string;
  url: string;
  /** 가운데(화면 px)와 다 컸을 때의 높이(px) */
  x: number;
  y: number;
  height: number;
  /** 그림 가로를 이 배율로 늘인다 */
  stretch?: number;
  /** 도, 시계 방향 */
  angle?: number;
  /** 사는 동안 더 도는 각도 */
  spin?: number;
  /** 사는 동안 크기 배율 [처음, 끝](처음에 빠르게 커진다) */
  grow?: [number, number];
  /** 사는 동안 옮겨 가는 거리(px) */
  dx?: number;
  dy?: number;
  /** 옮겨 가는 모양: out 처음에 빠르게(기본), in 점점 빠르게, linear */
  ease?: "out" | "in" | "linear";
  ms: number;
  delay?: number;
  wipe?: ArtWipe;
  /** 나타나는 데 걸리는 비율(0~1) */
  reveal?: number;
  /** 나타난 쪽부터 뒤따라 지워진다(베기처럼 지나가는 것) */
  trail?: boolean;
  /** 이 비율부터 흩어지며 사라진다 */
  fade?: number;
  color: Rgb;
  /** 밝은 속 색(기본 흰색) */
  core?: Rgb;
  /** 0이면 빛처럼 더하고, 1이면 물감처럼 덮는다 */
  solid?: number;
  /** 전체 세기 */
  alpha?: number;
  flip?: boolean;
  speed: number;
}

interface Item extends ArtOptions {
  age: number;
  seed: number;
  life: number;
  wait: number;
}

const WIPES: Record<ArtWipe, number> = { none: 0, right: 1, left: 2, up: 3, down: 4, out: 5, turn: 6 };
const MAX_ITEMS = 60;

const VERTEX = `
attribute vec2 a;
uniform vec2 view, at, half_, turn;
uniform float flip;
varying vec2 uv;
void main() {
  vec2 p = a * half_;
  vec2 q = at + vec2(p.x * turn.x - p.y * turn.y, p.x * turn.y + p.y * turn.x);
  uv = vec2(a.x * flip, a.y) * .5 + .5;
  gl_Position = vec4(q.x / view.x * 2. - 1., 1. - q.y / view.y * 2., 0., 1.);
}`;

const FRAGMENT = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 uv;
uniform sampler2D tex;
uniform vec3 color, core;
uniform float wipe, reveal, tail, fade, alpha, solid, seed;
float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1)) + seed) * 4375.5453); }
float value(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1., 0.)), f.x), mix(hash(i + vec2(0., 1.)), hash(i + vec2(1., 1.)), f.x), f.y);
}
void main() {
  float light = texture2D(tex, uv).r;
  vec2 c = uv - .5;
  float order = 0.;
  if (wipe > 5.5) order = atan(c.x, c.y) / 6.2832 + .5;
  else if (wipe > 4.5) order = length(c) * 1.8;
  else if (wipe > 3.5) order = uv.y;
  else if (wipe > 2.5) order = 1. - uv.y;
  else if (wipe > 1.5) order = 1. - uv.x;
  else if (wipe > .5) order = uv.x;
  float grain = value(uv * 7.) * .65 + value(uv * 19.) * .35;
  if (wipe > .5) {
    float w = order + (grain - .5) * .12;
    light *= 1. - smoothstep(reveal * 1.35 - .3, reveal * 1.35 - .05, w);
    light *= smoothstep(tail * 1.5 - .5, tail * 1.5, w + .001);
  }
  float keep = grain * .62 + light * .5;
  light *= smoothstep(fade * 1.25 - .18, fade * 1.25, keep + .02);
  light *= alpha;
  vec3 tone = mix(color, core, smoothstep(.62, 1.06, light));
  vec3 rgb = tone * min(1., light * 1.25);
  gl_FragColor = vec4(rgb, light * mix(.32, 1., solid));
}`;

let canvas: HTMLCanvasElement | null = null;
let gl: WebGLRenderingContext | null = null;
let broken = false;
let uniforms: Record<string, WebGLUniformLocation | null> = {};
let items: Item[] = [];
let frame = 0;
let last = 0;
let dpr = 1;
let timeScale = 1;

interface Picture {
  image: HTMLImageElement;
  ready: boolean;
  texture?: WebGLTexture | null;
}
const pictures = new Map<string, Picture>();

export function setArtTimeScale(scale: number) {
  timeScale = Math.max(0, scale);
}

/** 그림을 미리 받아 둔다(묶음을 받을 때 그 묶음이 쓰는 것) */
export function preloadArt(url: string): Picture {
  const found = pictures.get(url);
  if (found) return found;
  const picture: Picture = { image: new Image(), ready: false };
  picture.image.decoding = "async";
  picture.image.onload = () => {
    picture.ready = true;
  };
  picture.image.onerror = () => {
    // 못 받았으면 다음에 다시 받는다
    pictures.delete(url);
  };
  picture.image.src = url;
  pictures.set(url, picture);
  return picture;
}

function shader(context: WebGLRenderingContext, type: number, source: string) {
  const made = context.createShader(type)!;
  context.shaderSource(made, source);
  context.compileShader(made);
  return made;
}

function surface(): WebGLRenderingContext | null {
  if (broken || typeof document === "undefined") return null;
  if (gl && canvas?.isConnected) return gl;
  canvas = document.createElement("canvas");
  canvas.className = "fx-art";
  canvas.setAttribute("aria-hidden", "true");
  const context = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false });
  if (!context) {
    broken = true;
    canvas = null;
    return null;
  }
  const program = context.createProgram()!;
  context.attachShader(program, shader(context, context.VERTEX_SHADER, VERTEX));
  context.attachShader(program, shader(context, context.FRAGMENT_SHADER, FRAGMENT));
  context.linkProgram(program);
  if (!context.getProgramParameter(program, context.LINK_STATUS)) {
    if (import.meta.env.DEV) console.warn("[fx] art shader", context.getProgramInfoLog(program));
    broken = true;
    canvas = null;
    return null;
  }
  context.useProgram(program);
  context.bindBuffer(context.ARRAY_BUFFER, context.createBuffer());
  context.bufferData(context.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), context.STATIC_DRAW);
  const position = context.getAttribLocation(program, "a");
  context.enableVertexAttribArray(position);
  context.vertexAttribPointer(position, 2, context.FLOAT, false, 0, 0);
  context.enable(context.BLEND);
  context.blendFunc(context.ONE, context.ONE_MINUS_SRC_ALPHA);
  uniforms = {};
  for (const name of ["view", "at", "half_", "turn", "flip", "color", "core", "wipe", "reveal", "tail", "fade", "alpha", "solid", "seed"]) {
    uniforms[name] = context.getUniformLocation(program, name);
  }
  // 앱이 뒤로 갔다 오면 그리기 맥락을 잃을 수 있다: 다음에 새로 만든다
  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    drop();
  });
  document.body.appendChild(canvas);
  gl = context;
  for (const picture of pictures.values()) picture.texture = undefined;
  fit();
  window.addEventListener("resize", fit);
  return gl;
}

function drop() {
  cancelAnimationFrame(frame);
  frame = 0;
  items = [];
  canvas?.remove();
  canvas = null;
  gl = null;
  window.removeEventListener("resize", fit);
}

function fit() {
  if (!canvas || !gl) return;
  // 번지는 빛이라 1.5배면 충분하다(큰 화면·고해상도 휴대폰에서 그릴 점을 줄인다)
  dpr = Math.min(1.5, window.devicePixelRatio || 1);
  canvas.width = Math.round(window.innerWidth * dpr);
  canvas.height = Math.round(window.innerHeight * dpr);
  gl.viewport(0, 0, canvas.width, canvas.height);
}

function textureOf(context: WebGLRenderingContext, picture: Picture): WebGLTexture | null {
  if (picture.texture) return picture.texture;
  const texture = context.createTexture();
  context.bindTexture(context.TEXTURE_2D, texture);
  context.texParameteri(context.TEXTURE_2D, context.TEXTURE_WRAP_S, context.CLAMP_TO_EDGE);
  context.texParameteri(context.TEXTURE_2D, context.TEXTURE_WRAP_T, context.CLAMP_TO_EDGE);
  context.texParameteri(context.TEXTURE_2D, context.TEXTURE_MIN_FILTER, context.LINEAR);
  context.texParameteri(context.TEXTURE_2D, context.TEXTURE_MAG_FILTER, context.LINEAR);
  try {
    context.texImage2D(context.TEXTURE_2D, 0, context.LUMINANCE, context.LUMINANCE, context.UNSIGNED_BYTE, picture.image);
  } catch {
    // 다른 출처의 그림(CDN)이라 올릴 수 없으면 img로 보여 준다
    broken = true;
    drop();
    return null;
  }
  picture.texture = texture;
  return texture;
}

const outCubic = (t: number) => 1 - (1 - t) ** 3;
const travel = (ease: ArtOptions["ease"], t: number) => (ease === "in" ? t * t * t : ease === "linear" ? t : outCubic(t));

function tick(now: number) {
  frame = 0;
  const context = gl;
  if (!context || !canvas) return;
  const dt = Math.min(50, now - last) * timeScale;
  last = now;
  context.clearColor(0, 0, 0, 0);
  context.clear(context.COLOR_BUFFER_BIT);
  context.uniform2f(uniforms.view, window.innerWidth, window.innerHeight);
  const alive: Item[] = [];
  for (const item of items) {
    if (item.wait > 0) {
      item.wait -= dt;
      alive.push(item);
      continue;
    }
    const picture = pictures.get(item.url);
    if (picture?.ready) {
      const t = Math.min(1, item.age / item.life);
      const texture = textureOf(context, picture);
      if (!texture) return;
      context.bindTexture(context.TEXTURE_2D, texture);
      const [g0, g1] = item.grow ?? [1, 1];
      const scale = g0 + (g1 - g0) * outCubic(t);
      const move = travel(item.ease, t);
      const h = (item.height * scale) / 2;
      const w = h * (picture.image.naturalWidth / Math.max(1, picture.image.naturalHeight)) * (item.stretch ?? 1);
      const rad = (((item.angle ?? 0) + (item.spin ?? 0) * outCubic(t)) * Math.PI) / 180;
      const reveal = Math.min(1, t / Math.max(0.01, item.reveal ?? 0.3));
      const fadeAt = item.fade ?? 0.45;
      const fade = Math.max(0, (t - fadeAt) / Math.max(0.01, 1 - fadeAt));
      context.uniform2f(uniforms.at, item.x + (item.dx ?? 0) * move, item.y + (item.dy ?? 0) * move);
      context.uniform2f(uniforms.half_, w, h);
      context.uniform2f(uniforms.turn, Math.cos(rad), Math.sin(rad));
      context.uniform1f(uniforms.flip, item.flip ? -1 : 1);
      context.uniform3f(uniforms.color, item.color[0] / 255, item.color[1] / 255, item.color[2] / 255);
      const core = item.core ?? [255, 255, 255];
      context.uniform3f(uniforms.core, core[0] / 255, core[1] / 255, core[2] / 255);
      context.uniform1f(uniforms.wipe, WIPES[item.wipe ?? "none"]);
      context.uniform1f(uniforms.reveal, reveal);
      context.uniform1f(uniforms.tail, item.trail ? Math.max(0, (t - (item.reveal ?? 0.3) * 0.5) / (1 - (item.reveal ?? 0.3) * 0.5)) : 0);
      context.uniform1f(uniforms.fade, fade);
      context.uniform1f(uniforms.alpha, (item.alpha ?? 1) * (item.wipe && item.wipe !== "none" ? 1 : Math.min(1, t / 0.06 + 0.25)));
      context.uniform1f(uniforms.solid, item.solid ?? 0);
      context.uniform1f(uniforms.seed, item.seed);
      context.drawArrays(context.TRIANGLE_STRIP, 0, 4);
    } else if (item.age > 220) {
      // 아직 못 받은 그림은 때를 놓치면 그리지 않는다
      continue;
    }
    item.age += dt;
    if (item.age < item.life) alive.push(item);
  }
  items = alive;
  if (items.length) frame = requestAnimationFrame(tick);
  else context.clear(context.COLOR_BUFFER_BIT);
}

/** WebGL 없이: 흑백 그림을 screen 합성으로 얹는다(색은 filter로 어림) */
function plain(options: ArtOptions) {
  const picture = preloadArt(options.url);
  const node = document.createElement("img");
  node.src = options.url;
  node.alt = "";
  node.className = "board-fx-sprite fx-art-plain";
  const ratio = picture.ready ? picture.image.naturalWidth / Math.max(1, picture.image.naturalHeight) : 1;
  const w = options.height * ratio * (options.stretch ?? 1);
  const [r, g, b] = options.color;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const span = max - min || 1;
  const hue = 60 * (max === r ? ((g - b) / span + 6) % 6 : max === g ? (b - r) / span + 2 : (r - g) / span + 4);
  Object.assign(node.style, {
    position: "fixed",
    zIndex: "42",
    pointerEvents: "none",
    mixBlendMode: "screen",
    left: `${options.x - w / 2}px`,
    top: `${options.y - options.height / 2}px`,
    width: `${w}px`,
    height: `${options.height}px`,
    filter: max - min > 20 ? `brightness(0.55) sepia(1) saturate(9) hue-rotate(${hue - 38}deg) brightness(1.6)` : "",
  });
  document.body.appendChild(node);
  const k = 1 / Math.max(options.speed, 0.05);
  const [g0, g1] = options.grow ?? [1, 1];
  const angle = options.angle ?? 0;
  const flip = options.flip ? -1 : 1;
  const animation = node.animate(
    [
      { opacity: 0, scale: `${g0 * flip} ${g0}`, rotate: `${angle}deg`, translate: "0 0" },
      { opacity: options.alpha ?? 1, offset: 0.12 },
      { opacity: options.alpha ?? 1, offset: options.fade ?? 0.45 },
      { opacity: 0, scale: `${g1 * flip} ${g1}`, rotate: `${angle + (options.spin ?? 0)}deg`, translate: `${options.dx ?? 0}px ${options.dy ?? 0}px` },
    ],
    { duration: options.ms * k, delay: (options.delay ?? 0) * k, fill: "both", easing: "ease-out" },
  );
  animation.onfinish = animation.oncancel = () => node.remove();
}

export function playArt(options: ArtOptions) {
  if (typeof document === "undefined") return;
  if (!surface()) {
    plain(options);
    return;
  }
  preloadArt(options.url);
  if (items.length >= MAX_ITEMS) items.shift();
  const speed = Math.max(0.05, options.speed);
  items.push({ ...options, age: 0, life: Math.max(40, options.ms / speed), wait: (options.delay ?? 0) / speed, seed: Math.random() * 60 });
  if (!frame) {
    last = performance.now();
    frame = requestAnimationFrame(tick);
  }
}

/** 되감기·초기화 때 모두 지운다 */
export function clearArt() {
  items = [];
  document.querySelectorAll(".fx-art-plain").forEach((node) => node.remove());
  if (gl && canvas) {
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
  }
}

/** 색상각 → 연출 색(밝고 선명하게) */
export function artColor(hue: number): Rgb {
  const h = ((hue % 360) + 360) % 360;
  const s = 0.95;
  const l = 0.56;
  const k = (n: number) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => Math.round((l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)))) * 255);
  return [f(0), f(8), f(4)];
}
