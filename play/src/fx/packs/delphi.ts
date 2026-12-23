import { act, art, drop, dust, glint, grab, hit, icon, kick, p, pierce, punch, shot, slam, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 델피: 바닥을 스치는 주황 먼지 */
const WHITE: [number, number, number] = [255, 255, 255];

const ICE: [number, number, number] = [130, 225, 255];
const EARTH: [number, number, number] = [235, 200, 120];
/** 바닥에 메친다 */
const suplex = (size = 2.2, t = 0) => [art("sweep", { aim: false, angle: 90, size: size * 0.9, x: 0.3, drift: [0, 0.5], wipe: "right", trail: true, ms: 360, t: t - 160 }), ...slam({ size, c: EARTH, t }), p("heavyHit", 0.7, { t })];

export default definePack({
  character: "델피",
  theme: { hue: 28, color: [190, 255, 70] },
  base: {
    attack: punch({ size: 1.8, c: ICE }),
    hand: punch({ size: 1.8, c: ICE }),
    foot: [kick(-20)],
    heavy: [art("crack", { size: 2.2, wipe: "out", reveal: 0.2, ms: 700, c: EARTH }), dust({ size: 2.4, t: 40 })],
    guard: [...wall(), ...punch({ at: "self", size: 1.1, alpha: 0.5 })],
    dodge: sway(1),
    deflected: [...punch({ at: "mid", size: 1.1, c: ICE })],
    ability: [art("lines", { at: "self", size: 2, ms: 520, alpha: 0.7 }), icon("fist", { at: "self", size: 1.1 })],
    place: [art("crack", { at: "self", aim: false, size: 1.8, wipe: "out", reveal: 0.25, ms: 760, c: EARTH }), dust({ at: "self", size: 1.8 })],
    extra: punch({ size: 1.4, c: ICE }),
  },
  presets: {
    /** 델드밀: 발차기에 바닥 먼지가 둥글게 튄다 */
    kickDust: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.35, 0.4], size: [2, 2], sizeEnd: [18, 20], colors: [[[255, 230, 190], [230, 120, 40]]], alpha: 0.75 },
      { shape: "smoke", count: 10, speed: [20, 50], life: [0.6, 1], size: [1.6, 2.4], sizeEnd: [4, 5.5], colors: [[[230, 180, 130], [140, 90, 50]]], drag: 2.4, alpha: 0.5 },
      { shape: "spark", count: 16, speed: [50, 110], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 170, 80]]], g: 60, drag: 3, trail: 0.04 },
    ],
    /** 다운 스탠스(델피): 바닥을 스치는 주황 먼지(계속 뿜는다, 좌우로) */
    dust: [
      { shape: "smoke", count: 1, speed: [10, 26], life: [0.8, 1.3], size: [1.4, 2], sizeEnd: [3.5, 5], colors: [[[255, 190, 110], [150, 80, 30]]], g: -3, drag: 1.6, angle: 180, spread: 12, alpha: 0.42 },
      { shape: "smoke", count: 1, speed: [10, 26], life: [0.8, 1.3], size: [1.4, 2], sizeEnd: [3.5, 5], colors: [[[255, 190, 110], [150, 80, 30]]], g: -3, drag: 1.6, angle: 0, spread: 12, alpha: 0.42 },
      { shape: "glow", count: 1, speed: [16, 40], life: [0.5, 0.9], size: [0.25, 0.45], sizeEnd: [0.1, 0.15], colors: [[[255, 230, 170], [255, 140, 40]]], g: -10, drag: 2, alpha: 0.9 },
    ],
    /** 다운 스탠스가 켜짐: 낮은 충격파가 양옆으로 바닥을 쓸고 간다 */
    stanceBurst: [
      { shape: "spark", count: 18, speed: [80, 160], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 160, 60]]], drag: 3, trail: 0.1, angle: 0, spread: 8 },
      { shape: "spark", count: 18, speed: [80, 160], life: [0.25, 0.45], size: [0.3, 0.5], colors: [[WHITE, [255, 160, 60]]], drag: 3, trail: 0.1, angle: 180, spread: 8 },
      { shape: "smoke", count: 12, speed: [20, 60], life: [0.7, 1.1], size: [2, 3], sizeEnd: [5, 7], colors: [[[255, 190, 110], [150, 80, 30]]], drag: 2.2, angle: -90, spread: 80, alpha: 0.4 },
    ],
  },
  cards: {
    "AWL-AT-024": E.on(hit("엘보 컷", slash(50, { size: 2.3 }), ...punch({ size: 1.4, c: ICE, t: 50 })), { n2: E.cast("arc", E.giveFp(4)) }),
    "AWL-AT-025": E.on(hit("마운틴 센스", ...punch({ size: 2.1, c: ICE }), art("splinter", { aim: false, size: 2.3, y: -0.2, wipe: "up", ms: 760, c: EARTH, t: 50 })), { n1: E.cast(["splinter", EARTH], E.paced(), E.down("battle", { t: 520 })) }),
    "AWL-AT-026": E.on(hit("패닝 스턴", ...punch({ size: 1.7, c: ICE }), art("star5", { aim: false, size: 0.7, n: 4, gap: 60, scatter: [1.6, 1], spin: 160, ms: 620, c: [255, 225, 70], t: 80 }), whirl({ size: 2, spin: 300, alpha: 0.6, t: 60 })), { n1: E.cast("star5", E.discard(1), E.verdict(), E.up("battle", { t: 620 })), n2: E.cast("swirl", E.gains("dodge")) }),
    "AWL-AT-027": E.on(act("포스 패링", { guard: [...wall({ size: 1.3 }), ...punch({ at: "self", size: 1.7, c: ICE, y: -0.5 }), shot("fist", { size: 1.1, t: 240, c: ICE })] }), { n1: [E.fly("rivalBattle", "battle", "fist", { size: 1.1, ms: 260, t: 280, c: [255, 120, 90] }), E.spot("battle", "shield", { size: 1.9, grow: [0.8, 1.05], ms: 460, t: 240, c: ICE }), E.fly("battle", "rivalHand", "fist", { size: 1.5, ms: 260, t: 760, ease: "in", c: ICE }), E.spot("rivalHand", "burst", { size: 2.2, grow: [0.35, 1], ms: 420, t: 760, c: ICE })], n2: [E.spot("battle", "smoke", { size: 2.4, y: 0.3, ms: 760, alpha: 0.5, c: EARTH }), E.spot("battle", "chevron", { size: 1.4, angle: 180, y: -0.3, drift: [0, 0.6], ms: 680, t: 160, c: EARTH })] }),
    "CB01-AT-011": E.on(hit("플래티나 임팩트", ...smash({ size: 3.1, c: [225, 240, 255] }), art("fist", { size: 2.2, y: 1.2, drift: [0, -1.2], ease: "in", ms: 300, t: -240, fade: 0.9, c: ICE }), art("crack", { size: 3, wipe: "out", reveal: 0.15, ms: 900, t: 40 }), art("shards", { size: 2.6, grow: [0.4, 1.4], ms: 700, t: 60 })), { n1: [...E.locked("rivalBattle"), E.spot("battle", "ring", { size: 2.2, grow: [1.3, 0.7], ms: 620, t: 300, c: ICE }), E.spot("battle", "lines", { size: 2.6, ms: 620, t: 340, alpha: 0.7, c: ICE })], n2: [E.me("fist", { size: 1.3, ms: 460, c: ICE }), ...E.breaking({ c: ICE })] }),
    "CB01-AT-012": E.on(hit("테크니컬 도저", ...grab({ size: 2.2 }), ...suplex(2.3, 160)), { n1: E.cast("sweep", E.giveFp(5)) }),
    "CRS-AT-026": E.on(hit("펑키정키", ...punch({ size: 1.6, c: 320 }), ...punch({ size: 1.4, c: 60, x: 0.4, y: -0.2, t: 90 }), ...punch({ size: 1.4, c: 180, x: -0.4, y: 0.2, t: 180 })), { n2: E.cast("fist", E.spot("list", "star", { size: 1.7, ms: 420, t: 120 }), E.catching("fist")), "catch-finished": E.cast("fist", E.finish(), E.noGet()) }),
    "DFR-AT-017": act("개러지 스타일", { ab: [art("crack", { at: "self", aim: false, size: 2.2, wipe: "out", reveal: 0.25, ms: 900, c: EARTH }), dust({ at: "self", size: 2.2 }), icon("fist", { at: "self", size: 1.3, t: 80 })] }),
    "LMI-AT-019": E.on(hit("클럽 킥", kick(175, { size: 2.7 }), ...punch({ size: 1.5, c: ICE, t: 60 })), { n1: E.cast("sweep", E.gainFp(1)), n2: E.cast("sweep", E.paced(), E.down("battle", { t: 520 })) }),
    "LMI-AT-020": E.on(act("스트리트 룰", { clash: [...smash({ at: "mid", size: 1.8, c: ICE }), dust({ at: "mid", size: 2 })] }), { n1: [E.me("fist", { size: 1.3, ms: 460, grow: [0.5, 1.1] }), E.down("rivalBattle", { size: 1.9 }), E.spot("rivalBattle", "smoke", { size: 2.2, ms: 700, t: 420, alpha: 0.5, c: EARTH })], n2: [E.me("lines", { size: 2.4, ms: 460, alpha: 0.7 }), E.fly("hand", "rivalHand", "fist", { size: 0.9, n: 5, gap: 80, scatter: [1.1, 0.7], ms: 240, t: 620, ease: "in" }), E.spot("rivalHand", "burst", { size: 1.2, n: 5, gap: 80, scatter: [1.1, 0.7], grow: [0.4, 1], ms: 300, t: 460 })] }),
    "PMP-AT-019": E.on(act("빅 리버 뱅 블로우", { hit: [art("fist", { size: 1.9, y: 1.3, drift: [0, -1.3], ease: "in", ms: 300, t: -240, fade: 0.9, c: ICE }), ...smash({ size: 2.5, c: ICE }), art("splash", { size: 2.6, grow: [0.4, 1.2], ms: 560, c: ICE, t: 40 })], dodge: sway(1) }), { n1: E.cast(["splash", ICE], E.paced({ c: ICE })), n2: E.cast("fist", E.surge("battle", { c: ICE })) }),
    "ST3-001": hit("숏 클러치", ...punch({ size: 1.4, c: ICE, ms: 260 }), art("ring", { size: 1.8, grow: [1.2, 0.4], ms: 280, t: -160 })),
    "ST3-002": E.on(hit("스트레이트 킥", art("foot", { size: 1.3, y: 1, drift: [0, -1], ease: "in", ms: 280, t: -220, fade: 0.9 }), pierce({ size: 2.4 }), ...punch({ size: 1.8, t: 30 })), { n1: E.cast("foot", E.giveFp(3)) }),
    "ST3-003": act("다운 토스", { hit: suplex(2.1), dodge: [...sway(-1), ...grab({ at: "self", size: 1.4 })] }),
    "ST3-005": E.on(act("파워 로킥", { hit: [kick(170, { size: 2.6 }), dust({ y: 0.4 })], counter: [kick(170, { size: 3.1 }), ...slam({ size: 2.1, c: EARTH, t: 50 })] }), { n1: E.cast(["foot", EARTH], E.surge("battle", { c: EARTH })) }),
    "ST3-006": E.on(hit("리펜지 어퍼", art("thrust", { aim: false, size: 2.8, y: 0.2, drift: [0, -0.7], stretch: 1.7, wipe: "up", trail: true, ms: 420, c: ICE }), ...punch({ size: 2, c: ICE, t: 30 })), { n1: E.cast("thrust", E.verdict()), n2: E.cast("fist", E.paced(), E.down("battle", { t: 520 })) }),
    "ST3-008": E.on(act("레이징 펀치", { hit: [...punch({ size: 1.4, x: 0.35, c: ICE }), ...punch({ size: 1.4, x: -0.35, c: ICE, t: 80 }), ...smash({ size: 2.1, c: ICE, t: 170 })], clash: [...punch({ at: "mid", size: 2, c: ICE }), art("crack", { at: "mid", size: 1.7, wipe: "out", ms: 560 })] }), { n1: E.cast("burst", E.shatter("hand", 1)), n2: E.cast("fist", E.steady(), E.noGet(false, 480)) }),
    "ST3-009": E.on(act("스카이 스매싱", { hit: [drop("fist", { size: 1.8, angle: 180, c: ICE }), ...slam({ size: 2.5, c: EARTH })], dodge: [art("thrust", { at: "self", aim: false, size: 2.2, drift: [0, -0.5], wipe: "up", trail: true, ms: 420 })] }), { n1: E.cast("fist", E.link()) }),
    "ST3-010": E.on(act("파키 디펜스", { clash: [...wall({ size: 1.25 }), kick(0, { at: "mid", size: 1.7 })] }), { clash: [E.me("sweep", { size: 2.1, wipe: "right", trail: true, ms: 420 }), E.down("rivalBattle")], "opponent-combo": [E.spot("hand", "shield", { size: 2, grow: [0.75, 1.05], ms: 720, t: 260 }), E.spot("hand", "sweep", { size: 2.2, wipe: "left", trail: true, ms: 420, t: 420 })] }),
    "UNC-AT-021": E.on(act("템페스트 플립", { hit: [whirl({ size: 3.1, spin: 480, ms: 720 }), kick(-10, { size: 3 }), ...punch({ size: 2, c: ICE, t: 90 })], dodge: [whirl({ at: "self", size: 1.9, spin: 420 })] }), { n1: E.cast("swirl", E.shatter("list", 3), E.gains("clash", { t: 560 })), n2: E.cast("swirl", E.shatter("hand", 1)) }),
    "UNC-AT-022": E.on(hit("플래시 잽", ...punch({ size: 1.2, c: ICE, ms: 220 }), glint({ size: 2, ms: 300 })), { "n1-catch": E.cast("star", E.paced(), E.down("battle", { t: 520 })), "n1-after-use": E.cast("star", E.leave("hand")), n2: E.cast("fist", E.loseFp(2), E.noGet(false, 420)) }),
    "UNC-AT-023": E.on(hit("브레이크다운", ...suplex(2.7), art("shards", { size: 2.2, grow: [0.4, 1.3], ms: 620, c: EARTH, t: 40 })), { n1: E.cast(["splinter", EARTH], E.drainFp(4, { c: EARTH })), n2: E.cast(["crack", EARTH], E.banish("rivalBattle", { c: EARTH }), E.locked("rivalList", { t: 620 })) }),
    "ST3-004": {
      name: "록 암바",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact", scale: 1.2 }, { do: "burst", at: "target", preset: "stanceBurst", dy: 0.3, t: 60 }] },
    },
    "ST3-007": E.on({
      name: "델드밀",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "kickDust" }] },
    }, { n1: E.cast("swirl", E.gains("dodge")) }),
  },
  states: {
    down_stance: {
      name: "다운 스탠스",
      onset: [{ do: "burst", at: "self", preset: "stanceBurst", dy: 0.45 }],
      aura: [{ preset: "dust", rate: 7, where: "field", band: [0.86, 0.98] }],
    },
  },
});
