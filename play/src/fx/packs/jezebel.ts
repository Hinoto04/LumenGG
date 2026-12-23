import { act, art, bite, cross, cut, drop, hit, icon, kick, type Opt, p, punch, rake, slam, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 이제벨: 거미와 독 */

const ROSE: [number, number, number] = [255, 60, 130];
const STEEL: [number, number, number] = [220, 205, 220];
/** 핏빛 안개 */
const mist = (size = 2.3, o: Opt = {}) => art("smoke", { aim: false, size, spin: 50, ms: 860, c: [200, 20, 60], alpha: 0.75, ...o });
const snare = (size = 2.2, o: Opt = {}) => art("web", { aim: false, size, wipe: "out", reveal: 0.25, spin: 15, ms: 820, fade: 0.55, ...o });
const brier = (size = 2.1, o: Opt = {}) => art("thorns", { aim: false, size, y: -0.15, wipe: "up", reveal: 0.22, ms: 700, fade: 0.5, ...o });

export default definePack({
  character: "이제벨",
  theme: { hue: 345, color: [240, 30, 85] },
  base: {
    attack: [mist(1.9), cut(35)],
    hand: [slash(35), mist(1.6, { t: 40 })],
    foot: [kick(-20), mist(1.6, { t: 40 })],
    heavy: [snare(2.7, { alpha: 0.7 })],
    guard: [...wall(), snare(1.7, { at: "self", alpha: 0.7 })],
    dodge: [mist(1.7, { at: "self" }), ...sway(1)],
    deflected: [snare(1.1, { at: "mid", ms: 480 })],
    ability: [snare(1.7, { at: "self" }), art("rose", { at: "self", aim: false, size: 0.9, spin: 40, ms: 820 })],
    place: [snare(1.8, { at: "self" })],
    extra: [mist(1.4), p("wound", 0.4)],
  },
  presets: {
    /** 디자이어 키스: 붉은 하트 자국 */
    kissMark: [
      { shape: "heart", count: 10, speed: [20, 55], life: [0.7, 1.1], size: [1.2, 1.8], sizeEnd: [0.4, 0.6], colors: [[[255, 170, 190], [200, 20, 60]]], g: -14, drag: 2.2, wobble: 0.5 },
      { shape: "glow", count: 1, speed: [0, 0], life: [0.2, 0.22], size: [4, 4], sizeEnd: [11, 12], colors: [[[255, 220, 230], [210, 30, 70]]], alpha: 0.85 },
    ],
    /** 블러디 메리: 검붉은 안개와 핏방울 */
    bloodMist: [
      { shape: "smoke", count: 14, speed: [14, 40], life: [1, 1.6], size: [3, 4.2], sizeEnd: [8, 11], colors: [[[150, 10, 30], [40, 0, 10]]], drag: 1.6, alpha: 0.55 },
      { shape: "dot", count: 30, speed: [40, 110], life: [0.5, 0.9], size: [0.35, 0.6], colors: [[[255, 80, 90], [140, 0, 20]]], g: 110, drag: 1.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [26, 30], colors: [[[255, 120, 130], [120, 0, 20]]], alpha: 0.7 },
    ],
  },
  counters: { spider_token: [E.vanish("web", { size: 1.7, drift: [0, 0], c: ROSE })[0]] },
  cards: {
    "CB01-AT-037": E.on(hit("카니발", ...bite({ size: 1.4 }), mist(2.4, { t: 30 }), p("drain", 0.8, { t: 60 })), { n1: E.cast("fangs", E.mend("self", { c: ROSE, t: 260 })), n2: E.cast("web", E.fly("lumen", "rivalBattle", "spider", { size: 0.8, n: 4, gap: 70, scatter: [0.9, 0.5], ms: 420, t: 560 }), E.slower()) }, { healed: [E.mend("target", { c: ROSE })] }),
    "CB01-AT-038": E.on(hit("헌팅 웹", snare(2.6), art("lines", { size: 2.6, grow: [1.3, 0.7], ms: 420, alpha: 0.5 })), { n1: E.cast("web", E.gainFp(2, { size: 0.65 }, "spider")) }),
    "CB02-AT-043": act("아틀리에 오브 페인", { ab: [icon("scissors", { at: "self", size: 1.4, spin: 40, c: STEEL }), snare(1.9, { at: "self", alpha: 0.7 })] }),
    "CB02-AT-044": E.on(hit("데드 폴 램", drop("guillotine", { size: 1.7, c: STEEL }), ...slam({ size: 2.1 }), mist(1.9, { t: 60 })), { n1: E.cast(["guillotine", STEEL], E.fly("lumen", "rivalBattle", "spider", { size: 0.8, n: 4, gap: 70, scatter: [0.9, 0.5], ms: 420, t: 560 }), E.slower()), n2: E.cast(["guillotine", STEEL], E.shatter("list", 1), E.mend("self", { c: ROSE, t: 560 })) }, { healed: [E.mend("target", { c: ROSE })] }),
    "CB02-AT-045": E.on(hit("레드 미스트", mist(3), mist(2.4, { x: 0.6, t: 100, spin: -60 }), p("venom", 0.4)), { n1: E.cast("smoke", E.spot("rivalBattle", "smoke", { size: 2.1, spin: 40, ms: 820, t: 220, alpha: 0.7 }), E.slower({ t: 420 })) }),
    "DFR-AT-035": act("임페일러 베놈", { ab: [brier(1.9, { at: "self", y: 0, ms: 1000 }), mist(1.9, { at: "self", ms: 1000 })] }),
    "DFR-AT-34": E.on(hit("퍼니시먼트 쏜", brier(2.7), p("wound", 0.7, { t: 60 })), { n1: E.cast("thorns", E.undodgeable()), n2: E.cast("thorns", E.up()) }),
    "PMP-AT-001": E.on(hit("테이스팅", ...bite({ size: 0.9 }), p("wound", 0.5, { t: 40 })), { n1: E.cast("fangs", E.loseFp(3)) }),
    "PMP-AT-002": E.on(hit("기괴한 탄생", mist(2.2), snare(1.9), brier(1.4, { t: 80 })), { n1: E.cast("web", E.bleed(4)) }),
    "PMP-AT-003": E.on(hit("애플 하트", art("rose", { aim: false, size: 1.5, spin: 40, wipe: "out", ms: 720, c: [255, 40, 50] }), p("charm", 0.6, { hue: 350, t: 40 })), { n1: E.cast(["rose", ROSE], E.mend("self", { c: ROSE, t: 260 })) }, { healed: [E.mend("target", { c: ROSE }), E.spot("target", "petals", { size: 1.8, spin: 40, ms: 680, c: ROSE })] }),
    "PMP-AT-005": E.on(hit("맞춤 재단", art("scissors", { size: 2, y: 0.7, drift: [0, -0.7], ease: "in", ms: 380, t: -220, fade: 0.75, c: STEEL }), ...cross({ size: 0.85, c: STEEL })), { n1: E.cast(["scissors", STEEL], E.bleed(3), E.drainFp(4, { t: 760 })) }),
    "PMP-AT-006": E.on(hit("스칼렛 기요틴", drop("guillotine", { size: 2.3, c: STEEL, t: -290 }), cut(0, { size: 1.2 }), ...smash({ size: 2, t: 20 }), p("wound", 0.8, { t: 30 })), { n1: E.cast(["guillotine", STEEL], E.bleed(6), E.up("battle", { t: 680 })), n2: E.cast(["guillotine", STEEL], E.fly("lumen", "battle", "spider", { size: 0.7, n: 3, gap: 80, scatter: [0.6, 0.3], ms: 400, t: 480 }), E.faster({ t: 480 })) }),
    "PMP-AT-007": E.on(hit("블러드 메이든", brier(2.2, { angle: 90, x: -0.6, y: 0 }), brier(2.2, { angle: -90, x: 0.6, y: 0 }), mist(2.2, { t: 80 })), { n1: E.cast("thorns", E.bleed(6), E.strike("thorns", 2, { size: 1.3 })), n2: E.cast("thorns", E.bleed(6), E.leave("side", { t: 860 })) }),
    "PMP-AT-008": E.on(hit("아라크네포비아", snare(3.1), p("venom", 0.9), mist(2.2, { t: 80 })), { n2: [snare(2, { at: "self" }), snare(3, { at: "rivalBattle", t: 280, ms: 900 }), E.down("rivalBattle", { t: 460, c: ROSE }), p("venom", 0.7, { at: "rivalBattle", t: 320 })] }),
    "PMP-AT-009": E.on(hit("피의 만찬", ...bite({ size: 1.7 }), mist(3, { t: 30 }), art("rose", { aim: false, size: 2, spin: 60, wipe: "out", ms: 860, c: ROSE, t: 70 }), p("wound", 1, { t: 40 })), { n1: E.cast("fangs", E.bleed(7)), n2: E.cast(["rose", ROSE], E.fly("battle", "self", "droplet", { size: 0.55, n: 5, gap: 60, scatter: [0.7, 0.5], ms: 380, t: 420 }), E.mend("self", { c: ROSE, t: 460 })) }, { healed: [E.mend("target", { c: ROSE })] }),
    "PMP-AT-010": E.on(act("여제의 영역", { guard: [...wall({ size: 1.25 }), brier(2, { at: "self", y: 0 })], clash: [brier(2.1, { at: "self", y: 0 }), snare(1.6, { at: "mid" })] }), { n1: [...E.bleed(4), brier(1.8, { at: "self", y: 0, t: 240 })], n2: [snare(2.2, { at: "lumen", t: 80 }), snare(2.8, { at: "rivalHand", t: 460, ms: 760 }), E.fly("lumen", "rivalHand", "web", { size: 0.7, n: 3, gap: 70, scatter: [1.2, 0.6], spin: 160, ms: 320, t: 480 }), E.shatter("lumen", 8)], n3: [brier(2.4, { at: "rivalBattle", t: 260, y: 0 }), E.down("rivalBattle", { t: 440, c: ROSE }), ...E.bleed(5)] }),
    "PMP-AT-011": E.on(hit("어딕티드", slash(40), mist(1.8, { c: [220, 60, 190], t: 40 }), p("charm", 0.5, { t: 60 })), { n1: E.cast("arc", E.bleed(3), E.discardRival(1, { t: 820 })) }),
    "PMP-AT-012": E.on(act("호러블 킨드레드", { any: [snare(2.2, { at: "self", ms: 1000 }), mist(1.9, { at: "self" })] }), { n1: [...E.bleed(3), mist(1.9, { at: "self", t: 300 })], n2: [E.fly("hand", "self", "droplet", { size: 0.5, n: 2, gap: 70, ms: 300, t: 260, c: [235, 20, 55] }), ...E.catching("web", { size: 1.1, spin: 160 }), snare(2.3, { at: "rivalHand", t: 740, ms: 620 })] }),
    "RFS-AT-046": E.on(hit("바이올런트 위도우", snare(2.3), rake(20, { size: 2.1, t: 50 }), rake(-20, { size: 2.1, t: 120, flip: true })), { n1: E.cast("web", E.bleed(4), E.leave("rivalLumen", { t: 780 }), E.spot("rivalLumen", "web", { size: 1.9, wipe: "out", ms: 620, t: 800 })), n2: E.cast("spider", E.onHurt(E.spot("hand", "web", { size: 2.2, wipe: "out", ms: 820 }), E.spot("hand", "claws", { size: 2, wipe: "down", trail: true, ms: 420 })), E.leave("list")) }),
    "RFS-AT-047": E.on(hit("필로우 톡신", mist(2.2, { c: [170, 60, 220] }), p("venom", 0.6), ...punch({ size: 1.3 })), { n1: E.cast("smoke", E.bleed(3)), n2: E.cast("smoke", E.fly("lumen", "rivalBattle", "spider", { size: 0.8, n: 4, gap: 70, scatter: [0.9, 0.5], ms: 420, t: 480 }), E.strip({ t: 480 })) }),
    "PMP-AT-004": E.on({
      name: "디자이어 키스",
      // 히트하면 회복 400: 상대에게 입맞춤 자국, 이제벨 쪽은 회복 빛
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "kissMark" }, { do: "burst", at: "self", preset: "heal", scale: 0.8, t: 200 }] },
    }, { n1: E.cast(["rose", ROSE], E.loseFp(3)), n2: E.cast(["rose", ROSE], E.mend("self", { c: ROSE, t: 260 })) }, { healed: [E.mend("target", { c: ROSE }), E.spot("target", "rose", { size: 1.3, ms: 700, grow: [0.5, 1.05], alpha: 0.7, c: ROSE })] }),
    "CB01-AT-036": E.on({
      name: "블러디 메리",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "bloodMist", scale: 1.3 }] },
    }, { n1: [...E.bleed(9), mist(2.6, { at: "self", t: 360 }), { do: "screen", effect: "vignette", in: 240, ms: 520, out: 320, strength: 0.7, hue: 350 }], n2: [E.up("battle", { size: 2, c: [255, 40, 70] }), E.spot("battle", "droplet", { size: 0.5, n: 6, gap: 40, scatter: [1.4, 0.8], drift: [0, -0.7], ms: 620, t: 320, c: [235, 20, 55] })], n3: [mist(2.2, { at: "self" }), ...E.breaking({ c: [235, 20, 55] })] }, { healed: [E.fly("lumen", "target", "droplet", { size: 0.5, n: 6, gap: 50, scatter: [0.7, 0.4], ms: 360, t: 300, c: [255, 60, 90] }), ...E.mend("target", { t: 320, c: [255, 90, 120] })] }),
    "CB03-AT-024": E.on({
      name: "스파이더링 브루드",
      judged: { when: "landed", replaceClash: true, steps: [{ do: "sprite", name: "jezebel_web", at: "target", scale: 1.9, ms: 1500 }] },
    }, { n1: E.cast("web", E.travel("self", "rivalList", "spider"), E.spot("rivalList", "web", { size: 1.9, wipe: "out", ms: 720, t: 420 })), n2: E.cast("web", E.travel("self", "rivalList", "spider")) }, { healed: [E.mend("target", { c: ROSE })] }),
    "CB04-AT-027": E.on({
      name: "머시풀 럴러바이",
      // 첫 타격은 기술 자체의 데미지, 그 뒤가 거미 한 마리당 200
      hit: { skipFirst: true, steps: [{ do: "sprite", name: "hit_spark", at: "target", scale: 1, hue: 350, ms: 480, hold: 380 }] },
    }, { n1: E.cast("web", E.spot("rivalList", "web", { size: 1.9, wipe: "out", ms: 720, t: 320 }), E.strike(["spider", ROSE], 5, { size: 0.7, scatter: [1.4, 0.7] })), n2: E.cast("claws", E.paced()) }),
  },
  moves: [
    {
      name: "거미가 기어 감",
      counterKey: "spider_token",
      from: "list",
      to: "lumen",
      crossSide: true,
      // 재생기가 이미 한 마리씩 간격을 둔다. 수십 마리면 열 마리 뒤로는 셋 중 하나만 그린다
      throttle: { after: 10, every: 3 },
      steps: [{ do: "crawl", name: "jezebel_spiderling", from: "fromZone", to: "toZone" }],
    },
  ],
});
