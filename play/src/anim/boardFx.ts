/**
 * 보드 위 실제 카드 자리에서 움직이는 그림 연출(블랙 다트, 니들 스파이크, 엔드리스 발라레의 천 띠).
 *
 * 그림은 play/public/effects/(원본·프롬프트: docs/CARD_EFFECT_IMAGES.md). 검은 바탕 그림은 screen 합성으로
 * 빛만 남기고, 초록을 지운 그림(다트·천 띠)은 투명 webp를 그대로 얹는다.
 * 화면 좌표(fixed)에 img를 만들어 Web Animations로 움직이고, 끝나면 지운다. 카드가 화면에 없으면 하지 않는다.
 * 길이는 ×1 기준(ms)이고, 부르는 쪽이 배속(speed)을 넘긴다.
 */

import { playFxSound } from "../sound/sfx";

export function effectUrl(name: string): string {
  return `${import.meta.env.BASE_URL}effects/${name}.webp`;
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

function cardRect(instanceId: string | undefined): DOMRect | null {
  if (!instanceId) return null;
  const element = document.querySelector<HTMLElement>(`.battle-zone [data-instance-id="${CSS.escape(instanceId)}"]`);
  const rect = element?.getBoundingClientRect();
  return rect && rect.width > 0 && rect.height > 0 ? rect : null;
}

function cardElement(instanceId: string | undefined): HTMLElement | null {
  if (!instanceId) return null;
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

// ---------------------------------------------------------------------------- 블랙 다트

/** 조준 → 다트가 날아가 꽂히기까지(×1, ms). 판정 돌진은 이 뒤에 시작한다 */
export const DART_MS = 950;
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
    const size = h * 1.6;
    const burst = sprite({ name: "viola_needle_burst", x: b.x, y: b.y, width: size, height: size, originX: 0.33, originY: 0.55, angle: base, glow: true });
    burst.animate(
      [
        { opacity: 0, scale: "0.4" },
        { opacity: 1, scale: "1", offset: 0.15 },
        { opacity: 0, scale: "1.25" },
      ],
      { duration: 700 * k, easing: "ease-out", fill: "forwards" },
    );
    remove(burst, 760 * k);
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
}
