import type { FxAnchor, FxStep } from "./types";
import { art, type Opt, type Steps, type Tint } from "./kit";
import { breakage, isTrail, journey, tagged, vanish as gone } from "./moveSteps";

export * from "./kit";

/**
 * 효과가 발동하는 순간(카드가 크게 떠 있을 때)의 연출 도우미. 무엇이 어디에 일어나는지를 그림으로 보여 준다.
 *
 * 시간: 0이 카드가 다 뜬 때, 1100ms쯤 뒤에 다음 이벤트(체력·카드 이동)가 온다. 그래서 0~300은 떠 있는 카드에서,
 * 300~1000은 효과가 닿는 자리(손패·루멘 존·초상·배틀 존)에서 일어난다.
 *
 * 카드를 옮기거나 부수는 도우미(cardsTo·fetch·leave·discard·banish·bounce·shatter·breaking)는 예외다. 발동할 때는 아무것도 그리지 않고,
 * 비용·고르기를 거쳐 카드가 실제로 옮겨지는 순간에 그린다(fx/moveSteps.ts). 옮겨진 카드마다 한 번씩 나오므로 장수는 읽는 사람을 위한 것이다.
 */

const flat = (steps: Opt): Opt => ({ aim: false, ...steps });
/** 떠 있는 카드에 */
export const me = (name: string, o: Opt = {}) => art(name, flat({ at: "self", ...o }));
/** 어떤 자리에 */
export const spot = (at: FxAnchor, name: string, o: Opt = {}) => art(name, flat({ at, ...o }));
/** 위아래가 있어 날아갈 때도 세워 두는 그림 */
const UPRIGHT = new Set(["mech", "blaze", "cat", "rabbit", "note", "bird", "shield", "gear", "skull", "taiji", "star5", "snowflake", "spider", "lantern", "hourglass", "drum", "pan", "scissors", "eye", "moon", "crescent_moon", "rose"]);
/** 한 자리에서 다른 자리로 날아가 t에 닿는다 */
export const fly = (from: FxAnchor, to: FxAnchor, name: string, o: Opt = {}) => art(name, { ...(UPRIGHT.has(name) ? { aim: false } : {}), at: from, to, size: 0.7, ms: 380, t: 620, ease: "linear", ...o });

/** 이동 연출에 물려줄 색(시간·크기는 실제 이동에 맞춘다) */
const look = ({ c, alpha }: Opt): Pick<Opt, "hue" | "color" | "alpha"> => ({
  ...(c == null ? {} : typeof c === "number" ? { hue: c } : { color: c }),
  ...(alpha == null ? {} : { alpha }),
});

