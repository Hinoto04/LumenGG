import type { BoardCard, GameEvent, PlayEnvelope, Side, VisibleCard } from "../protocol";
import { BEAM_HIT_MS, BEAM_MS, bodyId, cardRectAnywhere, MISSILE_MS, playBeam, playMissile, POPUP_ID, sideZoneRect } from "./boardFx";
import { useCatalog } from "../catalog";
import { packAttachFx, packBaseFx, packCardFx, packCounterFx, packMoveRules, packTheme } from "../fx/loader";
import { condContext, condMet, type FxCondContext } from "../fx/conditions";
import { leadOf, runSteps, runStepsNow, type FxPlace } from "../fx/recipe";
import { breakage, isTrail, journey, vanish } from "../fx/moveSteps";
import { isInternalState } from "../passives";
import { counterSpots } from "./counterSpots";
import { TAO_BEAM_ABILITY } from "./cardFx";
import { later } from "./fx";
import type { CardFx, FxAnchor, FxStep, MoveMatch, MoveRule, MoveTag } from "../fx/types";

/**
 * 캐릭터 카드 연출: 재생기(playback.ts)가 이벤트마다 부르면, 그 카드·캐릭터의 연출 묶음(fx/packs, docs/PLAY_FX_PACKS.md)을 찾아 그린다.
 * 묶음은 그 판에 나온 캐릭터 것만 받아 두므로, 아직 못 받았으면 연출 없이 지나간다.
 *
 * 전용 연출이 없는 카드는 그 캐릭터의 공통 연출(묶음의 base)을 쓴다. 공용 카드도 쓰는 캐릭터의 테마 색을 입는다.
 *
 * 아직 코드로 남은 것
 * - 핀프 효과 데미지 미사일: 루멘 존 파츠(R ARM 우선)에서 쏜다. 발사 자리 고르기가 데이터로 적기 어렵다
 * - 비올라·타오·울프 마무리·컷인은 cardFx.ts, 켜져 있는 동안의 상태 연출은 components/StateAuras.tsx(묶음의 states를 읽는다)
 */

export interface FxContext {
  envelope: PlayEnvelope;
  me: Side;
  speed: number;
  dur: (ms: number) => number;
  /** 아직 재생하지 않은 뒤 이벤트(판정 뒤 데미지를 미리 보고 마무리인지 안다) */
  upcoming?: readonly GameEvent[];
}

/** 판정 뒤따르는 데미지: 다음 판정·페이즈 전까지 그 쪽이 잃는 체력 합과 마지막 체력 */
function damageAhead(ctx: FxContext, victim: Side): { damage: number; lethal: boolean } {
  let damage = 0;
  let lethal = false;
  for (const event of ctx.upcoming ?? []) {
    if (event.type === "battle_judged" || event.type === "battle_revealed" || event.type === "phase_started") break;
    if (event.type !== "hp_changed" || event.actor !== victim) continue;
    const amount = Number(event.payload?.amount ?? 0);
    if (amount < 0) damage -= amount;
    if (Number(event.payload?.after ?? 1) <= 0) lethal = true;
  }
  return { damage, lethal };
}

const LANDED = new Set(["hit", "counter"]);
const FINF_PART = /(^|\s)(R ARM|L ARM|ARM|LEG|OPTION)\s*:/i;

/** 같은 원인 카드가 연달아 주는 데미지 순번(폭우참·스핀 드릴 연타를 조금씩 비껴 쏜다) */
let streak = { id: "", count: 0 };
/** 같은 이동 연출이 연달아 나온 순번(거미 수십 마리 줄이기) */
let moveStreak: { rule: MoveRule | null; count: number } = { rule: null, count: 0 };
/** 세트 색 순환 순번 */
let attachIndex = 0;

const other = (side: Side): Side => (side === "p1" ? "p2" : "p1");
const fieldOf = (ctx: FxContext, side: Side) => (side === ctx.me ? "me" : "opp") as "me" | "opp";

function codeOf(card: BoardCard | undefined): string {
  return card && !card.hidden ? String(card.code ?? "").toUpperCase() : "";
}

function findCard(envelope: PlayEnvelope, instanceId: unknown): { side: Side; card: VisibleCard } | null {
  if (!instanceId) return null;
  for (const side of ["p1", "p2"] as const) {
    for (const cards of Object.values(envelope.state.players[side]?.zones ?? {})) {
      const card = (cards as BoardCard[]).find((item) => !item.hidden && item.instance_id === instanceId);
      if (card) return { side, card: card as VisibleCard };
    }
  }
  return null;
}

