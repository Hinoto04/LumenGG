import { useEffect } from "react";
import { create } from "zustand";
import { t } from "./i18n";
import type { LegalAction, PlayEnvelope, VisibleCard } from "./protocol";
import { usePlay } from "./store";

/**
 * 설정 · 편의성 · 귀섬 연속 캐치: 캐치할 때 장수를 고르면 루멘 존의 귀섬으로 그만큼 이어서 캐치한다.
 * 한 장씩 보통 행동(play_catch_card)으로 보내므로 규칙은 그대로다. 누군가 골라야 할 선택이 생기거나
 * 더 캐치할 수 없으면 멈춘다.
 */

const GWISEOM = "RFS-AT-002";

export interface CatchChain {
  /** 아직 보내지 않은 장수 */
  left: number;
  /** 마지막으로 행동을 보낸 상태의 버전. 이보다 새 상태가 와야 다음 장을 보낸다 */
  sent: number | null;
}

export const useCatchChain = create<{ chain: CatchChain | null }>(() => ({ chain: null }));

export function startCatchChain(count: number) {
  useCatchChain.setState({ chain: { left: count, sent: null } });
}

export function stopCatchChain() {
  if (useCatchChain.getState().chain) useCatchChain.setState({ chain: null });
}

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

/** 다음에 할 일: 기다리기, 끝내기(interrupted면 도중에 멈춘 것), 또는 보낼 행동 */
export function chainStep(
  chain: CatchChain,
  envelope: PlayEnvelope,
  busy: boolean,
): "wait" | { stop: true; interrupted: boolean } | { play: LegalAction } {
  if (envelope.engine_status.status === "finished") return { stop: true, interrupted: false };
  // 응답을 기다리는 중이거나 연출 재생 중(행동 목록이 비어 있다)
  if (busy) return "wait";
  if (envelope.pending_decision) return { stop: true, interrupted: chain.left > 0 };
  if (!envelope.legal_actions.length) return "wait";
  // 보냈는데 상태가 그대로면 거절되었거나 보내지 못한 것이다
  if (chain.sent !== null && envelope.version <= chain.sent) return { stop: true, interrupted: false };
  const next = chain.left > 0 ? gwiseomCatches(envelope)[0] : undefined;
  return next ? { play: next } : { stop: true, interrupted: false };
}

/** 이어서 캐치하기를 실제로 진행한다(GameScreen에서 한 번만 쓴다). */
export function useCatchChainRunner(envelope: PlayEnvelope | null, busy: boolean, submit: (action: LegalAction) => void) {
  const chain = useCatchChain((s) => s.chain);
  useEffect(() => {
    if (!chain || !envelope) return;
    const step = chainStep(chain, envelope, busy);
    if (step === "wait") return;
    if ("stop" in step) {
      stopCatchChain();
      if (step.interrupted) usePlay.getState().flash(t("다른 선택이 생겨 연속 캐치를 멈췄습니다"));
      return;
    }
    useCatchChain.setState({ chain: { left: chain.left - 1, sent: envelope.version } });
    submit(step.play);
  }, [chain, envelope, busy, submit]);
  // 대전 화면을 떠나면 남기지 않는다
  useEffect(() => stopCatchChain, []);
}
