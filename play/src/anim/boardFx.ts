/**
 * 보드 위 실제 카드 자리에서 움직이는 그림 연출(블랙 다트, 니들 스파이크, 엔드리스 발라레의 천 띠).
 *
 * 그림은 play/public/effects/(원본·프롬프트: docs/CARD_EFFECT_IMAGES.md). 검은 바탕 그림은 screen 합성으로
 * 빛만 남기고, 초록을 지운 그림(다트·천 띠)은 투명 webp를 그대로 얹는다.
 * 화면 좌표(fixed)에 img를 만들어 Web Animations로 움직이고, 끝나면 지운다. 카드가 화면에 없으면 하지 않는다.
 * 길이는 ×1 기준(ms)이고, 부르는 쪽이 배속(speed)을 넘긴다.
 */

import { getFxFlash } from "../fx/style";
import { playFxSound } from "../sound/sfx";
import { clearArt } from "./art";
import { along, burst, stream, clearParticles, missile } from "./particles";
import { clearTimeWarp } from "./timeWarp";

/** 개발용(연출 편집기): 아직 effects/에 없는 그림을 이름 → 주소(data URL 등)로 대신 쓴다 */
const imageOverrides = new Map<string, string>();

export function setEffectImageOverrides(images: Record<string, string>) {
  imageOverrides.clear();
  for (const [name, url] of Object.entries(images)) imageOverrides.set(name, url);
}

export function effectUrl(name: string): string {
  return imageOverrides.get(name) ?? `${import.meta.env.BASE_URL}effects/${name}.webp`;
}

/** 검은 바탕 그림은 층 전체를 screen으로 합성한다(층이 쌓임 맥락이라 그림마다 걸면 보드와 섞이지 않는다). */
const layers: Partial<Record<"plain" | "glow", HTMLDivElement>> = {};
let timers: ReturnType<typeof setTimeout>[] = [];
let nodes: HTMLElement[] = [];
let cleanups: (() => void)[] = [];

function host(glow = false): HTMLDivElement {
  const key = glow ? "glow" : "plain";
  const found = layers[key];
  if (found?.isConnected) return found;
  const layer = document.createElement("div");
  layer.className = `board-fx ${glow ? "is-glow" : ""}`;
  layer.setAttribute("aria-hidden", "true");
  document.body.appendChild(layer);
  layers[key] = layer;
  return layer;
}

interface SpriteOptions {
  /** 그림 이름(effects/<name>.webp) */
  name: string;
  /** 기준점(화면 좌표) */
  x: number;
  y: number;
  width: number;
  height: number;
  /** 그림 안에서 기준점이 놓일 자리(0~1). 회전도 이 점을 중심으로 한다 */
  originX?: number;
  originY?: number;
  /** 기울기(도) */
  angle?: number;
  /** 검은 바탕 그림이면 true(screen 합성) */
  glow?: boolean;
  className?: string;
}

function sprite(options: SpriteOptions): HTMLImageElement {
  const { name, x, y, width, height, originX = 0.5, originY = 0.5, angle = 0, glow = false } = options;
  const image = document.createElement("img");
  image.src = effectUrl(name);
  image.alt = "";
  image.draggable = false;
  image.className = `board-fx-sprite ${options.className ?? ""}`;
  Object.assign(image.style, {
    left: `${x - width * originX}px`,
    top: `${y - height * originY}px`,
    width: `${width}px`,
    height: `${height}px`,
    transformOrigin: `${originX * 100}% ${originY * 100}%`,
    rotate: `${angle}deg`,
    opacity: "0",
  });
  host(glow).appendChild(image);
  nodes.push(image);
  return image;
}

function at(ms: number, fn: () => void) {
  timers.push(setTimeout(fn, ms));
}

function remove(node: HTMLElement, ms: number) {
  at(ms, () => node.remove());
}

// ---------------------------------------------------------------------------- 상대 몸(명치)

/**
 * 상대 플레이어를 맞히는 연출의 과녁: 그 플레이어의 손패 쪽(명치). 카드 데미지 타격과 같은 자리를 친다.
 * 카드 id 대신 bodyId(쪽)을 넘기면 카드 자리를 찾는 함수들이 이 자리를 돌려준다.
 */
const BODY = "@body:";
export const bodyId = (side: string) => `${BODY}${side}`;
const bodySide = (id: string | undefined) => (id && id.startsWith(BODY) ? id.slice(BODY.length) : null);

/** 그 쪽 손패 자리(상대 손패 줄, 내 손패면 카드 묶음) */
export function handTarget(side: string): HTMLElement | null {
  const zones = [...document.querySelectorAll<HTMLElement>(`[data-drop-owner="${side}"][data-drop-zone="hand"]`)].filter(
    (element) => element.getBoundingClientRect().width > 0 && !element.closest(".fx-layer, .move-layer, .stat-layer"),
  );
  const zone = zones[0];
  if (!zone) return null;
  const cards = zone.querySelector<HTMLElement>(".hand-cards");
  return cards && cards.getBoundingClientRect().width > 0 ? cards : zone;
}

/**
 * 명치 자리: 손패 가운데에 카드 한 장 크기로 놓은 사각형. 상대 손패처럼 화면 위로 반쯤 나가 있으면
 * 보이는 가장자리 쪽으로 당겨 넣는다(연출이 화면 밖에 그려지지 않게).
 */
export function bodyRect(side: string): DOMRect | null {
  const hand = handTarget(side);
  if (!hand) return null;
  const rect = hand.getBoundingClientRect();
  const sample = document.querySelector<HTMLElement>(".battle-zone .card")?.getBoundingClientRect();
  const h = sample && sample.height > 4 ? sample.height : (Math.min(window.innerWidth, window.innerHeight) / 100) * 12;
  const w = sample && sample.width > 4 ? sample.width : h * 0.72;
  const cx = rect.left + rect.width / 2;
  const margin = h * 0.3;
  const cy = Math.min(window.innerHeight - margin, Math.max(margin, rect.top + rect.height / 2));
  return new DOMRect(cx - w / 2, cy - h / 2, w, h);
}

function cardRect(instanceId: string | undefined): DOMRect | null {
  if (!instanceId) return null;
  const bodyOf = bodySide(instanceId);
  if (bodyOf) return bodyRect(bodyOf);
  const element = document.querySelector<HTMLElement>(`.battle-zone [data-instance-id="${CSS.escape(instanceId)}"]`);
  const rect = element?.getBoundingClientRect();
  return rect && rect.width > 0 && rect.height > 0 ? rect : null;
}

function cardElement(instanceId: string | undefined): HTMLElement | null {
  if (!instanceId) return null;
  const bodyOf = bodySide(instanceId);
  if (bodyOf) return handTarget(bodyOf);
  return document.querySelector<HTMLElement>(`.battle-zone [data-instance-id="${CSS.escape(instanceId)}"]`);
}

const centerOf = (rect: DOMRect) => ({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });

/** 맞은 카드를 짧게 흔든다(판정 돌진 연출과 겹치지 않게 translate만, 끝나면 원래대로). */
function jolt(element: HTMLElement | null, dx: number, dy: number, duration: number) {
  if (!element) return;
  element.animate(
    [
      { translate: "0px 0px", filter: "brightness(1)" },
      { translate: `${dx}px ${dy}px`, filter: "brightness(2.2)", offset: 0.2 },
      { translate: `${-dx * 0.5}px ${-dy * 0.5}px`, filter: "brightness(1.3)", offset: 0.5 },
      { translate: "0px 0px", filter: "brightness(1)" },
    ],
    { duration, easing: "ease-out" },
  );
}

/** 배틀 존 자리(카드가 없을 때 겨냥할 곳). side: 화면의 내 쪽이면 "me" */
function zoneRect(side: "me" | "opp"): DOMRect | null {
  const rect = document.querySelector<HTMLElement>(`.field-${side} .battle-zone`)?.getBoundingClientRect();
  return rect && rect.width > 0 && rect.height > 0 ? rect : null;
}

// ---------------------------------------------------------------------------- 타오

/**
 * 타오의 손 판정 기술이 들어갔다: 부딪히는 순간 상대 배틀 존 카드에 발바닥 젤리가 위에서 꾹 찍힌다.
 * 말랑하게 눌렸다 튀고, 잠깐 남았다 사라진다.
 */
export function playPawStamp(targetId: string | undefined, fallback: "me" | "opp", speed: number): boolean {
  const target = cardRect(targetId) ?? zoneRect(fallback);
  if (!target) return false;
  const k = 1 / Math.max(speed, 1);
  const c = centerOf(target);
  const size = Math.min(target.width * 0.95, target.height * 0.7);
  const paw = sprite({ name: "tao_paw", x: c.x, y: c.y, width: size, height: size, angle: -8 + Math.random() * 16, className: "is-paw" });
  paw.animate(
    [
      { opacity: 0, scale: "1.9", translate: `0 ${-size * 0.35}px` },
      { opacity: 1, scale: "0.82 0.7", translate: "0 0", offset: 0.22 },
      { opacity: 1, scale: "1.08 1.1", offset: 0.34 },
      { opacity: 1, scale: "1", offset: 0.44 },
      { opacity: 1, scale: "1", offset: 0.82 },
      { opacity: 0, scale: "0.96" },
    ],
    { duration: 1300 * k, easing: "ease-out", fill: "forwards" },
  );
  at(280 * k, () => {
    jolt(cardElement(targetId), 0, size * 0.06, 260 * k);
    burst("paw", c.x, c.y, { speed });
  });
  remove(paw, 1350 * k);
  return true;
}

/**
 * 패왕포효권 -발-로 막았다: 부딪히는 순간 내 배틀 존 카드 앞(상대 쪽)에 젤리 두 개가 손바닥을 펼치듯 커지며 막고,
 * 그 뒤로 푸른 선이 소용돌이치며 퍼진다.
 */