/** 이 기술이 부서진다: 브레이크되는 순간 금이 가고 빛이 터진다 */
export const breaking = (o: Opt = {}) => breakage({ from: "self", to: "break" }, look(o));
const mote = (n: number) => (n <= 1 ? 1 : n <= 3 ? 0.75 : 0.55);
/** 자신이 FP를 얻는다: 기운이 모여 초상으로 날아간다 */
export const gainFp = (n = 4, o: Opt = {}, name = "star") => [
  me("ring", { size: 2.4, grow: [1.3, 0.35], ms: 380, fade: 0.8, alpha: 0.8, ...o }),
  fly("self", "portrait", name, { size: mote(n), n, gap: 60, scatter: [0.5, 0.4], ms: 360, t: 640, ...o }),
  spot("portrait", "ring", { size: 1.4, grow: [0.3, 1.2], ms: 420, t: 680, ...o }),
];
/** 상대가 FP를 얻는다(이쪽의 대가) */
export const giveFp = (n = 4, o: Opt = {}, name = "star") => [
  fly("self", "rivalPortrait", name, { size: mote(n), n, gap: 60, scatter: [0.5, 0.4], ms: 420, t: 640, ...o }),
  spot("rivalPortrait", "ring", { size: 1.4, grow: [0.3, 1.2], ms: 420, t: 680, ...o }),
];
/** 이어서 캐치할 수 있다: 상대에게 조준이 좁혀지고 이쪽 손에서 무언가가 튀어 나간다 */
export const catching = (name = "arrow", o: Opt = {}) => [
  spot("rivalHand", "reticle", { size: 2, grow: [1.7, 0.85], spin: 100, ms: 900, t: 180, fade: 0.6, ...(o.c != null ? { c: o.c } : {}) }),
  fly("hand", "rivalHand", name, { size: 0.95, ms: 300, t: 720, ease: "in", ...o }),
  spot("rivalHand", "burst", { size: 1.4, grow: [0.35, 1], ms: 360, t: 720, ...(o.c != null ? { c: o.c } : {}) }),
];
const IRON: [number, number, number] = [185, 190, 205];
/** 무엇을 못 하게 묶는다 */
export const bind = (at: FxAnchor, o: Opt = {}) => [
  spot(at, "chain", { size: 2.4, angle: 24, x: -0.5, drift: [0.5, 0], ease: "out", ms: 820, fade: 0.6, c: IRON, t: 240, ...o }),
  spot(at, "chain", { size: 2.4, angle: -24, x: 0.5, drift: [-0.5, 0], ease: "out", ms: 780, fade: 0.6, c: IRON, t: 300, ...o }),
];
/** 어떤 자리를 잠근다(겟 페이즈 스킵 등) */
export const locked = (at: FxAnchor, o: Opt = {}) => [
  ...bind(at, o),
  spot(at, "lock", { size: 1, grow: [1.6, 1], ms: 720, t: 420, fade: 0.6, ...o }),
];
/** 이번 턴 캐치할 수 없다: 이쪽 손이 묶인다 */
export const noCatch = (t = 240) => bind("hand", { t });
/** 3콤보까지만: 별 셋 뒤가 쇠사슬로 막힌다 */
export const threeOnly = (o: Opt = {}) => [
  ...[-0.55, 0, 0.55].map((x, i) => me("star5", { size: 0.6, x, y: 0.35, grow: [0.3, 1], ms: 820 - i * 90, t: i * 110, fade: 0.65, ...o })),
  me("chain", { size: 2.2, y: 0.35, ms: 620, t: 380, wipe: "right", reveal: 0.35, fade: 0.6, c: IRON }),
];
/** 강해진다 / 약해진다 */
export const up = (at: FxAnchor = "battle", o: Opt = {}) => spot(at, "chevron", { size: 1.5, y: 0.35, drift: [0, -0.7], ms: 760, fade: 0.5, t: 340, ...o });
export const down = (at: FxAnchor = "rivalBattle", o: Opt = {}) => spot(at, "chevron", { size: 1.5, angle: 180, y: -0.35, drift: [0, 0.7], ms: 760, fade: 0.5, t: 340, c: [130, 150, 255], ...o });
/** 레디 페이즈를 다시: 시계가 거꾸로 돈다 */
export const redo = (t = 380, o: Opt = {}) => [
  spot("battle", "rewind", { size: 1.7, spin: -330, ms: 860, fade: 0.65, t, ...o }),
  spot("rivalBattle", "rewind", { size: 1.7, spin: -330, ms: 860, fade: 0.65, t, ...o }),
];
/** 카드 몇 장이 옮겨 간다 */
export const cardsTo = (from: FxAnchor, to: FxAnchor, _n = 1, o: Opt = {}): FxStep[] => journey({ from, to }, look(o));
/** 카드가 옮겨지는 동안 그림이 따라간다. from이 self면 이 카드 자신이거나 새로 놓이는 토큰·사이드 덱의 카드다(어디서 오든 맞는다) */
export const travel = (from: FxAnchor, to: FxAnchor, name: string, o: Opt = {}): FxStep[] =>
  journey({ ...(from === "self" ? {} : { from }), to }, look(o)).map((step) => (isTrail(step) ? { ...step, name, size: 0.5, ...(UPRIGHT.has(name) ? { spin: 0 } : {}) } : step));
