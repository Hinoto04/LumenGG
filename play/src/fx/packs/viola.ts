import { act, art, cross, cut, glint, grab, hit, icon, kick, type Opt, p, pierce, punch, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 비올라: 꽃잎과 회전(발레). 블랙 다트·니들 스파이크·매혹은 아직 코드(cardFx.ts, CharmSmoke) */
const WHITE: [number, number, number] = [255, 255, 255];

const PINK: [number, number, number] = [255, 90, 200];
const PURE: [number, number, number] = [225, 225, 255];
/** 발레 리본이 휘감는다 */
const ribbon = (size = 2.3, o: Opt = {}) => art("swirl", { size, spin: 260, grow: [0.6, 1.1], wipe: "turn", reveal: 0.4, ms: 640, ...o });
/** 그림자 바늘이 바닥에서 솟는다 */
const needles = (size = 2, t = 0) => art("thorns", { aim: false, size, y: -0.15, wipe: "up", reveal: 0.2, ms: 640, fade: 0.5, t });

export default definePack({
  character: "비올라",
  theme: { hue: 285, color: [205, 90, 255] },
  base: {
    attack: [ribbon(2), p("curse", 0.5)],
    hand: [slash(40), ribbon(1.6, { alpha: 0.7, t: 40 })],
    foot: [kick(-20), ribbon(1.6, { alpha: 0.6, t: 50 })],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.6 })],
    guard: [...wall(), ribbon(1.5, { at: "self", alpha: 0.6 })],
    dodge: [ribbon(1.8, { at: "self" }), ...sway(1)],
    deflected: [ribbon(1.1, { at: "mid", ms: 420 })],
    ability: [ribbon(1.7, { at: "self", ms: 820 }), art("rose", { at: "self", aim: false, size: 0.9, spin: 40, ms: 760, c: PINK })],
    place: [ribbon(1.8, { at: "self", ms: 820 })],
    extra: [needles(1.5), p("curse", 0.4)],
  },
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
  // 등불이 꺼지며 연기가 오른다
  counters: { hidden_bond: [...E.vanish("star", { c: PINK, drift: [0, 0] }), art("smoke", { at: "fromZone", aim: false, size: 1.3, y: -0.5, drift: [0, -0.7], grow: [0.4, 1.1], ms: 760, t: 120, alpha: 0.6, fade: 0.4, c: PINK })] },
  cards: {
    "AWL-AT-042": E.on(hit("니들 스파이크", needles(2.4), p("curse", 0.6)), { n1: E.cast("thorns", E.unblockable()) }),
    "AWL-AT-043": E.on(hit("포르티시모", ...smash({ size: 2.1 }), art("soundwave", { aim: false, size: 2.3, spin: 60, grow: [0.5, 1.2], ms: 620, c: PINK })), { n1: E.cast("soundwave", E.paced(), E.spot("battle", "crack", { size: 1.7, wipe: "out", ms: 640, t: 640, alpha: 0.7 })) }),
    "AWL-AT-044": E.on(hit("그랑 크레센도", ...[1.3, 2, 2.8].map((size, i) => art("ring", { size, grow: [0.5, 1.2], ms: 460, t: i * 90 })), kick(-10, { size: 2.9, t: 90 }), ribbon(2.7, { c: PINK, t: 120 })), { n1: E.cast(["swirl", PINK], E.fetch("list", "hand", 1, { t: 780 })) }),
    "AWL-SP-003": act("매혹", { ab: [icon("eye", { at: "self", size: 1.4, c: PINK, ms: 800 }), p("charm", 0.8, { at: "self" })] }),
    "CB01-AT-020": act("팜므파탈", { ab: [art("rose", { at: "self", aim: false, size: 1.7, spin: 50, wipe: "out", ms: 1000, c: [255, 40, 110] }), ribbon(2, { at: "self", ms: 900 })] }),
    "CB01-AT-021": E.on(hit("그랑 파 드 되", ...grab({ size: 2.1 }), ribbon(2.4, { t: 90 }), ribbon(2.4, { t: 90, flip: true, spin: -260, c: PINK })), { n1: E.cast(["swirl", PINK], E.combo("battle", { t: 480 })) }),
    "CB02-AT-026": E.on(hit("템포 드 두", kick(165, { size: 2.3 }), kick(-165, { size: 2.3, c: PINK, t: 110, flip: true })), { n1: E.cast(["sweep", PINK], E.link({ c: PINK })), n2: E.cast("sweep", E.steady()) }),
    "CRS-AT-037": E.on(hit("디베르티스망", ribbon(3, { spin: 420, ms: 800 }), kick(0, { size: 2.7 }), art("petals", { aim: false, size: 2.4, spin: 120, ms: 860, c: PINK, t: 60 })), { n1: E.cast(["petals", PINK], E.spot("lumen", "lantern", { size: 1, n: 3, gap: 80, scatter: [0.9, 0.1], ms: 700, t: 100, c: PINK }), E.fetch("list", "battle", 1)), n2: E.cast(["swirl", PINK], E.link({ c: PINK }), E.finish()) }),
    "DFR-AT-020": E.on(hit("엔드리스 발라레", ribbon(3.2, { spin: 700, ms: 1000 }), ribbon(2.4, { spin: -600, flip: true, ms: 900, c: PINK, t: 60 }), kick(170, { size: 2.6 }), glint({ size: 2, t: 160 })), { n1: [ribbon(2.3, { at: "self", aim: false, ms: 860 }), E.me("rose", { size: 1.3, spin: 60, grow: [1.1, 0.7], ms: 960, fade: 0.35, c: PINK }), E.me("petals", { size: 1.9, y: 0.1, drift: [0, 0.6], ms: 900, t: 220, c: PINK }), E.shatter("hand", 1, { c: PINK }), E.shatter("list", 1, { c: PINK }), E.shatter("side", 1, { c: PINK })], n2: [ribbon(3.2, { at: "battle", aim: false, spin: 700, ms: 1000 }), ribbon(2.4, { at: "rivalBattle", aim: false, spin: -600, flip: true, ms: 900, c: PINK, t: 80 }), E.cardsTo("list", "hand", 3, { t: 640, c: PINK }), ...E.redo(640)] }),
    "LMI-AT-032": E.on(act("블랑 아다지오", { hit: [art("feather", { aim: false, size: 0.9, n: 7, gap: 35, fan: 330, scatter: [1.5, 1], spin: 60, ms: 900, c: PURE }), kick(170, { size: 2.6, c: PURE }), p("feather", 0.6)], clash: [ribbon(1.7, { at: "mid", c: PURE }), p("feather", 0.5, { at: "self" })] }), { n1: E.cast(["feather", PURE], E.verdict("battle", { c: PURE })), n2: E.cast(["feather", PURE], E.combo("battle", { c: PURE })) }),
    "LMI-AT-033": E.on(act("쏜 알레그로", { hit: [kick(20, { size: 2.3, c: PURE }), needles(1.7, 40)], counter: [kick(20, { size: 2.7, c: PURE }), needles(2.5, 40), glint({ t: 100, c: PURE })] }), { n1: E.cast("thorns", E.up()), n2: E.cast(["star", PINK], E.gainFp(1, { size: 0.8, c: PINK }, "lantern")) }),
    "PMP-AT-029": E.on(hit("메르헨 아라베스크", kick(150, { size: 2.6, c: PINK }), art("bloom_seal", { aim: false, size: 2.2, spin: 60, wipe: "turn", ms: 760 })), { n1: E.cast(["bloom_seal", PINK], E.faster({ c: PINK }), E.up("battle", { t: 560 })) }),
    "ST6-001": E.on(act("쉐도우 컷", { hit: [cut(40, { c: [150, 50, 220] }), art("smoke", { aim: false, size: 1.9, ms: 620, c: [90, 40, 130], solid: 0.6 })], counter: [...cross({ size: 0.95 }), needles(1.9, 80)] }), { n1: E.cast("cut", E.up()) }),
    "ST6-002": E.on(hit("스피어 주테", pierce({ size: 2.7 }), ribbon(1.7, { alpha: 0.7, t: 40 })), { n1: E.cast("thrust", E.gains("dodge")) }),
    "ST6-003": E.on(hit("플리에 셰이드", art("smoke", { aim: false, size: 2.4, y: 0.2, ms: 760, c: [110, 50, 160], solid: 0.5 }), needles(1.9, 50)), { n1: E.cast("smoke", E.breaking(), E.fetch("list", "hand", 1, { t: 780 })) }),
    "ST6-004": E.on(hit("블랙 다트", ...[-0.4, 0, 0.4].map((x, i) => art("thrust", { x, size: 2, y: 0.4, drift: [0, -0.4], wipe: "up", trail: true, ms: 300, t: i * 55 })), p("curse", 0.6)), { n1: E.cast("thrust", E.zeroFp("portrait"), E.unblockable()) }),
    "ST6-005": E.on(hit("배드 캐쳐", ...grab({ size: 2.2 }), needles(2.2, 90)), { n1: E.cast("thorns", E.fetch("list", "hand", 1, { t: 780 })), n2: E.cast("thorns") }),
    "ST6-008": hit("레그 돌", kick(-30, { size: 2.6 }), kick(30, { size: 2.6, c: PINK, t: 90, flip: true }), art("lines", { size: 2.6, grow: [1.3, 0.7], ms: 420, alpha: 0.5 })),
    "ST6-009": E.on(hit("페인 프리즌", needles(2.7), art("thorns", { aim: false, size: 2.4, y: 0.2, angle: 180, wipe: "up", reveal: 0.2, ms: 640, t: 60, c: PINK }), art("ring", { size: 2.6, grow: [1.2, 0.8], ms: 620 })), { "fp-advantage-damage": E.cast("thorns", E.surge()), "fp-not-advantage-speed": E.cast("thorns", E.faster()) }),
    "ST6-010": E.on(act("쉐프레파라시옹", { clash: [ribbon(1.9, { at: "self" }), ...wall(), glint({ at: "mid" })] }), { n1: [ribbon(2.1, { at: "rivalBattle", aim: false, t: 180, ms: 760 }), E.down("rivalBattle", { t: 420 }), ribbon(1.9, { at: "self", aim: false, spin: -260, flip: true, c: PINK }), E.spot("battle", "star", { size: 1.9, grow: [0.4, 1.1], ms: 460, t: 620 })], n2: [E.me("petals", { size: 1.9, spin: 40, ms: 700, c: PINK }), E.cardsTo("self", "list", 1, { t: 660, c: PINK })] }),
    "UNC-AT-036": E.on(act("씬 녹턴", { dodge: [art("crescent_moon", { at: "self", aim: false, size: 1.7, ms: 860, c: PURE }), art("smoke", { at: "self", aim: false, size: 1.8, ms: 700, c: [110, 60, 170], alpha: 0.5 })] }), { n1: [E.me("crescent_moon", { size: 1.9, spin: 40, ms: 860, c: PURE }), E.shatter("hand", 1, { c: PURE }), E.shatter("list", 1, { c: PURE }), ribbon(2.6, { at: "rivalHand", aim: false, t: 560, ms: 700, c: PURE }), E.spot("rivalHand", "star", { size: 1.9, grow: [0.4, 1.1], ms: 420, t: 760 })] }),
    "UNC-AT-037": E.on(act("나이트메어 주테", { hit: [art("smoke", { aim: false, size: 2.8, ms: 800, c: [90, 30, 130], solid: 0.6 }), pierce({ size: 3 }), kick(0, { size: 2.6, c: PINK, t: 50 })], dodge: [ribbon(1.8, { at: "self", c: PINK })] }), { n1: E.cast("smoke", E.spot("list", "lantern", { size: 1.2, grow: [0.5, 1.05], ms: 620, t: 120, c: PINK }), E.catching("thorns"), E.breaking({ c: PINK })) }),
    "UNC-AT-038": E.on(hit("퀵 악센트", ...punch({ size: 1.3, ms: 260 }), art("soundwave", { aim: false, size: 1.6, spin: 90, grow: [0.5, 1.2], ms: 460, c: PINK })), { n1: E.cast("soundwave", E.paced()), n2: E.cast(["soundwave", PINK], E.paced({ c: PINK }), E.earn(["lantern", PINK], 1, "lumen"), E.up("battle", { t: 620 })) }),
    "ST6-006": E.on({
      name: "푸에테 앙 루멘",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "pirouette" }] },
    }, { n1: E.cast("swirl", E.gains("clash"), E.combo("battle", { t: 560 })), n2: E.cast("swirl", E.paced()) }),
    "ST6-007": E.on({
      name: "아리나 바트망",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "petalStorm", scale: 1.1 }] },
    }, { n1: E.cast("sweep", E.paced(), E.steady({ t: 520 })) }),
    "RFS-AT-035": E.on({
      name: "프렐류드",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "notes", scale: 0.8, hue: 285 }] },
    }, { n1: E.cast(["petals", PINK], E.cardsTo("hand", "side", 2, { t: 480, c: PINK }), E.cardsTo("side", "hand", 2, { t: 940, ms: 420 })), n2: E.cast("petals", E.bind("list")) }),
  },
});
