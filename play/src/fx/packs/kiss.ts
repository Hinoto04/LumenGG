import { act, art, cross, cut, drop, glint, grab, hit, icon, kick, p, punch, shot, slam, slash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 키스: 예고장 카드 조각 */
const WHITE: [number, number, number] = [255, 255, 255];

const MOON: [number, number, number] = [255, 235, 150];
const PINK: [number, number, number] = [255, 110, 190];
/** 예고장이 날아가 박힌다 */
const calling = (n = 1, c: [number, number, number] = PINK) => shot("card", { size: 0.75, n, gap: 70, scatter: [0.9, 0.7], spin: 380, c });
/** 색마다 다른 특수 카드: 카드가 부채처럼 펼쳐진다 */
const fanOut = (c: [number, number, number]) => [art("card", { at: "self", aim: false, size: 0.95, n: 5, gap: 45, fan: 120, y: -0.15, grow: [0.5, 1.05], ms: 820, c }), glint({ at: "self", size: 1.7, c, t: 120 })];

export default definePack({
  character: "키스",
  theme: { hue: 42, color: [255, 190, 50] },
  base: {
    attack: [slash(35), p("cardBurst", 0.5)],
    hand: [slash(40), p("cardBurst", 0.45, { t: 40 })],
    foot: [kick(-20, { c: MOON })],
    heavy: [art("crescent_moon", { aim: false, size: 2.4, grow: [0.6, 1.1], ms: 620, alpha: 0.6, c: MOON })],
    guard: [...wall(), p("cardBurst", 0.5, { at: "self" })],
    dodge: [...sway(1), p("cardBurst", 0.45, { at: "self" })],
    deflected: [art("card", { at: "mid", size: 0.6, spin: 300, ms: 460 })],
    ability: fanOut([255, 190, 50]),
    place: fanOut([255, 190, 50]),
    extra: [calling(1), ...punch({ size: 1.1, c: PINK })],
  },
  presets: {
    /** 디트로이트 래빗: 빈 카드 조각이 흩어진다 */
    cardBurst: [
      { shape: "card", count: 14, speed: [30, 80], life: [0.7, 1.2], size: [1.2, 1.8], colors: [[WHITE, [230, 220, 240]], [[255, 120, 140], [200, 40, 70]]], g: 30, drag: 2.2, spin: 5, alpha: 0.95 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.18, 0.2], size: [4, 4], sizeEnd: [11, 12], colors: [[WHITE, [255, 140, 170]]], alpha: 0.85 },
      { shape: "spark", count: 12, speed: [50, 110], life: [0.2, 0.4], size: [0.25, 0.4], colors: [[WHITE, [255, 170, 190]]], drag: 3, trail: 0.04 },
    ],
    /** 예고(키스): 빈 카드 조각이 꽃잎처럼 팔랑이며 내려앉는다(계속 뿜는다) */
    notice: [
      { shape: "card", count: 1, speed: [4, 10], life: [2, 3], size: [1.2, 1.8], colors: [[[255, 140, 230], [200, 60, 180]], [[235, 240, 255], [170, 180, 210]]], g: 6, drag: 1.4, spin: 1.2, wobble: 1.4 },
      { shape: "glow", count: 1, speed: [2, 6], life: [0.6, 1], size: [0.3, 0.5], sizeEnd: [0.1, 0.15], colors: [[WHITE, [255, 150, 230]]], g: 4, drag: 2, alpha: 0.8 },
    ],
    noticeBurst: [
      { shape: "card", count: 16, speed: [20, 60], life: [1.2, 2], size: [1.4, 2.2], colors: [[[255, 140, 230], [200, 60, 180]], [[235, 240, 255], [170, 180, 210]]], g: 18, drag: 2, spin: 3, wobble: 0.8 },
      { shape: "star", count: 12, speed: [20, 60], life: [0.5, 0.9], size: [0.8, 1.4], sizeEnd: [0.2, 0.3], colors: [[WHITE, [255, 150, 230]], [WHITE, [210, 220, 255]]], drag: 2.4, spin: 3 },
    ],
  },
  cards: {
    "AWL-AT-030": E.on(hit("니어 커팅", cut(10, { y: 0.2, size: 0.95 }), cut(-14, { y: 0.35, size: 0.95, t: 70, flip: true }), p("cardBurst", 0.5, { t: 80 })), { n1: E.cast(["cut", PINK], E.discardRival(1, { c: PINK })), n2: E.cast(["shards", PINK], E.noGet(), E.noGet(true)) }),
    "AWL-AT-031": E.on(hit("버니 잼", ...punch({ size: 1.5 }), icon("rabbit", { size: 1.2, c: PINK, t: 50 })), { n1: E.cast(["rabbit", PINK], E.steady({ c: PINK })), "n2-speed": E.cast(["rabbit", PINK], E.faster({ c: PINK })), "n2-dodge-fp": E.cast(["rabbit", PINK], E.loseFp(4)) }),
    "AWL-AT-032": E.on(hit("미러스 스텝", art("shards", { size: 2.7, grow: [0.5, 1.3], ms: 700, c: [210, 225, 255] }), slash(45, { size: 2.7 }), slash(-45, { size: 2.7, t: 80, flip: true })), { n1: E.cast("shards", E.fly("battle", "rivalBattle", "dial", { size: 1.2, aim: false, spin: 200, t: 620, c: PINK }), E.fly("rivalBattle", "battle", "dial", { size: 1.2, aim: false, spin: -200, t: 620, c: MOON })) }),
    "AWL-AT-033": E.on(act("키싱 유♥", { any: [art("card", { at: "self", aim: false, size: 0.8, n: 6, gap: 60, scatter: [1.6, 1], spin: 160, drift: [0, 0.4], ms: 900, c: PINK }), p("charm", 0.7, { at: "self" })] }), { n1: [E.fly("lumen", "self", "card", { size: 0.7, spin: 360, ms: 320, t: 320, c: MOON }), E.fly("self", "lumen", "card", { size: 0.7, spin: -360, ms: 320, t: 360, c: PINK }), p("charm", 0.8, { at: "rivalBattle", t: 420 }), ...E.bounce(480, { c: PINK }), ...E.redo(640)] }),
    "AWL-SP-002": act("홍련의 루비에트", { ab: fanOut([255, 50, 60]) }),
    "CB01-AT-013": E.on(hit("임파서블 엑시트", art("moon", { aim: false, size: 3.4, y: -0.2, grow: [0.85, 1], ms: 900, fade: 0.6, alpha: 0.55, c: MOON, t: -160 }), slash(-30, { size: 3.4 }), slash(30, { size: 3.4, t: 100, flip: true }), calling(5), p("confetti", 0.8, { t: 120 })), { n1: [E.me("moon", { size: 2.2, alpha: 0.6, ms: 900, c: MOON }), E.cardsTo("hand", "lumen", 3, { c: PINK })], n2: [E.me("moon", { size: 2, alpha: 0.5, ms: 760, c: MOON }), E.up("battle"), E.spot("battle", "lines", { size: 2.4, ms: 560, t: 360, alpha: 0.6 })], n3: [E.cardsTo("lumen", "hand", 3, { c: PINK, t: 560 }), ...E.breaking({ c: MOON })] }),
    "CB01-AT-014": E.on(hit("캐치 더 문", ...grab({ size: 2.2, c: MOON }), art("crescent_moon", { aim: false, size: 2.4, spin: 60, ms: 760, c: MOON, t: 40 })), { n1: E.cast(["crescent_moon", MOON], E.giveFp(4, { c: MOON }), E.cardsTo("lumen", "side", 1, { t: 860, c: PINK, alpha: 0.8 })) }),
    "CB01-AT-015": act("광증의 매드니스", { ab: fanOut([170, 60, 255]) }),
    "CRS-AT-029": E.on(hit("트리키 스텝", kick(-60, { size: 2.2, c: MOON }), kick(60, { size: 2.2, c: MOON, t: 90, flip: true }), p("cardBurst", 0.45, { t: 60 })), { n1: E.cast(["sweep", PINK], E.discard(1, { c: PINK, t: 480 }), E.fetch("list", "hand", 1, { t: 880 })), n2: E.cast(["card", PINK], E.cardsTo("hand", "side", 1, { t: 480, c: PINK }), E.cardsTo("side", "hand", 1, { t: 860, c: MOON })) }),
    "DFR-AT-018": act("럭키 데이즈", { ab: [...fanOut([255, 210, 80]), icon("star5", { at: "self", size: 1.4, spin: 70, t: 100 }), p("confetti", 0.9, { at: "self" })] }),
    "LMI-AT-023": E.on(hit("스틸 스윙", slash(-60, { size: 2.9 }), calling(1, [255, 215, 90]), ...punch({ size: 1.6, t: 50 })), { n1: E.cast(["card", PINK], E.fly("rivalList", "battle", "card", { size: 0.95, spin: 380, ms: 440, t: 640, c: PINK }), E.spot("battle", "combo", { size: 1.9, wipe: "right", ms: 560, t: 660 })), n2: E.cast(["arc", MOON], E.cardsTo("battle", "hand", 1, { t: 660, c: MOON })) }),
    "LMI-AT-024": act("서풍의 제피르", { ab: [...fanOut([90, 240, 150]), whirl({ at: "self", size: 1.8, c: 140, alpha: 0.6 })] }),
    "ST4-001": hit("어피어런스 블레이드", calling(1), cut(35, { size: 0.9 }), glint({ size: 1.4, t: 60 })),
    "ST4-002": E.on(act("벨지언 킥", { hit: [kick(165, { size: 2.5, c: MOON }), ...punch({ size: 1.5, t: 50 })], dodge: [...sway(-1), icon("rabbit", { at: "self", size: 0.9, c: PINK })] }), { n1: E.cast(["foot", PINK], E.spot("list", "star", { size: 1.6, ms: 420, t: 140, c: PINK }), E.catching("card", { c: PINK, spin: 300 })) }),
    "ST4-004": E.on(act("키스 슈타이너", { hit: [...grab({ size: 2.1 }), kick(180, { size: 2.6, c: MOON, t: 120 }), ...slam({ size: 2, t: 170 })], dodge: sway(1) }), { n1: E.cast(["burst", PINK], E.fetch("list", "battle", 1, { c: PINK }), E.discard(2, { t: 860 }), E.noGet(false, 640)) }),
    "ST4-006": E.on(act("래빗 스탬프", { hit: [drop("foot", { size: 1.4, angle: 180, c: PINK }), art("ring", { size: 2.2, grow: [0.3, 1.2], ms: 420 }), icon("rabbit", { size: 1.4, c: PINK, t: 60 })], dodge: [art("thrust", { at: "self", aim: false, size: 2.1, drift: [0, -0.5], wipe: "up", trail: true, ms: 440, c: MOON }), icon("rabbit", { at: "self", size: 0.9, c: PINK, y: -0.6 })] }), { n1: E.cast(["rabbit", PINK], E.fly("rivalBattle", "battle", "star", { size: 0.7, n: 5, gap: 60, scatter: [0.7, 0.5], t: 520, c: PINK }), E.surge("battle", { t: 540, c: PINK })) }),
    "ST4-007": E.on(hit("키스 마킹", kick(20, { size: 2.4, c: MOON }), p("charm", 0.8, { t: 60 }), art("reticle", { aim: false, size: 1.7, spin: 60, ms: 700, c: PINK, t: 60 })), { n1: E.cast(["reticle", PINK], E.paced({ c: PINK })), n2: E.cast(["card", PINK], E.shatter("hand", 2, { c: PINK }), E.fly("hand", "rivalHand", "card", { size: 0.9, n: 2, gap: 100, spin: 400, ms: 340, t: 1040, ease: "in", c: PINK })) }),
    "ST4-008": E.on(act("스틸 배니싱", { hit: [art("smoke", { aim: false, size: 2.6, ms: 700, c: [200, 160, 230], alpha: 0.6 }), slash(70, { size: 2.6 }), slash(-70, { size: 2.6, t: 90, flip: true })], clash: [art("smoke", { at: "self", aim: false, size: 2, ms: 640, c: [200, 160, 230] }), cut(30, { at: "mid", size: 0.7 })] }), { n1: E.cast("smoke", E.soften(), E.discardRival(1, { c: PINK }), E.noGet(true, 520)) }),
    "ST4-009": E.on(hit("시크릿 트릭", calling(4), art("card", { aim: false, size: 0.9, n: 6, gap: 35, fan: 300, ms: 700, grow: [0.4, 1.3], c: PINK, t: 60 }), ...punch({ size: 1.8, t: 60 })), { n2: E.cast(["card", MOON], E.faster({ c: MOON })), n3: E.cast(["card", PINK], E.steady({ c: PINK })) }),
    "ST4-010": E.on(act("래빗 일루젼", { dodge: [icon("rabbit", { at: "self", size: 1.2, x: -0.7, c: PINK, alpha: 0.7 }), icon("rabbit", { at: "self", size: 1.2, x: 0.7, c: PINK, alpha: 0.7, t: 90 }), ...sway(1)] }), { n1: [E.me("rabbit", { size: 1.1, x: -0.5, ms: 560, c: PINK }), E.me("rabbit", { size: 1.1, x: 0.5, ms: 560, t: 80, c: PINK }), ...E.gainFp(3, { size: 0.65, c: PINK }, "rabbit"), E.cardsTo("hand", "battle", 1, { t: 900, c: PINK, alpha: 0.7 })], n2: [E.me("rabbit", { size: 1.2, ms: 560, grow: [1.1, 0.8], c: PINK }), ...E.giveFp(3, { size: 0.65, c: PINK }, "rabbit")] }),
    "ST4-SS1": act("환상의 쟈르갈", { ab: fanOut([255, 110, 190]) }),
    "ST4-SS2": act("매혹의 로돌라", { ab: fanOut([190, 100, 255]) }),
    "ST4-SS3": act("소원의 가온", { ab: fanOut([80, 200, 255]) }),
    "UNC-AT-026": E.on(hit("크로스 캐치", ...cross({ size: 0.95, c: MOON }), p("cardBurst", 0.5, { t: 90 })), { n1: E.cast(["cut", PINK], E.up("battle", { c: PINK })), n2: E.cast(["cut", MOON], E.paced({ c: MOON })) }),
    "UNC-AT-027": E.on(act("시크릿 타임", { any: [art("crescent_moon", { at: "self", aim: false, size: 1.8, spin: 40, ms: 900, c: MOON }), art("smoke", { at: "self", aim: false, size: 1.8, ms: 760, alpha: 0.4, c: [150, 110, 190] })] }), { n1: [E.me("crescent_moon", { size: 1.9, spin: 40, ms: 760, c: MOON }), E.cardsTo("hand", "lumen", 3, { ms: 300, t: 420 }), E.spot("lumen", "smoke", { size: 1.9, ms: 620, t: 420, alpha: 0.4, c: [150, 110, 190] }), E.fly("lumen", "rivalHand", "card", { size: 0.9, spin: 420, ms: 300, t: 960, ease: "in", c: MOON }), E.spot("rivalHand", "burst", { size: 1.5, grow: [0.35, 1], ms: 380, t: 960, c: MOON })] }),
    "UNC-AT-028": E.on(act("스위치!", { guard: [art("card", { at: "self", aim: false, size: 1, x: -0.6, drift: [1.2, 0], spin: 180, ms: 560, c: PINK }), art("card", { at: "self", aim: false, size: 1, x: 0.6, drift: [-1.2, 0], spin: -180, ms: 560 }), ...wall()] }), { n1: [E.spot("hand", "card", { size: 0.9, y: -0.5, drift: [0.4, 0.9], ease: "in", spin: 130, ms: 620, t: 260, c: PINK }), E.spot("hand", "shards", { size: 1.4, grow: [0.4, 1.2], ms: 480, t: 700, c: PINK })], n2: E.breaking({ c: PINK }), n3: [E.me("card", { size: 0.9, n: 5, gap: 40, fan: 120, y: -0.15, grow: [0.5, 1.05], ms: 620, c: PINK }), E.fly("self", "rivalHand", "card", { size: 0.8, n: 6, gap: 50, scatter: [1.3, 0.9], spin: 420, ms: 300, t: 720, ease: "in", c: PINK }), E.spot("rivalHand", "burst", { size: 2.4, grow: [0.35, 1], ms: 460, t: 780 }), p("explosion", 0.7, { at: "rivalHand", t: 780 }), ...E.zeroFp("portrait"), ...E.zeroFp("rivalPortrait")] }, { backlash: E.jolt("target") }),
    "ST4-003": {
      name: "디트로이트 래빗",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "cardBurst" }] },
    },
    "PMP-AT-022": E.on({
      name: "일루전 페스티벌",
      // 카드가 위에서 우수수 쏟아진다
      judged: {
        when: "landed",
        steps: [{ do: "missile", from: "sky", to: "target", count: 6, gap: 70, scatter: [1.4, 0.7], skew: [-0.2, 0.2], ms: 380, arc: 0.04, lift: 0, hue: 330, scale: 0.7, lastScale: 1.2, head: 0.5, trail: "notice", impact: "cardBurst" }],
      },
    }, { n1: E.cast(["card", PINK], E.banish("rivalBattle", { c: PINK })), n2: E.cast(["rabbit", PINK], E.fly("rivalHand", "lumen", "card", { size: 0.95, spin: 420, ms: 460, t: 680, c: PINK }), E.spot("lumen", "ring", { size: 1.6, grow: [0.4, 1.2], ms: 420, t: 700, c: PINK })) }),
    "ST4-005": E.on({
      name: "시프 기믹",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "noticeBurst", scale: 0.7 }] },
    }, { n1: E.cast(["card", MOON], E.fetch("list", "battle", 1, { c: MOON }), E.spot("battle", "combo", { size: 1.9, wipe: "right", ms: 560, t: 700, c: MOON })) }),
  },
  states: {
    advance_notice: {
      name: "예고",
      onset: [{ do: "burst", at: "self", preset: "noticeBurst" }],
      aura: [{ preset: "notice", rate: 2, where: "field", band: [0, 0.45] }],
    },
  },
});