/** 이 효과로 카드가 from에서 to로 실제로 옮겨질 때 이 그림들을 낸다(0 = 떠나는 때, 460 = 도착). 자리는 fromZone·toZone으로 적는다 */
export const onMove = (from: FxAnchor | null, to: FxAnchor, ...steps: Steps): FxStep[] => tagged({ ...(from ? { from } : {}), to }, steps.flat());
/** 상대 기술이 무효가 되어 손으로 되돌아간다 */
export const bounce = (_t = 420, o: Opt = {}) => journey({ from: "rivalBattle", to: "rivalHand" }, look(o));
/** 회복: 십자 빛이 피어오른다 */
export const mend = (at: FxAnchor = "target", o: Opt = {}) => [
  spot(at, "plus", { size: 1.7, y: 0.25, drift: [0, -0.5], grow: [0.6, 1.1], ms: 900, fade: 0.45, c: [130, 255, 170], ...o }),
  spot(at, "ring", { size: 2, grow: [0.4, 1.2], ms: 560, alpha: 0.7, c: [130, 255, 170], ...o }),
];
/** 충격: 자신이 데미지를 받는다 */
export const jolt = (at: FxAnchor = "target", o: Opt = {}): FxStep[] => [
  spot(at, "burst", { size: 1.5, grow: [0.4, 1], ms: 340, ...o }),
  spot(at, "volt", { size: 1.7, grow: [0.5, 1.1], ms: 320, alpha: 0.7, ...o }),
];
/** 체력을 지불한다: 자기 몸에서 핏방울이 뽑혀 카드로 빨려 든다 */
export const bleed = (n = 5, o: Opt = {}): FxStep[] =>
  onHurt(
    fly("hand", "self", "droplet", { size: 0.5, n, gap: 50, scatter: [0.6, 0.6], ms: 420, t: 420 + (n - 1) * 25, c: [235, 20, 55], ...o }),
    spot("hand", "smoke", { size: 1.7, spin: 40, grow: [0.6, 1.1], ms: 620, alpha: 0.6, c: [200, 20, 55] }),
    spot("self", "ring", { size: 1.8, grow: [1.2, 0.4], ms: 420, t: 360, c: [235, 20, 55] }),
  );
/** FP가 0이 된다: 고리가 오므라들며 꺼진다 */
export const zeroFp = (at: FxAnchor, o: Opt = {}) => [
  spot(at, "ring", { size: 2, grow: [1.3, 0.15], ms: 520, fade: 0.8, t: 420, ...o }),
  spot(at, "shards", { size: 1.4, grow: [0.4, 1.2], ms: 480, t: 820, ...o }),
];
/** 상대 패를 들여다본다 */
export const peek = (o: Opt = {}) => [
  me("eye", { size: 1.3, grow: [0.5, 1.05], ms: 620, fade: 0.55, ...o }),
  spot("rivalHand", "reticle", { size: 1.5, x: -0.9, drift: [1.1, 0], ease: "out", spin: 90, ms: 860, t: 240, fade: 0.65, ...o }),
];

// ------------------------------------------------------------------ 공격 카드의 효과