export function playFootGuard(ownId: string | undefined, attackerId: string | undefined, fallback: "me" | "opp", speed: number): boolean {
  const own = cardRect(ownId) ?? zoneRect(fallback);
  if (!own) return false;
  const k = 1 / Math.max(speed, 1);
  const a = centerOf(own);
  const attacker = cardRect(attackerId);
  // 상대 카드 쪽 가장자리에 세운다(상대가 없으면 화면 위·아래 중 상대 필드 쪽)
  const towardY = attacker ? Math.sign(centerOf(attacker).y - a.y) || -1 : fallback === "me" ? -1 : 1;
  const front = { x: a.x, y: a.y + towardY * own.height * 0.32 };
  // 푸른 물결: 고리가 겹겹이 퍼지고 빛 알갱이가 소용돌이친다(파티클)
  const vmin = Math.min(window.innerWidth, window.innerHeight) / 100;
  burst("ripple", front.x, front.y, { speed, scale: Math.max(0.6, Math.min(1.5, own.width / (vmin * 9))) });
  at(200 * k, () => burst("guard", front.x, front.y, { speed, scale: 1.2 }));
  const size = own.width * 0.72;
  for (const dir of [-1, 1]) {
    const paw = sprite({
      name: "tao_paw",
      x: front.x + dir * own.width * 0.3,
      y: front.y,
      width: size,
      height: size,
      angle: dir * 24 + (towardY > 0 ? 180 : 0),
      className: "is-paw",
    });
    paw.animate(
      [
        { opacity: 0, scale: "0.3", translate: `${-dir * size * 0.3}px 0` },
        { opacity: 1, scale: "1.12", translate: "0 0", offset: 0.25 },
        { opacity: 1, scale: "0.94 1.04", offset: 0.36 },
        { opacity: 1, scale: "1", offset: 0.48 },
        { opacity: 1, scale: "1", offset: 0.8 },
        { opacity: 0, scale: "1.06" },
      ],
      { duration: 1250 * k, easing: "ease-out", fill: "forwards" },
    );
    remove(paw, 1300 * k);
  }
  return true;
}

/** 점에서 (ux, uy) 방향으로 화면 끝까지의 거리 */
function toScreenEdge(point: { x: number; y: number }, ux: number, uy: number): number {
  const reach = [
    ux > 0.001 ? (window.innerWidth - point.x) / ux : ux < -0.001 ? -point.x / ux : Infinity,
    uy > 0.001 ? (window.innerHeight - point.y) / uy : uy < -0.001 ? -point.y / uy : Infinity,
  ];
  return Math.max(0, Math.min(...reach));
}

/** 물러남 → 빔이 다 뻗기까지(×1, ms). 판정 돌진·브레이크는 이 뒤에 */
export const BEAM_MS = 1050;
/** 쏘기 시작해 빔이 상대에게 닿기까지(×1, ms) */
export const BEAM_HIT_MS = 530;

/**
 * 패왕포효권 -동-: 카드가 상대 반대쪽으로 살짝 물러났다가, 상대 카드(없으면 상대 배틀 존) 쪽으로 빔을 쏜다.
 * 빔은 상대 카드를 지나 화면 끝까지 뻗는다. 카드가 이미 부서졌으면 그 자리(배틀 존)에서 쏜다. 했으면 true.
 */
export function playBeam(fromId: string | undefined, toId: string | undefined, fallback: "me" | "opp", speed: number, name = "tao_beam"): boolean {
  const from = cardRect(fromId) ?? zoneRect(fallback === "me" ? "opp" : "me");
  const to = cardRect(toId) ?? zoneRect(fallback);
  if (!from || !to) return false;
  const k = 1 / Math.max(speed, 1);
  const a = centerOf(from);
  const b = centerOf(to);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const distance = Math.hypot(dx, dy) || 1;
  const ux = dx / distance;
  const uy = dy / distance;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI;
  // 1) 물러남(0~300ms) → 쏘는 반동 → 제자리
  const back = from.height * 0.14;
  cardElement(fromId)?.animate(
    [
      { translate: "0px 0px" },
      { translate: `${-ux * back}px ${-uy * back}px`, offset: 0.28 },
      { translate: `${-ux * back}px ${-uy * back}px`, offset: 0.36 },
      { translate: `${-ux * back * 1.4}px ${-uy * back * 1.4}px`, filter: "brightness(1.8)", offset: 0.42 },
      { translate: `${-ux * back * 0.6}px ${-uy * back * 0.6}px`, offset: 0.85 },
      { translate: "0px 0px" },
    ],
    { duration: BEAM_MS * 1.25 * k, easing: "ease-out" },
  );
  // 2) 빔: 카드 앞 가장자리에서 그 방향의 화면 끝까지(조금 넘게)
  const start = { x: a.x + ux * (from.height * 0.3 - back), y: a.y + uy * (from.height * 0.3 - back) };
  const length = toScreenEdge(start, ux, uy) + from.width * 0.5;
  const beam = sprite({ name, x: start.x, y: start.y, width: length, height: from.width * 1.35, originX: 0, angle, glow: true });
  const fireAt = 380 * k;
  at(fireAt, () => {
    beam.animate(
      [
        { opacity: 0, scale: "0 0.4" },
        { opacity: 1, scale: "1 1.15", offset: 0.22 },
        { opacity: 1, scale: "1 0.92", offset: 0.4 },
        { opacity: 1, scale: "1 1.05", offset: 0.58 },
        { opacity: 0.9, scale: "1 0.95", offset: 0.75 },
        { opacity: 0, scale: "1 0.3" },
      ],
      { duration: 900 * k, easing: "ease-out", fill: "forwards" },
    );
    at(150 * k, () => jolt(cardElement(toId), ux * 14, uy * 14, 420 * k));
    // 빔이 뻗는 길을 따라 불꽃이 흩어지고, 맞는 자리에서 크게 터진다
    const hue = 42;
    const end = { x: start.x + ux * length, y: start.y + uy * length };
    along("beam", start, end, { speed, hue, delayMs: 200, density: 1.3 });
    at(160 * k, () => burst("impact", b.x, b.y, { speed, hue, scale: 1.5, amount: 1.6 }));
    at(420 * k, () => along("beam", start, end, { speed, hue, density: 0.6 }));
  });
  remove(beam, fireAt + 950 * k);
  return true;
}

// ---------------------------------------------------------------------------- 블랙 다트

/** 조준 → 다트가 날아가 꽂히기까지(×1, ms). 판정 돌진은 이 뒤에 시작한다 */
export const DART_MS = 950;
/** 다트가 꽂히는 때(×1, ms) */
export const DART_HIT_MS = 780;
/** 꽂힌 다트·균열이 남아 있는 시간(돌진이 끝날 때까지) */
const DART_STAY_MS = 1500;

/**
 * 블랙 다트(ST6-004)가 상대 방어·회피를 무시했다: 블랙 다트 카드 위에 원+십자 광원이 켜지고,
 * 다트가 날아가 상대 카드에 비스듬히 꽂히며 그 자리에 균열이 퍼진다. 했으면 true.
 */
export function playDart(fromId: string | undefined, toId: string | undefined, speed: number): boolean {
  const from = cardRect(fromId);
  const to = cardRect(toId);
  if (!from || !to) return false;
  const k = 1 / Math.max(speed, 1);
  const a = centerOf(from);
  const b = centerOf(to);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const distance = Math.hypot(dx, dy) || 1;
  const ux = dx / distance;
  const uy = dy / distance;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI;
  const h = from.height;

  // 1) 조준: 원+십자 광원이 크게 돌며 줄어들어 맞물린다.
  const flareSize = h * 1.7;
  const flare = sprite({ name: "viola_dart_flare", x: a.x, y: a.y, width: flareSize, height: flareSize, glow: true });
  flare.animate(
    [
      { opacity: 0, scale: "1.9", rotate: "-60deg" },
      { opacity: 1, scale: "1", rotate: "0deg", offset: 0.45 },
      { opacity: 1, scale: "1", rotate: "0deg", offset: 0.62 },
      { opacity: 1, scale: "1.35", rotate: "0deg", filter: "brightness(2)", offset: 0.7 },
      { opacity: 0, scale: "0.6", rotate: "0deg" },
    ],
    { duration: 820 * k, easing: "cubic-bezier(.2,.7,.3,1)", fill: "forwards" },
  );
  remove(flare, 900 * k);

  // 2) 다트: 광원이 번쩍이는 순간 출발해 상대 카드 가운데보다 조금 앞에 촉을 박는다.
  const dartLength = h * 1.25;
  const dartHeight = dartLength * (136 / 900);
  // 꽂힌 촉: 상대 카드 가운데에서 다트가 온 쪽으로 카드 높이 0.12만큼
  const tip = { x: b.x - ux * h * 0.12, y: b.y - uy * h * 0.12 };
  const launchAt = 560 * k;
  const flight = 220 * k;
  const dart = sprite({
    name: "viola_dart",
    x: tip.x,
    y: tip.y,
    width: dartLength,
    height: dartHeight,
    originX: 1,
    originY: 0.5,
    angle,
    className: "is-dart",
  });
  const startOffset = `${-(distance - h * 0.12) * ux}px ${-(distance - h * 0.12) * uy}px`;
  at(launchAt, () => {
    playFxSound("viola_dart_throw");
    dart.animate(
      [
        { translate: startOffset, opacity: 1, scale: "0.7 1" },
        { translate: "0px 0px", opacity: 1, scale: "1.15 1", offset: 0.85 },
        { translate: `${ux * 4}px ${uy * 4}px`, opacity: 1, scale: "1 1" },
      ],
      { duration: flight, easing: "cubic-bezier(.6,0,1,.6)", fill: "forwards" },
    );
    // 꽂힌 뒤 살짝 떨린다
    at(flight, () =>
      dart.animate(
        [{ rotate: `${angle}deg` }, { rotate: `${angle - 4}deg` }, { rotate: `${angle + 2.5}deg` }, { rotate: `${angle}deg` }],
        { duration: 260 * k, easing: "ease-out" },
      ),
    );
  });
  // 3) 균열: 촉에서 퍼진다. 카드가 번쩍이며 밀린다.
  const crackSize = h * 1.5;
  at(launchAt + flight, () => {
    playFxSound("viola_dart_hit");
    burst("dart", tip.x, tip.y, { speed, angle: angle + 180, spread: 140 });
    const crack = sprite({ name: "viola_dart_crack", x: tip.x, y: tip.y, width: crackSize, height: crackSize, glow: true });
    crack.animate(
      [
        { opacity: 0, scale: "0.2" },
        { opacity: 1, scale: "1", offset: 0.12 },
        { opacity: 0.85, scale: "1.04", offset: 0.75 },
        { opacity: 0, scale: "1.06" },
      ],
      { duration: DART_STAY_MS * k, easing: "ease-out", fill: "forwards" },
    );
    remove(crack, DART_STAY_MS * k + 50);
    jolt(cardElement(toId), ux * 8, uy * 8, 320 * k);
  });
  at(launchAt + flight + DART_STAY_MS * k * 0.7, () =>
    dart.animate([{ opacity: 1 }, { opacity: 0 }], { duration: DART_STAY_MS * k * 0.3, fill: "forwards" }),
  );
  remove(dart, launchAt + flight + DART_STAY_MS * k + 50);
  return true;
}

