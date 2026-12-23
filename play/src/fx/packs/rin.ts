import { act, art, bite, blazeSpin, drop, dust, hit, kick, p, pierce, pillar, punch, slam, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 린: 불길과 용. 불씨 배경·불티는 아직 backdrops 코드 */
const WHITE: [number, number, number] = [255, 255, 255];
const FIRE_HOT: [number, number, number] = [255, 236, 170];
const FIRE: [number, number, number] = [255, 140, 40];
const FIRE_DEEP: [number, number, number] = [230, 40, 10];

const SUN: [number, number, number] = [255, 190, 60];
/** 나찰: 크게 타오르는 불길 */
const rakshasa = (size = 2.6, t = 0) => [blazeSpin({ size, t }), pillar({ size: size * 1.15, t: t + 40 }), p("explosion", 0.7, { t })];

export default definePack({
  character: "린",
  theme: { hue: 14, color: [255, 95, 25] },
  base: {
    attack: [blazeSpin({ size: 2 }), p("fire", 0.5)],
    hand: [...punch({ size: 1.6 }), blazeSpin({ size: 1.7, t: 40 })],
    foot: [kick(-20), blazeSpin({ size: 1.6, t: 50 })],
    heavy: [pillar({ size: 3, t: 40 })],
    guard: [...wall(), p("fire", 0.4, { at: "self" })],
    dodge: [...sway(1), p("ember", 0.6, { at: "self" })],
    deflected: [blazeSpin({ at: "mid", size: 1.1, ms: 420 })],
    ability: [blazeSpin({ at: "self", size: 1.6, ms: 820 })],
    place: [pillar({ at: "self", size: 1.8, y: -0.2 })],
    extra: [pillar({ size: 1.7 }), p("fire", 0.4)],
  },
  counters: { ember: [E.vanish("blaze", { size: 1.7, y: -0.3, c: FIRE })[0], p("ember", 0.5, { at: "fromZone" })] },
  presets: {
    /** 초염상룡권: 불기둥이 용처럼 솟구친다 */
    dragonFlame: [
      { shape: "fire", count: 40, speed: [60, 150], life: [0.45, 0.85], size: [1.8, 3], sizeEnd: [0.3, 0.6], colors: [[FIRE_HOT, FIRE_DEEP], [FIRE, FIRE_DEEP]], g: -60, drag: 1.6, angle: -90, spread: 18, jitter: 2, wobble: 0.6 },
      { shape: "spark", count: 30, speed: [80, 170], life: [0.4, 0.8], size: [0.3, 0.55], colors: [[WHITE, FIRE_HOT], [FIRE_HOT, FIRE]], g: -20, drag: 1.8, angle: -90, spread: 30, trail: 0.06 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [3, 3], sizeEnd: [22, 26], colors: [[FIRE_HOT, FIRE_DEEP]], alpha: 0.8 },
    ],
    /** 나찰대염격: 바닥을 쓸고 지나가는 불길 */
    blazeSweep: [
      { shape: "fire", count: 2, speed: [10, 30], life: [0.35, 0.6], size: [1.4, 2.2], sizeEnd: [0.3, 0.5], colors: [[FIRE_HOT, FIRE_DEEP]], g: -50, drag: 2, angle: -90, spread: 25, jitter: 1 },
      { shape: "glow", count: 1, speed: [10, 30], life: [0.5, 0.9], size: [0.25, 0.45], sizeEnd: [0.05, 0.1], colors: [[FIRE_HOT, FIRE]], g: -25, drag: 1.6, wobble: 0.6 },
    ],
  },
  cards: {
    "CB01-AT-031": E.on(hit("나찰폭염사왕", art("dragon", { aim: false, size: 2.9, y: 0.6, drift: [0, -0.9], wipe: "up", reveal: 0.3, ms: 900, t: -100 }), art("dragon", { aim: false, size: 2.3, x: 0.9, y: 0.5, flip: true, drift: [-0.3, -0.7], wipe: "up", reveal: 0.3, ms: 820, c: SUN }), ...rakshasa(3.2), ...smash({ size: 2.8, t: 60 })), { n1: [...E.drain("ember", "blaze", "battle", { size: 0.6, spin: 200, c: SUN }), blazeSpin({ at: "self", aim: false, size: 2.4, t: 420, ms: 700 }), pillar({ at: "battle", size: 2.8, t: 560 }), E.up("battle", { t: 600, size: 1.9, c: SUN })], n2: [blazeSpin({ at: "self", aim: false, size: 2.2, ms: 700 }), p("ember", 1, { at: "self", t: 200 }), ...E.breaking()] }),
    "CB01-AT-032": E.on(hit("나찰폭살극도", slash(-35, { size: 3.2, c: SUN }), ...rakshasa(2.7, 60)), { n1: E.cast(["blaze", FIRE], E.shatter("battle", 3, { c: FIRE }), E.steady({ t: 620, c: FIRE })), n2: E.cast(["shards", FIRE], E.gainFp(2, { c: FIRE }, "blaze")) }),
    "CB01-AT-033": E.on(hit("초신염성살", kick(-15, { size: 2.8 }), art("ring", { size: 2.8, grow: [0.3, 1.3], ms: 520, c: SUN }), ...smash({ size: 2.2, c: SUN, t: 50 })), { n1: E.cast(["sweep", FIRE], E.shatter("list", 2, { c: FIRE }), E.faster({ t: 560, c: FIRE })), n2: E.cast(["burst", FIRE], E.breaking({ c: FIRE }), E.earn(["blaze", FIRE], 2, "lumen", { t: 880 })) }),
    "CB02-AT-038": E.on(hit("나찰파쇄열권", art("fist", { size: 1.9, y: 1.2, drift: [0, -1.2], ease: "in", ms: 300, t: -240, fade: 0.9 }), ...smash({ size: 2.3 }), blazeSpin({ size: 2.2, t: 40 })), { n1: E.cast(["flame", FIRE], E.fly("break", "battle", "blaze", { size: 0.7, n: 3, gap: 80, t: 480, c: FIRE }), E.faster({ t: 480, c: FIRE })), n2: E.cast(["fist", FIRE], E.fetch("break", "battle", 2, { c: FIRE }), E.spot("battle", "blaze", { size: 2.3, y: -0.4, wipe: "up", ms: 620, t: 700, c: FIRE }), E.breaking({ c: FIRE })) }),
    "CB02-AT-039": E.on(hit("분쇄염각", drop("foot", { size: 1.5, angle: 180 }), ...slam({ size: 2.2 }), p("fire", 0.7)), { n1: E.cast(["foot", FIRE], E.shatter("hand", 2, { c: FIRE }), E.shatter("list", 2, { c: FIRE })) }),
    "CB03-AT-019": E.on(hit("초염나찰추", art("thrust", { aim: false, size: 3, y: -0.5, drift: [0, 0.5], angle: 180, stretch: 2, wipe: "up", trail: true, ms: 400 }), ...slam({ size: 2.3 }), pillar({ size: 2.6, t: 70 })), { n1: E.cast(["thrust", FIRE], E.fixSpeed(false, { c: FIRE })), n2: E.cast("shield", E.loseFp(5, { c: FIRE_DEEP })), n3: E.cast(["blaze", FIRE], E.fly("lumen", "portrait", "blaze", { size: 0.6, n: 7, gap: 55, scatter: [0.8, 0.4], ms: 420, t: 680, c: FIRE }), E.spot("portrait", "ring", { size: 1.6, grow: [0.3, 1.2], ms: 420, t: 720, c: FIRE })) }),
    "CB03-AT-020": E.on(hit("나찰홍련파", art("rose", { aim: false, size: 2.4, spin: 60, wipe: "out", ms: 860, c: [255, 50, 40] }), ...rakshasa(2.3, 60)), { n1: E.cast(["rose", FIRE], E.paced({ c: FIRE }), E.earn(["blaze", FIRE], 1), E.leave("hand", { t: 900 })), n2: E.cast(["rose", FIRE], E.fetch("break", "hand", 1, { c: FIRE })) }),
    "CRS-AT-001": E.on(hit("열첨각", pierce({ size: 2.4 }), p("fire", 0.5)), { n1: E.cast(["thrust", FIRE], E.fly("lumen", "self", "blaze", { size: 0.7, n: 5, gap: 45, scatter: [0.8, 0.3], ms: 320, t: 420, c: FIRE }), E.strike(["blaze", FIRE], 1, { size: 1.5 })) }),
    "CRS-AT-002": E.on(hit("극염옥", art("flame", { at: "self", to: "target", size: 0.9, spin: 400, ms: 280 }), blazeSpin({ size: 2.2 }), p("explosion", 0.5)), { n1: E.cast(["flame", FIRE], E.drain("ember", "blaze", "battle", { c: FIRE }), E.surge("battle", { t: 520, c: FIRE }), E.spot("battle", "blaze", { size: 2.4, y: -0.4, wipe: "up", ms: 620, t: 520, c: FIRE })), n2: E.cast(["flame", FIRE], E.breaking({ c: FIRE })), n3: E.cast(["shards", FIRE], E.earn(["blaze", FIRE], 1)) }),
    "CRS-AT-003": E.on(hit("옥천각", kick(-25, { size: 2.5 }), pillar({ size: 2, t: 40 })), { n1: E.cast(["blaze", FIRE], E.earn(["blaze", FIRE], 1)) }),
    "CRS-AT-004": E.on(hit("천열구", kick(170, { size: 2.3 }), art("crack", { size: 2, wipe: "out", reveal: 0.2, ms: 700, c: SUN }), p("fire", 0.6, { t: 40 })), { n1: E.cast(["crack", FIRE], E.shatter("list", 1, { c: FIRE })), n2: E.cast(["burst", FIRE], E.shatter("hand", 1, { c: FIRE }), E.earn(["blaze", FIRE], 1, "lumen", { t: 820 })) }),
    "CRS-AT-005": E.on(hit("대차륜퇴", whirl({ size: 2.8, spin: 560, ms: 680 }), art("ring", { size: 2.4, grow: [0.6, 1.1], ms: 520, c: SUN })), { n1: E.cast(["swirl", FIRE], E.faster({ c: FIRE })), n2: E.cast(["swirl", FIRE], E.earn(["blaze", FIRE], 1), E.shatter("hand", 1, { t: 860, c: FIRE })) }),
    "CRS-AT-006": E.on(hit("작열대선풍", whirl({ size: 3.1, spin: 640, ms: 860 }), blazeSpin({ size: 2.6, ms: 820 }), p("fire", 0.8)), { n1: E.cast(["swirl", FIRE], E.shatter("hand", 1, { c: FIRE })), n2: E.cast(["flame", FIRE], E.breaking({ c: FIRE }), E.earn(["blaze", FIRE], 1, "lumen", { t: 880 })) }),
    "CRS-AT-007": E.on(hit("초성각", kick(0, { size: 2.7 }), art("star5", { aim: false, size: 1.7, spin: 72, ms: 620, c: SUN, t: 40 }), p("fire", 0.6, { t: 40 })), { n1: E.cast(["star5", SUN], E.faster({ c: SUN }), E.gains("dodge", { t: 620, c: FIRE })), n2: E.cast(["sweep", FIRE], E.earn(["blaze", FIRE], 1)) }),
    "CRS-AT-008": E.on(act("염아명경쇄", { hit: [...bite({ size: 1.3 }), kick(-20, { size: 2.6, t: 30 }), p("fire", 0.7, { t: 40 })], dodge: [blazeSpin({ at: "self", size: 1.7 }), ...sway(1)] }), { n1: E.cast(["fangs", FIRE], E.earn(["blaze", FIRE], 1)) }),
    "CRS-AT-010": E.on(hit("나찰극염옥", blazeSpin({ size: 3.2, spin: 300, ms: 860 }), art("moon", { aim: false, size: 2.3, grow: [0.4, 1.1], ms: 700, c: SUN, alpha: 0.7 }), p("explosion", 0.9)), { n1: E.cast(["moon", FIRE], E.fly("break", "battle", "blaze", { size: 0.7, n: 5, gap: 60, scatter: [0.7, 0.4], ms: 420, t: 500, c: FIRE_DEEP }), E.surge("battle", { t: 540, c: FIRE })), n2: E.cast(["flame", FIRE_DEEP], E.breaking({ c: FIRE_DEEP })) }),
    "DFR-AT-030": act("무간초열", { ab: [...[-0.6, 0, 0.6].map((x, i) => art("blaze", { at: "self", aim: false, size: 2.1, x, y: -0.2, wipe: "up", ms: 900, t: i * 90 })), art("dark_seal", { at: "self", aim: false, size: 1.8, spin: 60, wipe: "turn", ms: 1000 })] }),
    "PMP-AT-045": E.on(act("크라우칭 스타트", { any: [art("lines", { at: "self", size: 2.3, ms: 460, alpha: 0.7 }), pillar({ at: "self", size: 1.8, y: 0 }), dust({ at: "self", size: 1.8, y: 0.5 })] }), { n1: [E.shatter("hand", 1, { c: SUN }), E.onMove("hand", "break", E.spot("fromZone", "blaze", { size: 1.9, y: -0.3, wipe: "up", ms: 620 })), ...E.catching("blaze", { size: 1.2, spin: 200 }), pillar({ at: "rivalHand", size: 2, t: 740 })] }),
    "RFS-AT-044": act("한 줌의 불꽃", { any: [pillar({ at: "self", size: 1.6, y: -0.2, ms: 860 }), p("ember", 0.9, { at: "self" })], ab: [pillar({ at: "self", size: 1.8, y: -0.1, ms: 900 }), p("ember", 0.9, { at: "self" })] }),
    "PMP-AT-044": E.on({
      name: "초염상룡권",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "fire" }, { do: "burst", at: "target", preset: "dragonFlame", scale: 1.2, dy: 0.2 }] },
    }, { n1: E.cast(["dragon", FIRE], E.shatter("list", 2, { c: FIRE }), E.earn(["blaze", FIRE], 2, "lumen", { t: 860 })), n2: E.cast(["dragon", FIRE], E.paced({ c: FIRE })) }),
    "CB04-AT-024": E.on({
      name: "폭염천뢰",
      // 불꽃 번개: 주황 번개가 꽂히고 터진다
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 22, scale: 1.1, ms: 420 }, { do: "burst", at: "target", preset: "blast", scale: 1.3 }] },
    }, { n1: E.cast(["lightning", SUN], E.paced({ c: SUN }), E.earn(["blaze", FIRE], 3), E.breaking({ c: FIRE })), n2: E.cast(["volt", SUN], E.earn(["blaze", FIRE], 1)) }),
    "CRS-AT-009": E.on({
      name: "나찰대염격",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "blazeSweep", y: 0.85, reach: 1.3, tilt: 0, density: 1.6, sweep: 220 }] },
    }, { n1: E.cast(["burst", FIRE_DEEP], E.earn(["blaze", FIRE], 2)), n2: E.cast(["flame", FIRE_DEEP], E.link({ c: FIRE })) }),
  },
});
