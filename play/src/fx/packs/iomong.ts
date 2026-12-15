import { definePack } from "../types";

/** 이오몽: 눈바람 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "이오몽",
  theme: { hue: 200 },
  presets: {
    /** 오몽! 갈!!!: 눈바람이 둥글게 터진다 */
    gustBurst: [
      { shape: "ring", count: 2, speed: [0, 0], life: [0.4, 0.55], size: [3, 3], sizeEnd: [22, 28], colors: [[WHITE, [170, 220, 255]]], alpha: 0.75, stagger: 0.1 },
      { shape: "flake", count: 26, speed: [30, 90], life: [0.7, 1.2], size: [0.5, 0.9], colors: [[WHITE, ICE]], g: 10, drag: 2.2, spin: 3, wobble: 0.8 },
      { shape: "smoke", count: 8, speed: [20, 50], life: [0.5, 0.9], size: [2, 3], sizeEnd: [5, 7], colors: [[[235, 245, 255], [160, 190, 230]]], drag: 2.2, alpha: 0.3 },
    ],
    /** 설풍비무(이오몽): 눈바람 한 줄기(along으로 뿌린다) */
    gust: [
      { shape: "flake", count: 1, speed: [40, 90], life: [0.5, 0.9], size: [0.5, 1], colors: [[WHITE, ICE]], drag: 1.6, spin: 4, wobble: 0.6, spread: 24, jitter: 3 },
      { shape: "spark", count: 1, speed: [70, 130], life: [0.2, 0.4], size: [0.2, 0.32], colors: [[WHITE, [180, 230, 255]]], drag: 2.4, trail: 0.08, spread: 10, jitter: 3, alpha: 0.85 },
      { shape: "smoke", count: 1, speed: [20, 40], life: [0.5, 0.8], size: [1.6, 2.4], sizeEnd: [4, 5], colors: [[[230, 245, 255], [160, 200, 240]]], drag: 2, jitter: 3, alpha: 0.2 },
    ],
  },
  cards: {
    "CB02-AT-011": {
      name: "오몽! 갈!!!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "gustBurst", scale: 1.2 }] },
    },
    "CB02-AT-008": {
      name: "오목눈이! 돌진!",
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", ms: 280, arc: 0.03, lift: 0.02, hue: 200, head: 0.7, trail: "gust", impact: "gustBurst" }] },
    },
    "CB01-AT-001": {
      name: "진•오몽!! 킥!!",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "gust", y: 0.6, reach: 1.5, tilt: 0.1, density: 2.4, sweep: 240 }, { do: "burst", at: "target", preset: "gustBurst", scale: 1.5, t: 80 }] },
    },
    "CB02-AT-007": {
      name: "설풍비무",
      // 발로 쓸어 차는 기술이라 돌진은 그대로 두고 눈바람만 함께 스친다
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "gust", t: -120, y: 0.72, reach: 1.2, tilt: 0.12, density: 1.6, sweep: 260 }] },
    },
  },
});
