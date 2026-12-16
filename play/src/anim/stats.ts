import { burst } from "./particles";
import type { Side } from "../protocol";
import { later, shake, useFx } from "./fx";

/**
 * HP·FP 변화 연출. 변화를 일으킨 카드 자리(효과 발동 중이면 떠 있는 발동 카드)에 숫자를 크게 띄우고,
 * 잠시 보여 준 뒤 초상의 HP·FP 숫자로 날려 보낸다. 숫자가 도착하는 순간 초상의 값이 줄거나 늘고
 * HP 게이지가 닳는다(Board.tsx의 Portrait가 useFx.statHold를 본다).
 * 원인 카드를 찾지 못하면(라운드 정리로 FP가 0이 되는 등) 날리지 않고 초상 값만 바꾼다.
 */

export type StatKind = "hp" | "fp";

const POP_MS = 240;
const HOLD_MS = 420;
const FLIGHT_MS = 420;
const FADE_MS = 140;

export const statKey = (side: Side, kind: StatKind) => `${side}.${kind}`;

function visible(element: Element | null | undefined): element is HTMLElement {
  if (!element) return false;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function statTarget(side: Side, kind: StatKind): HTMLElement | null {
  const selector = kind === "hp" ? ".hp-bar b" : ".fp b";
  return (
    [...document.querySelectorAll<HTMLElement>(`.portrait.side-${side} ${selector}`)].find(
      (element) => visible(element) && !element.closest(".move-layer, .fx-layer"),
    ) ?? null
  );
}

let layer: HTMLDivElement | null = null;

/** 효과 발동 카드(.fx-layer)보다 위에 숫자를 그린다. */
function statLayer(): HTMLDivElement {
  if (layer && layer.isConnected) return layer;
  layer = document.createElement("div");
  layer.className = "stat-layer";
  layer.setAttribute("aria-hidden", "true");
  document.body.appendChild(layer);
  return layer;
}

/**
 * 숫자가 나오는 자리: 원인 카드가 보드에 그려져 있으면 그 카드(가드 데미지면 배틀 존의 그 카드),
 * 장 수만 보이는 더미 등에 있으면 그 영역, 둘 다 없으면 화면 가운데 떠 있는 발동 카드.
 */
function sourceRect(sourceId: string | null, sourceZone: { owner: Side; zone: string } | null): DOMRect | null {
  if (!sourceId) return null;
  const card = [...document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(sourceId)}"]`)].find(
    (element) => visible(element) && !element.closest(".fx-layer, .move-layer, .stat-layer"),
  );
  if (card) return card.getBoundingClientRect();
  if (sourceZone) {
    const zones = [
      ...document.querySelectorAll<HTMLElement>(
        `[data-drop-owner="${sourceZone.owner}"][data-drop-zone="${CSS.escape(sourceZone.zone)}"]`,
      ),
    ].filter(visible);
    const zone = zones.find((element) => element.classList.contains("pile")) ?? zones[0];
    if (zone) return zone.getBoundingClientRect();
  }
  const activation = useFx.getState().activation;
  if (activation && String(activation.card.instance_id) === sourceId) {
    const popup = document.querySelector(".fx-activation-card");
    if (visible(popup)) return popup.getBoundingClientRect();
  }
  return null;
}

function hold(key: string, value: number) {
  useFx.setState((state) => {
    const entry = state.statHold[key];
    return {
      statHold: {
        ...state.statHold,
        [key]: entry ? { ...entry, pending: entry.pending + 1 } : { value, pending: 1 },
      },
    };
  });
}

function release(key: string, value: number) {
  useFx.setState((state) => {
    const entry = state.statHold[key];
    if (!entry) return {};
    const rest = { ...state.statHold };
    if (entry.pending <= 1) delete rest[key];
    else rest[key] = { value, pending: entry.pending - 1 };
    return { statHold: rest };
  });
}

/**
 * 연출을 나중에 할 변화의 초상 값을 지금 값(value)으로 붙잡아 둔다. 돌려준 함수를 부르면 놓는다.
 * 놓기 직전에 flyStat을 부르면 그 숫자가 닿을 때까지 계속 붙잡힌다.
 */
export function holdStat(side: Side, kind: StatKind, value: number): () => void {
  const key = statKey(side, kind);
  hold(key, value);
  let done = false;
  return () => {
    if (done) return;
    done = true;
    release(key, value);
  };
}

/** 숫자가 도착한 자리를 잠깐 튀게 한다. HP는 게이지째(숫자만 키우면 게이지 안에서 잘린다). */
function bump(element: HTMLElement | null, kind: StatKind) {
  const subject = kind === "hp" ? element?.parentElement : element;
  const peak = kind === "hp" ? "1.12" : "1.45";
  subject?.animate?.([{ scale: "1" }, { scale: peak }, { scale: "1" }], { duration: 360, easing: "ease-out" });
}

/**
 * HP·FP 변화 하나를 연출한다. 숫자가 초상에 닿기까지 걸리는 시간(ms, 배속 반영 전)을 돌려준다.
 * 연출하지 않으면 0.
 */
/** 연타 숫자의 시작 자리: 가운데, 왼쪽, 오른쪽, 더 왼쪽… 으로 번갈아 흩고 위아래로 조금 엇갈린다(px) */
function spreadOffset(index: number): [number, number] {
  if (!index) return [0, 0];
  const unit = Math.min(window.innerWidth, window.innerHeight) / 100;
  const step = Math.ceil(index / 2) % 4 || 4;
  const side = index % 2 ? -1 : 1;
  return [side * step * 4.4 * unit, (index % 3 - 1) * 3.4 * unit];
}