// ---------------------------------------------------------------------------- 니들 스파이크

/** 가시가 하나씩 솟아 마지막 가시가 상대 카드를 뚫기까지(×1, ms) */
export const NEEDLE_MS = 900;
/** 마지막 가시까지 닿는 때(×1, ms) */
export const NEEDLE_HIT_MS = 430;

/**
 * 니들 스파이크(AWL-AT-042)가 상대 방어를 무시했다: 니들 스파이크 카드에서 상대 카드 쪽으로 가시가 하나씩
 * 더 길게 튀어나오고, 마지막 가시가 상대 카드를 꿰뚫으며 파편이 터진다. 했으면 true.
 */
export function playNeedles(fromId: string | undefined, toId: string | undefined, speed: number): boolean {
  const from = cardRect(fromId);
  const to = cardRect(toId);
  if (!from || !to) return false;
  const k = 1 / Math.max(speed, 1);
  const a = centerOf(from);
  const b = centerOf(to);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const distance = Math.hypot(dx, dy) || 1;
  const ux = dx / distance;
  const uy = dy / distance;
  const base = (Math.atan2(dy, dx) * 180) / Math.PI;
  const h = from.height;
  // 니들 스파이크 카드 가장자리(상대 쪽)에서 솟는다. 마지막 가시는 상대 카드를 지나 조금 더.
  const startShift = Math.min(h * 0.35, distance * 0.3);
  const origin = { x: a.x + ux * startShift, y: a.y + uy * startShift };
  const reach = distance - startShift;
  const spikes = [
    { length: 0.42, tilt: -13, side: -0.16 },
    { length: 0.6, tilt: 10, side: 0.14 },
    { length: 0.8, tilt: -5, side: -0.06 },
    { length: 1.12, tilt: 0, side: 0 },
  ];
  const step = 140 * k;
  const thick = h * 0.15;
  const stay = (NEEDLE_MS + 700) * k;
  spikes.forEach((spike, index) => {
    const length = reach * spike.length;
    // 옆으로 조금씩 비껴 난다(진행 방향에 수직)
    const ox = origin.x - uy * h * spike.side;
    const oy = origin.y + ux * h * spike.side;
    const last = index === spikes.length - 1;
    const needle = sprite({
      name: "viola_needle",
      x: ox,
      y: oy,
      width: length,
      height: last ? thick * 1.2 : thick,
      originX: 0,
      originY: 0.5,
      angle: base + spike.tilt,
      glow: true,
    });
    at(index * step, () => {
      // 가시가 늘수록 조금씩 크게
      playFxSound("viola_needle_spike", { gain: 0.55 + index * 0.15 });
      needle.animate(
        [
          { opacity: 0, scale: "0 1" },
          { opacity: 1, scale: "1.08 1", offset: 0.7 },
          { opacity: 1, scale: "1 1" },
        ],
        { duration: 150 * k, easing: "cubic-bezier(.2,1.3,.4,1)", fill: "forwards" },
      );
      jolt(cardElement(fromId), -ux * 3, -uy * 3, 140 * k);
    });
    // 다 솟은 뒤 앞의 것부터 부서져 사라진다
    at(stay - (spikes.length - index) * 60 * k, () =>
      needle.animate([{ opacity: 1, scale: "1 1" }, { opacity: 0, scale: "1 0.2" }], { duration: 220 * k, fill: "forwards" }),
    );
    remove(needle, stay + 300 * k);
  });
  // 마지막 가시가 상대 카드를 꿰뚫는 순간: 파편(그림의 섬광은 왼쪽 약 1/3 지점)
  const pierceAt = (spikes.length - 1) * step + 110 * k;
  at(pierceAt, () => {
    playFxSound("viola_needle_pierce");
    burst("dart", b.x, b.y, { speed, angle: base, spread: 120, amount: 1.4 });
    const size = h * 1.6;
    const flash = sprite({ name: "viola_needle_burst", x: b.x, y: b.y, width: size, height: size, originX: 0.33, originY: 0.55, angle: base, glow: true });
    flash.animate(
      [
        { opacity: 0, scale: "0.4" },
        { opacity: 1, scale: "1", offset: 0.15 },
        { opacity: 0, scale: "1.25" },
      ],
      { duration: 700 * k, easing: "ease-out", fill: "forwards" },
    );
    remove(flash, 760 * k);
    jolt(cardElement(toId), ux * 10, uy * 10, 340 * k);
  });
  return true;
}

// ---------------------------------------------------------------------------- 엔드리스 발라레

export const RIBBON_MS = 2100;

/**
 * 엔드리스 발라레(DFR-AT-020) ②로 레디 페이즈를 다시 한다: 천 띠가 물결치며 날아와 지금 페이즈 칩을
 * 휘감고, 강조 표시를 끌고 「레디」 칩까지 옮긴 뒤 풀려 사라진다. 했으면 true.
 * 부르는 순간의 화면(아직 이전 페이즈가 강조된 상태)에서 위치를 잰다.
 */
export function playRibbonToReady(readyIndex: number, speed: number): boolean {
  const list = document.querySelector<HTMLElement>(".midline .phases");
  const current = list?.querySelector<HTMLElement>("li.is-current");
  const target = list?.children[readyIndex] as HTMLElement | undefined;
  const fromRect = current?.getBoundingClientRect();
  const toRect = target?.getBoundingClientRect();
  if (!list || !current || !target || !fromRect?.width || !toRect?.width) return false;
  const k = 1 / Math.max(speed, 1);
  const from = centerOf(fromRect);
  const to = centerOf(toRect);
  const chipH = fromRect.height;

  // 옮겨지는 강조 표시(진짜 강조는 끝날 때까지 숨긴다)
  const pill = document.createElement("div");
  pill.className = "board-fx-pill";
  Object.assign(pill.style, {
    left: `${fromRect.left}px`,
    top: `${fromRect.top}px`,
    width: `${fromRect.width}px`,
    height: `${fromRect.height}px`,
  });
  const label = document.createElement("span");
  label.textContent = current.textContent;
  pill.replaceChildren(label);
  pill.style.font = getComputedStyle(current).font;
  // 천 띠 위에 보이도록 그림 층 밖(위)에 둔다
  document.body.appendChild(pill);
  nodes.push(pill);
  list.classList.add("is-carried");
  cleanups.push(() => list.classList.remove("is-carried"));

  const ribbonW = Math.min(window.innerWidth * 0.9, Math.max(chipH * 30, 520));
  const ribbonH = ribbonW * (170 / 1400);
  const sparkleH = ribbonW * (366 / 1400);
  // 띠의 왼쪽 끝(앞머리)이 칩에 닿는다. 화면 오른쪽 밖에서 들어와 왼쪽(레디)으로 끌고 간 뒤 왼쪽으로 빠져나간다.
  const make = (name: string, height: number, glow: boolean) =>
    sprite({ name, x: from.x, y: from.y, width: ribbonW, height, originX: 0.03, originY: 0.5, glow, className: "is-ribbon" });
  const sparkle = make("viola_ballare_sparkle", sparkleH, true);
  const ribbon = make("viola_ballare_ribbon", ribbonH, false);
  const enterFrom = `${window.innerWidth - from.x + ribbonW * 0.05}px ${chipH * 2}px`;
  const shift = `${to.x - from.x}px ${to.y - from.y}px`;
  const leave = `${to.x - from.x - to.x - ribbonW}px ${to.y - from.y - chipH * 2}px`;
  const arrive = 700 * k;
  const carry = 650 * k;
  const exit = 600 * k;
  const total = arrive + carry + exit;
  for (const node of [ribbon, sparkle]) {
    node.animate(
      [
        { translate: enterFrom, opacity: 0, scale: "1 0.6", rotate: "6deg" },
        { translate: "0px 0px", opacity: 1, scale: "1 -0.9", rotate: "-3deg", offset: arrive / total, easing: "ease-in-out" },
        { translate: shift, opacity: 1, scale: "1 1", rotate: "2deg", offset: (arrive + carry) / total, easing: "ease-in" },
        { translate: leave, opacity: 0, scale: "1 -0.7", rotate: "-8deg" },
      ],
      { duration: total, easing: "cubic-bezier(.3,0,.3,1)", fill: "forwards" },
    );
    // 천이 물결치도록 일렁인다(transform은 위의 translate·rotate·scale과 따로 곱해진다)
    node.animate(
      [{ transform: "skew(0deg, 0deg)" }, { transform: "skew(10deg, 2deg)" }, { transform: "skew(-8deg, -2deg)" }, { transform: "skew(0deg, 0deg)" }],
      { duration: 520 * k, iterations: Math.ceil(total / (520 * k)) },
    );
    remove(node, total + 60);
  }
  pill.animate(
    [
      { translate: "0px 0px", scale: "1", offset: 0 },
      { translate: "0px 0px", scale: "1.25", offset: arrive / total },
      { translate: shift, width: `${fromRect.width}px`, scale: "1.15", offset: (arrive + carry) / total, easing: "ease-out" },
      { translate: shift, width: `${toRect.width}px`, scale: "1" },
    ],
    { duration: arrive + carry + 250 * k, easing: "cubic-bezier(.5,0,.3,1)", fill: "forwards" },
  );
  // 옮기는 도중 글자를 레디로 바꾼다
  at(arrive + carry * 0.5, () => (label.textContent = target.textContent));
  at(arrive + carry + 300 * k, () => {
    pill.remove();
    list.classList.remove("is-carried");
  });
  return true;
}

