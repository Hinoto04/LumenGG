import { useCatalog } from "../catalog";
import type { PlayEnvelope, Side, VisibleCard } from "../protocol";
import { t } from "../i18n";
import { comboEnd, later, showBanner, showCutIn, type CutInKind } from "./fx";

/**
 * 중요한 카드의 전용 연출을 고른다(anim/playback.ts가 이벤트마다 묻는다).
 *
 * - 얼티밋 공통 컷인: 카드 일러스트가 띠를 타고 들어온다. 공격 기술은 상대에게 들어갔을 때(히트·카운터)만,
 *   수비·특수 기술은 배틀 존에 공개될 때마다 나온다.
 * - 특정 효과(엔진의 ability_id)가 발동하면 그 카드만의 연출(밤의 장막, 라스트 워드).
 * - 특정 판정(이단처형이 어쌔신·상대 체력 1500 이하에서 적중)이면 마무리 연출.
 *
 * 그림은 새로 만들지 않고 카드 일러스트와 패시브 배경(play/public/backdrops/)을 다시 쓴다.
 * 길이는 ×1 기준(ms)이고, 재생기가 배속으로 나눈다.
 */

export const ULTIMATE_MS = 1500;

interface AbilityFx {
  kind: CutInKind;
  title: string;
  sub?: string;
  image?: string;
  ms: number;
}

/** 엔진 효과 ID → 전용 연출. 효과가 실제로 발동했을 때만 나온다. */
const ABILITY_FX: Record<string, AbilityFx> = {
  // 레브 「밤의 장막」(DFR-AT-021): 겟 페이즈 끝, 체력 3000 이하에서 브레이크 → 서로 FP 0, 턴 종료
  "dfr-at-021-n1": {
    kind: "night_veil",
    title: t("밤의 장막"),
    sub: t("서로 FP 0 · 이번 턴 종료"),
    image: "rev_dark_night",
    ms: 2300,
  },
  // 핀프 「라스트 워드」(RFS-AT-013): 사용 후 자신을 브레이크하고 파츠를 모두 잃는다
  "rfs-at-013-n2": {
    kind: "last_word",
    title: t("라스트 워드"),
    sub: t("모든 파츠 해제"),
    image: "finf_zero_suit",
    ms: 1900,
  },
  // 비올라 「팜므파탈」(CB01-AT-020): 루멘 존에 놓이면 은연 +2. 놓여 있는 동안은 배경으로 남는다(backdrops.ts).
  "cb01-at-020-n2": {
    kind: "ultimate",
    title: t("팜므파탈"),
    ms: 1500,
  },
  // 울프 「처형의 밤」(DFR-AT-019 ①): 얼티밋 존에서 브레이크하며 발동. 컷인 뒤 그 턴 동안 배경이 붉은 밤(backdrops.ts).
  "dfr-at-019-n1": {
    kind: "ultimate",
    title: t("처형의 밤"),
    ms: 1500,
  },
};

/** 이단처형(LMI-AT-005) 마무리: 어쌔신 축복 + 상대 체력 1500 이하일 때 +300 */
const EXECUTION_CODE = "LMI-AT-005";
const EXECUTION_HP = 1500;
export const EXECUTION_MS = 1500;

const ON = new Set<unknown>([true, "true", "on", "ON"]);

function metaOf(card: VisibleCard) {
  return card.card_id == null ? undefined : useCatalog.getState().cards[String(card.card_id)];
}

function isUltimate(card: VisibleCard): boolean {
  return !!metaOf(card)?.ultimate;
}

/** 공격 기술인지(type은 화면 언어와 상관없는 원문 분류) */
function isAttack(card: VisibleCard): boolean {
  return (card.type || metaOf(card)?.type) === "공격";
}

/** 판정 결과 중 기술이 상대에게 들어간 것 */
const LANDED = new Set(["hit", "counter"]);

function colorOf(envelope: PlayEnvelope, side: Side): string | undefined {
  const color = envelope.state.players[side]?.character?.color;
  return color ? String(color) : undefined;
}

/**
 * 배틀 존에 공개된 카드가 수비·특수 얼티밋이면 컷인을 띄우고 그 길이(ms, ×1)를 돌려준다. 아니면 0.
 * 공격 얼티밋은 여기서 띄우지 않고 판정에서 들어갔을 때(ultimateHitCheck) 띄운다.
 */
export function ultimateCutIn(envelope: PlayEnvelope, side: Side, card: VisibleCard, me: Side, dur: (ms: number) => number): number {
  if (!isUltimate(card) || isAttack(card)) return 0;
  showUltimate(envelope, side, card, me, dur);
  return ULTIMATE_MS;
}

