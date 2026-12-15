import { definePack } from "../types";

/** 키스: 예고장 카드 조각 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "키스",
  theme: { hue: 310 },
  presets: {
    /** 디트로이트 래빗: 빈 카드 조각이 흩어진다 */
    cardBurst: [
      { shape: "card", count: 14, speed: [30, 80], life: [0.7, 1.2], size: [1.2, 1.8], colors: [[WHITE, [230, 220, 240]], [[255, 120, 140], [200, 40, 70]]], g: 30, drag: 2.2, spin: 5, alpha: 0.95 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [4, 4], sizeEnd: [11, 12], colors: [[WHITE, [255, 140, 170]]], alpha: 0.85 },
      { shape: "spark", count: 12, speed: [50, 110], life: [0.2, 0.4], size: [0.25, 0.4], colors: [[WHITE, [255, 170, 190]]], drag: 3, trail: 0.04 },
    ],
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
  cards: {
    "ST4-003": {
      name: "디트로이트 래빗",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "cardBurst" }] },
    },
    "PMP-AT-022": {
      name: "일루전 페스티벌",
      // 카드가 위에서 우수수 쏟아진다
      judged: {
        when: "landed",
        steps: [{ do: "missile", from: "sky", to: "target", count: 6, gap: 70, scatter: [1.4, 0.7], skew: [-0.2, 0.2], ms: 380, arc: 0.04, lift: 0, hue: 330, scale: 0.7, lastScale: 1.2, head: 0.5, trail: "notice", impact: "cardBurst" }],
      },
    },
    "ST4-005": {
      name: "시프 기믹",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "noticeBurst", scale: 0.7 }] },
    },
  },
  states: {
    advance_notice: {
      name: "예고",
      onset: [{ do: "burst", at: "self", preset: "noticeBurst" }],
      aura: [{ preset: "notice", rate: 2, where: "field", band: [0, 0.45] }],
    },
  },
});