function battleCardOf(envelope: PlayEnvelope, side: Side): string | undefined {
  return envelope.state.players[side]?.zones.battle?.find((item) => !item.hidden)?.instance_id;
}

const themeOf = (ctx: FxContext, side: Side) => packTheme(ctx.envelope.state.players[side]?.character);
const baseOf = (ctx: FxContext, side: Side) => packBaseFx(ctx.envelope.state.players[side]?.character);

/** 카드의 인쇄값(공개 직후의 사본에는 없을 수 있어 카탈로그로 채운다) */
function printed(card: VisibleCard | undefined, field: string): unknown {
  const own = (card as Record<string, unknown> | undefined)?.[field];
  if (own != null && own !== "") return own;
  return card?.card_id != null ? useCatalog.getState().cards[String(card.card_id)]?.[field] : undefined;
}

/** 데미지마다 내는 전용 연출이 첫 타격부터 있다(공통 타격 연출을 겹치지 않는다) */
const ownHit = (fx: CardFx | undefined) => !!fx?.hit && !fx.hit.skipFirst;

/** 전용 연출이 없는 공격이 들어갔을 때의 공통 연출 */
function baseAttack(ctx: FxContext, side: Side, card: VisibleCard | undefined): FxStep[] {
  const base = baseOf(ctx, side);
  if (!base) return [];
  const body = String(printed(card, "body") ?? "");
  const main = (body.includes("손") ? base.hand : body.includes("발") ? base.foot : undefined) ?? base.attack ?? [];
  return Number(printed(card, "damage") ?? 0) >= 700 ? [...main, ...(base.heavy ?? [])] : main;
}

const DEFLECTED = new Set(["guarded", "opponent_dodge", "clash"]);

/** 전용 연출이 없는 카드(또는 들어갔을 때만 있는 카드)의 판정 결과별 공통 연출 */
function baseJudged(ctx: FxContext, side: Side, card: VisibleCard | undefined, result: string): FxStep[] {
  const base = baseOf(ctx, side);
  if (!base) return [];
  if (LANDED.has(result)) return ownHit(packCardFx(codeOf(card))) ? [] : baseAttack(ctx, side, card);
  if (result === "guard") return base.guard ?? [];
  if (result === "dodge") return base.dodge ?? [];
  const attack = String(printed(card, "type") ?? "").includes("공격");
  if (result === "clash" && !attack) return base.guard ?? [];
  return attack && DEFLECTED.has(result) ? (base.deflected ?? []) : [];
}

/** 지금 조건에 맞는 단계(확률은 여기서 한 번만 굴린다) */
const passing = (steps: FxStep[], cond: FxCondContext): FxStep[] => steps.filter((step) => condMet(step.if, cond)).map((step) => (step.if ? { ...step, if: undefined } : step));

/** 공격 얼티밋 판별(0 데미지 제자리 장전인 N.A.B.I는 제외) */
export function isUltimateAttack(card: VisibleCard | undefined): boolean {
  if (!card) return false;
  const meta = card.card_id == null ? undefined : useCatalog.getState().cards[String(card.card_id)];
  if (!meta?.ultimate) return false;
  if ((card.type || meta.type) !== "공격") return false;
  return codeOf(card).toUpperCase() !== "DFR-AT-033";
}

/** 배틀 판정: 부딪히는 순간(impact, ms ×1)에 낼 연출을 예약한다. 돌진 대신 이 연출로 맞히면 true */
export function charJudged(ctx: FxContext, payload: Record<string, unknown>, impact: number, onlySide?: Side): boolean {
  let staged = false;
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    if (onlySide && side !== onlySide) continue;
    const outcome = String(result[side] ?? "");
    const special = packCardFx(String(cards[side]?.card_code ?? ""))?.judged;
    const judged = special && (special.when !== "landed" || LANDED.has(outcome)) ? special : undefined;
    const source = cards[side]?.card_instance_id;
    const selfCard = findCard(ctx.envelope, source)?.card;
    const rivalCard = cards[other(side)]?.card_instance_id;
    // 상대에게 들어간 판정(히트·카운터)의 연출은 상대 배틀 카드가 아니라 상대 몸(손패 쪽, 명치)을 친다.
    // 방어·회피 같은 다른 판정은 상대 카드를 겨눈다.
    const target = LANDED.has(String(result[side] ?? "")) ? bodyId(other(side)) : rivalCard;
    const cond = condContext(ctx.envelope, side, ctx.me, { selfId: source, rivalId: rivalCard, result: outcome, ...damageAhead(ctx, other(side)) });
    // 조건에 맞는 전용 단계가 하나도 없으면(예: 회피했을 때만 있는 카드가 맞혔다) 공통 연출이 채운다
    let steps = judged ? passing(judged.steps, cond) : [];
    if (!steps.length && !judged?.replaceClash) steps = baseJudged(ctx, side, selfCard, outcome);
    if (judged?.replaceClash) staged = true;
    if (!steps.length) continue;
    runSteps(steps, { field: fieldOf(ctx, side), source, target, cond, theme: themeOf(ctx, side) }, impact, ctx.speed, ctx.dur);
  }
  return staged;
}