/**
 * 공격 얼티밋이 상대에게 들어갔으면(히트·카운터) 카드가 부딪히는 순간(delay)에 컷인을 띄운다.
 * 둘 다 들어갔으면(상쇄 없는 맞교환) 우선권 쪽 하나만. 띄웠으면 길이(ms, ×1), 아니면 0.
 */
export function ultimateHitCheck(
  envelope: PlayEnvelope,
  payload: Record<string, unknown>,
  me: Side,
  delay: number,
  dur: (ms: number) => number,
): number {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  const order = envelope.state.priority_player === "p2" ? (["p2", "p1"] as const) : (["p1", "p2"] as const);
  for (const side of order) {
    if (!LANDED.has(String(result[side] ?? ""))) continue;
    const id = cards[side]?.card_instance_id;
    const card = envelope.state.players[side]?.zones.battle.find((item) => !item.hidden && item.instance_id === id) as VisibleCard | undefined;
    if (!card || !isUltimate(card) || !isAttack(card)) continue;
    later(dur(delay), () => showUltimate(envelope, side, card, me, dur));
    return ULTIMATE_MS;
  }
  return 0;
}

function showUltimate(envelope: PlayEnvelope, side: Side, card: VisibleCard, me: Side, dur: (ms: number) => number) {
  showCutIn(
    {
      side,
      kind: "ultimate",
      mine: side === me,
      title: String(card.name || metaOf(card)?.name || ""),
      card,
      color: colorOf(envelope, side),
    },
    dur(ULTIMATE_MS),
  );
}

/** 효과 발동에 걸린 전용 연출. 띄웠으면 길이(ms, ×1), 아니면 0. */
export function abilityCutIn(
  envelope: PlayEnvelope,
  abilityId: unknown,
  side: Side,
  card: VisibleCard | null,
  me: Side,
  dur: (ms: number) => number,
): number {
  const fx = ABILITY_FX[String(abilityId ?? "")];
  if (!fx) return 0;
  showCutIn(
    {
      side,
      kind: fx.kind,
      mine: side === me,
      // 화면 언어로 옮긴 카드 이름이 있으면 그것을 쓴다(fx.title은 이름을 모를 때만).
      title: card?.name || fx.title,
      sub: fx.sub,
      card: card ?? undefined,
      color: colorOf(envelope, side),
      image: fx.image,
    },
    dur(fx.ms),
  );
  return fx.ms;
}

/**
 * 배틀 판정에서 이단처형 마무리가 들어갔으면 카드가 부딪히는 순간(delay)에 참격을 띄운다.
 * 판정 이벤트는 데미지보다 먼저 오므로, 지금 상태의 상대 체력이 맞기 전 체력이다.
 */
export function executionCheck(
  envelope: PlayEnvelope,
  payload: Record<string, unknown>,
  me: Side,
  delay: number,
  dur: (ms: number) => number,
): number {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    if (String(cards[side]?.card_code ?? "").toUpperCase() !== EXECUTION_CODE) continue;
    if (result[side] !== "hit" && result[side] !== "counter") continue;
    const self = envelope.state.players[side];
    const rival = envelope.state.players[side === "p1" ? "p2" : "p1"];
    if (!self || !rival || !ON.has(self.passive_state?.assassin?.value)) continue;
    if (Number(rival.hp) > EXECUTION_HP) continue;
    const card = self.zones.battle.find((item) => !item.hidden && item.instance_id === cards[side]?.card_instance_id) as VisibleCard | undefined;
    later(dur(delay), () =>
      showCutIn(
        {
          side,
          kind: "execution",
          mine: side === me,
          title: t("이단처형"),
          sub: t("어쌔신 · 데미지 +300"),
          card,
          color: colorOf(envelope, side),
          image: "rita_assassin",
        },
        dur(EXECUTION_MS),
      ),
    );
    return EXECUTION_MS;
  }
  return 0;
}

// ---------------------------------------------------------------------------- 콤보·캐치

export const COMBO_START_MS = 1100;
export const COMBO_END_MS = 3200;
/** 콤보 종료 띠를 띄운 뒤 재생을 멈추는 시간(띠는 그 뒤로도 잠깐 남는다) */
export const COMBO_END_WAIT = 2200;

/** 콤보 시작: 얼티밋과 같은 띠에 COMBO 글자가 흐르고 가운데 "COMBO!"가 박힌다. */
export function comboStartCutIn(envelope: PlayEnvelope, side: Side, me: Side, dur: (ms: number) => number): number {
  showCutIn(
    { side, kind: "combo_start", mine: side === me, title: "COMBO!", color: colorOf(envelope, side) },
    dur(COMBO_START_MS),
  );
  return COMBO_START_MS;
}

