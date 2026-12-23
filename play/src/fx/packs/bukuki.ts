import { act, art, bite, cross, cut, hit, icon, kick, p, punch, seal, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 부쿠키: 얼음과 눈 */
const ICE: [number, number, number] = [170, 230, 255];
const WHITE: [number, number, number] = [255, 255, 255];

/** 오로라 */
const AURORA: [number, number, number] = [215, 130, 255];
/** 얼음 결정이 터진다 */
/** 상대에게 서리를 씌운다(효과가 발동할 때) */
const frost = () => [E.spot("rivalBattle", "ice", { size: 2.4, grow: [0.5, 1.05], ms: 820, t: 520, fade: 0.6 }), E.fly("self", "rivalBattle", "snowflake", { size: 0.7, n: 5, gap: 50, scatter: [0.8, 0.6], spin: 240, ms: 380, t: 500, c: ICE }), p("ice", 0.7, { at: "rivalBattle", t: 540 })];
const frozen = (size = 2, t = 0) => [art("ice", { size, grow: [0.35, 1], ms: 620, fade: 0.5, t }), p("ice", 0.6, { t })];

export default definePack({
  character: "부쿠키",
  theme: { hue: 195, color: [100, 215, 255] },
  base: {
    attack: [...frozen(1.8)],
    hand: [...punch({ size: 1.3 }), ...frozen(1.6, 40)],
    foot: [kick(-20), ...frozen(1.5, 60)],
    heavy: [icon("snowflake", { size: 2.6, spin: 60, ms: 760, alpha: 0.7 })],
    guard: [...wall(), icon("snowflake", { at: "self", size: 1.5, spin: 40 })],
    dodge: [...sway(1), p("ice", 0.5, { at: "self" })],
    deflected: [art("ice", { at: "mid", size: 1.1, ms: 420 })],
    ability: [icon("snowflake", { at: "self", size: 1.6, spin: 60, ms: 800 })],
    place: [icon("snowflake", { at: "self", size: 1.7, spin: 60, ms: 800 })],
    extra: frozen(1.3),
  },
  presets: {
    /** 아이시클 필러: 얼음 기둥이 솟는다 */
    icicle: [
      { shape: "shard", count: 22, speed: [70, 150], life: [0.45, 0.8], size: [0.6, 1.1], colors: [[WHITE, ICE], [ICE, [70, 150, 255]]], g: 90, drag: 1.8, angle: -90, spread: 28, spin: 2 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [5, 5], sizeEnd: [13, 14], colors: [[WHITE, [120, 200, 255]]], alpha: 0.85 },
      { shape: "flake", count: 12, speed: [20, 50], life: [0.8, 1.2], size: [0.4, 0.7], colors: [[WHITE, ICE]], g: 8, drag: 2, wobble: 0.8 },
    ],
    /** 서리(부쿠키): 카드 둘레에 반짝이는 얼음 알갱이와 냉기(계속 뿜는다) */
    frost: [
      { shape: "star", count: 1, speed: [0, 3], life: [0.5, 1], size: [0.4, 0.8], sizeEnd: [0.1, 0.2], colors: [[WHITE, ICE]], spin: 1, alpha: 0.9 },
      { shape: "smoke", count: 1, speed: [2, 6], life: [1.2, 1.8], size: [1.2, 1.8], sizeEnd: [3, 4], colors: [[[200, 240, 255], [120, 190, 255]]], g: 6, drag: 1.2, alpha: 0.22 },
    ],
  },
  cards: {
    "CB04-AT-002": E.on(hit("윈터 팽스", ...bite({ size: 1.1 }), ...frozen(1.5, 60)), { n1: E.cast(["fangs", ICE], E.giveFp(2, { c: ICE }), E.cardsTo("lumen", "list", 1, { t: 820, c: ICE })), n2: E.cast(["snowflake", ICE], E.fetch("list", "lumen", 1, { c: ICE })) }),
    "CB04-AT-003": E.on(act("사일런트 아웃", { hit: [cut(-30), ...frozen(1.4, 60)], counter: [...cross(), ...frozen(2, 110)] }), { n2: E.cast(["ice", ICE], E.giveFp(3, { c: ICE })), n3: E.cast(["cut", ICE], E.shatter("list", 1, { c: ICE }), frost()) }),
    "CB04-AT-004": E.on(act("글라스케이트", { hit: [kick(165, { size: 2.5 }), cut(6, { y: 0.4, size: 1, t: 50 }), p("ice", 0.6)], dodge: [cut(0, { at: "self", y: 0.5, size: 0.8 }), ...sway(-1)] }), { n1: E.cast(["sweep", ICE], E.shatter("list", 1, { c: ICE }), E.fetch("side", "lumen", 1, { t: 860, c: ICE })) }),
    "CB04-AT-005": E.on(hit("아이스 블로", ...punch({ size: 2 }), ...frozen(2.2, 40), art("crack", { size: 1.9, wipe: "out", reveal: 0.2, ms: 640, t: 60 })), { n1: E.cast(["ice", ICE], E.spot("lumen", "ice", { size: 1.6, n: 3, gap: 60, scatter: [0.9, 0.1], ms: 620, t: 160, c: ICE }), E.combo("battle", { t: 420, c: ICE })), n2: E.cast(["snowflake", ICE], E.fly("lumen", "battle", "snowflake", { size: 0.8, n: 3, gap: 80, spin: 220, t: 520, c: ICE }), E.spot("battle", "combo", { size: 1.9, wipe: "right", ms: 620, t: 560, c: ICE })) }),
    "CB04-AT-006": E.on(act("글레이셜 블룸", { hit: [art("rose", { aim: false, size: 2, spin: 40, wipe: "out", ms: 820, fade: 0.5, c: AURORA }), ...frozen(2.1, 60)], clash: [seal("bloom_seal", { at: "self", size: 1.9, c: AURORA }), art("ice", { at: "mid", size: 1.5, ms: 560 })] }), { n1: E.cast(["bloom_seal", ICE], E.soften({ c: ICE })), n2: E.cast(["rose", ICE], E.spot("lumen", "shards", { size: 1.6, grow: [0.4, 1.3], ms: 520, t: 160, c: ICE }), E.spot("hand", "shield", { size: 2, grow: [0.75, 1.05], ms: 760, t: 360, c: ICE }), E.gainFp(3, { t: 860, size: 0.6 }, "snowflake")) }),
    "CB04-AT-009": act("트리거 크레바스", { hit: [art("crack", { size: 3, wipe: "out", reveal: 0.25, ms: 900, fade: 0.5, c: AURORA }), art("splinter", { aim: false, size: 2.2, y: -0.2, wipe: "up", reveal: 0.25, ms: 760, t: 80 })], clash: [art("splinter", { at: "mid", aim: false, size: 1.6, wipe: "up", ms: 620 })] }),
    "CB04-AT-011": hit("프로스트본", art("splinter", { aim: false, size: 2.6, y: -0.2, wipe: "up", reveal: 0.22, ms: 860, fade: 0.55 }), icon("snowflake", { size: 2.8, spin: 50, ms: 820, alpha: 0.7, t: 60 }), p("ice", 1)),
    "CB04-AT-012": act("혹한", { hit: [icon("snowflake", { size: 3.2, spin: 90, ms: 900 }), art("swirl", { size: 3, spin: 200, ms: 800, c: AURORA, alpha: 0.7 }), ...frozen(2.2, 80)], dodge: [whirl({ at: "self", size: 1.8, c: AURORA }), p("ice", 0.5, { at: "self" })] }),
    "CB04-AT-007": E.on({
      name: "블리자드",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "frost", y: 0.6, reach: 1.4, tilt: 0.1, density: 2.6, sweep: 260 }, { do: "burst", at: "target", preset: "ice", scale: 0.8, t: 120 }] },
    }, { n2: E.cast(["swirl", ICE], frost()), n3: E.cast(["snowflake", ICE], E.fly("lumen", "battle", "snowflake", { size: 0.8, n: 3, gap: 80, spin: 220, t: 520, c: ICE }), E.spot("battle", "combo", { size: 1.9, wipe: "right", ms: 620, t: 560, c: ICE })) }),
    "CB04-AT-010": E.on({
      name: "아크틱 자벨린",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "self", to: "target", ms: 300, arc: 0.02, lift: 0, hue: 200, head: 0.9, trail: "frost", impact: "ice" }] },
    }, { n2: E.cast(["spear", ICE], E.fetch("list", "lumen", 1, { c: ICE })) }),
    "CB04-AT-008": E.on({
      name: "아이시클 필러",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "icicle", dy: 0.3 }] },
    }, { n1: E.cast(["splinter", ICE], E.gains("clash", { c: ICE })), n2: E.cast(["ice", ICE], E.soften({ c: ICE }), E.spot("battle", "crack", { size: 1.9, wipe: "out", ms: 720, t: 560, c: ICE })) }),
    "CB04-AT-001": E.on({
      name: "설국",
      // 수비 얼티밋: 막아 내는 순간 눈보라가 화면을 쓸고 지나간다
      judged: { when: "any", replaceClash: true, steps: [{ do: "snowstorm", ms: 1800 }] },
    }, { n1: [icon("snowflake", { at: "self", size: 1.9, spin: 80, ms: 860 }), E.spot("rivalBattle", "ice", { size: 2.6, grow: [0.5, 1.05], ms: 900, t: 260, fade: 0.65 }), p("ice", 0.8, { at: "rivalBattle", t: 280 }), ...E.bind("rivalBattle", { t: 420, c: ICE })], n2: [E.me("ice", { size: 1.9, ms: 620 }), ...E.breaking({ c: ICE }), E.spot("rivalHand", "ice", { size: 2.2, grow: [0.5, 1.05], ms: 860, t: 420, fade: 0.6 }), E.spot("rivalHand", "snowflake", { size: 1.3, spin: 80, ms: 820, t: 520, c: AURORA }), { do: "screen", effect: "tint", in: 240, ms: 420, out: 360, strength: 0.35, hue: 200, t: 360 }] }),
    "CB04-AT-013": E.on({
      name: "냉기 방출",
      fpLoss: { steps: [{ do: "sprite", name: "bukuki_ice_burst", at: "target", scale: 2.2, ms: 1000, spin: true, hold: 600 }] },
    }, { n1: [E.me("swirl", { size: 2.3, spin: 240, wipe: "turn", ms: 620 }), E.fly("self", "rivalPortrait", "snowflake", { size: 0.7, n: 7, gap: 60, scatter: [0.9, 0.7], spin: 260, ms: 420, t: 620 }), E.spot("rivalPortrait", "ice", { size: 2, grow: [0.5, 1.05], ms: 760, t: 640, fade: 0.6 })] }),
  },
  states: {
    // 상대에게 거는 상태라 서리가 걸린 쪽 배틀 카드에 그린다
    frost: {
      name: "서리",
      onset: [{ do: "burst", at: "self", preset: "ice", scale: 0.8, amount: 0.6 }],
      aura: [{ preset: "frost", rate: 18, where: "edge" }],
    },
  },
});
