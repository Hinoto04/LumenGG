import { definePack } from "../types";

/** 린: 불길과 용. 불씨 배경·불티는 아직 backdrops 코드 */
const WHITE: [number, number, number] = [255, 255, 255];
const FIRE_HOT: [number, number, number] = [255, 236, 170];
const FIRE: [number, number, number] = [255, 140, 40];
const FIRE_DEEP: [number, number, number] = [230, 40, 10];

export default definePack({
  character: "린",
  theme: { hue: 14 },
  presets: {
    /** 초염상룡권: 불기둥이 용처럼 솟구친다 */
    dragonFlame: [
      { shape: "fire", count: 40, speed: [60, 150], life: [0.45, 0.85], size: [1.8, 3], sizeEnd: [0.3, 0.6], colors: [[FIRE_HOT, FIRE_DEEP], [FIRE, FIRE_DEEP]], g: -60, drag: 1.6, angle: -90, spread: 18, jitter: 2, wobble: 0.6 },
      { shape: "spark", count: 30, speed: [80, 170], life: [0.4, 0.8], size: [0.3, 0.55], colors: [[WHITE, FIRE_HOT], [FIRE_HOT, FIRE]], g: -20, drag: 1.8, angle: -90, spread: 30, trail: 0.06 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [3, 3], sizeEnd: [22, 26], colors: [[FIRE_HOT, FIRE_DEEP]], alpha: 0.8 },
    ],
    /** 나찰대염격: 바닥을 쓸고 지나가는 불길 */
    blazeSweep: [
      { shape: "fire", count: 2, speed: [10, 30], life: [0.35, 0.6], size: [1.4, 2.2], sizeEnd: [0.3, 0.5], colors: [[FIRE_HOT, FIRE_DEEP]], g: -50, drag: 2, angle: -90, spread: 25, jitter: 1 },
      { shape: "glow", count: 1, speed: [10, 30], life: [0.5, 0.9], size: [0.25, 0.45], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -25, drag: 1.6, wobble: 0.6 },
    ],
  },
  cards: {
    "PMP-AT-044": {
      name: "초염상룡권",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "fire" }, { do: "burst", at: "target", preset: "dragonFlame", scale: 1.2, dy: 0.2 }] },
    },
    "CB04-AT-024": {
      name: "폭염천뢰",
      // 불꽃 번개: 주황 번개가 꽂히고 터진다
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 22, scale: 1.1, ms: 420 }, { do: "burst", at: "target", preset: "blast", scale: 1.3 }] },
    },
    "CRS-AT-009": {
      name: "나찰대염격",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "blazeSweep", y: 0.85, reach: 1.3, tilt: 0, density: 1.6, sweep: 220 }] },
    },
  },
});
