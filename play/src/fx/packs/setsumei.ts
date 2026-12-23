import { act, art, bite, cross, cut, dust, flurry, glint, grab, hit, icon, kick, p, pierce, punch, seal, slam, slash, smash, sway, wall, whirl } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/**
 * 세츠메이(공용 카드): 모든 캐릭터가 덱에 넣는다. 색을 적지 않은 연출은 카드를 쓴 캐릭터의 테마 색을 입는다.
 * 단검·발차기·프라이팬처럼 그림에 나온 물건만 모양을 살린다.
 */
const COMIC: [number, number, number] = [255, 205, 60];
const STEEL: [number, number, number] = [200, 215, 230];
const VENOM: [number, number, number] = [120, 220, 90];

/** 프라이팬으로 후려친다 */
const panHit = (angle: number, t = 0) => [
  art("pan", { size: 1.9, angle: angle - 70, spin: 95, y: 0.5, ms: 380, t: t - 170, fade: 0.65, c: STEEL }),
  ...punch({ c: COMIC, t, size: 1.9 }),
  p("metal", 0.7, { t }),
];

export default definePack({
  character: "세츠메이",
  theme: { hue: 95, color: [120, 225, 80] },
  base: {
    attack: [...punch()],
    hand: [slash(35)],
    foot: [kick(-20)],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.6 })],
    guard: wall(),
    dodge: sway(1),
    deflected: [glint({ at: "mid", size: 1.2 })],
    ability: [seal("seal", { at: "self", size: 1.5, alpha: 0.7 })],
    place: [seal("seal", { at: "self", size: 1.7, alpha: 0.8 })],
    extra: punch({ size: 1.3 }),
  },
  cards: {
    // 단검
    "UNC-AT-046": hit("대거 스윙", slash(40)),
    "ST1-016": E.on(act("커팅", { hit: [cut(35)], counter: [cut(35), cut(-30, { t: 80, flip: true }), glint({ t: 90 })] }), { n1: E.cast("cut", E.up()), n2: E.cast("sweep", E.giveFp(4)) }),
    "ST1-017": E.on(hit("다운 슬래쉬", slash(150, { size: 2.3 }), dust({ y: 0.4 })), { n1: E.cast("arc", E.verdict(), E.fixSpeed()) }),
    "ST3-018": E.on(act("세츠 슬래시", { hit: [slash(-35, { size: 2.7 }), glint({ t: 80, size: 1.2 })], counter: [...cross({ size: 0.9 }), glint({ t: 120 })] }), { n1: E.cast("arc", E.up()) }),
    "AWL-AT-050": E.on(act("렌딩 대거", { hit: [art("dagger", { size: 1.7, y: 0.5, drift: [0, -0.6], ms: 340, t: -140, fade: 0.6, c: STEEL }), slash(-50)], clash: [...cross({ at: "mid", size: 0.6 }), p("metal", 0.8, { at: "self" })] }), { n1: E.cast("dagger", E.strike("dagger", 1)) }),
    "AWL-AT-052": E.on(hit("앵클 슬라이서", cut(8, { y: 0.35, size: 0.9 }), cut(-8, { y: 0.45, t: 60, flip: true }), dust({ y: 0.45, size: 1.8 })), { n1: E.cast("cut", E.noCatch()) }),
    "CB04-AT-040": E.on(hit("프렌지 슬라이스", flurry(6), glint({ t: 280, size: 1.4 })), { n1: E.cast("cut", E.paced(), E.noCatch(420)), n2: E.cast("cut", E.bind("rivalLumen")) }),
    "PMP-AT-051": E.on(act("카운터 슬래시", { hit: [slash(60)], counter: [slash(60, { size: 3 }), slash(-60, { size: 3, t: 90, flip: true }), glint({ t: 130 })] }), { n1: E.cast("arc", E.combo()), n2: E.cast("arc", E.up()) }),
    // 주먹
    "LMI-AT-052": hit("패스트 힛", ...punch({ size: 1.4, ms: 260 }), art("lines", { size: 2.2, ms: 240, alpha: 0.5 })),
    "AWL-AT-054": E.on(act("훅 브레이커", { hit: [kick(70, { size: 2 }), ...punch({ size: 1.6, t: 60 })], clash: [...punch({ at: "mid", size: 1.7 }), art("crack", { at: "mid", size: 1.6, wipe: "out", reveal: 0.2, ms: 520 })] }), { n1: E.cast("fist", E.up()) }),
    "AWL-AT-055": E.on(hit("스매시 훅", kick(-70, { size: 2.2, flip: true }), ...punch({ size: 1.9, t: 60 })), { n1: E.cast("sweep", E.discard(1)) }),
    "LMI-AT-050": E.on(hit("제로-섬", art("ring", { size: 2.2, grow: [1.3, 0.3], ms: 260, t: -200, fade: 0.8 }), ...punch({ size: 2 }), art("shards", { size: 2.2, grow: [0.4, 1.3], ms: 560, fade: 0.3, t: 40 })), { n1: E.cast("ring", E.shatter("list", 2), E.gainFp(4, { t: 860 })) }),
    "LMI-AT-048": E.on(act("임팩트 트리거", { hit: [...punch({ size: 2 }), art("reticle", { size: 1.8, spin: 45, ms: 420, t: -120, grow: [1.3, 0.8], aim: false })], missed: [art("reticle", { size: 1.6, spin: -60, ms: 480, aim: false })] }), { n1: E.noCatch(), n2: [E.me("reticle", { size: 1.9, spin: -90, grow: [0.8, 1.4], ms: 620, fade: 0.3 }), ...E.giveFp(6)], n3: [E.fly("self", "lumen", "reticle", { size: 1, spin: 200, t: 620 }), E.spot("lumen", "reticle", { size: 1.6, spin: 90, ms: 620, t: 640 })], "lumen-return": [E.spot("lumen", "ring", { size: 1.7, grow: [1.2, 0.4], ms: 420 }), ...[E.cardsTo("lumen", "list", 1)]] }),
    // 발차기
    "AWL-AT-048": hit("로우킥", kick(165, { size: 2.2, y: 0.1 })),
    "UNC-AT-047": E.on(hit("하이킥", kick(-15, { size: 2.8 }), glint({ t: 80, size: 1.1 })), { n1: E.cast("sweep", E.giveFp(2)) }),
    "AWL-AT-049": act("스로킥", { hit: [kick(140, { size: 2.3 }), dust({ y: 0.3, size: 1.7 })], dodge: sway(-1) }),
    "AWL-AT-047": act("메이슈트", { hit: [pierce({ size: 2.4 }), ...punch({ size: 1.8, t: 50 })], dodge: [...sway(1), whirl({ at: "self", size: 1.6, alpha: 0.6 })] }),
    "AWL-AT-051": act("스플릿 커터", { hit: [kick(180, { size: 2.4 }), kick(0, { size: 2.2, t: 90, flip: true })], clash: [kick(0, { at: "mid", size: 1.8 }), p("metal", 0.7, { at: "self" })] }),
    "CB04-AT-041": E.on(hit("더스트 스윕", kick(180, { size: 3 }), dust({ size: 2.8, y: 0.3 }), dust({ size: 2.2, x: 0.7, t: 90 }), dust({ size: 2.2, x: -0.7, t: 60 })), { n1: E.cast("sweep", E.steady(), E.fetch("list", "battle", 1, { t: 820 })) }),
    "LMI-AT-053": E.on(hit("바이퍼 어썰트", icon("snake", { c: VENOM, size: 1.7, spin: 40 }), ...bite({ c: VENOM, size: 0.8 })), { n1: E.cast(["snake", VENOM], E.verdict("battle", { c: VENOM })) }),
    "ST1-018": E.on(hit("세츠메이 킥", kick(0, { size: 2.8 }), ...punch({ size: 1.7, c: COMIC, t: 70 })), { n1: E.cast("foot", E.breaking()) }),
    "ST3-017": E.on(act("카운터 랫", { hit: [kick(110, { size: 2.3 })], counter: [kick(110, { size: 2.6 }), kick(-110, { size: 2.6, t: 100, flip: true }), glint({ t: 140 })] }), { n1: E.cast("sweep", E.catching("fist"), E.spot("list", "star", { size: 1.6, ms: 420, t: 160 })) }),
    "UNC-AT-050": E.on(hit("롤링 스피너", whirl({ size: 2.8, spin: 420, ms: 620 }), ...punch({ size: 1.6, t: 140 })), { n1: E.cast("swirl", E.up()), n2: E.cast("swirl", E.paced(), E.spot("battle", "crack", { size: 1.8, wipe: "out", ms: 640, t: 640 })) }),
    "UNC-AT-052": E.on(act("에어 슬래시 킥", { hit: [kick(25, { size: 2.7 }), slash(-25, { size: 2.9, t: 90, flip: true })], dodge: [whirl({ at: "self", size: 1.7, alpha: 0.7 })] }), { n1: E.cast("sweep", E.after(4)), n2: E.cast("arc", E.surge()) }),
    "UNC-AT-049": E.on(act("메이 슬라이드", { hit: [cut(0, { y: 0.35, size: 1 }), dust({ size: 2.4, y: 0.3 }), ...punch({ size: 1.4, t: 60 })], dodge: [dust({ at: "self", size: 2, x: 0.3 }), ...sway(1)] }), { n1: E.cast("smoke", E.giveFp(1)) }),
    "CRS-AT-051": E.on(hit("코일링 서펜트", icon("snake", { c: VENOM, size: 2.1, spin: 150, grow: [1.25, 0.8], ms: 720 }), kick(170, { size: 2.2 })), { n1: E.cast(["snake", VENOM], E.banish("rivalBattle", { c: VENOM })) }),
    // 물건
    "UNC-AT-048": E.on(hit("프라이 스윙", ...panHit(20)), { n1: E.cast("pan", E.shatter("battle", 1), E.up("battle", { t: 620 })) }),
    "AWL-AT-053": E.on(hit("프라이 엔드", art("pan", { aim: false, size: 2.1, y: -1.2, angle: 180, drift: [0, 0.8], ease: "in", ms: 380, t: -250, fade: 0.85, c: STEEL }), ...slam({ c: COMIC }), p("metal", 0.8)), { n1: E.cast("pan", E.breaking()) }),
    "CRS-AT-050": E.on(act("체이싱 팬", { hit: [...panHit(-10), art("lines", { size: 3, ms: 340, alpha: 0.5 })], dodge: sway(-1) }), { n1: E.cast("pan", E.undodgeable()) }),
    "CB03-AT-035": E.on(act("비셔스 바이트", { hit: [...bite({ c: VENOM, size: 1.25 }), p("venom", 0.7, { t: 60 })], dodge: [icon("snake", { at: "self", c: VENOM, size: 1.4, spin: -90 })] }), { n1: E.cast(["snake", VENOM], E.gains("dodge", { c: VENOM })), n2: E.cast(["fangs", VENOM], E.up("battle", { c: VENOM })) }),
    "ST1-020": E.on(hit("이판사판태클", ...smash({ c: COMIC, size: 2.7 }), dust({ size: 2.8, t: 60 }), art("shards", { size: 2.4, grow: [0.4, 1.3], ms: 600, c: COMIC, t: 40 })), { n1: E.cast("burst", E.bind("battle")), n2: E.cast("burst", E.spot("rivalBattle", "shield", { size: 1.9, ms: 620, t: 240 })), n3: E.cast("smoke", E.loseFp(4)), n4: E.cast("shards", E.down("battle")) }, { backlash: [E.jolt("target", { size: 2 })] }),
    "UNC-AT-051": E.on(hit("세츠메이 롤링", whirl({ size: 2.6, spin: 540, c: COMIC }), dust({ size: 2.4, y: 0.3 }), ...punch({ size: 1.9, c: COMIC, t: 120 })), { n1: E.cast("swirl", E.up()), n2: E.cast("smoke", E.after(4), E.up("battle", { t: 620 })) }),
    "ST1-019": E.on(hit("캐치 드롭", ...grab(), ...slam({ t: 170, size: 1.9 })), { n1: E.cast("ring", E.loseFp(4)), n2: E.cast("crack", E.after(3), E.finish(), E.laterFp(1)) }),
    "LMI-AT-051": E.on(hit("디팽잉 록", ...grab({ size: 2 }), icon("fangs", { size: 0.9, t: 80, c: STEEL }), art("shards", { size: 2, grow: [0.4, 1.3], ms: 560, t: 120 })), { n1: E.cast("fangs", E.giveFp(5)), n2: E.cast("fangs", E.gainFp(2)) }),
    // 수비
    "ST1-011": E.on(act("스탠딩 가드", { guard: wall(), clash: wall() }), { n1: [E.me("shield", { size: 1.9, grow: [0.85, 1.05], ms: 720 }), E.me("ring", { size: 2.2, grow: [0.7, 1.3], ms: 460, t: 160 }), E.fly("rivalBattle", "hand", "thrust", { size: 1.2, ms: 320, t: 760, alpha: 0.8 })] }, { backlash: E.jolt("target") }),
    "ST1-012": E.on(act("다운 가드", { guard: [art("pan", { at: "self", size: 1.5, y: -0.1, ms: 460, c: STEEL }), ...wall({ size: 1 })], dodge: [dust({ at: "self", size: 1.8, y: 0.2 }), ...sway(-1)] }), { n1: [E.me("smoke", { size: 2, ms: 620, alpha: 0.5 }), ...E.gainFp(4)], n2: [E.me("pan", { size: 1.4, spin: 24, ms: 720 }), E.me("ring", { size: 2, grow: [0.4, 1.3], ms: 420, t: 120 }), E.fly("rivalBattle", "hand", "thrust", { size: 1.2, ms: 320, t: 760, alpha: 0.8 })] }, { backlash: E.jolt("target") }),
    "ST1-013": E.on(act("구르기", { dodge: [whirl({ at: "self", size: 1.8, spin: 420, x: 0.2 }), dust({ at: "self", size: 1.8, y: 0.2 })] }), { n1: [E.me("swirl", { size: 2.2, spin: 420, wipe: "turn", ms: 620 }), ...E.catching("arrow")] }),
    "ST1-014": E.on(act("점프", { dodge: [art("thrust", { at: "self", aim: false, size: 2, y: -0.2, drift: [0, -0.6], wipe: "up", trail: true, ms: 460, stretch: 1.6 }), art("ring", { at: "self", aim: false, size: 1.5, y: 0.45, grow: [0.4, 1.2], ms: 420, alpha: 0.7 }), dust({ at: "self", size: 1.6, y: 0.5 })] }), { n1: [E.me("chevron", { size: 1.7, y: 0.4, drift: [0, -0.9], ms: 620 }), ...E.gainFp(4, { t: 680 })], n2: [...E.breaking(), E.spot("rivalBattle", "crack", { size: 2, wipe: "out", ms: 760, t: 420 }), E.spot("rivalBattle", "shards", { size: 2, grow: [0.45, 1.3], ms: 560, t: 620 })] }),
    "ST1-015": E.on(act("대쉬", { any: [art("lines", { at: "self", size: 2.2, ms: 380, alpha: 0.6 }), art("thrust", { at: "self", size: 2, wipe: "up", trail: true, drift: [0, -0.5], ms: 420 }), dust({ at: "self", size: 1.6, y: 0.5 })] }), { "no-damage-restart-ready": [E.me("lines", { size: 2.4, ms: 420, alpha: 0.7 }), ...E.gainFp(3), ...E.redo(420)] }),
    "AWL-AT-046": E.on(act("백스텝", { dodge: [art("sweep", { at: "self", size: 1.8, y: 0.3, drift: [0, 0.6], ms: 460, wipe: "down", trail: true }), dust({ at: "self", size: 1.6, y: -0.3 })] }), { n1: E.gainFp(4) }),
    "CRS-AT-052": E.on(act("컴뱃센스", { any: [icon("eye", { at: "self", size: 1.3 }), art("lines", { at: "self", size: 2, ms: 420, alpha: 0.5 })] }), { n1: [E.me("shards", { size: 2.2, grow: [1.3, 0.35], ms: 520, fade: 0.8 }), E.me("eye", { size: 1.3, t: 260, grow: [0.5, 1.05], ms: 600 }), ...E.gainFp(1)] }),
    "CRS-AT-053": E.on(act("래피드 닷지", { dodge: [...sway(1), art("sweep", { at: "self", size: 1.8, angle: -90, x: -0.35, drift: [-0.5, 0], wipe: "left", trail: true, ms: 420, t: 110 })] }), { n1: [E.me("lines", { size: 2.4, ms: 420, alpha: 0.7 }), ...E.gainFp(7)], n2: E.threeOnly() }),
    "DFR-AT-047": E.on(act("풀 블로킹", { guard: [...wall({ size: 1.35 }), art("shield", { at: "self", aim: false, size: 2.3, grow: [0.7, 1], wipe: "out", ms: 760, fade: 0.55, t: 60 })] }), { n1: [E.fly("hand", "lumen", "shield", { size: 0.8, t: 620, ms: 460 }), E.spot("lumen", "ring", { size: 1.6, grow: [0.4, 1.2], ms: 460, t: 640 })], n2: E.giveFp(4), n3: [...E.breaking(), ...E.noCatch(320)] }),
    "DFR-AT-048": E.on(act("스위프트 플립", { dodge: [whirl({ at: "self", size: 1.7, spin: -360, flip: true }), ...sway(-1)] }), { n1: [E.me("swirl", { size: 2.2, spin: -360, flip: true, wipe: "turn", ms: 620 }), ...E.gainFp(5)], n2: E.threeOnly() }),
    "DFR-AT-049": E.on(act("오펜스 브레이크", { guard: [...wall(), art("shards", { at: "self", size: 2, y: -0.6, grow: [0.5, 1.3], ms: 620, t: 80 })] }), { n1: [E.me("shield", { size: 1.9, grow: [0.8, 1.05], ms: 560 }), E.me("crack", { size: 1.7, wipe: "out", reveal: 0.25, ms: 700, t: 220 })] }, { backlash: E.jolt("target") }),
    "LMI-AT-049": E.on(act("플렉시블 닷지", { dodge: [...sway(1), glint({ at: "self", size: 1.4, t: 80 })] }), { n1: [...E.gainFp(5), ...E.noCatch(560)], n2: [E.spot("list", "star", { size: 1.6, grow: [0.4, 1.1], ms: 420, t: 120 }), E.cardsTo("list", "hand", 1, { t: 660 })] }),
    // 특수
    "CB03-AT-034": act("세이프티 디스턴스", { ab: [art("ring", { at: "self", aim: false, size: 1.4, grow: [0.6, 1.25], ms: 620 }), icon("barrier", { at: "self", size: 0.8 })] }),
    "CRS-AT-054": act("드리프트 컨버전", { ab: [whirl({ at: "self", size: 1.6, spin: 300 })] }),
    "PMP-AT-049": act("샤프 마인드", { ab: [icon("eye", { at: "self", size: 1.2 }), glint({ at: "self", size: 1.5, t: 90 })] }),
    "PMP-AT-050": act("구사일생", { ab: [art("wing", { at: "self", aim: false, size: 1.2, x: 0.55, wipe: "out", ms: 760 }), art("wing", { at: "self", aim: false, size: 1.2, x: -0.55, flip: true, wipe: "out", ms: 760 }), glint({ at: "self", size: 1.6 })] }),
    "UNC-AT-053": act("기합", { ab: [art("blaze", { at: "self", aim: false, size: 1.8, y: -0.2, wipe: "up", ms: 760 }), art("ring", { at: "self", aim: false, size: 1.5, grow: [0.5, 1.3], ms: 520 })] }),
  },
});
