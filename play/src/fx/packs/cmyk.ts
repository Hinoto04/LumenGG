import { definePack } from "../types";

/** CMYK: 음표 */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "CMYK",
  theme: { hue: 318 },
  presets: {
    /** 소리 물결: 시안·마젠타·노랑 고리가 차례로 퍼진다 */
    soundWave: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [22, 24], colors: [[WHITE, [0, 200, 240]]], alpha: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [26, 28], colors: [[WHITE, [240, 40, 160]]], alpha: 0.75, stagger: 0.12 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [30, 32], colors: [[WHITE, [255, 220, 30]]], alpha: 0.7, stagger: 0.24 },
      { shape: "note", count: 14, speed: [30, 70], life: [0.7, 1.1], size: [1.2, 2], sizeEnd: [0.8, 1.2], colors: [[WHITE, [0, 200, 240]], [WHITE, [240, 40, 160]], [WHITE, [255, 220, 30]]], g: -16, drag: 2.2, wobble: 0.6 },
    ],
  },
  cards: {
    "DFR-AT-008": {
      name: "볼륨 업!!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "soundWave", scale: 1.3 }, { do: "burst", at: "target", preset: "notesMono", t: 120 }] },
    },
    "CB03-AT-032": {
      name: "슬랩&크래시",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact" }, { do: "burst", at: "target", preset: "soundWave", scale: 0.7 }] },
    },
    "DFR-AT-006": {
      name: "악센트 킥",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "soundWave", scale: 0.55 }] },
    },
  },
  attached: {
    name: "세트(음표)",
    // 시안 → 마젠타 → 노랑 → 흰색(K, 색 없이 은빛) 순서로 돈다
    cycle: [188, 318, 52, null],
    monoParticles: "notesMono",
    steps: [{ do: "sprite", name: "cmyk_notes", at: "self", scale: 2, ms: 1100, shake: false, hold: 500 }],
  },
});
