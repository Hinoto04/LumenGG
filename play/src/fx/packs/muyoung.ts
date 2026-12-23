import { act, art, cut, flurry, glint, grab, hit, icon, kick, type Opt, p, rake, shot, slash, state, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 무영: 깃털과 푸른 불 */
const WHITE: [number, number, number] = [255, 255, 255];

const SUNSET: [number, number, number] = [255, 145, 55];
const RED: [number, number, number] = [255, 55, 60];
/** 청염 */
const ghost = (size = 2, o: Opt = {}) => art("flame", { aim: false, size, spin: 140, grow: [0.5, 1.1], ms: 700, fade: 0.35, ...o });
const ink = (size = 2.2, o: Opt = {}) => whirl({ size, spin: 180, ms: 620, ...o });
const plumes = (n = 4, o: Opt = {}) => art("feather", { aim: false, size: 0.75, n, gap: 35, fan: 320, scatter: [1.4, 1], spin: 60, ms: 860, ...o });
/** 청염 상태면 푸른 불이 더해진다 */
const kindled = (t = 40) => state("blue_flame", ghost(1.9, { t, alpha: 0.8 }));

export default definePack({
  character: "무영",
  theme: { hue: 205, color: [60, 175, 255] },
  base: {
    attack: [slash(35), ...kindled()],
    hand: [slash(-35, { size: 2.6 }), ...kindled()],
    foot: [kick(-20), ...kindled()],
    heavy: [ink(2.7, { alpha: 0.7 })],
    guard: [...wall(), ink(1.6, { at: "self", alpha: 0.6 })],
    dodge: [ink(1.8, { at: "self" }), plumes(3, { at: "self" })],
    deflected: [cut(40, { at: "mid", size: 0.55 }), p("metal", 0.5, { at: "mid" })],
    ability: [ghost(1.5, { at: "self", ms: 860 })],
    place: [plumes(4, { at: "self", size: 0.6 })],
    extra: [cut(30, { size: 0.6 }), plumes(2)],
  },
  presets: {
    /** 해넘이: 저무는 해처럼 붉은 주황 불티가 비스듬히 스친다 */
    sunset: [
      { shape: "spark", count: 2, speed: [30, 80], life: [0.3, 0.55], size: [0.3, 0.5], colors: [[WHITE, [255, 150, 60]], [[255, 230, 180], [230, 60, 40]]], drag: 3, trail: 0.05, spread: 60 },
      { shape: "glow", count: 1, speed: [4, 12], life: [0.4, 0.7], size: [0.8, 1.3], sizeEnd: [0.1, 0.2], colors: [[[255, 220, 160], [230, 70, 40]]], drag: 2, g: -10 },
    ],
    /** 청염(무영): 차가운 푸른 도깨비불이 피어오른다(계속 뿜는다) */
    blueFlame: [
      { shape: "fire", count: 1, speed: [5, 10], life: [0.45, 0.8], size: [1.8, 2.6], sizeEnd: [0.3, 0.5], colors: [[[220, 250, 255], [40, 120, 255]], [[170, 230, 255], [20, 70, 200]]], g: -36, drag: 2.4, wobble: 0.4, angle: -90, spread: 16, jitter: 0.4 },
      { shape: "glow", count: 1, speed: [4, 10], life: [0.8, 1.4], size: [0.3, 0.5], sizeEnd: [0.1, 0.15], colors: [[WHITE, [90, 190, 255]]], g: -14, drag: 1.4, wobble: 0.8, alpha: 0.8 },
    ],
    /** 청염이 켜짐: 푸른 불길이 확 일고 까치 깃털이 흩어진다 */
    blueFlameBurst: [
      { shape: "fire", count: 26, speed: [16, 44], life: [0.4, 0.8], size: [1.6, 2.6], sizeEnd: [0.3, 0.5], colors: [[[220, 250, 255], [40, 120, 255]]], g: -40, drag: 2.4, angle: -90, spread: 70, jitter: 2 },
      { shape: "feather", count: 6, speed: [14, 34], life: [1.2, 1.8], size: [1, 1.5], colors: [[[235, 245, 255], [120, 170, 230]], [[60, 70, 95], [30, 34, 50]]], g: 14, drag: 2, spin: 3, wobble: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [20, 22], colors: [[WHITE, [70, 160, 255]]], alpha: 0.7 },
    ],
  },
  cards: {
    "CB03-AT-027": E.on(hit("귀화", ghost(2.8), slash(-25, { size: 2.9, t: 40 }), p("fire", 0.4, { hue: 205 })), { n1: E.cast("flame", E.bleed(3), E.gains("dodge", { t: 620 })), n2: E.cast("flame", E.fly("lumen", "self", "feather", { size: 0.8, n: 3, gap: 60, ms: 320, t: 380 }), E.laterFp(3, {}, "blaze")) }),
    "CB04-AT-030": E.on(act("낚아채기", { hit: [...grab({ size: 2 }), ink(1.9, { t: 60, alpha: 0.7 })], clash: [ink(1.6, { at: "mid" }), glint({ at: "mid" })] }), { n1: E.cast("swirl", E.fly("lumen", "portrait", "feather", { size: 0.7, n: 3, gap: 70, ms: 400, t: 620 }), E.spot("hand", "shield", { size: 2, grow: [0.75, 1.05], ms: 760, t: 320 }), E.soften({ t: 520 })) }),
    "CB04-AT-031": E.on(hit("까치발 걷기", kick(170, { size: 2.5 }), plumes(5), ...kindled()), { n1: E.cast("feather", E.fly("lumen", "battle", "feather", { size: 0.8, n: 4, gap: 60, ms: 380, t: 480 }), E.surge("battle", { t: 520 })), n2: E.cast("flame", E.cardsTo("lumen", "side", 2, { t: 520 }), E.fetch("list", "hand", 1, { t: 900 })) }),
    "DFR-AT-036": E.on(hit("푸른 연꽃", art("bloom_seal", { aim: false, size: 2, spin: 50, wipe: "out", ms: 820 }), cut(30, { t: 50 })), { n1: E.cast("bloom_seal", E.surge(), E.leave("hand", { t: 900 })) }),
    "DFR-AT-038": E.on(act("맞바람", { hit: [whirl({ size: 2.6, spin: 340 }), slash(30, { size: 2.4 })], clash: [whirl({ at: "mid", size: 1.9, spin: 340 }), p("wind", 0.6, { at: "mid" })] }), { n1: E.cast("swirl", E.spot("lumen", "star", { size: 1.6, grow: [0.4, 1.1], ms: 420, t: 120 }), E.catching("cut", { size: 1 })) }),
    "RFS-AT-002": E.on(hit("귀섬", cut(20, { size: 1, ms: 240 }), glint({ size: 1.6, ms: 300 }), plumes(3, { t: 30 })), { n2: E.cast("cut", E.leave("side"), E.gainFp(1, { t: 940 }, "feather")) }),
    "RFS-AT-003": E.on(hit("깃털세례", shot("feather", { size: 0.8, n: 6, gap: 40, scatter: [1.2, 0.9], ms: 220 }), plumes(6, { t: 40 })), { n2: E.cast("feather", E.fetch("side", "lumen", 1)) }),
    "RFS-AT-004": E.on(hit("혜성 베기", art("thrust", { aim: false, angle: 150, size: 3, y: -0.4, drift: [0.3, 0.4], stretch: 1.6, wipe: "up", trail: true, ms: 420 }), slash(150, { size: 2.6, t: 40 }), glint({ size: 1.5, t: 60 })), { n1: E.cast("thrust", E.fetch("side", "lumen", 1)) }),
    "RFS-AT-005": E.on(act("해풍 가르기", { hit: [slash(90, { size: 2.8, c: SUNSET }), ink(2.3, { alpha: 0.6 })], dodge: [ink(1.9, { at: "self", c: SUNSET }), ...sway(1)] }), { n1: E.cast("swirl", E.leave("list")), n2: E.cast("sweep", E.fly("self", "lumen", "arc", { size: 0.9, t: 560 }), E.up("lumen", { t: 560 })) }),
    "RFS-AT-007": E.on(hit("도깨비불", ...[-0.6, 0.6, 0].map((x, i) => ghost(1.3, { x, y: i === 2 ? -0.3 : 0.2, t: i * 80 })), slash(170, { size: 2.4 })), { n1: E.cast("flame", E.gainFp(3, { size: 0.6 }, "blaze")), n2: E.cast("flame", E.shatter("list", 1), E.up("battle", { t: 620 })) }),
    "RFS-AT-008": E.on(hit("맹금난격", rake(15, { size: 2.2, c: RED }), rake(-25, { size: 2.2, c: RED, t: 90, flip: true }), flurry(4, { c: RED, t: 60 }), plumes(5, { t: 80 })), { n1: E.cast("claws", E.gainFp(4, { size: 0.6 }, "blaze")), n2: E.cast("claws", E.fetch("side", "lumen", 2)) }),
    "RFS-AT-009": E.on(hit("섬영", cut(-25, { size: 1.15 }), cut(25, { size: 1.15, t: 60, flip: true }), art("smoke", { aim: false, size: 2, ms: 700, c: [30, 60, 110], solid: 0.5 }), ...kindled()), { n1: E.cast("flame", E.surge()), n2: E.cast("cut", E.paced(), E.up("lumen", { t: 560 })) }),
    "RFS-AT-011": E.on(hit("어스름", ink(3, { c: SUNSET, ms: 820 }), slash(-20, { size: 3.1, c: SUNSET, t: 40 }), art("smoke", { aim: false, size: 2.6, ms: 860, c: [50, 40, 90], solid: 0.5, t: 60 })), { n1: E.cast("arc", E.combo()), n2: E.cast("swirl", E.fetch("lumen", "battle", 2), E.surge("battle", { t: 700 })) }),
    "RFS-AT-012": E.on(act("어둑시니", { dodge: [art("smoke", { at: "self", aim: false, size: 2.2, ms: 860, c: [25, 45, 85], solid: 0.7 }), icon("eye", { at: "self", size: 1, t: 80 }), plumes(3, { at: "self" })] }), { n1: [E.me("smoke", { size: 2.2, ms: 860, c: [25, 45, 85], solid: 0.7 }), E.me("eye", { size: 1.1, ms: 620, t: 80, c: RED }), E.spot("rivalHand", "reticle", { size: 2, grow: [1.7, 0.9], spin: 90, ms: 820, t: 220 }), E.fly("lumen", "rivalHand", "sword", { size: 1.6, ms: 280, t: 760, ease: "in" }), E.spot("rivalHand", "arc", { size: 2.6, angle: 40, wipe: "right", trail: true, ms: 420, t: 760 })], n2: [E.me("smoke", { size: 2, ms: 700, c: [25, 45, 85], solid: 0.7 }), ...E.giveFp(4, { size: 0.6 }, "feather")] }),
    "CB03-AT-028": E.on({
      name: "벽귀난무",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "feather", scale: 1.4 }, { do: "burst", at: "target", preset: "blueFlameBurst", scale: 0.7, t: 80 }] },
    }, { n1: E.cast("flame", E.fly("lumen", "battle", "cut", { size: 0.8, n: 3, gap: 80, ms: 380, t: 480 }), E.up("lumen", { t: 420 }), E.become("flame", { t: 560 })) }),
    "RFS-AT-010": E.on({
      name: "해넘이",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "sunset", y: 0.45, reach: 1.4, tilt: -0.25, density: 2.2, sweep: 220 }] },
    }, { n1: E.cast(["moon", SUNSET], E.fly("self", "lumen", "arc", { size: 0.9, t: 560, c: SUNSET }), E.up("lumen", { t: 560, c: SUNSET })) }),
    "RFS-AT-006": E.on({
      name: "신출귀몰",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "feather" }] },
    }, { n1: E.cast("smoke", E.fly("self", "lumen", "blaze", { size: 0.8, t: 560 }), E.up("lumen", { t: 560 })) }),
    "DFR-AT-037": E.on({
      name: "폭우참",
      hit: { steps: [{ do: "projectile", name: "muyoung_feather", sparkHue: 200 }] },
    }, { n1: E.cast("feather", E.fly("lumen", "rivalHand", "feather", { size: 0.9, n: 5, gap: 80, scatter: [0.8, 0.5], ms: 380, t: 1020, ease: "in" })) }),
    "RFS-AT-001": E.on({
      name: "극검 -무영참-",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "stroke", name: "muyoung_slash", ms: 1200, angle: 0, height: 0.42 }] },
    }, { n1: [ink(2.2, { at: "self", aim: false }), E.fly("self", "lumen", "sword", { size: 1.1, n: 5, gap: 90, scatter: [1.4, 0.1], ms: 340, t: 640 }), E.spot("lumen", "blaze", { size: 1.9, spin: 120, ms: 620, t: 640 }), E.up("lumen", { t: 700 })], n2: [ghost(1.8, { at: "self" }), ...E.breaking(), E.fly("self", "lumen", "sword", { size: 1.1, n: 3, gap: 90, scatter: [1.2, 0.1], ms: 340, t: 820 })] }),
  },
  states: {
    blue_flame: {
      name: "청염",
      onset: [{ do: "burst", at: "self", preset: "blueFlameBurst" }],
      aura: [{ preset: "blueFlame", rate: 70, where: "lower" }],
    },
  },
});