/** 카드의 그림이 떠 있는 카드에 나타나는 모습. 그림마다 어울리는 움직임이 다르다 */
const MOTIF: Record<string, Opt> = {
  arc: { size: 2, wipe: "right", trail: true, reveal: 0.42, ms: 460 },
  sweep: { size: 2.1, wipe: "right", trail: true, reveal: 0.45, ms: 480 },
  cut: { size: 0.8, angle: -35, wipe: "right", trail: true, reveal: 0.4, ms: 440 },
  claws: { size: 1.7, wipe: "down", trail: true, reveal: 0.4, ms: 480 },
  thrust: { size: 2.1, y: 0.3, drift: [0, -0.4], wipe: "up", trail: true, ms: 440 },
  swirl: { size: 2, spin: 280, grow: [0.6, 1.05], wipe: "turn", ms: 620 },
  flame: { size: 2, spin: 130, grow: [0.5, 1.05], ms: 620, fade: 0.4 },
  blaze: { size: 2.2, y: -0.2, wipe: "up", reveal: 0.25, ms: 620, fade: 0.4 },
  thorns: { size: 1.9, wipe: "up", reveal: 0.25, ms: 680, fade: 0.5 },
  lightning: { size: 3, y: -0.9, wipe: "down", reveal: 0.15, ms: 440 },
  beam: { size: 3.2, y: -0.8, stretch: 0.7, wipe: "down", reveal: 0.2, ms: 560 },
  volt: { size: 2, grow: [0.55, 1.1], ms: 440 },
  burst: { size: 1.7, grow: [0.35, 1], ms: 420 },
  ring: { size: 2.1, grow: [0.4, 1.2], ms: 480 },
  lines: { size: 2.5, grow: [1.15, 0.95], ms: 460, alpha: 0.75 },
  splash: { size: 1.9, grow: [0.5, 1.1], ms: 520 },
  smoke: { size: 2, spin: 40, grow: [0.6, 1.15], ms: 700, alpha: 0.6 },
  web: { size: 1.9, wipe: "out", reveal: 0.3, spin: 15, ms: 720, fade: 0.55 },
  crack: { size: 1.8, wipe: "out", reveal: 0.2, ms: 680, fade: 0.5 },
  splinter: { size: 1.9, wipe: "up", reveal: 0.2, ms: 620, fade: 0.5 },
  soundwave: { size: 2.1, spin: 50, grow: [0.45, 1.2], ms: 560 },
  staff: { size: 0.75, angle: -12, wipe: "right", trail: true, reveal: 0.45, ms: 680 },
  petals: { size: 1.8, spin: 40, ms: 720 },
  feather: { size: 0.75, n: 5, gap: 35, fan: 300, scatter: [1.3, 0.9], spin: 60, ms: 720 },
  star: { size: 1.8, spin: 40, grow: [0.4, 1.1], ms: 480 },
  star5: { size: 0.65, n: 4, gap: 50, scatter: [1.5, 1], spin: 140, ms: 640 },
  gear: { size: 1.7, spin: 150, ms: 660 },
  seal: { size: 1.9, spin: 60, grow: [0.75, 1.05], wipe: "turn", reveal: 0.35, ms: 760, fade: 0.55 },
  dark_seal: { size: 1.9, spin: -60, grow: [0.75, 1.05], wipe: "turn", reveal: 0.35, ms: 760, fade: 0.55 },
  bloom_seal: { size: 1.9, spin: 60, grow: [0.75, 1.05], wipe: "turn", reveal: 0.35, ms: 760, fade: 0.55 },
  taiji: { size: 1.7, spin: 200, grow: [0.6, 1.05], ms: 720 },
  reticle: { size: 1.9, spin: 90, grow: [1.4, 0.85], ms: 620 },
  wing: { size: 1.5, x: 0.6, wipe: "out", ms: 640 },
  card: { size: 0.95, spin: 360, grow: [0.6, 1.05], ms: 520 },
  scythe: { size: 1.8, angle: -50, spin: 110, ms: 540, fade: 0.6 },
  snowflake: { size: 1.7, spin: 70, ms: 680 },
  dagger: { size: 1.4, y: 0.4, drift: [0, -0.7], ms: 460 },
};
/** 색을 정한 그림 이름: "arc" 또는 ["arc", 색] */
export type Motif = string | [string, Tint];
/** 옮겨지는 카드를 별 대신 따라갈 만한, 작아도 알아보이는 그림 */
const FOLLOWS = new Set(["star5", "petals", "feather", "snowflake", "dagger", "gear", "taiji", "note", "bird", "rabbit", "cat", "rose", "spider", "skull", "blaze", "flame", "scissors", "moon", "crescent_moon", "lantern"]);
const named = (m: Motif): [string, Opt] => (typeof m === "string" ? [m, {}] : [m[0], { c: m[1] }]);
/** 카드의 그림을 떠 있는 카드에 띄우고, 이어서 효과가 하는 일을 보인다 */
export const cast = (motif: Motif, ...rest: Steps): Steps => {
  const [name, tint] = named(motif);
  const trailing = FOLLOWS.has(name) ? { name, ...(UPRIGHT.has(name) ? { spin: 0 } : {}), ...look(tint) } : null;
  const follow = (step: FxStep): FxStep => (trailing && isTrail(step) ? ({ ...step, ...trailing } as FxStep) : step);
  return [me(name, { size: 1.4, grow: [0.5, 1.05], ms: 600, fade: 0.5, ...MOTIF[name], ...tint }), ...rest.map((item) => (Array.isArray(item) ? item.map(follow) : follow(item)))];
};