/** 남은 그림 연출을 모두 지운다(초기화·되감기). */
export function clearBoardFx() {
  timers.forEach(clearTimeout);
  timers = [];
  nodes.forEach((node) => node.remove());
  nodes = [];
  cleanups.forEach((fn) => fn());
  cleanups = [];
  clearTimeWarp();
  clearParticles();
  clearArt();
}

// ---------------------------------------------------------------------------- 울프

export const CLAW_MS = 900;

/**
 * 울프의 발톱(wolf_claw: 세 줄 발톱 자국, 왼쪽→오른쪽으로 긁은 모양).
 * - x: 펜리르 스틱스가 콤보로 이어졌다. 상대 배틀 존을 두 번 교차해 X자로 벤다.
 * - up: 제트 라이징이 들어갔다. 상대 카드를 아래에서 위로 긁어 올린다.
 * - finale: 처형의 밤 특수 승리. 상대 필드 전체를 붉은 X자로 크게 벤다.
 * 긁고 지나간 자리는 푸른 상흔으로 잠시 남았다 사라진다. 했으면 true.
 */
export function playClaw(targetId: string | undefined, fallback: "me" | "opp", speed: number, pattern: "x" | "up" | "finale"): boolean {
  const field = pattern === "finale" ? document.querySelector<HTMLElement>(`.field-${fallback}`)?.getBoundingClientRect() : null;
  const rect = field && field.width > 0 ? field : cardRect(targetId) ?? zoneRect(fallback);
  if (!rect) return false;
  const k = 1 / Math.max(speed, 1);
  const c = centerOf(rect);
  const strokes =
    pattern === "up"
      ? [{ angle: -78, delay: 0, length: rect.height * 1.9, thick: rect.width * 0.95 }]
      : pattern === "x"
        ? [
            { angle: 38, delay: 0, length: Math.hypot(rect.width, rect.height) * 1.5, thick: rect.width * 0.8 },
            { angle: 142, delay: 200, length: Math.hypot(rect.width, rect.height) * 1.5, thick: rect.width * 0.8 },
          ]
        : [
            { angle: 24, delay: 0, length: rect.width * 0.75, thick: rect.height * 0.9 },
            { angle: 156, delay: 260, length: rect.width * 0.75, thick: rect.height * 0.9 },
          ];
  strokes.forEach((stroke) => {
    const claw = sprite({
      name: "wolf_claw",
      x: c.x,
      y: c.y,
      width: stroke.length,
      height: stroke.thick,
      angle: stroke.angle,
      glow: true,
      className: `is-claw ${pattern === "finale" ? "is-finale" : ""}`,
    });
    const start = stroke.delay * k;
    const total = (pattern === "finale" ? 1700 : 1300) * k;
    // 애니메이션의 filter가 CSS filter를 덮으므로 특수 승리의 붉은 색조는 여기서 함께 건다.
    const tint = pattern === "finale" ? " hue-rotate(160deg) saturate(1.8)" : "";
    at(start, () => {
      // 그림의 왼쪽(꼬리)부터 오른쪽(발톱 끝)으로 그어지며 지나간다. 지나간 자리는 옅은 상흔으로 남는다.
      claw.animate(
        [
          { opacity: 1, clipPath: "inset(0 100% 0 0)", filter: `brightness(2.4)${tint}` },
          { opacity: 1, clipPath: "inset(0 0% 0 0)", filter: `brightness(1.8)${tint}`, offset: 0.16 },
          { opacity: 0.55, clipPath: "inset(0 0% 0 0)", filter: `brightness(1)${tint}`, offset: 0.4 },
          { opacity: 0.4, clipPath: "inset(0 0% 0 0)", filter: `brightness(0.9)${tint}`, offset: 0.75 },
          { opacity: 0, clipPath: "inset(0 0% 0 0)", filter: `brightness(0.8) blur(3px)${tint}` },
        ],
        { duration: total, easing: "ease-out", fill: "forwards" },
      );
      const rad = (stroke.angle * Math.PI) / 180;
      const half = stroke.length * 0.42;
      along(
        "claw",
        { x: c.x - Math.cos(rad) * half, y: c.y - Math.sin(rad) * half },
        { x: c.x + Math.cos(rad) * half, y: c.y + Math.sin(rad) * half },
        { speed, delayMs: total * 0.16 * Math.max(speed, 1), density: pattern === "finale" ? 1.6 : 1.2, hue: pattern === "finale" ? 355 : undefined },
      );
      at(total * 0.12, () => jolt(cardElement(targetId), Math.cos(rad) * 12, Math.sin(rad) * 12, 380 * k));
    });
    remove(claw, start + total + 60);
  });
  return true;
}

// ---------------------------------------------------------------------------- 공용(여러 캐릭터)

/** 흰 그림을 한 색으로 물들이는 filter(밝은 부분이 하얗게 남지 않도록 한 단계 어둡게 한 뒤 색을 입힌다) */
export function tintFilter(hue: number | null): string {
  if (hue == null) return "";
  return `brightness(0.55) sepia(1) saturate(9) hue-rotate(${hue - 38}deg) brightness(1.6)`;
}

/** 어느 플레이어의 영역 자리(보드에 보이는 것). 없으면 그 쪽 배틀 존 */
export function sideZoneRect(owner: string, zone: string, field: "me" | "opp"): DOMRect | null {
  for (const element of document.querySelectorAll<HTMLElement>(`.field [data-drop-owner="${owner}"][data-drop-zone="${zone}"]`)) {
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return rect;
  }
  return zoneRect(field);
}

/** 카드 자리(배틀 존 밖 카드도 찾는다) */
export function cardRectAnywhere(instanceId: string | undefined): DOMRect | null {
  return anyCardRect(instanceId);
}

/** 효과 발동으로 크게 떠 있는 카드를 가리키는 이름(카드 id 대신 넘긴다) */
export const POPUP_ID = "@popup";

function anyCardRect(instanceId: string | undefined): DOMRect | null {
  if (!instanceId) return null;
  if (instanceId === POPUP_ID) {
    const popup = document.querySelector<HTMLElement>(".fx-activation-card")?.getBoundingClientRect();
    return popup && popup.width > 0 ? popup : null;
  }
  const bodyOf = bodySide(instanceId);
  if (bodyOf) return bodyRect(bodyOf);
  for (const element of document.querySelectorAll<HTMLElement>(`.field [data-instance-id="${CSS.escape(instanceId)}"]`)) {
    const rect = element.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) return rect;
  }
  return null;
}

interface BurstOptions {
  /** 그림 크기(카드 너비 대비 배율, 기본 1.6) */
  scale?: number;
  /** 흰 그림을 물들일 색상각(도) */
  hue?: number | null;
  /** 길이(ms, ×1) */
  ms?: number;
  /** 돌면서 커질지 */
  spin?: boolean;
  /** 맞은 카드를 흔들지 */
  shake?: boolean;
  glow?: boolean;
  className?: string;
  /** 함께 뿌릴 파티클 프리셋(없으면 그림에 맞는 것, null이면 뿌리지 않음) */
  particles?: string | null;
}

/** 그림마다 함께 뿌릴 파티클(anim/particles.ts) */
const BURST_PARTICLES: Record<string, string> = {
  hit_spark: "impact",
  jezebel_web: "venom",
  rin_flame_burst: "explosion",
  bukuki_ice_burst: "ice",
  finf_assemble: "assemble",
  cmyk_notes: "notes",
  yohan_oracle_circle: "holy",
  viola_dart_crack: "curse",
};

/** 그림 없이 파티클로만 그리는 것(그림 파일은 남아 있어도 쓰지 않는다) */
const PARTICLE_ONLY = new Set(["hit_spark", "finf_assemble", "cmyk_notes"]);

/** 카드(없으면 영역) 위에서 그림이 터지듯 커졌다 사라진다. rect를 직접 줄 수도 있다. 했으면 true */
export function playBurst(name: string, target: string | DOMRect | undefined, fallback: "me" | "opp", speed: number, options: BurstOptions = {}): boolean {
  const rect = typeof target === "string" || target === undefined ? anyCardRect(target) ?? zoneRect(fallback) : target;
  if (!rect) return false;
  const k = 1 / Math.max(speed, 1);
  const { scale = 1.6, hue = null, ms = 900, spin = false, shake = true, glow = true } = options;
  const c = centerOf(rect);
  const size = Math.min(rect.width, rect.height * 0.75) * scale;
  const tint = tintFilter(hue);
  const imageless = PARTICLE_ONLY.has(name);
  const node = imageless ? null : sprite({ name, x: c.x, y: c.y, width: size, height: size, angle: spin ? Math.random() * 360 : 0, glow, className: options.className });
  node?.animate(
    [
      { opacity: 0, scale: "0.3", rotate: "0deg", filter: `${tint} brightness(1.8)` },
      { opacity: 1, scale: "1.05", rotate: spin ? "40deg" : "0deg", filter: `${tint} brightness(1.4)`, offset: 0.25 },
      { opacity: 0.85, scale: "1.15", rotate: spin ? "70deg" : "0deg", filter: `${tint} brightness(1)`, offset: 0.6 },
      { opacity: 0, scale: "1.3", rotate: spin ? "100deg" : "0deg", filter: `${tint} brightness(0.8)` },
    ],
    { duration: ms * k, easing: "ease-out", fill: "forwards" },
  );
  if (shake && typeof target === "string") at(120 * k, () => jolt(cardElement(target), 0, 8, 320 * k));
  const preset = options.particles === undefined ? BURST_PARTICLES[name] : options.particles;
  if (preset) {
    // 그림 크기에 맞춰 알갱이도 키운다(카드 한 장 크기 ≈ 1배)
    const unit = Math.min(window.innerWidth, window.innerHeight) / 100;
    const scaleBy = Math.max(0.6, Math.min(1.7, size / (unit * 22)));
    const hued = preset === "notes" || preset === "impact" || preset === "holy" ? hue ?? undefined : undefined;
    // 그림이 없으면 파티클이 그 몫까지 한다(바로, 조금 더 많이)
    at(imageless ? 0 : ms * k * 0.12, () => burst(preset, c.x, c.y, { speed, scale: scaleBy, hue: hued, amount: imageless ? 1.4 : 1 }));
  }
  if (node) remove(node, ms * k + 60);
  return true;
}

