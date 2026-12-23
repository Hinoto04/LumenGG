import { t } from "./i18n";
import type { PlayEnvelope, Side } from "./protocol";

const LEVEL_LABELS = { auto: "자동", easy: "쉬움", normal: "보통", hard: "어려움" };

/**
 * 그 자리를 부르는 이름: 사람은 플레이어명, AI는 "AI(난이도)", 모르면 P1·P2.
 * 온라인 대회의 AI 참가자는 난이도가 없으므로 참가자 이름으로 구별한다.
 */
export function viewerName(envelope: PlayEnvelope, side: Side): string {
  const player = envelope.viewer_players?.[side];
  if (player?.controller === "ai") {
    if (player.level) return `AI(${t(LEVEL_LABELS[player.level] ?? player.level)})`;
    return envelope.tournament && player.name ? `${player.name}(AI)` : "AI";
  }
  return player?.name || side.toUpperCase();
}

/** 앉은 플레이어의 화면에서 상대를 부르는 이름. 이름을 모르면(비로그인 등) undefined */
export function opponentName(envelope: PlayEnvelope, side: Side): string | undefined {
  const player = envelope.viewer_players?.[side];
  return player && (player.controller === "ai" || player.name) ? viewerName(envelope, side) : undefined;
}
