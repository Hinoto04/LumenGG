/**
 * 빛 그림(fx_*.webp)을 어떻게 살아 있게 보일지. 그림 한 장을 그대로 띄우지 않고
 * 그림 + 그 모양을 이루는 빛 알갱이(anim/art.ts의 dust) + 떨어져 나가는 파티클(anim/particles.ts)로 그린다.
 *
 * 날아가는 그림은 그림 대신 미사일과 같은 엔진(particles.ts의 missile)으로 쏜다: 머리의 빛, 꼬리, 착탄.
 */

import { isRefinedFx } from "../fx/style";

export interface Look {
  /** 그림 자체의 세기(0~1) */
  ink: number;
  /** 그림을 번지게 한다(0 또렷함 ~ 1 형체만 남은 빛) */
  blur: number;
  /** 그림이 일렁이는 정도 */
  warp: number;
  /** 빛 알갱이의 양(0~1) */
  dust: number;
  /** 알갱이가 바깥에서 모여들며 모양을 이루는 정도 */
  gather: number;
  /** 모양에서 흩어지는 정도 */
  scatter: number;
  /** 흩어지며 떠오른다(+) / 떨어진다(-) */
  rise: number;
  /** 그림이 지나간 자리에서 떨어져 나가는 파티클: 프리셋과 수 */
  shed?: [preset: string, count: number];
  /** 나타나는 순간 가운데에서 터지는 파티클과 크기 */
  pop?: [preset: string, scale: number];
  /** 0이면 빛처럼 더하고, 1이면 물감·아이콘처럼 또렷이 덮는다 */
  solid?: number;
}

/** 기존 스타일(기본값) */
const CLASSIC_ENERGY: Look = { ink: 1, blur: 0, warp: 0.05, dust: 0.55, gather: 0, scatter: 0.5, rise: 0.12 };
const CLASSIC_FORM: Look = { ink: 0.42, blur: 0.85, warp: 0.012, dust: 1, gather: 0.5, scatter: 0.42, rise: 0.18 };
const CLASSIC_PAINTED: Look = { ink: 1, blur: 0, warp: 0.007, dust: 0.35, gather: 0.1, scatter: 0.32, rise: 0.08 };

/** 신규 스타일: 불·베기·폭발처럼 형체가 없는 기운은 절제된 일렁임과 불티 */
const ENERGY: Look = { ink: 0.96, blur: 0, warp: 0.032, dust: 0.34, gather: 0, scatter: 0.38, rise: 0.08 };
/** 신규 스타일: 사물·기호 */
const FORM: Look = { ink: 0.72, blur: 0.45, warp: 0.004, dust: 0.45, gather: 0.25, scatter: 0.28, rise: 0.08 };
/** 신규 스타일: 생성한 그림 */
const PAINTED: Look = { ink: 0.95, blur: 0, warp: 0.003, dust: 0.14, gather: 0, scatter: 0.2, rise: 0.04 };
/** UI·정보 기호(꺾쇠·자물쇠·사슬·조준경 등): 일렁임·먼지·파티클 없이 또렷하게 */
const UI_ICON: Partial<Look> = { ink: 0.92, blur: 0, warp: 0, dust: 0, gather: 0, scatter: 0, rise: 0, solid: 0.78, shed: undefined, pop: undefined };
/** 직역 소품·생물(토끼·고양이·로봇·프라이팬·해골 등): 연기·과발광 없이 깔끔하게 */
const PROP: Partial<Look> = { ink: 0.9, blur: 0, warp: 0.002, dust: 0.05, gather: 0, scatter: 0.14, rise: 0.03, solid: 0.55, shed: undefined, pop: undefined };

