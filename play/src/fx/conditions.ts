import { useCatalog } from "../catalog";
import type { BoardCard, PlayEnvelope, PlayerState, Side, VisibleCard } from "../protocol";
import type { Between, FxCond } from "./types";

/**
 * 단계 조건(step.if) 검사. 설계: docs/PLAY_FX_PACKS.md "조건"
 * 조건을 볼 판 정보(FxCondContext)는 재생기(anim/charFx.ts)가 이벤트마다 만들어 FxPlace.cond로 넘긴다.
 * cond가 없으면(편집기의 "조건 무시" 미리보기) 확률을 빼고 모두 맞는 것으로 본다.
 */

export interface FxCondContext {
  self?: PlayerState;
  rival?: PlayerState;
  /** 연출을 낸 카드(모르거나 보이지 않으면 없음). 콤보 중 배틀 존의 여러 장 가운데 어느 카드인지 가린다 */
  cause?: VisibleCard;
  selfCard?: VisibleCard;
  rivalCard?: VisibleCard;
  /** 이쪽 판정 결과(판정 연출에서만) */
  result?: string;
  /** 같은 카드의 연타 순번 */
  index?: number;
  /** 이쪽이 화면 아래(me)인지 위(opp)인지 */
  viewer?: "me" | "opp";
  /** 이번 데미지로 상대 체력이 0 이하가 되는가 */
  lethal?: boolean;
  /** 이번에 준 데미지 */
  damage?: number;
}

/** 상태가 켜져 있다: 토글은 켜짐, 숫자는 0보다 큼, 그 밖에는 값이 있으면 */
export function stateActive(player: PlayerState | undefined, key: string): boolean {
  const entry = player?.passive_state?.[key];
  if (!entry || typeof entry !== "object") return false;
  const value = entry.count ?? entry.value;
  if (typeof value === "number") return value > 0;
  if (typeof value === "boolean") return value;
  if (typeof value === "string") return !["", "false", "off", "OFF", "0"].includes(value);
  return value != null;
}

function cardIs(card: VisibleCard | undefined, wanted: string): boolean {
  if (!card) return false;
  const w = wanted.trim();
  if (!w) return false;
  return String(card.code ?? "").toUpperCase() === w.toUpperCase() || String(card.name ?? "").includes(w);
}

const has = (list: string[] | undefined) => !!list && list.length > 0;
const inside = (range: Between | undefined, value: number | undefined) =>
  !range || (value != null && (range[0] == null || value >= range[0]) && (range[1] == null || value <= range[1]));
const posHas = (card: VisibleCard | undefined, list: string[]) => {
  // 공개 직후의 카드 사본에는 위치가 없을 수 있어 카드 정보(카탈로그)로 채운다
  const pos = String(card?.pos || (card?.card_id != null ? useCatalog.getState().cards[String(card.card_id)]?.pos : "") || "");
  return list.some((item) => item && pos.includes(item));
};

/** 조건이 맞는가 */
export function condMet(cond: FxCond | undefined, ctx: FxCondContext | undefined): boolean {
  if (!cond) return true;
  if (cond.chance != null && Math.random() >= cond.chance) return false;
  // 판 정보 없이(편집기 "조건 무시") 그릴 때는 모두 맞는 것으로 본다. 아니면(not)도 그리므로 양쪽이 함께 보인다
  if (!ctx) return true;
  if (has(cond.selfState) && !cond.selfState!.every((key) => stateActive(ctx.self, key))) return false;
  if (has(cond.selfNoState) && cond.selfNoState!.some((key) => stateActive(ctx.self, key))) return false;
  if (has(cond.rivalState) && !cond.rivalState!.every((key) => stateActive(ctx.rival, key))) return false;
  if (has(cond.rivalNoState) && cond.rivalNoState!.some((key) => stateActive(ctx.rival, key))) return false;
  if (has(cond.rivalCard) && !cond.rivalCard!.some((item) => cardIs(ctx.rivalCard, item))) return false;
  if (has(cond.rivalNotCard) && cond.rivalNotCard!.some((item) => cardIs(ctx.rivalCard, item))) return false;
  if (has(cond.rivalType) && !cond.rivalType!.includes(String(ctx.rivalCard?.type ?? ""))) return false;
  if (has(cond.rivalPos) && !posHas(ctx.rivalCard, cond.rivalPos!)) return false;
  if (has(cond.selfPos) && !posHas(ctx.selfCard, cond.selfPos!)) return false;
  if (has(cond.result) && !cond.result!.includes(String(ctx.result ?? ""))) return false;
  if (!inside(cond.selfHp, ctx.self?.hp)) return false;
  if (!inside(cond.rivalHp, ctx.rival?.hp)) return false;
  if (!inside(cond.selfFp, ctx.self?.fp)) return false;
  if (!inside(cond.rivalFp, ctx.rival?.fp)) return false;
  if (!inside(cond.hitIndex, ctx.index ?? 0)) return false;
  if (cond.viewer && ctx.viewer && cond.viewer !== ctx.viewer) return false;
  if (cond.lethal != null && !!ctx.lethal !== cond.lethal) return false;
  if (!inside(cond.damage, ctx.damage)) return false;
  if (cond.any?.length && !cond.any.some((item) => condMet(item, ctx))) return false;
  if (cond.not && condMet(cond.not, ctx)) return false;
  return true;
}

/** 조건에 적힌 항목 수(편집기 표시용) */
export function condSize(cond: FxCond | undefined): number {
  if (!cond) return 0;
  return Object.values(cond).filter((value) => value != null && !(Array.isArray(value) && (value.length === 0 || value.every((item) => item == null)))).length;
}

function visibleCard(card: BoardCard | undefined): VisibleCard | undefined {
  return card && !card.hidden ? (card as VisibleCard) : undefined;
}

function findVisible(envelope: PlayEnvelope, instanceId: string | undefined): VisibleCard | undefined {
  if (!instanceId) return undefined;
  for (const side of ["p1", "p2"] as const) {
    for (const cards of Object.values(envelope.state.players[side]?.zones ?? {})) {
      const card = (cards as BoardCard[]).find((item) => !item.hidden && item.instance_id === instanceId);
      if (card) return card as VisibleCard;
    }
  }
  return undefined;
}

/**
 * 판 정보로 조건 맥락을 만든다. side = 이 연출을 낸 쪽, me = 화면 아래 쪽.
 * 카드를 따로 주지 않으면 이쪽 카드는 selfId 카드(없으면 배틀 카드), 상대 카드는 상대 배틀 카드.
 */
export function condContext(
  envelope: PlayEnvelope,
  side: Side,
  me: Side,
  extra: { selfId?: string; rivalId?: string; result?: string; index?: number; lethal?: boolean; damage?: number } = {},
): FxCondContext {
  const rivalSide: Side = side === "p1" ? "p2" : "p1";
  const self = envelope.state.players[side];
  const rival = envelope.state.players[rivalSide];
  return {
    self,
    rival,
    cause: findVisible(envelope, extra.selfId),
    selfCard: findVisible(envelope, extra.selfId) ?? visibleCard(self?.zones.battle?.find((card) => !card.hidden)),
    rivalCard: findVisible(envelope, extra.rivalId) ?? visibleCard(rival?.zones.battle?.find((card) => !card.hidden)),
    result: extra.result,
    index: extra.index,
    viewer: side === me ? "me" : "opp",
    lethal: extra.lethal,
    damage: extra.damage,
  };
}
