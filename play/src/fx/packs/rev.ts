import { act, art, cross, cut, drop, glint, grab, hit, icon, kick, type Opt, p, pierce, punch, rake, shot, slash, smash, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 레브: 검은 깃털과 보랏빛 그림자 */
const WHITE: [number, number, number] = [255, 255, 255];

const PALE: [number, number, number] = [225, 210, 255];
const CRIMSON: [number, number, number] = [255, 45, 85];
/** 검은 깃털 */
const plumes = (n = 5, o: Opt = {}) => art("feather", { aim: false, size: 0.8, n, gap: 35, fan: 320, scatter: [1.4, 1], spin: 70, ms: 860, ...o });
/** 단검이 날아가 박힌다 */
const daggers = (n = 1, o: Opt = {}) => shot("dagger", { size: 0.95, n, gap: 65, scatter: [0.9, 0.7], c: PALE, ...o });
const shade = (size = 2.2, o: Opt = {}) => art("smoke", { aim: false, size, spin: 40, ms: 760, c: [70, 30, 110], solid: 0.65, ...o });

export default definePack({
  character: "레브",
  theme: { hue: 270, color: [155, 75, 255] },
  base: {
    attack: [cut(35, { c: PALE }), plumes(3)],
    hand: [pierce({ size: 2.3, c: PALE }), plumes(3, { t: 40 })],
    foot: [kick(-20), plumes(3, { t: 40 })],
    heavy: [shade(2.6)],
    guard: [...wall(), plumes(3, { at: "self" })],
    dodge: [shade(1.8, { at: "self" }), plumes(4, { at: "self" })],
    deflected: [cut(35, { at: "mid", size: 0.5, c: PALE }), p("metal", 0.5, { at: "mid" })],
    ability: [shade(1.7, { at: "self" }), plumes(5, { at: "self", size: 0.6 })],
    place: [plumes(5, { at: "self", size: 0.65 })],
    extra: [daggers(1), cut(-30, { size: 0.55 })],
  },
  presets: {
    /** 크레센트: 초승달 모양으로 베고 지나가는 보랏빛 불티 */
    crescent: [
      { shape: "spark", count: 2, speed: [30, 90], life: [0.25, 0.5], size: [0.3, 0.5], colors: [[WHITE, [200, 150, 255]]], drag: 3.2, trail: 0.05, spread: 60 },
      { shape: "glow", count: 1, speed: [2, 8], life: [0.35, 0.6], size: [0.7, 1.2], sizeEnd: [0.1, 0.2], colors: [[[240, 220, 255], [120, 60, 200]]], drag: 2 },
      { shape: "feather", count: 1, speed: [8, 20], life: [0.8, 1.2], size: [0.7, 1.1], colors: [[[120, 98, 165], [40, 30, 64]]], g: 14, drag: 2, spin: 3, alpha: 0.85 },
    ],
    /** 언 쥬어: 단검이 남기는 짧은 보랏빛 꼬리 */
    daggerTrail: [
      { shape: "glow", count: 1, speed: [1, 4], life: [0.14, 0.24], size: [0.6, 0.9], sizeEnd: [0.1, 0.2], colors: [[WHITE, [170, 110, 255]]], drag: 4 },
    ],
    /** 암야(레브): 검은 깃털이 내려앉고 보랏빛 그림자가 피어오른다(계속 뿜는다) */
    night: [
      { shape: "feather", count: 1, speed: [4, 10], life: [2.2, 3.4], size: [0.9, 1.5], colors: [[[110, 90, 150], [45, 34, 70]]], g: 6, drag: 1.4, spin: 1.2, wobble: 1.2, alpha: 0.9, jitter: 1 },
      { shape: "smoke", count: 1, speed: [2, 6], life: [1.6, 2.4], size: [3, 4], sizeEnd: [7, 9], colors: [[[60, 30, 90], [15, 8, 25]]], g: -5, drag: 1, wobble: 1, alpha: 0.35 },
    ],
    /** 암야가 켜짐: 검은 깃털이 확 흩어지고 보랏빛 고리 */
    nightBurst: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.45, 0.5], size: [3, 3], sizeEnd: [24, 28], colors: [[[200, 160, 255], [90, 40, 160]]], alpha: 0.7 },
      { shape: "feather", count: 26, speed: [20, 60], life: [1, 1.8], size: [1, 1.8], colors: [[[120, 98, 165], [40, 30, 64]]], g: 24, drag: 2, spin: 4, wobble: 0.8, alpha: 0.95 },
      { shape: "smoke", count: 10, speed: [8, 22], life: [1, 1.6], size: [3, 4], sizeEnd: [8, 10], colors: [[[70, 35, 110], [15, 8, 25]]], drag: 1.6, alpha: 0.5 },
    ],
  },
  cards: {
    "AWL-AT-001": E.on(hit("퀵 알레", pierce({ size: 2.6, c: PALE }), glint({ size: 1.2, t: 40 })), { n1: E.cast("thrust", E.drainFp(1)), n2: E.cast("thrust", E.giveFp(3)) }),
    "AWL-AT-002": E.on(hit("새디스틱 힐", drop("foot", { size: 1.3, angle: 180, c: CRIMSON }), art("ring", { size: 1.7, grow: [0.3, 1.2], ms: 380 })), { n1: E.cast("foot", E.paced()) }),
    "AWL-AT-004": E.on(act("에페 코르보", { hit: [pierce({ size: 2.7, c: PALE }), plumes(6)], clash: [...cross({ at: "mid", size: 0.6, c: PALE }), plumes(4, { at: "self" })] }), { n1: E.cast("feather", E.down("rivalBattle")), n2: E.cast(["crescent_moon", PALE], E.gains("clash")) }),
    "AWL-AT-006": E.on(hit("마르노메리", kick(-25, { size: 2.6 }), slash(25, { size: 2.3, t: 80, flip: true, c: CRIMSON })), { n1: E.cast("sweep", E.steady()) }),
    "AWL-AT-007": E.on(act("플로레종", { hit: [art("rose", { aim: false, size: 1.8, spin: 50, wipe: "out", ms: 820, c: CRIMSON }), pierce({ size: 2.4, c: PALE })], clash: [art("rose", { at: "mid", aim: false, size: 1.4, spin: 50, wipe: "out", ms: 640, c: CRIMSON }), p("metal", 0.7, { at: "mid" })] }), { n1: E.cast(["rose", CRIMSON], E.fetch("list", "hand", 1)), n2: E.cast(["rose", CRIMSON], E.after(3), E.steady({ t: 520 })), n3: E.cast(["crescent_moon", PALE], E.spot("battle", "hourglass", { size: 1.2, spin: 180, ms: 620, t: 320 }), shade(2.4, { at: "battle", t: 560 })) }),
    "AWL-AT-008": E.on(act("허퓨즈", { hit: [cut(-20, { c: PALE, size: 0.95 }), shade(2), cut(25, { t: 80, flip: true })], dodge: [shade(2, { at: "self" }), plumes(5, { at: "self" })] }), { n1: E.cast("smoke", E.verdict("rivalBattle"), E.down("battle", { t: 560 })) }),
    "AWL-AT-009": E.on(hit("사일런트 대거", shade(2.1), daggers(3), cut(0, { c: PALE, t: 60 })), { n1: E.cast(["dagger", PALE], E.paced(), E.spot("battle", "crack", { size: 1.7, wipe: "out", ms: 640, t: 640, alpha: 0.7 })) }),
    "AWL-AT-010": E.on(hit("에트 부 프레", pierce({ size: 3.1, c: PALE }), ...smash({ size: 2, t: 40 }), plumes(6, { t: 60 })), { n1: E.cast(["thrust", CRIMSON], E.verdict("rivalBattle"), E.faster({ t: 460 })) }),
    "AWL-AT-011": E.on(act("네버모어", { any: [art("wing", { at: "self", aim: false, size: 1.7, x: 0.75, wipe: "out", ms: 860 }), art("wing", { at: "self", aim: false, size: 1.7, x: -0.75, flip: true, wipe: "out", ms: 860 }), plumes(5, { at: "self" })] }), { n1: [E.me("wing", { size: 1.7, x: 0.75, wipe: "out", ms: 860 }), E.me("wing", { size: 1.7, x: -0.75, flip: true, wipe: "out", ms: 860 }), shade(2.6, { at: "rivalBattle", t: 240 }), plumes(6, { at: "rivalBattle", t: 260 }), ...E.bounce(440), ...E.zeroFp("portrait"), ...E.zeroFp("rivalPortrait"), ...E.redo(700)] }),
    "CB01-AT-022": E.on(hit("블랙아웃", { do: "screen", effect: "dim", t: -120, in: 100, ms: 420, out: 300, strength: 0.55 }, shade(3.2), slash(-40, { size: 3.3, c: PALE }), slash(40, { size: 3.3, c: CRIMSON, t: 100, flip: true }), plumes(9, { t: 80 })), { n1: [{ do: "screen", effect: "dim", in: 220, ms: 620, out: 360, strength: 0.6 }, shade(2.6, { at: "self", ms: 1000 }), E.me("crescent_moon", { size: 1.7, grow: [0.7, 1.05], ms: 960, t: 120, c: PALE }), plumes(6, { at: "self", t: 160 })], n2: [shade(2.2, { at: "rivalList", t: 200, ms: 900 }), E.spot("rivalList", "eye", { size: 1.2, ms: 620, t: 340, c: CRIMSON }), E.spot("rivalList", "card", { size: 0.8, n: 4, gap: 60, scatter: [1.6, 0.6], spin: 260, ms: 620, t: 420, c: PALE })], n3: [shade(2.2, { at: "self" }), ...E.breaking({ c: PALE })] }),
    "CB01-AT-023": E.on(hit("코르부스", plumes(7), slash(40, { size: 2.4 })), { n1: E.cast("feather", E.shatter("list", 1), E.earn(["dagger", PALE], 1, "lumen", { t: 880 })) }),
    "CB01-AT-024": hit("술래잡기", shade(2.4, { t: -120 }), ...grab({ size: 2 }), icon("eye", { size: 1.2, c: CRIMSON, t: 80 })),
    "CB02-AT-029": E.on(hit("시크릿 대거", daggers(4), p("metal", 0.6, { t: 60 }), cut(10, { t: 90 })), { n1: E.cast(["dagger", PALE], E.spot("lumen", "dagger", { size: 0.9, n: 2, gap: 70, scatter: [0.9, 0.1], ms: 460, t: 160, c: PALE }), E.fly("lumen", "rivalHand", "dagger", { size: 1.1, n: 2, gap: 100, scatter: [0.7, 0.4], ms: 340, t: 1040, ease: "in", c: PALE })) }),
    "CB02-AT-030": E.on(act("리퍼 사이드", { hit: [art("scythe", { size: 2.6, angle: -70, spin: 130, ms: 480, t: -170, fade: 0.6 }), slash(30, { size: 3.1 })], clash: [slash(0, { at: "mid", size: 2 }), p("metal", 0.8, { at: "mid" })] }), { n1: E.cast("scythe", E.spend(["dagger", PALE], 2), E.verdict("battle", { t: 420 })) }),
    "CRS-AT-040": E.on(act("모라스", { hit: [slash(170, { size: 2.9 }), shade(2.2, { y: 0.3 })], clash: [slash(0, { at: "mid", size: 1.8 }), shade(1.6, { at: "self" })] }), { n1: E.cast("arc", E.soften()) }),
    "CRS-AT-041": E.on(act("워킹 리퍼", { dodge: [shade(2.1, { at: "self" }), art("skull", { at: "self", aim: false, size: 1.2, grow: [0.6, 1.1], ms: 760, alpha: 0.8 })] }), { n1: [shade(2.1, { at: "self" }), E.me("skull", { size: 1.2, grow: [0.6, 1.1], ms: 620 }), E.spot("rivalHand", "scythe", { size: 2.4, angle: -60, spin: 130, ms: 520, t: 380, fade: 0.65 }), E.spot("rivalHand", "arc", { size: 2.6, angle: 35, wipe: "right", trail: true, ms: 420, t: 560, c: CRIMSON }), E.fly("rivalHand", "portrait", "star", { size: 0.5, n: 5, gap: 50, scatter: [0.7, 0.5], ms: 400, t: 940 })] }),
    "DFR-AT-021": act("밤의 장막", { ab: [shade(2.4, { at: "self", ms: 1100 }), plumes(9, { at: "self" })] }),
    "LMI-AT-036": E.on(hit("느와르", shade(3), ...cross({ size: 1.15, c: PALE }), ...smash({ size: 2.3, t: 110 })), { n1: [shade(2.4, { at: "self", ms: 900 }), E.cardsTo("hand", "self", 2, { t: 440, c: PALE }), E.me("shards", { size: 2, grow: [1.2, 0.4], ms: 420, t: 440, c: PALE }), E.up("battle", { t: 560, c: CRIMSON, size: 1.8 })], n2: [E.spot("rivalHand", "skull", { size: 1.9, grow: [0.6, 1.1], ms: 760, t: 260 }), E.up("battle", { c: CRIMSON, size: 1.9 })], n3: [shade(2.4, { at: "self", ms: 900 }), ...E.breaking({ c: PALE })] }),
    "LMI-AT-038": E.on(hit("쿠 드 그라스", pierce({ size: 3, c: CRIMSON }), glint({ size: 1.8, t: 40 }), p("wound", 0.8, { t: 40 })), { n1: E.cast(["thrust", CRIMSON], E.shatter("list", 1), E.strike(["dagger", CRIMSON]), E.finish({ c: CRIMSON })) }),
    "LMI-AT-039": E.on(hit("나이트 탈론", rake(20, { size: 2.2 }), plumes(4, { t: 60 })), { n1: E.cast("claws", E.up()) }),
    "LMI-AT-040": E.on(hit("위키드 섀도우", shade(2.4), art("thorns", { aim: false, size: 1.7, y: -0.1, wipe: "up", ms: 600, t: 40 })), { n1: E.cast(["crescent_moon", PALE], shade(2.6, { at: "battle", t: 260, ms: 900 }), E.leave("list")) }),
    "LMI-AT-041": act("검은 깃털", { ab: [plumes(9, { at: "self", size: 0.75, ms: 1000 })], place: [plumes(6, { at: "self" })] }),
    "PMP-AT-034": E.on(hit("오컴 나이프", cut(5, { y: 0.35, size: 0.95, c: PALE }), daggers(2)), { n1: E.cast(["crescent_moon", PALE], E.paced(), E.down("battle", { t: 520 })), n2: E.cast(["dagger", PALE], E.spend(["dagger", PALE], 1), E.fetch("list", "hand", 1, { t: 780 })) }),
    "RFS-AT-038": E.on(act("암기예법", { any: [art("dagger", { at: "self", aim: false, size: 1, n: 5, gap: 40, fan: 140, y: -0.2, grow: [0.5, 1.1], ms: 760, c: PALE })] }), { n1: [E.fly("list", "lumen", "dagger", { size: 1, t: 560, c: PALE }), E.spot("lumen", "ring", { size: 1.6, grow: [0.4, 1.2], ms: 420, t: 580 })], n2: [E.fly("lumen", "rivalHand", "dagger", { size: 1, n: 4, gap: 80, scatter: [1, 0.7], ms: 260, t: 560, ease: "in", c: PALE }), E.spot("rivalHand", "cut", { size: 0.8, n: 4, gap: 80, fan: 160, scatter: [0.8, 0.6], wipe: "right", trail: true, ms: 300, t: 480, c: CRIMSON })] }),
    "RFS-AT-039": E.on(act("망고슈", { hit: [cut(45, { c: PALE }), art("dagger", { size: 1.6, y: 0.6, drift: [0, -0.7], ease: "in", ms: 300, t: -200, fade: 0.8, c: PALE })], clash: [art("dagger", { at: "mid", size: 1.3, spin: 90, ms: 460, c: PALE }), p("metal", 0.9, { at: "mid" })] }), { n1: E.cast(["dagger", PALE], E.spend(["dagger", PALE], 3), E.soften({ t: 480 })), n2: E.cast(["dagger", PALE], E.earn(["dagger", PALE], 1)) }),
    "UNC-AT-041": E.on(act("레노어 노크", { hit: [...punch({ size: 1.3 }), ...punch({ size: 1.5, t: 110 }), plumes(3, { t: 110 })], clash: [...punch({ at: "mid", size: 1.5 }), plumes(3, { at: "self" })] }), { n1: E.cast("burst", E.strike("feather", 3)), n2: E.cast(["crescent_moon", PALE], E.down("rivalBattle")) }),
    "UNC-AT-042": E.on(act("미드나잇", { hit: [art("crescent_moon", { aim: false, size: 2.4, ms: 820, alpha: 0.7 }), slash(-30, { size: 3, c: PALE })], clash: [slash(0, { at: "mid", size: 2, c: PALE }), art("crescent_moon", { at: "mid", aim: false, size: 1.4, ms: 620 })] }), { n1: E.cast(["arc", PALE], E.verdict("battle", { c: PALE })), n2: E.cast("arc", E.down("rivalBattle", { size: 1.8 })), n3: E.cast(["crescent_moon", PALE], E.soften()) }),
    "UNC-AT-043": E.on(act("라 뉘 블랑쉬", { hit: [slash(60, { size: 3, c: [255, 255, 255] }), slash(-60, { size: 3, c: [255, 255, 255], t: 80, flip: true }), glint({ size: 2.4, t: 130 })], clash: [glint({ at: "mid", size: 2.4 }), ...cross({ at: "mid", size: 0.7, c: PALE })] }), { n1: E.cast(["star", PALE], E.soften(), E.combo("battle", { t: 480, c: PALE })), n2: E.cast(["crescent_moon", PALE], E.down("rivalBattle", { size: 1.8 })), n3: E.cast(["cut", PALE], E.down("battle")) }),
    "AWL-AT-005": E.on({
      name: "크레센트",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "crescent", y: 0.5, reach: 1.4, tilt: -0.35, density: 2, sweep: 200 }] },
    }, { n1: E.cast(["arc", PALE], E.verdict("rivalBattle", { c: PALE })), n2: E.cast(["shield", PALE], E.verdict()), n3: E.cast("arc", E.down("battle")) }),
    "PMP-AT-032": E.on({
      name: "벤전스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "nightBurst", scale: 0.9 }] },
    }, { n1: E.cast("feather", E.fly("lumen", "battle", "feather", { size: 0.9, n: 3, gap: 60, t: 420 }), E.combo("battle", { t: 420 })), n2: E.cast("feather", E.fly("side", "lumen", "feather", { size: 1, t: 620, ms: 440 }), E.spot("lumen", "ring", { size: 1.6, grow: [0.4, 1.2], ms: 420, t: 640 })), n3: E.cast(["dagger", PALE], E.earn(["dagger", PALE], 1), E.spend(["dagger", PALE], 3, "lumen", { t: 620 }), shade(2.2, { at: "battle", t: 700 })) }),
    "PMP-AT-033": E.on({
      name: "언 쥬어",
      // 단검 두 자루
      judged: { when: "landed", steps: [{ do: "missile", from: "self", to: "target", count: 2, gap: 90, ms: 260, arc: 0.03, lift: 0.02, hue: 270, head: 0.5, trail: "daggerTrail", impact: "slash" }] },
    }, { n1: E.cast("feather", E.earn(["dagger", PALE], 2)) }),
  },
  states: {
    dark_night: {
      name: "암야",
      onset: [{ do: "burst", at: "self", preset: "nightBurst" }],
      aura: [{ preset: "night", rate: 2.4, where: "field", band: [0, 0.6] }],
    },
  },
});
