import { definePack } from "../types";

/** 이제벨: 거미와 독 */

export default definePack({
  character: "이제벨",
  theme: { hue: 300 },
  cards: {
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
