import { act, art, glint, grab, hit, kick, type Opt, punch, slam, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 미녕이: 분홍 반짝임과 달빛 */
const WHITE: [number, number, number] = [255, 255, 255];

const MOON: [number, number, number] = [225, 232, 255];
const PINK: [number, number, number] = [255, 130, 215];
const crescent = (size = 2, o: Opt = {}) => art("crescent_moon", { aim: false, size, spin: 50, grow: [0.5, 1.1], ms: 700, c: MOON, ...o });
const stars = (n = 5, o: Opt = {}) => art("star5", { aim: false, size: 0.55, n, gap: 40, scatter: [1.6, 1.1], spin: 150, ms: 660, c: PINK, ...o });

export default definePack({
  character: "미녕이",
  theme: { hue: 222, color: [160, 195, 255] },
  base: {
    attack: [slash(35, { c: MOON }), stars(3)],
    hand: [...punch({ size: 1.5 }), crescent(1.6, { t: 40 })],
    foot: [kick(-20), crescent(1.5, { t: 40 })],
    heavy: [art("moon", { aim: false, size: 2.4, grow: [0.6, 1.1], ms: 700, alpha: 0.5, c: MOON })],
    guard: [...wall(), stars(3, { at: "self" })],
    dodge: [...sway(1), stars(3, { at: "self" })],
    deflected: [glint({ at: "mid", size: 1.2, c: MOON })],
    ability: [crescent(1.6, { at: "self", ms: 860 }), stars(4, { at: "self", size: 0.4 })],
    place: [crescent(1.7, { at: "self", ms: 860 })],
    extra: [stars(3), ...punch({ size: 1.1 })],
  },
  presets: {
    /** 콩콩러시: 분홍 하트가 통통 튄다 */
    heartPop: [
      { shape: "heart", count: 12, speed: [30, 70], life: [0.6, 1], size: [1, 1.6], sizeEnd: [0.4, 0.6], colors: [[[255, 220, 240], [255, 90, 170]], [[255, 240, 200], [255, 170, 80]]], g: 40, drag: 2, wobble: 0.5 },
      { shape: "star", count: 8, speed: [30, 70], life: [0.4, 0.7], size: [0.7, 1.1], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 180, 220]]], drag: 2.6, spin: 3 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.16, 0.18], size: [4, 4], sizeEnd: [10, 11], colors: [[WHITE, [255, 130, 200]]], alpha: 0.8 },
    ],
    /** 하이텐션(미녕이): 분홍·금빛 반짝임이 깜박인다(계속 뿜는다) */
    tension: [
      { shape: "star", count: 1, speed: [2, 8], life: [0.5, 0.9], size: [0.7, 1.3], sizeEnd: [0.1, 0.2], colors: [[WHITE, [255, 120, 190]], [WHITE, [255, 210, 110]]], g: -8, drag: 2, spin: 2 },
    ],
    /** 하이텐션이 켜짐 */
    tensionBurst: [
      { shape: "star", count: 22, speed: [20, 60], life: [0.6, 1.1], size: [1, 1.9], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 120, 190]], [WHITE, [255, 210, 110]]], drag: 2.4, spin: 3 },
      { shape: "heart", count: 8, speed: [12, 32], life: [0.8, 1.3], size: [0.8, 1.3], sizeEnd: [0.4, 0.6], colors: [[[255, 230, 245], [255, 90, 170]]], g: -14, drag: 2, wobble: 0.6 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.4, 0.45], size: [2, 2], sizeEnd: [20, 22], colors: [[WHITE, [255, 130, 200]]], alpha: 0.7 },
    ],
    /** 달빛 화살 꼬리(미녕이) */
    moonTrail: [
      { shape: "glow", count: 1, speed: [1, 5], life: [0.2, 0.35], size: [1, 1.5], sizeEnd: [0.2, 0.4], colors: [[WHITE, [140, 190, 255]]], drag: 3 },
      { shape: "spark", count: 1, speed: [6, 18], life: [0.25, 0.45], size: [0.15, 0.28], colors: [[WHITE, [170, 210, 255]]], drag: 2.5, trail: 0.05, alpha: 0.8 },
    ],
    /** 달빛 화살이 꽂힌 자리 */
    moonHit: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [5, 6], sizeEnd: [13, 14], colors: [[WHITE, [140, 190, 255]]], alpha: 0.95 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.32, 0.36], size: [2, 2], sizeEnd: [13, 14], colors: [[WHITE, [150, 200, 255]]], alpha: 0.8 },
      { shape: "star", count: 8, speed: [24, 60], life: [0.4, 0.7], size: [0.7, 1.2], sizeEnd: [0.1, 0.2], colors: [[WHITE, [170, 205, 255]], [WHITE, [255, 200, 225]]], drag: 2.6, spin: 3 },
    ],
  },
  cards: {
    "CB03-AT-001": E.on(hit("달의 권능", art("moon", { aim: false, size: 3.6, y: -0.3, grow: [0.6, 1.05], ms: 1100, fade: 0.6, alpha: 0.8, c: MOON, t: -200 }), art("beam", { aim: false, size: 5, y: -1.6, stretch: 0.9, wipe: "down", ms: 640, c: MOON }), ...smash({ size: 2.8, c: MOON, t: 60 }), stars(8, { t: 80 })), { n1: [E.me("crescent_moon", { size: 1.8, spin: 40, ms: 760, c: MOON }), E.spot("rivalBattle", "moon", { size: 2.8, y: -0.3, grow: [0.5, 1.05], ms: 960, t: 160, fade: 0.65, alpha: 0.8, c: MOON }), ...E.bounce(520, { c: MOON })], n2: [...[0, 1, 2].map((i) => E.me("crescent_moon", { size: 0.75, x: (i - 1) * 0.65, y: 0.3, grow: [0.4, 1], ms: 760 - i * 60, t: i * 110, c: PINK })), E.up("battle", { t: 420, c: MOON })], n3: [E.me("star5", { size: 0.6, n: 6, gap: 40, scatter: [1.6, 1.4], ms: 700, t: 240, c: PINK }), ...E.breaking({ c: MOON }), ...E.noCatch(420)] }),
    "CB03-AT-003": E.on(hit("달빛펀치", ...punch({ size: 1.6, c: MOON }), crescent(2)), { n1: E.cast(["crescent_moon", MOON], E.catching("fist", { c: MOON })) }),
    "CB03-AT-004": E.on(hit("달빛차기", kick(165, { size: 2.5, c: MOON }), crescent(1.8, { t: 40 })), { n1: E.cast(["sweep", MOON], E.verdict("battle", { c: MOON })) }),
    "CB03-AT-005": E.on(hit("트리플 배러지", ...[[-0.45, 0.1], [0.45, 0], [0, -0.1]].flatMap(([x, y], i) => punch({ size: 1.4, x, y, t: i * 80, c: i === 2 ? PINK : MOON })), stars(4, { t: 160 })), { n1: E.cast(["star5", PINK], E.gains("dodge", { c: PINK }), E.verdict("battle", { t: 560, c: PINK })) }),
    "CB03-AT-008": E.on(act("달빛암바", { hit: [...grab({ size: 1.9, c: MOON }), crescent(2.3, { t: 90 }), ...slam({ size: 1.7, t: 150 })], dodge: [crescent(1.6, { at: "self" }), ...sway(-1)] }), { n1: E.cast(["crescent_moon", MOON], E.finish({ c: MOON })) }),
    "CB03-AT-010": E.on(act("드롭킥!", { hit: [art("foot", { size: 1.2, x: -0.25, y: 1.1, drift: [0, -1.1], ease: "in", ms: 280, t: -220, fade: 0.9, c: PINK }), art("foot", { size: 1.2, x: 0.25, y: 1.1, drift: [0, -1.1], flip: true, ease: "in", ms: 280, t: -220, fade: 0.9, c: PINK }), ...smash({ size: 2.1, c: PINK }), stars(5, { t: 60 })], dodge: [art("thrust", { at: "self", aim: false, size: 2.1, drift: [0, -0.5], wipe: "up", trail: true, ms: 440 }), stars(3, { at: "self" })] }), { n1: E.cast(["foot", PINK], E.up("battle", { c: PINK })), n2: E.cast(["star5", PINK], E.gainFp(5, { size: 0.55, c: PINK }, "star5")) }),
    "CB03-AT-012": E.on(hit("달빛광휘", art("moon", { aim: false, size: 2.6, grow: [0.4, 1.1], ms: 860, c: MOON, alpha: 0.7 }), glint({ size: 3.4, c: MOON, ms: 620 }), art("lines", { size: 3.4, ms: 420, alpha: 0.6, c: MOON })), { n1: E.cast(["moon", MOON], E.laterFp(5, { c: MOON })) }),
    "CB03-AT-013": E.on(act("티배깅 도발", { any: [stars(5, { at: "self", c: [255, 215, 80] }), art("ring", { at: "self", aim: false, size: 1.6, y: 0.2, grow: [0.4, 1.2], ms: 420, c: PINK }), art("ring", { at: "self", aim: false, size: 1.6, y: 0.2, grow: [0.4, 1.2], ms: 420, c: PINK, t: 180 })] }), { n1: [...[0, 180, 360].map((t) => E.me("ring", { size: 1.7, y: 0.35, stretch: 1.3, grow: [0.4, 1.2], ms: 340, t, c: PINK })), E.me("star5", { size: 0.7, n: 4, gap: 60, scatter: [1.7, 1], spin: 200, ms: 620, c: [255, 215, 80] }), E.cardsTo("battle", "hand", 1, { t: 660, c: PINK }), E.cardsTo("rivalBattle", "rivalHand", 1, { t: 660, c: PINK }), ...E.redo(640), E.spot("rivalHand", "lines", { size: 2.2, ms: 520, t: 700, alpha: 0.7, c: [255, 70, 60] })] }),
    "CB03-AT-009": E.on({
      name: "콩콩러시",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "heartPop" }, { do: "burst", at: "target", preset: "heartPop", scale: 0.7, t: 140 }] },
    }, { n1: E.cast(["fist", PINK], E.verdict("battle", { c: PINK })), n2: E.cast(["fist", PINK], E.paced({ c: PINK }), E.combo("battle", { t: 520, c: PINK })) }),
    "CB03-AT-007": E.on({
      name: "네메시스",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "sky", to: "target", skew: 0.2, ms: 420, arc: 0.04, lift: 0, hue: 215, scale: 1.4, head: 0.9, trail: "moonTrail", impact: "moonHit" }] },
    }, { n1: E.cast(["star", PINK], E.unblockable(), E.fixSpeed(true, { t: 420, c: PINK }), E.up("battle", { t: 760, c: PINK })) }),
    "CB03-AT-011": E.on({
      name: "달빛밟기",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "moonHit", scale: 1.2 }, { do: "burst", at: "target", preset: "heartPop", scale: 0.6, t: 100 }] },
    }, { n1: E.cast(["foot", MOON], E.link({ c: MOON }), E.steady({ t: 560, c: PINK })) }),
    "CB03-AT-006": E.on({
      name: "달빛화살",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [{ do: "missile", from: "self", to: "target", ms: 340, arc: 0.06, lift: 0.04, hue: 215, head: 0.65, trail: "moonTrail", impact: "moonHit" }],
      },
    }, { n1: E.cast(["arrow", MOON], E.fetch("list", "hand", 1, { c: MOON })), n2: E.cast(["arrow", MOON], E.paced({ c: MOON }), E.down("battle", { t: 520, size: 1.9 })) }),
    "CB03-AT-002": E.on({
      name: "너 내가 찍었어",
      // 상대 루멘 존으로 옮겨진 그 카드 가운데에 작게 도장을 찍는다
      moved: { to: "lumen", crossSide: true, afterLanding: true, steps: [{ do: "stamp", name: "minyeong_mark", at: "self", ratio: 0.55, className: "is-stamp" }] },
    }, { n1: E.cast(["star5", PINK], E.leave("rivalLumen", { c: PINK }), E.gainFp(5, { t: 900, size: 0.55, c: PINK }, "star5"), E.noCatch(480)), n2: E.cast(["star5", PINK], E.spot("lumen", "ring", { size: 1.8, grow: [0.4, 1.3], ms: 460, t: 220, c: PINK }), E.spot("rivalLumen", "ring", { size: 1.8, grow: [0.4, 1.3], ms: 460, t: 220, c: PINK })) }),
  },
  states: {
    high_tension: {
      name: "하이텐션",
      onset: [{ do: "burst", at: "self", preset: "tensionBurst" }],
      aura: [
        { preset: "tension", rate: 5, where: "field" },
        { preset: "tension", rate: 5, where: "edge" },
      ],
    },
  },
});