/** 상대에게 효과 데미지를 준다: 데미지가 들어갈 때 그림이 날아가 닿고, 그 순간 숫자가 나온다 */
export const strike = (motif: Motif, n = 1, o: Opt = {}): FxStep[] => {
  const [name, tint] = named(motif);
  return onHit(fly("self", "rivalHand", name, { size: 1.1, n, gap: 60, scatter: n > 1 ? [0.8, 0.6] : [0, 0], ms: 340, t: 0, ease: "in", ...tint, ...o }));
};
/** 이 효과의 데미지가 상대에게 들어갈 때마다 낸다. 0 = 숫자가 나오는 순간(날아가는 그림은 t: 0으로 적는다). 연타면 한 대에 하나씩 쏜다 */
export const onHit = (...steps: Steps): FxStep[] => steps.flat().map((step) => ({ ...step, dealt: "rival" as const }));
/** 이 효과로 자신이 데미지를 받거나 체력을 지불할 때 */
export const onHurt = (...steps: Steps): FxStep[] => steps.flat().map((step) => ({ ...step, dealt: "self" as const }));
/** 자신이 FP를 잃는다 / 상대가 FP를 잃는다: 빛이 떨어져 꺼진다 */
const spill = (at: FxAnchor, n: number, o: Opt) => [
  spot(at, "ring", { size: 1.9, grow: [1.3, 0.3], ms: 460, t: 240, fade: 0.7, ...o }),
  spot(at, "chevron", { size: 1.5, angle: 180, y: -0.3, drift: [0, 0.6], ms: 760, t: 380, fade: 0.5, ...o }),
  spot(at, "shards", { size: 1.4, n: Math.min(n, 3), gap: 90, scatter: [0.6, 0.3], grow: [0.4, 1.2], ms: 480, t: 620, ...o }),
];
const DULL: [number, number, number] = [150, 160, 190];
const LOSS: [number, number, number] = [255, 90, 90];
export const loseFp = (n = 3, o: Opt = {}) => spill("portrait", n, { c: LOSS, ...o });
export const drainFp = (n = 3, o: Opt = {}) => spill("rivalPortrait", n, o);
/** 나중에(리커버리·다음 턴) FP를 얻는다: 모래시계가 뒤집힌 뒤 기운이 간다 */
export const laterFp = (n = 1, o: Opt = {}, name = "star") => [
  me("hourglass", { size: 1.3, spin: 180, ms: 700, t: 220, fade: 0.65, ...o }),
  fly("self", "portrait", name, { size: mote(n), n: Math.min(n, 6), gap: 60, scatter: [0.5, 0.4], ms: 340, t: 940, ...o }),
  spot("portrait", "ring", { size: 1.4, grow: [0.3, 1.2], ms: 380, t: 960, ...o }),
];