/** 생성한 그림으로 바꾼 이름(scripts/import_fx_images.py가 넣는다) */
export const PAINTED_ART = new Set<string>(["arc", "arrow", "barrier", "beam", "bird", "blaze", "bloom_seal", "burst", "butterfly", "card", "cat", "chain", "chevron", "claws", "combo", "crack", "crescent_moon", "cut", "dagger", "dark_seal", "dial", "dragon", "droplet", "drum", "eye", "fangs", "fast", "feather", "fist", "flame", "foot", "gear", "guillotine", "hourglass", "ice", "lantern", "lightning", "lines", "lock", "mech", "moon", "note", "pan", "petals", "plus", "rabbit", "reticle", "rewind", "ring", "rocket", "rose", "scissors", "scythe", "seal", "shards", "shield", "skull", "smoke", "snake", "snowflake", "soundwave", "spear", "spider", "splash", "splinter", "staff", "star", "star5", "swap", "sweep", "swirl", "sword", "taiji", "thorns", "thrust", "trident", "volt", "web", "wing"]);

/** 기존 스타일(기본값) 세부 조정 */
const CLASSIC_PAINTED_TUNING: Record<string, Partial<Look>> = {
  burst: { ink: 1, warp: 0.032, dust: 0.7, gather: 0, scatter: 0.85, rise: 0.15, pop: ["flare", 1], shed: ["mote", 8] },
  ring: { ink: 0.9, warp: 0.022, dust: 0.65, gather: 0, scatter: 0.55, rise: 0.1, shed: ["mote", 5] },
  smoke: { ink: 0.88, warp: 0.065, dust: 0.18, gather: 0, scatter: 0.45, rise: 0.35, shed: ["mist", 7] },
  swirl: { ink: 1, warp: 0.028, dust: 0.65, gather: 0.1, scatter: 0.45, rise: 0.15, shed: ["mote", 10] },
  flame: { ink: 1, warp: 0.055, dust: 0.5, gather: 0, scatter: 0.55, rise: 0.55, shed: ["flameLick", 14] },
  blaze: { ink: 1, warp: 0.065, dust: 0.5, gather: 0, scatter: 0.6, rise: 0.85, shed: ["flameLick", 16] },
  lines: { ink: 0.85, warp: 0.008, dust: 0.35, gather: 0, scatter: 0.5, rise: 0, shed: ["mote", 4] },
  star: { ink: 1, warp: 0, dust: 0.55, gather: 0, scatter: 0.9, rise: 0, shed: ["mote", 5] },
  volt: { ink: 1, warp: 0.026, dust: 0.5, gather: 0, scatter: 0.35, rise: 0.05, shed: ["voltSpark", 14] },
  lightning: { ink: 1, warp: 0.02, dust: 0.45, gather: 0, scatter: 0.3, rise: 0.02, shed: ["voltSpark", 14] },
  beam: { ink: 1, warp: 0.02, dust: 0.45, gather: 0, scatter: 0.28, rise: 0, shed: ["mote", 12] },
  sweep: { ink: 1, warp: 0.018, dust: 0.5, gather: 0, scatter: 0.35, rise: 0.08, shed: ["slashSpark", 16] },
  arc: { ink: 1, warp: 0.012, dust: 0.45, gather: 0, scatter: 0.3, rise: 0.06, shed: ["slashSpark", 14] },
  cut: { ink: 1, warp: 0.008, dust: 0.4, gather: 0, scatter: 0.25, rise: 0.04, shed: ["slashSpark", 12] },
  claws: { ink: 1, warp: 0.014, dust: 0.45, gather: 0, scatter: 0.32, rise: 0.04, shed: ["slashSpark", 18] },
  thrust: { ink: 1, warp: 0.012, dust: 0.45, gather: 0, scatter: 0.35, rise: 0.08, shed: ["slashSpark", 10] },
  fangs: { ink: 1, warp: 0.012, dust: 0.3, gather: 0.05, scatter: 0.28, rise: -0.05, shed: ["slashSpark", 10] },
  shards: { ink: 1, warp: 0.006, dust: 0.5, gather: 0, scatter: 0.7, rise: -0.25, shed: ["debris", 8] },
  crack: { ink: 1, warp: 0.008, dust: 0.55, gather: 0, scatter: 0.35, rise: -0.1, shed: ["debris", 9] },
  ice: { ink: 1, warp: 0.006, dust: 0.42, gather: 0, scatter: 0.45, rise: -0.12, shed: ["frostBit", 10] },
  splinter: { ink: 1, warp: 0.006, dust: 0.38, gather: 0, scatter: 0.35, rise: -0.08, shed: ["frostBit", 8] },
  snowflake: { ink: 1, warp: 0.005, dust: 0.42, gather: 0.08, scatter: 0.35, rise: -0.12, shed: ["frostBit", 6] },
  splash: { ink: 1, warp: 0.024, dust: 0.35, gather: 0, scatter: 0.75, rise: -0.15, shed: ["mist", 6] },
  droplet: { ink: 1, warp: 0.014, dust: 0.25, gather: 0, scatter: 0.3, rise: -0.2, shed: ["mist", 4] },
  fist: { ink: 1, warp: 0.016, dust: 0.4, gather: 0.05, scatter: 0.38, rise: 0.08, pop: ["flare", 0.65], shed: ["debris", 7] },
  foot: { ink: 1, warp: 0.014, dust: 0.4, gather: 0.05, scatter: 0.38, rise: -0.06, pop: ["flare", 0.6], shed: ["debris", 7] },
  rocket: { ink: 1, warp: 0.01, dust: 0.35, gather: 0, scatter: 0.35, rise: 0.2, shed: ["flameLick", 8] },
  shield: { ink: 0.96, warp: 0.01, dust: 0.42, gather: 0.15, scatter: 0.3, rise: 0.05, shed: ["mote", 6] },
  barrier: { ink: 0.95, warp: 0.012, dust: 0.48, gather: 0.12, scatter: 0.32, rise: 0.06, shed: ["mote", 6] },
  seal: { ink: 1, warp: 0.008, dust: 0.42, gather: 0.18, scatter: 0.28, rise: 0.06, shed: ["mote", 8] },
  dark_seal: { ink: 1, warp: 0.018, dust: 0.45, gather: 0.18, scatter: 0.32, rise: 0.12, shed: ["mist", 6] },
  bloom_seal: { ink: 1, warp: 0.008, dust: 0.4, gather: 0.18, scatter: 0.3, rise: 0.1, shed: ["petal", 6] },
  taiji: { ink: 1, warp: 0.016, dust: 0.38, gather: 0.15, scatter: 0.3, rise: 0.08, shed: ["mote", 6] },
  lantern: { ink: 1, warp: 0.012, dust: 0.35, gather: 0.05, scatter: 0.32, rise: 0.3, shed: ["mote", 7] },
  petals: { ink: 1, warp: 0.014, dust: 0.35, gather: 0, scatter: 0.55, rise: 0.12, shed: ["petal", 8] },
  rose: { ink: 1, warp: 0.01, dust: 0.32, gather: 0.08, scatter: 0.32, rise: 0.1, shed: ["petal", 6] },
  butterfly: { ink: 1, warp: 0.012, dust: 0.38, gather: 0.08, scatter: 0.38, rise: 0.16, shed: ["mote", 6] },
  feather: { ink: 1, warp: 0.01, dust: 0.32, gather: 0, scatter: 0.4, rise: 0.1, shed: ["mote", 5] },
  wing: { ink: 1, warp: 0.012, dust: 0.38, gather: 0.08, scatter: 0.36, rise: 0.12, shed: ["mote", 7] },
  dragon: { ink: 1, warp: 0.016, dust: 0.42, gather: 0.1, scatter: 0.35, rise: 0.14, shed: ["flameLick", 7] },
  skull: { ink: 1, warp: 0.014, dust: 0.38, gather: 0.12, scatter: 0.34, rise: 0.18, shed: ["mist", 6] },
  thorns: { ink: 1, warp: 0.01, dust: 0.3, gather: 0.05, scatter: 0.28, rise: 0.06, shed: ["mote", 6] },
  web: { ink: 1, warp: 0.008, dust: 0.35, gather: 0.1, scatter: 0.24, rise: 0, shed: ["mote", 6] },
  mech: { ink: 1, warp: 0.004, dust: 0.22, gather: 0.1, scatter: 0.22, rise: 0.05, shed: ["mote", 6] },
  soundwave: { ink: 1, warp: 0.01, dust: 0.4, gather: 0, scatter: 0.5, rise: 0, shed: ["mote", 6] },
};