/** 콤보 종료: 쓴 카드를 띠 위에 한 줄로 늘어놓고 횟수·합계 데미지를 적는다(스크린샷용). */
export function comboEndCutIn(envelope: PlayEnvelope, me: Side, dur: (ms: number) => number): number {
  const combo = comboEnd();
  if (!combo) return 0;
  showCutIn(
    {
      side: combo.side,
      kind: "combo_end",
      mine: combo.side === me,
      title: `${combo.count} COMBO`,
      sub: t("합계 {n}", { n: combo.damage }),
      cards: combo.cards,
      color: colorOf(envelope, combo.side),
    },
    dur(COMBO_END_MS),
  );
  return COMBO_END_WAIT;
}

/**
 * 캐치: 항상 "CATCH!" 글자로, 캐치할 수 있는 최대 스피드(= FP 차이)가 클수록 조금 더 크게.
 * 1이면 0.85배, 10 이상이면 1.3배.
 */
export function catchBanner(payload: Record<string, unknown>, good: boolean, dur: (ms: number) => number): number {
  const speed = Math.max(1, Number(payload.max_speed) || 1);
  const scale = 0.85 + (Math.min(speed, 10) - 1) * 0.05;
  showBanner({ kind: "text", title: "CATCH!", big: true, scale, tone: good ? "good" : "bad" }, dur(1000));
  return 850;
}

// ---------------------------------------------------------------------------- 비올라

/** 상대 방어·회피 판정을 무시하고 들어가는 기술 → 보드 그림 연출(anim/boardFx.ts) */
const PIERCERS: Record<string, "dart" | "needle"> = { "ST6-004": "dart", "AWL-AT-042": "needle" };

export interface PierceFx {
  kind: "dart" | "needle";
  from?: string;
  to?: string;
}

/**
 * 블랙 다트·니들 스파이크가 효과로 상대 방어(·회피)를 막고 들어갔는가.
 * 엔진이 막은 판정을 negated_judgment(측 → 막힌 판정)로 알려 준다. 들어갔으면 연출할 두 카드, 아니면 null.
 */
export function violaPierce(payload: Record<string, unknown>): PierceFx | null {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  const negated = (payload.negated_judgment ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    const other = side === "p1" ? "p2" : "p1";
    const kind = PIERCERS[String(cards[side]?.card_code ?? "").toUpperCase()];
    if (!kind || !LANDED.has(String(result[side] ?? "")) || !negated[other]) continue;
    return { kind, from: cards[side]?.card_instance_id, to: cards[other]?.card_instance_id };
  }
  return null;
}

// ---------------------------------------------------------------------------- 타오

/** 타오(캐릭터 id 8). 이름은 화면 언어에 따라 바뀔 수 있어 id를 먼저 본다 */
function isTao(player: { character?: { id?: unknown; name?: unknown } } | undefined): boolean {
  const character = player?.character;
  return Number(character?.id) === 8 || String(character?.name ?? "").trim() === "타오";
}

/** 패왕포효권 -동-(빔), -발-(젤리 두 손 방어) */
export const TAO_BEAM_CODE = "UNC-AT-007";
export const TAO_FOOT_CODE = "UNC-AT-010";
/** -동- ① 방어되면 이 기술을 브레이크하고 500 데미지(이 효과 다음에 브레이크 이동이 온다) */
export const TAO_BEAM_ABILITY = "unc-at-007-n1";

export interface TaoFx {
  kind: "beam" | "paw" | "foot";
  /** 타오 쪽 */
  side: Side;
  /** 타오 카드 */
  own?: string;
  /** 상대 카드 */
  other?: string;
}

/**
 * 판정에 걸린 타오 연출. 패왕포효권 -동-이 히트·카운터면 빔, 그 밖의 손 판정 기술이 히트·카운터면 발바닥 젤리,
 * 패왕포효권 -발-로 방어하면 젤리 두 손. 양쪽 다 타오면 둘 다.
 */
export function taoJudged(envelope: PlayEnvelope, payload: Record<string, unknown>): TaoFx[] {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  const found: TaoFx[] = [];
  for (const side of ["p1", "p2"] as const) {
    const other = side === "p1" ? "p2" : "p1";
    const player = envelope.state.players[side];
    if (!isTao(player)) continue;
    const own = cards[side]?.card_instance_id;
    const code = String(cards[side]?.card_code ?? "").toUpperCase();
    const outcome = String(result[side] ?? "");
    const base = { side, own, other: cards[other]?.card_instance_id };
    if (code === TAO_FOOT_CODE && outcome === "guard") {
      found.push({ kind: "foot", ...base });
      continue;
    }
    if (!LANDED.has(outcome)) continue;
    if (code === TAO_BEAM_CODE) {
      found.push({ kind: "beam", ...base });
      continue;
    }
    const card = player.zones.battle?.find((item) => !item.hidden && item.instance_id === own) as VisibleCard | undefined;
    if (String(card?.body ?? "").includes("손")) found.push({ kind: "paw", ...base });
  }
  return found;
}