/** 이 기술의 판정이 콤보로 바뀐다 */
export const combo = (at: FxAnchor = "battle", o: Opt = {}) => [
  spot(at, "swap", { size: 1.7, spin: 260, ms: 460, t: 220, fade: 0.6, ...o }),
  spot(at, "combo", { size: 1.7, x: -0.05, drift: [0.3, 0], wipe: "right", reveal: 0.35, ms: 780, t: 460, fade: 0.65, ...o }),
];
/** 이 기술의 판정(히트·가드·카운터·위치)이 바뀐다 */
export const verdict = (at: FxAnchor = "battle", o: Opt = {}) => [
  spot(at, "swap", { size: 1.7, spin: 300, grow: [0.7, 1.05], ms: 740, t: 280, fade: 0.6, ...o }),
  spot(at, "star", { size: 1.5, grow: [0.4, 1.1], ms: 380, t: 700, ...o }),
];
/** 상대 기술의 히트 판정을 낮춘다 */
export const soften = (o: Opt = {}) => verdict("rivalBattle", { c: [130, 150, 255], ...o });
/** 속도와 관계없이 이을 수 있다: 바늘이 끝까지 돌고 이어진다 */
export const link = (o: Opt = {}) => [
  me("dial", { size: 1.4, y: -0.1, spin: 30, ms: 560, fade: 0.6, ...o }),
  spot("battle", "combo", { size: 1.8, x: -0.1, drift: [0.4, 0], wipe: "right", reveal: 0.3, ms: 760, t: 420, fade: 0.65, ...o }),
];
/** 다른 속도로 쓴다(캐치·콤보 때 N속도) */
export const paced = (o: Opt = {}) => [
  me("dial", { size: 1.6, ms: 760, t: 120, grow: [0.6, 1.05], fade: 0.65, ...o }),
  me("fast", { size: 1.2, x: -0.35, y: 0.55, drift: [0.7, 0], wipe: "right", reveal: 0.35, ms: 600, t: 380, ...o }),
];
/** 빨라진다 / 상대가 느려진다 */
export const faster = (o: Opt = {}) => [
  spot("battle", "fast", { size: 1.6, x: -0.2, drift: [0.6, 0], wipe: "right", reveal: 0.35, ms: 640, t: 260, ...o }),
  spot("battle", "lines", { size: 2.2, ms: 420, t: 320, alpha: 0.5, ...o }),
];
export const slower = (o: Opt = {}) => spot("rivalBattle", "fast", { size: 1.7, angle: 180, x: 0.5, drift: [-0.6, 0], wipe: "right", reveal: 0.35, ms: 820, t: 300, c: [130, 150, 255], ...o });
/** 속도를 고정한다: 속도계에 자물쇠가 걸린다 */
export const fixSpeed = (both = false, o: Opt = {}) =>
  (both ? (["battle", "rivalBattle"] as FxAnchor[]) : (["battle"] as FxAnchor[])).flatMap((at) => [
    spot(at, "dial", { size: 1.7, grow: [0.7, 1], ms: 840, t: 200, fade: 0.65, ...o }),
    spot(at, "lock", { size: 0.8, y: 0.1, grow: [1.8, 1], ms: 560, t: 520, fade: 0.6, ...o }),
  ]);
