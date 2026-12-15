import { later, showCutIn } from "../anim/fx";
import { timeWarp } from "../anim/timeWarp";
import { LANGUAGE } from "../i18n";
import { cardRectAnywhere, playBurst, playCardMotion, playClip, effectUrl, playText, playClaw, playCrawl, playProjectile, playScreen, playScreenStroke, playStamp, sideZoneRect } from "../anim/boardFx";
import { along, bolt, burst, missile, snowstorm } from "../anim/particles";
import type { Side } from "../protocol";
import { condMet, type FxCondContext } from "./conditions";
import type { FxAnchor, FxStep, FxText, Range } from "./types";

/**
 * 연출 묶음의 단계(steps)를 실제로 그린다. 자리는 그리는 순간에 찾는다(카드가 움직였어도 맞게).
 */

export interface FxZone {
  owner: Side;
  zone: string;
  field: "me" | "opp";
}

export interface FxPlace {
  /** self 쪽 필드 */
  field: "me" | "opp";
  /** self 카드 */
  source?: string;
  /** target 카드 */
  target?: string;
  /** (이동) 떠난·들어간 영역 */
  fromZone?: FxZone;
  toZone?: FxZone;
  /** 같은 카드가 연달아 주는 타격 순번(날아오는 그림을 조금씩 비껴 쏜다) */
  index?: number;
  /** 세트 색 순환: 숫자면 이 색, null이면 색 없이 monoParticles */
  hue?: number | null;
  monoParticles?: string;
  /** 단계 조건(step.if)을 볼 판 정보. 없으면 조건을 보지 않는다(확률만) */
  cond?: FxCondContext;
  /** 컷인이 쓸 판 정보(캐릭터 그림·카드). 없으면 cond를 쓴다 */
  info?: FxCondContext;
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

/** 그쪽 배틀 카드(없으면 배틀 존) */
export const battleOf = (field: "me" | "opp") => visible(`.field-${field} .battle-zone .card`) ?? visible(`.field-${field} .battle-zone`);
export const fieldRect = (field: "me" | "opp") => visible(`.field-${field}`);

const zoneOf = (zone: FxZone | undefined) => (zone ? sideZoneRect(zone.owner, zone.zone, zone.field) : null);

function rectOf(anchor: FxAnchor, place: FxPlace): DOMRect | null {
  switch (anchor) {
    case "self":
      return cardRectAnywhere(place.source) ?? zoneOf(place.toZone) ?? zoneOf(place.fromZone) ?? battleOf(place.field);
    case "target":
      return cardRectAnywhere(place.target) ?? battleOf(rival(place.field));
    case "field":
      return fieldRect(place.field);
    case "rivalField":
      return fieldRect(rival(place.field));
    case "screen":
      return new DOMRect(0, 0, window.innerWidth, window.innerHeight);
    case "fromZone":
      return zoneOf(place.fromZone);
    case "toZone":
      return zoneOf(place.toZone);
  }
}

/** 화면 언어의 글자(없으면 한국어, 그다음 아무거나) */
export function textOf(text: FxText | undefined): string {
  if (text == null) return "";
  if (typeof text === "string") return text;
  return text[LANGUAGE as "ko" | "en" | "ja"] ?? text.ko ?? text.en ?? text.ja ?? "";
}

/** 이 단계가 맞는 순간보다 얼마나 먼저 시작해야 하는지(ms, ×1) */
export function leadOf(step: FxStep): number {
  if (step.do === "missile") return (step.ms ?? 420) + Math.max(0, (step.count ?? 1) - 1) * (step.gap ?? 85);
  return 0;
}

/** 단계 하나를 지금 그린다. 기다려야 할 시간(ms, ×1)을 돌려준다 */
function runStep(step: FxStep, place: FxPlace, speed: number): number {
  const hold = step.hold ?? 0;
  switch (step.do) {
    case "burst": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const c = centerOf(rect);
      burst(step.preset, c.x, c.y + rect.height * (step.dy ?? 0), { speed, hue: step.hue, amount: step.amount, scale: (step.scale ?? 1) * cardScale(rect) });
      return hold;
    }
    case "missile": {
      const to = rectOf(step.to, place);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      if (!to || (step.from !== "sky" && !fromRect)) return 0;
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
      return hold;
    }
    case "bolt": {
      const to = rectOf(step.to, place);
      if (!to) return 0;
      const c = centerOf(to);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      const from = fromRect
        ? centerOf(fromRect)
        : { x: c.x + (Math.random() - 0.5) * to.width * 0.8, y: Math.max(-vmin() * 4, c.y - to.height * (step.rise ?? 2.6)) };
      bolt(from, c, { speed, scale: (step.scale ?? 1) * cardScale(to), ms: step.ms, hue: step.hue, branches: step.branches });
      return hold;
    }
    case "along": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const y = rect.top + rect.height * (step.y ?? 0.5);
      const reach = rect.width * (step.reach ?? 0);
      along(
        step.preset,
        { x: rect.left - reach, y },
        { x: rect.right + reach, y: y - rect.height * (step.tilt ?? 0) },
        { speed, hue: step.hue, scale: (step.scale ?? 1) * cardScale(rect), density: step.density, delayMs: step.sweep },
      );
      return hold;
    }
    case "sprite": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const mono = place.hue === null;
      const ok = playBurst(step.name, rect, place.field, speed, {
        scale: step.scale,
        hue: place.hue ?? step.hue,
        ms: step.ms,
        spin: step.spin,
        shake: step.shake,
        particles: mono ? (place.monoParticles ?? step.particles) : step.particles,
      });
      return ok ? hold : 0;
    }
    case "stamp":
      return playStamp(step.name, rectOf(step.at, place), speed, step.className, step.ratio) ? hold : 0;
    case "stroke":
      return playScreenStroke(step.name, speed, { ms: step.ms, angle: step.angle, height: step.height, sweep: step.sweep }) ? hold : 0;
    case "snowstorm":
      snowstorm(step.ms ?? 1800, { speed });
      return hold;
    case "projectile":
      return Math.max(
        hold,
        playProjectile(step.name, place.source, place.target, rival(place.field), speed, {
          index: place.index ?? 0,
          hue: step.hue,
          spin: step.spin,
          glow: step.glow,
          sparkHue: step.sparkHue,
        }),
      );
    case "crawl":
      return playCrawl(step.name, rectOf(step.from, place), rectOf(step.to, place), speed, 0) ? hold : 0;
    case "claw":
      return playClaw(place.target, rival(place.field), speed, step.pattern) ? hold : 0;
    case "clip": {
      const from = rectOf(step.at, place);
      if (!from) return 0;
      playClip(
        {
          name: step.name,
          from,
          to: step.to ? rectOf(step.to, place) : null,
          size: step.size,
          aspect: step.aspect,
          glow: step.glow,
          flip: step.flip,
          hue: place.hue ?? step.hue,
          keys: step.keys,
          bursts: step.bursts,
        },
        speed,
      );
      return hold;
    }
    case "screen": {
      const center = step.effect === "spotlight" || step.effect === "zoom" ? rectOf(step.at ?? "target", place) : null;
      const total = playScreen(
        {
          effect: step.effect,
          in: step.in,
          ms: step.ms,
          out: step.out,
          strength: step.strength,
          hue: place.hue ?? step.hue,
          center,
          radius: step.radius,
          count: step.count,
          gap: step.gap,
          dark: step.dark,
        },
        speed,
      );
      return total ? hold : 0;
    }
    case "hitstop": {
      const ms = Math.max(0, step.ms ?? 90);
      timeWarp(0, ms / Math.max(speed, 0.05));
      return hold;
    }
    case "slowmo": {
      const ms = Math.max(0, step.ms ?? 600);
      const out = Math.max(0, step.out ?? 250);
      const k = 1 / Math.max(speed, 0.05);
      timeWarp(Math.max(0.05, Math.min(1, step.rate ?? 0.3)), ms * k, out * k);
      return hold;
    }
    case "text": {
      const shown = playText(textOf(step.text), rectOf(step.at ?? "target", place), speed, {
        style: step.style,
        size: step.size,
        hue: place.hue ?? step.hue,
        ms: step.ms,
        dy: step.dy,
        angle: step.angle,
        glow: step.glow,
      });
      return shown ? hold : 0;
    }
    case "cutin": {
      const info = place.info ?? place.cond;
      const self = info?.self;
      const card = info?.selfCard;
      const picture = step.picture === "@character" ? (self?.character?.img ?? undefined) : step.picture ? effectUrl(step.picture) : undefined;
      const ms = Math.max(400, step.ms ?? 1400);
      const hue = place.hue ?? step.hue;
      showCutIn(
        {
          side: (card?.owner ?? "p1") as "p1" | "p2",
          kind: "custom",
          mine: place.field === "me",
          title: textOf(step.title) || String(card?.name ?? ""),
          sub: textOf(step.sub) || undefined,
          word: step.word,
          picture: picture || undefined,
          card: picture ? undefined : card,
          color: hue != null ? `hsl(${hue} 80% 60%)` : (self?.character?.color ?? undefined) || undefined,
        },
        ms / Math.max(speed, 0.05),
      );
      return Math.max(hold, ms);
    }
    case "card": {
      const id = step.at === "self" ? place.source : place.target;
      return playCardMotion(id, step.effect, speed, { ms: step.ms, strength: step.strength, hue: place.hue ?? step.hue }) ? hold : 0;
    }
  }
}