/** 판정 연출이 카드 돌진을 대신하는지(replaceClash). 그리지 않고 보기만 한다 */
export function judgedReplacesClash(payload: Record<string, unknown>): boolean {
  return (["p1", "p2"] as const).some((side) => judgedReplacesClashOf(payload, side));
}

/** 돌진을 대신하는 판정 연출이 쏘아져 닿기까지(ms ×1) */
export function judgedLead(payload: Record<string, unknown>, side: Side): number {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string }>>;
  return Math.max(260, leadTime(packCardFx(String(cards[side]?.card_code ?? ""))?.judged?.steps ?? []));
}

/** 그 쪽 카드의 판정 연출이 그 카드의 돌진(맞히는 장면)을 대신하는지 */
export function judgedReplacesClashOf(payload: Record<string, unknown>, side: Side): boolean {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  const judged = packCardFx(String(cards[side]?.card_code ?? ""))?.judged;
  if (!judged?.replaceClash) return false;
  return judged.when !== "landed" || LANDED.has(String(result[side] ?? ""));
}

/**
 * 콤보·캐치로 쓴 카드가 데미지를 넣는 타격: 그 카드가 부딪히는 순간(impact, ms ×1)에 판정 때와 같은 연출을 낸다.
 * 콤보 전용 연출(combo)이 있는 카드는 콤보에서 그것을 낸다.
 */
export function charStrike(ctx: FxContext, victim: Side, payload: Record<string, unknown>, impact: number) {
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  if (!found) return;
  const fx = packCardFx(codeOf(found.card));
  const by = other(victim);
  const source = found.card.instance_id;
  const cond = condContext(ctx.envelope, by, ctx.me, {
    selfId: source,
    rivalId: battleCardOf(ctx.envelope, victim),
    result: "hit",
    damage: -Number(payload.amount ?? 0),
    lethal: Number(payload.after ?? 1) <= 0,
  });
  const main = payload.source === "combo" && fx?.combo ? fx.combo.steps : fx?.judged?.steps;
  let steps = main ? passing(main, cond) : [];
  if (!steps.length && !ownHit(fx)) steps = baseAttack(ctx, by, found.card);
  if (!steps.length) return;
  runSteps(steps, { field: fieldOf(ctx, by), source, target: bodyId(victim), cond, theme: themeOf(ctx, by) }, impact, ctx.speed, ctx.dur);
}

/** 효과 id에서 카드 코드를 뺀 나머지: "crs-at-046-n1" → "n1" */
const effectKey = (id: string, code: string) => (id.toLowerCase().startsWith(`${code.toLowerCase()}-`) ? id.slice(code.length + 1) : id);

/** 카드의 효과가 자기 쪽에 준 결과(회복·FP·자신이 받은 데미지)의 연출. 다음 이벤트가 기다릴 시간(ms ×1) */
function ownResult(ctx: FxContext, side: Side, payload: Record<string, unknown>, hook: "healed" | "fpGained" | "backlash"): number {
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  const steps = found?.side === side ? packCardFx(codeOf(found.card))?.[hook]?.steps : undefined;
  if (!found || !steps?.length) return 0;
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: found.card.instance_id, rivalId: battleCardOf(ctx.envelope, other(side)), damage: Math.abs(Number(payload.amount ?? 0)) });
  return runStepsNow(steps, { field: fieldOf(ctx, side), source: found.card.instance_id, target: bodyId(side), cond, theme: themeOf(ctx, side) }, ctx.speed, ctx.dur);
}

