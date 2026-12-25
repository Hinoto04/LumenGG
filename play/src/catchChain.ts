import { submitAction } from "./net/live";
import type { LegalAction, PlayEnvelope, VisibleCard } from "./protocol";
import { usePlay, type ConvenienceItem } from "./store";

/**
 * 설정 · 편의성 · 귀섬 연속 캐치: 캐치할 때 장수를 고르면 루멘 존의 귀섬으로 그만큼 이어서 캐치한다.
 * 한 명령으로 보내고 서버가 한 장씩 규칙대로 이어 간다(engine.py _advance_catch_chain).
 * 화면은 귀섬이 차례로 날아가 맞히는 연출로 보여 준다(anim/volley.ts).
 */

export const GWISEOM = "RFS-AT-002";

/** 지금 루멘 존의 귀섬으로 캐치하는 행동들(카드마다 하나, 속도·비용을 바꾸는 갈래는 뺀다) */
export function gwiseomCatches(envelope: PlayEnvelope): LegalAction[] {
  const found = new Map<string, LegalAction>();
  for (const action of envelope.legal_actions) {
    if (action.type !== "play_catch_card" || action.ui.kind !== "card") continue;
    const payload = (action.payload ?? {}) as Record<string, unknown>;
    if (payload.original_speed || payload.source_break_counter_exemption) continue;
    for (const ref of action.ui.cards) {
      if (ref.zone !== "lumen") continue;
      const card = envelope.state.players[ref.owner]?.zones.lumen.find(
        (item) => !item.hidden && item.instance_id === ref.instance_id,
      ) as VisibleCard | undefined;
      if (card?.code === GWISEOM && !found.has(card.instance_id)) found.set(card.instance_id, action);
    }
  }
  return [...found.values()];
}

/** 고른 장수만큼 이어서 캐치한다. 켜 둔 편의성 항목(세이프티 디스턴스 등)은 서버가 대신 답한다. */
export function sendCatchChain(envelope: PlayEnvelope, count: number) {
  const first = gwiseomCatches(envelope)[0];
  if (!first) return;
  const items = usePlay.getState().convenienceItems;
  const auto = (Object.keys(items) as ConvenienceItem[]).filter((item) => items[item]);
  submitAction(first, { catch_chain: { count, auto } });
}
