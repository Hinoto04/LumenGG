import { act, art, beam, blazeSpin, cut, dust, glint, grab, hit, icon, kick, type Opt, p, punch, rake, shot, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 핀프: 쇳조각과 불티. 효과 데미지 미사일(파츠에서 발사)은 아직 anim/charFx.ts 코드 */
const WHITE: [number, number, number] = [255, 255, 255];

const FIRE: [number, number, number] = [255, 150, 45];
const STEEL: [number, number, number] = [185, 200, 185];
const lock = (o: Opt = {}) => art("reticle", { aim: false, size: 2, spin: -90, grow: [1.4, 0.85], ms: 560, t: -190, fade: 0.65, ...o });
/** 파츠 결합: 조준 문양이 맞물리고 톱니가 돈다 */
const assemble = (name: string, o: Opt = {}) => [art("gear", { at: "self", aim: false, size: 1.7, spin: 130, ms: 900, alpha: 0.7, c: STEEL }), icon(name, { at: "self", size: 1.2, ms: 820, t: 80, ...o }), p("assemble", 0.6, { at: "self" })];
const boom = (size = 2, t = 0) => [...punch({ size, c: FIRE, t }), p("explosion", 0.5, { t })];

export default definePack({
  character: "핀프",
  theme: { hue: 82, color: [150, 240, 45] },
  base: {
    attack: [lock(), ...boom(1.7)],
    hand: [art("fist", { size: 1.4, y: 1.2, drift: [0, -1.2], ease: "in", ms: 300, t: -240, fade: 0.9, c: STEEL }), ...punch({ size: 1.7 }), p("metal", 0.6)],
    foot: [kick(-20), p("metal", 0.6)],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.7 })],
    guard: [...wall(), p("metal", 0.6, { at: "self" })],
    dodge: [...sway(1), p("exhaust", 0.6, { at: "self" })],
    deflected: [p("metal", 0.7, { at: "mid" }), glint({ at: "mid", size: 1.1 })],
    ability: assemble("reticle"),
    place: assemble("reticle"),
    extra: boom(1.3),
  },
  presets: {
    /** 제로 슈트(핀프): 장갑이 벗겨진 기체에서 붉은 경고 빛과 불티(계속 뿜는다) */
    exposed: [
      { shape: "glow", count: 1, speed: [0, 3], life: [0.4, 0.7], size: [2, 3], sizeEnd: [3.5, 4.5], colors: [[[255, 90, 80], [160, 20, 20]]], alpha: 0.6 },
      { shape: "spark", count: 1, speed: [30, 70], life: [0.2, 0.4], size: [0.2, 0.32], colors: [[WHITE, [120, 230, 255]], [WHITE, [255, 200, 80]]], g: 120, drag: 1.6, trail: 0.05 },
    ],
    /** 파츠가 떨어짐(핀프): 쇳조각과 불티 */
    scrap: [
      { shape: "shard", count: 14, speed: [20, 60], life: [0.6, 1], size: [0.6, 1.3], colors: [[[200, 210, 225], [90, 100, 115]], [[160, 170, 185], [60, 66, 80]]], g: 140, drag: 1.2, spin: 10, jitter: 2 },
      { shape: "spark", count: 18, speed: [50, 130], life: [0.25, 0.55], size: [0.25, 0.45], colors: [[WHITE, [255, 200, 80]]], g: 150, drag: 1.6, trail: 0.05 },
      { shape: "smoke", count: 5, speed: [4, 12], life: [0.8, 1.2], size: [1.8, 2.4], sizeEnd: [4, 5.5], colors: [[[140, 140, 150], [60, 60, 66]]], g: -6, drag: 1.6, alpha: 0.4, stagger: 0.06 },
    ],
  },
  cards: {
    "CB03-AT-029": E.on(hit("도펠슈베르터 츠바이", cut(40, { size: 1 }), cut(-40, { size: 1, t: 70, flip: true }), glint({ size: 1.8, t: 100 })), { n1: E.cast("cut", E.fly("lumen", "rivalHand", "rocket", { size: 0.9, n: 2, gap: 120, ms: 420, t: 1020, ease: "in", c: FIRE })), n2: E.cast(["gear", STEEL], E.fetch("list", "hand", 1), E.breaking({ alpha: 0.8 })) }),
    "CB03-AT-030": E.on(hit("테크 블래스터", ...beam({ size: 0.5 }), art("splash", { size: 1.9, grow: [0.4, 1.2], ms: 460, t: 40 })), { n1: E.cast("beam", E.discard(1, { t: 460 }), E.strike("beam", 2, { size: 1.1 })), n2: E.cast(["gear", STEEL], E.after(3), E.fetch("list", "hand", 1, { t: 780 })) }),
    "CB03-AT-031": act("R ARM: 리볼버 런처", { ab: assemble("rocket", { size: 1.4, c: FIRE }), place: assemble("rocket", { size: 1.4, c: FIRE }) }),
    "CB04-AT-032": E.on(hit("지거 임팩트", art("fist", { size: 2.2, y: 1.3, drift: [0, -1.3], ease: "in", ms: 300, t: -240, fade: 0.9, c: STEEL }), ...smash({ size: 2.7 }), art("crack", { size: 2.6, wipe: "out", ms: 820, t: 40 }), p("metal", 0.9)), { n1: E.cast("fist", E.after(3), E.laterFp(4)) }),
    "CB04-AT-033": hit("판처 라이서", rake(20, { size: 2.6 }), slash(-30, { size: 2.8, t: 60 }), p("metal", 0.8, { t: 60 })),
    "CB04-AT-034": act("OPTION: 팡 하켄", { ab: assemble("fangs", { size: 0.8 }), place: assemble("fangs", { size: 0.8 }) }),
    "DFR-AT-043": act("어셈블리 애드", { ab: [art("gear", { at: "self", aim: false, size: 1.6, x: -0.4, spin: 180, ms: 900 }), art("gear", { at: "self", aim: false, size: 1.1, x: 0.65, y: -0.4, spin: -260, ms: 900, c: STEEL }), p("assemble", 0.8, { at: "self" })] }),
    "DFR-AT-044": act("LEG: 호버 부스터", { ab: assemble("blaze", { size: 1.4, angle: 180, y: 0.5 }), place: assemble("blaze", { size: 1.4, angle: 180, y: 0.5 }) }),
    "DFR-AT-045": act("L ARM : 프로텍터 실드", { ab: assemble("shield", { size: 1.6 }), place: assemble("shield", { size: 1.6 }) }),
    "RFS-AT-013": E.on(hit("라스트 워드", ...beam({ size: 1.2 }), art("ring", { size: 4, grow: [0.3, 1.2], ms: 760, t: 60 }), ...smash({ size: 3.4, c: [230, 255, 190], t: 40 }), p("explosion", 1.3, { t: 60 })), { n1: E.cast("mech", E.fixSpeed(), E.fly("lumen", "side", "gear", { size: 0.9, n: 4, gap: 80, spin: 300, t: 560, c: STEEL }), E.spot("lumen", "shards", { size: 1.8, grow: [0.4, 1.3], ms: 520, t: 520, c: STEEL })) }),
    "RFS-AT-014": act("R ARM: 파워 건틀릿", { ab: assemble("fist"), place: assemble("fist") }),
    "RFS-AT-015": act("L ARM: 어질리티 핸즈", { ab: assemble("claws"), place: assemble("claws") }),
    "RFS-AT-016": act("LEG: 캐터필러 레그", { ab: assemble("gear", { spin: -200 }), place: assemble("gear", { spin: -200 }) }),
    "RFS-AT-017": act("OPTION: 제트팩", { ab: assemble("wing", { c: FIRE }), place: assemble("wing", { c: FIRE }) }),
    "RFS-AT-018": act("R ARM: 멧서 슈나이더", { ab: assemble("sword", { size: 1.7, angle: 30 }), place: assemble("sword", { size: 1.7, angle: 30 }) }),
    "RFS-AT-019": act("L ARM: 앤서 캐논", { ab: assemble("reticle", { spin: 90 }), place: assemble("reticle", { spin: 90 }) }),
    "RFS-AT-020": E.on(hit("부스터 펀치", shot("fist", { size: 1.5, ms: 280, c: STEEL }), ...boom(2), art("lines", { size: 2.8, ms: 340, alpha: 0.6 })), { n1: E.cast(["gear", STEEL], E.fly("lumen", "side", "gear", { size: 0.9, spin: 300, t: 560, c: STEEL }), E.gainFp(2, { t: 860 })), n2: E.cast("fist", E.fly("side", "lumen", "gear", { size: 0.9, spin: 300, t: 560, c: STEEL }), E.spot("lumen", "reticle", { size: 1.8, spin: 90, grow: [1.4, 0.9], ms: 620, t: 480 })) }),
    "RFS-AT-021": E.on(hit("미사일 스톰", lock({ size: 2.4 }), shot("rocket", { size: 0.8, n: 6, gap: 50, scatter: [1.6, 1.1], ms: 300, c: STEEL }), art("burst", { size: 1.2, n: 6, gap: 50, t: -125, scatter: [1.6, 1.1], ms: 300, fade: 0.3, c: FIRE }), p("explosion", 0.7, { t: 200 })), { n1: E.cast("reticle", E.verdict()), n2: E.cast(["rocket", FIRE], E.discard(3, { t: 540 }), E.surge("battle", { t: 640, c: FIRE })) }),
    "RFS-AT-022": E.on(hit("마그나 탱크", ...smash({ size: 2.4, c: FIRE }), dust({ size: 3, t: 60 }), p("metal", 0.9)), { n1: E.cast(["burst", FIRE], E.fly("portrait", "battle", "star", { size: 0.6, n: 5, gap: 50, scatter: [0.6, 0.4], t: 480 }), E.up("battle", { t: 500, size: 1.8 })) }),
    "RFS-AT-023": E.on(hit("히트 매니퓰레이터", ...grab({ size: 1.8, c: FIRE }), blazeSpin({ size: 2.1, c: FIRE, t: 80 })), { n1: E.cast(["flame", FIRE], E.fly("lumen", "side", "gear", { size: 0.9, spin: 300, t: 480, c: STEEL }), E.combo("battle", { t: 480, c: FIRE }), E.up("battle", { t: 760, c: FIRE })) }),
    "RFS-AT-025": E.on(hit("복서 건", art("burst", { size: 1.1, n: 4, gap: 55, t: -80, scatter: [0.9, 0.7], ms: 260, fade: 0.3, c: FIRE }), art("thrust", { at: "self", to: "target", size: 0.7, n: 4, gap: 55, scatter: [0.8, 0.6], ms: 150, c: FIRE }), p("metal", 0.6)), { n1: E.cast("fist", E.discard(1, { t: 460 }), E.strike("fist", 2)) }),
    "RFS-AT-026": E.on(hit("스트러글 슛", art("thrust", { at: "self", to: "target", size: 1, ms: 160, c: FIRE }), ...punch({ size: 1.4, c: FIRE }), glint({ size: 1.5 })), { n2: E.cast("thrust", E.giveFp(5)) }),
    "RFS-AT-027": E.on(act("풀 퍼지", { any: [art("shards", { at: "self", aim: false, size: 2.6, grow: [0.4, 1.4], spin: 40, ms: 860, c: STEEL }), art("ring", { at: "self", aim: false, size: 2.2, grow: [0.4, 1.3], ms: 620 }), p("exhaust", 0.8, { at: "self" })] }), { n1: [E.me("mech", { size: 2, grow: [0.95, 1.05], ms: 560, fade: 0.5, c: STEEL }), E.me("shards", { size: 2.8, grow: [0.3, 1.5], spin: 60, ms: 760, t: 340, c: STEEL }), E.spot("lumen", "shards", { size: 2.4, grow: [0.35, 1.4], spin: -50, ms: 760, t: 420, c: STEEL }), p("explosion", 0.6, { at: "lumen", t: 420 }), p("exhaust", 0.8, { at: "self", t: 340 })], n2: [E.me("blaze", { size: 2.1, angle: 180, y: 0.5, wipe: "up", ms: 620, c: FIRE }), E.up("battle"), E.fly("self", "hand", "mech", { size: 0.9, t: 820 })], n3: [E.me("gear", { size: 1.7, spin: 260, ms: 760 }), ...E.gainFp(5), ...E.redo(620)] }),
    "RFS-AT-028": E.on(act("라이드 온!", { clash: [...assemble("reticle", { size: 1.7 }), ...wall({ size: 1.3 })] }), { n1: [E.me("mech", { size: 2, wipe: "up", reveal: 0.35, ms: 860, fade: 0.7 }), E.spot("battle", "shield", { size: 2.6, wipe: "out", reveal: 0.3, grow: [0.7, 1.05], ms: 900, t: 260, fade: 0.65 }), E.spot("hand", "shield", { size: 2.2, wipe: "out", reveal: 0.3, grow: [0.7, 1.05], ms: 820, t: 420, fade: 0.65 }), E.spot("battle", "ring", { size: 2.8, grow: [0.4, 1.2], ms: 560, t: 300 })], n2: [E.me("gear", { size: 1.4, x: -0.7, y: -0.5, spin: 260, ms: 960, c: STEEL }), E.me("gear", { size: 1.1, x: 0.75, y: 0.4, spin: -320, ms: 960, c: STEEL }), E.me("mech", { size: 2.4, wipe: "up", reveal: 0.55, ms: 1150, fade: 0.8 }), E.me("reticle", { size: 2.6, spin: 120, grow: [1.3, 0.95], ms: 1050, t: 80, alpha: 0.7 }), p("assemble", 0.9, { at: "self", t: 300 }), E.fly("self", "lumen", "gear", { size: 0.7, n: 4, gap: 110, scatter: [1.6, 0.1], spin: 300, ms: 380, t: 760, c: STEEL }), E.spot("lumen", "ring", { size: 2, grow: [0.4, 1.3], ms: 520, t: 800 })] }),
    "DFR-AT-041": E.on({
      name: "리니어 버스터",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "missile", from: "self", to: "target", ms: 220, arc: 0, lift: 0, hue: 25, head: 1.1, trail: "exhaust", impact: "explosion", scale: 0.8 }] },
    }, { n1: E.cast(["burst", FIRE], E.shatter("hand", 1, { c: FIRE }), E.shatter("list", 1, { c: FIRE }), E.surge("battle", { t: 620 })) }),
    "DFR-AT-042": E.on({
      name: "그라인드 프레스",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "metal", scale: 1.3 }, { do: "burst", at: "target", preset: "scrap", scale: 1.2, t: 60 }] },
    }, { n1: E.cast(["gear", STEEL], E.fly("lumen", "rivalBattle", "gear", { size: 1.1, spin: 360, ms: 380, t: 420, c: STEEL }), E.banish()) }),
    "RFS-AT-024": E.on({
      name: "아머 피어서",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "metal" }] },
    }, { n1: E.cast("thrust", E.fly("lumen", "rivalHand", "rocket", { size: 0.9, n: 3, gap: 100, scatter: [0.6, 0.4], ms: 420, t: 1020, ease: "in", c: FIRE })) }),
    "DFR-AT-040": E.on({
      name: "스핀 드릴",
      hit: { steps: [{ do: "projectile", name: "finf_drill", spin: true, glow: false, sparkHue: 30 }] },
    }, { n1: E.cast(["gear", STEEL], E.spot("lumen", "gear", { size: 1.5, spin: 200, ms: 620, t: 160, c: STEEL }), E.strike("swirl", 3, { size: 1, spin: 500 })) }),
  },
  moves: [
    {
      name: "파츠 장착",
      namePattern: "(^|\\s)(R ARM|L ARM|ARM|LEG|OPTION)\\s*:",
      to: "lumen",
      afterLanding: true,
      steps: [{ do: "sprite", name: "finf_assemble", at: "self", scale: 2.8, ms: 1200, shake: false }],
    },
    {
      // 특성 ①·부스터 펀치·라스트 워드 등으로 파츠가 떨어져 나간다
      name: "파츠 떨어짐",
      namePattern: "(^|\\s)(R ARM|L ARM|ARM|LEG|OPTION)\\s*:",
      from: "lumen",
      notTo: "lumen",
      steps: [{ do: "burst", at: "fromZone", preset: "scrap" }],
    },
  ],
  states: {
    zero_suit: {
      name: "제로 슈트",
      onset: [{ do: "burst", at: "self", preset: "scrap" }],
      aura: [{ preset: "exposed", rate: 9, where: "inside", band: [0.2, 0.8] }],
    },
  },
});
