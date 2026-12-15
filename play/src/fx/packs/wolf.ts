import { definePack } from "../types";

/** 울프: 발톱. 처형의 밤 컷인·마무리는 아직 anim/cardFx.ts 코드 */

export default definePack({
  character: "울프",
  theme: { hue: 0 },
  cards: {
    "ST5-005": {
      name: "썬더 아르틱",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 200, scale: 1, ms: 400 }] },
    },
    "CB01-AT-017": {
      name: "스트롱 블리츠",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact", scale: 1.2 }, { do: "along", at: "target", preset: "claw", y: 0.45, reach: 1.1, tilt: -0.5, density: 2, sweep: 160 }] },
    },
    "ST5-003": {
      name: "카인 나시스",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "claw", y: 0.5, reach: 1, tilt: 0.45, density: 1.6, sweep: 140 }] },
    },
    "AWL-AT-038": {
      name: "제트 라이징",
      // 히트·카운터(콤보로 써서 들어간 것 포함) 때 아래에서 긁어 올린다
      judged: { when: "landed", replaceClash: true, steps: [{ do: "claw", pattern: "up" }] },
      combo: { steps: [{ do: "claw", pattern: "up", hold: 900 }] },
    },
    "ST5-004": {
      name: "펜리르 스틱스",
      // 카운터·캐치 히트로 콤보를 열면 X자
      comboOpen: { steps: [{ do: "claw", pattern: "x" }] },
    },
  },
});
