/**
 * 빛 그림(fx_*.webp)을 어떻게 살아 있게 보일지. 그림 한 장을 그대로 띄우지 않고
 * 그림 + 그 모양을 이루는 빛 알갱이(anim/art.ts의 dust) + 떨어져 나가는 파티클(anim/particles.ts)로 그린다.
 *
 * 날아가는 그림은 그림 대신 미사일과 같은 엔진(particles.ts의 missile)으로 쏜다: 머리의 빛, 꼬리, 착탄.
 */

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
}

/** 불·베기·폭발처럼 형체가 없는 기운: 그림이 일렁이고 불티가 튄다 */
const ENERGY: Look = { ink: 1, blur: 0, warp: 0.05, dust: 0.55, gather: 0, scatter: 0.5, rise: 0.12 };
/** 사물·기호: 빛 알갱이가 모여 모양을 이뤘다가 흩어진다 */
const FORM: Look = { ink: 0.42, blur: 0.85, warp: 0.012, dust: 1, gather: 0.5, scatter: 0.42, rise: 0.18 };
/** 생성한 그림: 또렷이 보이고 알갱이는 거든다 */
const PAINTED: Look = { ink: 1, blur: 0, warp: 0.014, dust: 0.6, gather: 0.25, scatter: 0.4, rise: 0.15 };

/** 생성한 그림으로 바꾼 이름(scripts/import_fx_images.py가 넣는다) */
export const PAINTED_ART = new Set<string>([]);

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
  if (PAINTED_ART.has(name)) return { ...PAINTED, ...(energy?.shed ? { shed: energy.shed } : { shed: ["mote", 6] }) };
  return energy ? { ...ENERGY, ...energy } : { ...FORM, shed: ["mote", 6] };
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