/** 신규 스타일 세부 조정(과발광·먼지 밀도를 줄이고 UI 기호·소품 분리) */
const PAINTED_TUNING: Record<string, Partial<Look>> = {
  // 불·폭발·기운 (과발광·먼지 밀도를 줄여 카드와 HP바가 묻히지 않게)
  burst: { ink: 0.94, warp: 0.018, dust: 0.36, gather: 0, scatter: 0.55, rise: 0.1, pop: ["flare", 0.72], shed: ["mote", 4] },
  ring: { ink: 0.85, warp: 0.012, dust: 0.32, gather: 0, scatter: 0.38, rise: 0.06, shed: ["mote", 3] },
  smoke: { ink: 0.72, warp: 0.042, dust: 0.06, gather: 0, scatter: 0.35, rise: 0.28, shed: ["mist", 4] },
  swirl: { ink: 0.94, warp: 0.016, dust: 0.34, gather: 0.05, scatter: 0.32, rise: 0.1, shed: ["mote", 5] },
  flame: { ink: 0.95, warp: 0.036, dust: 0.26, gather: 0, scatter: 0.4, rise: 0.45, shed: ["flameLick", 7] },
  blaze: { ink: 0.95, warp: 0.042, dust: 0.26, gather: 0, scatter: 0.44, rise: 0.65, shed: ["flameLick", 8] },
  lines: { ink: 0.72, warp: 0.003, dust: 0.12, gather: 0, scatter: 0.3, rise: 0, shed: undefined },
  star: { ink: 0.92, warp: 0, dust: 0.24, gather: 0, scatter: 0.6, rise: 0, shed: ["mote", 3] },
  // 전기·광선
  volt: { ink: 0.95, warp: 0.014, dust: 0.24, gather: 0, scatter: 0.24, rise: 0.03, shed: ["voltSpark", 7] },
  lightning: { ink: 0.96, warp: 0.012, dust: 0.22, gather: 0, scatter: 0.22, rise: 0.01, shed: ["voltSpark", 7] },
  beam: { ink: 0.94, warp: 0.01, dust: 0.2, gather: 0, scatter: 0.2, rise: 0, shed: ["mote", 6] },
  // 베기·참격 (선명하고 날카롭게)
  sweep: { ink: 0.98, warp: 0.008, dust: 0.22, gather: 0, scatter: 0.24, rise: 0.04, shed: ["slashSpark", 8] },
  arc: { ink: 0.98, warp: 0.006, dust: 0.2, gather: 0, scatter: 0.2, rise: 0.03, shed: ["slashSpark", 7] },
  cut: { ink: 0.98, warp: 0.004, dust: 0.16, gather: 0, scatter: 0.16, rise: 0.02, shed: ["slashSpark", 6] },
  claws: { ink: 0.98, warp: 0.006, dust: 0.2, gather: 0, scatter: 0.2, rise: 0.02, shed: ["slashSpark", 9] },
  thrust: { ink: 0.98, warp: 0.006, dust: 0.2, gather: 0, scatter: 0.24, rise: 0.04, shed: ["slashSpark", 6] },
  fangs: { ink: 0.95, warp: 0.005, dust: 0.12, gather: 0, scatter: 0.18, rise: -0.03, shed: ["slashSpark", 5] },
  // 얼음·파편·균열·액체
  shards: { ink: 0.95, warp: 0.003, dust: 0.22, gather: 0, scatter: 0.45, rise: -0.2, shed: ["debris", 5] },
  crack: { ink: 0.92, warp: 0.003, dust: 0.22, gather: 0, scatter: 0.22, rise: -0.06, shed: ["debris", 5] },
  ice: { ink: 0.95, warp: 0.003, dust: 0.18, gather: 0, scatter: 0.28, rise: -0.08, shed: ["frostBit", 5] },
  splinter: { ink: 0.95, warp: 0.003, dust: 0.16, gather: 0, scatter: 0.22, rise: -0.05, shed: ["frostBit", 4] },
  snowflake: { ink: 0.92, warp: 0.002, dust: 0.16, gather: 0, scatter: 0.2, rise: -0.08, shed: ["frostBit", 4] },
  splash: { ink: 0.92, warp: 0.014, dust: 0.14, gather: 0, scatter: 0.5, rise: -0.1, shed: ["mist", 4] },
  droplet: { ink: 0.92, warp: 0.006, dust: 0.1, gather: 0, scatter: 0.18, rise: -0.12, shed: undefined },
  // 타격·무기·방어·문양
  fist: { ink: 0.92, warp: 0.005, dust: 0.1, gather: 0, scatter: 0.2, rise: 0.04, solid: 0.38, pop: undefined, shed: ["debris", 4] },
  foot: { ink: 0.92, warp: 0.005, dust: 0.1, gather: 0, scatter: 0.2, rise: -0.04, solid: 0.38, pop: undefined, shed: ["debris", 4] },
  rocket: { ink: 0.94, warp: 0.004, dust: 0.16, gather: 0, scatter: 0.22, rise: 0.12, solid: 0.35, shed: ["flameLick", 4] },
  shield: { ink: 0.88, warp: 0.004, dust: 0.16, gather: 0.06, scatter: 0.18, rise: 0.02, solid: 0.28, shed: undefined },
  barrier: { ink: 0.88, warp: 0.004, dust: 0.18, gather: 0.05, scatter: 0.2, rise: 0.03, solid: 0.28, shed: undefined },
  seal: { ink: 0.9, warp: 0.003, dust: 0.16, gather: 0.06, scatter: 0.16, rise: 0.03, shed: ["mote", 4] },
  dark_seal: { ink: 0.9, warp: 0.008, dust: 0.16, gather: 0.06, scatter: 0.18, rise: 0.06, shed: ["mist", 4] },
  bloom_seal: { ink: 0.9, warp: 0.003, dust: 0.14, gather: 0.06, scatter: 0.16, rise: 0.05, shed: ["petal", 4] },
  taiji: { ink: 0.94, warp: 0.004, dust: 0.12, gather: 0, scatter: 0.16, rise: 0.04, solid: 0.35, shed: undefined },
  lantern: { ...PROP, rise: 0.14 },
  // 꽃·자연·장식
  petals: { ink: 0.94, warp: 0.006, dust: 0.14, gather: 0, scatter: 0.35, rise: 0.08, shed: ["petal", 5] },
  rose: { ...PROP, shed: ["petal", 3] },
  butterfly: { ...PROP, rise: 0.08 },
  feather: { ink: 0.92, warp: 0.004, dust: 0.1, gather: 0, scatter: 0.22, rise: 0.06, shed: ["mote", 3] },
  wing: { ink: 0.92, warp: 0.005, dust: 0.12, gather: 0, scatter: 0.22, rise: 0.06, shed: ["mote", 3] },
  thorns: { ink: 0.92, warp: 0.004, dust: 0.1, gather: 0, scatter: 0.16, rise: 0.04, solid: 0.3, shed: undefined },
  web: { ink: 0.88, warp: 0.003, dust: 0.1, gather: 0, scatter: 0.14, rise: 0, solid: 0.25, shed: undefined },
  soundwave: { ink: 0.9, warp: 0.004, dust: 0.14, gather: 0, scatter: 0.28, rise: 0, shed: undefined },
  // 직역 소품·생물 (과발광·연기 억제)
  bird: PROP,
  cat: PROP,
  dragon: { ...PROP, dust: 0.12, rise: 0.06 },
  drum: PROP,
  mech: PROP,
  pan: PROP,
  rabbit: PROP,
  skull: { ...PROP, dust: 0.08, rise: 0.08 },
  snake: PROP,
  spider: PROP,
  staff: { ...PROP, solid: 0.3 },
  note: { ...PROP, solid: 0.45 },
  // UI·상태 기호 (일렁임·빛 알갱이·파티클 제거)
  chevron: UI_ICON,
  fast: UI_ICON,
  combo: UI_ICON,
  swap: UI_ICON,
  plus: UI_ICON,
  lock: UI_ICON,
  chain: UI_ICON,
  dial: UI_ICON,
  reticle: UI_ICON,
  hourglass: UI_ICON,
  rewind: UI_ICON,
  card: UI_ICON,
  eye: UI_ICON,
  star5: UI_ICON,
  gear: { ...UI_ICON, solid: 0.6 },
};

