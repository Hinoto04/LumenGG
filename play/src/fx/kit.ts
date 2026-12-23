import type { Rgb } from "../anim/art";
import type { ArtStep, CardFx, FxAnchor, FxStep } from "./types";

/**
 * 묶음(packs)을 짧게 적기 위한 도우미. 모두 그냥 단계 데이터를 돌려주므로 묶음은 여전히 데이터다.
 *
 * 각도: 0이면 상대를 향해 볼록한 베기, 시계 방향. 색(c): 숫자면 색상각, 배열이면 RGB, 빼면 쓰는 캐릭터의 테마 색.
 * 크기는 카드 높이 배율, 시간은 ×1 ms. t는 맞는 순간 기준(음수면 먼저).
 */

export type Tint = number | Rgb;
export type Opt = Partial<Omit<ArtStep, "do" | "name">> & { c?: Tint };
export type Steps = (FxStep | FxStep[])[];

const flat = (steps: Steps): FxStep[] => steps.flat();

export const WHITE: Rgb = [255, 255, 255];

/** 빛 그림 하나 */
export function art(name: string, o: Opt = {}): FxStep {
  const { c, ...rest } = o;
  const tint = c == null ? {} : typeof c === "number" ? { hue: c } : { color: c };
  return { do: "art", name, at: "target", ...tint, ...rest };
}

/** 파티클 */
export const p = (preset: string, scale = 1, o: { t?: number; at?: FxAnchor; hue?: number; dy?: number; amount?: number } = {}): FxStep => ({
  do: "burst",
  at: "target",
  preset,
  scale,
  ...o,
});

/** 초승달처럼 휜 그림을 각도만큼 돌려도 칼날이 맞는 자리를 지나게 옮긴다 */
function through(angle: number, k: number) {
  const a = (angle * Math.PI) / 180;
  return { x: Math.round(-Math.sin(a) * k * 100) / 100, y: Math.round(Math.cos(a) * k * 100) / 100 };
}

/** 휘두르는 베기 */
export const slash = (angle = 0, o: Opt = {}) =>
  art("arc", { angle, size: 2.5, wipe: "right", trail: true, reveal: 0.42, ms: 380, ...through(angle, 0.22 * (o.size ?? 2.5)), ...o });
/** 다리로 휩쓰는 넓은 결 */
export const kick = (angle = 0, o: Opt = {}) =>
  art("sweep", { angle, size: 2.6, wipe: "right", trail: true, reveal: 0.45, ms: 420, ...through(angle, 0.16 * (o.size ?? 2.6)), ...o });
