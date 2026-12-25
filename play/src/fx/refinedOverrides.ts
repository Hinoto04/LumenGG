import { art, glint, hit, kick, p, slash, smash, zap } from "./kit";
import * as E from "./effectKit";
import type { CardFx } from "./types";

/**
 * 신규 연출 스타일(refined)에서만 덮어쓰는 카드별 효과 연출.
 * 원본 packs/*.ts(classic 기본값)를 한 줄도 건드리지 않고, 얼티밋 기술의 효과·데미지·모티프를 강화한다.
 */

const PLAT_WHITE: [number, number, number] = [248, 252, 255];
const PLAT_SILVER: [number, number, number] = [204, 226, 246];
const PLAT_ICE: [number, number, number] = [142, 206, 248];

const NABI_GOLD: [number, number, number] = [228, 192, 118];
const NABI_RED: [number, number, number] = [228, 72, 72];
const NABI_ASH: [number, number, number] = [155, 162, 178];

const EXIT_GOLD: [number, number, number] = [238, 206, 128];
const EXIT_PINK: [number, number, number] = [234, 134, 196];

const BALLARE_GOLD: [number, number, number] = [234, 204, 126];
const BALLARE_VIOLET: [number, number, number] = [194, 116, 232];
const BALLARE_ROSE: [number, number, number] = [232, 130, 186];

const REV_PALE: [number, number, number] = [220, 212, 238];
const REV_CRIMSON: [number, number, number] = [218, 64, 88];
const REV_SHADE: [number, number, number] = [44, 32, 62];

const ROOT_BLUE: [number, number, number] = [110, 186, 248];
const ROOT_ALLIN_RED: [number, number, number] = [234, 72, 72];

const BLOOD_DARK: [number, number, number] = [165, 16, 46];
const BLOOD_BRIGHT: [number, number, number] = [235, 36, 72];
const BLOOD_ROSE: [number, number, number] = [248, 108, 134];

const TAO_YIN: [number, number, number] = [118, 152, 248];
const TAO_YANG: [number, number, number] = [240, 192, 108];

const MUYOUNG_BLUE: [number, number, number] = [92, 190, 255];
const MUYOUNG_WHITE: [number, number, number] = [232, 246, 255];

const SNOW_ICE: [number, number, number] = [170, 232, 255];
const SNOW_AURORA: [number, number, number] = [212, 158, 255];

const RIN_FIRE: [number, number, number] = [255, 118, 42];
const RIN_SUN: [number, number, number] = [255, 206, 86];

const MOON_SILVER: [number, number, number] = [226, 234, 255];
const MOON_PINK: [number, number, number] = [255, 146, 222];

const STAR_BLUE: [number, number, number] = [104, 188, 255];
const STAR_GOLD: [number, number, number] = [255, 220, 118];

const IOMONG_SNOW: [number, number, number] = [235, 244, 255];
const IOMONG_ICE: [number, number, number] = [148, 214, 255];
const IOMONG_GOLD: [number, number, number] = [255, 214, 88];

const GARAGE_EARTH: [number, number, number] = [238, 186, 98];

const CMYK_C: [number, number, number] = [60, 198, 255];
const CMYK_M: [number, number, number] = [255, 76, 198];
const CMYK_Y: [number, number, number] = [255, 214, 64];

const FINF_LIME: [number, number, number] = [196, 255, 128];
const FINF_STEEL: [number, number, number] = [192, 208, 202];
const FINF_WARN: [number, number, number] = [255, 86, 76];

const CHIMERA_RED: [number, number, number] = [255, 58, 82];
const CHIMERA_ARK: [number, number, number] = [242, 244, 255];

const STORM_GOLD: [number, number, number] = [255, 224, 118];
const WOLF_BLUE: [number, number, number] = [104, 184, 255];
const WOLF_RED: [number, number, number] = [242, 48, 72];

const FEMME_ROSE: [number, number, number] = [248, 62, 132];
const FEMME_PINK: [number, number, number] = [255, 132, 204];

const PROPH_GOLD: [number, number, number] = [238, 198, 108];
const PROPH_VIOLET: [number, number, number] = [168, 112, 248];

const NIA_MINT: [number, number, number] = [85, 201, 138];
const THERMO_FIRE: [number, number, number] = [255, 108, 46];
const THERMO_ICE: [number, number, number] = [106, 222, 255];

const cue = (word: string, ms = 1000) => ({ do: "cutin" as const, word, ms });