const ENERGIES: Record<string, Partial<Look>> = {
  arc: { shed: ["slashSpark", 16], scatter: 0.35 },
  sweep: { shed: ["slashSpark", 14], scatter: 0.4 },
  cut: { shed: ["slashSpark", 12], scatter: 0.3 },
  claws: { shed: ["slashSpark", 18], scatter: 0.35 },
  thrust: { shed: ["slashSpark", 10], scatter: 0.4 },
  fangs: { shed: ["slashSpark", 10], warp: 0.02 },
  burst: { pop: ["flare", 1], scatter: 0.9, dust: 0.8 },
  splash: { shed: ["mist", 6], scatter: 0.8 },
  ring: { scatter: 0.55, dust: 0.75, warp: 0.03, ink: 0.85 },
  lines: { dust: 0.5, scatter: 0.6, ink: 0.8 },
  star: { shed: ["mote", 5], scatter: 1.1, warp: 0, dust: 0.7 },
  smoke: { shed: ["mist", 7], dust: 0.25, warp: 0.09, rise: 0.3 },
  swirl: { shed: ["mote", 10], scatter: 0.45 },
  flame: { shed: ["flameLick", 14], rise: 0.6, warp: 0.1 },
  blaze: { shed: ["flameLick", 16], rise: 0.9, warp: 0.1 },
  beam: { shed: ["mote", 12], scatter: 0.3, warp: 0.03 },
  lightning: { shed: ["voltSpark", 14], warp: 0.03, scatter: 0.3 },
  volt: { shed: ["voltSpark", 14], warp: 0.04, scatter: 0.4 },
  crack: { shed: ["debris", 9], scatter: 0.4, rise: -0.1 },
  shards: { shed: ["debris", 8], scatter: 0.7, rise: -0.25 },
  ice: { shed: ["frostBit", 10], scatter: 0.45, warp: 0.012, rise: -0.1 },
  splinter: { shed: ["frostBit", 8], scatter: 0.35, warp: 0.012 },
  barrier: { scatter: 0.4, dust: 0.9, warp: 0.02 },
  soundwave: { shed: ["mote", 6], scatter: 0.6 },
  petals: { shed: ["petal", 8], scatter: 0.6 },
  thorns: { shed: ["mote", 6], warp: 0.03 },
};