/** 콤보로 쓴 패왕포효권 -동-이면 빔을 쏠 두 카드 */
export function taoComboBeam(envelope: PlayEnvelope, side: Side, cardId: unknown): TaoFx | null {
  const player = envelope.state.players[side];
  if (!isTao(player)) return null;
  const own = String(cardId ?? "");
  const card = player.zones.battle?.find((item) => !item.hidden && item.instance_id === own) as VisibleCard | undefined;
  if (String(card?.code ?? "").toUpperCase() !== TAO_BEAM_CODE) return null;
  const other = side === "p1" ? "p2" : "p1";
  const target = envelope.state.players[other]?.zones.battle?.find((item) => !item.hidden) as VisibleCard | undefined;
  return { kind: "beam", side, own, other: target?.instance_id };
}

// ---------------------------------------------------------------------------- 울프

/** 펜리르 스틱스: 카운터·캐치 히트로 콤보를 열면 X자 발톱 */
export const WOLF_FENRIR_CODE = "ST5-004";
/** 제트 라이징: 히트·카운터(콤보로 써서 들어간 것 포함) 때 아래에서 긁어 올림 */
export const WOLF_JET_CODE = "AWL-AT-038";
/** 처형의 밤 ①: 그 턴 동안 배경이 붉은 밤. 이 효과로 이기면(win_game 사유) 마무리 연출 */
export const WOLF_EXECUTION_ABILITY = "dfr-at-019-n1";
export const WOLF_EXECUTION_REASON = "card_effect:dfr-at-019";

export interface WolfClaw {
  pattern: "x" | "up";
  side: Side;
  /** 긁을 상대 카드 */
  other?: string;
}

function codeOf(envelope: PlayEnvelope, side: Side, id: unknown): string {
  const card = envelope.state.players[side]?.zones.battle?.find((item) => !item.hidden && item.instance_id === String(id ?? "")) as VisibleCard | undefined;
  return String(card?.code ?? "").toUpperCase();
}

function rivalCard(envelope: PlayEnvelope, side: Side): string | undefined {
  const other = side === "p1" ? "p2" : "p1";
  return envelope.state.players[other]?.zones.battle?.find((item) => !item.hidden)?.instance_id;
}

/** 배틀 판정: 제트 라이징이 들어갔으면 긁어 올리기 */
export function wolfJudged(payload: Record<string, unknown>): WolfClaw[] {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  const found: WolfClaw[] = [];
  for (const side of ["p1", "p2"] as const) {
    if (String(cards[side]?.card_code ?? "").toUpperCase() !== WOLF_JET_CODE) continue;
    if (!LANDED.has(String(result[side] ?? ""))) continue;
    found.push({ pattern: "up", side, other: cards[side === "p1" ? "p2" : "p1"]?.card_instance_id });
  }
  return found;
}

/** 콤보 시작: 콤보를 연 카드가 펜리르 스틱스면 X자 */
export function wolfComboStart(envelope: PlayEnvelope, side: Side, sourceId: unknown): WolfClaw | null {
  return codeOf(envelope, side, sourceId) === WOLF_FENRIR_CODE ? { pattern: "x", side, other: rivalCard(envelope, side) } : null;
}

/** 콤보로 쓴 카드: 제트 라이징이면 긁어 올리기 */
export function wolfComboCard(envelope: PlayEnvelope, side: Side, cardId: unknown): WolfClaw | null {
  return codeOf(envelope, side, cardId) === WOLF_JET_CODE ? { pattern: "up", side, other: rivalCard(envelope, side) } : null;
}

export const WOLF_FINALE_MS = 2400;

/** 처형의 밤으로 특수 승리: 상대 필드를 붉은 X자로 벤 뒤(부르는 쪽) 이 컷인을 delay 뒤에 띄운다. 길이(ms, ×1) */
export function wolfFinaleCutIn(envelope: PlayEnvelope, side: Side, me: Side, delay: number, dur: (ms: number) => number): number {
  later(dur(delay), () =>
    showCutIn(
      {
        side,
        kind: "execution",
        mine: side === me,
        title: t("처형의 밤"),
        sub: t("특수 승리"),
        color: colorOf(envelope, side),
        image: "wolf_night_red",
      },
      dur(WOLF_FINALE_MS),
    ),
  );
  return WOLF_FINALE_MS;
}

/** 엔드리스 발라레 ②(콤보 타임 종료 → 레디 다시): 이 효과 뒤의 레디 재시작에 천 띠 연출을 건다 */
export const BALLARE_ABILITY = "dfr-at-020-n2";
/** 천 띠 연출을 쓸지. 연출이 아쉬워 꺼 두었다(2026-12-11). 더 나은 연출을 정하면 켜거나 바꾼다 */
export const BALLARE_RIBBON_ENABLED = false;
