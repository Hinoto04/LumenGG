import { definePack } from "../types";

/** 이오몽: 눈바람 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "이오몽",
  theme: { hue: 200 },
  presets: {
    /** 설풍비무(이오몽): 눈바람 한 줄기(along으로 뿌린다) */
    gust: [
      { shape: "flake", count: 1, speed: [40, 90], life: [0.5, 0.9], size: [0.5, 1], colors: [[WHITE, ICE]], drag: 1.6, spin: 4, wobble: 0.6, spread: 24, jitter: 3 },
      { shape: "spark", count: 1, speed: [70, 130], life: [0.2, 0.4], size: [0.2, 0.32], colors: [[WHITE, [180, 230, 255]]], drag: 2.4, trail: 0.08, spread: 10, jitter: 3, alpha: 0.85 },
      { shape: "smoke", count: 1, speed: [20, 40], life: [0.5, 0.8], size: [1.6, 2.4], sizeEnd: [4, 5], colors: [[[230, 245, 255], [160, 200, 240]]], drag: 2, jitter: 3, alpha: 0.2 },
    ],
  },
  cards: {
    "CB02-AT-007": {
      name: "설풍비무",
      // 발로 쓸어 차는 기술이라 돌진은 그대로 두고 눈바람만 함께 스친다
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "gust", t: -120, y: 0.72, reach: 1.2, tilt: 0.12, density: 1.6, sweep: 260 }] },
    },
  },
});