export function lookOf(name: string): Look {
  const energy = ENERGIES[name];
  const refined = isRefinedFx();
  if (PAINTED_ART.has(name)) {
    const tuned = (refined ? PAINTED_TUNING : CLASSIC_PAINTED_TUNING)[name];
    return {
      ...(refined ? PAINTED : CLASSIC_PAINTED),
      ...(energy?.pop ? { pop: energy.pop } : {}),
      shed: energy?.shed ?? ["mote", 6],
      ...tuned,
    };
  }
  return energy
    ? { ...(refined ? ENERGY : CLASSIC_ENERGY), ...energy }
    : { ...(refined ? FORM : CLASSIC_FORM), shed: ["mote", 6] };
}

/** 날아가는 모습 */
export interface Comet {
  trail: string;
  impact: string;
  /** 머리의 빛 크기 */
  head: number;
  /** 휘는 정도와 솟는 정도. 칼처럼 곧게 나는 것은 작다 */
  arc: number;
  lift: number;
  /** 머리에 그림을 얹는다: dir 나는 쪽을 본다 / spin 돌며 난다 / up 똑바로 선다 */
  sprite?: "dir" | "spin" | "up";
}

const MAGIC: Comet = { trail: "comet", impact: "magicHit", head: 1, arc: 0.24, lift: 0.08 };
const BLADE: Comet = { trail: "bladeTrail", impact: "bladeHit", head: 0.55, arc: 0.05, lift: 0, sprite: "dir" };
const SOFT: Comet = { trail: "driftTrail", impact: "magicHit", head: 0.5, arc: 0.3, lift: 0.1, sprite: "spin" };
const FORCE: Comet = { trail: "forceTrail", impact: "forceHit", head: 1.15, arc: 0.04, lift: 0 };

