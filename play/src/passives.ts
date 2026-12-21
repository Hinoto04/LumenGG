import type { PlayerState } from "./protocol";
import { t } from "./i18n";

/**
 * 초상에 보여 줄 패시브 목록. 아직 한 번도 바뀌지 않아 passive_state에 없는 값도
 * 캐릭터 설정(컨트롤 기본값)과 전용 패널의 키로 채워서, 카운터와 상태가 모두 보이게 한다.
 */

export interface PassiveItem {
  key: string;
  label: string;
  kind: "counter" | "state" | "value";
  value: number | boolean | string;
  max?: number | null;
  /** 카운터이면서 상태로 켜질 수 있는 항목(타오 음/양): 켜진 쪽은 분홍색으로 강조한다. */
  active?: boolean;
}

interface Control {
  type: string;
  key: string;
  label?: string;
  default?: unknown;
  initial?: unknown;
  max?: number | null;
  choices?: { value: unknown; label?: string }[];
}

/** 전용 패널(CharacterPassive.tsx)이 다루는 키와 기본값 */
const PANEL_KEYS: Record<string, Control[]> = {
  "data-yohan-panel": [
    { type: "counter", key: "foresight_counter", label: t("예지"), default: 2, max: 10 },
    { type: "toggle", key: "disaster_one", label: t("디제스터 원") },
  ],
  "data-tao-panel": [
    { type: "counter", key: "yang_counter", label: t("양"), max: 4 },
    { type: "counter", key: "yin_counter", label: t("음"), max: 4 },
    { type: "toggle", key: "harmony", label: t("조화") },
    {
      type: "choice",
      key: "harmony_effect",
      label: t("조화 효과"),
      choices: [
        { value: "damage_100", label: "DMG+100" },
        { value: "fp_1", label: "FP+1" },
      ],
    },
  ],
  "data-cmyk-panel": [{ type: "toggle", key: "new_single_created", label: t("뉴 싱글") }],
};

/**
 * 계산기(캐릭터 설정의 컨트롤·전용 패널) 키 → 자동 엔진 키. 서버 engine.PASSIVE_STATE_KEY_ALIASES와 같다.
 * 계산기는 예전 키에 value로, 엔진은 새 키에 count로 기록하므로 둘을 한 값으로 읽는다.
 */
export const PASSIVE_KEY_ALIASES: Record<string, string> = {
  root_charge: "charge",
  notice: "advance_notice",
  silver_counter: "hidden_bond",
  yang_counter: "yang",
  yin_counter: "yin",
  foresight_counter: "foresight",
  ember_token: "ember",
  howling_counter: "howling",
};

/**
 * 컨트롤 키의 값. 계산기에서 바꾼 예전 키가 있으면 그것(가장 최근에 손댄 값), 없으면 엔진 키의 값을 쓴다
 * (훈련장에서 자동 판정으로 쌓은 은연이 배치로 돌아와도 같은 카운터로 보이게).
 */
export function passiveEntry(player: PlayerState, key: string): Record<string, unknown> | undefined {
  const own = player.passive_state?.[key] as Record<string, unknown> | undefined;
  if (own) return own;
  const alias = PASSIVE_KEY_ALIASES[key];
  return alias ? (player.passive_state?.[alias] as Record<string, unknown> | undefined) : undefined;
}

const ON = new Set<unknown>([true, "true", "on", "ON"]);
const OFF = new Set<unknown>([false, "false", "off", "OFF"]);

function stored(player: PlayerState, key: string): unknown {
  const entry = passiveEntry(player, key);
  if (!entry) return undefined;
  if (entry.value !== undefined && entry.value !== "") return entry.value;
  return entry.count;
}

/** 엔진 상태 키가 그대로 노출되는 항목의 한글 이름 */
const STATE_LABELS: Record<string, string> = {
  yin: t("음"),
  yang: t("양"),
  harmony: t("조화"),
  harmony_damage: t("조화: DMG+100"),
  harmony_fp: t("조화: FP+1"),
};

