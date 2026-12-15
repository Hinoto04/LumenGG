import { definePack } from "../types";

/** 요한: 보랏빛 불길한 별똥 */

export default definePack({
  character: "요한",
  theme: { hue: 275 },
  presets: {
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
  states: {
    disaster_one: {
      name: "디제스터 원",
      onset: [{ do: "burst", at: "self", preset: "omenBurst" }],
      aura: [{ preset: "omen", rate: 3, where: "field", band: [0, 0.35] }],
    },
  },
});