/** 카드 맞히기 결과: 맞힘·틀림 연출 */
export function charGuessed(ctx: FxContext, side: Side, payload: Record<string, unknown>, right: boolean) {
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  const steps = packCardFx(codeOf(found?.card))?.guessed?.[right ? "right" : "wrong"];
  if (!found || !steps?.length) return;
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: found.card.instance_id });
  runSteps(steps, { field: fieldOf(ctx, side), source: found.card.instance_id, target: bodyId(other(side)), cond, theme: themeOf(ctx, side) }, 120, ctx.speed, ctx.dur);
}

/** 이 효과의 전용 연출(발동할 때 + 카드가 옮겨질 때) */
function abilitySteps(code: string, abilityId: unknown): FxStep[] | undefined {
  const fx = packCardFx(code);
  const own = fx?.ability;
  const id = String(abilityId ?? "");
  const tail = id.split("-").pop() ?? "";
  return fx?.effects?.[effectKey(id, code)] ?? (own && (!own.only || own.only.includes(tail)) ? own.steps : undefined);
}

/** 효과가 발동해 카드가 크게 떠 있을 때(delay ms 뒤, 카드가 다 뜬 무렵): 카드의 ability 연출, 없으면 캐릭터 공통. 카드 이동은 charEffectMoved가 그린다 */
export function charAbility(ctx: FxContext, side: Side, card: VisibleCard, abilityId: unknown, delay = 160) {
  const own = abilitySteps(codeOf(card), abilityId)?.filter((step) => !step.move && !step.spent && !step.dealt);
  const steps = own?.length ? own : baseOf(ctx, side)?.ability;
  if (!steps?.length) return;
  const rivalCard = battleCardOf(ctx.envelope, other(side));
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: card.instance_id, rivalId: rivalCard });
  runSteps(steps, { field: fieldOf(ctx, side), source: POPUP_ID, target: rivalCard, cond, theme: themeOf(ctx, side) }, delay, ctx.speed, ctx.dur);
}

/** 데미지 연출이 닿는 때(ms ×1, 지금부터)와 다음 이벤트가 기다릴 시간. 숫자와 체력은 impact에 맞춘다 */
export interface HitTiming {
  impact: number;
  wait: number;
}

/** 단계들이 0에 맞춰 닿으려면 얼마나 먼저 쏴야 하는지 */
const leadTime = (steps: FxStep[]) => Math.max(0, ...steps.map((step) => leadOf(step) - (step.t ?? 0)));

/**
 * 체력 변화: 원인 카드의 hit 연출(폭우참 깃털, 스핀 드릴 등), 효과 데미지면 그 효과의 dealt 연출.
 * lead: 이보다 먼저 닿지 않게 한다(카드 타격이 부딪히는 때, 마무리 전에 숨을 고르는 시간)
 * more: 같은 쪽 데미지가 이어진다. 연타면 한 대에 그림 하나만 쏜다
 */
