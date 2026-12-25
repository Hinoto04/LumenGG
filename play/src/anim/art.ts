/**
 * 빛 그림 연출(fx 단계 art): 흑백 그림(play/public/effects/fx_*.webp)에 카드마다 색을 입혀 그린다.
 * 그림은 밝기만 담고, 나타나는 방향·쓸려 지나가는 꼬리·일렁임·흩어지며 사라지는 모습은 여기서 만든다.
 *
 * 그림 위에는 그 모양을 이루는 빛 알갱이(dust)를 함께 그린다. 그림의 밝은 곳에서 뽑은 점들을 GPU가 움직여
 * 모여들고, 반짝이고, 흩어진다. 그림마다 얼마나 또렷하고 얼마나 흩어지는지는 anim/looks.ts가 정한다.
 *
 * 화면 전체를 덮는 WebGL 캔버스 하나에 모두 그린다(그림이 있을 때만 돈다). WebGL을 못 쓰면 img로 단순하게 보여 준다.
 * 길이는 ×1 기준(ms)이고, 부르는 쪽이 배속(speed)을 넘긴다. 역경직·슬로 모션(timeWarp)도 함께 받는다.
 */

import { isRefinedFx } from "../fx/style";
import { lookOf, type Look } from "./looks";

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
  look: Look;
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
uniform float wipe, reveal, tail, fade, alpha, solid, seed, time, warp, blur, refined;
float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1)) + seed) * 4375.5453); }
float value(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1., 0.)), f.x), mix(hash(i + vec2(0., 1.)), hash(i + vec2(1., 1.)), f.x), f.y);
}
float lit(vec2 p) {
  // 그림 끝까지 결이 있는 그림은 네모난 경계가 보이므로 가장자리를 흐린다
  vec2 inside = smoothstep(vec2(0.), vec2(.07), min(p, 1. - p));
  return texture2D(tex, p).r * inside.x * inside.y;
}
void main() {
  vec2 c = uv - .5;
  // 바깥으로 흘러 나가는 결을 따라 일렁인다
  vec2 flow = vec2(value(uv * 5. + vec2(time * 1.3, -time * 2.1)), value(uv * 5. + vec2(9. - time * 1.7, time * 1.9))) - .5;
  vec2 at = uv + flow * warp * (.5 + fade * 1.6);
  float light = lit(at);
  if (blur > .01) {
    // 선으로 된 그림은 번지게 해서 형체만 남은 빛으로 만든다
    float r = blur * .022, sum = light * .16;
    sum += (lit(at + vec2(r, 0.)) + lit(at - vec2(r, 0.)) + lit(at + vec2(0., r)) + lit(at - vec2(0., r))) * .12;
    r *= 2.1;
    sum += (lit(at + vec2(r, r) * .7) + lit(at - vec2(r, r) * .7) + lit(at + vec2(r, -r) * .7) + lit(at - vec2(r, -r) * .7)) * .09;
    light = mix(light, sum, min(1., blur * 1.15));
  }
  // 밝기가 고르지 않고 결을 따라 흐른다
  float vein = value(vec2(uv.x * 9. + time * 1.5, uv.y * 9. - time * 3.));
  light *= 1. + (vein - .5) * min(.7, warp * 9.);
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
  vec3 rgb;
  float outAlpha;
  if (refined > .5) {
    // 신규 스타일: 낮은 밝기가 탁하게 타지 않게 색조를 유지하고, 중심부만 흰 심으로 남긴다
    vec3 deep = color * mix(vec3(.45), color, .4);
    vec3 tone = mix(mix(deep, color, smoothstep(.05, .48, light)), core, smoothstep(.78, 1.08, light));
    rgb = tone * min(1., light * 1.08);
    outAlpha = min(1., light * mix(.44, 1., solid));
  } else {
    // 기존 스타일: 옅은 곳은 짙은 색, 밝은 곳은 흰 심: 색이 타오르는 것처럼 보인다
    vec3 deep = color * color * 1.05;
    vec3 tone = mix(mix(deep, color, smoothstep(.04, .42, light)), core, smoothstep(.6, 1.04, light));
    rgb = tone * min(1., light * 1.3);
    outAlpha = light * mix(.32, 1., solid);
  }
  gl_FragColor = vec4(rgb, outAlpha);
}`;

/** 빛 알갱이: 그림의 밝은 점마다 하나. 자리는 모두 여기(GPU)서 계산하므로 수백 개를 띄워도 가볍다 */
const DUST_VERTEX = `
attribute vec2 p;
attribute vec4 r;
uniform vec2 view, at, half_, turn, drift;
uniform float flip, t, wipe, reveal, gather, scatter, px, seed, rise;
varying float glow;
varying float heat;
void main() {
  float order = 0.;
  if (wipe > 5.5) order = atan(p.x, p.y) / 6.2832 + .5;
  else if (wipe > 4.5) order = length(p) * .9;
  else if (wipe > 3.5) order = p.y * .5 + .5;
  else if (wipe > 2.5) order = .5 - p.y * .5;
  else if (wipe > 1.5) order = .5 - p.x * .5;
  else if (wipe > .5) order = p.x * .5 + .5;
  float birth = wipe > .5 ? order * reveal * .9 + r.x * .1 : r.x * .16;
  float age = (t - birth) / max(.08, (1. - birth) * (.55 + .45 * r.y));
  if (t < birth || age >= 1.) { gl_Position = vec4(3., 3., 0., 1.); gl_PointSize = 0.; glow = 0.; heat = 0.; return; }
  float a = r.w * 6.2832;
  vec2 away = vec2(cos(a), sin(a));
  vec2 swirl = vec2(sin(p.y * 6. + seed + age * 3.), cos(p.x * 6. - seed + age * 3.));
  float come = 1. - smoothstep(0., .3, age);
  float leave = age * age;
  vec2 q = p + (away * .8 + normalize(p + .001) * .5) * come * gather;
  q += (normalize(p + .001) * .45 + away * .35 + swirl * .4) * leave * scatter * (.4 + r.z);
  q *= half_;
  q.x *= flip;
  q = at + vec2(q.x * turn.x - q.y * turn.y, q.x * turn.y + q.y * turn.x);
  q.y -= leave * rise * max(half_.x, half_.y) * (.5 + r.z);
  q += drift * leave * r.y;
  gl_Position = vec4(q.x / view.x * 2. - 1., 1. - q.y / view.y * 2., 0., 1.);
  float big = .55 + 2.3 * r.z * r.z * r.z;
  gl_PointSize = px * big * (1. - age * .55) * (1. + come * .5);
  heat = 1. - age;
  glow = min(1., age * 9.) * pow(1. - age, .8) * (.72 + .28 * sin(age * 34. + r.w * 40.));
}`;

const DUST_FRAGMENT = `
precision mediump float;
uniform vec3 color;
uniform float alpha;
varying float glow;
varying float heat;
void main() {
  float d = length(gl_PointCoord - .5) * 2.;
  if (d > 1.) discard;
  float halo = (1. - d) * (1. - d);
  float core = exp(-d * d * 14.);
  vec3 rgb = mix(color, vec3(1.), .25 + .45 * heat) * core + color * halo * .55;
  gl_FragColor = vec4(rgb * glow * alpha, (core * .3 + halo * .06) * glow * alpha);
}`;

/** 그림마다 뽑아 두는 점의 수(신규 스타일은 그릴 때 320으로 줄인다) */
const DUST = 760;
const REFINED_DUST = 320;

let canvas: HTMLCanvasElement | null = null;
let gl: WebGLRenderingContext | null = null;
let broken = false;
let uniforms: Record<string, WebGLUniformLocation | null> = {};
let paint: WebGLProgram | null = null;
let quad: WebGLBuffer | null = null;
let dust: { program: WebGLProgram; uniforms: Record<string, WebGLUniformLocation | null>; p: number; r: number } | null = null;
let items: Item[] = [];
let frame = 0;
let last = 0;
let dpr = 1;
let timeScale = 1;

interface Picture {
  image: HTMLImageElement;
  ready: boolean;
  texture?: WebGLTexture | null;
  /** 밝은 곳에서 뽑은 점(-1~1)과 난수 넷. 뽑지 못하면 null */
  points?: Float32Array | null;
  buffer?: WebGLBuffer | null;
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

/** 그림의 밝은 곳에서 점을 뽑는다(밝을수록 많이). 순서가 섞여 있어 앞에서부터 몇 개만 써도 고르다 */
function pointsOf(picture: Picture): Float32Array | null {
  if (picture.points !== undefined) return picture.points;
  picture.points = null;
  try {
    const wide = picture.image.naturalWidth >= picture.image.naturalHeight;
    const ratio = picture.image.naturalWidth / Math.max(1, picture.image.naturalHeight);
    const w = wide ? 128 : Math.max(8, Math.round(128 * ratio));
    const h = wide ? Math.max(8, Math.round(128 / ratio)) : 128;
    const board = document.createElement("canvas");
    board.width = w;
    board.height = h;
    const g = board.getContext("2d", { willReadFrequently: true })!;
    g.drawImage(picture.image, 0, 0, w, h);
    const { data } = g.getImageData(0, 0, w, h);
    const sums = new Float32Array(w * h);
    let total = 0;
    for (let i = 0; i < w * h; i++) {
      const light = data[i * 4] / 255;
      total += light < 0.12 ? 0 : light ** 1.6;
      sums[i] = total;
    }
    if (total > 0) {
      const points = new Float32Array(DUST * 6);
      for (let n = 0; n < DUST; n++) {
        const want = Math.random() * total;
        let low = 0;
        let high = sums.length - 1;
        while (low < high) {
          const mid = (low + high) >> 1;
          if (sums[mid] < want) low = mid + 1;
          else high = mid;
        }
        points.set([((low % w) + Math.random()) / w * 2 - 1, (Math.floor(low / w) + Math.random()) / h * 2 - 1, Math.random(), Math.random(), Math.random(), Math.random()], n * 6);
      }
      picture.points = points;
    }
  } catch {
    /* 다른 출처의 그림이라 읽을 수 없다: 알갱이 없이 그린다 */
  }
  return picture.points;
}

const WIPE_ORDER: Record<ArtWipe, (x: number, y: number) => number> = {
  none: () => 0,
  right: (x) => x / 2 + 0.5,
  left: (x) => 0.5 - x / 2,
  up: (_x, y) => 0.5 - y / 2,
  down: (_x, y) => y / 2 + 0.5,
  out: (x, y) => Math.hypot(x, y) * 0.9,
  turn: (x, y) => Math.atan2(x, y) / 6.2832 + 0.5,
};

/**
 * 그림의 밝은 곳에서 n자리를 골라 화면 좌표와 그 자리가 그려지는 때(ms ×1)를 돌려준다.
 * 그림이 지나간 자리에서 파티클을 떨어뜨리는 데 쓴다(fx/recipe.ts). 아직 못 받은 그림이면 비어 있다.
 */
export function spotsOn(options: Pick<ArtOptions, "url" | "x" | "y" | "height" | "stretch" | "angle" | "flip" | "wipe" | "reveal" | "ms" | "delay" | "grow">, n: number): { x: number; y: number; at: number; out: number }[] {
  const picture = pictures.get(options.url);
  const points = picture?.ready ? pointsOf(picture) : null;
  if (!picture || !points) return [];
  const grown = options.grow ? options.grow[0] + (options.grow[1] - options.grow[0]) * 0.8 : 1;
  const h = (options.height * grown) / 2;
  const w = h * (picture.image.naturalWidth / Math.max(1, picture.image.naturalHeight)) * (options.stretch ?? 1);
  const rad = ((options.angle ?? 0) * Math.PI) / 180;
  const order = WIPE_ORDER[options.wipe ?? "none"];
  const span = options.wipe && options.wipe !== "none" ? (options.reveal ?? 0.3) * 0.9 : 0.3;
  return Array.from({ length: n }, () => {
    const k = Math.floor(Math.random() * DUST) * 6;
    const px = points[k] * w * (options.flip ? -1 : 1);
    const py = points[k + 1] * h;
    const dx = px * Math.cos(rad) - py * Math.sin(rad);
    const dy = px * Math.sin(rad) + py * Math.cos(rad);
    const when = options.wipe && options.wipe !== "none" ? order(points[k], points[k + 1]) : Math.random();
    return { x: options.x + dx, y: options.y + dy, at: (options.delay ?? 0) + when * span * options.ms, out: (Math.atan2(dy, dx) * 180) / Math.PI };
  });
}

/** 색을 입힌 작은 그림(날아가는 빛의 머리에 얹는다). 밝기를 투명도로 쓴다. 아직 못 받았으면 null */
const tints = new Map<string, HTMLCanvasElement>();
export function tinted(url: string, color: Rgb): HTMLCanvasElement | null {
  const picture = preloadArt(url);
  if (!picture.ready) return null;
  const key = `${url}|${color.map((v) => v >> 4)}`;
  const found = tints.get(key);
  if (found) return found;
  const scale = 160 / Math.max(picture.image.naturalWidth, picture.image.naturalHeight);
  const board = document.createElement("canvas");
  board.width = Math.max(1, Math.round(picture.image.naturalWidth * scale));
  board.height = Math.max(1, Math.round(picture.image.naturalHeight * scale));
  const g = board.getContext("2d", { willReadFrequently: true })!;
  try {
    g.drawImage(picture.image, 0, 0, board.width, board.height);
    const sheet = g.getImageData(0, 0, board.width, board.height);
    for (let i = 0; i < sheet.data.length; i += 4) {
      const light = sheet.data[i] / 255;
      const white = Math.max(0, light - 0.55) / 0.45;
      for (let c = 0; c < 3; c++) sheet.data[i + c] = color[c] + (255 - color[c]) * (0.25 + 0.75 * white);
      sheet.data[i + 3] = Math.min(255, light * 330);
    }
    g.putImageData(sheet, 0, 0);
  } catch {
    return null;
  }
  if (tints.size > 80) tints.clear();
  tints.set(key, board);
  return board;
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
  const link = (vertex: string, fragment: string) => {
    const made = context.createProgram()!;
    context.attachShader(made, shader(context, context.VERTEX_SHADER, vertex));
    context.attachShader(made, shader(context, context.FRAGMENT_SHADER, fragment));
    // 두 프로그램 모두 자리 0에 첫 속성을 둔다
    context.bindAttribLocation(made, 0, vertex === VERTEX ? "a" : "p");
    context.linkProgram(made);
    if (context.getProgramParameter(made, context.LINK_STATUS)) return made;
    if (import.meta.env.DEV) console.warn("[fx] art shader", context.getProgramInfoLog(made));
    return null;
  };
  const program = link(VERTEX, FRAGMENT);
  if (!program) {
    broken = true;
    canvas = null;
    return null;
  }
  paint = program;
  const specks = link(DUST_VERTEX, DUST_FRAGMENT);
  dust = specks && { program: specks, uniforms: {}, p: 0, r: context.getAttribLocation(specks, "r") };
  if (dust) for (const name of ["view", "at", "half_", "turn", "drift", "flip", "t", "wipe", "reveal", "gather", "scatter", "px", "seed", "rise", "color", "alpha"]) dust.uniforms[name] = context.getUniformLocation(dust.program, name);
  context.useProgram(program);
  quad = context.createBuffer();
  context.bindBuffer(context.ARRAY_BUFFER, quad);
  context.bufferData(context.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), context.STATIC_DRAW);
  context.enableVertexAttribArray(0);
  context.enable(context.BLEND);
  context.blendFunc(context.ONE, context.ONE_MINUS_SRC_ALPHA);
  uniforms = {};
  for (const name of ["view", "at", "half_", "turn", "flip", "color", "core", "wipe", "reveal", "tail", "fade", "alpha", "solid", "seed", "time", "warp", "blur", "refined"]) {
    uniforms[name] = context.getUniformLocation(program, name);
  }
  // 앱이 뒤로 갔다 오면 그리기 맥락을 잃을 수 있다: 다음에 새로 만든다
  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    drop();
  });
  document.body.appendChild(canvas);
  gl = context;
  for (const picture of pictures.values()) picture.texture = picture.buffer = undefined;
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
  const refined = isRefinedFx();
  context.useProgram(paint);
  context.uniform2f(uniforms.view, window.innerWidth, window.innerHeight);
  context.uniform1f(uniforms.refined, refined ? 1 : 0);
  context.bindBuffer(context.ARRAY_BUFFER, quad);
  context.vertexAttribPointer(0, 2, context.FLOAT, false, 0, 0);
  /** 그림을 다 그린 뒤 그 위에 얹을 알갱이 */
  const specks: (() => void)[] = [];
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
      const { look } = item;
      context.uniform1f(uniforms.time, item.age / 1000);
      context.uniform1f(uniforms.warp, look.warp);
      context.uniform1f(uniforms.blur, look.blur);
      context.uniform1f(uniforms.alpha, (item.alpha ?? 1) * look.ink * (item.wipe && item.wipe !== "none" ? 1 : Math.min(1, t / 0.06 + 0.25)));
      const solid = item.solid ?? (refined ? look.solid ?? 0 : 0);
      context.uniform1f(uniforms.solid, solid);
      context.uniform1f(uniforms.seed, item.seed);
      context.drawArrays(context.TRIANGLE_STRIP, 0, 4);
      if (dust && look.dust > 0 && (refined ? solid < 0.7 : !item.solid)) {
        const x = item.x + (item.dx ?? 0) * move;
        const y = item.y + (item.dy ?? 0) * move;
        const cos = Math.cos(rad);
        const sin = Math.sin(rad);
        specks.push(() => sprinkle(context, item, picture, { t, x, y, w, h, cos, sin, reveal: item.reveal ?? 0.3 }, refined));
      }
    } else if (item.age > 220) {
      // 아직 못 받은 그림은 때를 놓치면 그리지 않는다
      continue;
    }
    item.age += dt;
    if (item.age < item.life) alive.push(item);
  }
  if (specks.length && dust) {
    context.useProgram(dust.program);
    context.uniform2f(dust.uniforms.view, window.innerWidth, window.innerHeight);
    for (const draw of specks) draw();
    context.disableVertexAttribArray(dust.r);
  }
  items = alive;
  if (items.length) frame = requestAnimationFrame(tick);
  else context.clear(context.COLOR_BUFFER_BIT);
}

/** 그림 하나의 빛 알갱이를 그린다 */
function sprinkle(context: WebGLRenderingContext, item: Item, picture: Picture, at: { t: number; x: number; y: number; w: number; h: number; cos: number; sin: number; reveal: number }, refined: boolean) {
  if (!dust) return;
  if (picture.buffer === undefined) {
    const points = pointsOf(picture);
    picture.buffer = null;
    if (points) {
      picture.buffer = context.createBuffer();
      context.bindBuffer(context.ARRAY_BUFFER, picture.buffer);
      context.bufferData(context.ARRAY_BUFFER, points, context.STATIC_DRAW);
    }
  }
  if (!picture.buffer) return;
  const { look } = item;
  const u = dust.uniforms;
  context.bindBuffer(context.ARRAY_BUFFER, picture.buffer);
  context.vertexAttribPointer(0, 2, context.FLOAT, false, 24, 0);
  context.enableVertexAttribArray(dust.r);
  context.vertexAttribPointer(dust.r, 4, context.FLOAT, false, 24, 8);
  context.uniform2f(u.at, at.x, at.y);
  context.uniform2f(u.half_, at.w, at.h);
  context.uniform2f(u.turn, at.cos, at.sin);
  context.uniform2f(u.drift, 0, 0);
  context.uniform1f(u.flip, item.flip ? -1 : 1);
  context.uniform1f(u.t, at.t);
  context.uniform1f(u.wipe, WIPES[item.wipe ?? "none"]);
  context.uniform1f(u.reveal, at.reveal);
  context.uniform1f(u.gather, look.gather);
  context.uniform1f(u.scatter, look.scatter);
  context.uniform1f(u.rise, look.rise);
  context.uniform1f(u.seed, item.seed);
  // 알갱이 크기는 그림 크기를 조금만 따라간다(커도 뭉개지지 않고 작아도 보이게)
  const small = Math.min(window.innerWidth, window.innerHeight) / 100;
  context.uniform1f(u.px, dpr * (small * 0.55 + at.h * 0.022));
  context.uniform3f(u.color, item.color[0] / 255, item.color[1] / 255, item.color[2] / 255);
  context.uniform1f(u.alpha, Math.min(1, (item.alpha ?? 1) * 1.05));
  // 화면에서 차지하는 넓이만큼만 뿌린다
  const area = (at.w * at.h) / (small * small);
  const count = refined ? Math.min(REFINED_DUST, Math.round((50 + area * 2.6) * look.dust)) : Math.min(DUST, Math.round((90 + area * 5) * look.dust));
  context.drawArrays(context.POINTS, 0, count);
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
  const look = lookOf(options.name);
  const speed = Math.max(0.05, options.speed);
  items.push({ ...options, age: 0, life: Math.max(40, options.ms / speed), wait: (options.delay ?? 0) / speed, seed: Math.random() * 60, look });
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

/** 색상각 → 연출 색(신규 스타일은 보드 톤에 맞게 채도를 절제) */
export function artColor(hue: number): Rgb {
  const h = ((hue % 360) + 360) % 360;
  const refined = isRefinedFx();
  const s = refined ? 0.74 : 0.95;
  const l = refined ? 0.58 : 0.56;
  const k = (n: number) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => Math.round((l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)))) * 255);
  return [f(0), f(8), f(4)];
}