const OVERRIDES: Record<string, CardFx> = {
  // 델피 · 플래티나 임팩트 (백금 에너지 응축 + 초대형 단일 정권 + 백화 섬광)
  "CB01-AT-011": E.on(
    hit(
      "플래티나 임팩트",
      // 준비동작: playStrike의 탄력 확대 예비 구간과 맞춰 시전자 쪽으로 백금 에너지를 응축한다
      art("ring", { at: "self", aim: false, size: 3.0, grow: [2.0, 0.32], ms: 520, t: -620, fade: 0.7, c: PLAT_ICE }),
      art("lines", { at: "self", aim: false, size: 2.5, grow: [1.65, 0.45], ms: 460, t: -520, fade: 0.7, c: PLAT_WHITE }),
      art("star", { at: "self", aim: false, size: 2.1, grow: [0.2, 1.45], spin: 120, ms: 480, t: -440, c: PLAT_WHITE }),
      { do: "screen", effect: "flash", in: 20, ms: 180, out: 300, strength: 0.94, t: -20 },
      { do: "screen", effect: "shake", ms: 340, strength: 0.72, t: 0 },
      // 단일 초대형 정권 강타 (상대가 써도 주먹이 180도 뒤집히지 않게 aim: false 유지)
      art("fist", { aim: false, size: 3.15, y: 0.45, drift: [0, -0.45], ease: "in", ms: 220, t: -170, fade: 0.92, c: PLAT_WHITE }),
      ...smash({ size: 3.4, c: PLAT_WHITE }),
      art("crack", { size: 3.35, wipe: "out", reveal: 0.12, ms: 960, t: 25, c: PLAT_ICE }),
      art("shards", { size: 2.8, grow: [0.4, 1.45], ms: 740, t: 45, c: PLAT_SILVER }),
      { do: "hitstop", ms: 90 },
    ),
    {
      // 다운 스탠스 판정 전 강화 효과: 백금 백화 오라 기동
      n1: [
        cue("@sig:ora_aura", 880),
        ...E.locked("rivalBattle"),
        E.spot("battle", "ring", { size: 2.3, grow: [1.35, 0.72], ms: 650, t: 180, c: PLAT_SILVER }),
        E.spot("battle", "ring", { size: 2.7, grow: [0.45, 1.3], ms: 620, t: 280, c: PLAT_ICE }),
        E.spot("battle", "lines", { size: 2.4, ms: 560, t: 260, alpha: 0.75, c: PLAT_WHITE }),
      ],
      // 사용 후 브레이크: 청백 파편 해산
      n2: [
        E.me("fist", { size: 1.35, ms: 460, c: PLAT_SILVER }),
        E.me("shards", { size: 2.1, grow: [0.4, 1.25], ms: 620, t: 180, c: PLAT_ICE }),
        ...E.breaking({ c: PLAT_ICE }),
      ],
    },
  ),

  // 요한 · N.A.B.I (6발 리볼버 러시안 룰렛: 히트 시 충돌 없이 제자리 장전, 5→0 카운트다운)
  "DFR-AT-033": E.on(
    {
      name: "N.A.B.I",
      judged: {
        when: "landed",
        // 히트 데미지가 0이므로 상대에게 부딪히지 않고 제자리(self)에서 리볼버를 장전한다
        replaceClash: true,
        steps: [
          art("reticle", { at: "self", aim: false, size: 2.35, spin: 160, grow: [1.45, 0.78], ms: 820, t: -100, fade: 0.65, c: NABI_GOLD }),
          art("ring", { at: "self", aim: false, size: 1.9, grow: [1.3, 0.62], ms: 620, t: -20, c: NABI_GOLD }),
          art("eye", { at: "self", aim: false, size: 1.25, grow: [0.6, 1.05], ms: 820, t: 60, c: NABI_GOLD }),
          p("metal", 0.55, { at: "self", t: 90 }),
        ],
      },
    },
    {
      // 선언 단계: 실린더(잔탄 표시) 회전 + 3지점 조준
      n1: [
        cue("@sig:nabi_cylinder", 1000),
        E.me("eye", { size: 1.35, grow: [0.6, 1.05], ms: 780, c: NABI_GOLD }),
        ...[-0.9, 0.75, -0.05].map((x, i) =>
          E.spot("rivalHand", "reticle", { size: 1.35, x, spin: 90, ms: i === 2 ? 680 : 280, t: 280 + i * 200, fade: 0.65, c: i === 2 ? NABI_RED : NABI_GOLD }),
        ),
      ],
      // 사용 후 브레이크: 빈 약실 연기처럼 흩어짐
      n2: [
        E.me("smoke", { size: 1.6, ms: 640, alpha: 0.45, c: NABI_ASH }),
        ...E.breaking({ c: NABI_GOLD }),
      ],
    },
    {
      // 맞힘 → 상대에게 발사! (400 데미지) + 격발 후 실린더 회전
      right: [
        cue("@sig:nabi_bang_rival", 1150),
        { do: "hitstop", ms: 75 },
        art("beam", { at: "battle", to: "target", beam: true, size: 0.28, ms: 420, c: NABI_RED }),
        ...smash({ size: 2.35, c: NABI_GOLD, t: 30 }),
        art("smoke", { size: 1.9, ms: 760, alpha: 0.48, t: 80, c: NABI_ASH }),
        p("metal", 0.9, { t: 40 }),
      ],
      // 빗나감 → 자신(hand)에게 발사! (반동 데미지) + 격발 후 실린더 회전
      wrong: [
        cue("@sig:nabi_bang_self", 1150),
        { do: "hitstop", ms: 75 },
        art("beam", { at: "battle", to: "hand", beam: true, size: 0.28, ms: 420, c: NABI_RED }),
        ...smash({ at: "hand", size: 2.15, c: NABI_RED, t: 30 }),
        art("smoke", { at: "hand", size: 1.8, ms: 760, alpha: 0.48, t: 80, c: NABI_ASH }),
        p("metal", 0.8, { at: "hand", t: 40 }),
      ],
      backlash: [
        E.spot("target", "ring", { size: 1.8, grow: [0.4, 1.3], ms: 420, c: NABI_RED }),
        ...E.jolt("target"),
      ],
    },
  ),

  // 키스 · 임파서블 엑시트 (괴도 스포트라이트 쇼타임)
  "CB01-AT-013": E.on(
    hit(
      "임파서블 엑시트",
      art("rabbit", { aim: false, size: 1.55, grow: [0.55, 1.05], ms: 740, t: -140, c: EXIT_PINK }),
      slash(-32, { size: 3.1, c: EXIT_GOLD }),
      slash(32, { size: 3.1, t: 90, flip: true, c: EXIT_PINK }),
      art("card", { at: "self", to: "target", size: 0.78, n: 5, gap: 60, scatter: [1, 0.7], spin: 420, c: EXIT_GOLD, ms: 260 }),
      p("confetti", 0.85, { t: 100 }),
    ),
    {
      n1: [
        cue("@sig:spotlight_exit", 800),
        E.me("rabbit", { size: 1.2, ms: 680, c: EXIT_GOLD }),
        E.cardsTo("hand", "lumen", 3, { c: EXIT_PINK }),
      ],
      n2: [
        E.me("chevron", { size: 1.35, drift: [0, -0.55], ms: 560, c: EXIT_GOLD }),
        E.up("battle", { c: EXIT_GOLD }),
        E.spot("battle", "lines", { size: 2.3, ms: 520, t: 220, alpha: 0.65, c: EXIT_PINK }),
      ],
      n3: [
        cue("@sig:spotlight_exit", 800),
        E.cardsTo("lumen", "hand", 3, { c: EXIT_GOLD, t: 360 }),
        p("confetti", 0.9, { at: "hand", t: 460 }),
        ...E.breaking({ c: EXIT_GOLD }),
      ],
    },
  ),

  // 비올라 · 엔드리스 발라레 (끝없는 왈츠 리본 + 레디 재시작 앙코르)
  "DFR-AT-020": E.on(
    hit(
      "엔드리스 발라레",
      art("swirl", { size: 2.9, spin: 560, grow: [0.6, 1.12], wipe: "turn", reveal: 0.35, ms: 880, c: BALLARE_GOLD }),
      art("swirl", { size: 2.3, spin: -480, flip: true, wipe: "turn", reveal: 0.35, ms: 820, t: 70, c: BALLARE_VIOLET }),
      kick(170, { size: 2.4, c: BALLARE_ROSE }),
      glint({ size: 1.85, t: 140, c: BALLARE_GOLD }),
    ),
    {
      n1: [
        E.me("ring", { size: 2.1, grow: [0.7, 1.15], ms: 780, c: BALLARE_GOLD }),
        E.me("rose", { size: 1.25, spin: 50, grow: [1.05, 0.72], ms: 880, fade: 0.35, c: BALLARE_ROSE }),
        E.me("petals", { size: 1.85, y: 0.1, drift: [0, 0.55], ms: 860, t: 200, c: BALLARE_VIOLET }),
        E.shatter("hand", 1, { c: BALLARE_ROSE }),
        E.shatter("list", 1, { c: BALLARE_ROSE }),
        E.shatter("side", 1, { c: BALLARE_ROSE }),
      ],
      n2: [
        cue("@sig:ballare_encore", 1350),
        E.spot("battle", "swirl", { size: 3.1, spin: 640, ms: 980, c: BALLARE_GOLD }),
        E.spot("rivalBattle", "swirl", { size: 2.4, spin: -560, flip: true, ms: 900, t: 80, c: BALLARE_VIOLET }),
        E.cardsTo("list", "hand", 3, { t: 560, c: BALLARE_ROSE }),
        ...E.redo(560),
      ],
    },
  ),

  // 레브 · 블랙아웃 (원형 암전 셔터 + 까마귀 마크 + 참격)
  "CB01-AT-022": E.on(
    hit(
      "블랙아웃",
      { do: "screen", effect: "dim", t: -120, in: 80, ms: 460, out: 280, strength: 0.72 },
      art("smoke", { aim: false, size: 3.1, spin: 35, ms: 820, c: REV_SHADE, solid: 0.72 }),
      slash(-38, { size: 3.1, c: REV_PALE, t: 20 }),
      slash(38, { size: 3.1, c: REV_CRIMSON, t: 100, flip: true }),
      art("feather", { aim: false, size: 0.85, n: 8, gap: 36, fan: 320, scatter: [1.5, 1.1], spin: 70, ms: 880, t: 80, c: REV_PALE }),
      { do: "hitstop", ms: 60 },
    ),
    {
      // 다음 턴 종료까지 다크 나이트 돌입
      n1: [
        cue("@sig:blackout_veil", 950),
        art("smoke", { at: "self", aim: false, size: 2.6, ms: 980, c: REV_SHADE, solid: 0.68 }),
        E.me("crescent_moon", { size: 1.7, grow: [0.7, 1.05], ms: 920, t: 120, c: REV_PALE }),
        art("feather", { at: "self", aim: false, size: 0.8, n: 6, gap: 45, fan: 260, scatter: [1.4, 0.8], spin: 65, ms: 900, t: 160, c: REV_PALE }),
      ],
      // 상대 Get 무작위 대체: 리스트 위 붉은 안광 + 강탈
      n2: [
        art("smoke", { at: "rivalList", aim: false, size: 2.2, t: 180, ms: 880, c: REV_SHADE, solid: 0.65 }),
        E.spot("rivalList", "eye", { size: 1.35, ms: 640, t: 320, c: REV_CRIMSON }),
        E.cardsTo("rivalList", "rivalHand", 1, { c: REV_CRIMSON }),
      ],
      // 브레이크
      n3: [
        art("smoke", { at: "self", aim: false, size: 2.2, ms: 720, c: REV_SHADE, solid: 0.6 }),
        ...E.breaking({ c: REV_PALE }),
      ],
    },
  ),

  // 루트 · 오버 라이트닝 차지 (다중 갈래 현실감 낙뢰 + 올 인 차지 적색 전이)
  "CB01-AT-009": E.on(
    {
      name: "오버 라이트닝 차지",
      ability: {
        steps: [
          cue("@sig:over_lightning", 950),
          { do: "bolt", from: "sky", to: "self", rise: 3.4, scale: 1.55, branches: 4, hue: 208, ms: 340, t: 40 },
          { do: "bolt", from: "sky", to: "self", rise: 3.8, scale: 1.95, branches: 5, hue: 204, ms: 440, t: 180 },
          { do: "screen", effect: "flash", in: 20, ms: 90, out: 180, strength: 0.72, t: 180 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.58, t: 190 },
          zap({ at: "self", size: 2.35, ms: 680, t: 210, c: ROOT_BLUE }),
          art("ring", { at: "self", aim: false, size: 2.0, grow: [0.42, 1.4], ms: 580, t: 230, c: ROOT_BLUE }),
        ],
      },
    },
    {
      // 체력 2000 이하 얼티밋 → 루멘 존 강림
      n1: [
        cue("@sig:over_lightning", 860),
        { do: "bolt", from: "sky", to: "lumen", rise: 3.6, scale: 1.85, branches: 5, hue: 208, ms: 400, t: 60 },
        { do: "screen", effect: "shake", ms: 220, strength: 0.45, t: 80 },
        zap({ at: "lumen", size: 2.1, ms: 520, t: 100, c: ROOT_BLUE }),
        E.cardsTo("self", "lumen", 1, { c: ROOT_BLUE }),
      ],
      // 차지 속도 증가 미적용: 파란 정전기 억제 링
      "n2-speed": [
        E.spot("battle", "ring", { size: 1.9, grow: [1.35, 0.72], ms: 520, c: ROOT_BLUE }),
        E.me("volt", { size: 1.6, ms: 460, c: ROOT_BLUE }),
      ],
      // 차지 해제 → 올 인 차지(붉은 번개!) / 브레이크
      "n2-release": [
        { do: "bolt", from: "sky", to: "lumen", rise: 3.4, scale: 1.85, branches: 4, hue: 0, ms: 420, t: 40 },
        E.spot("lumen", "volt", { size: 2.15, ms: 520, t: 100, c: ROOT_ALLIN_RED }),
        ...E.breaking({ c: ROOT_BLUE }),
      ],
    },
  ),

  // 이제벨 · 블러디 메리 (심박 진홍 비네트 + 600 데미지 회피불가 혈격)
  "CB01-AT-036": E.on(
    hit(
      "블러디 메리",
      { do: "screen", effect: "dim", t: -80, in: 60, ms: 340, out: 240, strength: 0.36 },
      { do: "screen", effect: "vignette", t: -60, in: 100, ms: 440, out: 280, strength: 0.78, hue: 350 },
      { do: "burst", at: "target", preset: "bloodMist", scale: 1.45 },
      slash(-28, { size: 3.1, c: BLOOD_BRIGHT, t: 10 }),
      slash(28, { size: 3.0, c: BLOOD_ROSE, t: 85, flip: true }),
      art("droplet", { aim: false, size: 0.56, n: 8, gap: 36, fan: 320, scatter: [1.4, 0.9], ms: 720, t: 40, c: BLOOD_BRIGHT }),
      { do: "screen", effect: "shake", ms: 220, strength: 0.5, t: 20 },
      { do: "hitstop", ms: 65 },
    ),
    {
      // ① 체력이 100이 되도록 지불
      n1: [
        cue("@sig:blood_pact", 980),
        ...E.bleed(9),
        art("smoke", { at: "self", aim: false, size: 2.5, spin: 40, ms: 880, t: 280, alpha: 0.72, c: BLOOD_DARK }),
        { do: "screen", effect: "vignette", in: 180, ms: 520, out: 300, strength: 0.78, hue: 350 },
      ],
      // ② 체력 차이 200당 속도 +1
      n2: [
        E.up("battle", { size: 2.1, c: BLOOD_BRIGHT }),
        E.spot("battle", "lines", { size: 2.4, ms: 520, t: 160, alpha: 0.72, c: BLOOD_ROSE }),
        E.spot("battle", "droplet", { size: 0.52, n: 7, gap: 38, scatter: [1.3, 0.8], drift: [0, -0.78], ms: 620, t: 260, c: BLOOD_BRIGHT }),
      ],
      // ③ 사용 후 브레이크 + 거미 토큰 희생
      n3: [
        art("web", { at: "self", aim: false, size: 2.2, wipe: "out", reveal: 0.25, spin: 18, ms: 760, c: BLOOD_ROSE }),
        art("smoke", { at: "self", aim: false, size: 2.2, spin: 40, ms: 720, alpha: 0.68, c: BLOOD_DARK }),
        ...E.breaking({ c: BLOOD_BRIGHT }),
      ],
    },
    {
      healed: [
        E.fly("lumen", "target", "droplet", { size: 0.52, n: 6, gap: 48, scatter: [0.7, 0.4], ms: 360, t: 280, c: BLOOD_BRIGHT }),
        ...E.mend("target", { t: 310, c: BLOOD_ROSE }),
      ],
    },
  ),

  // 타오 · 음양순환극 무진 (쌍방향 붓 원호 + 음양 조화 유지)
  "CB01-AT-025": E.on(
    {
      name: "음양순환극 무진",
      ability: {
        steps: [
          cue("@sig:yinyang_cycle", 1080),
          art("taiji", { at: "self", aim: false, size: 2.15, spin: 380, grow: [0.58, 1.08], ms: 1050, fade: 0.45 }),
          art("ring", { at: "self", aim: false, size: 2.1, grow: [0.55, 1.32], ms: 800, c: TAO_YIN }),
          art("ring", { at: "self", aim: false, size: 2.1, grow: [0.55, 1.32], ms: 800, t: 180, c: TAO_YANG }),
        ],
      },
    },
    {
      // 무진 적용 (체력 3000 이하)
      "n1-activate": [
        cue("@sig:yinyang_cycle", 1080),
        art("taiji", { at: "self", aim: false, size: 2.1, spin: 420, grow: [0.6, 1.08], ms: 1040, fade: 0.45 }),
        art("ring", { at: "self", aim: false, size: 2.1, grow: [0.55, 1.35], ms: 780, c: TAO_YIN }),
        art("ring", { at: "self", aim: false, size: 2.1, grow: [0.55, 1.35], ms: 780, t: 180, c: TAO_YANG }),
        art("petals", { at: "self", aim: false, size: 1.75, spin: 120, ms: 880, t: 220, c: TAO_YANG }),
      ],
      // 음·양 카운터 중 하나가 0개면 브레이크
      "n1-break": [
        art("shards", { at: "self", aim: false, size: 1.9, grow: [0.45, 1.25], ms: 620, c: TAO_YIN }),
        art("shards", { at: "self", aim: false, size: 1.9, grow: [0.45, 1.25], ms: 620, t: 90, c: TAO_YANG }),
        ...E.breaking({ c: TAO_YANG }),
      ],
    },
  ),

  // 무영 · 극검 -무영참- (청염 발도 + 귀섬 배치)
  "RFS-AT-001": E.on(
    {
      name: "극검 -무영참-",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "screen", effect: "dim", t: -40, in: 50, ms: 1020, out: 180, strength: 0.36 },
          { do: "screen", effect: "flash", in: 16, ms: 140, out: 280, strength: 0.86, t: 1040 },
          { do: "screen", effect: "shake", ms: 380, strength: 0.78, t: 1050 },
          art("flame", { aim: false, size: 2.5, spin: 140, ms: 620, t: 1060, c: MUYOUNG_BLUE }),
          art("feather", { aim: false, size: 0.82, n: 8, gap: 30, fan: 340, scatter: [1.8, 1.1], spin: 85, ms: 720, t: 1070, c: MUYOUNG_WHITE }),
          { do: "hitstop", ms: 90, t: 1060 },
        ],
      },
    },
    {
      n1: [
        cue("@sig:muyoung_blade", 860),
        art("swirl", { at: "self", aim: false, size: 2.2, spin: 220, ms: 620, c: MUYOUNG_BLUE }),
        E.travel("self", "lumen", "sword", { c: MUYOUNG_BLUE }),
        E.onMove(null, "lumen", E.spot("toZone", "blaze", { size: 1.9, spin: 120, ms: 620, t: 460, c: MUYOUNG_BLUE })),
        E.up("lumen", { t: 700, c: MUYOUNG_BLUE }),
      ],
      n2: [
        art("flame", { at: "self", aim: false, size: 1.9, spin: 140, ms: 680, c: MUYOUNG_BLUE }),
        ...E.breaking({ c: MUYOUNG_BLUE }),
        E.travel("self", "lumen", "sword", { c: MUYOUNG_BLUE }),
      ],
    },
  ),

  // 레브 · 밤의 장막 (암흑 장막 하강 + 초승달 + FP 0)
  "DFR-AT-021": E.on(
    {
      name: "밤의 장막",
      ability: {
        steps: [
          cue("@sig:night_veil", 1200),
          art("smoke", { at: "self", aim: false, size: 2.6, spin: 40, ms: 1050, c: REV_SHADE, solid: 0.72 }),
          art("crescent_moon", { at: "self", aim: false, size: 1.9, grow: [0.68, 1.06], ms: 980, t: 100, c: REV_PALE }),
          art("feather", { at: "self", aim: false, size: 0.85, n: 8, gap: 40, fan: 300, scatter: [1.5, 1.0], spin: 65, ms: 980, t: 120, c: REV_PALE }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:night_veil", 1200),
        art("smoke", { at: "self", aim: false, size: 2.6, spin: 40, ms: 1000, c: REV_SHADE, solid: 0.7 }),
        ...E.breaking({ c: REV_PALE }),
        E.cardsTo("side", "lumen", 1, { c: REV_PALE }),
        ...E.zeroFp("portrait"),
        ...E.zeroFp("rivalPortrait"),
      ],
    },
  ),

  // 부쿠키 · 설국 (수비 얼티밋: 눈보라 + 효과 무효 + 서리)
  "CB04-AT-001": E.on(
    {
      name: "설국",
      judged: {
        when: "any",
        replaceClash: true,
        steps: [
          { do: "snowstorm", ms: 1800 },
          { do: "screen", effect: "tint", in: 140, ms: 720, out: 420, strength: 0.24, hue: 198 },
          art("snowflake", { at: "self", aim: false, size: 2.1, spin: 70, ms: 1050, c: SNOW_ICE }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:frost_seal", 920),
        art("snowflake", { at: "self", aim: false, size: 1.95, spin: 80, ms: 860, c: SNOW_ICE }),
        E.spot("rivalBattle", "ice", { size: 2.6, grow: [0.5, 1.05], ms: 900, t: 240, fade: 0.65, c: SNOW_ICE }),
        p("ice", 0.8, { at: "rivalBattle", t: 260 }),
        ...E.bind("rivalBattle", { t: 400, c: SNOW_ICE }),
      ],
      n2: [
        E.me("ice", { size: 1.9, ms: 620, c: SNOW_ICE }),
        ...E.breaking({ c: SNOW_ICE }),
        E.spot("rivalHand", "ice", { size: 2.2, grow: [0.5, 1.05], ms: 860, t: 400, fade: 0.6, c: SNOW_ICE }),
        E.spot("rivalHand", "snowflake", { size: 1.35, spin: 80, ms: 820, t: 480, c: SNOW_AURORA }),
        { do: "screen", effect: "tint", in: 220, ms: 420, out: 360, strength: 0.34, hue: 200, t: 340 },
      ],
    },
  ),

  // 린 · 나찰폭염사왕 (폭염 분출 + 불씨 전량 소모 + 콤보 전용 시그니처)
  "CB01-AT-031": E.on(
    {
      ...hit(
        "나찰폭염사왕",
        { do: "screen", effect: "flash", in: 25, ms: 110, out: 220, strength: 0.56, t: -20 },
        { do: "screen", effect: "shake", ms: 260, strength: 0.62, t: 20 },
        art("dragon", { aim: false, size: 2.95, y: 0.62, drift: [0, -0.95], wipe: "up", reveal: 0.3, ms: 900, t: -100, c: RIN_FIRE }),
        art("dragon", { aim: false, size: 2.35, x: 0.9, y: 0.5, flip: true, drift: [-0.3, -0.7], wipe: "up", reveal: 0.3, ms: 820, c: RIN_SUN }),
        art("flame", { aim: false, size: 3.1, spin: 180, ms: 760, c: RIN_FIRE }),
        art("blaze", { aim: false, size: 3.4, y: -0.45, wipe: "up", ms: 720, t: 40, c: RIN_SUN }),
        p("explosion", 0.85, { t: 20 }),
        ...smash({ size: 2.85, c: RIN_SUN, t: 60 }),
        { do: "hitstop", ms: 75 },
      ),
      // 보통 콤보로만 쓰이는 기술이므로 콤보 타격 때도 나찰 가면·폭염 기둥 시그니처를 함께 띄운다
      combo: {
        steps: [
          cue("@sig:rakshasa_inferno", 1080),
          { do: "screen", effect: "flash", in: 25, ms: 90, out: 200, strength: 0.45, t: -10 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.55, t: 20 },
          art("dragon", { aim: false, size: 2.75, y: 0.58, drift: [0, -0.9], wipe: "up", reveal: 0.3, ms: 860, t: -90, c: RIN_FIRE }),
          art("flame", { aim: false, size: 2.95, spin: 180, ms: 740, c: RIN_FIRE }),
          art("blaze", { aim: false, size: 3.2, y: -0.42, wipe: "up", ms: 700, t: 40, c: RIN_SUN }),
          p("explosion", 0.8, { t: 20 }),
          ...smash({ size: 2.65, c: RIN_SUN, t: 60 }),
          { do: "hitstop", ms: 70 },
        ],
      },
    },
    {
      n1: [
        cue("@sig:rakshasa_ember", 960),
        ...E.drain("ember", "blaze", "battle", { size: 0.65, spin: 220, c: RIN_SUN }),
        art("flame", { at: "self", aim: false, size: 2.45, spin: 160, t: 380, ms: 700, c: RIN_FIRE }),
        art("blaze", { at: "battle", aim: false, size: 2.8, y: -0.4, wipe: "up", t: 520, ms: 640, c: RIN_SUN }),
        E.up("battle", { t: 560, size: 2.0, c: RIN_SUN }),
      ],
      n2: [
        art("flame", { at: "self", aim: false, size: 2.2, spin: 160, ms: 700, c: RIN_FIRE }),
        p("ember", 1.0, { at: "self", t: 180 }),
        ...E.breaking({ c: RIN_FIRE }),
      ],
    },
  ),

  // 미녕이 · 달의 권능 (보름달 + 은빛 월광 기둥 + 하이텐션 무효 바운스)
  "CB03-AT-001": E.on(
    hit(
      "달의 권능",
      { do: "screen", effect: "dim", t: -80, in: 60, ms: 340, out: 240, strength: 0.32 },
      { do: "screen", effect: "flash", in: 30, ms: 100, out: 220, strength: 0.5, t: 0 },
      art("moon", { aim: false, size: 3.6, y: -0.32, grow: [0.6, 1.06], ms: 1100, fade: 0.6, alpha: 0.85, c: MOON_SILVER, t: -200 }),
      art("beam", { aim: false, size: 5.0, y: -1.6, stretch: 0.9, wipe: "down", ms: 660, c: MOON_SILVER }),
      ...smash({ size: 2.85, c: MOON_SILVER, t: 60 }),
      art("star5", { aim: false, size: 0.6, n: 8, gap: 38, scatter: [1.7, 1.2], spin: 160, ms: 700, t: 80, c: MOON_PINK }),
      { do: "hitstop", ms: 70 },
    ),
    {
      n1: [
        cue("@sig:moon_judgment", 960),
        E.me("crescent_moon", { size: 1.85, spin: 40, ms: 760, c: MOON_SILVER }),
        E.spot("rivalBattle", "moon", { size: 2.8, y: -0.3, grow: [0.5, 1.05], ms: 960, t: 160, fade: 0.65, alpha: 0.85, c: MOON_SILVER }),
        ...E.bounce(500, { c: MOON_SILVER }),
      ],
      n2: [
        ...[0, 1, 2].map((i) => E.me("crescent_moon", { size: 0.78, x: (i - 1) * 0.65, y: 0.3, grow: [0.4, 1], ms: 760 - i * 60, t: i * 110, c: MOON_PINK })),
        E.up("battle", { t: 420, c: MOON_SILVER }),
      ],
      n3: [
        E.me("star5", { size: 0.62, n: 6, gap: 40, scatter: [1.6, 1.4], ms: 700, t: 220, c: MOON_PINK }),
        ...E.breaking({ c: MOON_SILVER }),
        ...E.noCatch(420),
      ],
    },
  ),

  // 리타 · 별빛의 아이 (세트한 카드 수만큼 별똥별 공전 + 성녀 배치)
  "DFR-AT-027": E.on(
    {
      name: "별빛의 아이",
      ability: {
        steps: [
          cue("@sig:starlight_orbit", 860),
          art("seal", { at: "self", aim: false, size: 2.05, spin: 70, ms: 900, c: STAR_GOLD }),
          art("star5", { at: "self", aim: false, size: 0.55, n: 6, gap: 55, scatter: [1.9, 1.3], spin: 140, ms: 780, c: STAR_BLUE }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:starlight_orbit", 860),
        E.travel("side", "self", "star5", { c: STAR_GOLD }),
        art("star5", { at: "self", aim: false, size: 0.6, n: 5, gap: 50, scatter: [1.6, 1.1], spin: 160, ms: 740, c: STAR_BLUE }),
      ],
      n2: [
        cue("@sig:starlight_orbit", 860),
        E.travel("side", "lumen", "star5", { c: STAR_GOLD }),
        art("beam", { at: "lumen", aim: false, size: 3.6, y: -0.9, stretch: 0.7, wipe: "down", ms: 840, t: 220, c: STAR_BLUE }),
      ],
      n3: [
        E.cardsTo("self", "list", 1, { c: STAR_BLUE }),
        ...E.breaking({ c: STAR_GOLD }),
      ],
    },
  ),

  // 리타 · 별의 심판 (카드 위에서 아스트랄 구체 성장 → 직선 사출, 콤보 시도 메테오만 표시)
  "CB01-AT-028": E.on(
    {
      name: "별의 심판",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { do: "screen", effect: "flash", in: 20, ms: 200, out: 340, strength: 0.94, t: 860 },
          { do: "screen", effect: "shake", ms: 400, strength: 0.8, t: 870 },
          ...smash({ size: 4.1, c: STAR_BLUE, t: 880 }),
          art("star5", { aim: false, size: 0.92, n: 10, gap: 34, scatter: [2.0, 1.4], spin: 180, ms: 840, t: 900, c: STAR_BLUE }),
          { do: "hitstop", ms: 95, t: 880 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:blue_meteor", 1580), t: -880 },
          { do: "screen", effect: "flash", in: 20, ms: 200, out: 340, strength: 0.9, t: -20 },
          { do: "screen", effect: "shake", ms: 380, strength: 0.76, t: -10 },
          ...smash({ size: 3.9, c: STAR_BLUE, t: 0 }),
          art("star5", { aim: false, size: 0.88, n: 10, gap: 34, scatter: [1.9, 1.3], spin: 180, ms: 820, t: 20, c: STAR_BLUE }),
          { do: "hitstop", ms: 90 },
        ],
      },
    },
    {
      n1: [
        art("beam", { at: "lumen", aim: false, size: 4.0, y: -1.1, stretch: 0.75, wipe: "down", ms: 860, c: STAR_BLUE }),
        art("star5", { at: "lumen", aim: false, size: 0.72, n: 5, gap: 50, scatter: [1.5, 1.1], spin: 160, ms: 740, t: 120, c: STAR_BLUE }),
      ],
      n2: [E.down("battle", { t: 180, c: STAR_GOLD })],
      n3: [
        E.me("star5", { size: 0.62, n: 6, gap: 40, scatter: [1.6, 1.4], drift: [0, 0.6], ms: 760, t: 240, c: STAR_BLUE }),
        ...E.breaking({ c: STAR_BLUE }),
      ],
    },
  ),

  // 이오몽 · 진•오몽!! 킥!! (설풍 스피드라인 + 오목눈이 강타)
  "CB01-AT-001": E.on(
    hit(
      "진•오몽!! 킥!!",
      { do: "along", at: "target", preset: "gust", y: 0.6, reach: 1.5, tilt: 0.1, density: 2.4, sweep: 240 },
      { do: "burst", at: "target", preset: "gustBurst", scale: 1.55, t: 60 },
      kick(-18, { size: 3.0, c: IOMONG_ICE }),
      ...smash({ size: 2.75, c: IOMONG_GOLD, t: 50 }),
      { do: "screen", effect: "shake", ms: 240, strength: 0.56, t: 20 },
      { do: "hitstop", ms: 75 },
    ),
    {
      n1: [
        art("bird", { at: "self", aim: false, size: 1.25, ms: 640, c: IOMONG_SNOW }),
        E.fly("self", "portrait", "feather", { size: 0.62, n: 4, gap: 80, scatter: [0.6, 0.4], spin: 200, ms: 520, t: 680, c: IOMONG_SNOW }),
        E.spot("portrait", "star5", { size: 1.25, ms: 620, t: 620, c: IOMONG_GOLD }),
      ],
      n2: [
        E.me("bird", { size: 1.2, ms: 560, c: IOMONG_SNOW }),
        E.spot("battle", "swirl", { size: 2.45, spin: 320, wipe: "turn", ms: 760, t: 220, c: IOMONG_ICE }),
        E.spot("battle", "sweep", { size: 2.1, angle: 90, x: 0.3, drift: [0.4, 0], wipe: "right", trail: true, ms: 460, t: 400, c: IOMONG_ICE }),
      ],
      n3: [
        art("feather", { at: "self", aim: false, size: 0.72, n: 6, gap: 38, fan: 320, scatter: [1.3, 0.9], spin: 70, ms: 820, t: 160, c: IOMONG_SNOW }),
        ...E.breaking({ c: IOMONG_SNOW }),
      ],
    },
  ),

  // 델피 · 개러지 스타일 (다운 스탠스 전환 + 개러지 토큰 소모)
  "DFR-AT-017": E.on(
    {
      name: "개러지 스타일",
      ability: {
        steps: [
          cue("@sig:garage_shift", 780),
          art("crack", { at: "self", aim: false, size: 2.25, wipe: "out", reveal: 0.25, ms: 880, c: GARAGE_EARTH }),
          art("gear", { at: "self", aim: false, size: 1.5, spin: 120, ms: 820, c: GARAGE_EARTH }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:garage_shift", 780),
        art("gear", { at: "lumen", aim: false, size: 1.6, spin: 160, ms: 760, c: GARAGE_EARTH }),
        art("crack", { at: "self", aim: false, size: 2.2, wipe: "out", reveal: 0.22, ms: 840, t: 120, c: GARAGE_EARTH }),
        art("smoke", { at: "self", aim: false, size: 2.1, spin: 30, ms: 760, t: 140, alpha: 0.55, c: GARAGE_EARTH }),
      ],
    },
  ),

  // CMYK · 클라이막스! (삼원색 콘서트 무대 + 음파 링 + 콤보 강화)
  "DFR-AT-001": E.on(
    hit(
      "클라이막스!",
      ...[-0.8, 0, 0.8].map((x, i) =>
        art("beam", { aim: false, size: 4.4, x: x * 1.1, y: -1, angle: -x * 28, stretch: 0.5, wipe: "down", ms: 740, fade: 0.4, alpha: 0.62, c: [CMYK_C, CMYK_M, CMYK_Y][i]!, t: i * 45 }),
      ),
      art("soundwave", { aim: false, size: 3.1, spin: 60, grow: [0.5, 1.25], ms: 680, c: CMYK_M }),
      art("soundwave", { aim: false, size: 2.4, spin: -80, grow: [0.5, 1.2], ms: 620, t: 80, c: CMYK_C }),
      art("drum", { aim: false, size: 2.8, grow: [0.5, 1.25], ms: 480, t: 110, c: CMYK_Y }),
      p("confetti", 1.15, { t: 100 }),
      { do: "screen", effect: "shake", ms: 220, strength: 0.48, t: 20 },
      { do: "hitstop", ms: 70 },
    ),
    {
      n1: [
        cue("@sig:climax_encore", 740),
        E.travel("hand", "battle", "note", { c: CMYK_M }),
        E.onMove("hand", "battle", art("soundwave", { at: "toZone", aim: false, size: 2.8, t: 440, c: CMYK_M })),
        E.onMove("hand", "battle", art("soundwave", { at: "toZone", aim: false, size: 2.2, spin: -80, t: 540, c: CMYK_C })),
      ],
      n2: [
        ...[CMYK_C, CMYK_M, CMYK_Y].map((c, i) =>
          E.spot("hand", "note", { size: 0.92, x: (i - 1) * 0.8, y: 0.1, drift: [0, -0.5], grow: [0.5, 1.05], ms: 760, t: 200 + i * 110, c }),
        ),
        E.up("hand", { t: 400, c: CMYK_M }),
        ...E.breaking({ c: CMYK_M }),
      ],
    },
  ),

  // 핀프 · 라스트 워드 (상대를 붙잡고 초대형 자폭 + 동시 1000 자해·브레이크)
  "RFS-AT-013": E.on(
    hit(
      "라스트 워드",
      { do: "screen", effect: "flash", in: 20, ms: 220, out: 340, strength: 0.96, t: 0 },
      { do: "screen", effect: "shake", ms: 440, strength: 0.92, t: 0 },
      art("ring", { size: 5.2, grow: [0.22, 1.35], ms: 880, t: 20, c: FINF_LIME }),
      art("ring", { size: 3.8, grow: [0.28, 1.25], ms: 760, t: 70, c: FINF_WARN }),
      ...smash({ size: 4.4, c: FINF_LIME, t: 20 }),
      art("shards", { size: 3.4, grow: [0.4, 1.6], ms: 860, t: 30, c: FINF_STEEL }),
      p("explosion", 2.1, { t: 20 }),
      p("explosion", 1.8, { t: 90, hue: 22 }),
      { do: "hitstop", ms: 105 },
    ),
    {
      n1: [
        cue("@sig:last_word_purge", 780),
        E.me("mech", { size: 1.8, ms: 620, c: FINF_STEEL }),
        ...E.fixSpeed(true, { c: FINF_LIME }),
        E.travel("lumen", "side", "gear", { c: FINF_STEEL }),
        E.onMove("lumen", "side", E.spot("fromZone", "shards", { size: 1.9, grow: [0.4, 1.35], ms: 520, c: FINF_STEEL })),
      ],
      n2: [
        cue("@sig:last_word_purge", 780),
        ...E.breaking({ c: FINF_LIME }),
        ...smash({ at: "hand", size: 2.35, c: FINF_WARN, t: 220 }),
        p("explosion", 0.85, { at: "hand", t: 240 }),
      ],
    },
  ),

  // 키메라 · 야나르타쉬 (9속성 파편 + 암흑 인장 + 배틀 종료)
  "CB02-AT-001": E.on(
    hit(
      "야나르타쉬",
      { do: "screen", effect: "flash", in: 20, ms: 140, out: 260, strength: 0.72, t: 0 },
      { do: "screen", effect: "shake", ms: 340, strength: 0.74, t: 10 },
      art("dark_seal", { aim: false, size: 3.6, spin: 100, wipe: "turn", reveal: 0.25, ms: 1020, t: -160, c: CHIMERA_RED }),
      art("flame", { aim: false, size: 3.2, spin: 160, ms: 860, c: CHIMERA_RED }),
      ...smash({ size: 3.2, c: CHIMERA_RED }),
      art("shards", { size: 3.1, grow: [0.4, 1.35], ms: 720, t: 50, c: CHIMERA_RED }),
      art("shards", { size: 2.5, grow: [0.4, 1.35], ms: 680, t: 90, c: CHIMERA_ARK }),
      { do: "hitstop", ms: 85 },
    ),
    {
      n1: [
        cue("@sig:chimera_flare", 960),
        art("flame", { at: "self", aim: false, size: 2.2, ms: 700, c: CHIMERA_RED }),
        E.up("battle", { size: 1.95, c: CHIMERA_RED }),
      ],
      n2: [
        art("dark_seal", { at: "self", aim: false, size: 2.1, spin: 70, ms: 840, c: CHIMERA_RED }),
        ...E.breaking({ c: CHIMERA_RED }),
        ...E.bind("battle", { t: 460, c: CHIMERA_RED }),
        ...E.bind("rivalBattle", { t: 460, c: CHIMERA_RED }),
        { do: "screen", effect: "dim", t: 400, in: 200, ms: 360, out: 320, strength: 0.44 },
      ],
    },
  ),

  // 루트 · 스톰슬레이어 (쌍둥이 프랙탈 낙뢰 + 뇌광 참격 + 방어 불가)
  "DFR-AT-015": E.on(
    hit(
      "스톰슬레이어",
      { do: "bolt", from: "sky", to: "target", rise: 3.6, scale: 1.9, branches: 5, hue: 208, ms: 400, t: -40 },
      { do: "screen", effect: "flash", in: 20, ms: 120, out: 240, strength: 0.78, t: 0 },
      { do: "screen", effect: "shake", ms: 300, strength: 0.68, t: 10 },
      slash(-40, { size: 3.5, c: STORM_GOLD, t: 40 }),
      slash(40, { size: 3.5, c: ROOT_BLUE, t: 120, flip: true }),
      art("swirl", { aim: false, size: 3.1, spin: 300, ms: 660, t: 60, c: ROOT_BLUE }),
      { do: "hitstop", ms: 80 },
    ),
    {
      n1: [
        cue("@sig:storm_slayer", 920),
        { do: "bolt", from: "sky", to: "self", rise: 3.4, scale: 1.75, branches: 4, hue: 208, ms: 380 },
        E.spot("rivalBattle", "shards", { size: 2.3, grow: [0.4, 1.3], ms: 580, t: 420, c: ROOT_BLUE }),
        E.up("battle", { t: 360, size: 1.95, c: STORM_GOLD }),
        E.shatter("hand", 1, { c: ROOT_BLUE }),
        E.shatter("list", 1, { c: ROOT_BLUE }),
      ],
      n2: [
        ...E.breaking({ c: ROOT_BLUE }),
        E.travel("self", "hand", "volt", { c: ROOT_BLUE }),
        E.me("volt", { size: 2.0, ms: 460, c: STORM_GOLD }),
      ],
    },
  ),

  // 타오 · 음양각성 (조화 각성 + 1콤보 후 700 데미지)
  "DFR-AT-023": E.on(
    {
      name: "음양각성",
      ability: {
        steps: [
          cue("@sig:yinyang_awaken", 960),
          art("flame", { at: "self", aim: false, size: 2.3, spin: 220, ms: 960, c: TAO_YANG }),
          art("taiji", { at: "self", aim: false, size: 1.85, spin: 360, ms: 960 }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:yinyang_awaken", 960),
        E.travel("self", "lumen", "taiji", { c: TAO_YANG }),
        art("ring", { at: "lumen", aim: false, size: 2.2, grow: [0.5, 1.35], ms: 760, t: 220, c: TAO_YIN }),
        art("ring", { at: "lumen", aim: false, size: 2.2, grow: [0.5, 1.35], ms: 760, t: 340, c: TAO_YANG }),
      ],
      "n2-combo-end": [
        cue("@sig:yinyang_awaken", 820),
        ...smash({ at: "rivalHand", size: 2.9, c: TAO_YANG }),
        art("taiji", { at: "rivalHand", aim: false, size: 2.1, spin: 420, ms: 740 }),
        { do: "hitstop", ms: 70 },
      ],
      "n2-harmony-lost": [
        art("shards", { at: "self", aim: false, size: 2.0, grow: [0.45, 1.25], ms: 620, c: TAO_YIN }),
        ...E.breaking({ c: TAO_YANG }),
      ],
    },
  ),

  // 울프 · 사냥 개시 (푸른 보름달 + 하울링 FP 강탈)
  "CB01-AT-016": E.on(
    {
      name: "사냥 개시",
      ability: {
        steps: [
          cue("@sig:wolf_hunt", 920),
          art("moon", { at: "self", aim: false, size: 2.0, ms: 980, c: WOLF_BLUE }),
          art("claws", { at: "self", aim: false, size: 1.9, wipe: "down", trail: true, ms: 560, t: 160, c: WOLF_BLUE }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:wolf_hunt", 880),
        E.loseFp(2, { c: WOLF_BLUE }),
      ],
      n2: [
        art("moon", { at: "self", aim: false, size: 2.1, ms: 840, c: WOLF_BLUE }),
        ...E.breaking({ c: WOLF_BLUE }),
      ],
    },
  ),

  // 울프 · 처형의 밤 (핏빛 보름달 + 교차 처형 발톱)
  "DFR-AT-019": E.on(
    {
      name: "처형의 밤",
      ability: {
        steps: [
          cue("@sig:execution_night", 1240),
          art("claws", { at: "self", aim: false, size: 2.1, angle: -24, wipe: "down", trail: true, ms: 620, t: 160, c: WOLF_RED }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:execution_night", 1240),
        { do: "screen", effect: "vignette", in: 180, ms: 640, out: 340, strength: 0.78, hue: 352 },
        ...E.breaking({ c: WOLF_RED }),
      ],
    },
  ),

  // 키스 · 럭키 데이즈 (황금 예고장 3장 부채 + 토끼 마크)
  "DFR-AT-018": E.on(
    {
      name: "럭키 데이즈",
      ability: {
        steps: [
          cue("@sig:lucky_days", 1220),
          art("card", { at: "self", aim: false, size: 0.95, n: 3, gap: 60, fan: 70, y: -0.15, grow: [0.5, 1.12], ms: 860, c: EXIT_GOLD }),
          art("star5", { at: "self", aim: false, size: 0.8, n: 6, gap: 45, scatter: [1.5, 1.0], spin: 140, ms: 760, t: 100, c: EXIT_GOLD }),
          p("confetti", 0.95, { at: "self", t: 120 }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:lucky_days", 1220),
        E.cardsTo("side", "lumen", 3, { c: EXIT_GOLD }),
        E.cardsTo("hand", "list", 1, { c: EXIT_PINK }),
        art("star5", { at: "lumen", aim: false, size: 0.78, n: 6, gap: 48, scatter: [1.5, 0.9], spin: 140, ms: 760, t: 220, c: EXIT_GOLD }),
        p("confetti", 0.85, { at: "lumen", t: 260 }),
      ],
      n2: [
        art("ring", { at: "lumen", aim: false, size: 2.2, grow: [0.45, 1.25], ms: 720, c: EXIT_GOLD }),
        art("card", { at: "lumen", aim: false, size: 0.75, n: 3, gap: 55, fan: 50, ms: 700, c: EXIT_GOLD }),
      ],
    },
  ),

  // 비올라 · 팜므파탈 (벨벳 장미 개화 + 은연 등불 2개 — n2는 ABILITY_FX가 SignatureUltimate를 띄우므로 @sig 큐 중복 금지)
  "CB01-AT-020": E.on(
    {
      name: "팜므파탈",
      ability: {
        steps: [
          cue("@sig:femme_fatale", 1360),
          art("rose", { at: "self", aim: false, size: 1.9, spin: 50, wipe: "out", ms: 1020, c: FEMME_ROSE }),
          art("swirl", { at: "self", aim: false, size: 2.1, spin: 240, wipe: "turn", ms: 900, c: FEMME_PINK }),
        ],
      },
    },
    {
      n1: [
        E.travel("self", "lumen", "rose", { c: FEMME_ROSE }),
        art("swirl", { at: "lumen", aim: false, size: 2.0, spin: 240, wipe: "turn", ms: 840, t: 220, c: FEMME_PINK }),
      ],
      n2: [
        art("rose", { at: "lumen", aim: false, size: 1.75, spin: 45, wipe: "out", ms: 920, c: FEMME_ROSE }),
        E.earn(["lantern", FEMME_PINK], 2, "lumen"),
        p("charm", 0.9, { at: "lumen", t: 180 }),
        art("swirl", { at: "lumen", aim: false, size: 2.1, spin: 220, wipe: "turn", ms: 880, t: 240, c: FEMME_PINK }),
      ],
      "n2-recovery": [
        art("lantern", { at: "lumen", aim: false, size: 1.1, grow: [1.05, 0.55], ms: 720, fade: 0.75, c: FEMME_PINK }),
        art("smoke", { at: "lumen", aim: false, size: 1.35, drift: [0, -0.55], ms: 740, t: 120, alpha: 0.52, c: FEMME_PINK }),
      ],
    },
  ),

  // 요한 · 프로페테스 (예언의 성좌 + 홀짝 판별 + 예지 +2)
  "CB01-AT-034": E.on(
    {
      name: "프로페테스",
      ability: {
        steps: [
          cue("@sig:prophetes", 1300),
          art("web", { at: "self", aim: false, size: 2.4, spin: 32, wipe: "out", ms: 1080, c: PROPH_GOLD }),
          art("eye", { at: "self", aim: false, size: 1.65, ms: 980, t: 120, c: PROPH_VIOLET }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:prophetes", 1300),
        ...E.peek({ c: PROPH_GOLD }),
        ...E.breaking({ c: PROPH_VIOLET }),
      ],
      right: [
        ...E.earn(["eye", PROPH_GOLD], 2, "lumen"),
        glint({ at: "rivalHand", size: 1.9, c: PROPH_GOLD, t: 180 }),
      ],
      wrong: [
        art("smoke", { at: "self", aim: false, size: 2.0, ms: 680, alpha: 0.65, c: PROPH_VIOLET }),
        E.discard(1, { c: PROPH_VIOLET }),
      ],
    },
  ),

  // 니아 · 슈퍼 퍼펙트 지니어스 (민트 정밀 기어 + 고양이 마크 + 사이드 니아 기술 호출)
  "CB01-AT-006": E.on(
    {
      name: "슈퍼 퍼펙트 지니어스",
      ability: {
        steps: [
          cue("@sig:genius", 1180),
          art("gear", { at: "self", aim: false, size: 2.15, spin: 180, ms: 920, c: NIA_MINT }),
          art("gear", { at: "self", aim: false, size: 1.15, x: 0.78, y: -0.58, spin: -260, ms: 920, c: PLAT_WHITE }),
          art("cat", { at: "self", aim: false, size: 1.25, ms: 840, t: 120, c: NIA_MINT }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:genius", 1180),
        ...E.breaking({ c: NIA_MINT }),
        E.travel("side", "battle", "gear", { c: NIA_MINT }),
        E.up("battle", { t: 480, c: NIA_MINT }),
      ],
      n2: [
        cue("@sig:genius", 1040),
        ...E.breaking({ c: NIA_MINT }),
        art("shield", { at: "portrait", aim: false, size: 2.0, grow: [0.68, 1.1], ms: 760, t: 160, c: NIA_MINT }),
        art("gear", { at: "portrait", aim: false, size: 1.4, spin: 160, ms: 700, t: 200, c: NIA_MINT }),
      ],
    },
  ),

  // 니아 · 열역학 제2법칙 (열기·냉기 이중 와류 + 자해 600 + 오버 리밋 유지)
  "DFR-AT-012": E.on(
    {
      name: "열역학 제2법칙",
      ability: {
        steps: [
          cue("@sig:thermo", 1320),
          art("flame", { at: "self", aim: false, size: 2.2, spin: 210, ms: 940, c: THERMO_FIRE }),
          art("snowflake", { at: "self", aim: false, size: 1.65, spin: -110, ms: 940, c: THERMO_ICE }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:thermo", 1320),
        ...E.onHurt(
          art("burst", { at: "portrait", aim: false, size: 2.0, grow: [0.4, 1.2], ms: 520, c: THERMO_FIRE }),
          { do: "screen", effect: "shake", ms: 260, strength: 0.5 },
        ),
        ...E.breaking({ c: THERMO_FIRE }),
        art("ring", { at: "lumen", aim: false, size: 2.3, grow: [0.45, 1.3], ms: 780, t: 220, c: THERMO_FIRE }),
        art("ring", { at: "lumen", aim: false, size: 2.3, grow: [0.45, 1.3], ms: 780, t: 340, c: THERMO_ICE }),
        ...E.gainFp(3, { c: NIA_MINT }, "star"),
        E.up("battle", { t: 540, c: THERMO_FIRE }),
      ],
    },
  ),

  // 린 · 무간초열 (심연 화로 + 불씨 4개 소모 → 브레이크 린 기술 리스트 반납)
  "DFR-AT-030": E.on(
    {
      name: "무간초열",
      ability: {
        steps: [
          cue("@sig:infinite_flame", 1280),
          ...[-0.65, 0, 0.65].map((x, i) => art("blaze", { at: "self", aim: false, size: 2.2, x, y: -0.2, wipe: "up", ms: 920, t: i * 90, c: RIN_FIRE })),
          art("dark_seal", { at: "self", aim: false, size: 1.9, spin: 68, wipe: "turn", ms: 1020, c: RIN_SUN }),
        ],
      },
    },
    {
      n1: [
        cue("@sig:infinite_flame", 1280),
        ...E.drain("ember", "blaze", "self", { size: 0.72, spin: 180, c: RIN_FIRE }),
        ...E.fetch("break", "list", 1, { c: RIN_FIRE }),
        art("blaze", { at: "list", aim: false, size: 2.2, y: -0.3, wipe: "up", ms: 840, t: 520, c: RIN_FIRE }),
      ],
    },
  ),

  // 리타 · 스타라이트 (거대 백·청·분홍 성광 빔 — 히트·카운터·콤보 공통, 0.36s 도착 시 데미지)
  "LMI-AT-006": E.on(
    {
      name: "스타라이트",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:starlight_beam", 1040), t: 0 },
          { do: "screen", effect: "flash", in: 16, ms: 160, out: 260, strength: 0.78, t: 340 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.62, t: 350 },
          art("star5", { aim: false, size: 0.82, n: 8, gap: 32, scatter: [1.8, 1.2], spin: 180, ms: 720, t: 360, c: STAR_BLUE }),
          { do: "hitstop", ms: 75, t: 360 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:starlight_beam", 1040), t: -360 },
          { do: "screen", effect: "flash", in: 16, ms: 160, out: 260, strength: 0.74, t: -20 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.58, t: -10 },
          art("star5", { aim: false, size: 0.8, n: 8, gap: 32, scatter: [1.7, 1.1], spin: 180, ms: 700, t: 0, c: STAR_BLUE }),
          { do: "hitstop", ms: 70 },
        ],
      },
    },
    {
      n1: E.cast("star5", E.fetch("list", "hand", 1, { c: STAR_BLUE })),
      n2: E.cast("star5", E.discard(1, { c: STAR_GOLD }), E.gainFp(3, { t: 860, size: 0.55, c: STAR_GOLD }, "star5")),
      n3: E.cast("star", E.fly("lumen", "battle", "star", { size: 1, t: 480, c: STAR_GOLD }), E.up("battle", { t: 500, c: STAR_GOLD })),
    },
  ),

  // 리타 · 슈팅스타 (공중 마법진 6개 + 곡선 광선 일제 사출 — 히트·카운터·콤보 공통, 0.56s 도착 시 데미지)
  "CB02-AT-035": E.on(
    {
      name: "슈팅스타",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:shooting_star", 1120), t: 0 },
          { do: "screen", effect: "flash", in: 16, ms: 140, out: 240, strength: 0.66, t: 540 },
          { do: "screen", effect: "shake", ms: 280, strength: 0.54, t: 550 },
          art("star5", { aim: false, size: 0.72, n: 8, gap: 28, scatter: [1.6, 1.1], spin: 180, ms: 680, t: 560, c: STAR_BLUE }),
          { do: "hitstop", ms: 65, t: 560 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:shooting_star", 1120), t: -560 },
          { do: "screen", effect: "flash", in: 16, ms: 140, out: 240, strength: 0.64, t: -20 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.5, t: -10 },
          art("star5", { aim: false, size: 0.7, n: 8, gap: 28, scatter: [1.5, 1.0], spin: 180, ms: 660, t: 0, c: STAR_BLUE }),
          { do: "hitstop", ms: 60 },
        ],
      },
    },
    {
      n1: E.cast("star5", E.fly("hand", "rivalHand", "star5", { size: 1.2, spin: 360, ms: 420, t: 760, c: STAR_BLUE }), E.spot("rivalHand", "reticle", { size: 1.9, grow: [1.6, 0.9], spin: 90, ms: 820, t: 180, c: STAR_GOLD })),
      n2: E.cast("star5", E.noGet(), E.gainFp(2, { t: 860, size: 0.55, c: STAR_GOLD }, "star5")),
      n3: E.cast("seal", E.bind("hand", { c: STAR_GOLD })),
    },
  ),

  // ---------------------------------------------------------------- 니아 · 라이!/레피! 로봇 팔 전용 연출 (카드가 부딪히지 않고 로봇 팔·개틀링이 직접 공격)

  // 라이! 개틀링! (개틀링만 쏘고 카드는 부딪히지 않음)
  "CB01-AT-008": E.on(
    {
      name: "라이! 개틀링!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_gatling", 920), t: 0 },
          { do: "screen", effect: "shake", ms: 340, strength: 0.56, t: 120 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_gatling", 920), t: -520 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.52, t: -400 },
        ],
      },
    },
    {
      n1: E.cast("thrust", E.fetch("list", "lumen", 3, { c: NIA_MINT }), E.up("battle", { t: 760, c: NIA_MINT })),
      n2: E.cast("burst", E.fetch("lumen", "side", 3, { c: NIA_MINT }), E.breaking({ c: NIA_MINT })),
    },
  ),

  // 라이! 레피! 캐논!
  "AWL-AT-015": E.on(
    {
      name: "라이! 레피! 캐논!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_cannon", 960), t: 0 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.62, t: 420 },
          { do: "hitstop", ms: 65, t: 440 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_cannon", 960), t: -440 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.58, t: -20 },
        ],
      },
    },
    { n1: E.cast("burst", E.fetch("lumen", "list", 3, { c: NIA_MINT })) },
  ),

  // 라이! 레피! 러시!
  "LMI-AT-012": E.on(
    {
      name: "라이! 레피! 러시!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_rush", 820), t: 0 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.58, t: 140 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_rush", 820), t: -460 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.54, t: -20 },
        ],
      },
    },
    {
      n1: E.cast("fist", E.fetch("list", "lumen", 1, { c: NIA_MINT })),
      n3: E.cast(["gear", NIA_MINT], E.spot("lumen", "gear", { size: 1.4, spin: 160, n: 3, gap: 80, scatter: [0.9, 0.1], ms: 620, t: 160, c: NIA_MINT }), E.gainFp(2, { c: NIA_MINT }, "gear")),
    },
  ),

  // 레피! 스크류!
  "AWL-AT-013": E.on(
    {
      name: "레피! 스크류!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_screw", 760), t: 0 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.5, t: 360 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_screw", 760), t: -380 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.46, t: -10 },
        ],
      },
    },
    { n1: E.cast("swirl", E.breaking({ c: NIA_MINT }), E.threeOnly({ c: NIA_MINT })), n2: E.cast("fist", E.link({ c: NIA_MINT })) },
  ),

  // 레피! 드릴! (3D 드릴을 카드 앞부분에 달고 카드째 상대에게 돌진!)
  "UNC-AT-012": E.on(
    {
      name: "레피! 드릴!",
      judged: {
        when: "landed",
        steps: [
          { do: "screen", effect: "shake", ms: 300, strength: 0.6, t: 0 },
        ],
      },
    },
    {
      n1: E.cast(["gear", NIA_MINT], E.fly("lumen", "battle", "gear", { size: 0.7, n: 5, gap: 70, spin: 240, t: 520, c: NIA_MINT }), E.surge("battle", { t: 560, c: NIA_MINT })),
      n2: E.cast("swirl", E.link({ c: NIA_MINT })),
      n3: E.cast("thrust", E.onHit(E.fly("break", "rivalHand", "shards", { size: 0.9, n: 3, gap: 60, ms: 380, t: 0, ease: "in", c: NIA_MINT }))),
    },
  ),

  // 라이! 촙!
  "ST1-005": E.on(
    {
      name: "라이! 촙!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_chop", 680), t: 0 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.52, t: 300 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_chop", 680), t: -320 },
          { do: "screen", effect: "shake", ms: 220, strength: 0.48, t: -10 },
        ],
      },
    },
    { n1: E.cast("arc", E.link({ c: NIA_MINT })), n2: E.cast("fist", E.shatter("lumen", 1, { c: NIA_MINT }), E.fetch("list", "hand", 1, { t: 820, c: NIA_MINT })) },
  ),

  // 라이! 레피! 로켓!
  "ST1-009": E.on(
    {
      name: "라이! 레피! 로켓!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_rocket", 880), t: 0 },
          { do: "screen", effect: "shake", ms: 360, strength: 0.72, t: 460 },
          { do: "hitstop", ms: 75, t: 480 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_rocket", 880), t: -480 },
          { do: "screen", effect: "shake", ms: 340, strength: 0.68, t: -20 },
        ],
      },
    },
    {
      n1: E.cast("rocket", E.giveFp(4, { c: THERMO_FIRE })),
      n2: E.cast("rocket", E.after(3, { c: THERMO_FIRE }), E.down("battle", { t: 620, c: THERMO_FIRE })),
      n3: E.cast(["burst", THERMO_FIRE], E.breaking({ c: THERMO_FIRE })),
    },
  ),

  // 라이! 레피! 캐치!
  "UNC-AT-011": E.on(
    {
      name: "라이! 레피! 캐치!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_catch", 760), t: 0 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.54, t: 360 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_catch", 760), t: -380 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.5, t: -10 },
        ],
      },
    },
    {
      "n1-grab-negated": E.cast("fist", E.giveFp(2, { c: NIA_MINT })),
      "n1-opponent-dodge": E.cast("smoke", E.giveFp(2, { c: NIA_MINT })),
      n2: E.cast("fist", E.after(3, { c: NIA_MINT })),
      n3: E.cast(["gear", NIA_MINT], E.link({ c: NIA_MINT })),
      n4: E.cast("burst", E.finish({ c: NIA_MINT }), E.laterFp(1, { c: NIA_MINT })),
    },
  ),

  // 라이! 바운스! (ST1-003): 손등 트윈 코어가 보이는 거대 주먹 내리찍기
  "ST1-003": E.on(
    {
      name: "라이! 바운스!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_bounce", 760), t: 0 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.56, t: 340 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_bounce", 760), t: -360 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.52, t: -10 },
        ],
      },
    },
    { n1: E.cast("burst", E.combo()), n2: E.cast("volt", E.link({ c: NIA_MINT })) },
  ),

  // 니야아앙 (ST1-010): 방어 시 거대 손등 방패벽 (트윈 하늘색 8자 코어 정면)
  "ST1-010": E.on(
    {
      name: "니야아앙",
      judged: {
        when: "any",
        steps: [
          { ...cue("@sig:nia_nyang", 840), t: 0, if: { result: ["guard"] } },
        ],
      },
    },
    {
      "guard-catch": [E.me("cat", { size: 1.4, grow: [0.5, 1.05], ms: 620, c: NIA_MINT }), ...E.catching("cat", { c: NIA_MINT }), E.spot("rivalHand", "claws", { size: 1.8, wipe: "down", trail: true, ms: 420, t: 740, c: NIA_MINT })],
      "no-damage-catch": [E.me("cat", { size: 1.4, grow: [0.5, 1.05], ms: 620, c: NIA_MINT }), ...E.catching("cat", { c: NIA_MINT }), E.spot("rivalHand", "claws", { size: 1.8, flip: true, wipe: "down", trail: true, ms: 420, t: 740, c: NIA_MINT })],
    },
  ),

  // 라이! 레피! 봄버! (ST1-007): 주먹 충돌 + 초대형 화염 폭발
  "ST1-007": E.on(
    {
      name: "라이! 레피! 봄버!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_bomber", 900), t: 0 },
          { do: "screen", effect: "shake", ms: 380, strength: 0.76, t: 340 },
          { do: "hitstop", ms: 75, t: 360 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_bomber", 900), t: -420 },
          { do: "screen", effect: "shake", ms: 340, strength: 0.68, t: -20 },
        ],
      },
    },
    {
      n1: E.cast(["burst", THERMO_FIRE], E.fetch("list", "battle", 1, { c: THERMO_FIRE })),
      n2: E.cast(["burst", THERMO_FIRE], E.steady({ c: THERMO_FIRE })),
    },
  ),

  // 라이! 레피! 블래스트! (PMP-AT-013): 손가락 5개 끝 포구에서 시안 5연사 빔
  "PMP-AT-013": E.on(
    {
      name: "라이! 레피! 블래스트!",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_blast", 980), t: 0 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.64, t: 440 },
          { do: "hitstop", ms: 65, t: 460 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_blast", 980), t: -480 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.6, t: -20 },
        ],
      },
    },
    { n2: E.cast("beam", E.link({ c: NIA_MINT })) },
  ),

  // 죄송합니다아아아앗! (UNC-AT-013): 회피 시 등 뒤에서 펼쳐지는 쌍둥이 로봇 손
  "UNC-AT-013": E.on(
    {
      name: "죄송합니다아아아앗!",
      judged: {
        when: "any",
        steps: [
          { ...cue("@sig:nia_sorry", 620), t: 0, if: { result: ["dodge"] } },
        ],
      },
    },
    {
      n1: [E.me("droplet", { size: 0.5, n: 5, gap: 50, fan: 70, scatter: [1.9, 0.3], y: -0.75, drift: [0, 0.35], ms: 700, c: [120, 215, 255] }), ...E.gainFp(2, { c: NIA_MINT })],
      n2: [E.me("cat", { size: 1.2, ms: 560, grow: [1.1, 0.8], c: NIA_MINT }), ...E.breaking({ c: NIA_MINT })],
    },
  ),

  // 버스트 레이 (ST1-006): 카드 주변 여러 광원에서 상대쪽으로 레이저 일제 사격
  "ST1-006": E.on(
    {
      name: "버스트 레이",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:nia_burst_ray", 920), t: 0 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.56, t: 440 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:nia_burst_ray", 920), t: -460 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.5, t: -10 },
        ],
      },
    },
    { n1: E.cast("beam", E.fixSpeed(), E.undodgeable({ c: NIA_MINT })) },
  ),

  // 레피! 파이어! (ST1-008): 손을 타고 상대에게 고속 돌진해 부딪힘
  "ST1-008": E.on(
    {
      name: "레피! 파이어!",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:nia_fire", 660), t: -120 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.62, t: 0 },
        ],
      },
    },
    { n1: E.cast(["flame", THERMO_FIRE], E.gainFp(5, { c: THERMO_FIRE })), n2: E.cast(["rocket", THERMO_FIRE], E.link({ c: THERMO_FIRE })) },
  ),

  // ---------------------------------------------------------------- 비올라 · 투사체/충격파/가시/무대 춤 전용 연출 (일러스트 기반)

  // 블랙 다트 (ST6-004): 암자색 에너지 다트 3발이 카드에서 상대로 비행
  "ST6-004": E.on(
    {
      name: "블랙 다트",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:viola_dart", 780), t: 0 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.5, t: 360 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:viola_dart", 780), t: -380 },
          { do: "screen", effect: "shake", ms: 220, strength: 0.44, t: -10 },
        ],
      },
    },
    { n1: E.cast("thrust", E.zeroFp("portrait"), E.unblockable()) },
  ),

  // 프렐류드 (RFS-AT-035): 손끝에서 뻗어 나가는 은자색 음파 링 화살
  "RFS-AT-035": E.on(
    {
      name: "프렐류드",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:viola_prelude", 840), t: 0 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.52, t: 380 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:viola_prelude", 840), t: -400 },
          { do: "screen", effect: "shake", ms: 220, strength: 0.46, t: -10 },
        ],
      },
    },
    { n1: E.cast(["petals", BALLARE_VIOLET], E.cardsTo("hand", "side", 2, { t: 480, c: BALLARE_VIOLET }), E.cardsTo("side", "hand", 2, { t: 940, ms: 420 })), n2: E.cast("petals", E.bind("list")) },
  ),

  // 포르티시모 (AWL-AT-043): 백·자색 3중 음파 충격파 폭발
  "AWL-AT-043": E.on(
    {
      name: "포르티시모",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_fortissimo", 760), t: -40 },
          { do: "screen", effect: "shake", ms: 320, strength: 0.62, t: 60 },
        ],
      },
    },
    { n1: E.cast("soundwave", E.paced(), E.spot("battle", "crack", { size: 1.7, wipe: "out", ms: 640, t: 640, alpha: 0.7 })) },
  ),

  // 블랑 아다지오 (LMI-AT-032): 깨지는 순백 무대 충격파 링 + 깃털
  "LMI-AT-032": E.on(
    {
      name: "블랑 아다지오",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_adagio", 840), t: -40 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.48, t: 40 },
        ],
      },
    },
    { n1: E.cast(["feather", BALLARE_GOLD], E.verdict("battle", { c: BALLARE_GOLD })), n2: E.cast(["feather", BALLARE_GOLD], E.combo("battle", { c: BALLARE_GOLD })) },
  ),

  // 퀵 악센트 (UNC-AT-038): 날카로운 분홍·자색 악센트 펄스
  "UNC-AT-038": E.on(
    {
      name: "퀵 악센트",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_accent", 560), t: -20 },
        ],
      },
    },
    { n1: E.cast("soundwave", E.paced()), n2: E.cast(["soundwave", BALLARE_VIOLET], E.paced({ c: BALLARE_VIOLET }), E.earn(["lantern", BALLARE_VIOLET], 1, "lumen"), E.up("battle", { t: 620 })) },
  ),

  // 니들 스파이크 (AWL-AT-042): 아래에서 솟구치는 5줄기 보랏빛 수정 가시
  "AWL-AT-042": E.on(
    {
      name: "니들 스파이크",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:viola_needles", 780), t: 0 },
          { do: "screen", effect: "shake", ms: 280, strength: 0.56, t: 340 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:viola_needles", 780), t: -360 },
          { do: "screen", effect: "shake", ms: 240, strength: 0.5, t: -10 },
        ],
      },
    },
    { n1: E.cast("thorns", E.unblockable()) },
  ),

  // 페인 프리즌 (ST6-009): 사방에서 좁혀 오는 그림자 가시 감옥
  "ST6-009": E.on(
    {
      name: "페인 프리즌",
      judged: {
        when: "landed",
        replaceClash: true,
        steps: [
          { ...cue("@sig:viola_prison", 860), t: 0 },
          { do: "screen", effect: "shake", ms: 340, strength: 0.64, t: 400 },
          { do: "hitstop", ms: 65, t: 420 },
        ],
      },
      combo: {
        steps: [
          { ...cue("@sig:viola_prison", 860), t: -420 },
          { do: "screen", effect: "shake", ms: 300, strength: 0.58, t: -10 },
        ],
      },
    },
    { "fp-advantage-damage": E.cast("thorns", E.surge()), "fp-not-advantage-speed": E.cast("thorns", E.faster()) },
  ),

  // 메르헨 아라베스크 (PMP-AT-029): 무대 세로 조명 + 가시 장미 덩굴
  "PMP-AT-029": E.on(
    {
      name: "메르헨 아라베스크",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_arabesque", 880), t: -60 },
        ],
      },
    },
    { n1: E.cast(["bloom_seal", BALLARE_VIOLET], E.faster({ c: BALLARE_VIOLET }), E.up("battle", { t: 560 })) },
  ),

  // 쉐도우 컷 (ST6-001): 쌍둥이 자색 리본 참격
  "ST6-001": E.on(
    {
      name: "쉐도우 컷",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_shadow_cut", 640), t: -40 },
        ],
      },
    },
    { n1: E.cast("cut", E.up()) },
  ),

  // 그랑 크레센도 (AWL-AT-044): 거대 보랏빛 초승달 발차기 호
  "AWL-AT-044": E.on(
    {
      name: "그랑 크레센도",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_crescent", 780), t: -40 },
          { do: "screen", effect: "shake", ms: 260, strength: 0.52, t: 40 },
        ],
      },
    },
    { n1: E.cast(["swirl", BALLARE_VIOLET], E.fetch("list", "hand", 1, { t: 780 })) },
  ),

  // 템포 드 두 (CB02-AT-026): 거울 파편 2연타 킥
  "CB02-AT-026": E.on(
    {
      name: "템포 드 두",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_mirror_kick", 740), t: -40 },
          { do: "screen", effect: "shake", ms: 280, strength: 0.56, t: 60 },
        ],
      },
    },
    { n1: E.cast(["sweep", BALLARE_VIOLET], E.link({ c: BALLARE_VIOLET })), n2: E.cast("sweep", E.steady()) },
  ),

  // 디베르티스망 (CRS-AT-037): 순백·분홍 리본 소용돌이
  "CRS-AT-037": E.on(
    {
      name: "디베르티스망",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_divertissement", 860), t: -60 },
        ],
      },
    },
    { n1: E.cast(["petals", BALLARE_VIOLET], E.spot("lumen", "lantern", { size: 1, n: 3, gap: 80, scatter: [0.9, 0.1], ms: 700, t: 100, c: BALLARE_VIOLET }), E.fetch("list", "battle", 1)), n2: E.cast(["swirl", BALLARE_VIOLET], E.link({ c: BALLARE_VIOLET }), E.finish()) },
  ),

  // 푸에테 앙 루멘 (ST6-006): 스포트라이트 원형 피루엣
  "ST6-006": E.on(
    {
      name: "푸에테 앙 루멘",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_pirouette", 820), t: -40 },
        ],
      },
    },
    { n1: E.cast("swirl", E.gains("clash"), E.combo("battle", { t: 560 })), n2: E.cast("swirl", E.paced()) },
  ),

  // 아리나 바트망 (ST6-007): 스포트라이트 도약 그랩 + 리본 회오리
  "ST6-007": E.on(
    {
      name: "아리나 바트망",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_battement", 820), t: -40 },
        ],
      },
    },
    { n1: E.cast("sweep", E.paced(), E.steady({ t: 520 })) },
  ),

  // 배드 캐쳐 (ST6-005): 그림자 손 + 자물쇠 봉쇄 링
  "ST6-005": E.on(
    {
      name: "배드 캐쳐",
      judged: {
        when: "landed",
        steps: [
          { ...cue("@sig:viola_bad_catch", 740), t: -40 },
        ],
      },
    },
    { n1: E.cast("thorns", E.fetch("list", "hand", 1, { t: 780 })), n2: E.cast("thorns") },
  ),

  // 쉐프레파라시옹 (ST6-010): 상쇄 시 보랏빛 무대 커튼 링
  "ST6-010": E.on(
    {
      name: "쉐프레파라시옹",
      judged: {
        when: "any",
        steps: [
          { ...cue("@sig:viola_prep", 720), t: 0, if: { result: ["clash"] } },
        ],
      },
    },
    { n1: [E.spot("rivalBattle", "swirl", { size: 2.1, ms: 760, t: 180, c: BALLARE_VIOLET }), E.down("rivalBattle", { t: 420 }), E.spot("battle", "star", { size: 1.9, grow: [0.4, 1.1], ms: 460, t: 620 })], n2: [E.me("petals", { size: 1.9, spin: 40, ms: 700, c: BALLARE_VIOLET }), E.cardsTo("self", "list", 1, { t: 660, c: BALLARE_VIOLET })] },
  ),

  // 씬 녹턴 (UNC-AT-036): 회피 시 심야 은자색 리본 호
  "UNC-AT-036": E.on(
    {
      name: "씬 녹턴",
      judged: {
        when: "any",
        steps: [
          { ...cue("@sig:viola_nocturne", 680), t: 0, if: { result: ["dodge"] } },
        ],
      },
    },
    { n1: [E.me("crescent_moon", { size: 1.9, spin: 40, ms: 860, c: BALLARE_GOLD }), E.shatter("hand", 1, { c: BALLARE_GOLD }), E.shatter("list", 1, { c: BALLARE_GOLD }), E.spot("rivalHand", "star", { size: 1.9, grow: [0.4, 1.1], ms: 420, t: 760 })] },
  ),

  // 차징 스매시 (ST2-005): 차지 상태에서 히트·카운터 시 더 큰 낙뢰·폭발 타격 이펙트
  "ST2-005": E.on(
    {
      name: "차징 스매시",
      judged: {
        when: "landed",
        steps: [
          { do: "bolt", from: "sky", to: "target", scale: 1.5, ms: 380, branches: 3 },
          { do: "burst", at: "target", preset: "blast", t: 20 },
          { do: "bolt", from: "sky", to: "target", scale: 2.3, ms: 460, branches: 5, t: 0, if: { selfState: ["charge"], result: ["hit", "counter"] } },
          { do: "burst", at: "target", preset: "blast", scale: 1.75, t: 10, if: { selfState: ["charge"], result: ["hit", "counter"] } },
          { do: "art", name: "ring", at: "target", aim: false, size: 2.8, grow: [0.35, 1.45], ms: 540, t: 20, color: ROOT_BLUE, if: { selfState: ["charge"], result: ["hit", "counter"] } },
          { do: "hitstop", ms: 85, t: 0, if: { selfState: ["charge"], result: ["hit", "counter"] } },
          { do: "screen", effect: "shake", ms: 420, strength: 0.86, t: 0, if: { selfState: ["charge"], result: ["hit", "counter"] } },
        ],
      },
    },
    { n1: E.cast("volt", E.paced({ c: ROOT_BLUE })), n2: E.cast("lightning", E.fixSpeed(true), E.unblockable({ c: ROOT_BLUE })) },
  ),
};

export function refinedCardOverride(code: string | undefined): CardFx | undefined {
  if (!code) return undefined;
  return OVERRIDES[code.toUpperCase()];
}
