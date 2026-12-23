import type { BoardCard, GameEvent, PlayEnvelope, Side, VisibleCard } from "../protocol";
import { bodyId, cardRectAnywhere, playMissile, POPUP_ID, sideZoneRect } from "./boardFx";
import { useCatalog } from "../catalog";
import { packAttachFx, packBaseFx, packCardFx, packMoveRules, packTheme } from "../fx/loader";
import { condContext, condMet, type FxCondContext } from "../fx/conditions";
import { runSteps, runStepsNow, type FxPlace } from "../fx/recipe";
import type { CardFx, FxStep, MoveMatch, MoveRule } from "../fx/types";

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
    const rivalCard = cards[other(side)]?.card_instance_id;
    // 상대에게 들어간 판정(히트·카운터)의 연출은 상대 배틀 카드가 아니라 상대 몸(손패 쪽, 명치)을 친다.
    // 방어·회피 같은 다른 판정은 상대 카드를 겨눈다.
    const target = LANDED.has(String(result[side] ?? "")) ? bodyId(other(side)) : rivalCard;
    const cond = condContext(ctx.envelope, side, ctx.me, { selfId: source, rivalId: rivalCard, result: outcome, ...damageAhead(ctx, other(side)) });
    // 조건에 맞는 전용 단계가 하나도 없으면(예: 회피했을 때만 있는 카드가 맞혔다) 공통 연출이 채운다
    let steps = judged ? passing(judged.steps, cond) : [];
    if (!steps.length && !judged?.replaceClash) steps = baseJudged(ctx, side, findCard(ctx.envelope, source)?.card, outcome);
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
 * 콤보 전용 연출(combo)이 있는 카드는 쓰는 순간에 이미 냈으므로 뺀다.
 */
export function charStrike(ctx: FxContext, victim: Side, payload: Record<string, unknown>, impact: number) {
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  if (!found) return;
  const fx = packCardFx(codeOf(found.card));
  if (fx?.combo && payload.source === "combo") return;
  const by = other(victim);
  const source = found.card.instance_id;
  const cond = condContext(ctx.envelope, by, ctx.me, {
    selfId: source,
    rivalId: battleCardOf(ctx.envelope, victim),
    result: "hit",
    damage: -Number(payload.amount ?? 0),
    lethal: Number(payload.after ?? 1) <= 0,
  });
  let steps = fx?.judged ? passing(fx.judged.steps, cond) : [];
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

/** 효과가 발동해 카드가 크게 떠 있을 때(delay ms 뒤, 카드가 다 뜬 무렵): 카드의 ability 연출, 없으면 캐릭터 공통 */
export function charAbility(ctx: FxContext, side: Side, card: VisibleCard, abilityId: unknown, delay = 160) {
  const fx = packCardFx(codeOf(card));
  const own = fx?.ability;
  const id = String(abilityId ?? "");
  const tail = id.split("-").pop() ?? "";
  const steps = fx?.effects?.[effectKey(id, codeOf(card))] ?? (own && (!own.only || own.only.includes(tail)) ? own.steps : baseOf(ctx, side)?.ability);
  if (!steps?.length) return;
  const rivalCard = battleCardOf(ctx.envelope, other(side));
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: card.instance_id, rivalId: rivalCard });
  runSteps(steps, { field: fieldOf(ctx, side), source: POPUP_ID, target: rivalCard, cond, theme: themeOf(ctx, side) }, delay, ctx.speed, ctx.dur);
}

/** 체력 변화: 원인 카드의 hit 연출(폭우참 깃털, 스핀 드릴, 럴러바이 거미 등). 다음 이벤트가 기다릴 시간(ms ×1), 없으면 0 */
export function charHpChanged(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  if (Number(payload.amount ?? 0) >= 0) return ownResult(ctx, side, payload, "healed");
  const sourceId = payload.source_card_instance_id ? String(payload.source_card_instance_id) : "";
  if (!sourceId) return 0;
  const found = findCard(ctx.envelope, sourceId);
  streak = streak.id === sourceId ? { id: sourceId, count: streak.count + 1 } : { id: sourceId, count: 0 };
  moveStreak = { rule: null, count: 0 };
  const rivalCard = battleCardOf(ctx.envelope, side);
  // 데미지 연출은 맞은 플레이어의 몸(손패 쪽, 명치)에 꽂힌다
  const target = bodyId(side);
  const hit = packCardFx(codeOf(found?.card))?.hit;
  if (hit) {
    if (hit.skipFirst && streak.count === 0) return 0;
    const by = found?.side ?? other(side);
    const cond = condContext(ctx.envelope, by, ctx.me, {
      selfId: sourceId,
      rivalId: rivalCard,
      index: streak.count,
      damage: -Number(payload.amount ?? 0),
      lethal: Number(payload.after ?? 1) <= 0,
    });
    return runStepsNow(hit.steps, { field: fieldOf(ctx, by), source: sourceId, target, index: streak.count, cond, theme: themeOf(ctx, by) }, ctx.speed, ctx.dur);
  }
  // 효과로 자신이 데미지를 받는다(N.A.B.I가 빗나감 등)
  if (found?.side === side && payload.source === "effect") return ownResult(ctx, side, payload, "backlash");
  // 핀프의 효과 데미지(복서 건 100×2, 리니어 버스터, 아머 피어서 등): 파츠에서 미사일을 쏴 꽂는다
  if (found && found.side !== side && payload.source === "effect" && isFinf(ctx.envelope, found.side)) {
    return playMissile(launcherRect(ctx, found.side, sourceId), target, fieldOf(ctx, side), ctx.speed, streak.count);
  }
  // 효과가 상대에게 준 데미지: 캐릭터 공통 연출
  if (found && found.side !== side && payload.source === "effect") {
    const steps = baseOf(ctx, found.side)?.extra;
    if (steps?.length) {
      const cond = condContext(ctx.envelope, found.side, ctx.me, { selfId: sourceId, rivalId: rivalCard, index: streak.count, damage: -Number(payload.amount ?? 0) });
      return runStepsNow(steps, { field: fieldOf(ctx, found.side), source: sourceId, target, index: streak.count, cond, theme: themeOf(ctx, found.side) }, ctx.speed, ctx.dur);
    }
  }
  return 0;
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
export function charCardMoved(ctx: FxContext, move: Move, landing: number) {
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
    return;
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
    return;
  }
  const index = moveStreak.rule === rule ? moveStreak.count + 1 : 0;
  moveStreak = { rule, count: index };
  if (rule.throttle && index >= rule.throttle.after && index % rule.throttle.every) return;
  play(rule.steps, rule.afterLanding);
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

/** 콤보로 쓴 카드: 그 카드의 combo 연출(제트 라이징 긁어 올리기) */
export function charComboCard(ctx: FxContext, side: Side, cardId: unknown): number {
  const found = findCard(ctx.envelope, cardId);
  const combo = packCardFx(codeOf(found?.card))?.combo;
  if (!combo) return 0;
  const rivalCard = battleCardOf(ctx.envelope, other(side));
  const target = bodyId(other(side));
  const cond = condContext(ctx.envelope, side, ctx.me, { selfId: found?.card.instance_id, rivalId: rivalCard });
  return runStepsNow(combo.steps, { field: fieldOf(ctx, side), source: found?.card.instance_id, target, cond, theme: themeOf(ctx, side) }, ctx.speed, ctx.dur);
}
