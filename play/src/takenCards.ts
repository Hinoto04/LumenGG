import type { GameEvent, Side } from "./protocol";

/**
 * 상대가 손패로 가져간 카드(겟 페이즈·효과). 이벤트만으로 만들므로 새로고침·리플레이에서도 같은 창이 나온다.
 * 같은 턴에 같은 원인으로 가져간 카드는 한 창에 모은다.
 */
export interface TakenCard {
  seq: number;
  card_id: number | null;
  code: string | null;
  name: string;
}

export interface TakenGroup {
  /** 첫 카드의 이벤트 순번. 창을 닫은 뒤 같은 원인으로 또 가져가면 새 창이 된다. */
  id: number;
  side: Side;
  turn: number;
  /** 겟 페이즈, 원인 카드, 그 밖(배틀 정리 등) */
  cause: { kind: "get" } | { kind: "card"; card_id: number | null; name: string } | { kind: "other"; reason: string };
  cards: TakenCard[];
}

type SourceCard = { card_id?: number | null; code?: string | null; name?: string };

const GET_REASONS = new Set(["get", "forced_designated_get"]);

/**
 * @param sides 지켜보는 쪽(내 자리면 상대만, 관전이면 양쪽)
 * @param until 화면에 반영된 마지막 이벤트 순번. 연출이 끝나지 않은 뒤의 일은 아직 보이지 않는다.
 * @param closed 닫은 창에 있던 마지막 이벤트 순번(창 id → 순번)
 */
export function takenGroups(events: GameEvent[], sides: Side[], until: number, closed: Record<number, number>): TakenGroup[] {
  let groups: TakenGroup[] = [];
  // 받은 기록이 게임 중간부터면 첫 phase_started 전의 턴은 알 수 없다. 그 앞의 일은 다루지 않는다.
  let turn: number | null = null;
  for (const event of events) {
    if (event.seq > until) break;
    const p = event.payload as Record<string, unknown>;
    if (event.type === "automatic_game_started") {
      groups = [];
      turn = Number(p.turn ?? 1) || 1;
    } else if (event.type === "phase_started") {
      turn = Number(p.turn) || turn;
      // 다음 턴 리커버리 페이즈에 저절로 닫힌다.
      if (p.phase === "recovery" && turn !== null) groups = groups.filter((group) => group.turn >= turn!);
    } else if (event.type === "card_moved" && turn !== null) {
      const side = p.to_player as Side;
      if (p.to_zone !== "hand" || !sides.includes(side) || p.counter_token) continue;
      if (p.from_zone === "hand" && p.from_player === side) continue;
      const card_id = (p.card_id as number | null | undefined) ?? null;
      if (card_id === null && !p.card_label) continue;
      const source = p.source_card as SourceCard | undefined;
      const reason = String(p.reason ?? "");
      const cause: TakenGroup["cause"] = GET_REASONS.has(reason)
        ? { kind: "get" }
        : source
          ? { kind: "card", card_id: source.card_id ?? null, name: String(source.name ?? "") }
          : { kind: "other", reason };
      const key = JSON.stringify(cause);
      const card = { seq: event.seq, card_id, code: (p.card_code as string | null | undefined) ?? null, name: String(p.card_label ?? "") };
      const open = groups.find(
        (group) => group.side === side && group.turn === turn && JSON.stringify(group.cause) === key && !(closed[group.id] < event.seq),
      );
      if (open) open.cards.push(card);
      else groups.push({ id: event.seq, side, turn, cause, cards: [card] });
    }
  }
  return groups.filter((group) => closed[group.id] === undefined);
}
