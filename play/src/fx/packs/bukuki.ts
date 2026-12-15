import { definePack } from "../types";

/** 부쿠키: 얼음과 눈 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "부쿠키",
  theme: { hue: 195 },
  presets: {
    /** 아이시클 필러: 얼음 기둥이 솟는다 */
    icicle: [
      { shape: "shard", count: 22, speed: [70, 150], life: [0.45, 0.8], size: [0.6, 1.1], colors: [[WHITE, ICE], [ICE, [70, 150, 255]]], g: 90, drag: 1.8, angle: -90, spread: 28, spin: 2 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [5, 5], sizeEnd: [13, 14], colors: [[WHITE, [120, 200, 255]]], alpha: 0.85 },
      { shape: "flake", count: 12, speed: [20, 50], life: [0.8, 1.2], size: [0.4, 0.7], colors: [[WHITE, ICE]], g: 8, drag: 2, wobble: 0.8 },
    ],
    /** 서리(부쿠키): 카드 둘레에 반짝이는 얼음 알갱이와 냉기(계속 뿜는다) */
    frost: [
      { shape: "star", count: 1, speed: [0, 3], life: [0.5, 1], size: [0.4, 0.8], sizeEnd: [0.1, 0.2], colors: [[WHITE, ICE]], spin: 1, alpha: 0.9 },
      { shape: "smoke", count: 1, speed: [2, 6], life: [1.2, 1.8], size: [1.2, 1.8], sizeEnd: [3, 4], colors: [[[200, 240, 255], [120, 190, 255]]], g: 6, drag: 1.2, alpha: 0.22 },
    ],
  },
  cards: {
    "CB04-AT-007": {
      name: "블리자드",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "frost", y: 0.6, reach: 1.4, tilt: 0.1, density: 2.6, sweep: 260 }, { do: "burst", at: "target", preset: "ice", scale: 0.8, t: 120 }] },
    },
    "CB04-AT-010": {
      name: "아크틱 자벨린",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "self", to: "target", ms: 300, arc: 0.02, lift: 0, hue: 200, head: 0.9, trail: "frost", impact: "ice" }] },
    },
    "CB04-AT-008": {
      name: "아이시클 필러",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "icicle", dy: 0.3 }] },
    },
    "CB04-AT-001": {
      name: "설국",
      // 수비 얼티밋: 막아 내는 순간 눈보라가 화면을 쓸고 지나간다
      judged: { when: "any", replaceClash: true, steps: [{ do: "snowstorm", ms: 1800 }] },
    },
    "CB04-AT-013": {
      name: "냉기 방출",
      fpLoss: { steps: [{ do: "sprite", name: "bukuki_ice_burst", at: "target", scale: 2.2, ms: 1000, spin: true, hold: 600 }] },
    },
  },
  states: {
    // 상대에게 거는 상태라 서리가 걸린 쪽 배틀 카드에 그린다
    frost: {
      name: "서리",
      onset: [{ do: "burst", at: "self", preset: "ice", scale: 0.8, amount: 0.6 }],
      aura: [{ preset: "frost", rate: 18, where: "edge" }],
    },
  },
});