export function flyStat(change: {
  side: Side;
  kind: StatKind;
  before: number;
  after: number;
  sourceId: string | null;
  /** 원인 카드가 지금 있는 영역(보드에 카드가 그려지지 않는 더미일 때 쓴다) */
  sourceZone?: { owner: Side; zone: string } | null;
  speed: number;
  /** 연타 중 몇 번째 숫자인지. 겹쳐 뜨므로 시작 자리를 부채꼴로 흩는다 */
  spread?: number;
  /** 숫자가 나올 자리(타격당한 카드). 주면 원인 카드 자리 대신 쓴다 */
  at?: DOMRect | null;
  /** 숫자가 나오기까지 기다리는 시간(실제 ms). 타격이 부딪히는 순간에 맞춘다 */
  delay?: number;
  /** 숫자를 띄우지 않고 delay 뒤에 초상 값만 바꾼다(마무리 데미지) */
  silent?: boolean;
}): number {
  const { side, kind, before, after, speed } = change;
  const amount = after - before;
  if (typeof document === "undefined" || !amount || speed >= 4) return 0;
  const target = statTarget(side, kind);
  const from = change.at ?? sourceRect(change.sourceId, change.sourceZone ?? null);
  if (!target || !from) return 0;

  const key = statKey(side, kind);
  hold(key, before);
  const delay = Math.max(0, change.delay ?? 0);
  if (change.silent) {
    later(delay, () => {
      release(key, after);
      if (kind === "hp" && amount < 0) shake(side);
      bump(statTarget(side, kind), kind);
    });
    return Math.max(1, delay * speed);
  }
  if (delay > 0) {
    later(delay, () => launch(change, target, from, key, amount));
    return launchTime(speed) * speed + delay * speed;
  }
  return launch(change, target, from, key, amount);
}

/** 숫자가 나와서 초상에 닿기까지(실제 ms) */
function launchTime(speed: number) {
  return (POP_MS + HOLD_MS + FLIGHT_MS) / speed;
}

function launch(
  change: { side: Side; kind: StatKind; after: number; speed: number; spread?: number },
  target: HTMLElement,
  from: DOMRect,
  key: string,
  amount: number,
): number {
  const { side, kind, after, speed } = change;

  const number = document.createElement("div");
  const tone = kind === "fp" ? "fp" : amount < 0 ? "damage" : "heal";
  number.className = `stat-fly tone-${tone}`;
  // HP는 부호 없이 색으로 구분한다(회복 초록, 피해 빨강). FP는 늘었는지 줄었는지 부호로 보여 준다.
  number.textContent = kind === "fp" ? `FP ${amount > 0 ? "+" : ""}${amount}` : String(Math.abs(amount));
  const [offsetX, offsetY] = spreadOffset(change.spread ?? 0);
  const startX = from.left + from.width / 2 + offsetX;
  const startY = from.top + from.height / 2 + offsetY;
  Object.assign(number.style, { left: `${startX}px`, top: `${startY}px` });
  statLayer().appendChild(number);

  const to = target.getBoundingClientRect();
  const dx = to.left + to.width / 2 - startX;
  const dy = to.top + to.height / 2 - startY;
  const pop = POP_MS / speed;
  const pause = HOLD_MS / speed;
  const flight = FLIGHT_MS / speed;
  const fade = FADE_MS / speed;
  const total = pop + pause + flight + fade;
  const arrive = pop + pause + flight;
  const frames: Keyframe[] = [
    { translate: "-50% -50%", scale: "0.4", opacity: 0, offset: 0, easing: "ease-out" },
    { translate: "-50% -50%", scale: "1.2", opacity: 1, offset: (pop * 0.6) / total, easing: "ease-in-out" },
    { translate: "-50% -50%", scale: "1", opacity: 1, offset: pop / total, easing: "linear" },
    { translate: "-50% -50%", scale: "1", opacity: 1, offset: (pop + pause) / total, easing: "cubic-bezier(0.5, 0, 0.75, 0.6)" },
    { translate: `calc(-50% + ${dx}px) calc(-50% + ${dy}px)`, scale: "0.4", opacity: 1, offset: arrive / total, easing: "linear" },
    { translate: `calc(-50% + ${dx}px) calc(-50% + ${dy}px)`, scale: "0.3", opacity: 0, offset: 1 },
  ];
  const animation = number.animate?.(frames, { duration: total, fill: "forwards" });
  const remove = () => number.remove();
  if (animation) {
    animation.onfinish = remove;
    animation.oncancel = remove;
  }
  // 탭이 가려져 애니메이션이 멈춰도 숫자와 붙잡아 둔 값이 남지 않게 시간으로 정리한다.
  later(total + 300, remove);
  // 숫자가 튀어나올 때와 체력에 닿을 때 알갱이를 뿌린다(anim/particles.ts)
  const big = Math.min(2, 0.7 + Math.abs(amount) / 800);
  if (tone === "damage") later(pop * 0.3, () => burst("wound", startX, startY, { speed, amount: big }));
  later(arrive, () => {
    const at = target.getBoundingClientRect();
    const cx = at.left + at.width / 2;
    const cy = at.top + at.height / 2;
    if (tone === "damage") burst("drain", cx, cy, { speed, amount: big });
    else if (tone === "heal") burst("heal", cx, cy, { speed });
    else burst("fp", cx, cy, { speed, hue: amount < 0 ? 215 : undefined, amount: 0.8 });
  });
  later(arrive, () => {
    release(key, after);
    if (kind === "hp" && amount < 0) shake(side);
    bump(statTarget(side, kind), kind);
  });
  return arrive * speed;
}