/** 데미지 보정을 받지 않는다: 이어지는 콤보가 끝까지 밝다 */
export const steady = (o: Opt = {}) => [
  spot("battle", "combo", { size: 1.8, x: 0.05, drift: [0.15, 0], wipe: "right", reveal: 0.3, ms: 820, t: 260, fade: 0.7, ...o }),
  spot("battle", "star", { size: 1.9, grow: [0.4, 1.1], spin: 60, ms: 460, t: 560, ...o }),
];
/** N콤보 뒤에 쓴다: 별이 N개 켜진다 */
export const after = (n = 3, o: Opt = {}) => [
  ...Array.from({ length: n }, (_, i) => me("star5", { size: 0.55, x: (i - (n - 1) / 2) * 0.42, y: 0.4, grow: [0.3, 1], ms: 820 - i * 60, t: i * 80, fade: 0.65, ...o })),
  me("combo", { size: 1.4, y: -0.1, drift: [0.2, 0], wipe: "right", ms: 620, t: n * 80, fade: 0.6, ...o }),
];
/** 콤보 타임을 끝낸다 */
export const finish = (o: Opt = {}) => [
  spot("rivalHand", "combo", { size: 1.9, ms: 620, t: 240, fade: 0.6, alpha: 0.7, c: DULL }),
  spot("rivalHand", "cut", { size: 1, angle: -30, wipe: "right", trail: true, reveal: 0.4, ms: 420, t: 620, ...o }),
];
/** 특수 판정이 생긴다: 회피 바람, 상쇄 교차, 방어막 */
export const gains = (kind: "dodge" | "clash" | "guard", o: Opt = {}): FxStep[] =>
  kind === "guard"
    ? [spot("battle", "shield", { size: 1.9, grow: [0.75, 1.05], ms: 760, t: 260, fade: 0.55, ...o })]
    : kind === "dodge"
      ? [
          spot("battle", "ring", { size: 1.9, grow: [0.5, 1.2], ms: 460, t: 240, ...o }),
          spot("battle", "fast", { size: 1.5, x: -0.1, drift: [0.7, 0], wipe: "right", trail: true, reveal: 0.4, ms: 560, t: 300, ...o }),
          spot("battle", "sweep", { size: 1.8, angle: 90, x: 0.2, drift: [0.6, 0], wipe: "right", trail: true, ms: 520, t: 460, ...o }),
        ]
      : [
          spot("battle", "cut", { size: 0.95, angle: 45, wipe: "right", trail: true, reveal: 0.4, ms: 480, t: 280, ...o }),
          spot("battle", "cut", { size: 0.95, angle: -45, flip: true, wipe: "right", trail: true, reveal: 0.4, ms: 480, t: 380, ...o }),
          spot("battle", "ring", { size: 1.9, grow: [0.4, 1.2], ms: 420, t: 520, ...o }),
        ];
/** 상대 기술의 특수 판정이 사라진다 */
export const strip = (o: Opt = {}) => [
  spot("rivalBattle", "ring", { size: 2.1, grow: [1.3, 0.3], ms: 460, t: 240, fade: 0.8, ...o }),
  spot("rivalBattle", "shards", { size: 1.9, grow: [0.4, 1.3], ms: 540, t: 600, ...o }),
];
/** 상대가 막을 수 없다: 방패가 깨진다 / 피할 수 없다: 발이 묶인다 */
export const unblockable = (o: Opt = {}) => [
  spot("rivalBattle", "shield", { size: 1.8, ms: 420, t: 240, fade: 0.75, c: [170, 190, 255] }),
  spot("rivalBattle", "crack", { size: 1.7, wipe: "out", reveal: 0.2, ms: 520, t: 440, ...o }),
  spot("rivalBattle", "shards", { size: 2, grow: [0.4, 1.3], ms: 540, t: 640, c: [170, 190, 255] }),
];
export const undodgeable = (o: Opt = {}) => [...bind("rivalBattle", o), spot("rivalBattle", "reticle", { size: 1.9, grow: [1.4, 0.9], spin: 60, ms: 720, t: 220, fade: 0.6, ...(o.c != null ? { c: o.c } : {}) })];

