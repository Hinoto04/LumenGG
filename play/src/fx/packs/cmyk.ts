import { act, art, cut, glint, hit, kick, type Opt, p, punch, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** CMYK: 음표 */
const WHITE: [number, number, number] = [255, 255, 255];

const GUITAR: [number, number, number] = [60, 170, 255];
const BASS: [number, number, number] = [80, 240, 110];
const DRUM: [number, number, number] = [255, 205, 50];
const wave = (c: [number, number, number], o: Opt = {}) => art("soundwave", { aim: false, size: 2.2, spin: 60, grow: [0.5, 1.2], ms: 600, c, ...o });
const score = (c: [number, number, number], o: Opt = {}) => art("staff", { size: 0.7, angle: -12, aim: false, wipe: "right", trail: true, reveal: 0.45, ms: 760, c, ...o });
const snare = (o: Opt = {}) => art("drum", { aim: false, size: 2, grow: [0.5, 1.2], ms: 460, fade: 0.25, c: DRUM, ...o });
/** 무대 조명 */
const lights = (o: Opt = {}) => [-0.8, 0, 0.8].map((x, i) => art("beam", { aim: false, size: 3.6, x: x * 1.1, y: -1, angle: -x * 28, stretch: 0.5, wipe: "down", ms: 700, fade: 0.4, alpha: 0.55, c: [GUITAR, [255, 70, 200], DRUM][i] as [number, number, number], t: i * 50, ...o }));

export default definePack({
  character: "CMYK",
  theme: { hue: 318, color: [255, 70, 200] },
  base: {
    attack: [wave([255, 70, 200]), score([255, 70, 200], { t: 40 })],
    hand: [...punch({ size: 1.4 }), score([255, 70, 200], { t: 40 })],
    foot: [kick(-20), wave([255, 70, 200], { size: 1.7 })],
    heavy: lights(),
    guard: [...wall(), snare({ at: "self", size: 1.6 })],
    dodge: [...sway(1), score([255, 70, 200], { at: "self", size: 0.5 })],
    deflected: [wave([255, 70, 200], { at: "mid", size: 1.2, ms: 420 })],
    ability: [wave([255, 70, 200], { at: "self", size: 1.7, ms: 860 })],
    place: [wave([255, 70, 200], { at: "self", size: 1.8, ms: 860 })],
    extra: [wave([255, 70, 200], { size: 1.5 })],
  },
  presets: {
    /** 소리 물결: 시안·마젠타·노랑 고리가 차례로 퍼진다 */
    soundWave: [
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [22, 24], colors: [[WHITE, [0, 200, 240]]], alpha: 0.8 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [26, 28], colors: [[WHITE, [240, 40, 160]]], alpha: 0.75, stagger: 0.12 },
      { shape: "ring", count: 1, speed: [0, 0], life: [0.5, 0.55], size: [3, 3], sizeEnd: [30, 32], colors: [[WHITE, [255, 220, 30]]], alpha: 0.7, stagger: 0.24 },
      { shape: "note", count: 14, speed: [30, 70], life: [0.7, 1.1], size: [1.2, 2], sizeEnd: [0.8, 1.2], colors: [[WHITE, [0, 200, 240]], [WHITE, [240, 40, 160]], [WHITE, [255, 220, 30]]], g: -16, drag: 2.2, wobble: 0.6 },
    ],
  },
  cards: {
    "CB03-AT-033": E.on(act("드럼 팔랑크스", { guard: [snare({ at: "self", size: 2 }), snare({ at: "self", size: 2.5, t: 130 }), ...wall({ c: DRUM })] }), { n1: [snare({ at: "self", size: 1.7 }), ...E.gainFp(2, { size: 0.6, c: DRUM }, "note")], n2: [snare({ at: "self", size: 1.9 }), snare({ at: "self", size: 2.3, t: 140 }), ...E.catching("note", { c: DRUM }), wave(DRUM, { at: "rivalHand", size: 2.2, t: 740 })] }, { backlash: E.jolt("target", { c: DRUM }) }),
    "CB04-AT-035": E.on(hit("팬서비스", ...lights(), p("charm", 0.8), p("confetti", 0.6, { t: 80 })), { n1: E.cast("star", wave([255, 70, 200], { at: "battle", size: 2.6, t: 260 }), E.up("battle", { c: [255, 70, 200] })), n2: E.cast("note", E.bind("rivalBattle")), n3: E.cast("star", E.fetch("list", "hand", 2)) }),
    "CB04-AT-036": E.on(hit("크로매틱 얼터네이트", cut(30, { c: GUITAR }), cut(-30, { c: [190, 255, 80], t: 60, flip: true }), wave(GUITAR, { size: 1.7 })), { n1: E.cast(["note", GUITAR], wave(GUITAR, { at: "battle", t: 300 }), E.up("battle", { c: GUITAR })), n2: E.cast(["drum", DRUM], E.surge("battle", { c: DRUM })) }),
    "CB04-AT-037": E.on(act("레인보우 트레인", { dodge: [0, 60, 130, 200, 290].map((c, i) => art("cut", { at: "self", aim: false, size: 0.6, y: -0.4 + i * 0.2, wipe: "right", trail: true, reveal: 0.45, ms: 620, c, t: i * 40 })) }), { n1: [...[0, 60, 130, 200, 290].map((c, i) => E.me("cut", { size: 0.7, y: -0.5 + i * 0.25, wipe: "right", trail: true, reveal: 0.45, ms: 700, c, t: i * 50 })), ...E.gainFp(2, { size: 0.6 }, "note"), ...[0, 130, 220].map((c, i) => E.fly("list", "hand", "note", { size: 0.7, ms: 420, t: 620 + i * 130, c }))] }),
    "DFR-AT-001": E.on(hit("클라이막스!", ...lights({ size: 4.4 }), wave([255, 70, 200], { size: 3 }), wave(GUITAR, { size: 2.3, spin: -80, t: 80 }), snare({ size: 2.8, t: 120 }), score(BASS, { size: 0.9, t: 80 }), p("confetti", 1, { t: 120 })), { n1: [...lights({ at: "self", aim: false }), E.fly("hand", "battle", "note", { size: 1, spin: 180, ms: 380, t: 520, c: [255, 70, 200] }), wave([255, 70, 200], { at: "battle", size: 2.8, t: 540 }), wave(GUITAR, { at: "battle", size: 2.1, spin: -80, t: 640 })], n2: [score(BASS, { at: "self", size: 0.9 }), ...[GUITAR, BASS, DRUM].map((c, i) => E.spot("hand", "note", { size: 0.9, x: (i - 1) * 0.8, y: 0.1, drift: [0, -0.5], grow: [0.5, 1.05], ms: 760, t: 240 + i * 110, c })), E.up("hand", { t: 420, c: [255, 70, 200] })] }),
    "DFR-AT-002": E.on(hit("인트로 드럼", snare({ size: 1.6 }), snare({ size: 2, t: 110 })), { n1: E.cast(["drum", DRUM], E.gainFp(1, { size: 0.8, c: DRUM }, "note")), n2: E.cast(["drum", DRUM], E.catching("note", { c: DRUM })) }),
    "DFR-AT-003": E.on(hit("워킹 베이스", wave(BASS), score(BASS, { size: 0.6 })), { n1: E.cast(["staff", BASS], E.gainFp(1, { size: 0.8, c: BASS }, "note")), n2: E.cast(["staff", BASS], E.paced({ c: BASS })) }),
    "DFR-AT-004": E.on(hit("배킹 기타", slash(35, { c: GUITAR }), wave(GUITAR, { size: 1.9, t: 40 })), { n1: E.cast(["note", GUITAR], wave(GUITAR, { at: "battle", t: 300 }), E.up("battle", { c: GUITAR })), n2: E.cast(["arc", GUITAR], E.paced({ c: GUITAR })) }),
    "DFR-AT-005": E.on(hit("헤븐리 더블링", wave(GUITAR, { size: 1.9, x: -0.35 }), wave([190, 255, 80], { size: 1.9, x: 0.35, spin: -60, t: 80 }), glint({ size: 1.8, t: 80 })), { n1: E.cast(["star", GUITAR], wave(GUITAR, { at: "battle", t: 300 }), E.up("battle", { c: GUITAR })), n2: E.cast("note", wave([255, 70, 200], { at: "battle", size: 2.6, t: 260 }), E.surge()) }),
    "DFR-AT-007": E.on(hit("C 도미넌트", ...smash({ size: 1.9, c: BASS }), wave(BASS, { size: 2.4 }), score(BASS, { t: 60 })), { n2: E.cast(["soundwave", GUITAR], E.fly("battle", "hand", "note", { size: 0.9, n: 2, gap: 90, t: 560, c: GUITAR }), E.up("hand", { t: 560, c: GUITAR })) }),
    "DFR-AT-009": E.on(hit("라이징 텐션", ...[1.4, 2, 2.7].map((size, i) => art("ring", { size, grow: [0.5, 1.2], ms: 460, t: i * 80 })), ...lights({ alpha: 0.4 }), wave([255, 70, 200], { size: 2.5, t: 120 })), { n1: E.cast("beam", wave([255, 70, 200], { at: "battle", size: 2.6, t: 260 }), E.up("battle", { c: [255, 70, 200] })), n2: E.cast("soundwave", E.unblockable(), E.fixSpeed(false, { t: 480 })) }),
    "DFR-AT-010": E.on(act("레드 라인", { clash: [cut(0, { at: "mid", size: 1.3, c: [255, 40, 50], ms: 560 }), wave([255, 40, 50], { at: "self", size: 1.8 })] }), { n1: [...[GUITAR, BASS, DRUM].map((c, i) => E.fly("battle", "hand", "note", { size: 0.8, ms: 420, t: 460 + i * 110, c })), E.spot("battle", "cut", { size: 1.2, wipe: "right", trail: true, reveal: 0.4, ms: 620, t: 640, c: [255, 40, 50] }), wave([255, 40, 50], { at: "self", size: 1.9, t: 200 })] }),
    "DFR-AT-011": act("트러블 메이커", { ab: [...lights({ at: "self", size: 2.4, y: -0.5 }), wave([255, 70, 200], { at: "self", size: 1.8, ms: 900 })], place: [wave([255, 70, 200], { at: "self", size: 1.8, ms: 860 })] }),
    "DFR-AT-008": E.on({
      name: "볼륨 업!!",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "soundWave", scale: 1.3 }, { do: "burst", at: "target", preset: "notesMono", t: 120 }] },
    }, { n1: E.cast("soundwave", wave([255, 70, 200], { at: "battle", size: 2.6, t: 260 }), E.up("battle", { c: [255, 70, 200] })), n2: E.cast("note", E.undodgeable()), n3: E.cast("soundwave", E.steady()) }),
    "CB03-AT-032": E.on({
      name: "슬랩&크래시",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "impact" }, { do: "burst", at: "target", preset: "soundWave", scale: 0.7 }] },
    }, { n1: E.cast(["note", BASS], E.fly("battle", "portrait", "note", { size: 0.8, t: 640, c: BASS }), wave(BASS, { at: "portrait", size: 1.5, t: 640 })), n2: E.cast(["drum", DRUM], E.faster({ c: DRUM })), n3: E.cast(["note", WHITE], E.fly("hand", "battle", "note", { size: 0.9, t: 520, c: WHITE }), wave(WHITE, { at: "battle", t: 540 }), E.fetch("list", "hand", 2, { t: 900 })) }),
    "DFR-AT-006": E.on({
      name: "악센트 킥",
      judged: { when: "landed", steps: [{ do: "burst", at: "target", preset: "soundWave", scale: 0.55 }] },
    }, { n1: E.cast(["drum", DRUM], E.gainFp(1, { size: 0.8, c: DRUM }, "note")), n2: E.cast("note", E.shatter("list", 1), E.cardsTo("battle", "hand", 1, { t: 860 })), n3: E.cast(["foot", DRUM], E.verdict("battle", { c: DRUM })) }),
  },
  attached: {
    name: "세트(음표)",
    // 시안 → 마젠타 → 노랑 → 흰색(K, 색 없이 은빛) 순서로 돈다
    cycle: [188, 318, 52, null],
    monoParticles: "notesMono",
    steps: [{ do: "sprite", name: "cmyk_notes", at: "self", scale: 2, ms: 1100, shake: false, hold: 500 }],
  },
});
