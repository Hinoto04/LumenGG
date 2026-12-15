import { definePack } from "../types";

/** 리타: 금빛 별 */
const WHITE: [number, number, number] = [255, 255, 255];
const GOLD: [number, number, number] = [255, 215, 110];
const PALE: [number, number, number] = [190, 215, 255];

export default definePack({
  character: "리타",
  theme: { hue: 46 },
  presets: {
    /** 별똥별 꼬리: 금빛 별가루 */
    stardust: [
      { shape: "glow", count: 1, speed: [2, 8], life: [0.25, 0.45], size: [1.2, 1.8], sizeEnd: [0.2, 0.4], colors: [[WHITE, GOLD]], drag: 3 },
      { shape: "star", count: 1, speed: [4, 14], life: [0.4, 0.8], size: [0.5, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, GOLD], [WHITE, [200, 220, 255]]], g: 10, drag: 2, spin: 3 },
    ],
    /** 별똥별이 떨어진 자리 */
    starHit: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [6, 7], sizeEnd: [16, 18], colors: [[WHITE, GOLD]], alpha: 0.95 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.35, 0.4], size: [2, 2], sizeEnd: [16, 18], colors: [[WHITE, GOLD]], alpha: 0.8 },
      { shape: "star", count: 12, speed: [30, 80], life: [0.4, 0.8], size: [0.8, 1.5], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD], [WHITE, PALE]], drag: 2.6, spin: 4 },
      { shape: "spark", count: 16, speed: [50, 120], life: [0.2, 0.4], size: [0.25, 0.45], colors: [[WHITE, GOLD]], g: 50, drag: 3, trail: 0.04 },
    ],
    /** 별빛 반짝임 */
    starlight: [
      { shape: "star", count: 16, speed: [16, 50], life: [0.6, 1.1], size: [1, 2], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD], [WHITE, PALE]], drag: 2.4, spin: 3, jitter: 2 },
      { shape: "glow", count: 12, speed: [6, 24], life: [0.6, 1.1], size: [0.5, 1], sizeEnd: [0.1, 0.2], colors: [[[255, 250, 220], GOLD]], g: -12, drag: 2, wobble: 0.6, jitter: 3 },
    ],
    /** 가디언: 금빛 방패 고리 */
    legionGuardian: [
      { shape: "ring", count: 2, speed: [0, 0], life: [0.5, 0.6], size: [3, 4], sizeEnd: [18, 22], colors: [[WHITE, GOLD]], alpha: 0.85, stagger: 0.15 },
      { shape: "glow", count: 18, speed: [14, 40], life: [0.6, 1], size: [0.5, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, GOLD]], drag: 2, implode: true },
      { shape: "star", count: 8, speed: [20, 50], life: [0.5, 0.8], size: [1, 1.6], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD]], drag: 2.4, spin: 3 },
    ],
    /** 어쌔신: 붉은 낫날 자국과 검은 연기 */
    legionAssassin: [
      { shape: "spark", count: 16, speed: [90, 170], life: [0.15, 0.3], size: [0.35, 0.55], colors: [[WHITE, [255, 60, 80]]], drag: 4, trail: 0.12, angle: 35, spread: 10 },
      { shape: "spark", count: 16, speed: [90, 170], life: [0.15, 0.3], size: [0.35, 0.55], colors: [[WHITE, [255, 60, 80]]], drag: 4, trail: 0.12, angle: 145, spread: 10 },
      { shape: "smoke", count: 8, speed: [8, 20], life: [0.8, 1.2], size: [2.4, 3], sizeEnd: [5, 6], colors: [[[60, 20, 30], [15, 5, 10]]], drag: 1.6, alpha: 0.5 },
    ],
    /** 팔라딘: 위로 솟는 성스러운 빛과 깃털 */
    legionPaladin: [
      { shape: "glow", count: 22, speed: [30, 70], life: [0.5, 0.9], size: [0.6, 1.1], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 240, 180]]], drag: 1.6, angle: -90, spread: 20, jitter: 3 },
      { shape: "feather", count: 8, speed: [12, 30], life: [1.2, 1.8], size: [1, 1.5], colors: [[WHITE, [255, 236, 190]]], g: 10, drag: 2, spin: 2, wobble: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [18, 20], colors: [[WHITE, [255, 236, 170]]], alpha: 0.8 },
    ],
  },
  cards: {
    "LMI-AT-004": {
      name: "블레이드 오브 상투스",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "starlight", y: 0.5, reach: 1.3, tilt: -0.3, density: 1.4, sweep: 200 }] },
    },
    "LMI-AT-009": {
      name: "강철의 신앙",
      judged: { when: "landed", steps: [{ do: "burst", at: "self", preset: "legionGuardian", scale: 0.9 }] },
    },
    "LMI-AT-007": {
      name: "흔들리지 않는 충성",
      judged: { when: "landed", steps: [{ do: "burst", at: "self", preset: "legionPaladin", scale: 0.8 }] },
    },
    "CB01-AT-028": {
      name: "별의 심판",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "missile", from: "sky", to: "target", count: 7, gap: 85, scatter: [1.6, 0.9], skew: [0.18, 0.3], ms: 420, arc: 0.04, lift: 0, hue: 46, scale: [0.8, 1.1], lastScale: 1.5, head: 0.8, trail: "stardust", impact: "starHit" },
        ],
      },
    },
    "CB02-AT-035": {
      name: "슈팅스타",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [{ do: "missile", from: "sky", to: "target", skew: -0.3, ms: 420, arc: -0.05, lift: 0, hue: 46, scale: 1.2, head: 0.8, trail: "stardust", impact: "starHit" }],
      },
    },
    "LMI-AT-006": {
      name: "스타라이트",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "burst", at: "target", preset: "starHit", scale: 0.8 },
          { do: "burst", at: "target", preset: "starlight" },
        ],
      },
    },
  },
  states: {
    guardian: { name: "가디언 축복", onset: [{ do: "burst", at: "self", preset: "legionGuardian" }] },
    assassin: { name: "어쌔신 축복", onset: [{ do: "burst", at: "self", preset: "legionAssassin" }] },
    paladin: { name: "팔라딘 축복", onset: [{ do: "burst", at: "self", preset: "legionPaladin" }] },
  },
});
