import { act, art, beam, bite, cross, cut, dust, flurry, glint, grab, hit, kick, p, pierce, punch, rake, slash, smash, sway, thunder, wall, zap } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 울프: 발톱. 처형의 밤 컷인·마무리는 아직 anim/cardFx.ts 코드 */

const RED: [number, number, number] = [255, 45, 60];

export default definePack({
  character: "울프",
  theme: { hue: 212, color: [80, 165, 255] },
  base: {
    attack: [rake(20), p("claw", 0.5)],
    hand: [slash(40, { size: 2.3 }), rake(35, { size: 1.6, t: 50 })],
    foot: [kick(-20), zap({ size: 1.5, t: 50 })],
    heavy: [art("claws", { size: 2.6, angle: -30, flip: true, wipe: "down", trail: true, ms: 480, t: 90, alpha: 0.8 })],
    guard: [...wall(), zap({ at: "self", size: 1.4, alpha: 0.6 })],
    dodge: [...sway(1), zap({ at: "self", size: 1.2, alpha: 0.6 })],
    deflected: [cut(35, { at: "mid", size: 0.5 }), p("metal", 0.5, { at: "mid" })],
    ability: [...bite({ at: "self", size: 0.75, t: 0 })],
    place: [rake(20, { at: "self", size: 1.6 })],
    extra: [rake(-20, { size: 1.5 })],
  },
  // 상흔이 번쩍이며 갈라져 흩어진다
  counters: { howling: [art("cut", { at: "fromZone", aim: false, size: 0.42, angle: 90, grow: [0.8, 1.1], ms: 420, fade: 0.5 }), art("shards", { at: "fromZone", aim: false, size: 0.55, grow: [0.5, 1.4], spin: 25, ms: 480, t: 60, fade: 0.3 })] },
  cards: {
    "AWL-AT-036": E.on(hit("다이스티드", kick(-10, { size: 2.6 }), cut(60, { t: 60 }), cut(-60, { t: 100, flip: true })), { n1: E.cast("claws", E.strike("claws", 1, { size: 1.4 })) }),
    "AWL-AT-037": E.on(act("앱솔루트", { hit: [...cross({ size: 0.95 }), ...punch({ size: 1.5, t: 90 })], counter: [flurry(4), ...cross({ size: 1.1, t: 140 }), glint({ t: 230 })] }), { n1: E.cast("cut", E.up()), n2: E.cast("cut", E.paced(), E.strike("claws", 2, { size: 1.3 }), E.bind("lumen", { t: 640 })) }),
    "AWL-AT-039": E.on(act("컷다운", { hit: [slash(180, { size: 2.8 }), cut(0, { y: 0.3, size: 1, t: 60 }), dust({ y: 0.4 })], clash: [slash(0, { at: "mid", size: 1.9 }), p("metal", 0.8, { at: "mid" })] }), { n1: E.cast("arc", E.surge()), n2: E.cast("arc", E.steady()) }),
    "CB01-AT-016": act("사냥 개시", { ab: [art("moon", { at: "self", aim: false, size: 1.9, ms: 1000, fade: 0.6, alpha: 0.55 }), ...bite({ at: "self", size: 0.9, t: 160 })] }),
    "CRS-AT-033": E.on(act("데드네우스", { hit: [pierce({ size: 2.4 }), glint({ size: 1.3, t: 40 })], counter: [pierce({ size: 3.1, c: RED }), ...smash({ size: 2.3, c: RED, t: 40 })] }), { n1: E.cast("thrust", E.surge()), n2: E.cast("thrust", E.steady()), n3: E.cast(["claws", RED], E.strike(["claws", RED], 3, { size: 1.4 }), E.finish({ c: RED })) }),
    "DFR-AT-019": act("처형의 밤", { ab: [art("moon", { at: "self", aim: false, size: 2.1, ms: 1100, fade: 0.6, alpha: 0.7, c: [220, 40, 90] }), rake(15, { at: "self", size: 1.8, c: RED, t: 160 })] }),
    "LMI-AT-027": E.on(hit("라이트닝 라스", ...thunder(), art("lightning", { aim: false, size: 4.2, x: 0.7, y: -1.9, flip: true, wipe: "down", ms: 380, t: 80 }), ...bite({ size: 1.5 }), ...smash({ size: 3, t: 60 })), { n2: E.cast("lightning", E.giveFp(9, {}, "volt")) }),
    "LMI-AT-028": E.on(hit("레이 바즈라", ...beam({ size: 0.4 }), zap({ size: 2.4, t: 50 }), cut(0, { y: 0.3, size: 1.1, t: 60 })), { n1: E.cast("beam", E.strike("lightning", 1, { size: 1.6 }), E.leave("list"), E.bind("list", { t: 760 })) }),
    "PMP-AT-026": E.on(hit("새비지 블레이드", slash(-45, { size: 2.7 }), slash(45, { size: 2.7, t: 80, flip: true }), rake(0, { size: 1.9, t: 160 })), { n1: E.cast("claws", E.bind("portrait")), n2: E.cast("claws", E.become(["moon", [120, 170, 255]])), n3: E.cast(["claws", RED], E.bind("hand"), E.up("battle", { t: 560, c: RED })) }),
    "ST5-001": E.on(hit("울프 커터", slash(35, { size: 2.2 }), rake(35, { size: 1.5, t: 40 })), { n1: E.cast("claws", E.link(), E.up("battle", { t: 700 })) }),
    "ST5-002": E.on(hit("헌팅 헤드", ...grab({ size: 1.9 }), ...bite({ size: 1.1, t: 0 })), { "n1-grab-negated": E.cast("fangs", E.giveFp(5)), "n1-opponent-dodge": E.cast("fangs", E.giveFp(5)), n2: E.cast("fangs", E.paced(), E.up("battle", { t: 560 })) }),
    "ST5-006": E.on(act("울브즈", { hit: [rake(25, { size: 2.2 }), rake(-25, { size: 2.2, t: 90, flip: true })], counter: [rake(25, { size: 2.6 }), rake(-25, { size: 2.6, t: 80, flip: true }), ...bite({ size: 1.4, t: 60 })] }), { n1: E.cast("claws", E.strike("fangs", 1, { size: 1.4 }), E.onHit(E.spot("rivalHand", "claws", { size: 2.2, wipe: "down", trail: true, ms: 420 }))) }),
    "ST5-007": E.on(hit("스트릿 울프", flurry(5, { size: 0.65 }), rake(10, { size: 2.1, t: 220 })), { n1: E.cast("claws", E.steady()), n2: E.cast("claws", E.paced(), E.strike("claws", 1, { size: 1.5 }), E.noGet(false, 520)) }),
    "ST5-008": E.on(hit("데미스 엔드", slash(150, { size: 3.1, c: RED }), cut(0, { size: 1.1, c: RED, t: 90 }), p("wound", 0.8, { t: 80 }), art("ring", { size: 2.4, grow: [0.4, 1.2], ms: 480, c: RED, t: 60 })), { n1: E.cast("arc", E.redo()), n2: E.cast("arc", E.link(), E.down("battle", { t: 700 })) }),
    "ST5-009": E.on(act("체이싱 팽", { hit: [...bite({ size: 1.6, c: RED }), rake(15, { size: 2.6, c: RED, t: 30 }), p("wound", 0.9, { t: 40 })], dodge: [...sway(1), rake(90, { at: "self", size: 1.4, c: RED })] }), { n1: E.cast("fangs", E.fixSpeed(), E.verdict("battle", { t: 560 })), n2: E.cast("fangs", E.breaking()) }),
    "ST5-010": E.on(act("타뷸라", { dodge: [...sway(-1), glint({ at: "self", size: 1.4 })], clash: [...cross({ at: "mid", size: 0.65 }), ...wall()] }), { n1: [E.me("claws", { size: 1.7, wipe: "down", trail: true, ms: 420 }), ...E.onHit(E.spot("rivalHand", "claws", { size: 2.3, angle: 20, wipe: "down", trail: true, reveal: 0.4, ms: 520 })), ...E.gainFp(4), ...E.noCatch(620)], n2: [E.me("shield", { size: 1.9, ms: 460 }), E.spot("rivalBattle", "claws", { size: 2.1, angle: -20, wipe: "down", trail: true, ms: 480, t: 340 }), ...E.onHit(E.spot("rivalHand", "claws", { size: 1.8, angle: 20, wipe: "down", trail: true, ms: 480 })), E.down("rivalBattle", { t: 480 }), ...E.zeroFp("rivalPortrait", { alpha: 0.7 })] }),
    "UNC-AT-031": E.on(act("스태틱 테리토리", { any: [zap({ at: "self", size: 2.2, ms: 620 }), art("ring", { at: "self", aim: false, size: 2, grow: [0.4, 1.3], ms: 620 }), zap({ at: "self", size: 1.6, ms: 420, t: 200 })] }), { n1: [...[0, 150, 300].map((t) => E.me("soundwave", { size: 2.3, grow: [0.35, 1.25], ms: 560, t })), E.travel("self", "lumen", "volt"), E.onMove("self", "lumen", E.spot("toZone", "volt", { size: 2, ms: 520, t: 460 }))], "lumen-break": [...[0, 90, 180, 270, 360].map((t) => E.spot("lumen", "soundwave", { size: 2.2, grow: [0.35, 1.3], ms: 520, t })), E.spot("battle", "lightning", { size: 3.6, y: -1.3, wipe: "down", reveal: 0.14, ms: 460, t: 520 }), E.up("battle", { t: 560, size: 1.9 }), ...E.breaking()] }),
    "UNC-AT-032": E.on(hit("데들리 스파크", cut(5, { y: 0.3, size: 0.95 }), zap({ size: 2.2, t: 40 }), p("voltHit", 0.6)), { n1: E.cast("cut", E.shatter("list", 1)), n2: E.cast("volt", E.link()) }),
    "UNC-AT-033": E.on(act("브루탈 서지", { hit: [rake(30, { size: 2 }), zap({ size: 1.8, t: 60 })], counter: [rake(30, { size: 2.5 }), ...thunder({ t: 90 })] }), { n1: E.cast("volt", E.strike("volt", 1, { size: 1.4 })), n2: E.cast("claws", E.up()), n3: E.cast(["claws", RED], E.up("battle", { c: RED, size: 1.8 })) }),
    "ST5-005": E.on({
      name: "썬더 아르틱",
      judged: { when: "landed", steps: [{ do: "bolt", from: "sky", to: "target", hue: 200, scale: 1, ms: 400 }] },
    }, { n1: E.cast("lightning", E.link()) }),
    "CB01-AT-017": E.on({
      name: "스트롱 블리츠",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact", scale: 1.2 }, { do: "along", at: "target", preset: "claw", y: 0.45, reach: 1.1, tilt: -0.5, density: 2, sweep: 160 }] },
    }, { n1: E.cast("volt", E.strike("volt"), E.loseFp(4)), n2: E.cast("fangs", E.strike("fangs")) }),
    "ST5-003": E.on({
      name: "카인 나시스",
      judged: { when: "landed", steps: [{ do: "along", at: "target", preset: "claw", y: 0.5, reach: 1, tilt: 0.45, density: 1.6, sweep: 140 }] },
    }, { n1: E.cast("cut", E.strike("cut", 2, { size: 0.9 })) }),
    "AWL-AT-038": E.on({
      name: "제트 라이징",
      // 히트·카운터(콤보로 써서 들어간 것 포함) 때 아래에서 긁어 올린다
      judged: { when: "landed", replaceClash: true, steps: [{ do: "claw", pattern: "up" }] },
      combo: { steps: [{ do: "claw", pattern: "up", hold: 900 }] },
    }, { n1: E.cast("claws", E.up("battle", { size: 1.8 })), n2: E.cast("volt", E.after(3)) }),
    "ST5-004": E.on({
      name: "펜리르 스틱스",
      // 카운터·캐치 히트로 콤보를 열면 X자
      comboOpen: { steps: [{ do: "claw", pattern: "x" }] },
    }, { n1: E.cast("claws", E.down("battle"), E.combo("battle", { t: 480 })), n2: E.cast("claws", E.breaking()) }),
  },
});
