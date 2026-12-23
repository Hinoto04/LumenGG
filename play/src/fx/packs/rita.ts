import { act, art, cross, cut, drop, flurry, glint, grab, hit, kick, type Opt, p, punch, seal, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 리타: 금빛 별 */
const WHITE: [number, number, number] = [255, 255, 255];
const GOLD: [number, number, number] = [255, 215, 110];
const PALE: [number, number, number] = [190, 215, 255];

const HOLY: [number, number, number] = [150, 195, 255];
const LEAF: [number, number, number] = [120, 255, 160];
const RED: [number, number, number] = [255, 60, 80];
/** 별빛 축복 */
const bless = (o: Opt = {}) => [seal("seal", { size: 2, ...o }), glint({ size: 1.8, t: 80, ...(o.at ? { at: o.at } : {}) })];
/** 성스러운 빛기둥 */
const heaven = (o: Opt = {}) => art("beam", { aim: false, size: 4.6, y: -1.5, stretch: 0.7, wipe: "down", reveal: 0.15, ms: 560, fade: 0.4, ...o });

export default definePack({
  character: "리타",
  theme: { hue: 46, color: [255, 215, 90] },
  base: {
    attack: [glint({ size: 2.2 }), p("starlight", 0.5)],
    hand: [slash(35), glint({ size: 1.5, t: 50 })],
    foot: [kick(-20), glint({ size: 1.5, t: 50 })],
    heavy: [seal("seal", { size: 2.6, alpha: 0.7 })],
    guard: [...wall(), glint({ at: "self", size: 1.5 })],
    dodge: [...sway(1), glint({ at: "self", size: 1.4 })],
    deflected: [glint({ at: "mid", size: 1.3 })],
    ability: bless({ at: "self", size: 1.6 }),
    place: bless({ at: "self", size: 1.7 }),
    extra: [glint({ size: 1.8 }), p("starlight", 0.4)],
  },
  presets: {
    /** 별똥별 꼬리: 금빛 별가루 */
    stardust: [
      { shape: "glow", count: 1, speed: [2, 8], life: [0.25, 0.45], size: [1.2, 1.8], sizeEnd: [0.2, 0.4], colors: [[WHITE, GOLD]], drag: 3 },
      { shape: "star", count: 1, speed: [4, 14], life: [0.4, 0.8], size: [0.5, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, GOLD], [WHITE, [200, 220, 255]]], g: 10, drag: 2, spin: 3 },
    ],
    /** 별똥별이 떨어진 자리 */
    starHit: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [6, 7], sizeEnd: [16, 18], colors: [[WHITE, GOLD]], alpha: 0.95 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.35, 0.4], size: [2, 2], sizeEnd: [16, 18], colors: [[WHITE, GOLD]], alpha: 0.8 },
      { shape: "star", count: 12, speed: [30, 80], life: [0.4, 0.8], size: [0.8, 1.5], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD], [WHITE, PALE]], drag: 2.6, spin: 4 },
      { shape: "spark", count: 16, speed: [50, 120], life: [0.2, 0.4], size: [0.25, 0.45], colors: [[WHITE, GOLD]], g: 50, drag: 3, trail: 0.04 },
    ],
    /** 별빛 반짝임 */
    starlight: [
      { shape: "star", count: 16, speed: [16, 50], life: [0.6, 1.1], size: [1, 2], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD], [WHITE, PALE]], drag: 2.4, spin: 3, jitter: 2 },
      { shape: "glow", count: 12, speed: [6, 24], life: [0.6, 1.1], size: [0.5, 1], sizeEnd: [0.1, 0.2], colors: [[[255, 250, 220], GOLD]], g: -12, drag: 2, wobble: 0.6, jitter: 3 },
    ],
    /** 가디언: 금빛 방패 고리 */
    legionGuardian: [
      { shape: "ring", count: 2, speed: [0, 0], life: [0.5, 0.6], size: [3, 4], sizeEnd: [18, 22], colors: [[WHITE, GOLD]], alpha: 0.85, stagger: 0.15 },
      { shape: "glow", count: 18, speed: [14, 40], life: [0.6, 1], size: [0.5, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, GOLD]], drag: 2, implode: true },
      { shape: "star", count: 8, speed: [20, 50], life: [0.5, 0.8], size: [1, 1.6], sizeEnd: [0.2, 0.3], colors: [[WHITE, GOLD]], drag: 2.4, spin: 3 },
    ],
    /** 어쌔신: 붉은 낫날 자국과 검은 연기 */
    legionAssassin: [
      { shape: "spark", count: 16, speed: [90, 170], life: [0.15, 0.3], size: [0.35, 0.55], colors: [[WHITE, [255, 60, 80]]], drag: 4, trail: 0.12, angle: 35, spread: 10 },
      { shape: "spark", count: 16, speed: [90, 170], life: [0.15, 0.3], size: [0.35, 0.55], colors: [[WHITE, [255, 60, 80]]], drag: 4, trail: 0.12, angle: 145, spread: 10 },
      { shape: "smoke", count: 8, speed: [8, 20], life: [0.8, 1.2], size: [2.4, 3], sizeEnd: [5, 6], colors: [[[60, 20, 30], [15, 5, 10]]], drag: 1.6, alpha: 0.5 },
    ],
    /** 팔라딘: 위로 솟는 성스러운 빛과 깃털 */
    legionPaladin: [
      { shape: "glow", count: 22, speed: [30, 70], life: [0.5, 0.9], size: [0.6, 1.1], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 240, 180]]], drag: 1.6, angle: -90, spread: 20, jitter: 3 },
      { shape: "feather", count: 8, speed: [12, 30], life: [1.2, 1.8], size: [1, 1.5], colors: [[WHITE, [255, 236, 190]]], g: 10, drag: 2, spin: 2, wobble: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [18, 20], colors: [[WHITE, [255, 236, 170]]], alpha: 0.8 },
    ],
  },
  cards: {
    "CB01-AT-029": E.on(hit("스텔라 엣지", slash(-35, { size: 2.8 }), art("star5", { aim: false, size: 0.7, n: 5, gap: 40, scatter: [1.6, 1.1], spin: 120, ms: 620 })), { n1: E.cast("star5", E.discard(2), E.gainFp(4, { t: 860, size: 0.55 }, "star5")) }),
    "CB01-AT-030": E.on(hit("주영교격", ...grab({ size: 2.1 }), heaven({ t: 120 }), ...smash({ size: 2, t: 140 })), { n1: E.cast(["beam", HOLY], E.paced({ c: HOLY })), n2: E.cast("burst", ...E.state("assassin", E.gainFp(1)), ...E.noState("assassin", E.loseFp(2))) }),
    "CB02-AT-036": E.on(hit("몰아치는 규율", flurry(6, { c: HOLY }), slash(-20, { size: 2.9, t: 240 })), { n2: E.cast(["arc", HOLY], E.discard(1), E.noGet(false, 480), E.bind("rivalHand", { t: 520, c: GOLD })) }),
    "CRS-AT-046": E.on(act("셀레셜 워드", { any: [...bless({ at: "self", size: 1.9 }), p("holy", 0.6, { at: "self" })] }), { n1: [heaven({ at: "self", size: 3.6, y: -0.9, ms: 1000, c: HOLY }), E.me("wing", { size: 1.3, x: 0.65, wipe: "out", ms: 960 }), E.me("wing", { size: 1.3, x: -0.65, flip: true, wipe: "out", ms: 960 }), ...E.mend("self", { t: 260 })], n2: [seal("seal", { at: "self", size: 1.8 }), ...E.gainFp(4, { size: 0.55 }, "star5")], n3: [E.me("feather", { size: 0.7, n: 6, gap: 40, fan: 320, scatter: [1.4, 1.1], drift: [0, -0.6], spin: 60, ms: 860, t: 200 }), ...E.breaking({ c: HOLY })] }, { healed: [heaven({ at: "target", size: 3.6, y: -1.1, ms: 760, c: HOLY }), ...E.mend("target", { t: 120, size: 2.1 }), p("holy", 0.8, { at: "target", t: 120 })] }),
    "CRS-AT-047": E.on(hit("허영제압", cut(50, { c: RED }), ...punch({ size: 1.5, t: 40 })), { n1: E.cast(["cut", RED], E.discard(1), E.verdict("battle", { c: RED }), E.noGet(false, 560)) }),
    "CRS-AT-048": E.on(act("트라이얼 슬래시", { hit: [slash(45, { size: 2.5 }), cut(-45, { t: 70, flip: true, c: HOLY })], counter: [...cross({ size: 1 }), glint({ size: 2.2, t: 110 })] }), { n1: E.cast("arc", E.fetch("list", "hand", 1)), n2: E.cast(["cut", GOLD], E.discard(1), E.up("battle", { t: 560, c: GOLD })) }),
    "CRS-AT-049": E.on(act("성운의 일격", { hit: [whirl({ size: 2.6, spin: 200, c: [150, 110, 255], ms: 760 }), ...smash({ size: 2, t: 60 })], clash: [glint({ at: "mid", size: 2.4 }), whirl({ at: "mid", size: 1.6, c: [150, 110, 255] })] }), { n1: E.cast("swirl", E.bind("rivalBattle", { c: GOLD }), E.spot("rivalBattle", "star", { size: 1.8, grow: [0.4, 1.1], ms: 460, t: 520 })), n2: E.cast(["shield", LEAF], E.discard(1), E.verdict("battle", { t: 480, c: LEAF })) }),
    "DFR-AT-026": E.on(hit("세이크리드 서클", seal("seal", { size: 3, spin: 110, ms: 1000 }), heaven({ t: 60, alpha: 0.8 })), { n1: E.cast("seal", E.spot("hand", "seal", { size: 2.2, spin: 60, wipe: "turn", ms: 820, t: 160 }), E.gainFp(6, { t: 820, size: 0.55 }, "star5")), n2: E.cast(["seal", HOLY], E.spot("list", "seal", { size: 1.7, spin: 60, wipe: "turn", ms: 760, t: 220 }), E.up("list", { t: 420, c: GOLD })) }),
    "DFR-AT-027": act("별빛의 아이", { ab: [...bless({ at: "self", size: 2 }), art("star5", { at: "self", aim: false, size: 0.5, n: 7, gap: 60, scatter: [2, 1.4], spin: 140, ms: 760 })] }),
    "LMI-AT-001": act("빛의 루멘", { ab: [heaven({ at: "self", size: 3.4, y: -0.7, ms: 900 }), art("wing", { at: "self", aim: false, size: 1.2, x: 0.6, wipe: "out", ms: 900 }), art("wing", { at: "self", aim: false, size: 1.2, x: -0.6, flip: true, wipe: "out", ms: 900 })] }),
    "LMI-AT-002": E.on(hit("암약요원", art("smoke", { aim: false, size: 1.9, ms: 620, c: [90, 40, 60], solid: 0.5 }), ...cross({ size: 0.8, c: RED })), { n1: E.cast(["dagger", RED], E.drainFp(3, { c: RED })), n2: E.cast("smoke", E.gainFp(1)) }),
    "LMI-AT-003": E.on(hit("트윙클 아스타리온", art("star5", { aim: false, size: 0.8, n: 6, gap: 40, scatter: [1.7, 1.2], spin: 160, ms: 620 }), glint({ size: 2.2 })), { n1: E.cast("star5", E.gainFp(1, { size: 0.7 }, "star5")), n2: E.cast("star", E.fetch("list", "hand", 1)) }),
    "LMI-AT-005": hit("이단처형", art("scythe", { size: 2.4, angle: -60, spin: 110, ms: 460, t: -160, fade: 0.6, c: RED }), slash(35, { size: 3, c: RED }), p("wound", 0.8, { t: 50 })),
    "LMI-AT-008": E.on(hit("약속된 승리를 위하여", heaven({ t: -60 }), drop("sword", { size: 2.4, angle: 180 }), ...smash({ size: 2.5, t: 20 }), p("holy", 0.8)), { n1: E.cast(["sword", GOLD], E.discard(2), E.surge("battle", { t: 480, c: GOLD }), E.undodgeable({ t: 560 }), E.gainFp(2, { t: 940 })), n2: E.cast(["sword", HOLY], E.fetch("list", "battle", 1)) }),
    "LMI-AT-010": E.on(act("나의 영혼은 성녀를 위해", { guard: [...wall({ size: 1.4 }), ...bless({ at: "self", size: 2 }), heaven({ at: "self", size: 3.4, y: -0.8 })] }), { n1: [seal("seal", { at: "self", size: 1.9 }), ...E.locked("list")], n2: [heaven({ at: "self", size: 3.4, y: -0.8, ms: 760 }), E.fly("list", "rivalHand", "sword", { size: 1.7, ms: 340, t: 760, ease: "in", c: HOLY }), E.spot("rivalHand", "reticle", { size: 2, grow: [1.6, 0.9], spin: 90, ms: 820, t: 180 }), E.spot("rivalHand", "star", { size: 2.2, grow: [0.4, 1.1], ms: 420, t: 760 })] }),
    "PMP-AT-041": E.on(hit("라이튼 오더", art("sword", { size: 1.5, x: -0.5, y: 0.7, drift: [0, -0.7], angle: 15, ease: "in", ms: 320, t: -200, fade: 0.8, c: HOLY }), art("sword", { size: 1.5, x: 0.5, y: 0.7, drift: [0, -0.7], angle: -15, ease: "in", ms: 320, t: -200, fade: 0.8, c: HOLY }), glint({ size: 1.8 })), { n1: E.cast("sword", E.fetch("list", "hand", 1)) }),
    "PMP-AT-042": E.on(hit("블레싱 윙크", p("charm", 0.8), art("star5", { aim: false, size: 1.2, spin: 72, grow: [0.4, 1.1], ms: 640 })), { n1: [p("charm", 0.7, { at: "self" }), E.travel("list", "hand", "star5"), E.onMove("list", "hand", E.spot("toZone", "star", { size: 1.7, grow: [0.4, 1.1], ms: 420, t: 480 })), ...E.locked("rivalList", { t: 420 })] }),
    "PMP-AT-043": E.on(hit("그랜드 레기온즈", ...[-0.9, -0.45, 0, 0.45, 0.9].map((x, i) => drop("sword", { size: 1.7, angle: 180, x, t: -270 + i * 55, c: i % 2 ? HOLY : [255, 215, 90] })), ...smash({ size: 2.4, t: 190 })), { n1: E.cast(["sword", GOLD], E.cardsTo("hand", "list", 4, { t: 520 }), E.spot("battle", "star", { size: 1.5, x: -0.5, y: -0.4, grow: [0.3, 1], ms: 520, t: 560, c: GOLD }), E.spot("battle", "star", { size: 1.5, x: 0.5, y: -0.4, grow: [0.3, 1], ms: 520, t: 650, c: LEAF }), E.spot("battle", "star", { size: 1.5, x: -0.5, y: 0.4, grow: [0.3, 1], ms: 520, t: 740, c: HOLY }), E.spot("battle", "star", { size: 1.5, x: 0.5, y: 0.4, grow: [0.3, 1], ms: 520, t: 830, c: RED }), E.travel("self", "hand", "star5", { c: GOLD })) }),
    "RFS-AT-041": E.on(hit("트리니티", slash(0, { size: 2.6 }), slash(120, { size: 2.6, t: 80, c: RED }), slash(-120, { size: 2.6, t: 160, c: LEAF }), glint({ size: 2, t: 220 })), { n1: E.cast("arc", E.paced(), E.fetch("list", "hand", 1, { t: 820 })) }),
    "LMI-AT-004": E.on({
      name: "블레이드 오브 상투스",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "starlight", y: 0.5, reach: 1.3, tilt: -0.3, density: 1.4, sweep: 200 }] },
    }, { n1: E.cast(["sword", HOLY], E.after(3), E.steady({ t: 560, c: HOLY })), n2: E.cast(["sword", GOLD], E.discard(1), E.combo("battle", { t: 420, c: GOLD })) }),
    "LMI-AT-009": E.on({
      name: "강철의 신앙",
      judged: { when: "landed", steps: [{ do: "burst", at: "self", preset: "legionGuardian", scale: 0.9 }] },
    }, { "n1-defense": E.cast(["shield", LEAF], E.gains("clash", { c: LEAF })), "n1-clash": E.cast(["shield", LEAF], E.soften({ c: LEAF })), n2: E.cast(["shield", GOLD], E.soften({ c: GOLD })) }),
    "LMI-AT-007": E.on({
      name: "흔들리지 않는 충성",
      judged: { when: "landed", steps: [{ do: "burst", at: "self", preset: "legionPaladin", scale: 0.8 }] },
    }, { n1: E.cast(["shield", LEAF], E.fetch("list", "hand", 1, { c: LEAF })), n2: E.cast(["shield", LEAF], E.discard(1), E.surge("battle", { t: 480, c: LEAF })) }),
    "CB01-AT-028": E.on({
      name: "별의 심판",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "missile", from: "sky", to: "target", count: 7, gap: 85, scatter: [1.6, 0.9], skew: [0.18, 0.3], ms: 420, arc: 0.04, lift: 0, hue: 46, scale: [0.8, 1.1], lastScale: 1.5, head: 0.8, trail: "stardust", impact: "starHit" },
        ],
      },
    }, { n1: [E.travel("self", "lumen", "star5"), E.onMove(null, "lumen", heaven({ at: "toZone", size: 4, y: -1.2, t: 160, ms: 820 })), E.onMove(null, "lumen", E.spot("toZone", "wing", { size: 1.3, x: 0.6, wipe: "out", ms: 760, t: 420 })), E.onMove(null, "lumen", E.spot("toZone", "wing", { size: 1.3, x: -0.6, flip: true, wipe: "out", ms: 760, t: 420 })), E.me("star5", { size: 0.6, n: 5, gap: 50, scatter: [1.7, 1.2], spin: 140, ms: 700 })], n2: [E.down("battle", { t: 180, c: GOLD })], n3: [E.me("star5", { size: 0.6, n: 6, gap: 40, scatter: [1.6, 1.4], drift: [0, 0.6], ms: 760, t: 260 }), ...E.breaking()] }),
    "CB02-AT-035": E.on({
      name: "슈팅스타",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [{ do: "missile", from: "sky", to: "target", skew: -0.3, ms: 420, arc: -0.05, lift: 0, hue: 46, scale: 1.2, head: 0.8, trail: "stardust", impact: "starHit" }],
      },
    }, { n1: E.cast("star5", E.fly("hand", "rivalHand", "star5", { size: 1.2, spin: 360, ms: 420, t: 760 }), E.spot("rivalHand", "reticle", { size: 1.9, grow: [1.6, 0.9], spin: 90, ms: 820, t: 180 })), n2: E.cast("star5", E.noGet(), E.gainFp(2, { t: 860, size: 0.55 }, "star5")), n3: E.cast("seal", E.bind("hand", { c: GOLD })) }),
    "LMI-AT-006": E.on({
      name: "스타라이트",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "burst", at: "target", preset: "starHit", scale: 0.8 },
          { do: "burst", at: "target", preset: "starlight" },
        ],
      },
    }, { n1: E.cast("star5", E.fetch("list", "hand", 1)), n2: E.cast("star5", E.discard(1), E.gainFp(3, { t: 860, size: 0.55 }, "star5")), n3: E.cast("star", E.fly("lumen", "battle", "star", { size: 1, t: 480 }), E.up("battle", { t: 500 })) }),
  },
  states: {
    guardian: { name: "가디언 축복", onset: [{ do: "burst", at: "self", preset: "legionGuardian" }] },
    assassin: { name: "어쌔신 축복", onset: [{ do: "burst", at: "self", preset: "legionAssassin" }] },
    paladin: { name: "팔라딘 축복", onset: [{ do: "burst", at: "self", preset: "legionPaladin" }] },
  },
});