/**
 * 단계를 moment(ms ×1, 지금부터) 기준으로 예약한다. 날아가는 단계는 그만큼 먼저 쏴서 moment에 닿게 한다.
 * dur는 배속을 반영해 ms를 줄이는 함수(재생기의 dur).
 */
export function runSteps(steps: FxStep[], place: FxPlace, moment: number, speed: number, dur: (ms: number) => number) {
  for (const step of steps) {
    if (!condMet(step.if, place.cond)) continue;
    const at = Math.max(0, moment + (step.t ?? 0) - leadOf(step));
    if (at <= 0) runStep(step, place, speed);
    else later(dur(at), () => runStep(step, place, speed));
  }
}

/** 단계를 지금 그리고(t가 있으면 그만큼 뒤에), 다음 이벤트가 기다릴 시간(ms, ×1)을 돌려준다 */
export function runStepsNow(steps: FxStep[], place: FxPlace, speed: number, dur: (ms: number) => number): number {
  let wait = 0;
  for (const step of steps) {
    if (!condMet(step.if, place.cond)) continue;
    const at = step.t ?? 0;
    if (at <= 0) wait = Math.max(wait, runStep(step, place, speed));
    else {
      later(dur(at), () => runStep(step, place, speed));
      wait = Math.max(wait, at + (step.hold ?? 0));
    }
  }
  return wait;
}
