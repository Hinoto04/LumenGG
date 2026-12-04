import type { Phase, ZoneName } from "./protocol";
import { t } from "./i18n";

export const PHASE_ORDER: Phase[] = ["lumen", "ready", "battle", "get", "recovery"];

export const PHASE_LABELS: Record<string, string> = {
  lumen: t("루멘"),
  ready: t("레디"),
  battle: t("배틀"),
  get: t("겟"),
  recovery: t("리커버리"),
};

export const ZONE_LABELS: Record<ZoneName, string> = {
  character: t("캐릭터"),
  passive: t("패시브"),
  battle: t("배틀"),
  list: t("리스트"),
  hand: t("손패"),
  side: t("사이드"),
  break: t("브레이크"),
  lumen: t("루멘"),
  ultimate: t("얼티밋"),
};

/** 보드 옆에 더미로 접어 두는 존. 순서대로 그린다. */
/** 장 수로 보이는 더미(필드 바깥쪽). */
export const PILE_ZONES: ZoneName[] = ["lumen", "break", "side"];
/** 한 장뿐이라 카드 앞면으로 보이는 존. 가로 화면은 캐릭터 패널과 배틀존 사이, 세로 화면은 더미 줄 앞에 놓는다. */
export const SINGLE_ZONES: ZoneName[] = ["passive", "ultimate"];

export function cardTypeClass(type: unknown): string {
  const value = String(type ?? "");
  if (value.includes("공격")) return "type-attack";
  if (value.includes("수비") || value.includes("방어")) return "type-defense";
  if (value.includes("기술")) return "type-technique";
  if (value.includes("특수") || value.includes("얼티")) return "type-special";
  return "type-other";
}

/** engine_status.reason → 종료 사유 문구 */
export const FINISH_REASONS: Record<string, string> = {
  hp_zero: t("HP가 0이 되었습니다"),
  concede: t("기권"),
  no_response_disqualification: t("사용 가능한 카드 없음을 3번 선언해 실격되었습니다"),
  sudden_death: t("서든 데스로 승부가 났습니다"),
  sudden_death_hp_tie_draw: t("서든 데스에서 HP가 같아 무승부입니다"),
  sudden_death_simultaneous_zero_draw: t("양쪽 HP가 동시에 0이 되어 무승부입니다"),
  card_effect: t("카드 효과로 승부가 났습니다"),
  judge_win: t("운영자가 결과를 정했습니다"),
  judge_draw: t("운영자가 무승부로 정했습니다"),
  judge_double_loss: t("운영자가 쌍방 패배로 정했습니다"),
  ready_delay_double_loss: t("양쪽 모두 제한시간 안에 레디하지 않아 쌍방 패배입니다"),
};

/**
 * 효과를 유발한 이벤트(서버 effects.py _trigger_info의 trigger_event). 카드 텍스트의 타이밍 표기에 맞춘다.
 * 표에 없는 이벤트는 카드 텍스트의 타이밍(trigger_timing)으로 대신한다.
 */
export const TRIGGER_LABELS: Record<string, string> = {
  game_start: t("게임 시작 시"),
  turn_start: t("턴 시작 시"),
  turn_end: t("턴 종료 시"),
  phase_start: t("페이즈 시작 시"),
  phase_end: t("페이즈 종료 시"),
  get_turn_start: t("자신의 Get 시"),
  battle_end: t("배틀 종료 시"),
  ready: t("레디 시"),
  battle_reveal: t("배틀 공개 시"),
  use: t("사용 시"),
  before_judgment: t("판정 전"),
  dodge: t("회피 시"),
  opponent_dodge: t("상대 회피 시"),
  guard: t("방어 시"),
  opponent_guard: t("상대 방어 시"),
  hit: t("히트 시"),
  opponent_hit: t("상대 히트 시"),
  counter: t("카운터 시"),
  opponent_counter: t("상대 카운터 시"),
  clash: t("상쇄 시"),
  opponent_clash: t("상대 상쇄 시"),
  combo: t("콤보 시"),
  combo_window: t("콤보 타임"),
  combo_time_start: t("콤보 타임 진입 시"),
  catch: t("캐치 시"),
  combo_end: t("콤보 종료 시"),
  opponent_combo_end: t("상대 콤보 종료 시"),
  catch_opportunity_resolved: t("캐치 기회가 끝났을 때"),
  after_judgment: t("판정 후"),
  after_use: t("사용 후"),
  damage_before: t("데미지를 받기 전"),
  damage_after: t("데미지를 받은 후"),
  hp_changed: t("HP가 바뀌었을 때"),
  fp_changed: t("FP가 바뀌었을 때"),
  card_moved: t("카드가 옮겨졌을 때"),
  card_broken: t("카드가 브레이크되었을 때"),
  card_attached: t("카드가 세트되었을 때"),
  card_discarded: t("카드를 버렸을 때"),
  state_gained: t("상태를 얻었을 때"),
  state_lost: t("상태를 잃었을 때"),
  counter_changed: t("카운터가 바뀌었을 때"),
  ability_completed: t("효과를 처리한 뒤"),
  speed_fixed: t("속도가 고정되었을 때"),
  no_response: t("대응하지 않았을 때"),
  sudden_death_start: t("서든 데스 시작 시"),
  defense_over: t("디펜스 오버 시"),
  card_guess_resolved: t("카드 추측 후"),
  grab_negated: t("그랩이 무효가 되었을 때"),
};

/** 카드 텍스트의 타이밍(능력의 timing). 이벤트 표에 없을 때 쓴다. */
export const TIMING_LABELS: Record<string, string> = {
  use: t("사용 시"),
  before_judgment: t("판정 전"),
  dodge: t("회피 시"),
  opponent_dodge: t("상대 회피 시"),
  guard: t("방어 시"),
  opponent_guard: t("상대 방어 시"),
  hit_counter: t("히트·카운터 시"),
  opponent_hit_counter: t("상대 히트·카운터 시"),
  clash: t("상쇄 시"),
  opponent_clash: t("상대 상쇄 시"),
  combo: t("콤보 시"),
  combo_end: t("콤보 종료 시"),
  opponent_combo_end: t("상대 콤보 종료 시"),
  after_judgment: t("판정 후"),
  after_use: t("사용 후"),
  catch: t("캐치 시"),
};

/** 선택지 하나가 어떤 타이밍에 유발된 효과인지. 알 수 없으면 빈 문자열. */
export function triggerLabel(option: Record<string, unknown>): string {
  const event = typeof option.trigger_event === "string" ? option.trigger_event : "";
  const phase = typeof option.trigger_phase === "string" ? PHASE_LABELS[option.trigger_phase] : "";
  if (phase && event === "phase_start") return t("{phase} 페이즈 시", { phase });
  if (phase && event === "phase_end") return t("{phase} 페이즈 종료 시", { phase });
  const zoneName = typeof option.trigger_zone === "string" ? option.trigger_zone : "";
  const zone = zoneName === "battle" ? t("배틀 존") : ZONE_LABELS[zoneName as ZoneName];
  if (zone && event === "card_moved") return t("카드가 {zone}에 놓였을 때", { zone });
  if (event && TRIGGER_LABELS[event]) return TRIGGER_LABELS[event];
  const timing = typeof option.trigger_timing === "string" ? option.trigger_timing : "";
  return TIMING_LABELS[timing] ?? "";
}