/** 도장: 위에서 꾹 찍히고 잠깐 남는다(초록을 지운 그림). 했으면 true */
export function playStamp(name: string, target: DOMRect | null, speed: number, className = "", ratio = 0.9): boolean {
  if (!target) return false;
  const k = 1 / Math.max(speed, 1);
  const c = centerOf(target);
  const size = Math.min(target.width, target.height) * ratio;
  const stamp = sprite({ name, x: c.x, y: c.y, width: size, height: size, angle: -8 + Math.random() * 6, className });
  stamp.animate(
    [
      { opacity: 0, scale: "2" },
      { opacity: 1, scale: "0.88", offset: 0.18 },
      { opacity: 1, scale: "1.04", offset: 0.28 },
      { opacity: 1, scale: "1", offset: 0.36 },
      { opacity: 1, scale: "1", offset: 0.8 },
      { opacity: 0, scale: "1" },
    ],
    { duration: 1500 * k, easing: "ease-out", fill: "forwards" },
  );
  at(1500 * k * 0.18, () => burst("stamp", c.x, c.y, { speed, scale: Math.max(0.5, ratio) }));
  remove(stamp, 1550 * k);
  return true;
}

/** 날아가는 그림이 닿기까지(ms ×1) */
export const PROJECTILE_MS = 260;

/**
 * 날아가는 그림(오른쪽을 향한 가로 그림): from에서 to 카드로 날아가 꽂히고 불꽃이 튄다.
 * 여러 번 맞히는 기술은 index로 조금씩 비껴 쏜다. 길이(ms, ×1)를 돌려준다(못 했으면 0).
 */
export function playProjectile(
  name: string,
  fromId: string | undefined,
  toId: string | undefined,
  fallback: "me" | "opp",
  speed: number,
  options: { index?: number; hue?: number | null; spin?: boolean; glow?: boolean; sparkHue?: number | null } = {},
): number {
  const to = cardRect(toId) ?? anyCardRect(toId) ?? zoneRect(fallback);
  if (!to) return 0;
  const from = anyCardRect(fromId);
  const k = 1 / Math.max(speed, 1);
  const { index = 0, hue = null, spin = false, glow = true, sparkHue = hue } = options;
  const b = centerOf(to);
  const spread = (index % 2 ? 1 : -1) * Math.ceil(index / 2) * to.width * 0.22;
  const end = { x: b.x + spread, y: b.y + ((index * 37) % 5 - 2) * to.height * 0.05 };
  // 출발점: 원인 카드, 없으면 맞는 카드의 반대편 화면 끝 쪽
  const start = from ? centerOf(from) : { x: end.x - to.width * 3, y: end.y + (fallback === "opp" ? to.height * 2.2 : -to.height * 2.2) };
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI;
  const length = to.width * 1.5;
  const tint = tintFilter(hue);
  const node = sprite({ name, x: start.x, y: start.y, width: length, height: length * 0.42, originX: 0.9, angle, glow, className: spin ? "is-spin" : "" });
  const fly = PROJECTILE_MS * k;
  node.animate(
    [
      { opacity: 0, translate: "0px 0px", filter: tint || "none" },
      { opacity: 1, translate: `${dx * 0.15}px ${dy * 0.15}px`, offset: 0.15, filter: tint || "none" },
      { opacity: 1, translate: `${dx}px ${dy}px`, filter: tint || "none" },
    ],
    { duration: fly, easing: "cubic-bezier(.5,0,.9,.6)", fill: "forwards" },
  );
  at(fly, () => {
    node.animate(
      [
        { opacity: 1, translate: `${dx}px ${dy}px`, filter: `${tint} brightness(1.6)` },
        { opacity: 0, translate: `${dx * 1.03}px ${dy * 1.03}px`, filter: `${tint} brightness(1)` },
      ],
      { duration: 380 * k, easing: "ease-out", fill: "forwards" },
    );
    playBurst("hit_spark", new DOMRect(end.x - to.width / 2, end.y - to.height / 2, to.width, to.height), fallback, speed, { scale: 0.9, hue: sparkHue, ms: 420, shake: false });
    const debris = name === "finf_drill" ? "metal" : name === "muyoung_feather" ? "feather" : null;
    if (debris) burst(debris, end.x, end.y, { speed, angle: angle + 180, spread: 150, amount: 0.7 });
    jolt(cardElement(toId), Math.cos((angle * Math.PI) / 180) * 9, Math.sin((angle * Math.PI) / 180) * 9, 260 * k);
  });
  remove(node, fly + 420 * k);
  return 650;
}

/** 미사일이 날아가는 시간(ms ×1) */
export const MISSILE_MS = 520;

/**
 * 파티클 미사일(핀프 효과 데미지): from에서 연기 꼬리를 끌며 휘어 날아가 맞는 카드에서 터진다.
 * index: 연달아 쏠 때 몇 번째인지(좌우로 번갈아 휘고 맞는 자리를 조금씩 비낀다). 날아가는 시간(ms ×1), 못 쏘면 0
 */
export function playMissile(from: DOMRect | null, toId: string | undefined, fallback: "me" | "opp", speed: number, index = 0): number {
  const to = cardRect(toId) ?? anyCardRect(toId) ?? zoneRect(fallback);
  if (!from || !to) return 0;
  const a = centerOf(from);
  const c = centerOf(to);
  const b = { x: c.x + (((index * 53) % 7) - 3) * to.width * 0.07, y: c.y + (((index * 31) % 5) - 2) * to.height * 0.06 };
  const side = index % 2 ? 1 : -1;
  const k = 1 / Math.max(speed, 1);
  const element = cardElement(toId);
  missile(a, b, {
    speed,
    ms: MISSILE_MS,
    arc: side * (0.22 + (index % 3) * 0.08),
    scale: Math.max(0.8, Math.min(1.3, to.width / 90)),
    onHit: () => {
      const angle = Math.atan2(b.y - a.y, b.x - a.x);
      jolt(element, Math.cos(angle) * 9, Math.sin(angle) * 9, 260 * k);
    },
  });
  return MISSILE_MS;
}

// ---------------------------------------------------------------------------- 공통

/** 카드 크기(높이)에 맞춘 파티클 배율. 파티클은 높이 약 12vmin 카드를 기준으로 짰다 */
function cardScale(rect: { height: number }): number {
  const vmin = Math.min(window.innerWidth, window.innerHeight) / 100;
  return Math.max(0.45, Math.min(1.4, rect.height / (vmin * 12)));
}