export function charHpChanged(ctx: FxContext, side: Side, payload: Record<string, unknown>, lead = 0, more = false): HitTiming {
  if (Number(payload.amount ?? 0) >= 0) return { impact: 0, wait: ownResult(ctx, side, payload, "healed") };
  const sourceId = payload.source_card_instance_id ? String(payload.source_card_instance_id) : "";
  const effect = payload.source === "effect";
  const by = effect ? effectBehind(sourceId, side) : undefined;
  if (!sourceId && !by) return { impact: lead, wait: 0 };
  const found = findCard(ctx.envelope, sourceId);
  streak = streak.id === sourceId ? { id: sourceId, count: streak.count + 1 } : { id: sourceId, count: 0 };
  moveStreak = { rule: null, count: 0 };
  const owner = by?.side ?? found?.side ?? other(side);
  const own = owner === side;
  // 데미지 연출은 맞은 플레이어의 몸(손패 쪽, 명치)에 꽂힌다
  const target = bodyId(side);
  const place: FxPlace = {
    field: fieldOf(ctx, owner),
    source: sourceId || undefined,
    target,
    index: streak.count,
    cond: condContext(ctx.envelope, owner, ctx.me, {
      selfId: sourceId || undefined,
      rivalId: battleCardOf(ctx.envelope, other(owner)),
      index: streak.count,
      damage: -Number(payload.amount ?? 0),
      lethal: Number(payload.after ?? 1) <= 0,
    }),
    theme: themeOf(ctx, owner),
  };
  /** 단계들이 같은 순간에 닿게 쏜다. 뒤이어 터지는 그림(after)은 그 순간에 낸다 */
  const land = (steps: FxStep[], after: FxStep[] = []): HitTiming => {
    const impact = Math.max(lead, leadTime(steps));
    runSteps(steps, place, impact, ctx.speed, ctx.dur);
    runSteps(after, place, impact, ctx.speed, ctx.dur);
    return { impact, wait: impact + Math.max(200, ...steps.map((step) => step.hold ?? 0)) };
  };
  const hit = packCardFx(codeOf(found?.card))?.hit;
  if (hit && !own && !(hit.skipFirst && streak.count === 0)) return land(hit.steps);
  if (!effect) return { impact: lead, wait: 0 };

  const dealt = by?.steps.filter((step) => step.dealt === (own ? "self" : "rival")) ?? [];
  const steps = more || streak.count > 0 ? dealt.map((step) => (step.do === "art" && step.to ? { ...step, n: 1 } : step)) : dealt;
  // 효과로 자신이 데미지를 받거나 체력을 지불한다(N.A.B.I가 빗나감 등)
  if (own) return land(steps.length ? steps : (packCardFx(codeOf(found?.card))?.backlash?.steps ?? SELF_HURT));
  // 패왕포효권 -동- ①: 카드가 부서진 자리에서 빔이 뻗어 닿는 순간 500이 들어간다
  if (by?.ability === TAO_BEAM_ABILITY) {
    const delay = Math.max(0, lead - BEAM_HIT_MS);
    later(ctx.dur(delay), () => playBeam(sourceId, target, fieldOf(ctx, side), ctx.speed));
    return { impact: delay + BEAM_HIT_MS, wait: delay + BEAM_MS };
  }
  const burst = baseOf(ctx, owner)?.extra ?? [];
  if (!steps.length) {
    // 핀프의 효과 데미지(리니어 버스터, 아머 피어서 등): 파츠에서 미사일을 쏴 꽂는다
    if (isFinf(ctx.envelope, owner)) {
      const delay = Math.max(0, lead - MISSILE_MS);
      later(ctx.dur(delay), () => playMissile(launcherRect(ctx, owner, sourceId), target, fieldOf(ctx, side), ctx.speed, place.index));
      return { impact: delay + MISSILE_MS, wait: delay + MISSILE_MS + 200 };
    }
    return land(EFFECT_SHOT, burst);
  }
  // 맞은 자리에 터지는 그림이 이미 있으면 공통 연출을 겹치지 않는다
  return land(steps, steps.some((step) => step.do === "art" && !step.to) ? [] : burst);
}

/** 전용 그림이 없는 효과 데미지: 원인 카드에서 캐릭터 색의 빛이 날아간다 */
const EFFECT_SHOT: FxStep[] = [{ do: "art", name: "star", at: "self", to: "target", size: 0.8, n: 1, ms: 300, ease: "in", spin: 180 }];
/** 전용 그림이 없는, 자신이 받는 효과 데미지 */
const SELF_HURT: FxStep[] = [
  { do: "art", name: "burst", at: "target", size: 1.5, grow: [0.4, 1], ms: 340 },
  { do: "art", name: "volt", at: "target", size: 1.7, grow: [0.5, 1.1], ms: 320, alpha: 0.7 },
];

/** 이 데미지를 낸 효과. 그 카드의 효과 중 이쪽에 데미지를 주는 연출이 있는 것을 먼저, 없으면 마지막에 발동한 것 */
function effectBehind(sourceId: string, victim: Side): Activation | undefined {
  const mine = activations.filter((item) => item.sourceId === sourceId).reverse();
  return mine.find((item) => item.steps.some((step) => step.dealt === (item.side === victim ? "self" : "rival"))) ?? mine[0];
}

/** 핀프(캐릭터 이름, 또는 루멘 존에 파츠를 둔 플레이어) */
function isFinf(envelope: PlayEnvelope, side: Side): boolean {
  const player = envelope.state.players[side];
  const name = String(player?.character?.name ?? "").trim().toLowerCase();
  if (name === "핀프" || name === "finf" || name === "フィンフ") return true;
  return (player?.zones.lumen ?? []).some((card) => !card.hidden && FINF_PART.test(String((card as VisibleCard).name ?? "")));
}

/** 미사일 발사 자리: 루멘 존의 R ARM(리볼버 런처) → 다른 ARM → 원인 카드 → 핀프 루멘 존 */
function launcherRect(ctx: FxContext, side: Side, sourceId: string): DOMRect | null {
  const parts = (ctx.envelope.state.players[side]?.zones.lumen ?? []).filter(
    (card): card is VisibleCard => !card.hidden && FINF_PART.test(String((card as VisibleCard).name ?? "")),
  );
  const order = [/R ARM/i, /ARM/i, /./];
  for (const pattern of order) {
    for (const card of parts) {
      if (!pattern.test(String(card.name ?? ""))) continue;
      const rect = cardRectAnywhere(card.instance_id);
      if (rect) return rect;
    }
  }
  return cardRectAnywhere(sourceId) ?? sideZoneRect(side, "lumen", fieldOf(ctx, side));
}

