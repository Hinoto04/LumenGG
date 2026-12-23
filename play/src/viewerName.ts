import { t } from "./i18n";
import type { PlayEnvelope, Side } from "./protocol";

const LEVEL_LABELS = { easy: "쉬움", normal: "보통", hard: "어려움" };

/**
 * 관전 화면에서 그 자리를 부르는 이름: 사람은 플레이어명, AI는 "AI(난이도)", 모르면 P1·P2.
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
