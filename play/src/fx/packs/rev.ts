import { definePack } from "../types";

/** 레브: 검은 깃털과 보랏빛 그림자 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "레브",
  theme: { hue: 270 },
  presets: {
    /** 크레센트: 초승달 모양으로 베고 지나가는 보랏빛 불티 */
    crescent: [
      { shape: "spark", count: 2, speed: [30, 90], life: [0.25, 0.5], size: [0.3, 0.5], colors: [[WHITE, [200, 150, 255]]], drag: 3.2, trail: 0.05, spread: 60 },
      { shape: "glow", count: 1, speed: [2, 8], life: [0.35, 0.6], size: [0.7, 1.2], sizeEnd: [0.1, 0.2], colors: [[[240, 220, 255], [120, 60, 200]]], drag: 2 },
      { shape: "feather", count: 1, speed: [8, 20], life: [0.8, 1.2], size: [0.7, 1.1], colors: [[[120, 98, 165], [40, 30, 64]]], g: 14, drag: 2, spin: 3, alpha: 0.85 },
    ],
    /** 언 쥬어: 단검이 남기는 짧은 보랏빛 꼬리 */
    daggerTrail: [
      { shape: "glow", count: 1, speed: [1, 4], life: [0.14, 0.24], size: [0.6, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, [170, 110, 255]]], drag: 4 },
    ],
    /** 암야(레브): 검은 깃털이 내려앉고 보랏빛 그림자가 피어오른다(계속 뿜는다) */
    night: [
      { shape: "feather", count: 1, speed: [4, 10], life: [2.2, 3.4], size: [0.9, 1.5], colors: [[[110, 90, 150], [45, 34, 70]]], g: 6, drag: 1.4, spin: 1.2, wobble: 1.2, alpha: 0.9, jitter: 1 },
      { shape: "smoke", count: 1, speed: [2, 6], life: [1.6, 2.4], size: [3, 4], sizeEnd: [7, 9], colors: [[[60, 30, 90], [15, 8, 25]]], g: -5, drag: 1, wobble: 1, alpha: 0.35 },
    ],
    /** 암야가 켜짐: 검은 깃털이 확 흩어지고 보랏빛 고리 */
    nightBurst: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [24, 28], colors: [[[200, 160, 255], [90, 40, 160]]], alpha: 0.7 },
      { shape: "feather", count: 26, speed: [20, 60], life: [1, 1.8], size: [1, 1.8], colors: [[[120, 98, 165], [40, 30, 64]]], g: 24, drag: 2, spin: 4, wobble: 0.8, alpha: 0.95 },
      { shape: "smoke", count: 10, speed: [8, 22], life: [1, 1.6], size: [3, 4], sizeEnd: [8, 10], colors: [[[70, 35, 110], [15, 8, 25]]], drag: 1.6, alpha: 0.5 },
    ],
  },
  cards: {
    "AWL-AT-005": {
      name: "크레센트",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "crescent", y: 0.5, reach: 1.4, tilt: -0.35, density: 2, sweep: 200 }] },
    },
    "PMP-AT-032": {
      name: "벤전스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "nightBurst", scale: 0.9 }] },
    },
    "PMP-AT-033": {
      name: "언 쥬어",
      // 단검 두 자루
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", count: 2, gap: 90, ms: 260, arc: 0.03, lift: 0.02, hue: 270, head: 0.5, trail: "daggerTrail", impact: "slash" }] },
    },
  },
  states: {
    dark_night: {
      name: "암야",
      onset: [{ do: "burst", at: "self", preset: "nightBurst" }],
      aura: [{ preset: "night", rate: 2.4, where: "field", band: [0, 0.6] }],
    },
  },
});