const COMETS: Record<string, Partial<Comet> & { base?: Comet }> = {
  blaze: { trail: "fireTrail", impact: "blast" },
  flame: { trail: "fireTrail", impact: "blast" },
  rocket: { trail: "exhaust", impact: "blast", arc: 0.3, lift: 0.12 },
  volt: { trail: "voltTrail", impact: "voltHit", arc: 0.1 },
  lightning: { trail: "voltTrail", impact: "voltHit", arc: 0.06 },
  beam: { base: FORCE },
  fist: { base: FORCE, sprite: "dir" },
  foot: { base: FORCE, sprite: "dir" },
  dagger: { base: BLADE },
  sword: { base: BLADE },
  spear: { base: BLADE },
  trident: { base: BLADE },
  arrow: { base: BLADE },
  scythe: { base: BLADE, sprite: "spin" },
  thrust: { base: BLADE, sprite: undefined },
  cut: { base: BLADE, sprite: undefined },
  arc: { base: BLADE, sprite: "dir" },
  sweep: { base: BLADE, sprite: "dir" },
  crescent_moon: { base: BLADE, sprite: "spin" },
  claws: { base: BLADE, sprite: undefined },
  fangs: { base: BLADE, sprite: "dir" },
  thorns: { base: BLADE, sprite: undefined },
  shards: { base: BLADE, sprite: undefined },
  gear: { trail: "metalTrail", impact: "bladeHit", head: 0.5, arc: 0.16, sprite: "spin" },
  feather: { base: SOFT, sprite: "dir" },
  petals: { base: SOFT },
  rose: { base: SOFT },
  card: { base: SOFT, impact: "bladeHit", arc: 0.12 },
  note: { base: SOFT, sprite: "up" },
  butterfly: { base: SOFT, sprite: "dir" },
  bird: { base: SOFT, sprite: "up" },
  cat: { base: SOFT, sprite: "up" },
  rabbit: { base: SOFT, sprite: "up" },
  snowflake: { base: SOFT, trail: "frostTrail", impact: "frostHit" },
  spider: { base: SOFT, trail: "venomTrail", sprite: "dir", arc: 0.14, lift: 0 },
  web: { base: SOFT, trail: "venomTrail" },
  droplet: { trail: "bloodTrail", impact: "bloodHit", head: 0.55, arc: 0.2 },
  splash: { trail: "bloodTrail", impact: "bloodHit", head: 0.6 },
  taiji: { sprite: "spin" },
  star5: { sprite: "spin" },
  skull: { sprite: "up" },
  lantern: { sprite: "up" },
};

export function cometOf(name: string): Comet {
  const found = COMETS[name];
  if (!found) return MAGIC;
  const { base, ...rest } = found;
  return { ...(base ?? MAGIC), ...rest };
}
