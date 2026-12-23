import { act, art, beam, dust, glint, grab, hit, icon, kick, p, punch, rake, seal, shot, slam, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 니아: 넘치는 청록·분홍 에너지 */
const WHITE: [number, number, number] = [255, 255, 255];

/** 포구에서 터지는 불꽃 */
const FIRE: [number, number, number] = [255, 140, 40];
const STEEL: [number, number, number] = [190, 205, 200];
/** 거대 기계 팔 라이·레피의 주먹이 날아와 꽂힌다 */
const armPunch = (size = 1.6, x = 0, t = 0) => [
  art("fist", { size, x, y: 1.3, drift: [-x * 0.6, -1.25], ease: "in", ms: 300, t: t - 230, fade: 0.9, c: STEEL }),
  ...punch({ size: size * 1.15, t }),
];

export default definePack({
  character: "니아",
  theme: { hue: 185, color: [150, 255, 60] },
  base: {
    attack: [...punch({ size: 1.8 }), p("metal", 0.6)],
    hand: armPunch(1.3),
    foot: [kick(-20)],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.7 })],
    guard: [...wall(), p("metal", 0.6, { at: "self" })],
    dodge: sway(1),
    deflected: [glint({ at: "mid", size: 1.2 }), p("metal", 0.5, { at: "mid" })],
    ability: [art("gear", { at: "self", aim: false, size: 1.5, spin: 120, ms: 760, alpha: 0.85 })],
    place: [art("gear", { at: "self", aim: false, size: 1.6, spin: 120, ms: 760 })],
    extra: punch({ size: 1.3, c: FIRE }),
  },
  presets: {
    /** 오버 리밋(니아): 넘치는 힘이 청록·분홍 조각과 불티로 터져 나온다(계속 뿜는다) */
    overload: [
      { shape: "spark", count: 1, speed: [40, 90], life: [0.2, 0.4], size: [0.2, 0.35], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], drag: 3, trail: 0.06 },
      { shape: "shard", count: 1, speed: [16, 40], life: [0.4, 0.7], size: [0.4, 0.7], colors: [[[200, 255, 255], [60, 200, 255]]], drag: 2, spin: 8, alpha: 0.8 },
    ],
    overloadBurst: [
      { shape: "ring", count: 3, speed: [0, 0], life: [0.4, 0.55], size: [2, 3], sizeEnd: [20, 26], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], alpha: 0.8, stagger: 0.18 },
      { shape: "spark", count: 36, speed: [60, 150], life: [0.25, 0.5], size: [0.25, 0.45], colors: [[WHITE, [80, 240, 255]], [WHITE, [255, 120, 210]]], drag: 3, trail: 0.06 },
      { shape: "shard", count: 14, speed: [30, 80], life: [0.5, 0.9], size: [0.6, 1.1], colors: [[[220, 255, 255], [60, 200, 255]]], drag: 2, spin: 10 },
    ],
  },
  cards: {
    "AWL-AT-013": E.on(hit("레피! 스크류!", art("swirl", { size: 2.2, spin: 520, ms: 560, wipe: "turn" }), ...armPunch(1.6)), { n1: E.cast("swirl", E.breaking(), E.threeOnly()), n2: E.cast("fist", E.link()) }),
    "AWL-AT-015": E.on(hit("라이! 레피! 캐논!", ...beam({ size: 0.95 }), ...smash({ size: 2.4, c: FIRE, t: 60 })), { n1: E.cast("burst", E.fetch("lumen", "list", 3)) }),
    "AWL-AT-016": E.on(act("헬프캐쳐", { hit: [...grab({ size: 2.1 })], dodge: sway(-1) }), { n1: E.cast("ring", E.fixSpeed(true)), n2: E.cast("fist", E.banish()) }),
    "AWL-AT-017": E.on(hit("니 부스팅", art("blaze", { size: 1.8, y: 1, ms: 380, t: -90, c: FIRE }), kick(0, { size: 2 }), ...punch({ size: 1.6, t: 50 })), { n1: E.cast(["blaze", FIRE], E.cardsTo("lumen", "list", 1)), n2: E.cast(["blaze", FIRE], E.cardsTo("lumen", "side", 1), E.spot("side", "gear", { size: 1.4, spin: 120, ms: 560, t: 620 })) }),
    "CB01-AT-006": act("슈퍼 퍼펙트 지니어스", { ab: [art("gear", { at: "self", aim: false, size: 2.1, spin: 160, ms: 900 }), art("gear", { at: "self", aim: false, size: 1.1, x: 0.75, y: -0.6, spin: -260, ms: 900 }), icon("cat", { at: "self", size: 1.2, t: 120 })] }),
    "CB01-AT-007": E.on(hit("데인저러스 캐치", ...grab({ size: 2.5 }), icon("cat", { size: 1.3, t: 90, c: [255, 210, 40] })), { n2: E.cast("cat", E.fetch("break", "side", 1)) }),
    "CB01-AT-008": E.on(hit("라이! 개틀링!", art("thrust", { at: "self", to: "target", size: 0.8, n: 7, gap: 45, scatter: [0.9, 0.7], ms: 150, c: FIRE }), art("burst", { size: 0.9, n: 7, gap: 45, t: -130, scatter: [1, 0.8], ms: 220, fade: 0.3, c: FIRE }), p("metal", 0.7, { t: 120 })), { n1: E.cast("thrust", E.fetch("list", "lumen", 3), E.up("battle", { t: 760 })), n2: E.cast("burst", E.fetch("lumen", "side", 3), E.breaking()) }),
    "CRS-AT-021": E.on(act("플루스 울트라!!", { any: [art("blaze", { at: "self", aim: false, size: 2.2, y: -0.4, wipe: "up", ms: 800 }), art("lines", { at: "self", size: 2.6, ms: 520, alpha: 0.7 })] }), { n1: [E.me("gear", { size: 1.7, spin: 180, ms: 700 }), E.travel("self", "lumen", "gear"), E.onMove(null, "lumen", E.spot("toZone", "blaze", { size: 1.8, y: -0.4, wipe: "up", ms: 620, t: 460 }))], n2: [...E.breaking(), E.spot("battle", "blaze", { size: 2.4, y: -0.4, wipe: "up", ms: 700, t: 420 }), E.up("battle", { t: 460 })] }),
    "DFR-AT-012": act("열역학 제2법칙", { ab: [art("flame", { at: "self", aim: false, size: 2.1, spin: 200, ms: 900, c: FIRE }), art("snowflake", { at: "self", aim: false, size: 1.5, spin: -90, ms: 900, c: 200 })] }),
    "LMI-AT-011": act("프로토콜: 익시드", { ab: [seal("reticle", { at: "self", size: 1.7, ms: 900 }), icon("cat", { at: "self", size: 0.9, t: 140 })] }),
    "LMI-AT-012": E.on(hit("라이! 레피! 러시!", ...armPunch(1.2, 0.5, -20), ...armPunch(1.2, -0.5, 70), ...armPunch(1.5, 0, 160)), { n1: E.cast("fist", E.fetch("list", "lumen", 1)), n3: E.cast(["gear", STEEL], E.spot("lumen", "gear", { size: 1.4, spin: 160, n: 3, gap: 80, scatter: [0.9, 0.1], ms: 620, t: 160 }), E.gainFp(2, {}, "gear")) }),
    "PMP-AT-013": E.on(hit("라이! 레피! 블래스트!", ...beam({ size: 0.6 }), art("burst", { size: 2.4, grow: [0.3, 1.1], ms: 520, c: FIRE, t: 50 }), p("explosion", 0.7, { t: 60 })), { n2: E.cast("beam", E.link()) }, { backlash: [E.jolt("target", { c: FIRE }), E.spot("target", "smoke", { size: 1.8, ms: 620, alpha: 0.6, c: STEEL })] }),
    "ST1-001": E.on(hit("랩 캐츠", kick(170, { size: 2.2 }), rake(150, { size: 1.6, t: 60 })), { n1: E.cast("claws", E.fetch("list", "lumen", 1)), n2: E.cast("claws", E.fetch("lumen", "list", 1)) }),
    "ST1-002": E.on(hit("캐츠 머핀즈", ...punch({ size: 1.5 }), icon("cat", { size: 1.1, t: 60 })), { n2: E.cast("cat", E.gainFp(2, { size: 0.6 }, "cat")) }),
    "ST1-004": act("스트로킹", { hit: [kick(180, { size: 2.6 }), dust({ y: 0.4 })], dodge: sway(-1) }),
    "ST1-005": E.on(act("라이! 촙!", { hit: [art("fist", { aim: false, size: 1.6, y: -1.3, drift: [0, 1.3], angle: 180, ease: "in", ms: 320, t: -240, fade: 0.9, c: STEEL }), slash(90, { size: 2.6 }), ...slam({ size: 1.9 })], clash: [...punch({ at: "mid", size: 1.8 }), p("metal", 0.9, { at: "mid" })] }), { n1: E.cast("arc", E.link()), n2: E.cast("fist", E.shatter("lumen", 1), E.fetch("list", "hand", 1, { t: 820 })) }),
    "ST1-006": E.on(hit("버스트 레이", ...beam({ size: 0.45 }), glint({ size: 2.2, t: 40 })), { n1: E.cast("beam", E.fixSpeed(), E.undodgeable()) }),
    "ST1-007": E.on(hit("라이! 레피! 봄버!", ...smash({ size: 2.6, c: FIRE }), p("explosion", 0.9), dust({ size: 3, t: 90 })), { n1: E.cast(["burst", FIRE], E.fetch("list", "battle", 1)), n2: E.cast(["burst", FIRE], E.steady()) }, { backlash: [E.jolt("target", { c: FIRE, size: 2 }), E.spot("target", "smoke", { size: 1.8, ms: 620, alpha: 0.6, c: STEEL })] }),
    "ST1-009": E.on(hit("라이! 레피! 로켓!", shot("rocket", { size: 1.5, ms: 300, n: 2, gap: 60, scatter: [0.7, 0.3], c: STEEL }), ...smash({ size: 3, c: FIRE, t: 20 }), p("explosion", 1.1, { t: 90 }), dust({ size: 3.2, t: 120 })), { n1: E.cast("rocket", E.giveFp(4)), n2: E.cast("rocket", E.after(3), E.down("battle", { t: 620 })), n3: E.cast(["burst", FIRE], E.breaking({ c: FIRE })) }),
    "ST1-010": E.on(act("니야아앙", { guard: [icon("cat", { at: "self", size: 1.5 }), ...wall()], any: [] }), { "guard-catch": [E.me("cat", { size: 1.4, grow: [0.5, 1.05], ms: 620 }), ...E.catching("cat"), E.spot("rivalHand", "claws", { size: 1.8, wipe: "down", trail: true, ms: 420, t: 740 })], "no-damage-catch": [E.me("cat", { size: 1.4, grow: [0.5, 1.05], ms: 620 }), ...E.catching("cat"), E.spot("rivalHand", "claws", { size: 1.8, flip: true, wipe: "down", trail: true, ms: 420, t: 740 })] }),
    "UNC-AT-011": E.on(hit("라이! 레피! 캐치!", art("fist", { x: 1.2, angle: -90, drift: [-0.75, 0], size: 1.4, ease: "in", ms: 320, t: -230, fade: 0.9, c: STEEL }), art("fist", { x: -1.2, angle: 90, flip: true, drift: [0.75, 0], size: 1.4, ease: "in", ms: 320, t: -230, fade: 0.9, c: STEEL }), ...smash({ size: 2 }), p("metal", 0.8)), { "n1-grab-negated": E.cast("fist", E.giveFp(2)), "n1-opponent-dodge": E.cast("smoke", E.giveFp(2)), n2: E.cast("fist", E.after(3)), n3: E.cast(["gear", STEEL], E.link()), n4: E.cast("burst", E.finish(), E.laterFp(1)) }),
    "UNC-AT-012": E.on(hit("레피! 드릴!", art("thrust", { size: 2.6, y: 0.4, drift: [0, -0.5], stretch: 1.8, wipe: "up", trail: true, ms: 520 }), whirl({ size: 1.9, spin: 720, ms: 620 }), p("metal", 0.9), p("metal", 0.6, { t: 140 })), { n1: E.cast(["gear", STEEL], E.fly("lumen", "battle", "gear", { size: 0.7, n: 5, gap: 70, spin: 240, t: 520 }), E.surge("battle", { t: 560 })), n2: E.cast("swirl", E.link()), n3: E.cast("thrust", E.onHit(E.fly("break", "rivalHand", "shards", { size: 0.9, n: 3, gap: 60, ms: 380, t: 0, ease: "in" }))) }),
    "UNC-AT-013": E.on(act("죄송합니다아아아앗!", { dodge: [...sway(1), dust({ at: "self", size: 2.2, x: -0.4 }), icon("cat", { at: "self", size: 1, t: 60 })] }), { n1: [E.me("droplet", { size: 0.5, n: 5, gap: 50, fan: 70, scatter: [1.9, 0.3], y: -0.75, drift: [0, 0.35], ms: 700, c: [120, 215, 255] }), ...E.gainFp(2)], n2: [E.me("cat", { size: 1.2, ms: 560, grow: [1.1, 0.8] }), ...E.breaking()] }),
    "ST1-008": E.on({
      name: "레피! 파이어!",
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", count: 3, gap: 80, ms: 300, arc: 0.08, lift: 0.03, hue: 185, scale: 0.8, head: 0.6, trail: "overload", impact: "overloadBurst" }] },
    }, { n1: E.cast(["flame", FIRE], E.gainFp(5, { c: FIRE })), n2: E.cast(["rocket", FIRE], E.link()) }),
    "ST1-003": E.on({
      name: "라이! 바운스!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "overloadBurst", scale: 0.6 }] },
    }, { n1: E.cast("burst", E.combo()), n2: E.cast("volt", E.link()) }),
  },
  states: {
    over_limit: {
      name: "오버 리밋",
      onset: [{ do: "burst", at: "self", preset: "overloadBurst" }],
      aura: [{ preset: "overload", rate: 34, where: "edge" }],
      arcs: { every: 2300, ms: 240, scale: 0.3, hues: [185, 320] },
    },
  },
});
