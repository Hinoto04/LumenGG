import { act, art, cut, drop, dust, glint, hit, kick, p, pierce, punch, slam, slash, smash, state, sway, thunder, wall, whirl, zap } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 루트: 전기 */
const WHITE: [number, number, number] = [255, 255, 255];

const GOLD: [number, number, number] = [255, 215, 90];
/** 올 인 차지의 붉은 번개 */
const RED: [number, number, number] = [255, 90, 40];
/** 차지 상태면 번개가 더해진다 */
const charged = (t = 40) => state("charge", ...thunder({ t }), p("voltHit", 0.7, { t }));

export default definePack({
  character: "루트",
  theme: { hue: 214, color: [110, 180, 255] },
  base: {
    attack: [zap(), ...punch({ size: 1.4 }), ...charged()],
    hand: [slash(35, { c: GOLD }), zap({ size: 1.6, t: 40 }), ...charged()],
    foot: [kick(-20), zap({ size: 1.6, t: 50 }), ...charged()],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.7 })],
    guard: [...wall(), zap({ at: "self", size: 1.6, alpha: 0.8 })],
    dodge: [...sway(1), zap({ at: "self", size: 1.3, alpha: 0.7 })],
    deflected: [zap({ at: "mid", size: 1.2 })],
    ability: [zap({ at: "self", size: 1.7, ms: 520 })],
    place: [zap({ at: "self", size: 1.8, ms: 520 }), art("ring", { at: "self", aim: false, size: 1.5, grow: [0.5, 1.2], ms: 480 })],
    extra: [zap({ size: 1.6 })],
  },
  presets: {
    /** 차지(루트): 카드 둘레에 튀는 전기 불티(계속 뿜는다) */
    volt: [
      { shape: "spark", count: 1, speed: [25, 70], life: [0.08, 0.18], size: [0.18, 0.32], colors: [[WHITE, [120, 220, 255]], [WHITE, [255, 240, 140]]], drag: 6, trail: 0.06 },
      { shape: "glow", count: 1, speed: [0, 4], life: [0.12, 0.2], size: [0.6, 1.1], sizeEnd: [0.2, 0.3], colors: [[WHITE, [90, 190, 255]]], alpha: 0.7 },
    ],
  },
  cards: {
    "AWL-AT-019": E.on(act("배드맨 퍼니시", { hit: [kick(60, { size: 2.2, c: GOLD }), ...punch({ size: 1.8, t: 40 }), ...charged()], counter: [...smash({ size: 2.2 }), zap({ size: 2.4, t: 50 }), ...charged()] }), { n2: E.cast("volt", E.up()) }),
    "AWL-AT-021": E.on(act("윙스타", { hit: [slash(-25, { size: 2.9, c: GOLD }), slash(25, { size: 2.9, t: 90, flip: true }), glint({ t: 130 })], clash: [slash(0, { at: "mid", size: 1.9, c: GOLD }), zap({ at: "mid", size: 1.4 })] }), { n1: E.cast("arc", E.fixSpeed(true), E.spot("battle", "shield", { size: 1.9, ms: 620, t: 480 })) }),
    "AWL-AT-023": E.on(act("도미네이트", { dodge: [...sway(-1), art("lightning", { at: "self", aim: false, size: 2.6, y: -0.6, wipe: "down", ms: 420 })] }), { n1: [E.me("volt", { size: 2.1, ms: 420 }), ...E.catching("lightning", { size: 1.3 }), E.spot("rivalHand", "volt", { size: 2, ms: 360, t: 740 })] }),
    "AWL-SP-001": act("올 인 차지", { ab: [zap({ at: "self", size: 2, ms: 700, c: RED }), art("lightning", { at: "self", aim: false, size: 2.8, y: -0.6, wipe: "down", ms: 560, c: RED }), art("ring", { at: "self", aim: false, size: 1.7, grow: [0.5, 1.4], ms: 620, c: RED })] }),
    "CB01-AT-009": act("오버 라이트닝 차지", { ab: [...[-0.5, 0, 0.5].map((x, i) => art("lightning", { at: "self", aim: false, size: 2.8, x, y: -0.6, wipe: "down", ms: 460, t: i * 110 })), zap({ at: "self", size: 2.2, ms: 700, t: 120 })] }),
    "CB02-AT-015": act("볼트 스톰프", { hit: [drop("foot", { size: 1.5, angle: 180, c: GOLD }), ...slam({ size: 2 }), zap({ size: 2.4, t: 40 })], clash: [art("foot", { at: "mid", size: 1.2, ms: 420 }), zap({ at: "mid", size: 1.6 })] }),
    "DFR-AT-015": E.on(act("스톰슬레이어", { hit: [...thunder(), slash(-40, { size: 3.4, c: GOLD, t: 60 }), slash(40, { size: 3.4, t: 150, flip: true }), whirl({ size: 3, spin: 300, t: 60, alpha: 0.7 })], clash: [slash(0, { at: "mid", size: 2.2, c: GOLD }), zap({ at: "mid", size: 2 })] }), { n1: [E.me("lightning", { size: 3.4, y: -1.1, wipe: "down", reveal: 0.15, ms: 460 }), E.me("volt", { size: 2.4, ms: 420, t: 80 }), E.spot("rivalBattle", "shield", { size: 1.8, ms: 420, t: 300, c: [170, 190, 255] }), E.spot("rivalBattle", "shards", { size: 2.2, grow: [0.4, 1.3], ms: 560, t: 560, c: [170, 190, 255] }), E.up("battle", { t: 380, size: 1.9 }), E.spot("battle", "volt", { size: 2.2, ms: 420, t: 460 })], n2: [...E.breaking(), E.fly("self", "hand", "lightning", { size: 1, t: 760 }), E.spot("hand", "volt", { size: 1.6, ms: 360, t: 780 })] }),
    "LMI-AT-016": E.on(hit("스톰브링거", art("lightning", { aim: false, size: 4.4, x: -0.6, y: -1.9, wipe: "down", ms: 380, t: -80 }), art("lightning", { aim: false, size: 4.4, x: 0.6, y: -1.9, flip: true, wipe: "down", ms: 380 }), ...thunder({ t: 90 }), ...smash({ size: 2.6, t: 110 })), { n2: E.cast("lightning", E.fixSpeed(), E.gains("clash")) }),
    "ST2-001": E.on(hit("하이 잽", ...punch({ size: 1.3, ms: 260 }), zap({ size: 1.4, t: 30 }), ...charged()), { n1: E.cast("fist", E.link(), E.spot("battle", "volt", { size: 2, ms: 460, t: 560 })), n2: E.cast("fist", E.giveFp(3), E.cardsTo("battle", "list", 1, { t: 860 })) }),
    "ST2-002": E.on(hit("패니 슬라이드", cut(0, { y: 0.35, size: 1 }), dust({ size: 2.3, y: 0.3 }), zap({ size: 1.6, t: 60 }), ...charged()), { n1: E.cast("sweep", E.faster()) }),
    "ST2-003": E.on(act("터닝 와이드", { hit: [kick(-90, { size: 2.6 }), kick(90, { size: 2.6, t: 90 }), zap({ size: 1.7, t: 90 }), ...charged()], dodge: [whirl({ at: "self", size: 1.7, spin: 360 })] }), { n1: E.cast("swirl", E.steady()) }),
    "ST2-004": E.on(hit("루트킷", ...punch({ size: 1.6 }), art("reticle", { aim: false, size: 1.9, spin: 90, ms: 560, grow: [1.2, 0.8] }), zap({ size: 1.7, t: 80 }), ...charged()), { n1: E.cast("reticle", E.verdict("battle", { c: [130, 150, 255] })), n2: E.cast("volt", E.link()) }),
    "ST2-006": act("루시드 디거", { hit: [art("spear", { size: 2.4, y: 0.6, drift: [0, -0.7], ease: "in", ms: 340, t: -200, fade: 0.8, c: GOLD }), pierce({ size: 2.6 }), art("shards", { size: 2, grow: [0.4, 1.3], ms: 560, c: [190, 170, 140] }), ...charged()], dodge: sway(-1) }),
    "ST2-007": E.on(hit("브레이스윙", slash(180, { size: 2.9, c: GOLD }), dust({ size: 2.4, y: 0.3 }), zap({ size: 1.6, t: 70 }), ...charged()), { n1: E.cast("arc", E.after(3), E.fetch("list", "hand", 1, { t: 760 })) }),
    "ST2-008": E.on(act("백 샷", { hit: [slash(120, { size: 2.6, c: GOLD }), ...punch({ size: 1.9, t: 60 }), ...charged()], clash: [slash(0, { at: "mid", size: 1.8, c: GOLD }), p("metal", 0.8, { at: "mid" })] }), { n1: E.cast("arc", E.gains("dodge"), E.spot("battle", "crack", { size: 1.7, wipe: "out", ms: 620, t: 680, alpha: 0.7 })) }),
    "ST2-009": E.on(hit("그라인더 슬링", whirl({ size: 3, spin: 540, c: GOLD, ms: 680 }), ...smash({ size: 2.5, t: 130 }), zap({ size: 2.4, t: 160 }), ...charged(180)), { n2: E.cast("swirl", E.after(3), E.paced({ t: 460 })) }),
    "ST2-010": E.on(act("차징 배리어", { guard: [...wall({ size: 1.3 }), zap({ at: "self", size: 2 })], clash: [...wall({ size: 1.3 }), ...thunder({ at: "self", size: 3 })] }), { n1: [E.fly("hand", "self", "card", { size: 0.7, t: 300, ms: 300 }), E.me("volt", { size: 2.2, ms: 420, t: 300 }), E.down("rivalBattle", { t: 480 }), ...E.gainFp(6, {}, "volt")], n2: [E.me("volt", { size: 2, ms: 420, alpha: 0.7 }), ...E.breaking()] }),
    "UNC-AT-016": E.on(act("파워풀 스윕", { hit: [slash(170, { size: 3.1, c: GOLD }), kick(180, { size: 2.6, t: 50 }), dust({ size: 2.6, y: 0.3, t: 60 }), ...charged()], dodge: [slash(90, { at: "self", size: 2, c: GOLD }), ...sway(1)] }), { "n1-dodge": E.cast("sweep", E.spot("battle", "crack", { size: 1.9, wipe: "out", ms: 760, t: 260 })), "n1-break-after-use": E.cast("sweep", E.breaking()), n2: E.cast("volt", E.fly("lumen", "battle", "volt", { size: 0.9, n: 2, t: 480 }), E.up("battle", { t: 480 })), n3: E.cast("arc", E.noCatch()), n4: E.cast("arc", E.noGet()) }),
    "UNC-AT-017": E.on(act("인스턴트 스매시", { hit: [slash(90, { size: 2.7, c: GOLD }), ...smash({ size: 2, t: 40 }), ...charged()], clash: [...punch({ at: "mid", size: 1.7 }), zap({ at: "mid", size: 1.6 })] }), { n1: E.cast("volt", E.fixSpeed(), E.verdict("battle", { t: 560 })), n2: E.cast("burst", E.shatter("hand", 1)), n3: E.cast("lightning", E.fly("battle", "hand", "volt", { size: 1, t: 560 }), E.up("hand", { t: 560 })) }),
    "UNC-AT-018": E.on(hit("기어체인지", art("gear", { aim: false, size: 1.9, spin: 200, ms: 620, c: GOLD }), ...punch({ size: 1.6 }), zap({ size: 1.6, t: 60 }), ...charged()), { n1: E.cast("gear", E.verdict()) }),
    "ST2-005": E.on({
      name: "차징 스매시",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", scale: 1.4, ms: 380, branches: 3 }, { do: "burst", at: "target", preset: "blast", t: 20 }] },
    }, { n1: E.cast("volt", E.paced()), n2: E.cast("lightning", E.fixSpeed(true), E.unblockable()) }),
    "CRS-AT-024": E.on({
      name: "루트아스트라",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "volt", y: 0.5, reach: 1.3, tilt: -0.1, density: 3, sweep: 200 }] },
    }, { n2: E.cast("star", E.verdict(), E.become("volt")), n3: E.cast("volt", E.bind("list")) }),
    "CB01-AT-010": E.on({
      name: "하이 볼티지",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "bolt", from: "sky", to: "target", scale: 1.2, ms: 460 }] },
    }, { n1: E.cast("lightning", E.after(3), E.steady()) }),
  },
  states: {
    charge: {
      name: "차지",
      onset: [{ do: "bolt", from: "sky", to: "self", rise: 1.6, ms: 460 }],
      aura: [{ preset: "volt", rate: 40, where: "edge" }],
      arcs: { every: 1700, ms: 260, scale: 0.35 },
    },
  },
});
