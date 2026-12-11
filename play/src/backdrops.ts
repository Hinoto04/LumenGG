import { create } from "zustand";
import type { PlayerState } from "./protocol";

/**
 * 패시브 배경 연출: 패시브 상태가 켜진 쪽 필드 뒤에 그 상태의 배경 이미지를 깐다.
 * (예: 리타가 어쌔신을 축복하면 리타 쪽 필드에 어쌔신 배경)
 *
 * 이미지는 play/public/backdrops/<slug>.webp. 검은 배경 위에 빛으로 그린 그림이라
 * 화면에서는 screen 합성으로 검은 부분이 사라진다. 프롬프트와 파일 목록은
 * docs/PASSIVE_BACKDROPS.md, 원본 → webp 변환은 scripts/build_backdrops.py.
 * 이미지가 아직 없으면 아무것도 보이지 않는다(다음 후보를 시도한 뒤 숨긴다).
 */

interface BackdropRule {
  /** passive_state의 키. 캐릭터가 아니라 상태로 고르므로 상대에게 거는 상태(부쿠키의 서리)도 된다. */
  key: string;
  slug: string;
  /** flag: 상태가 켜졌을 때. count: 카운터가 1 이상일 때, full개에서 가장 진하게. */
  mode: "flag" | "count";
  full?: number;
}

/** 위에 있을수록 먼저 고른다(조화 > 음·양, 위압 > 하울링). */
const RULES: BackdropRule[] = [
  { key: "harmony", slug: "tao_harmony", mode: "flag" },
  { key: "yin", slug: "tao_yin", mode: "flag" },
  { key: "yang", slug: "tao_yang", mode: "flag" },
  { key: "guardian", slug: "rita_guardian", mode: "flag" },
  { key: "assassin", slug: "rita_assassin", mode: "flag" },
  { key: "paladin", slug: "rita_paladin", mode: "flag" },
  { key: "charge", slug: "root_charge", mode: "flag" },
  { key: "advance_notice", slug: "kiss_notice", mode: "flag" },
  { key: "disaster_one", slug: "yohan_disaster_one", mode: "flag" },
  { key: "over_limit", slug: "nia_over_limit", mode: "flag" },
  { key: "intimidation", slug: "wolf_intimidation", mode: "flag" },
  { key: "dark_night", slug: "rev_dark_night", mode: "flag" },
  { key: "down_stance", slug: "delphi_down_stance", mode: "flag" },
  { key: "blue_flame", slug: "muyoung_blue_flame", mode: "flag" },
  { key: "high_tension", slug: "minyeong_high_tension", mode: "flag" },
  { key: "zero_suit", slug: "finf_zero_suit", mode: "flag" },
  { key: "frost", slug: "bukuki_frost", mode: "flag" },
  { key: "ember", slug: "rin_ember", mode: "count", full: 9 },
  { key: "howling", slug: "wolf_howling", mode: "count", full: 5 },
  { key: "hidden_bond", slug: "viola_hidden_bond", mode: "count", full: 3 },
  { key: "spider_token", slug: "jezebel_spider", mode: "count", full: 8 },
];

/**
 * 켜고 꺼지는 패시브 상태가 없는 캐릭터: 그 캐릭터면 늘 옅게 깐다(키는 캐릭터 이름, 대문자로 비교).
 * 이오몽(상태 없음), 키메라(브레이크 수만 셈), CMYK(잼 데이 세트는 상태로 노출되지 않음).
 */
const CHARACTER_AMBIENT: Record<string, string> = {
  "이오몽": "iomong",
  "키메라": "chimera",
  CMYK: "cmyk_jam_day",
};
const AMBIENT_STRENGTH = 0.6;

/** 리타의 레기온이 둘 이상 켜졌을 때(빛의 루멘): 세 레기온을 함께 그린 배경. 없으면 첫 레기온. */
const LEGIONS = ["guardian", "assassin", "paladin"];

const ON = new Set<unknown>([true, "true", "on", "ON"]);

export interface Backdrop {
  /** 바뀌면 새 배경으로 교차한다 */
  id: string;
  /** 앞에서부터 시도할 이미지 이름 */
  slugs: string[];
  /** 0~1 진하기 */
  strength: number;
}

function entryOf(player: PlayerState, key: string): Record<string, unknown> | undefined {
  const entry = player.passive_state?.[key];
  return entry && typeof entry === "object" ? (entry as Record<string, unknown>) : undefined;
}

function countOf(entry: Record<string, unknown>): number {
  const raw = typeof entry.count === "number" ? entry.count : entry.value;
  const value = Number(raw);
  return Number.isFinite(value) ? value : 0;
}

export function backdropFor(player: PlayerState): Backdrop | null {
  const legions = LEGIONS.filter((key) => ON.has(entryOf(player, key)?.value));
  if (legions.length > 1) {
    return { id: "rita_trinity", slugs: ["rita_trinity", `rita_${legions[0]}`], strength: 1 };
  }
  for (const rule of RULES) {
    const entry = entryOf(player, rule.key);
    if (!entry) continue;
    if (rule.mode === "flag") {
      if (ON.has(entry.value)) return { id: rule.slug, slugs: [rule.slug], strength: 1 };
      continue;
    }
    const count = countOf(entry);
    if (count <= 0) continue;
    const full = rule.full ?? 1;
    return { id: rule.slug, slugs: [rule.slug], strength: Math.min(1, 0.4 + (0.6 * count) / full) };
  }
  const ambient = CHARACTER_AMBIENT[String(player.character?.name ?? "").trim().toUpperCase()];
  return ambient ? { id: ambient, slugs: [ambient], strength: AMBIENT_STRENGTH } : null;
}

/**
 * 세로 화면(휴대폰 세로) 전용 그림을 따로 만든 것. 이름은 <이름>_tall.
 * 없으면 넓은 그림을 잘리지 않게 줄여서 쓰므로 필수가 아니다. 넓은 그림이 세로에서 어색할 때만 만들어 여기에 적는다.
 * (목록으로 두는 이유: 없는 파일을 매번 요청해 404를 내지 않으려고)
 */
export const TALL_VARIANTS = new Set<string>([]);

/**
 * 꽉 채울 때(가로 화면) 위아래 중 어디를 남길지. 기본은 가운데.
 * 리타 레기온은 인물이 그림 높이를 다 쓰므로 머리 쪽을 남긴다.
 */
export const FOCUS: Record<string, string> = {
  rita_guardian: "center 22%",
  rita_assassin: "center 30%",
  rita_paladin: "center 18%",
  rita_trinity: "center 25%",
};

export function backdropUrl(slug: string): string {
  return `${import.meta.env.BASE_URL}backdrops/${slug}.webp`;
}

const STORAGE_KEY = "lumen-play-backdrops";

function storedEnabled(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== "0";
  } catch {
    return true;
  }
}

interface BackdropSettings {
  enabled: boolean;
  setEnabled: (enabled: boolean) => void;
}

/** 메뉴의 「패시브 배경 연출」 켜기·끄기. 기본은 켬, 이 기기에 저장한다. */
export const useBackdropSettings = create<BackdropSettings>((set) => ({
  enabled: storedEnabled(),
  setEnabled: (enabled) => {
    try {
      localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
    } catch {
      /* 저장 못 해도 이번 접속에는 적용된다 */
    }
    set({ enabled });
  },
}));