/** 이 카드의 지금 자리(보드 어디든). 브레이크처럼 카드가 곧 옮겨질 때 미리 잡아 둔다 */
export function cardSpot(instanceId: string | undefined): DOMRect | null {
  if (!instanceId) return null;
  for (const element of document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`)) {
    if (element.closest(".move-layer, .fx-layer")) continue;
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return rect;
  }
  return null;
}

/** 브레이크: 카드가 있던 자리에서 조각과 먼지가 흩어진다 */
export function playShatter(rect: DOMRect | null, speed: number) {
  if (!rect) return;
  const c = centerOf(rect);
  burst("shatter", c.x, c.y, { speed, scale: cardScale(rect) });
}

/**
 * 린: 린 기술이 브레이크되면 그 자리에서 불티가 날아가 불씨 묶음에 닿는다.
 * field: 린 쪽 화면(me·opp). 불씨 묶음이 화면에 없으면 하지 않는다.
 */
export function playCinder(from: DOMRect | null, field: "me" | "opp", speed: number, count = 1) {
  const box = document.querySelector<HTMLElement>(`.passive-backdrop.is-${field} .ember-lights`)?.getBoundingClientRect();
  if (!from || !box || box.width < 2) return;
  const a = centerOf(from);
  const b = centerOf(box);
  for (let i = 0; i < Math.min(count, 4); i++) {
    missile(a, { x: b.x + (i - (count - 1) / 2) * box.width * 0.18, y: b.y }, {
      speed,
      ms: 640,
      delay: i * 110,
      arc: (i % 2 ? 1 : -1) * (0.18 + i * 0.05),
      lift: 0.2,
      scale: 0.8,
      head: 0.55,
      trail: "cinder",
      impact: "kindle",
    });
  }
}

/** 회피: 비켜 서는 카드 옆으로 바람 줄기가 스친다. dx: 비켜 서는 거리(px, 부호로 방향) */
export function playDodgeWind(rect: DOMRect | null, dx: number, speed: number, delayMs = 0) {
  if (!rect) return;
  const c = centerOf(rect);
  const scale = cardScale(rect);
  for (const dy of [-0.28, 0, 0.28]) {
    const y = c.y + rect.height * dy;
    along("wind", { x: c.x - dx * 0.4, y }, { x: c.x + dx * 1.6, y }, { speed, scale, density: 2.2, delay: delayMs, delayMs: 160 });
  }
}

/** 캐치: 가장자리에서 화면 가운데(CATCH! 글자)로 속도선이 빨려 들어 모인다. good이 아니면 붉게 */
export function playCatchRush(speed: number, good: boolean) {
  const x = window.innerWidth / 2;
  const y = window.innerHeight / 2;
  const hue = good ? undefined : 352;
  burst("rush", x, y, { speed, hue });
  burst("rushHit", x, y, { speed, hue, delay: 300 });
}

/** FP가 효과로 0이 됨: 초상의 FP 자리에서 푸른 별빛이 흩어진다 */
export function playFpScatter(side: string, speed: number, delayMs = 0) {
  const element = [...document.querySelectorAll<HTMLElement>(`.portrait.side-${side} .fp b`)].find(
    (node) => node.getBoundingClientRect().width > 0 && !node.closest(".move-layer, .fx-layer"),
  );
  if (!element) return;
  const c = centerOf(element.getBoundingClientRect());
  burst("fpScatter", c.x, c.y, { speed, delay: delayMs });
}

function portraitSpot(side: string, selector: string): DOMRect | null {
  const element = [...document.querySelectorAll<HTMLElement>(`.portrait.side-${side} ${selector}`)].find(
    (node) => node.getBoundingClientRect().width > 0 && !node.closest(".move-layer, .fx-layer"),
  );
  return element?.getBoundingClientRect() ?? null;
}

/** 체력 회복: 체력 게이지에서 초록·금빛 알갱이가 피어오른다 */
export function playHeal(side: string, speed: number, delayMs = 0) {
  const rect = portraitSpot(side, ".hp-bar");
  if (!rect) return;
  for (const k of [0.25, 0.5, 0.75]) burst("heal", rect.left + rect.width * k, rect.top + rect.height / 2, { speed, delay: delayMs, scale: 0.8, amount: 0.6 });
}

/** 큰 한 방(1000 이상): 초상 얼굴에서 충격파와 파편 */
export function playHeavyHit(side: string, speed: number, delayMs = 0) {
  const rect = portraitSpot(side, ".portrait-face");
  if (!rect) return;
  const c = centerOf(rect);
  burst("heavyHit", c.x, c.y, { speed, delay: delayMs });
}

/** 승리: 화면 위에서 꽃가루가 몇 초 동안 쏟아진다 */
export function playConfetti(ms = 2600) {
  const w = window.innerWidth;
  const stop = stream(() => [{ x: Math.random() * w, y: -10 }, { x: Math.random() * w, y: -10 }], "confetti", 30);
  window.setTimeout(stop, ms);
}

/** 화면을 가로지르는 그림(베기·눈보라). sweep이면 왼쪽에서 오른쪽으로 쓸고 지나간다 */
export function playScreenStroke(name: string, speed: number, options: { ms?: number; sweep?: boolean; angle?: number; height?: number } = {}): boolean {
  const k = 1 / Math.max(speed, 1);
  const { ms = 1100, sweep = false, angle = -6, height = 0.32 } = options;
  const w = window.innerWidth;
  const h = window.innerHeight;
  const node = sprite({ name, x: w / 2, y: h / 2, width: w * (sweep ? 1.6 : 1.15), height: h * height, angle, glow: true });
  if (sweep) {
    // 쓸고 지나가는 그림은 앞뒤 끝이 일자로 잘려 보이지 않게 가장자리를 길게 흐린다
    const fade = "linear-gradient(90deg, transparent, #000 28%, #000 72%, transparent)";
    node.style.maskImage = fade;
    node.style.webkitMaskImage = fade;
  }
  node.animate(
    sweep
      ? [
          { opacity: 0, translate: `${-w * 0.5}px 0` },
          { opacity: 1, translate: `${-w * 0.15}px 0`, offset: 0.3 },
          { opacity: 0.9, translate: `${w * 0.15}px 0`, offset: 0.7 },
          { opacity: 0, translate: `${w * 0.5}px 0` },
        ]
      : [
          { opacity: 1, clipPath: "inset(0 100% 0 0)", filter: "brightness(2.2)" },
          { opacity: 1, clipPath: "inset(0 0% 0 0)", filter: "brightness(1.6)", offset: 0.2 },
          { opacity: 0.8, clipPath: "inset(0 0% 0 0)", filter: "brightness(1)", offset: 0.6 },
          { opacity: 0, clipPath: "inset(0 0% 0 0)", filter: "brightness(0.8)" },
        ],
    { duration: ms * k, easing: sweep ? "linear" : "ease-out", fill: "forwards" },
  );
  if (name === "muyoung_slash") {
    // 베기 줄기를 따라 하얀 불티가 그어진다
    const tilt = Math.tan((angle * Math.PI) / 180) * w * 0.5;
    along("slash", { x: 0, y: h / 2 - tilt }, { x: w, y: h / 2 + tilt }, { speed, delayMs: ms * 0.2, density: 2.2 });
  }
  remove(node, ms * k + 60);
  return true;
}

/** 거미가 한 영역에서 다른 영역으로 기어간다(초록을 지운 그림) */
export function playCrawl(name: string, from: DOMRect | null, to: DOMRect | null, speed: number, delay = 0): boolean {
  if (!from || !to) return false;
  const k = 1 / Math.max(speed, 1);
  const a = centerOf(from);
  const b = centerOf(to);
  const size = Math.min(to.width, to.height, 90) * 0.6;
  const node = sprite({ name, x: a.x, y: a.y, width: size, height: size, className: "is-crawl" });
  at(delay * k, () => {
    node.animate(
      [
        { opacity: 0, translate: "0 0", rotate: "0deg" },
        { opacity: 1, translate: `${(b.x - a.x) * 0.1}px ${(b.y - a.y) * 0.1}px`, rotate: "-10deg", offset: 0.12 },
        { opacity: 1, translate: `${(b.x - a.x) * 0.55}px ${(b.y - a.y) * 0.55 - 20}px`, rotate: "10deg", offset: 0.55 },
        { opacity: 1, translate: `${b.x - a.x}px ${b.y - a.y}px`, rotate: "0deg", offset: 0.9 },
        { opacity: 0, translate: `${b.x - a.x}px ${b.y - a.y}px`, rotate: "0deg" },
      ],
      { duration: 850 * k, easing: "ease-in-out", fill: "forwards" },
    );
  });
  remove(node, (delay + 900) * k);
  return true;
}

// ---------------------------------------------------------------- 키프레임 클립(fx 단계 clip)

const CLIP_EASE: Record<string, string> = {
  linear: "linear",
  in: "cubic-bezier(0.55, 0, 1, 0.45)",
  out: "cubic-bezier(0, 0.55, 0.45, 1)",
  inOut: "cubic-bezier(0.65, 0, 0.35, 1)",
  backOut: "cubic-bezier(0.34, 1.56, 0.64, 1)",
  backIn: "cubic-bezier(0.36, 0, 0.66, -0.56)",
  elastic: "cubic-bezier(0.5, 1.8, 0.5, 0.8)",
  hold: "steps(1, end)",
};

export interface ClipFrame {
  at: number;
  x?: number;
  y?: number;
  travel?: number;
  scale?: number;
  rotate?: number;
  opacity?: number;
  ease?: string;
}

/** 빠진 값을 앞 키에서 이어 채운 키 목록(시간 순) */
export function resolveClipKeys(keys: ClipFrame[]): Required<ClipFrame>[] {
  let last: Required<ClipFrame> = { at: 0, x: 0, y: 0, travel: 0, scale: 1, rotate: 0, opacity: 1, ease: "inOut" };
  return [...keys]
    .sort((a, b) => a.at - b.at)
    .map((key) => {
      last = {
        at: key.at,
        x: key.x ?? last.x,
        y: key.y ?? last.y,
        travel: key.travel ?? last.travel,
        scale: key.scale ?? last.scale,
        rotate: key.rotate ?? last.rotate,
        opacity: key.opacity ?? last.opacity,
        ease: key.ease ?? "inOut",
      };
      return last;
    });
}

export interface ClipOptions {
  name: string;
  from: DOMRect;
  to?: DOMRect | null;
  size?: number;
  aspect?: number;
  glow?: boolean;
  flip?: boolean;
  hue?: number | null;
  keys: ClipFrame[];
  bursts?: { at: number; preset: string; scale?: number; hue?: number }[];
}

/** 그림 하나를 키프레임대로 움직인다. 걸리는 시간(ms, ×1)을 돌려준다 */
export function playClip(options: ClipOptions, speed: number): number {
  const keys = resolveClipKeys(options.keys);
  if (!keys.length) return 0;
  const k = 1 / Math.max(speed, 0.05);
  const from = options.from;
  const to = options.to ?? from;
  const a = centerOf(from);
  const b = centerOf(to);
  const height = from.height * (options.size ?? 1);
  const width = height * (options.aspect ?? 1);
  const node = sprite({ name: options.name, x: a.x, y: a.y, width, height, glow: options.glow });
  node.style.objectFit = "contain";
  const tint = tintFilter(options.hue ?? null);
  if (tint) node.style.filter = tint;
  const start = keys[0].at;
  const total = Math.max(1, keys[keys.length - 1].at - start);
  const place = (key: Required<ClipFrame>) => ({
    x: a.x + (b.x - a.x) * key.travel + key.x * from.width - a.x,
    y: a.y + (b.y - a.y) * key.travel + key.y * from.height - a.y,
  });
  const frames: Keyframe[] = keys.map((key) => {
    const p = place(key);
    return {
      offset: keys.length === 1 ? 0 : (key.at - start) / total,
      translate: `${p.x}px ${p.y}px`,
      scale: options.flip ? `${-key.scale} ${key.scale}` : `${key.scale}`,
      rotate: `${key.rotate}deg`,
      opacity: key.opacity,
      easing: CLIP_EASE[key.ease] ?? CLIP_EASE.inOut,
    };
  });
  const run = () => {
    node.animate(frames, { duration: total * k, fill: "forwards" });
    for (const pop of options.bursts ?? []) {
      at(Math.max(0, pop.at - start) * k, () => {
        // 그 순간 그림이 있는 자리(키 사이를 직선으로 어림)
        const after = keys.findIndex((key) => key.at >= pop.at);
        const key = after <= 0 ? keys[Math.max(0, after)] : keys[after];
        const prev = after <= 0 ? key : keys[after - 1];
        const span = Math.max(1, key.at - prev.at);
        const f = after <= 0 ? 0 : Math.min(1, Math.max(0, (pop.at - prev.at) / span));
        const p0 = place(prev);
        const p1 = place(key);
        const unit = Math.min(window.innerWidth, window.innerHeight) / 100;
        burst(pop.preset, a.x + p0.x + (p1.x - p0.x) * f, a.y + p0.y + (p1.y - p0.y) * f, {
          speed,
          hue: pop.hue,
          scale: (pop.scale ?? 1) * Math.max(0.6, Math.min(1.6, height / (unit * 14))),
        });
      });
    }
  };
  if (start > 0) at(start * k, run);
  else run();
  remove(node, (start + total) * k + 80);
  return start + total;
}
// ---------------------------------------------------------------------------- 화면·카드 연출(묶음의 screen·card 단계)

/** under: 그림·파티클 아래(어둡게·스포트라이트처럼 연출이 그 위에서 빛나게) / over: 맨 위(번쩍·색 반전·흑백) */
const screenLayers: Partial<Record<"under" | "over", HTMLDivElement>> = {};

function screenHost(over: boolean): HTMLDivElement {
  const key = over ? "over" : "under";
  const found = screenLayers[key];
  if (found?.isConnected) return found;
  const layer = document.createElement("div");
  layer.className = `board-fx-screen ${over ? "is-over" : "is-under"}`;
  layer.setAttribute("aria-hidden", "true");
  document.body.appendChild(layer);
  screenLayers[key] = layer;
  return layer;
}

const reducedMotion = () => typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const clamp01 = (value: number) => Math.max(0, Math.min(1, value));

/** 끝나면 스스로 빠지는 정리 목록 등록(clearBoardFx가 도중에 멈춘다) */
function track(animation: Animation) {
  const cancel = () => animation.cancel();
  cleanups.push(cancel);
  animation.addEventListener("finish", () => {
    cleanups = cleanups.filter((fn) => fn !== cancel);
  });
}

export interface ScreenOptions {
  effect: string;
  in?: number;
  ms?: number;
  out?: number;
  strength?: number;
  hue?: number | null;
  /** spotlight·zoom 중심 */
  center?: DOMRect | null;
  /** zoom 도중 카메라가 부드럽게 이동할 대상(상대) */
  panTo?: DOMRect | null;
  radius?: number;
  count?: number;
  gap?: number;
  dark?: boolean;
}

/** 효과마다 기본 [나타남, 유지, 사라짐, 세기] */
export const SCREEN_DEFAULTS: Record<string, [number, number, number, number]> = {
  dim: [180, 500, 320, 0.6],
  flash: [40, 0, 280, 0.85],
  blink: [0, 0, 0, 0.6],
  tint: [140, 400, 320, 0.35],
  vignette: [220, 600, 400, 0.8],
  spotlight: [220, 700, 350, 0.75],
  bars: [220, 900, 260, 0.6],
  shake: [0, 380, 0, 0.5],
  zoom: [160, 300, 280, 0.5],
  gray: [160, 500, 320, 1],
  blur: [160, 400, 300, 0.5],
  invert: [20, 90, 140, 1],
};

/** 밝기가 크게 바뀌는 점멸은 초당 3번을 넘지 않게 한 주기를 이만큼 이상으로 둔다(WCAG 2.3.1) */
export const SAFE_BLINK_MS = 340;

/** 점멸의 한 주기(ms, ×1): 세기가 0.3을 넘으면 SAFE_BLINK_MS보다 짧게 못 한다 */
export function blinkGap(gap: number | undefined, strength: number): number {
  const value = Math.max(40, gap ?? 360);
  return strength > 0.3 ? Math.max(SAFE_BLINK_MS, value) : value;
}

/** 화면 흔들림·당겨 보기를 함께 받을 것: 보드와 그 위 그림·파티클 층 */
function stageNodes(): HTMLElement[] {
  // .app 통째가 아니라 판(.board)과 카드가 날아가는 층만: 고정 위치 패널(연출 편집기 등)은 움직이지 않게
  const list = [...document.querySelectorAll<HTMLElement>(".app > .board, .app > .fx-layer")];
  if (!list.length) {
    const app = document.querySelector<HTMLElement>(".app");
    if (app) list.push(app);
  }
  for (const layer of Object.values(layers)) if (layer?.isConnected) list.push(layer);
  const particles = document.querySelector<HTMLElement>(".fx-particles");
  if (particles) list.push(particles);
  const art = document.querySelector<HTMLElement>(".fx-art");
  if (art) list.push(art);
  return list;
}

/** 화면 전체 연출. 걸리는 시간(ms, ×1)을 돌려준다(그리지 않았으면 0) */
export function playScreen(options: ScreenOptions, speed: number): number {
  const base = SCREEN_DEFAULTS[options.effect];
  if (!base) return 0;
  const k = 1 / Math.max(speed, 0.05);
  const fadeIn = Math.max(0, options.in ?? base[0]);
  const hold = Math.max(0, options.ms ?? base[1]);
  const fadeOut = Math.max(0, options.out ?? base[2]);
  const strength = clamp01(options.strength ?? base[3]);
  const hue = options.hue ?? null;
  const total = Math.max(1, fadeIn + hold + fadeOut);
  const light = (alpha: number) => (hue == null ? `rgba(255,255,255,${alpha})` : `hsla(${hue},100%,72%,${alpha})`);
  const dark = (alpha: number) => (hue == null ? `rgba(0,0,0,${alpha})` : `hsla(${hue},70%,9%,${alpha})`);
  const vmin = Math.min(window.innerWidth, window.innerHeight) / 100;
  const envelope = (peak: number | string = 1, prop = "opacity", rest: number | string = 0): Keyframe[] => [
    { [prop]: rest, offset: 0 },
    { [prop]: peak, offset: fadeIn / total },
    { [prop]: peak, offset: (fadeIn + hold) / total },
    { [prop]: rest, offset: 1 },
  ];
  const overlay = (over: boolean, style: Partial<CSSStyleDeclaration>, frames: Keyframe[] = envelope(), duration = total) => {
    const node = document.createElement("div");
    node.className = "board-fx-screen-node";
    Object.assign(node.style, { opacity: "0", ...style });
    screenHost(over).appendChild(node);
    nodes.push(node);
    track(node.animate(frames, { duration: duration * k, fill: "forwards" }));
    remove(node, duration * k + 60);
    return node;
  };
  const centerPoint = () => {
    const rect = options.center ?? new DOMRect(0, 0, window.innerWidth, window.innerHeight);
    return { ...centerOf(rect), size: Math.max(rect.width, rect.height) };
  };

  switch (options.effect) {
    case "dim":
      overlay(false, { background: dark(strength) });
      return total;
    case "flash": {
      const flash = getFxFlash();
      if (flash <= 0) return total;
      overlay(true, { background: light(strength * flash) });
      return total;
    }
    case "tint":
      overlay(true, { background: hue == null ? `rgba(255,60,60,${strength * 0.6})` : `hsla(${hue},90%,55%,${strength * 0.6})` });
      return total;
    case "vignette":
      overlay(false, { background: `radial-gradient(ellipse at center, transparent 42%, ${dark(strength)} 100%)` });
      return total;
    case "spotlight": {
      const c = centerPoint();
      const r = (c.size / 2) * (options.radius ?? 1.2);
      overlay(false, { background: `radial-gradient(circle at ${c.x}px ${c.y}px, transparent ${r}px, ${dark(strength)} ${r * 1.7}px)` });
      return total;
    }
    case "bars": {
      const height = `${Math.round(strength * 16)}vh`;
      for (const top of [true, false]) {
        const out = top ? "0 -100%" : "0 100%";
        overlay(false, { background: "#000", opacity: "1", height, inset: top ? "0 0 auto 0" : "auto 0 0 0", translate: out }, envelope("0 0", "translate", out));
      }
      return total;
    }
    case "gray":
      overlay(true, { backdropFilter: `grayscale(${strength})` });
      return total;
    case "blur":
      overlay(true, { backdropFilter: `blur(${(strength * 1.2 * vmin).toFixed(1)}px)` });
      return total;
    case "invert":
      overlay(true, { backdropFilter: `invert(${strength})` });
      return total;
    case "blink": {
      const count = Math.max(1, Math.min(12, Math.round(options.count ?? 3)));
      const gap = blinkGap(options.gap, strength);
      const color = options.dark ? dark(strength) : light(strength);
      if (reducedMotion()) {
        overlay(true, { background: color }, [{ opacity: 0 }, { opacity: 0.6, offset: 0.3 }, { opacity: 0 }], gap * 2);
        return gap * 2;
      }
      const frames: Keyframe[] = [];
      for (let i = 0; i < count; i++) {
        frames.push({ opacity: 0, offset: i / count }, { opacity: 1, offset: (i + 0.2) / count }, { opacity: 0, offset: (i + 0.6) / count });
      }
      frames.push({ opacity: 0, offset: 1 });
      overlay(!options.dark, { background: color }, frames, gap * count);
      return gap * count;
    }
    case "shake": {
      if (reducedMotion()) return 0;
      const amp = strength * vmin * 2.2;
      const steps = Math.max(4, Math.round(hold / 45));
      const frames: Keyframe[] = [{ translate: "0px 0px" }];
      for (let i = 1; i < steps; i++) {
        const fall = 1 - i / steps;
        frames.push({ translate: `${((Math.random() - 0.5) * 2 * amp * fall).toFixed(1)}px ${((Math.random() - 0.5) * 2 * amp * fall).toFixed(1)}px` });
      }
      frames.push({ translate: "0px 0px" });
      const duration = Math.max(60, hold) * k;
      for (const node of stageNodes()) track(node.animate(frames, { duration, composite: "add" }));
      return Math.max(60, hold);
    }
    case "zoom": {
      if (reducedMotion()) return 0;
      const c = centerPoint();
      const peak = `${1 + strength * 0.25}`;
      if (options.panTo) {
        const toX = options.panTo.left + options.panTo.width / 2;
        const toY = options.panTo.top + options.panTo.height / 2;
        const midX = c.x + (toX - c.x) * 0.56;
        const midY = c.y + (toY - c.y) * 0.56;
        const startOffset = Math.max(0.08, Math.min(0.48, fadeIn / Math.max(1, total)));
        const endHoldOffset = Math.max(startOffset + 0.14, Math.min(0.84, (fadeIn + hold) / Math.max(1, total)));
        const frames: Keyframe[] = [
          { scale: "1", transformOrigin: `${c.x.toFixed(1)}px ${c.y.toFixed(1)}px`, easing: "cubic-bezier(.22,.78,.28,1)" },
          { scale: peak, transformOrigin: `${c.x.toFixed(1)}px ${c.y.toFixed(1)}px`, offset: startOffset, easing: "cubic-bezier(.45,.05,.55,.95)" },
          { scale: peak, transformOrigin: `${midX.toFixed(1)}px ${midY.toFixed(1)}px`, offset: endHoldOffset, easing: "cubic-bezier(.22,.78,.28,1)" },
          { scale: "1", transformOrigin: `${midX.toFixed(1)}px ${midY.toFixed(1)}px` },
        ];
        for (const node of stageNodes()) track(node.animate(frames, { duration: total * k }));
        return total;
      }
      const origin = `${c.x}px ${c.y}px`;
      const frames = envelope(peak, "scale", "1").map((frame) => ({ ...frame, transformOrigin: origin, easing: "cubic-bezier(.3,0,.2,1)" }));
      for (const node of stageNodes()) track(node.animate(frames, { duration: total * k }));
      return total;
    }
  }
  return 0;
}

function cardNode(instanceId: string | undefined): HTMLElement | null {
  if (!instanceId) return null;
  const bodyOf = bodySide(instanceId);
  if (bodyOf) return handTarget(bodyOf);
  for (const element of document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`)) {
    if (element.closest(".move-layer, .fx-layer")) continue;
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return element;
  }
  return null;
}

