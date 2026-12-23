import type { ArtStep, FxAnchor, FxStep, MoveTag } from "./types";

/**
 * 효과가 카드를 실제로 옮길 때(anim/charFx.ts의 charEffectMoved)의 연출 조각.
 * 0 = 카드가 떠나는 때, LANDING = 도착 영역에 닿는 때. 날아가는 카드는 진짜 카드(anim/moves.ts)가 맡고,
 * 여기서는 떠난 자리·지나간 자취·도착한 자리만 그린다.
 */
export const LANDING = 460;

type Look = Partial<Omit<ArtStep, "do" | "name">>;
const at = (anchor: FxAnchor, name: string, look: Look): ArtStep => ({ do: "art", name, at: anchor, aim: false, ...look });

/** 카드를 따라가는 자취. 카드의 그림(motif)이 있으면 별 대신 그 그림이 따라간다(effectKit.ts의 cast) */
const trail = (look: Look): ArtStep => at("fromZone", "star", { to: "toZone", size: 0.42, n: 6, gap: 38, scatter: [0.35, 0.35], spin: 160, ms: 380, t: LANDING, ease: "linear", fade: 0.5, ...look });
export const isTrail = (step: FxStep): step is ArtStep => step.do === "art" && !!step.move && step.at === "fromZone" && step.to === "toZone";

export const tagged = (move: MoveTag, steps: FxStep[]): FxStep[] => steps.map((step) => ({ ...step, move }));

/** 떠나는 모습: glow 빛난다(가져온다) / swirl 빨려 나간다(쫓아낸다) / ring 풀려난다(되돌아간다) */
const DEPART: Record<"glow" | "swirl" | "ring", (look: Look) => ArtStep> = {
  glow: (look) => at("fromZone", "star", { size: 1.6, grow: [0.4, 1.1], ms: 420, ...look }),
  swirl: (look) => at("fromZone", "swirl", { size: 2, spin: 300, wipe: "turn", ms: 460, ...look }),
  ring: (look) => at("fromZone", "ring", { size: 1.8, grow: [1.2, 0.4], ms: 360, ...look }),
};

/** 카드가 옮겨진다 */
export const journey = (move: MoveTag, look: Look = {}, depart: keyof typeof DEPART = "ring"): FxStep[] =>
  tagged(move, [DEPART[depart](look), trail(look), at("toZone", "ring", { size: 1.6, grow: [0.4, 1.2], ms: 420, t: LANDING, ...look })]);

/** 카드가 부서진다. 카드 조각은 재생기가 진짜 카드로 그리므로(anim/shatter.ts) 금과 빛만 더한다 */
export const breakage = (move: MoveTag, look: Look = {}): FxStep[] =>
  tagged(move, [
    at("fromZone", "crack", { size: 1.35, wipe: "out", reveal: 0.2, ms: 380, fade: 0.4, alpha: 0.85, ...look }),
    at("fromZone", "ring", { size: 1.7, grow: [0.4, 1.25], ms: 400, t: 40, alpha: 0.8, ...look }),
    at("fromZone", "shards", { size: 1.6, grow: [0.45, 1.4], spin: 30, ms: 520, t: 40, fade: 0.3, alpha: 0.75, ...look }),
  ]);

/** 카운터 하나가 사라진다. 자리(fromZone)는 배경이나 개수 표시의 그 하나다(anim/counterSpots.ts) */
export const vanish = (name = "star", look: Look = {}): FxStep[] => [
  at("fromZone", name, { size: 1.4, grow: [1.1, 0.35], drift: [0, -0.6], ms: 460, fade: 0.55, ...look }),
  at("fromZone", "ring", { size: 1.5, grow: [0.4, 1.3], ms: 380, alpha: 0.8, ...(look.color ? { color: look.color } : {}) }),
];
