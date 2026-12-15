import { definePack } from "../types";

/** 니아: 넘치는 청록·분홍 에너지 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "니아",
  theme: { hue: 185 },
  presets: {
    /** 오버 리밋(니아): 넘치는 힘이 청록·분홍 조각과 불티로 터져 나온다(계속 뿜는다) */
    overload: [
      { shape: "spark", count: 1, speed: [40, 90], life: [0.2, 0.4], size: [0.2, 0.35], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], drag: 3, trail: 0.06 },
      { shape: "shard", count: 1, speed: [16, 40], life: [0.4, 0.7], size: [0.4, 0.7], colors: [[[200, 255, 255], [60, 200, 255]]], drag: 2, spin: 8, alpha: 0.8 },
    ],
    overloadBurst: [
      { shape: "ring", count: 3, speed: [0, 0], life: [0.4, 0.55], size: [2, 3], sizeEnd: [20, 26], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], alpha: 0.8, stagger: 0.18 },
      { shape: "spark", count: 36, speed: [60, 150], life: [0.25, 0.5], size: [0.25, 0.45], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], drag: 3, trail: 0.06 },
      { shape: "shard", count: 14, speed: [30, 80], life: [0.5, 0.9], size: [0.6, 1.1], colors: [[[220, 255, 255], [60, 200, 255]]], drag: 2, spin: 10 },
    ],
  },
  cards: {
    "ST1-008": {
      name: "레피! 파이어!",
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", count: 3, gap: 80, ms: 300, arc: 0.08, lift: 0.03, hue: 185, scale: 0.8, head: 0.6, trail: "overload", impact: "overloadBurst" }] },
    },
    "ST1-003": {
      name: "라이! 바운스!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "overloadBurst", scale: 0.6 }] },
    },
  },
  states: {
    over_limit: {
      name: "오버 리밋",
      onset: [{ do: "burst", at: "self", preset: "overloadBurst" }],
      aura: [{ preset: "overload", rate: 34, where: "edge" }],
      arcs: { every: 2300, ms: 240, scale: 0.3, hues: [185, 320] },
    },
  },
});
