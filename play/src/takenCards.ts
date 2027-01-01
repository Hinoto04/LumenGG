import { PHASE_ORDER } from "./labels";
import type { GameEvent, Side } from "./protocol";

/**
 * 내가 확인한 상대 패: 시작 패, 상대가 손패로 가져간 카드(겟 페이즈·효과), 효과로 공개된 손패.
 * 이벤트만으로 만들므로 새로고침·리플레이에서도 같은 창이 나온다.
 * 같은 페이즈에 같은 원인으로 확인한 카드는 한 창에 모은다.
 */
export interface TakenCard {
  seq: number;
  instance_id: string | null;
  card_id: number | null;
  code: string | null;
  name: string;
}

export interface TakenGroup {
  /** 첫 카드의 이벤트 순번. 창을 닫은 뒤 같은 원인으로 또 확인하면 새 창이 된다. 시작 패는 양쪽이 같은 이벤트라 쪽을 붙인다. */
  id: string;
  side: Side;
  turn: number;
  phase: string;
  /** 시작 패, 겟 페이즈, 원인 카드, 그 밖(배틀 정리 등) */
  cause: { kind: "opening" } | { kind: "get" } | { kind: "card"; card_id: number | null; name: string } | { kind: "other"; reason: string };
  cards: TakenCard[];
}

type Payload = Record<string, unknown>;
type SourceCard = { card_id?: number | null; code?: string | null; name?: string };

const GET_REASONS = new Set(["get", "forced_designated_get"]);

const phaseIndex = (phase: string) => (PHASE_ORDER as readonly string[]).indexOf(phase);

export const lastSeq = (group: TakenGroup) => group.cards[group.cards.length - 1].seq;

function cardOf(seq: number, p: Payload): TakenCard | null {
  const card_id = (p.card_id as number | null | undefined) ?? null;
  const name = String(p.card_label ?? p.name ?? "");
  if (card_id === null && !name) return null;
  return {
    seq,
    instance_id: (p.card_instance_id ?? p.instance_id ?? null) as string | null,
    card_id,
    code: ((p.card_code ?? p.code) as string | null | undefined) ?? null,
    name,
  };
}

function causeOf(source: unknown, reason: string): TakenGroup["cause"] {
  const card = source as SourceCard | undefined;
  return card ? { kind: "card", card_id: card.card_id ?? null, name: String(card.name ?? "") } : { kind: "other", reason };
}

/** 이 이벤트로 확인한 상대 패 카드 */
function seenCard(event: GameEvent): { side: Side; cause: TakenGroup["cause"]; card: TakenCard | null } | null {
  const p = event.payload as Payload;
  switch (event.type) {
    case "card_moved": {
      if (p.to_zone !== "hand" || p.counter_token || (p.from_zone === "hand" && p.from_player === p.to_player)) return null;
      const reason = String(p.reason ?? "");
      return { side: p.to_player as Side, cause: GET_REASONS.has(reason) ? { kind: "get" } : causeOf(p.source_card, reason), card: cardOf(event.seq, p) };
    }
    case "card_visibility_changed":
      // 손패가 효과로 공개됐다(샤프 마인드·예지 등). 다른 영역의 카드가 뒤집힌 것은 보드에서 보인다.
      if (!p.face_up || p.was_face_up || p.zone !== "hand") return null;
      return { side: event.actor as Side, cause: causeOf(p.source_card, "reveal"), card: cardOf(event.seq, p) };
    case "card_inspected":
      // 추측(요한)으로 확인한 카드는 이어지는 card_guess_resolved로 다룬다.
      if (!p.mutual) return null;
      break;
    case "card_guess_resolved":
      break;
    default:
      return null;
  }
  const card = p.card as Payload | undefined;
  return card ? { side: card.owner as Side, cause: causeOf(p.source_card, "reveal"), card: cardOf(event.seq, card) } : null;
}

/**
 * @param sides 지켜보는 쪽(내 자리면 상대만, 관전이면 양쪽)
 * @param until 화면에 반영된 마지막 이벤트 순번. 연출이 끝나지 않은 뒤의 일은 아직 보이지 않는다.
 * @param closed 닫은 창에 있던 마지막 이벤트 순번(창 id → 순번)
 * @returns 가장 최근에 카드가 들어온 창이 앞에 온다.
 */
export function takenGroups(events: GameEvent[], sides: Side[], until: number, closed: Record<string, number>): TakenGroup[] {
  let groups: TakenGroup[] = [];
  // 받은 기록이 게임 중간부터면 첫 phase_started 전의 턴은 알 수 없다. 그 앞의 일은 다루지 않는다.
  let turn: number | null = null;
  let phase = "lumen";
  for (const event of events) {
    if (event.seq > until) break;
    const p = event.payload as Payload;
    if (event.type === "setup_completed") {
      // 첫 턴 루멘 페이즈는 phase_started 없이 시작한다.
      turn = 1;
      phase = "lumen";
      groups = sides.flatMap((side) => {
        const rows = (p[side] as Payload | undefined)?.revealed_hand_cards;
        const cards = (Array.isArray(rows) ? (rows as Payload[]) : [])
          .map((row) => cardOf(event.seq, row))
          .filter((card): card is TakenCard => !!card);
        return cards.length ? [{ id: `${event.seq}:${side}`, side, turn: 1, phase: "lumen", cause: { kind: "opening" as const }, cards }] : [];
      });
      continue;
    }
    if (event.type === "automatic_scenario_started" || event.type === "phase_started") {
      // 훈련장에서 판정을 새로 시작하면 앞 판정의 창을 지운다.
      if (event.type === "automatic_scenario_started") groups = [];
      turn = Number(p.turn) || turn || 1;
      phase = String(p.phase ?? phase);
      // 다음 턴에 확인한 페이즈와 같은 페이즈가 오면 저절로 닫힌다(그 페이즈를 건너뛰면 그다음 페이즈에).
      const now = { turn, index: phaseIndex(phase) };
      groups = groups.filter((group) => now.turn <= group.turn || (now.turn === group.turn + 1 && now.index < phaseIndex(group.phase)));
      continue;
    }
    if (turn === null) continue;
    const seen = seenCard(event);
    if (!seen?.card || !sides.includes(seen.side)) continue;
    const { side, cause, card } = seen;
    const key = JSON.stringify(cause);
    const open = groups.find(
      (group) =>
        group.side === side && group.turn === turn && group.phase === phase && JSON.stringify(group.cause) === key && !(closed[group.id] < event.seq),
    );
    if (!open) groups.push({ id: `${event.seq}:${side}`, side, turn, phase, cause, cards: [card] });
    else if (!card.instance_id || !open.cards.some((item) => item.instance_id === card.instance_id)) open.cards.push(card);
  }
  return groups.filter((group) => closed[group.id] === undefined).sort((a, b) => lastSeq(b) - lastSeq(a));
}
