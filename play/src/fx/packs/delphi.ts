import { definePack } from "../types";

/** 델피: 바닥을 스치는 주황 먼지 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "델피",
  theme: { hue: 28 },
  presets: {
    /** 델드밀: 발차기에 바닥 먼지가 둥글게 튄다 */
    kickDust: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.35, 0.4], size: [2, 2], sizeEnd: [18, 20], colors: [[[255, 230, 190], [230, 120, 40]]], alpha: 0.75 },
      { shape: "smoke", count: 10, speed: [20, 50], life: [0.6, 1], size: [1.6, 2.4], sizeEnd: [4, 5.5], colors: [[[230, 180, 130], [140, 90, 50]]], drag: 2.4, alpha: 0.5 },
      { shape: "spark", count: 16, speed: [50, 110], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 170, 80]]], g: 60, drag: 3, trail: 0.04 },
    ],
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
  cards: {
    "ST3-004": {
      name: "록 암바",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact", scale: 1.2 }, { do: "burst", at: "target", preset: "stanceBurst", dy: 0.3, t: 60 }] },
    },
    "ST3-007": {
      name: "델드밀",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "kickDust" }] },
    },
  },
  states: {
    down_stance: {
      name: "다운 스탠스",
      onset: [{ do: "burst", at: "self", preset: "stanceBurst", dy: 0.45 }],
      aura: [{ preset: "dust", rate: 7, where: "field", band: [0.86, 0.98] }],
    },
  },
});
