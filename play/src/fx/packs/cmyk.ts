import { definePack } from "../types";

/** CMYK: 음표 */

export default definePack({
  character: "CMYK",
  theme: { hue: 318 },
  attached: {
    name: "세트(음표)",
    // 시안 → 마젠타 → 노랑 → 흰색(K, 색 없이 은빛) 순서로 돈다
    cycle: [188, 318, 52, null],
    monoParticles: "notesMono",
    steps: [{ do: "sprite", name: "cmyk_notes", at: "self", scale: 2, ms: 1100, shake: false, hold: 500 }],
  },
});