/** 어떤 자리의 카드가 부서진다 */
export const shatter = (at: FxAnchor, _n = 1, o: Opt = {}) => breakage({ from: at, to: at.startsWith("rival") ? "rivalBreak" : "break" }, look(o));
/** 손패를 버린다: 카드가 손에서 리스트로 떨어진다 / 상대가 버린다 */
export const discard = (n = 1, o: Opt = {}) => cardsTo("hand", "list", n, o);
export const discardRival = (n = 1, o: Opt = {}) => cardsTo("rivalHand", "rivalList", n, o);
/** 상대 배틀 존 기술을 리스트로 보낸다 */
export const banish = (from: FxAnchor = "rivalBattle", o: Opt = {}) => journey({ from, to: "rivalList" }, look(o), "swirl");
/** 리스트·브레이크 존·사이드 덱에서 카드를 가져온다: 그 자리가 빛나고 카드가 온다 */
export const fetch = (from: FxAnchor, to: FxAnchor = "hand", _n = 1, o: Opt = {}) => [
  // 배틀 존으로 가는 것은 "여기서 쓸 수 있다"는 효과다. 발동할 때 그 자리를 밝히고, 실제로 쓸 때 카드를 따라간다
  ...(to === "battle" ? [spot(from, "star", { size: 1.6, grow: [0.4, 1.1], ms: 620, t: 300, ...look(o) }), spot(from, "ring", { size: 1.7, grow: [0.5, 1.2], ms: 560, t: 340, ...look(o) })] : []),
  ...journey({ from, to }, look(o), "glow"),
];
/** 이 기술이 다른 자리로 간다 */
export const leave = (to: FxAnchor, o: Opt = {}) => journey({ from: "self", to }, look(o));
/** 이 기술의 데미지가 크게 오른다 */
export const surge = (at: FxAnchor = "battle", o: Opt = {}) => [
  spot(at, "lines", { size: 2.5, ms: 480, t: 300, alpha: 0.6, ...o }),
  up(at, { size: 1.9, ...o }),
];
/** 카운터·토큰을 얻는다: 그림이 어떤 자리에 놓인다 */
export const earn = (motif: Motif, n = 1, at: FxAnchor = "lumen", o: Opt = {}) => {
  const [name, tint] = named(motif);
  return [
    fly("self", at, name, { size: 0.8, n, gap: 80, scatter: n > 1 ? [0.8, 0.3] : [0, 0], ms: 380, t: 620, ...tint, ...o }),
    spot(at, "ring", { size: 1.5, grow: [0.4, 1.2], ms: 420, t: 640, ...tint }),
  ];
};
/**
 * 이 효과로 카운터가 실제로 줄어들 때, 사라지는 자리에서 그림이 하나씩 to로 날아간다(불씨가 카드로 모인다).
 * key는 passive_state 키. 사라지기만 하는 효과는 아무것도 적지 않아도 된다(묶음의 counters가 그 자리에 그린다)
 */
export const drain = (key: string, name: string, to: FxAnchor, o: Opt = {}): FxStep[] => [{ ...fly("fromZone", to, name, { size: 0.7, ms: 400, t: 520, ...o }), spent: key }];
/** (묶음의 counters) 카운터 하나가 사라지는 모습 */
export const vanish = (name: string, { c, ...o }: Opt = {}): FxStep[] => gone(name, { ...o, ...look({ c }) });
/** 상태가 된다: 그림이 카드를 둘러싸고 자신의 자리에 내려앉는다 */
export const become = (motif: Motif, o: Opt = {}) => {
  const [name, tint] = named(motif);
  return [
    spot("battle", name, { size: 1.8, grow: [0.6, 1.05], ms: 820, t: 320, fade: 0.6, ...tint, ...o }),
    spot("battle", "ring", { size: 2.3, grow: [1.3, 0.8], ms: 620, t: 400, fade: 0.6, ...tint }),
  ];
};
/** 자신의 겟 페이즈를 건너뛴다(리스트에서 가져올 수 없다) / 상대의 겟 페이즈 */
export const noGet = (rival = false, t = 300) => locked(rival ? "rivalList" : "list", { t });
