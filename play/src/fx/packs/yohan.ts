import { definePack } from "../types";

/** 요한: 보랏빛 불길한 별똥 */

export default definePack({
  character: "요한",
  theme: { hue: 275 },
  presets: {
    /** 기가스: 거대한 보랏빛 별똥이 끄는 꼬리 */
    omenTrail: [
      { shape: "glow", count: 2, speed: [2, 8], life: [0.25, 0.45], size: [1.2, 2], sizeEnd: [0.3, 0.5], colors: [[[240, 210, 255], [120, 50, 200]]], drag: 3 },
      { shape: "smoke", count: 1, speed: [1, 4], life: [0.5, 0.8], size: [1, 1.5], sizeEnd: [3, 4], colors: [[[90, 40, 140], [20, 10, 40]]], drag: 2, alpha: 0.4 },
    ],
    /** 요한 큰 기술이 꽂힐 때: 보랏빛 충격 */
    omenImpact: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.22, 0.25], size: [6, 6], sizeEnd: [18, 20], colors: [[[250, 230, 255], [140, 60, 220]]], alpha: 0.9 },
      { shape: "ring", count: 2, speed: [0, 0], life: [0.45, 0.6], size: [3, 3], sizeEnd: [24, 30], colors: [[[230, 190, 255], [100, 40, 180]]], alpha: 0.8, stagger: 0.1 },
      { shape: "shard", count: 22, speed: [50, 120], life: [0.4, 0.8], size: [0.5, 0.9], colors: [[[230, 200, 255], [110, 50, 190]]], g: 70, drag: 2.4, spin: 4 },
      { shape: "smoke", count: 8, speed: [10, 30], life: [0.8, 1.3], size: [2.5, 3.5], sizeEnd: [6, 8], colors: [[[80, 35, 130], [20, 10, 40]]], drag: 1.6, alpha: 0.45 },
    ],
    /** 디제스터 원(요한): 보랏빛 불길한 별똥이 비스듬히 떨어진다(계속 뿜는다) */
    omen: [
      { shape: "spark", count: 1, speed: [40, 70], life: [0.5, 0.9], size: [0.18, 0.3], colors: [[[255, 240, 190], [150, 80, 220]]], drag: 0.4, trail: 0.12, angle: 115, spread: 6, alpha: 0.9 },
      { shape: "glow", count: 1, speed: [1, 4], life: [1, 1.6], size: [1.6, 2.4], sizeEnd: [3, 4], colors: [[[150, 80, 220], [60, 20, 100]]], g: -4, drag: 1, alpha: 0.25 },
    ],
    omenBurst: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [24, 26], colors: [[[255, 240, 190], [150, 80, 220]]], alpha: 0.8 },
      { shape: "spark", count: 26, speed: [60, 140], life: [0.3, 0.6], size: [0.25, 0.4], colors: [[[255, 240, 190], [150, 80, 220]]], drag: 2.4, trail: 0.08 },
      { shape: "glow", count: 8, speed: [10, 30], life: [0.8, 1.2], size: [2, 3], sizeEnd: [4, 5], colors: [[[160, 90, 230], [60, 20, 100]]], drag: 2, alpha: 0.4 },
    ],
  },
  cards: {
    "CRS-AT-018": {
      name: "기가스",
      judged: { when: "landed", steps: [{ do: "missile", from: "sky", to: "target", skew: 0.25, ms: 520, arc: 0.03, lift: 0, hue: 275, scale: 1.6, head: 1, trail: "omenTrail", impact: "omenImpact" }] },
    },
    "CRS-AT-016": {
      name: "아르게스",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 275, scale: 1.2, ms: 420 }] },
    },
    "DFR-AT-031": {
      name: "미노타우르스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "omenImpact", scale: 0.9 }] },
    },
  },
  states: {
    disaster_one: {
      name: "디제스터 원",
      onset: [{ do: "burst", at: "self", preset: "omenBurst" }],
      aura: [{ preset: "omen", rate: 3, where: "field", band: [0, 0.35] }],
    },
  },
});
