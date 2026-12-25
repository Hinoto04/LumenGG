import { create } from "zustand";
import type { PlayerState, Side } from "./protocol";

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

/** 위에 있을수록 먼저 고른다(조화 > 음·양). 울프(하울링·위압)는 그림 대신 WolfScene이 그린다. */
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
  { key: "dark_night", slug: "rev_dark_night", mode: "flag" },
  { key: "down_stance", slug: "delphi_down_stance", mode: "flag" },
  { key: "blue_flame", slug: "muyoung_blue_flame", mode: "flag" },
  { key: "high_tension", slug: "minyeong_high_tension", mode: "flag" },
  { key: "zero_suit", slug: "finf_zero_suit", mode: "flag" },
  { key: "frost", slug: "bukuki_frost", mode: "flag" },
  { key: "ember", slug: "rin_ember", mode: "count", full: 9 },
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

/**
 * 루멘 존에 놓여 있는 동안 까는 배경(패시브 상태보다 먼저 본다). 특성 무효(매혹)와 상관없이 남는다.
 * 팜므파탈은 그림을 아직 만들지 않았으면 은연 그림을 진하게 대신 쓴다.
 */
const LUMEN_CARD_RULES: { code: string; slugs: string[] }[] = [
  { code: "CB01-AT-020", slugs: ["viola_femme_fatale", "viola_hidden_bond"] },
];

/** 매혹(AWL-SP-003): 루멘 존에 있는 동안 서로의 특성(패시브)이 무효가 된다 */
const CHARM_CODE = "AWL-SP-003";

function hasLumenCard(player: PlayerState | undefined, code: string): boolean {
  return !!player?.zones.lumen?.some((card) => !card.hidden && String(card.code ?? "").toUpperCase() === code);
}

/** 어느 쪽이든 매혹이 루멘 존에 있으면 양쪽 특성이 무효 */
export function traitsNegated(players: Partial<Record<string, PlayerState>>): boolean {
  return Object.values(players).some((player) => hasLumenCard(player, CHARM_CODE));
}

/**
 * 팜므파탈(CB01-AT-020)이 루멘 존에 있으면, 다음 리커버리 페이즈에 소모될 은연 카운터 수.
 * 팜므파탈 1개, 자기 루멘 존에 매혹도 있으면 1개 더. 팜므파탈이 없으면 0(깜박이지 않는다).
 */
export function bondDue(player: PlayerState): number {
  if (!hasLumenCard(player, "CB01-AT-020")) return 0;
  return 1 + (hasLumenCard(player, CHARM_CODE) ? 1 : 0);
}

/** 타오 음양 마크(PassiveBackdrop의 TaoMarks): 조화 > 음·양. 셋 다 아니면 null */
export type TaoMode = "yin" | "yang" | "harmony";
export function taoMode(player: PlayerState): TaoMode | null {
  for (const key of ["harmony", "yin", "yang"] as const) {
    if (ON.has(entryOf(player, key)?.value)) return key;
  }
  return null;
}

/**
 * 울프 장면(PassiveBackdrop의 WolfScene): 하울링 카운터는 상흔으로 세고, 위압·처형의 밤이면 달이 뜬 밤이 된다.
 * 하울링·위압 둘 다 passive_state에 없으면(울프가 아니면) null.
 */
export interface WolfState {
  howling: number;
  night: "blue" | "red" | null;
  /** 위압이 켜졌을 때만 보름달을 띄운다(처형의 밤 단독이면 붉은 밤하늘만 표시). */
  moon: boolean;
}
export function wolfState(player: PlayerState, side: Side, turn: number, nights: Partial<Record<Side, number>>): WolfState | null {
  const howling = entryOf(player, "howling");
  const intimidation = entryOf(player, "intimidation");
  if (!howling && !intimidation) return null;
  const execution = nights[side] === turn;
  const hasIntimidation = ON.has(intimidation?.value);
  return {
    howling: howling ? Math.max(0, Math.min(5, countOf(howling))) : 0,
    night: execution ? "red" : hasIntimidation ? "blue" : null,
    moon: hasIntimidation,
  };
}

/**
 * 처형의 밤(DFR-AT-019 ①)은 상태가 아니라 「이번 턴 종료 시까지」 걸리는 효과라 상태에 남지 않는다.
 * 효과가 발동한 턴을 기억해 두고, 그 턴 동안 배경을 붉은 밤으로 둔다.
 * finale: 그 효과로 특수 승리했을 때 달이 크게 타오르는 연출(쪽).
 */
interface ExecutionNight {
  nights: Partial<Record<Side, number>>;
  finale: Side | null;
  mark: (side: Side, turn: number) => void;
  setFinale: (side: Side | null) => void;
}
export const useExecutionNight = create<ExecutionNight>((set) => ({
  nights: {},
  finale: null,
  mark: (side, turn) => set((state) => ({ nights: { ...state.nights, [side]: turn } })),
  setFinale: (finale) => set({ finale }),
}));

/** 특성이 무효인 동안 패시브 배경 진하기에 곱하는 값 */
const NEGATED_STRENGTH = 0.3;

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

/** 켜고 꺼지는 패시브 상태가 켜져 있는가 */
export function stateOn(player: PlayerState, key: string): boolean {
  return ON.has(entryOf(player, key)?.value);
}

function countOf(entry: Record<string, unknown>): number {
  const raw = typeof entry.count === "number" ? entry.count : entry.value;
  const value = Number(raw);
  return Number.isFinite(value) ? value : 0;
}

export function backdropFor(player: PlayerState, negated = false): Backdrop | null {
  for (const rule of LUMEN_CARD_RULES) {
    if (hasLumenCard(player, rule.code)) return { id: rule.slugs[0], slugs: rule.slugs, strength: 1 };
  }
  const passive = passiveBackdrop(player);
  return passive && negated ? { ...passive, strength: passive.strength * NEGATED_STRENGTH } : passive;
}

function passiveBackdrop(player: PlayerState): Backdrop | null {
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

/** 메뉴의 「대전판·패시브 배경」 켜기·끄기. 기본은 켬, 이 기기에 저장한다. */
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
