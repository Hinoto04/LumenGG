/**
 * 체력 변화 연출과 효과음 규칙. 웹(번들 CalculatorFeedbackModel)과 앱이 함께 쓴다.
 * 연달아 맞으면 처음 체력을 기준으로 합쳐, 한 번에 얼마나 줄었는지 보이게 한다.
 */
export const HP_HOLD_MS = 650; // 잃은 체력을 바에 남겨 두는 시간
export const HP_DRAIN_MS = 500; // 남겨 둔 구간이 줄어드는 시간
export const HP_BADGE_MS = 1400; // 큰 숫자를 보여 주는 시간
export type CalculatorSound = "tap" | "hit1" | "hit2" | "hit3" | "heal" | "shield" | "down";
export type HpChange = {
  /** 연출이 시작된 체력(직전 체력)과 지금 체력. */
  from: number;
  to: number;
  amount: number;
  at: number;
  /** 최대 체력에 대한 변화량(0~1)과 단계(0 작음 · 1 보통 · 2 큼). */
  ratio: number;
  tier: 0 | 1 | 2;
  sound: CalculatorSound;
};
export function hpChange(previous: HpChange | null, before: number, after: number, initialHp: number, now: number): HpChange | null {
  if (before === after) return null;
  const step = after - before;
  const chained = !!previous && previous.to === before && now - previous.at < HP_HOLD_MS + HP_DRAIN_MS && Math.sign(previous.amount) === Math.sign(step);
  const from = chained ? previous.from : before;
  const amount = after - from;
  const size = (value: number) => Math.min(1, Math.abs(value) / Math.max(1, initialHp || 5000));
  const tierOf = (ratio: number): 0 | 1 | 2 => (ratio >= 0.14 ? 2 : ratio >= 0.06 ? 1 : 0);
  const sound: CalculatorSound =
    step > 0 ? "heal" : after <= 0 && before > 0 ? "down" : (["hit1", "hit2", "hit3"] as const)[tierOf(size(step))];
  return { from, to: after, amount, at: now, ratio: size(amount), tier: tierOf(size(amount)), sound };
}
/** 큰 숫자의 배율: 100은 1배 남짓, 최대 체력의 30%가 넘으면 2배. */
export function badgeScale(ratio: number): number {
  return Math.round((1 + Math.min(1, ratio / 0.3)) * 100) / 100;
}
/** 숫자가 직전 체력에서 지금 체력까지 굴러가는 값. progress 0~1. */
export function rolledHp(from: number, to: number, progress: number): number {
  if (progress >= 1) return to;
  const eased = 1 - (1 - Math.max(0, progress)) ** 3;
  return Math.round((from + (to - from) * eased) / 10) * 10;
}
/** 잃은 구간의 비율(바 전체 길이 기준). */
export function ghostRatio(change: HpChange | null, total: number): number {
  if (!change || change.amount >= 0 || total <= 0) return 0;
  return Math.max(0, Math.min(1, (Math.max(0, change.from) - Math.max(0, change.to)) / total));
}
