import { definePack } from "../types";

/** 비올라: 꽃잎과 회전(발레). 블랙 다트·니들 스파이크·매혹은 아직 코드(cardFx.ts, CharmSmoke) */
const WHITE: [number, number, number] = [255, 255, 255];

export default definePack({
  character: "비올라",
  theme: { hue: 285 },
  presets: {
    /** 푸에테: 별빛이 원을 그리며 퍼지는 회전 */
    pirouette: [
      { shape: "ring", count: 2, speed: [0, 0], life: [0.45, 0.6], size: [3, 4], sizeEnd: [18, 24], colors: [[WHITE, [200, 120, 255]]], alpha: 0.75, stagger: 0.12 },
      { shape: "star", count: 18, speed: [30, 70], life: [0.5, 0.9], size: [0.8, 1.4], sizeEnd: [0.2, 0.3], colors: [[WHITE, [220, 150, 255]], [WHITE, [255, 150, 210]]], drag: 2.4, spin: 4 },
      { shape: "spark", count: 16, speed: [60, 120], life: [0.25, 0.45], size: [0.25, 0.4], colors: [[WHITE, [210, 160, 255]]], drag: 3, trail: 0.05 },
    ],
    /** 아리나 바트망: 보랏빛·분홍 꽃잎이 흩날린다 */
    petalStorm: [
      { shape: "feather", count: 26, speed: [24, 70], life: [0.9, 1.6], size: [0.8, 1.3], colors: [[[255, 190, 230], [190, 80, 200]], [[230, 190, 255], [130, 70, 210]]], g: 18, drag: 2, spin: 4, wobble: 1, alpha: 0.95 },
      { shape: "heart", count: 6, speed: [16, 40], life: [0.7, 1.1], size: [0.9, 1.4], sizeEnd: [0.3, 0.5], colors: [[[255, 200, 235], [230, 80, 170]]], g: -12, drag: 2, wobble: 0.6 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [5, 5], sizeEnd: [12, 13], colors: [[WHITE, [200, 110, 255]]], alpha: 0.8 },
    ],
  },
  cards: {
    "ST6-006": {
      name: "푸에테 앙 루멘",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "pirouette" }] },
    },
    "ST6-007": {
      name: "아리나 바트망",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "petalStorm", scale: 1.1 }] },
    },
    "RFS-AT-035": {
      name: "프렐류드",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "notes", scale: 0.8, hue: 285 }] },
    },
  },
});
