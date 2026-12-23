import { act, art, bite, dust, glint, grab, hit, icon, kick, type Opt, p, pierce, punch, seal, slam, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 요한: 보랏빛 불길한 별똥 */

const GLARE: [number, number, number] = [235, 240, 255];
const PINK: [number, number, number] = [255, 90, 190];
const FIRE: [number, number, number] = [255, 145, 50];
/** 오더: 조준 문양이 맞물린 뒤 무기가 꽂힌다 */
const order = (o: Opt = {}) => art("reticle", { aim: false, size: 2.1, spin: 90, grow: [1.4, 0.85], ms: 620, t: -180, fade: 0.6, ...o });
/** 예지의 세 번째 눈 */
const foresee = (o: Opt = {}) => icon("eye", { size: 1.4, ms: 760, ...o });

export default definePack({
  character: "요한",
  theme: { hue: 355, color: [255, 60, 70] },
  base: {
    attack: [order(), ...punch({ size: 1.6 })],
    hand: [slash(35), order({ alpha: 0.7 })],
    foot: [kick(-20), order({ alpha: 0.6 })],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.7 })],
    guard: [...wall(), foresee({ at: "self", size: 0.9 })],
    dodge: [...sway(1), foresee({ at: "self", size: 1 })],
    deflected: [art("reticle", { at: "mid", aim: false, size: 1.1, spin: 90, ms: 420 })],
    ability: [foresee({ at: "self", size: 1.3 }), art("reticle", { at: "self", aim: false, size: 1.7, spin: 90, ms: 860, alpha: 0.7 })],
    place: [art("reticle", { at: "self", aim: false, size: 1.8, spin: 90, ms: 820 })],
    extra: [...punch({ size: 1.3 })],
  },
  presets: {
    /** 기가스: 거대한 보랏빛 별똥이 끄는 꼬리 */
    omenTrail: [
      { shape: "glow", count: 2, speed: [2, 8], life: [0.25, 0.45], size: [1.2, 2], sizeEnd: [0.3, 0.5], colors: [[[240, 210, 255], [120, 50, 200]]], drag: 3 },
      { shape: "smoke", count: 1, speed: [1, 4], life: [0.5, 0.8], size: [1, 1.5], sizeEnd: [3, 4], colors: [[[90, 40, 140], [20, 10, 40]]], drag: 2, alpha: 0.4 },
    ],
    /** 요한 큰 기술이 꽂힐 때: 보랏빛 충격 */
    omenImpact: [
      { shape: "glow", count: 1, speed: [0, 0], life: [0.22, 0.25], size: [6, 6], sizeEnd: [18, 20], colors: [[[250, 230, 255], [140, 60, 220]]], alpha: 0.9 },
      { shape: "ring", count: 2, speed: [0, 0], life: [0.45, 0.6], size: [3, 3], sizeEnd: [24, 30], colors: [[[230, 190, 255], [100, 40, 180]]], alpha: 0.8, stagger: 0.1 },
      { shape: "shard", count: 22, speed: [50, 120], life: [0.4, 0.8], size: [0.5, 0.9], colors: [[[230, 200, 255], [110, 50, 190]]], g: 70, drag: 2.4, spin: 4 },
      { shape: "smoke", count: 8, speed: [10, 30], life: [0.8, 1.3], size: [2.5, 3.5], sizeEnd: [6, 8], colors: [[[80, 35, 130], [20, 10, 40]]], drag: 1.6, alpha: 0.45 },
    ],
    /** 디제스터 원(요한): 보랏빛 불길한 별똥이 비스듬히 떨어진다(계속 뿜는다) */
    omen: [
      { shape: "spark", count: 1, speed: [40, 70], life: [0.5, 0.9], size: [0.18, 0.3], colors: [[[255, 240, 190], [150, 80, 220]]], drag: 0.4, trail: 0.12, angle: 115, spread: 6, alpha: 0.9 },
      { shape: "glow", count: 1, speed: [1, 4], life: [1, 1.6], size: [1.6, 2.4], sizeEnd: [3, 4], colors: [[[150, 80, 220], [60, 20, 100]]], g: -4, drag: 1, alpha: 0.25 },
    ],
    omenBurst: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [24, 26], colors: [[[255, 240, 190], [150, 80, 220]]], alpha: 0.8 },
      { shape: "spark", count: 26, speed: [60, 140], life: [0.3, 0.6], size: [0.25, 0.4], colors: [[[255, 240, 190], [150, 80, 220]]], drag: 2.4, trail: 0.08 },
      { shape: "glow", count: 8, speed: [10, 30], life: [0.8, 1.2], size: [2, 3], sizeEnd: [4, 5], colors: [[[160, 90, 230], [60, 20, 100]]], drag: 2, alpha: 0.4 },
    ],
  },
  // 예지: 눈이 감기듯 사라진다
  counters: { foresight: E.vanish("eye", { drift: [0, 0] }) },
  cards: {
    "CB01-AT-034": act("프로페테스", { ab: [art("web", { at: "self", aim: false, size: 2.3, spin: 30, wipe: "out", ms: 1100 }), foresee({ at: "self", size: 1.6, ms: 1000, t: 120 })] }),
    "CB01-AT-035": E.on(hit("오더 : 메두사", order(), art("snake", { aim: false, size: 1.2, x: 0.5, spin: 60, ms: 620, c: [150, 255, 120] }), art("snake", { aim: false, size: 1.2, x: -0.5, flip: true, spin: -60, ms: 620, c: [150, 255, 120], t: 60 }), foresee({ size: 0.9, t: 40 })), { n1: E.cast("snake", E.peek(), E.spot("rivalHand", "snake", { size: 1.5, ms: 620, t: 460 })) }, { right: [E.strip(), E.noGet(true, 420)], wrong: [E.discard(1)] }),
    "CB02-AT-040": act("오더: 카르키노스", { ab: [order({ at: "self", size: 1.8, t: 0, ms: 860 }), art("claws", { at: "self", aim: false, size: 1.4, x: 0.5, angle: 20, wipe: "up", ms: 620 }), art("claws", { at: "self", aim: false, size: 1.4, x: -0.5, angle: -20, flip: true, wipe: "up", ms: 620 })] }),
    "CB02-AT-041": E.on(hit("오더 : 트로이아 히포스", order({ size: 2.6 }), ...smash({ size: 2.4, c: FIRE }), dust({ size: 2.8, t: 60 })), { n1: E.cast("reticle", E.peek(), E.spot("rivalHand", "ring", { size: 1.9, grow: [1.3, 0.5], ms: 560, t: 460 })) }, { right: [E.surge()], wrong: [E.down("battle")] }),
    "CB02-AT-042": E.on(hit("오더 : 필리아다", order(), pierce({ size: 2.6, c: GLARE }), glint({ size: 1.6, t: 40 })), { n1: E.cast("thrust", E.peek(), E.fly("self", "rivalHand", "spear", { size: 1.2, ms: 420, t: 680 })) }, { right: [E.verdict("rivalBattle"), E.drainFp(4)], wrong: [E.down("battle")] }),
    "CB03-AT-022": E.on(act("오더: 아이기스", { any: [art("shield", { at: "self", aim: false, size: 2.2, wipe: "out", grow: [0.8, 1.05], ms: 820 }), foresee({ at: "self", size: 1 })] }), { n1: [...E.peek(), E.fly("rivalHand", "battle", "shield", { size: 1, ms: 340, t: 900 }), E.spot("battle", "shield", { size: 1.8, grow: [0.7, 1.05], ms: 520, t: 900 })], n2: [E.me("eye", { size: 1.4, grow: [0.5, 1.05], ms: 760, c: PINK }), ...[-0.8, 0.1, 0.9].map((x, i) => E.spot("rivalHand", "reticle", { size: 1.3, x, spin: 60, ms: i === 2 ? 620 : 280, t: 200 + i * 220, fade: 0.6 }))], n3: E.redo(200) }, { right: [E.spot("target", "star", { size: 2, grow: [0.4, 1.1], ms: 460 }), E.fly("target", "portrait", "star", { size: 0.55, n: 6, gap: 50, scatter: [0.6, 0.4], ms: 380, t: 460 })], wrong: [E.spot("target", "smoke", { size: 2, ms: 620, alpha: 0.6 }), E.cardsTo("battle", "list", 1, { t: 460 })] }),
    "CRS-AT-011": E.on(hit("신사적 대응", ...grab({ size: 1.8, c: GLARE }), ...slam({ size: 1.6, t: 130, c: GLARE })), { n1: E.cast("burst", E.loseFp(1)), n2: E.cast("ring", E.verdict(), E.down("battle", { t: 560 })) }),
    "CRS-AT-012": E.on(hit("오더: 하르페", order(), art("scythe", { size: 1.9, angle: 120, spin: 100, ms: 420, t: -150, fade: 0.6 }), slash(165, { size: 2.4 })), { n1: E.cast("scythe", E.peek(), E.spot("rivalHand", "scythe", { size: 1.8, angle: -50, spin: 100, ms: 560, t: 460 })) }, { right: [E.verdict(), E.gainFp(2)], wrong: [E.down("battle")] }),
    "CRS-AT-013": E.on(hit("에이전트 허슬", kick(-35, { size: 2.4, c: GLARE }), ...punch({ size: 1.5, t: 50 })), { n1: E.cast("sweep", E.peek()) }, { right: [E.gains("dodge")], wrong: [E.spot("target", "smoke", { size: 1.8, ms: 560, alpha: 0.6 })] }),
    "CRS-AT-014": E.on(hit("오더: 트리아이나", order(), art("trident", { at: "self", to: "target", size: 1.8, ms: 260, c: PINK }), art("beam", { at: "self", to: "target", beam: true, size: 0.3, ms: 420, c: PINK }), art("splash", { size: 1.8, grow: [0.4, 1.2], ms: 460, c: PINK })), { n1: E.cast("trident", E.peek(), E.spot("rivalHand", "splash", { size: 1.8, grow: [0.5, 1.1], ms: 620, t: 460 })) }, { right: [E.surge("battle", { size: 2.2 })], wrong: [E.verdict("battle", { c: [130, 150, 255] })] }),
    "CRS-AT-015": E.on(hit("오더: 캘베로스", order(), ...bite({ size: 0.8, x: -0.6 }), ...bite({ size: 0.8, x: 0.6 }), ...bite({ size: 1.1 }), p("wound", 0.6, { t: 30 })), { n1: E.cast("fangs", E.peek(), E.spot("rivalHand", "fangs", { size: 1.3, n: 3, gap: 90, scatter: [1.1, 0.2], ms: 480, t: 420 })) }, { right: [E.undodgeable()], wrong: [E.down("battle", { size: 1.8 })] }),
    "CRS-AT-017": E.on(hit("오더: 스팀팔로스", order(), art("feather", { at: "self", to: "target", size: 0.9, n: 6, gap: 45, scatter: [1.2, 0.9], ms: 220 }), kick(-15, { size: 2.4, t: 60 }), p("metal", 0.7, { t: 120 })), { n1: E.cast("feather", E.steady()), n2: E.cast("feather", E.cardsTo("list", "side", 1), E.paced({ t: 420 }), E.combo("battle", { t: 560 })) }),
    "CRS-AT-019": E.on(hit("극적인 퇴장", ...smash({ size: 2.7, c: FIRE }), p("explosion", 0.9), dust({ size: 3, t: 100 })), { n1: E.cast("burst", E.steady()), n2: E.cast("burst", E.after(3), E.up("battle", { t: 560 })), n3: E.cast("smoke", E.finish()) }),
    "CRS-AT-020": act("판도라 박스", { ab: [seal("dark_seal", { at: "self", size: 1.9, ms: 1000 }), art("smoke", { at: "self", aim: false, size: 2, ms: 860, c: [120, 30, 60], alpha: 0.7 }), foresee({ at: "self", size: 1, t: 160 })] }),
    "DFR-AT-032": act("레이디 카산드라", { ab: [foresee({ at: "self", size: 1.6, c: PINK, ms: 900 }), p("charm", 0.5, { at: "self" })] }),
    "DFR-AT-033": E.on(hit("N.A.B.I", order({ size: 3 }), art("wing", { aim: false, size: 2.1, x: 0.9, wipe: "out", ms: 900, c: PINK }), art("wing", { aim: false, size: 2.1, x: -0.9, flip: true, wipe: "out", ms: 900, c: PINK }), ...smash({ size: 2.6, c: GLARE, t: 60 })), { n1: [E.me("butterfly", { size: 1.5, grow: [0.5, 1.05], ms: 760, c: PINK }), E.fly("self", "rivalHand", "butterfly", { size: 0.75, n: 4, gap: 80, scatter: [1.8, 0.6], ms: 460, t: 640, c: PINK }), ...E.strike(["butterfly", PINK], 3, { size: 1, ms: 380 }), ...[-0.9, 0.7, -0.2].map((x, i) => E.spot("rivalHand", "reticle", { size: 1.4, x, spin: 60, ms: i === 2 ? 560 : 260, t: 380 + i * 200, fade: 0.65 }))], n2: [E.me("butterfly", { size: 0.7, n: 6, gap: 40, fan: 90, scatter: [1.5, 1.2], drift: [0, -0.8], ms: 900, t: 240, c: PINK }), ...E.breaking()] }, { right: [E.fly("battle", "target", "butterfly", { size: 1.1, ms: 240, t: 240, ease: "in", c: PINK }), art("beam", { at: "battle", to: "target", beam: true, size: 0.4, ms: 460, t: 180, c: PINK }), ...smash({ size: 2, t: 240 })], wrong: [E.spot("target", "ring", { size: 1.8, grow: [0.4, 1.3], ms: 380, c: GLARE }), E.fly("target", "hand", "butterfly", { size: 1, ms: 420, t: 520, ease: "in", c: [120, 110, 150] })], backlash: [E.spot("target", "butterfly", { size: 1.7, grow: [0.6, 1.3], ms: 420, fade: 0.3, c: [150, 120, 190] }), ...E.jolt("target")] }),
    "PMP-AT-046": E.on(hit("오더 : 아리아드네", order(), art("web", { aim: false, size: 2.4, grow: [1.25, 0.75], ms: 620, t: -120 }), ...punch({ size: 1.8, t: 60 })), { n1: E.cast("web", E.loseFp(4)), n2: E.cast(["web", PINK], E.leave("lumen"), E.spot("lumen", "web", { size: 2, wipe: "out", ms: 720, t: 720, c: PINK })), n3: E.cast(["web", PINK], E.breaking({ c: PINK }), E.spot("hand", "web", { size: 2.2, wipe: "out", ms: 860, t: 380, c: PINK }), E.down("rivalBattle", { t: 560 })) }),
    "PMP-AT-047": E.on(act("오더 : 하피", { dodge: [art("wing", { at: "self", aim: false, size: 1.6, x: 0.7, wipe: "out", ms: 760, c: GLARE }), art("wing", { at: "self", aim: false, size: 1.6, x: -0.7, flip: true, wipe: "out", ms: 760, c: GLARE }), whirl({ at: "self", size: 1.7, alpha: 0.6 })] }), { n1: [E.me("wing", { size: 1.4, x: 0.65, wipe: "out", ms: 760, c: GLARE }), E.me("wing", { size: 1.4, x: -0.65, flip: true, wipe: "out", ms: 760, c: GLARE }), ...E.catching("feather", { size: 1.1 })], n2: [E.spot("portrait", "feather", { size: 0.7, n: 4, gap: 70, fan: 200, scatter: [1.2, 0.4], drift: [0, 0.8], spin: 70, ms: 760, t: 240 }), E.cardsTo("self", "list", 1, { t: 760 })] }),
    "CRS-AT-018": E.on({
      name: "기가스",
      judged: { when: "landed", steps: [{ do: "missile", from: "sky", to: "target", skew: 0.25, ms: 520, arc: 0.03, lift: 0, hue: 275, scale: 1.6, head: 1, trail: "omenTrail", impact: "omenImpact" }] },
    }, { n1: E.cast(["burst", FIRE], E.peek(), E.spot("rivalHand", "ring", { size: 1.9, grow: [1.3, 0.5], ms: 560, t: 460, c: FIRE })) }, { right: [E.combo()], wrong: [E.verdict("battle", { c: [130, 150, 255] })] }),
    "CRS-AT-016": E.on({
      name: "아르게스",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 275, scale: 1.2, ms: 420 }] },
    }, { n1: E.cast("lightning", E.peek(), E.spot("rivalHand", "volt", { size: 1.8, ms: 520, t: 480 })) }, { right: [E.unblockable(), E.up("battle", { t: 560 })], wrong: [E.verdict("battle", { c: [130, 150, 255] })] }),
    "DFR-AT-031": E.on({
      name: "미노타우르스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "omenImpact", scale: 0.9 }] },
    }, { n1: E.cast("fist", E.peek(), E.spot("rivalHand", "crack", { size: 1.9, wipe: "out", ms: 620, t: 480 })) }, { right: [E.combo(), E.up("battle", { t: 620 })], wrong: [E.discard(1), E.locked("list", { t: 420 })] }),
  },
  states: {
    disaster_one: {
      name: "디제스터 원",
      onset: [{ do: "burst", at: "self", preset: "omenBurst" }],
      aura: [{ preset: "omen", rate: 3, where: "field", band: [0, 0.35] }],
    },
  },
});
