import { definePack } from "../types";

/** 델피: 바닥을 스치는 주황 먼지 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "델피",
  theme: { hue: 28 },
  presets: {
    /** 다운 스탠스(델피): 바닥을 스치는 주황 먼지(계속 뿜는다, 좌우로) */
    dust: [
      { shape: "smoke", count: 1, speed: [10, 26], life: [0.8, 1.3], size: [1.4, 2], sizeEnd: [3.5, 5], colors: [[[255, 190, 110], [150, 80, 30]]], g: -3, drag: 1.6, angle: 180, spread: 12, alpha: 0.42 },
      { shape: "smoke", count: 1, speed: [10, 26], life: [0.8, 1.3], size: [1.4, 2], sizeEnd: [3.5, 5], colors: [[[255, 190, 110], [150, 80, 30]]], g: -3, drag: 1.6, angle: 0, spread: 12, alpha: 0.42 },
      { shape: "glow", count: 1, speed: [16, 40], life: [0.5, 0.9], size: [0.25, 0.45], sizeEnd: [0.1, 0.15], colors: [[[255, 230, 170], [255, 140, 40]]], g: -10, drag: 2, alpha: 0.9 },
    ],
    /** 다운 스탠스가 켜짐: 낮은 충격파가 양옆으로 바닥을 쓸고 간다 */
    stanceBurst: [
      { shape: "spark", count: 18, speed: [80, 160], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 160, 60]]], drag: 3, trail: 0.1, angle: 0, spread: 8 },
      { shape: "spark", count: 18, speed: [80, 160], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 160, 60]]], drag: 3, trail: 0.1, angle: 180, spread: 8 },
      { shape: "smoke", count: 12, speed: [20, 60], life: [0.7, 1.1], size: [2, 3], sizeEnd: [5, 7], colors: [[[255, 190, 110], [150, 80, 30]]], drag: 2.2, angle: -90, spread: 80, alpha: 0.4 },
    ],
  },
  states: {
    down_stance: {
      name: "다운 스탠스",
      onset: [{ do: "burst", at: "self", preset: "stanceBurst", dy: 0.45 }],
      aura: [{ preset: "dust", rate: 7, where: "field", band: [0.86, 0.98] }],
    },
  },
});
