import { act, art, beam, bite, dust, glint, grab, hit, kick, type Opt, p, punch, slam, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 타오: 음양과 붓질. 손 판정의 젤리 도장, 패왕포효권 -동-의 빔과 -발-의 막는 두 손은 anim/cardFx.ts 코드라 여기서는 겹치지 않게 바탕만 더한다 */

const YIN: [number, number, number] = [110, 130, 255];
const YANG: [number, number, number] = [255, 190, 90];
const WATER: [number, number, number] = [80, 190, 255];
/** 붓으로 휘두른 기운 */
const ink = (size = 2.2, o: Opt = {}) => whirl({ size, spin: 200, ms: 620, ...o });
const yinyang = (size = 1.8, o: Opt = {}) => art("taiji", { aim: false, size, spin: 200, grow: [0.6, 1.05], ms: 760, fade: 0.5, ...o });

export default definePack({
  character: "타오",
  theme: { hue: 330, color: [255, 130, 200] },
  base: {
    attack: [ink(), art("petals", { aim: false, size: 1.8, spin: 90, ms: 700, alpha: 0.8 })],
    hand: [ink(1.9, { alpha: 0.75 })],
    foot: [kick(-20), art("petals", { aim: false, size: 1.7, spin: 90, ms: 700, alpha: 0.8 })],
    heavy: [yinyang(2.3)],
    guard: [yinyang(1.7, { at: "self" }), ...wall({ alpha: 0.7 })],
    dodge: [ink(1.8, { at: "self" }), art("petals", { at: "self", aim: false, size: 1.6, spin: 120, ms: 760 })],
    deflected: [ink(1.1, { at: "mid", ms: 420 })],
    ability: [yinyang(1.5, { at: "self", ms: 860 })],
    place: [yinyang(1.6, { at: "self", ms: 860 })],
    extra: [ink(1.4)],
  },
  cards: {
    "CB01-AT-025": act("음양순환극 무진", { ab: [yinyang(2, { at: "self", spin: 420, ms: 1100 }), art("ring", { at: "self", aim: false, size: 2, grow: [0.6, 1.3], ms: 800, c: YIN }), art("ring", { at: "self", aim: false, size: 2, grow: [0.6, 1.3], ms: 800, c: YANG, t: 180 })] }),
    "CB01-AT-026": E.on(hit("낙화", art("petals", { aim: false, size: 2.6, spin: 200, grow: [1.3, 0.7], ms: 820, t: -120 }), ...slam({ size: 1.8, t: 60 })), { n2: E.cast("petals", E.up()) }),
    "CB01-AT-027": E.on(hit("폭풍운성각 : 삼식", ...[0, 90, 180].map((t, i) => kick([170, -20, 60][i]!, { size: 2.4 + i * 0.2, t, c: [YIN, YANG, WATER][i] })), whirl({ size: 2.8, spin: 420, ms: 760, alpha: 0.6 })), { n1: E.cast("swirl", E.spend("taiji", 1), E.laterFp(1, { c: YIN }), E.up("battle", { t: 560, c: YANG })) }),
    "CB02-AT-032": E.on(hit("섬천각", kick(165, { size: 2.3, c: YIN }), glint({ size: 1.6, c: YIN, t: 40 })), { n1: E.cast(["sweep", YIN], E.gainFp(1, { c: YIN })), n2: E.cast("sweep", E.giveFp(2)) }),
    "CB02-AT-033": E.on(hit("광륜격", art("ring", { size: 2.2, grow: [0.4, 1.2], ms: 460, c: YANG }), glint({ size: 2.2, c: YANG })), { n1: E.cast(["ring", YANG], E.combo("battle", { c: YANG })) }),
    "CB04-AT-021": E.on(hit("취령", art("smoke", { aim: false, size: 2.6, spin: 60, ms: 820, c: [190, 140, 255], alpha: 0.7 }), ink(2.6, { c: YIN }), yinyang(1.5, { t: 80 })), { n1: E.cast("swirl", E.fixSpeed(true), E.spend(["taiji", YANG], 1, "lumen", { t: 420 }), E.earn(["taiji", YIN], 1, "lumen", { t: 900 })), n2: E.cast("taiji", E.surge()) }),
    "CB04-AT-022": E.on(hit("지옹", art("splinter", { aim: false, size: 2.4, y: -0.2, wipe: "up", ms: 760, c: YANG }), ...slam({ size: 2, c: YANG })), { n1: E.cast(["taiji", YANG], E.gainFp(3, { c: YANG })), n3: E.cast("splinter", E.cardsTo("battle", "hand", 4, { t: 720, gap: 70 })) }),
    "CRS-AT-043": E.on(hit("초급패왕포효권", ...beam({ size: 0.9, c: YANG }), ...smash({ size: 2.7, c: YANG, t: 40 }), yinyang(2.2, { t: 90 })), { n1: E.cast("beam", E.spend("taiji", 2), E.strike("taiji", 1, { size: 1.6, spin: 360 })), n2: E.cast("taiji", E.spend(["taiji", YIN], 2, "lumen", { x: -0.4 }), E.spend(["taiji", YANG], 2, "lumen", { x: 0.4 })) }),
    "CRS-AT-044": E.on(hit("연환륜", art("ring", { size: 1.7, grow: [1.2, 0.5], ms: 280, t: -160 }), ink(2, { spin: 320, alpha: 0.7 })), { n1: E.cast("ring", E.leave("list"), E.loseFp(2)), n2: E.cast("ring", E.gainFp(2)) }),
    "CRS-AT-045": E.on(act("일륜개화", { any: [art("rose", { at: "self", aim: false, size: 1.7, spin: 50, wipe: "out", ms: 1000 }), art("ring", { at: "self", aim: false, size: 2, grow: [0.5, 1.2], ms: 760, c: YANG })] }), { n1: [yinyang(1.9, { at: "self", ms: 900 }), E.cardsTo("hand", "self", 2, { ms: 280, t: 320, c: YIN }), E.cardsTo("self", "hand", 2, { ms: 300, t: 760, c: YANG }), E.fly("self", "lumen", "star", { size: 0.6, n: 2, gap: 80, t: 700, c: YIN }), E.fly("self", "lumen", "star", { size: 0.6, n: 2, gap: 80, t: 780, c: YANG })] }),
    "DFR-AT-023": act("음양각성", { ab: [art("flame", { at: "self", aim: false, size: 2.2, spin: 220, ms: 1000, c: YANG }), yinyang(1.5, { at: "self", ms: 1000 })] }),
    "LMI-AT-043": E.on(hit("화접", ...grab({ size: 1.8 }), art("wing", { aim: false, size: 1.4, x: 0.6, wipe: "out", ms: 760, t: 40 }), art("wing", { aim: false, size: 1.4, x: -0.6, flip: true, wipe: "out", ms: 760, t: 40 })), { n1: E.cast("butterfly", E.gainFp(1, { size: 0.8 }, "butterfly")), n3: E.cast(["butterfly", YANG], E.steady({ c: YANG }), E.finish(), E.laterFp(2)) }),
    "LMI-AT-044": E.on(act("파동포요권", { hit: [...beam({ size: 0.55, c: WATER }), art("splash", { size: 2.2, grow: [0.4, 1.2], ms: 560, c: WATER, t: 40 })], clash: [art("splash", { at: "mid", size: 1.9, grow: [0.4, 1.2], ms: 520, c: WATER }), p("ripple", 0.8, { at: "mid" })] }), { n1: E.cast(["splash", WATER], E.spend("taiji", 2)), n2: E.cast(["splash", WATER], E.earn("taiji", 2)) }),
    "LMI-AT-045": E.on(act("무적풍아륜", { hit: [whirl({ size: 2.9, spin: 720, ms: 820, c: [170, 255, 220] }), kick(-20, { size: 2.6, t: 40 }), kick(20, { size: 2.6, t: 120, flip: true })], dodge: [whirl({ at: "self", size: 2, spin: 500, c: [170, 255, 220] })] }), { n1: E.cast("swirl", E.spend(["taiji", YANG], 1), E.catching("sweep")), n2: E.cast("swirl", E.fetch("list", "hand", 1)) }),
    "PMP-AT-036": E.on(hit("음극 나선축퇴권", art("swirl", { size: 3.2, spin: -620, grow: [1.3, 0.4], ms: 560, t: -260, c: YIN }), ...smash({ size: 2.5, c: YIN, t: 60 })), { n1: E.cast(["swirl", YIN], E.bind("lumen")), n2: E.cast(["swirl", YIN], E.spend(["taiji", YIN], 4), E.slower({ size: 2.2, t: 440 })), n3: E.cast(["taiji", YANG], E.spend(["taiji", YANG], 4), E.locked("lumen", { t: 480 })) }),
    "PMP-AT-037": E.on(hit("양극 유성연섬권", ...punch({ size: 1.8, c: YANG }), art("burst", { size: 0.9, n: 9, gap: 50, scatter: [1.4, 1], ms: 240, fade: 0.3, c: YANG })), { n1: E.cast(["burst", YANG], E.strike(["fist", YANG], 8, { size: 0.9, gap: 55, t: 900 }), E.spend(["taiji", YANG], 4)), n2: E.cast(["taiji", YIN], E.spend(["taiji", YIN], 4), E.locked("lumen", { t: 480 }), E.finish()) }),
    "PMP-AT-038": E.on(act("수류포", { hit: [art("splash", { size: 2.5, grow: [0.3, 1.2], ms: 620, c: WATER }), ink(2.3, { c: WATER })], dodge: [whirl({ at: "self", size: 2, c: WATER }), p("ripple", 0.8, { at: "self" })] }), { n2: [E.me("swirl", { size: 2.2, spin: 300, wipe: "turn", ms: 620, c: WATER }), ...E.catching("splash", { size: 1.1, c: WATER })], n3: [...E.threeOnly({ c: WATER }), E.spot("lumen", "taiji", { size: 1.6, spin: -200, grow: [1.05, 0.3], ms: 760, t: 260, fade: 0.6 })] }),
    "UNC-AT-001": E.on(hit("부웅권", art("lines", { size: 2.2, ms: 260, alpha: 0.6 }), art("ring", { size: 1.5, grow: [0.3, 1.2], ms: 340 })), { n1: E.cast("lines", E.spend(["taiji", YIN], 1), E.strike("fist")), n2: E.cast("ring", E.spend(["taiji", YANG], 1)), n3: E.cast(["fist", YANG], E.earn(["taiji", YANG], 1)) }),
    "UNC-AT-002": E.on(hit("낙룡각", kick(90, { size: 2.6 }), art("dragon", { aim: false, size: 1.5, y: -0.6, drift: [0, 0.6], ms: 560, c: YANG, alpha: 0.8 })), { n1: E.cast("dragon", E.up()), n2: E.cast("sweep", E.spend(["taiji", YIN], 1)) }),
    "UNC-AT-003": E.on(act("지룡", { hit: [art("dragon", { aim: false, size: 1.8, y: 0.4, drift: [0, -0.6], ms: 640, c: YIN }), dust({ size: 2.3, y: 0.4 })], dodge: [dust({ at: "self", size: 2 }), ...sway(-1)] }), { n3: E.cast("smoke", E.spend(["taiji", YIN], 1)), n4: E.cast("dragon", E.spend(["taiji", YANG], 1)) }),
    "UNC-AT-004": E.on(act("호신장", { hit: [art("ring", { size: 1.8, grow: [0.3, 1.2], ms: 380 })], clash: [yinyang(1.7, { at: "mid" }), ...wall({ alpha: 0.7 })] }), { n1: E.cast("taiji", E.combo()), n2: E.cast("ring", E.paced(), E.steady({ t: 520 })) }),
    "UNC-AT-005": E.on(act("선룡각", { hit: [kick(-30, { size: 2.7 }), whirl({ size: 2.4, spin: 320, alpha: 0.7, t: 40 })], dodge: [art("dragon", { at: "self", aim: false, size: 1.4, drift: [0, -0.7], ms: 560 })] }), { n1: E.cast("dragon", E.spend("taiji", 3), E.up("battle", { t: 620 })) }),
    "UNC-AT-006": E.on(hit("연랑", ...[0, 90, 180].map((t, i) => kick([-40, 40, -10][i]!, { size: 2.1, t, flip: i === 1, c: WATER }))), { n1: E.cast("sweep", E.spend(["taiji", YIN], 3), E.up("battle", { t: 480 }), E.earn(["taiji", YANG], 1, "lumen", { t: 940 })), n3: E.cast(["sweep", YIN], E.fly("lumen", "rivalHand", "taiji", { size: 0.8, n: 3, gap: 90, spin: 300, ms: 380, t: 1040, ease: "in", c: YIN })), n4: E.cast("swirl", E.noCatch()) }),
    "UNC-AT-007": E.on(act("패왕포효권-동-", { hit: [yinyang(2.6, { ms: 900 }), art("lines", { size: 4, ms: 460, alpha: 0.7, c: YANG })], clash: [yinyang(2, { at: "mid" }), ...smash({ at: "mid", size: 1.9, c: YANG })] }), { n2: E.cast(["taiji", YANG], E.finish({ c: YANG })), n3: E.cast("taiji", E.spend(["taiji", YIN], 3, "lumen", { x: -0.4 }), E.spend(["taiji", YANG], 3, "lumen", { x: 0.4 }), E.cardsTo("lumen", "side", 1, { t: 720 })) }),
    "UNC-AT-008": E.on(hit("하오포포권", ...punch({ size: 1.5, c: YIN, x: 0.3 }), ...punch({ size: 1.5, c: YANG, x: -0.3, t: 90 }), dust({ y: 0.4, t: 90 })), { n1: E.cast(["burst", YIN], E.banish("rivalBattle", { c: YIN }), E.spend(["taiji", YANG], 1)), n2: E.cast(["burst", YANG], E.discardRival(1, { c: YANG }), E.spend(["taiji", YIN], 1)), n3: E.cast("taiji", E.banish(), E.discardRival(1, { t: 860 })) }),
    "UNC-AT-009": E.on(hit("교아", ...bite({ size: 1.25 }), kick(0, { size: 2.6, t: 40 })), { n1: E.cast("fangs", E.shatter("list", 1)), n2: E.cast("fangs", E.after(5), E.steady({ t: 560 })), n3: E.cast("sweep", E.paced(), E.verdict("battle", { t: 560 })) }),
    "UNC-AT-010": E.on(act("패왕포효권-발-", { guard: [yinyang(1.5, { at: "self", alpha: 0.7 })] }), { n1: [E.spot("rivalList", "foot", { size: 1.9, y: -0.9, drift: [0, 0.9], ease: "in", ms: 460, t: 260, fade: 0.8 }), E.spot("rivalList", "crack", { size: 2.2, wipe: "out", reveal: 0.2, ms: 760, t: 640, fade: 0.55 }), E.spot("rivalList", "shards", { size: 1.9, grow: [0.4, 1.3], ms: 560, t: 660 })], n2: [E.fly("self", "lumen", "taiji", { size: 0.9, spin: 360, t: 600 }), E.spot("lumen", "taiji", { size: 1.7, spin: 160, ms: 700, t: 620 }), E.cardsTo("list", "hand", 1, { t: 860, c: YANG })] }),
  },
});