/** FP 변화: 원인 카드의 fpLoss 연출(냉기 방출 얼음 등) */
export function charFpChanged(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  if (Number(payload.amount ?? 0) >= 0) return Number(payload.amount ?? 0) > 0 && payload.source !== "judgment" ? ownResult(ctx, side, payload, "fpGained") : 0;
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  const fpLoss = packCardFx(codeOf(found?.card))?.fpLoss;
  if (!fpLoss) return 0;
  const by = found?.side ?? other(side);
  const target = battleCardOf(ctx.envelope, side);
  const cond = condContext(ctx.envelope, by, ctx.me, { selfId: found?.card.instance_id, rivalId: target, damage: -Number(payload.amount ?? 0) });
  return runStepsNow(fpLoss.steps, { field: fieldOf(ctx, by), source: found?.card.instance_id, target, cond, theme: themeOf(ctx, by) }, ctx.speed, ctx.dur);
}

interface Move {
  from: Side;
  to: Side;
  fromZone: string;
  toZone: string;
  card: BoardCard;
  counterKey: string;
  owner?: Side;
}

function matches(match: MoveMatch, move: Move): boolean {
  if (match.from && match.from !== move.fromZone) return false;
  if (match.to && match.to !== move.toZone) return false;
  if (match.notTo && match.notTo === move.toZone) return false;
  if (match.crossSide && move.from === move.to) return false;
  return true;
}

/**
 * 카드 이동(재생기가 카드를 옮긴 뒤): 카드의 moved 연출, 아니면 묶음의 이름·카운터 이동 연출(파츠, 거미).
 * landing: 날아가는 카드가 도착하는 때(ms ×1).
 */
export function charCardMoved(ctx: FxContext, move: Move, landing: number): boolean {
  const { from, to, fromZone, toZone, card, counterKey } = move;
  const place: FxPlace = {
    field: fieldOf(ctx, to),
    source: String(card.instance_id ?? ""),
    fromZone: { owner: from, zone: fromZone, field: fieldOf(ctx, from) },
    toZone: { owner: to, zone: toZone, field: fieldOf(ctx, to) },
    cond: condContext(ctx.envelope, to, ctx.me, { selfId: String(card.instance_id ?? "") }),
    theme: themeOf(ctx, from),
  };
  const play = (steps: FxStep[], afterLanding?: boolean) => runSteps(steps, place, afterLanding ? landing : 0, ctx.speed, ctx.dur);
  const moved = packCardFx(codeOf(card))?.moved;
  if (moved && matches(moved, move)) {
    play(moved.steps, moved.afterLanding);
    return true;
  }
  const name = card.hidden ? "" : String((card as VisibleCard).name ?? "");
  const rule = packMoveRules().find(
    (item) =>
      (item.counterKey || item.namePattern) &&
      matches(item, move) &&
      (!item.counterKey || item.counterKey === counterKey) &&
      (!item.namePattern || new RegExp(item.namePattern, "i").test(name)),
  );
  if (!rule) {
    // 특수 기술이 루멘 존에 놓였다: 캐릭터 공통 연출. 게임 시작 때 여러 장이 한꺼번에 놓이는 것은 뺀다
    const special = !card.hidden && !counterKey && toZone === "lumen" && fromZone !== "lumen" && String(printed(card as VisibleCard, "type") ?? "").includes("특수");
    const steps = special && Number(ctx.envelope.state.turn ?? 0) > 0 ? baseOf(ctx, to)?.place : undefined;
    if (steps?.length) play(steps, true);
    return !!steps?.length;
  }
  const index = moveStreak.rule === rule ? moveStreak.count + 1 : 0;
  moveStreak = { rule, count: index };
  if (rule.throttle && index >= rule.throttle.after && index % rule.throttle.every) return true;
  play(rule.steps, rule.afterLanding);
  return true;
}

// ---------------------------------------------------------------------------
// 효과로 카드가 옮겨질 때. 서버는 발동(effect_resolved)을 먼저 알리고, 비용·고르기를 거친 뒤에 옮긴다(card_moved).
// 그래서 발동한 효과를 기억해 두었다가 옮겨지는 순간에 그 효과의 이동 연출을 낸다.