/** 곧은 칼자국 */
export const cut = (angle = 0, o: Opt = {}) => art("cut", { angle, size: 0.75, wipe: "right", trail: true, reveal: 0.35, ms: 330, ...o });
/** X자 베기 */
export const cross = (o: Opt = {}) => [cut(42, o), cut(-42, { ...o, t: (o.t ?? 0) + 70, flip: true })];
/** 난무: 곧은 칼자국 여러 번 */
export const flurry = (n = 5, o: Opt = {}) => cut(20, { n, gap: 48, fan: 230, scatter: [0.7, 0.7], size: 0.6, ms: 260, ...o });
/** 찌르기 */
export const pierce = (o: Opt = {}) => art("thrust", { size: 2.7, y: 0.45, drift: [0, -0.55], wipe: "up", trail: true, reveal: 0.35, ms: 340, ...o });
/** 주먹이 꽂힌다 */
export const punch = (o: Opt = {}) => [
  art("burst", { size: 1.7, grow: [0.35, 1], ms: 340, fade: 0.25, ...o }),
  art("ring", { size: 1.7, grow: [0.3, 1.2], ms: 380, fade: 0.2, alpha: 0.7, ...o, ...(o.size ? { size: o.size } : {}) }),
];
/** 커다란 한 방: 집중선까지 */
export const smash = (o: Opt = {}) => [
  art("burst", { size: 2.5, grow: [0.35, 1], ms: 420, fade: 0.28, ...o }),
  art("lines", { size: 3.6, grow: [1.15, 0.95], ms: 360, fade: 0.3, alpha: 0.75, ...o, ...(o.size ? { size: o.size * 1.4 } : {}) }),
  art("ring", { size: 2.7, grow: [0.3, 1.2], ms: 460, fade: 0.2, alpha: 0.6, ...o, ...(o.size ? { size: o.size * 1.1 } : {}) }),
];
/** 내리찍기: 바닥이 갈라지고 먼지가 인다 */
export const slam = (o: Opt = {}) => [
  art("crack", { size: 2.3, wipe: "out", reveal: 0.16, ms: 780, fade: 0.5, ...o }),
  art("ring", { size: 2.2, grow: [0.3, 1.2], ms: 420, fade: 0.2, alpha: 0.7, ...o }),
  dust({ ...(o.t != null ? { t: o.t } : {}) }),
];
/** 먼지 */
export const dust = (o: Opt = {}) => art("smoke", { size: 2.2, grow: [0.5, 1.2], spin: 30, ms: 720, fade: 0.2, alpha: 0.55, c: [190, 180, 165], solid: 0.35, aim: false, ...o });
/** 움켜쥐기: 고리가 조여들고 터진다 */
export const grab = (o: Opt = {}) => [
  art("ring", { size: 2.4, grow: [1.3, 0.35], ms: 280, fade: 0.8, t: -200, ...o }),
  art("lines", { size: 2.8, grow: [1.3, 0.7], ms: 300, fade: 0.6, alpha: 0.6, t: -160, ...o }),
  art("burst", { size: 1.5, grow: [0.3, 1], ms: 340, fade: 0.25, t: 60, ...o }),
];
/** 휘감아 도는 바람·먹 */
export const whirl = (o: Opt = {}) => art("swirl", { size: 2.4, spin: 240, grow: [0.6, 1.1], wipe: "turn", reveal: 0.35, ms: 560, ...o });
/** 불길 소용돌이 */
export const blazeSpin = (o: Opt = {}) => art("flame", { size: 2.4, spin: 160, grow: [0.45, 1.1], ms: 600, fade: 0.35, ...o });
/** 자리에서 솟는 불기둥(화면 위쪽으로) */
export const pillar = (o: Opt = {}) => art("blaze", { size: 2.6, y: -0.55, aim: false, wipe: "up", reveal: 0.25, grow: [0.8, 1.1], ms: 620, fade: 0.4, ...o });
/** 빛줄기: 이쪽 카드에서 상대까지 */
export const beam = (o: Opt = {}) => [
  art("beam", { at: "self", to: "target", beam: true, size: 0.55, ms: 460, reveal: 0.22, fade: 0.45, ...o }),
  art("burst", { size: 1.8, grow: [0.4, 1], ms: 420, fade: 0.3, ...(o.c != null ? { c: o.c } : {}), ...(o.t != null ? { t: o.t } : {}) }),
];
/** 그림이 이쪽에서 날아가 맞는 순간에 닿는다 */
export const shot = (name: string, o: Opt = {}) => art(name, { at: "self", to: "target", size: 0.9, ms: 240, ...o });
/** 하늘에서 떨어져 꽂힌다(맞는 순간에 닿는다) */
export const drop = (name: string, o: Opt = {}) =>
  art(name, { aim: false, size: 1.7, y: -1.7, drift: [0, 1.7], ease: "in", ms: 400, t: -270, fade: 0.8, grow: [1.1, 1], ...o });
/** 그림이 톡 나타났다 사라진다 */
export const icon = (name: string, o: Opt = {}) => art(name, { aim: false, size: 1.35, grow: [0.45, 1.05], ms: 640, fade: 0.5, ...o });
/** 바닥 문양이 돌며 그려진다 */
export const seal = (name = "seal", o: Opt = {}) => art(name, { aim: false, size: 2.3, spin: 70, grow: [0.75, 1.05], wipe: "turn", reveal: 0.35, ms: 820, fade: 0.55, ...o });
/** 물어뜯기: 위아래 이빨이 맞물린다 */
export const bite = (o: Opt = {}) => [
  art("fangs", { size: 1.05, y: -0.75, drift: [0, 0.5], ease: "in", ms: 420, t: -170, fade: 0.7, ...o }),
  art("fangs", { size: 1.05, y: 0.75, drift: [0, -0.5], angle: 180, ease: "in", ms: 420, t: -170, fade: 0.7, ...o }),
];
/** 발톱 자국 */
export const rake = (angle = 0, o: Opt = {}) => art("claws", { angle, size: 2, wipe: "down", trail: true, reveal: 0.4, ms: 440, ...o });
/** 반짝 */
export const glint = (o: Opt = {}) => art("star", { aim: false, size: 1.6, grow: [0.4, 1.1], spin: 40, ms: 420, fade: 0.35, ...o });
/** 번개 튐 */
export const zap = (o: Opt = {}) => art("volt", { size: 2.1, grow: [0.55, 1.1], ms: 360, fade: 0.35, aim: false, ...o });
/** 하늘에서 내리꽂히는 번개 */
export const thunder = (o: Opt = {}) => [
  art("lightning", { aim: false, size: 4.2, y: -1.9, wipe: "down", reveal: 0.12, ms: 380, fade: 0.35, ...o }),
  zap({ ...(o.c != null ? { c: o.c } : {}), t: (o.t ?? 0) + 40 }),
];

