import type { Player } from "./types";
import { calculatorTheme } from "./calculator-ui";

export const SHIELD_KEY = "finf_shield";
export const MAX_SHIELD_DELTA = 50000;
/** 보호막은 캐릭터가 정해진 모든 플레이어가 쓸 수 있다(카드 효과로 누구나 얻을 수 있다). */
export function supportsShield(player: Pick<Player, "character">): boolean {
  return !!player.character;
}
/** 패시브로 보호막을 자주 쓰는 특성(핀프 등). 8버튼 설정이어도 4버튼 + 보호막 줄을 보여 준다. */
export function prefersShieldRow(player: Pick<Player, "character">): boolean {
  if (player.character?.trait_card_id)
    return !!player.character.trait_config?.supports_shield;
  return (
    calculatorTheme(player.character).theme_key === "finf" ||
    player.character?.name === "핀프"
  );
}
export function shieldAmount(player: Player): number {
  if (!supportsShield(player)) return 0;
  const entry = player.passive_state?.[SHIELD_KEY];
  const raw = Number(entry?.value ?? entry?.count ?? 0);
  return Number.isFinite(raw) ? Math.max(0, Math.trunc(raw)) : 0;
}
export function setShield(player: Player, value: number): void {
  player.passive_state ||= {};
  player.passive_state[SHIELD_KEY] = {
    value: Math.max(0, value),
    label: "보호막",
  };
}
/** 회복으로 더 올릴 수 있는 양. 최대 체력을 모르면(0) 제한하지 않는다. queued는 아직 보내지 않은 누적값. */
export function healRoom(player: Player, queued = 0): number {
  const maximum = Number(player.initial_hp) || 0;
  return maximum > 0 ? Math.max(0, maximum - player.hp - queued) : Infinity;
}
/** Used by both native local calculations and web optimistic state. */
export function applyHealthDelta(player: Player, amount: number) {
  const before = shieldAmount(player);
  const absorbed = amount < 0 ? Math.min(before, -amount) : 0;
  // 회복은 최대 체력까지만 한다.
  player.hp += amount > 0 ? Math.min(amount, healRoom(player)) : amount + absorbed;
  if (absorbed) setShield(player, before - absorbed);
  return {
    shield_before: before,
    shield_after: before - absorbed,
    shield_absorbed: absorbed,
  };
}