interface Activation {
  side: Side;
  ability: string;
  sourceId: string;
  steps: FxStep[];
  turn: number;
  /** 아직 이 효과를 처리하는 중일 수 있다(다음 판정·페이즈 전). 지나면 길이 맞는 이동만 잇는다 */
  fresh: boolean;
  /** 카드를 옮긴 적이 있다 */
  moved: boolean;
  /** 옮긴 토큰 수(많으면 줄여 그린다) */
  tokens: number;
}
let activations: Activation[] = [];

/** 효과로 옮겨진 것만 잇는다(겟·레디·배틀 정리는 뺀다) */
const EFFECT_REASONS = new Set(["effect", "discard", "break", "card_effect", "battle_card_invalidated"]);
/** 콤보·캐치로 내거나 사용 비용으로 옮긴 카드. 효과에 그 길의 연출이 적혀 있을 때만 잇는다("리스트에서 쓸 수 있다") */
const USE_REASONS = new Set(["combo_presented", "borrowed_combo", "catch", "play_cost"]);

export function clearActivations() {
  activations = [];
}

/** 새 판정·페이즈: 앞 효과의 처리는 끝났다 */
export function settleActivations() {
  for (const item of activations) item.fresh = false;
}

/** 효과가 발동했다: 카드를 옮길 때 낼 연출을 기억해 둔다 */
export function armEffectMoves(ctx: FxContext, side: Side, payload: Record<string, unknown>) {
  const turn = Number(ctx.envelope.state.turn ?? 0);
  activations = activations.filter((item) => item.turn === turn);
  for (const item of activations) if (item.moved) item.fresh = false;
  const sourceId = String(payload.card_instance_id ?? "");
  const code = String(payload.card_code ?? "").toUpperCase() || codeOf(findCard(ctx.envelope, sourceId)?.card);
  const steps = (abilitySteps(code, payload.ability_id) ?? []).filter((step) => step.move || step.spent || step.dealt);
  activations.push({ side, ability: String(payload.ability_id ?? ""), sourceId, steps, turn, fresh: true, moved: false, tokens: 0 });
}

function anchorFits(anchor: FxAnchor | undefined, side: Side, zone: string, by: Side, isSource: boolean): boolean {
  if (!anchor) return true;
  if (anchor === "self") return isSource;
  if (anchor.startsWith("rival")) return side === other(by) && anchor.slice(5).toLowerCase() === zone;
  return side === by && anchor === zone;
}
const tagFits = (tag: MoveTag, move: Move, by: Side, isSource: boolean) =>
  anchorFits(tag.from, move.from, move.fromZone, by, isSource) && anchorFits(tag.to, move.to, move.toZone, by, isSource);

/**
 * 효과로 카드가 옮겨졌다(재생기가 카드를 옮긴 직후): 그 효과의 이동 연출, 없으면 캐릭터 색의 자취.
 * fromRect: 카드가 떠나기 직전의 자리. staged: 카드·캐릭터의 다른 이동 연출(charCardMoved)이 이미 나왔다
 */
export function charEffectMoved(ctx: FxContext, move: Move, reason: string, fromRect: DOMRect | null, staged: boolean) {
  const use = USE_REASONS.has(reason);
  if (!use && !EFFECT_REASONS.has(reason)) return;
  const id = move.card.hidden ? "" : String(move.card.instance_id ?? "");
  // 처리가 끝난 효과라도 아직 옮긴 카드가 없으면 남는다("사용 후 …을 사이드 덱으로 보낸다"처럼 예약된 이동)
  // 손패 제한으로 버리는 것도 같은 reason(discard)이라, 처리가 끝난 효과에는 버리기를 잇지 않는다
  const live = activations.filter((item) => item.fresh || (!item.moved && reason !== "discard") || (!!id && item.sourceId === id)).reverse();
  const play = (by: Activation, steps: FxStep[]) => {
    by.moved = true;
    const cond = condContext(ctx.envelope, by.side, ctx.me, { selfId: by.sourceId || undefined, rivalId: battleCardOf(ctx.envelope, other(by.side)) });
    const place: FxPlace = {
      field: fieldOf(ctx, by.side),
      source: id || undefined,
      movedId: id || undefined,
      fromRect,
      fromZone: { owner: move.from, zone: move.fromZone, field: fieldOf(ctx, move.from) },
      toZone: { owner: move.to, zone: move.toZone, field: fieldOf(ctx, move.to) },
      cond,
      theme: themeOf(ctx, by.side),
    };
    // 거미·단검처럼 여럿이 잇달아 옮겨지는 토큰은 하나에 자취 하나, 여덟 뒤로는 셋 중 하나만 그린다
    if (move.counterKey) {
      by.tokens += 1;
      if (by.tokens > 8 && by.tokens % 3) return;
      steps = steps.map((step) => (isTrail(step) ? { ...step, n: 1, size: 0.9, scatter: [0, 0] } : step));
    }
    runSteps(steps, place, 0, ctx.speed, ctx.dur);
  };
  for (const item of live) {
    const steps = item.steps.filter((step) => step.move && tagFits(step.move, move, item.side, !!id && item.sourceId === id));
    if (!steps.length) continue;
    play(item, steps);
    return;
  }
  const latest = live.find((item) => item.fresh);
  if (staged || use || reason === "discard" || !latest || move.counterKey) return;
  play(latest, move.toZone === "break" ? breakage({}) : journey({}));
}

