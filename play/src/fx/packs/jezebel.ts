import { definePack } from "../types";

/** 이제벨: 거미와 독 */

export default definePack({
  character: "이제벨",
  theme: { hue: 300 },
  presets: {
    /** 디자이어 키스: 붉은 하트 자국 */
    kissMark: [
      { shape: "heart", count: 10, speed: [20, 55], life: [0.7, 1.1], size: [1.2, 1.8], sizeEnd: [0.4, 0.6], colors: [[[255, 170, 190], [200, 20, 60]]], g: -14, drag: 2.2, wobble: 0.5 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [4, 4], sizeEnd: [11, 12], colors: [[[255, 220, 230], [210, 30, 70]]], alpha: 0.85 },
    ],
    /** 블러디 메리: 검붉은 안개와 핏방울 */
    bloodMist: [
      { shape: "smoke", count: 14, speed: [14, 40], life: [1, 1.6], size: [3, 4.2], sizeEnd: [8, 11], colors: [[[150, 10, 30], [40, 0, 10]]], drag: 1.6, alpha: 0.55 },
      { shape: "dot", count: 30, speed: [40, 110], life: [0.5, 0.9], size: [0.35, 0.6], colors: [[[255, 80, 90], [140, 0, 20]]], g: 110, drag: 1.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [26, 30], colors: [[[255, 120, 130], [120, 0, 20]]], alpha: 0.7 },
    ],
  },
  cards: {
    "PMP-AT-004": {
      name: "디자이어 키스",
      // 히트하면 회복 400: 상대에게 입맞춤 자국, 이제벨 쪽은 회복 빛
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "kissMark" }, { do: "burst", at: "self", preset: "heal", scale: 0.8, t: 200 }] },
    },
    "CB01-AT-036": {
      name: "블러디 메리",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "bloodMist", scale: 1.3 }] },
    },
    "CB03-AT-024": {
      name: "스파이더링 브루드",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "sprite", name: "jezebel_web", at: "target", scale: 1.9, ms: 1500 }] },
    },
    "CB04-AT-027": {
      name: "머시풀 럴러바이",
      // 첫 타격은 기술 자체의 데미지, 그 뒤가 거미 한 마리당 200
      hit: { skipFirst: true, steps: [{ do: "sprite", name: "hit_spark", at: "target", scale: 1, hue: 350, ms: 480, hold: 380 }] },
    },
  },
  moves: [
    {
      name: "거미가 기어 감",
      counterKey: "spider_token",
      from: "list",
      to: "lumen",
      crossSide: true,
      // 재생기가 이미 한 마리씩 간격을 둔다. 수십 마리면 열 마리 뒤로는 셋 중 하나만 그린다
      throttle: { after: 10, every: 3 },
      steps: [{ do: "crawl", name: "jezebel_spiderling", from: "fromZone", to: "toZone" }],
    },
  ],
});