export function labelFor(player: PlayerState, key: string, fallback?: string): string {
  if (STATE_LABELS[key]) return STATE_LABELS[key];
  const entry = player.passive_state?.[key];
  return String(entry?.display_label ?? fallback ?? entry?.label ?? key);
}

/**
 * 엔진이 판정에만 쓰는 값. 리타의 레기온별 재축복 제한(legion_guardian_cooldown 등)은
 * 축복 상태와 함께 늘 여러 개가 쌓여 초상 상태 목록을 가리므로 보여 주지 않는다.
 */
export function isInternalState(key: string): boolean {
  return /^legion_[a-z]+_cooldown$/.test(key);
}

/**
 * manual=true(수동 모드)일 때만 설정·전용 패널의 기본값으로 빈 칸을 채운다.
 * 자동 판정은 엔진이 쓰는 키(예: 타오 yin/yang)가 설정의 키와 달라서, 엔진 값만 보여 준다.
 */
export function passiveItems(player: PlayerState, manual: boolean): PassiveItem[] {
  const ui = (player.character?.passive_ui ?? {}) as { html?: string; options?: { controls?: Control[] } };
  const html = String(ui.html ?? "");
  const controls = !manual ? [] : [
    ...(ui.options?.controls ?? []),
    ...Object.entries(PANEL_KEYS).flatMap(([marker, keys]) => (html.includes(marker) ? keys : [])),
  ];
  const items: PassiveItem[] = [];
  const seen = new Set<string>();

  for (const control of controls) {
    if (!control?.key || seen.has(control.key)) continue;
    const raw = stored(player, control.key) ?? control.default ?? control.initial;
    const label = labelFor(player, control.key, control.label);
    if (control.type === "counter") {
      items.push({ key: control.key, label, kind: "counter", value: Number(raw) || 0, max: control.max ?? null });
    } else if (control.type === "choice") {
      const choice = control.choices?.find((item) => String(item.value) === String(raw));
      if (raw === undefined || raw === "") continue;
      items.push({ key: control.key, label, kind: "value", value: String(choice?.label ?? raw) });
    } else if (control.type === "thresholdAction") {
      continue;
    } else {
      items.push({ key: control.key, label, kind: "state", value: ON.has(raw) });
    }
    seen.add(control.key);
    // 같은 값을 엔진 키로 한 번 더 보여 주지 않는다.
    if (PASSIVE_KEY_ALIASES[control.key]) seen.add(PASSIVE_KEY_ALIASES[control.key]);
  }

  // 설정에 없는 값(자동 엔진의 상태·토큰, 예전 대전의 값 등)도 보여 준다. 판정용 내부 값은 뺀다.
  for (const [key, entry] of Object.entries(player.passive_state ?? {})) {
    if (seen.has(key) || !entry || typeof entry !== "object" || isInternalState(key)) continue;
    const raw = stored(player, key);
    const label = labelFor(player, key);
    // 타오의 음/양처럼 카운터와 같은 이름의 상태가 걸리면 엔진이 value=true를 덧씌운다.
    // 개수가 가려지지 않도록 카운터와 상태를 따로 보여 준다.
    // 개수는 항상 보이게 카운터로 두고, 상태가 켜졌는지는 강조(active)로 표시한다.
    const count = (entry as Record<string, unknown>).count;
    const flag = (entry as Record<string, unknown>).value;
    if (typeof count === "number" && (typeof flag === "boolean" || (entry as Record<string, unknown>).derived)) {
      items.push({ key, label, kind: "counter", value: count, active: ON.has(flag) });
      seen.add(key);
      continue;
    }
    if (typeof raw === "number") items.push({ key, label, kind: "counter", value: raw });
    else if (ON.has(raw) || OFF.has(raw)) items.push({ key, label, kind: "state", value: ON.has(raw) });
    else if (typeof raw === "string" && raw) items.push({ key, label, kind: "value", value: raw });
    else continue;
    seen.add(key);
  }
  return items;
}