/**
 * 카운터·토큰이 줄어든다(재생기가 개수를 바꾸기 직전): 배경이나 개수 표시에서 사라지는 하나하나의 자리에 연출을 낸다.
 * 다음 이벤트가 기다릴 시간(ms ×1)을 돌려준다.
 */
export function charCounterSpent(ctx: FxContext, side: Side, key: string, before: number, after: number): number {
  if (after >= before || isInternalState(key)) return 0;
  const field = fieldOf(ctx, side);
  const spots = counterSpots(field, side, key, before, after);
  if (!spots.length) return 0;
  const gone = packCounterFx(key) ?? vanish();
  // 없앤 효과가 카운터를 끌어다 쓰면(불씨가 카드로 모인다) 그 그림도 같은 자리에서 떠난다
  const by = [...activations].reverse().find((item) => item.side === side && item.steps.some((step) => step.spent === key));
  const own = by?.steps.filter((step) => step.spent === key) ?? [];
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: by?.sourceId || undefined, rivalId: battleCardOf(ctx.envelope, other(side)) });
  for (const { rect, delay, mark } of spots) {
    runSteps(mark ? gone : [...gone, ...own], { field, source: by?.sourceId || undefined, fromRect: rect, cond, theme: themeOf(ctx, side) }, delay, ctx.speed, ctx.dur);
  }
  return Math.max(...spots.map((spot) => spot.delay)) + 340;
}

/** 개수로 세지 않는 토큰(개러지)이 판에서 사라진다. rect: 사라지기 직전의 자리 */
export function charTokenGone(ctx: FxContext, side: Side, rect: DOMRect | null): number {
  if (!rect) return 0;
  runSteps(vanish(), { field: fieldOf(ctx, side), fromRect: rect, theme: themeOf(ctx, side) }, 0, ctx.speed, ctx.dur);
  return 340;
}

/** 카드 세트: 세트한 캐릭터의 attached 연출(CMYK 음표). 다음 이벤트가 기다릴 시간(ms ×1) */
export function charCardAttached(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  const attached = packAttachFx(ctx.envelope.state.players[side]?.character?.name);
  if (!attached) return 0;
  const hue = attached.cycle?.length ? attached.cycle[attachIndex++ % attached.cycle.length] : undefined;
  const host = payload.host_instance_id ? String(payload.host_instance_id) : undefined;
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: host });
  return runStepsNow(attached.steps, { field: fieldOf(ctx, side), source: host, hue, monoParticles: attached.monoParticles, cond, theme: themeOf(ctx, side) }, ctx.speed, ctx.dur);
}

/** 콤보를 열었을 때: 연 카드의 comboOpen 연출(펜리르 스틱스 X자) */
export function charComboOpened(ctx: FxContext, side: Side, sourceId: unknown): number {
  const found = findCard(ctx.envelope, sourceId);
  const comboOpen = packCardFx(codeOf(found?.card))?.comboOpen;
  if (!comboOpen) return 0;
  // 콤보를 여는 일격·콤보 기술의 연출은 상대 몸(명치)을 친다
  const rivalCard = battleCardOf(ctx.envelope, other(side));
  const target = bodyId(other(side));
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: found?.card.instance_id, rivalId: rivalCard });
  return runStepsNow(comboOpen.steps, { field: fieldOf(ctx, side), source: found?.card.instance_id, target, cond, theme: themeOf(ctx, side) }, ctx.speed, ctx.dur);
}
