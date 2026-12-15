import { definePack } from "../types";

/** 미녕이: 분홍 반짝임과 달빛 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "미녕이",
  theme: { hue: 330 },
  presets: {
    /** 콩콩러시: 분홍 하트가 통통 튄다 */
    heartPop: [
      { shape: "heart", count: 12, speed: [30, 70], life: [0.6, 1], size: [1, 1.6], sizeEnd: [0.4, 0.6], colors: [[[255, 220, 240], [255, 90, 170]], [[255, 240, 200], [255, 170, 80]]], g: 40, drag: 2, wobble: 0.5 },
      { shape: "star", count: 8, speed: [30, 70], life: [0.4, 0.7], size: [0.7, 1.1], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 180, 220]]], drag: 2.6, spin: 3 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.18], size: [4, 4], sizeEnd: [10, 11], colors: [[WHITE, [255, 130, 200]]], alpha: 0.8 },
    ],
    /** 하이텐션(미녕이): 분홍·금빛 반짝임이 깜박인다(계속 뿜는다) */
    tension: [
      { shape: "star", count: 1, speed: [2, 8], life: [0.5, 0.9], size: [0.7, 1.3], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 120, 190]], [WHITE, [255, 210, 110]]], g: -8, drag: 2, spin: 2 },
    ],
    /** 하이텐션이 켜짐 */
    tensionBurst: [
      { shape: "star", count: 22, speed: [20, 60], life: [0.6, 1.1], size: [1, 1.9], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 120, 190]], [WHITE, [255, 210, 110]]], drag: 2.4, spin: 3 },
      { shape: "heart", count: 8, speed: [12, 32], life: [0.8, 1.3], size: [0.8, 1.3], sizeEnd: [0.4, 0.6], colors: [[[255, 230, 245], [255, 90, 170]]], g: -14, drag: 2, wobble: 0.6 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [2, 2], sizeEnd: [20, 22], colors: [[WHITE, [255, 130, 200]]], alpha: 0.7 },
    ],
    /** 달빛 화살 꼬리(미녕이) */
    moonTrail: [
      { shape: "glow", count: 1, speed: [1, 5], life: [0.2, 0.35], size: [1, 1.5], sizeEnd: [0.2, 0.4], colors: [[WHITE, [140, 190, 255]]], drag: 3 },
      { shape: "spark", count: 1, speed: [6, 18], life: [0.25, 0.45], size: [0.15, 0.28], colors: [[WHITE, [170, 210, 255]]], drag: 2.5, trail: 0.05, alpha: 0.8 },
    ],
    /** 달빛 화살이 꽂힌 자리 */
    moonHit: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [5, 6], sizeEnd: [13, 14], colors: [[WHITE, [140, 190, 255]]], alpha: 0.95 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.32, 0.36], size: [2, 2], sizeEnd: [13, 14], colors: [[WHITE, [150, 200, 255]]], alpha: 0.8 },
      { shape: "star", count: 8, speed: [24, 60], life: [0.4, 0.7], size: [0.7, 1.2], sizeEnd: [0.1, 0.2], colors: [[WHITE, [170, 205, 255]], [WHITE, [255, 200, 225]]], drag: 2.6, spin: 3 },
    ],
  },
  cards: {
    "CB03-AT-009": {
      name: "콩콩러시",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "heartPop" }, { do: "burst", at: "target", preset: "heartPop", scale: 0.7, t: 140 }] },
    },
    "CB03-AT-007": {
      name: "네메시스",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "sky", to: "target", skew: 0.2, ms: 420, arc: 0.04, lift: 0, hue: 215, scale: 1.4, head: 0.9, trail: "moonTrail", impact: "moonHit" }] },
    },
    "CB03-AT-011": {
      name: "달빛밟기",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "moonHit", scale: 1.2 }, { do: "burst", at: "target", preset: "heartPop", scale: 0.6, t: 100 }] },
    },
    "CB03-AT-006": {
      name: "달빛화살",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [{ do: "missile", from: "self", to: "target", ms: 340, arc: 0.06, lift: 0.04, hue: 215, head: 0.65, trail: "moonTrail", impact: "moonHit" }],
      },
    },
    "CB03-AT-002": {
      name: "너 내가 찍었어",
      // 상대 루멘 존으로 옮겨진 그 카드 가운데에 작게 도장을 찍는다
      moved: { to: "lumen", crossSide: true, afterLanding: true, steps: [{ do: "stamp", name: "minyeong_mark", at: "self", ratio: 0.55, className: "is-stamp" }] },
    },
  },
  states: {
    high_tension: {
      name: "하이텐션",
      onset: [{ do: "burst", at: "self", preset: "tensionBurst" }],
      aura: [
        { preset: "tension", rate: 5, where: "field" },
        { preset: "tension", rate: 5, where: "edge" },
      ],
    },
  },
});
