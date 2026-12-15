import { definePack } from "../types";

/** 핀프: 쇳조각과 불티. 효과 데미지 미사일(파츠에서 발사)은 아직 anim/charFx.ts 코드 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "핀프",
  theme: { hue: 20 },
  presets: {
    /** 제로 슈트(핀프): 장갑이 벗겨진 기체에서 붉은 경고 빛과 불티(계속 뿜는다) */
    exposed: [
      { shape: "glow", count: 1, speed: [0, 3], life: [0.4, 0.7], size: [2, 3], sizeEnd: [3.5, 4.5], colors: [[[255, 90, 80], [160, 20, 20]]], alpha: 0.6 },
      { shape: "spark", count: 1, speed: [30, 70], life: [0.2, 0.4], size: [0.2, 0.32], colors: [[WHITE, [120, 230, 255]], [WHITE, [255, 200, 80]]], g: 120, drag: 1.6, trail: 0.05 },
    ],
    /** 파츠가 떨어짐(핀프): 쇳조각과 불티 */
    scrap: [
      { shape: "shard", count: 14, speed: [20, 60], life: [0.6, 1], size: [0.6, 1.3], colors: [[[200, 210, 225], [90, 100, 115]], [[160, 170, 185], [60, 66, 80]]], g: 140, drag: 1.2, spin: 10, jitter: 2 },
      { shape: "spark", count: 18, speed: [50, 130], life: [0.25, 0.55], size: [0.25, 0.45], colors: [[WHITE, [255, 200, 80]]], g: 150, drag: 1.6, trail: 0.05 },
      { shape: "smoke", count: 5, speed: [4, 12], life: [0.8, 1.2], size: [1.8, 2.4], sizeEnd: [4, 5.5], colors: [[[140, 140, 150], [60, 60, 66]]], g: -6, drag: 1.6, alpha: 0.4, stagger: 0.06 },
    ],
  },
  cards: {
    "DFR-AT-041": {
      name: "리니어 버스터",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "self", to: "target", ms: 220, arc: 0, lift: 0, hue: 25, head: 1.1, trail: "exhaust", impact: "explosion", scale: 0.8 }] },
    },
    "DFR-AT-042": {
      name: "그라인드 프레스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "metal", scale: 1.3 }, { do: "burst", at: "target", preset: "scrap", scale: 1.2, t: 60 }] },
    },
    "RFS-AT-024": {
      name: "아머 피어서",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "metal" }] },
    },
    "DFR-AT-040": {
      name: "스핀 드릴",
      hit: { steps: [{ do: "projectile", name: "finf_drill", spin: true, glow: false, sparkHue: 30 }] },
    },
  },
  moves: [
    {
      name: "파츠 장착",
      namePattern: "(^|\\s)(R ARM|L ARM|ARM|LEG|OPTION)\\s*:",
      to: "lumen",
      afterLanding: true,
      steps: [{ do: "sprite", name: "finf_assemble", at: "self", scale: 2.8, ms: 1200, shake: false }],
    },
    {
      // 특성 ①·부스터 펀치·라스트 워드 등으로 파츠가 떨어져 나간다
      name: "파츠 떨어짐",
      namePattern: "(^|\\s)(R ARM|L ARM|ARM|LEG|OPTION)\\s*:",
      from: "lumen",
      notTo: "lumen",
      steps: [{ do: "burst", at: "fromZone", preset: "scrap" }],
    },
  ],
  states: {
    zero_suit: {
      name: "제로 슈트",
      onset: [{ do: "burst", at: "self", preset: "scrap" }],
      aura: [{ preset: "exposed", rate: 9, where: "inside", band: [0.2, 0.8] }],
    },
  },
});
