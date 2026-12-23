import { setArtTimeScale } from "./art";
import { setParticleTimeScale } from "./particles";

/**
 * 역경직(hitstop)·슬로 모션(slowmo): 지금 움직이는 그림 연출(Web Animations)과 파티클을 잠깐 멈추거나 느리게 한다.
 * 도중에 새로 생기는 애니메이션도 같은 배율을 받는다. 예약 시각(setTimeout)으로 시작하는 다음 단계는 늦추지 않는다.
 * 멈춤과 느림은 따로 겹친다(슬로 모션 도중 역경직이 와도 멈춘 뒤 다시 느리게). 같은 종류끼리는 나중 것이 앞 것을 대신한다.
 */

interface Warp {
  scale: number;
  start: number;
  hold: number;
  out: number;
}

const warps: Partial<Record<"stop" | "slow", Warp>> = {};
let base = new Map<Animation, number>();
let frame = 0;

function scaleOf(warp: Warp | undefined, now: number): number {
  if (!warp) return 1;
  const t = now - warp.start;
  if (t < warp.hold) return warp.scale;
  if (t < warp.hold + warp.out) return warp.scale + (1 - warp.scale) * ((t - warp.hold) / Math.max(1, warp.out));
  return 1;
}

function done(warp: Warp | undefined, now: number) {
  return !warp || now - warp.start >= warp.hold + warp.out;
}

function applyAll(scale: number) {
  for (const animation of document.getAnimations()) {
    if (!base.has(animation)) base.set(animation, animation.playbackRate);
    animation.playbackRate = (base.get(animation) ?? 1) * scale;
  }
  setParticleTimeScale(scale);
  setArtTimeScale(scale);
}

function restore() {
  for (const [animation, original] of base) animation.playbackRate = original;
  base = new Map();
  setParticleTimeScale(1);
  setArtTimeScale(1);
}

function loop(now: number) {
  frame = 0;
  if (done(warps.stop, now)) delete warps.stop;
  if (done(warps.slow, now)) delete warps.slow;
  if (!warps.stop && !warps.slow) {
    restore();
    return;
  }
  applyAll(scaleOf(warps.stop, now) * scaleOf(warps.slow, now));
  frame = requestAnimationFrame(loop);
}

/**
 * scale 배율로 hold ms(실제 시간) 동안 두었다가 out ms 동안 1로 돌아온다.
 * scale 0이면 멈춤(역경직), 그 밖에는 느림(슬로 모션).
 */
export function timeWarp(scale: number, hold: number, out = 0) {
  if (typeof document.getAnimations !== "function") return;
  const target = Math.max(0, scale);
  warps[target === 0 ? "stop" : "slow"] = { scale: target, start: performance.now(), hold, out };
  cancelAnimationFrame(frame);
  loop(performance.now());
}

/** 되감기·초기화 때 바로 원래 속도로 */
export function clearTimeWarp() {
  delete warps.stop;
  delete warps.slow;
  cancelAnimationFrame(frame);
  frame = 0;
  restore();
}
