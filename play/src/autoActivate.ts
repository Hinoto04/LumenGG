import { create } from "zustand";
import { postJson } from "./net/http";
import { currentTarget } from "./net/live";
import type { BoardCard, DecisionOption, PlayEnvelope } from "./protocol";

/**
 * 설정 · 자동 발동 기술. 계정별로 서버에 저장한다(battlelog/play_settings.py).
 *
 * 임의 효과 하나만 발동 선택(optional_effect: 발동 / 발동하지 않음)에 떴을 때, 그 카드 이름이
 * 목록에 있으면 묻지 않고 "발동"을 보낸다. 강제 효과는 원래 스스로 발동하고, 동시에 여러 효과가
 * 뜬 해결 순서 선택(effect_order)은 그대로 묻는다.
 */

export interface PlayerSettings {
  auto_activate: string[];
}

interface SettingsResponse {
  ok: boolean;
  /** 로그인했거나 이 자리에 계정이 있어야 쓸 수 있다 */
  available: boolean;
  settings: PlayerSettings | null;
}

interface SettingsStore {
  /** null: 아직 모름(불러오는 중이거나 좌석이 없음) */
  available: boolean | null;
  autoActivate: string[];
  /** 이 대전에서 불러왔는지(좌석마다 한 번) */
  loadedFor: string | null;
}

export const usePlayerSettings = create<SettingsStore>(() => ({
  available: null,
  autoActivate: [],
  loadedFor: null,
}));

function settingsUrl(view: string): string {
  return `/battlelog/simulator/${encodeURIComponent(view)}/player-settings/`;
}

function apply(data: SettingsResponse, key: string) {
  usePlayerSettings.setState({
    available: !!data.available,
    autoActivate: data.settings?.auto_activate ?? [],
    loadedFor: key,
  });
}

/** 좌석이 있는 실제 대전에서 한 번 불러온다. 실패하면 쓸 수 없는 것으로 둔다. */
export async function loadPlayerSettings(): Promise<void> {
  const target = currentTarget();
  if (!target?.seat || !target.token) return;
  const key = `${target.view}:${target.seat}`;
  if (usePlayerSettings.getState().loadedFor === key) return;
  try {
    apply(await postJson<SettingsResponse>(settingsUrl(target.view), { seat: target.seat, seat_token: target.token }), key);
  } catch {
    usePlayerSettings.setState({ available: false, loadedFor: key });
  }
}

/** 줄마다 카드 이름 하나. 서버가 앞뒤 공백·빈 줄·중복을 정리해 돌려준다. */
export async function saveAutoActivate(text: string): Promise<string[]> {
  const target = currentTarget();
  if (!target?.seat || !target.token) throw new Error("no seat");
  const data = await postJson<SettingsResponse>(settingsUrl(target.view), {
    seat: target.seat,
    seat_token: target.token,
    update: { auto_activate: text },
  });
  apply(data, `${target.view}:${target.seat}`);
  return data.settings?.auto_activate ?? [];
}

/** 이름 비교: 공백과 대소문자를 무시한다("나찰 염희" = "나찰염희"). */
export function normalizeCardName(name: string): string {
  return name.normalize("NFC").replace(/\s+/g, "").toLowerCase();
}

function findCard(envelope: PlayEnvelope, instanceId: string): BoardCard | null {
  for (const player of Object.values(envelope.state.players)) {
    for (const cards of Object.values(player.zones)) {
      const card = cards.find((item) => !item.hidden && item.instance_id === instanceId);
      if (card) return card;
    }
  }
  return null;
}

/**
 * 지금 뜬 선택이 자동 발동할 임의 효과면 "발동" 선택지 id, 아니면 null.
 * 카드 이름(화면 언어)이나 카드 번호가 목록에 있어야 한다.
 */
export function autoActivateChoice(envelope: PlayEnvelope, options: DecisionOption[], names: string[]): string | null {
  const decision = envelope.pending_decision;
  if (!names.length || decision?.kind !== "optional_effect") return null;
  const accept = options.find((option) => option.id === "accept");
  const instanceId = accept?.card_instance_id;
  if (!accept || typeof instanceId !== "string") return null;
  const card = findCard(envelope, instanceId);
  if (!card || card.hidden) return null;
  const wanted = new Set(names.map(normalizeCardName).filter(Boolean));
  const keys = [card.name, card.code].filter((value): value is string => !!value).map(normalizeCardName);
  return keys.some((key) => wanted.has(key)) ? accept.id : null;
}