/** 효과마다 기본 길이(ms, ×1) */
export const CARD_MOTION_MS: Record<string, number> = { shake: 420, flash: 380, glow: 900, pulse: 600, float: 900, dark: 900, spin: 600, squash: 450 };

/** 카드 하나를 움직인다(흔들기·번쩍·빛 테두리 등). 카드를 못 찾으면 false */
export function playCardMotion(instanceId: string | undefined, effect: string, speed: number, options: { ms?: number; strength?: number; hue?: number | null } = {}): boolean {
  const element = cardNode(instanceId);
  if (!element || !(effect in CARD_MOTION_MS)) return false;
  const k = 1 / Math.max(speed, 0.05);
  const s = Math.max(0, options.strength ?? 1);
  const duration = Math.max(60, options.ms ?? CARD_MOTION_MS[effect]) * k;
  const glowColor = options.hue == null ? "rgba(255,236,160,0.95)" : `hsla(${options.hue},100%,65%,0.95)`;
  const still = reducedMotion();
  let frames: Keyframe[];
  let add = true;
  switch (effect) {
    case "shake": {
      if (still) return true;
      const a = 7 * s;
      frames = [0, a, -a, a * 0.7, -a * 0.6, a * 0.3, 0].map((x, i) => ({ translate: `${x}px ${i % 2 ? -a * 0.25 : 0}px` }));
      break;
    }
    case "flash": {
      const flash = getFxFlash();
      if (flash <= 0) return true;
      add = false;
      frames = [{ filter: "brightness(1)" }, { filter: `brightness(${1 + 2.4 * s * flash})`, offset: 0.25 }, { filter: "brightness(1)" }];
      break;
    }
    case "dark":
      add = false;
      frames = [{ filter: "brightness(1)" }, { filter: `brightness(${Math.max(0.1, 1 - 0.7 * s)})`, offset: 0.3 }, { filter: `brightness(${Math.max(0.1, 1 - 0.7 * s)})`, offset: 0.7 }, { filter: "brightness(1)" }];
      break;
    case "glow":
      add = false;
      frames = [
        { filter: `drop-shadow(0 0 0px ${glowColor})` },
        { filter: `drop-shadow(0 0 ${Math.round(16 * s)}px ${glowColor}) brightness(${1 + 0.3 * s})`, offset: 0.35 },
        { filter: `drop-shadow(0 0 0px ${glowColor})` },
      ];
      break;
    case "pulse":
      if (still) return true;
      frames = [{ scale: "1" }, { scale: `${1 + 0.15 * s}`, offset: 0.25 }, { scale: "1", offset: 0.5 }, { scale: `${1 + 0.07 * s}`, offset: 0.72 }, { scale: "1" }];
      break;
    case "float":
      if (still) return true;
      frames = [{ translate: "0px 0px" }, { translate: `0px ${-14 * s}px`, offset: 0.35, easing: "ease-in-out" }, { translate: `0px ${-14 * s}px`, offset: 0.6, easing: "ease-in" }, { translate: "0px 0px" }];
      break;
    case "spin":
      if (still) return true;
      frames = [{ rotate: "0deg", easing: "cubic-bezier(.5,0,.3,1)" }, { rotate: `${360 * Math.max(1, Math.round(s))}deg` }];
      break;
    case "squash":
      if (still) return true;
      frames = [
        { scale: "1 1" },
        { scale: `${1 + 0.2 * s} ${1 - 0.25 * s}`, offset: 0.25 },
        { scale: `${1 - 0.1 * s} ${1 + 0.12 * s}`, offset: 0.55 },
        { scale: "1 1" },
      ];
      break;
    default:
      return false;
  }
  track(element.animate(frames, { duration, easing: "ease-out", composite: add ? "add" : "replace" }));
  return true;
}

