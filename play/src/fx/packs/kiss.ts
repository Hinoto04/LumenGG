import { definePack } from "../types";

/** 키스: 예고장 카드 조각 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "키스",
  theme: { hue: 310 },
  presets: {
    /** 예고(키스): 빈 카드 조각이 꽃잎처럼 팔랑이며 내려앉는다(계속 뿜는다) */
    notice: [
      { shape: "card", count: 1, speed: [4, 10], life: [2, 3], size: [1.2, 1.8], colors: [[[255, 140, 230], [200, 60, 180]], [[235, 240, 255], [170, 180, 210]]], g: 6, drag: 1.4, spin: 1.2, wobble: 1.4 },
      { shape: "glow", count: 1, speed: [2, 6], life: [0.6, 1], size: [0.3, 0.5], sizeEnd: [0.1, 0.15], colors: [[WHITE, [255, 150, 230]]], g: 4, drag: 2, alpha: 0.8 },
    ],
    noticeBurst: [
      { shape: "card", count: 16, speed: [20, 60], life: [1.2, 2], size: [1.4, 2.2], colors: [[[255, 140, 230], [200, 60, 180]], [[235, 240, 255], [170, 180, 210]]], g: 18, drag: 2, spin: 3, wobble: 0.8 },
      { shape: "star", count: 12, speed: [20, 60], life: [0.5, 0.9], size: [0.8, 1.4], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 150, 230]], [WHITE, [210, 220, 255]]], drag: 2.4, spin: 3 },
    ],
  },
  states: {
    advance_notice: {
      name: "예고",
      onset: [{ do: "burst", at: "self", preset: "noticeBurst" }],
      aura: [{ preset: "notice", rate: 2, where: "field", band: [0, 0.45] }],
    },
  },
});
