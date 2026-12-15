import { definePack } from "../types";

/** 부쿠키: 얼음과 눈 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "부쿠키",
  theme: { hue: 195 },
  presets: {
    /** 서리(부쿠키): 카드 둘레에 반짝이는 얼음 알갱이와 냉기(계속 뿜는다) */
    frost: [
      { shape: "star", count: 1, speed: [0, 3], life: [0.5, 1], size: [0.4, 0.8], sizeEnd: [0.1, 0.2], colors: [[WHITE, ICE]], spin: 1, alpha: 0.9 },
      { shape: "smoke", count: 1, speed: [2, 6], life: [1.2, 1.8], size: [1.2, 1.8], sizeEnd: [3, 4], colors: [[[200, 240, 255], [120, 190, 255]]], g: 6, drag: 1.2, alpha: 0.22 },
    ],
  },
  cards: {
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
