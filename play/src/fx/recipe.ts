import { later } from "../anim/fx";
import { cardRectAnywhere } from "../anim/boardFx";
import { bolt, burst, missile } from "../anim/particles";
import type { FxAnchor, FxStep, Range } from "./types";

/**
 * 연출 묶음의 단계(steps)를 실제로 그린다. 자리는 그리는 순간에 찾는다(카드가 움직였어도 맞게).
 */

export interface FxPlace {
  /** self 쪽 필드 */
  field: "me" | "opp";
  /** self 카드 */
  source?: string;
  /** target 카드 */
  target?: string;
}

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const pick = (value: Range | undefined, fallback: number) =>
  value == null ? fallback : typeof value === "number" ? value : value[0] + Math.random() * (value[1] - value[0]);
const centerOf = (rect: DOMRect) => ({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
/** 카드 높이 12vmin을 1로 */
const cardScale = (rect: DOMRect) => Math.max(0.6, Math.min(1.4, rect.height / (vmin() * 12)));
const rival = (field: "me" | "opp") => (field === "me" ? "opp" : "me");

function visible(selector: string): DOMRect | null {
  for (const element of document.querySelectorAll<HTMLElement>(selector)) {
    if (element.closest(".move-layer, .fx-layer")) continue;
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return rect;
  }
  return null;
}

const battleOf = (field: "me" | "opp") => visible(`.field-${field} .battle-zone .card`) ?? visible(`.field-${field} .battle-zone`);

function rectOf(anchor: FxAnchor, place: FxPlace): DOMRect | null {
  switch (anchor) {
    case "self":
      return cardRectAnywhere(place.source) ?? battleOf(place.field);
    case "target":
      return cardRectAnywhere(place.target) ?? battleOf(rival(place.field));
    case "field":
      return visible(`.field-${place.field}`);
    case "rivalField":
      return visible(`.field-${rival(place.field)}`);
    case "screen":
      return new DOMRect(0, 0, window.innerWidth, window.innerHeight);
  }
}

/** 이 단계가 맞는 순간보다 얼마나 먼저 시작해야 하는지(ms, ×1) */
function leadOf(step: FxStep): number {
  if (step.do === "missile") return (step.ms ?? 420) + Math.max(0, (step.count ?? 1) - 1) * (step.gap ?? 85);
  return 0;
}

function runStep(step: FxStep, place: FxPlace, speed: number) {
  switch (step.do) {
    case "burst": {
      const rect = rectOf(step.at, place);
      if (!rect) return;
      const c = centerOf(rect);
      burst(step.preset, c.x, c.y, { speed, hue: step.hue, amount: step.amount, scale: (step.scale ?? 1) * cardScale(rect) });
      return;
    }
    case "missile": {
      const to = rectOf(step.to, place);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      if (!to || (step.from !== "sky" && !fromRect)) return;
      const center = centerOf(to);
      const size = cardScale(to);
      const count = Math.max(1, step.count ?? 1);
      const [sx, sy] = step.scatter ?? [0, 0];
      for (let i = 0; i < count; i++) {
        const last = i === count - 1;
        const point = last ? center : { x: center.x + (Math.random() - 0.5) * to.width * sx, y: center.y + (Math.random() - 0.5) * to.height * sy };
        const from = fromRect ? centerOf(fromRect) : { x: point.x + window.innerWidth * pick(step.skew, 0.2), y: -vmin() * 8 };
        missile(from, point, {
          speed,
          ms: step.ms ?? 420,
          delay: i * (step.gap ?? 85),
          arc: pick(step.arc, 0.05),
          lift: step.lift,
          hue: step.hue,
          scale: size * pick(step.scale, 1) * (last && count > 1 ? (step.lastScale ?? 1) : 1),
          head: step.head,
          trail: step.trail,
          impact: step.impact,
        });
      }
      return;
    }
    case "bolt": {
      const to = rectOf(step.to, place);
      if (!to) return;
      const c = centerOf(to);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      const from = fromRect
        ? centerOf(fromRect)
        : { x: c.x + (Math.random() - 0.5) * to.width * 0.8, y: Math.max(-vmin() * 4, c.y - to.height * (step.rise ?? 2.6)) };
      bolt(from, c, { speed, scale: (step.scale ?? 1) * cardScale(to), ms: step.ms, hue: step.hue, branches: step.branches });
      return;
    }
  }
}

/**
 * 단계를 moment(ms ×1, 지금부터) 기준으로 예약한다. 날아가는 단계는 그만큼 먼저 쏴서 moment에 닿게 한다.
 * dur는 배속을 반영해 ms를 줄이는 함수(재생기의 dur).
 */
export function runSteps(steps: FxStep[], place: FxPlace, moment: number, speed: number, dur: (ms: number) => number) {
  for (const step of steps) {
    const at = Math.max(0, moment + (step.t ?? 0) - leadOf(step));
    if (at <= 0) runStep(step, place, speed);
    else later(dur(at), () => runStep(step, place, speed));
  }
}
