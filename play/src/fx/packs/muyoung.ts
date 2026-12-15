import { definePack } from "../types";

/** 무영: 깃털과 푸른 불 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "무영",
  theme: { hue: 205 },
  presets: {
    /** 해넘이: 저무는 해처럼 붉은 주황 불티가 비스듬히 스친다 */
    sunset: [
      { shape: "spark", count: 2, speed: [30, 80], life: [0.3, 0.55], size: [0.3, 0.5], colors: [[WHITE, [255, 150, 60]], [[255, 230, 180], [230, 60, 40]]], drag: 3, trail: 0.05, spread: 60 },
      { shape: "glow", count: 1, speed: [4, 12], life: [0.4, 0.7], size: [0.8, 1.3], sizeEnd: [0.1, 0.2], colors: [[[255, 220, 160], [230, 70, 40]]], drag: 2, g: -10 },
    ],
    /** 청염(무영): 차가운 푸른 도깨비불이 피어오른다(계속 뿜는다) */
    blueFlame: [
      { shape: "fire", count: 1, speed: [5, 10], life: [0.45, 0.8], size: [1.8, 2.6], sizeEnd: [0.3, 0.5], colors: [[[220, 250, 255], [40, 120, 255]], [[170, 230, 255], [20, 70, 200]]], g: -36, drag: 2.4, wobble: 0.4, angle: -90, spread: 16, jitter: 0.4 },
      { shape: "glow", count: 1, speed: [4, 10], life: [0.8, 1.4], size: [0.3, 0.5], sizeEnd: [0.1, 0.15], colors: [[WHITE, [90, 190, 255]]], g: -14, drag: 1.4, wobble: 0.8, alpha: 0.8 },
    ],
    /** 청염이 켜짐: 푸른 불길이 확 일고 까치 깃털이 흩어진다 */
    blueFlameBurst: [
      { shape: "fire", count: 26, speed: [16, 44], life: [0.4, 0.8], size: [1.6, 2.6], sizeEnd: [0.3, 0.5], colors: [[[220, 250, 255], [40, 120, 255]]], g: -40, drag: 2.4, angle: -90, spread: 70, jitter: 2 },
      { shape: "feather", count: 6, speed: [14, 34], life: [1.2, 1.8], size: [1, 1.5], colors: [[[235, 245, 255], [120, 170, 230]], [[60, 70, 95], [30, 34, 50]]], g: 14, drag: 2, spin: 3, wobble: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [20, 22], colors: [[WHITE, [70, 160, 255]]], alpha: 0.7 },
    ],
  },
  cards: {
    "CB03-AT-028": {
      name: "벽귀난무",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "feather", scale: 1.4 }, { do: "burst", at: "target", preset: "blueFlameBurst", scale: 0.7, t: 80 }] },
    },
    "RFS-AT-010": {
      name: "해넘이",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "sunset", y: 0.45, reach: 1.4, tilt: -0.25, density: 2.2, sweep: 220 }] },
    },
    "RFS-AT-006": {
      name: "신출귀몰",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "feather" }] },
    },
    "DFR-AT-037": {
      name: "폭우참",
      hit: { steps: [{ do: "projectile", name: "muyoung_feather", sparkHue: 200 }] },
    },
    "RFS-AT-001": {
      name: "극검 -무영참-",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "stroke", name: "muyoung_slash", ms: 1200, angle: 0, height: 0.42 }] },
    },
  },
  states: {
    blue_flame: {
      name: "청염",
      onset: [{ do: "burst", at: "self", preset: "blueFlameBurst" }],
      aura: [{ preset: "blueFlame", rate: 70, where: "lower" }],
    },
  },
});
