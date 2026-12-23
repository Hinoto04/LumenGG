import { act, art, cut, drop, dust, hit, icon, kick, type Opt, pierce, punch, shot, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 이오몽: 눈바람 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

const SNOW: [number, number, number] = [235, 242, 255];
const COMIC: [number, number, number] = [255, 215, 80];
/** 오목눈이가 날아가 부딪힌다 */
const birds = (n = 1, o: Opt = {}) => shot("bird", { size: 0.9, angle: 90, n, gap: 70, scatter: [1, 0.7], ms: 280, c: SNOW, ...o });
const fluff = (n = 5, o: Opt = {}) => art("feather", { aim: false, size: 0.7, n, gap: 35, fan: 320, scatter: [1.3, 0.9], spin: 70, ms: 860, c: SNOW, ...o });

export default definePack({
  character: "이오몽",
  theme: { hue: 225, color: [170, 190, 255] },
  base: {
    attack: [birds(1), fluff(4)],
    hand: [...punch({ size: 1.5 }), fluff(3, { t: 40 })],
    foot: [kick(-20), fluff(3, { t: 40 })],
    heavy: [art("wing", { aim: false, size: 1.9, x: 0.8, wipe: "out", ms: 700, alpha: 0.7 }), art("wing", { aim: false, size: 1.9, x: -0.8, flip: true, wipe: "out", ms: 700, alpha: 0.7 })],
    guard: [...wall(), icon("bird", { at: "self", size: 1, c: SNOW })],
    dodge: [...sway(1), fluff(4, { at: "self" })],
    deflected: [fluff(3, { at: "mid", size: 0.5 })],
    ability: [icon("bird", { at: "self", size: 1.2, c: SNOW }), fluff(5, { at: "self", size: 0.55 })],
    place: [icon("bird", { at: "self", size: 1.2, c: SNOW }), fluff(5, { at: "self", size: 0.55 })],
    extra: [birds(1), ...punch({ size: 1.1, c: COMIC })],
  },
  presets: {
    /** 오몽! 갈!!!: 눈바람이 둥글게 터진다 */
    gustBurst: [
      { shape: "ring", count: 2, speed: [0, 0], life: [0.4, 0.55], size: [3, 3], sizeEnd: [22, 28], colors: [[WHITE, [170, 220, 255]]], alpha: 0.75, stagger: 0.1 },
      { shape: "flake", count: 26, speed: [30, 90], life: [0.7, 1.2], size: [0.5, 0.9], colors: [[WHITE, ICE]], g: 10, drag: 2.2, spin: 3, wobble: 0.8 },
      { shape: "smoke", count: 8, speed: [20, 50], life: [0.5, 0.9], size: [2, 3], sizeEnd: [5, 7], colors: [[[235, 245, 255], [160, 190, 230]]], drag: 2.2, alpha: 0.3 },
    ],
    /** 설풍비무(이오몽): 눈바람 한 줄기(along으로 뿌린다) */
    gust: [
      { shape: "flake", count: 1, speed: [40, 90], life: [0.5, 0.9], size: [0.5, 1], colors: [[WHITE, ICE]], drag: 1.6, spin: 4, wobble: 0.6, spread: 24, jitter: 3 },
      { shape: "spark", count: 1, speed: [70, 130], life: [0.2, 0.4], size: [0.2, 0.32], colors: [[WHITE, [180, 230, 255]]], drag: 2.4, trail: 0.08, spread: 10, jitter: 3, alpha: 0.85 },
      { shape: "smoke", count: 1, speed: [20, 40], life: [0.5, 0.8], size: [1.6, 2.4], sizeEnd: [4, 5], colors: [[[230, 245, 255], [160, 200, 240]]], drag: 2, jitter: 3, alpha: 0.2 },
    ],
  },
  cards: {
    "CB02-AT-003": E.on(hit("손날치기", cut(70, { size: 0.85 }), fluff(3, { t: 40 })), { n1: E.cast("cut", E.paced()) }),
    "CB02-AT-004": E.on(hit("손돌바람", whirl({ size: 2.3, spin: 360 }), fluff(6)), { n1: E.cast("swirl", E.laterFp(1, {}, "feather")) }),
    "CB02-AT-005": E.on(hit("하단차기", kick(170, { size: 2.4 }), dust({ y: 0.4 }), fluff(3, { t: 50 })), { n1: E.cast("sweep", E.paced(), E.verdict("battle", { t: 560 })) }),
    "CB02-AT-006": E.on(hit("태선비격", ...punch({ size: 1.8 }), pierce({ size: 2.4, t: -20 }), fluff(4, { t: 50 })), { n1: E.cast("foot", E.combo(), E.fly("battle", "side", "feather", { size: 0.8, n: 3, gap: 70, t: 940 })) }),
    "CB02-AT-009": E.on(act("오목눈이! 폭격!", { hit: [...[-0.7, 0.6, 0].map((x, i) => drop("bird", { size: 1, x, t: -270 + i * 90, c: SNOW })), ...punch({ size: 1.6, x: -0.5, c: COMIC }), ...punch({ size: 1.6, x: 0.5, c: COMIC, t: 90 }), ...smash({ size: 2.2, c: COMIC, t: 180 })], clash: [icon("bird", { at: "mid", size: 1.1, c: SNOW }), ...punch({ at: "mid", size: 1.6, c: COMIC })] }), { n1: E.cast(["bird", SNOW], E.catching("bird", { c: SNOW })) }),
    "CB02-AT-010": E.on(hit("바둑눈이 집합!", birds(6, { size: 0.7 }), kick(165, { size: 2.3, t: 60 }), fluff(6, { t: 80 })), { n1: E.cast(["bird", SNOW], E.breaking({ c: SNOW, alpha: 0.7 }), E.spot("list", "bird", { size: 1.1, y: 0.2, drift: [0, -0.6], ms: 620, t: 220, c: SNOW }), E.catching("bird", { c: SNOW, t: 860 })) }),
    "CB02-AT-012": E.on(act("프렌즈 실드", { guard: [...wall({ size: 1.3 }), icon("bird", { at: "self", size: 0.9, x: -0.75, c: SNOW }), icon("bird", { at: "self", size: 0.9, x: 0.75, flip: true, c: SNOW, t: 80 })], clash: [...wall({ size: 1.2 }), icon("bird", { at: "mid", size: 1.1, c: SNOW })] }), { n1: [E.fly("hand", "battle", "bird", { size: 0.9, n: 2, gap: 120, scatter: [0.8, 0.2], ms: 360, t: 480, c: SNOW }), E.spot("battle", "shield", { size: 1.9, grow: [0.7, 1.05], ms: 620, t: 500, c: ICE }), fluff(5, { at: "battle", t: 520 })], n2: [icon("bird", { at: "self", size: 1.2, c: SNOW, alpha: 0.65 }), E.down("rivalBattle", { c: ICE }), fluff(5, { at: "rivalBattle", t: 380 })], n3: [E.fly("self", "list", "bird", { size: 0.9, ms: 480, t: 560, c: SNOW }), ...E.locked("list", { t: 520 })] }),
    "CB02-AT-011": E.on({
      name: "오몽! 갈!!!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "gustBurst", scale: 1.2 }] },
    }, { n1: E.cast(["soundwave", COMIC], E.shatter("list", 1, { c: COMIC }), E.up("battle", { t: 620, c: COMIC })) }),
    "CB02-AT-008": {
      name: "오목눈이! 돌진!",
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", ms: 280, arc: 0.03, lift: 0.02, hue: 200, head: 0.7, trail: "gust", impact: "gustBurst" }] },
    },
    "CB01-AT-001": E.on({
      name: "진•오몽!! 킥!!",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "gust", y: 0.6, reach: 1.5, tilt: 0.1, density: 2.4, sweep: 240 }, { do: "burst", at: "target", preset: "gustBurst", scale: 1.5, t: 80 }] },
    }, { n1: [icon("bird", { at: "self", size: 1.2, c: SNOW, alpha: 0.65 }), E.fly("self", "portrait", "feather", { size: 0.6, n: 4, gap: 80, scatter: [0.6, 0.4], spin: 200, ms: 520, t: 720, c: SNOW }), E.spot("portrait", "star5", { size: 1.2, ms: 620, t: 640, c: COMIC })], n2: [E.me("bird", { size: 1.2, ms: 560, c: SNOW, alpha: 0.65 }), E.spot("battle", "swirl", { size: 2.4, spin: 320, wipe: "turn", ms: 760, t: 240, c: ICE }), E.spot("battle", "sweep", { size: 2, angle: 90, x: 0.3, drift: [0.4, 0], wipe: "right", trail: true, ms: 460, t: 420, c: ICE })], n3: [fluff(6, { at: "self", t: 160 }), ...E.breaking({ c: SNOW })] }),
    "CB02-AT-007": {
      name: "설풍비무",
      // 발로 쓸어 차는 기술이라 돌진은 그대로 두고 눈바람만 함께 스친다
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "gust", t: -120, y: 0.72, reach: 1.2, tilt: 0.12, density: 1.6, sweep: 260 }] },
    },
  },
});
