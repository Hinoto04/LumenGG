import { definePack } from "../types";

/** 루트: 전기 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "루트",
  theme: { hue: 214 },
  presets: {
    /** 차지(루트): 카드 둘레에 튀는 전기 불티(계속 뿜는다) */
    volt: [
      { shape: "spark", count: 1, speed: [25, 70], life: [0.08, 0.18], size: [0.18, 0.32], colors: [[WHITE, [120, 220, 255]], [WHITE, [255, 240, 140]]], drag: 6, trail: 0.06 },
      { shape: "glow", count: 1, speed: [0, 4], life: [0.12, 0.2], size: [0.6, 1.1], sizeEnd: [0.2, 0.3], colors: [[WHITE, [90, 190, 255]]], alpha: 0.7 },
    ],
  },
  cards: {
    "ST2-005": {
      name: "차징 스매시",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", scale: 1.4, ms: 380, branches: 3 }, { do: "burst", at: "target", preset: "blast", t: 20 }] },
    },
    "CRS-AT-024": {
      name: "루트아스트라",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "volt", y: 0.5, reach: 1.3, tilt: -0.1, density: 3, sweep: 200 }] },
    },
    "CB01-AT-010": {
      name: "하이 볼티지",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "bolt", from: "sky", to: "target", scale: 1.2, ms: 460 }] },
    },
  },
  states: {
    charge: {
      name: "차지",
      onset: [{ do: "bolt", from: "sky", to: "self", rise: 1.6, ms: 460 }],
      aura: [{ preset: "volt", rate: 40, where: "edge" }],
      arcs: { every: 1700, ms: 260, scale: 0.35 },
    },
  },
});