/** 막기: 상대 쪽에 막이 선다(self = 이 카드) */
export const wall = (o: Opt = {}) => [
  art("barrier", { at: "self", size: 1.15, y: -0.55, wipe: "out", reveal: 0.25, grow: [0.85, 1.05], ms: 560, fade: 0.45, ...o }),
  art("shield", { at: "self", size: 1.7, grow: [0.8, 1.05], ms: 480, fade: 0.25, alpha: 0.5, aim: false, ...o, ...(o.size ? { size: o.size * 1.5 } : {}) }),
];
/** 피하기: 옆으로 스치는 바람 자국 */
export const sway = (side: 1 | -1 = 1, o: Opt = {}) => [
  art("sweep", { at: "self", size: 1.9, angle: 90 * side, x: 0.35 * side, drift: [0.5 * side, 0], wipe: side > 0 ? "right" : "left", trail: true, reveal: 0.4, ms: 440, alpha: 0.8, ...o }),
  dust({ at: "self", size: 1.4, alpha: 0.35, y: 0.3 }),
];

/** 이 판정 결과일 때만 */
export function when(result: string | string[], ...steps: Steps): FxStep[] {
  const list = Array.isArray(result) ? result : [result];
  return flat(steps).map((step) => ({ ...step, if: { ...step.if, result: list } }));
}
/** 이 상태가 켜져 있을 때만(상대는 rival) */
export const state = (key: string, ...steps: Steps): FxStep[] => flat(steps).map((step) => ({ ...step, if: { ...step.if, selfState: [key] } }));
export const noState = (key: string, ...steps: Steps): FxStep[] => flat(steps).map((step) => ({ ...step, if: { ...step.if, selfNoState: [key] } }));
export const rivalState = (key: string, ...steps: Steps): FxStep[] => flat(steps).map((step) => ({ ...step, if: { ...step.if, rivalState: [key] } }));
/** 모두 t만큼 늦춘다 */
export const later = (t: number, ...steps: Steps): FxStep[] => flat(steps).map((step) => ({ ...step, t: (step.t ?? 0) + t }));

const LANDED = ["hit", "counter"];

/**
 * 카드에 효과마다 다른 연출을 더한다. 키는 효과 id에서 카드 코드를 뺀 나머지("n1").
 * healed·fpGained·backlash·right·wrong: 효과의 결과가 나올 때(fx/types.ts의 CardFx 참고)
 */
export function on(
  fx: CardFx,
  effects: Record<string, Steps>,
  result: { healed?: Steps; fpGained?: Steps; backlash?: Steps; right?: Steps; wrong?: Steps } = {},
): CardFx {
  const hook = (steps: Steps | undefined) => (steps ? { steps: flat(steps) } : undefined);
  const out: CardFx = { ...fx, effects: Object.fromEntries(Object.entries(effects).map(([key, steps]) => [key, flat(steps)])) };
  if (result.healed) out.healed = hook(result.healed);
  if (result.fpGained) out.fpGained = hook(result.fpGained);
  if (result.backlash) out.backlash = hook(result.backlash);
  if (result.right || result.wrong) out.guessed = { right: flat(result.right ?? []), wrong: flat(result.wrong ?? []) };
  return out;
}

/** 들어갔을 때만 있는 연출 */
export const hit = (name: string, ...steps: Steps): CardFx => ({ name, judged: { when: "landed", steps: flat(steps) } });

/**
 * 여러 순간에 연출이 있는 카드. 적지 않은 결과는 캐릭터 공통 연출이 채운다.
 * dodge·guard·clash: 이 카드가 피했다·막았다·상쇄했다. ab: 효과가 발동해 떠 있을 때(only: 효과 id 끝). place: 루멘 존에 놓일 때
 */
export function act(
  name: string,
  on: { hit?: Steps; counter?: Steps; dodge?: Steps; guard?: Steps; clash?: Steps; missed?: Steps; any?: Steps; ab?: Steps; only?: string[]; place?: Steps },
): CardFx {
  const steps = [
    ...when(on.counter ? ["hit"] : LANDED, ...(on.hit ?? [])),
    ...when("counter", ...(on.counter ?? [])),
    ...when("dodge", ...(on.dodge ?? [])),
    ...when("guard", ...(on.guard ?? [])),
    ...when("clash", ...(on.clash ?? [])),
    ...when(["guarded", "opponent_dodge"], ...(on.missed ?? [])),
    ...flat(on.any ?? []),
  ];
  return {
    name,
    ...(steps.length ? { judged: { when: "any" as const, steps } } : {}),
    ...(on.ab ? { ability: { ...(on.only ? { only: on.only } : {}), steps: flat(on.ab) } } : {}),
    ...(on.place ? { moved: { to: "lumen", afterLanding: true, steps: flat(on.place) } } : {}),
  };
}