// ---------------------------------------------------------------------------- 글자 연출(묶음의 text 단계)

export const TEXT_STYLES = ["pop", "slam", "slide", "rise", "shake", "type"] as const;

export interface TextOptions {
  style?: string;
  /** 글자 크기(vmin, 기본 9) */
  size?: number;
  hue?: number | null;
  ms?: number;
  /** 자리 높이 배율만큼 아래로(음수면 위로) */
  dy?: number;
  /** 기울기(도) */
  angle?: number;
  /** 글자 바깥 빛 */
  glow?: boolean;
}

/** 큰 글자가 자리 위에 튀어나왔다 사라진다. 걸리는 시간(ms, ×1) */
export function playText(text: string, rect: DOMRect | null, speed: number, options: TextOptions = {}): number {
  if (!text || !rect) return 0;
  const k = 1 / Math.max(speed, 0.05);
  const ms = Math.max(200, options.ms ?? 1000);
  const style = options.style ?? "pop";
  const c = centerOf(rect);
  const node = document.createElement("div");
  node.className = `board-fx-text is-${style} ${options.glow === false ? "" : "is-glow"}`;
  node.textContent = text;
  const color = options.hue == null ? "#fff6d8" : `hsl(${options.hue} 100% 72%)`;
  const edge = options.hue == null ? "#c0641a" : `hsl(${options.hue} 85% 32%)`;
  Object.assign(node.style, {
    left: `${c.x}px`,
    top: `${c.y + rect.height * (options.dy ?? 0)}px`,
    fontSize: `${Math.max(1, options.size ?? 9)}vmin`,
    rotate: `${options.angle ?? 0}deg`,
    opacity: "0",
  });
  node.style.setProperty("--text-color", color);
  node.style.setProperty("--text-edge", edge);
  host(false).appendChild(node);
  nodes.push(node);
  const appear = Math.min(0.3, 220 / ms);
  const leave = Math.max(appear + 0.05, 1 - Math.min(0.35, 300 / ms));
  const center = "-50% -50%";
  let frames: Keyframe[];
  switch (style) {
    case "slam":
      frames = [
        { opacity: 0, translate: center, scale: "3", filter: "blur(6px)" },
        { opacity: 1, translate: center, scale: "0.92", filter: "blur(0px)", offset: appear * 0.6, easing: "ease-out" },
        { opacity: 1, translate: center, scale: "1", offset: appear },
        { opacity: 1, translate: center, scale: "1.04", offset: leave },
        { opacity: 0, translate: center, scale: "1.2" },
      ];
      break;
    case "slide":
      frames = [
        { opacity: 0, translate: "-120% -50%", scale: "1" },
        { opacity: 1, translate: center, offset: appear, easing: "cubic-bezier(.2,.8,.2,1)" },
        { opacity: 1, translate: "-46% -50%", offset: leave },
        { opacity: 0, translate: "20% -50%" },
      ];
      break;
    case "rise":
      frames = [
        { opacity: 0, translate: "-50% 10%", scale: "0.9" },
        { opacity: 1, translate: center, scale: "1", offset: appear, easing: "ease-out" },
        { opacity: 1, translate: "-50% -80%", offset: leave },
        { opacity: 0, translate: "-50% -140%" },
      ];
      break;
    case "shake":
      frames = [
        { opacity: 0, translate: center, scale: "1.3" },
        { opacity: 1, translate: center, scale: "1", offset: appear },
        ...[0.04, -0.04, 0.03, -0.03, 0.02, 0].map((x, i) => ({ opacity: 1, translate: `${-50 + x * 100}% -50%`, offset: appear + ((leave - appear) * (i + 1)) / 7 })),
        { opacity: 1, translate: center, offset: leave },
        { opacity: 0, translate: center, scale: "0.9" },
      ];
      break;
    case "type": {
      // 한 글자씩 나타난다
      node.style.opacity = "1";
      node.style.translate = center;
      node.textContent = "";
      const chars = [...text];
      const step = (ms * 0.5) / Math.max(1, chars.length);
      chars.forEach((_, i) => at(i * step * k, () => (node.textContent = chars.slice(0, i + 1).join(""))));
      frames = [{ opacity: 1 }, { opacity: 1, offset: leave }, { opacity: 0 }];
      break;
    }
    default:
      frames = [
        { opacity: 0, translate: center, scale: "0.3" },
        { opacity: 1, translate: center, scale: "1.12", offset: appear * 0.7, easing: "ease-out" },
        { opacity: 1, translate: center, scale: "1", offset: appear },
        { opacity: 1, translate: center, scale: "1", offset: leave },
        { opacity: 0, translate: center, scale: "0.85" },
      ];
  }
  track(node.animate(frames, { duration: ms * k, fill: "forwards" }));
  remove(node, ms * k + 60);
  return ms;
}
