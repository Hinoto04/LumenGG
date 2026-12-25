import { create } from "zustand";
import type { Rgb } from "../anim/art";

/**
 * 대전 연출 스타일 전환.
 * - classic(기본값): 기존 연출(원본 셰이더·크기·색·컷인·그림)을 그대로 유지한다.
 * - refined(신규): 원작 카드 프레임·2D 격투 TCG 톤에 맞춘 절제된 색감·셰이더·기호 분리·컷인·개선 그림.
 */
export type FxStyle = "classic" | "refined";

const STORAGE_KEY = "lumengg-fx-style-v1";
const FLASH_STORAGE_KEY = "lumengg-fx-flash-v1";
const DEFAULT_STYLE: FxStyle = "classic";
const DEFAULT_FLASH = 1;

function parseStyle(value: unknown): FxStyle | null {
  return value === "classic" || value === "refined" ? value : null;
}

function clampFlash(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_FLASH;
  return Math.max(0, Math.min(1, Math.round(value * 100) / 100));
}

function readQueryOverride(): FxStyle | null {
  if (typeof location === "undefined") return null;
  return parseStyle(new URLSearchParams(location.search).get("fx"));
}

function readStored(): FxStyle {
  if (typeof localStorage === "undefined") return DEFAULT_STYLE;
  try {
    return parseStyle(localStorage.getItem(STORAGE_KEY)) ?? DEFAULT_STYLE;
  } catch {
    return DEFAULT_STYLE;
  }
}

function readStoredFlash(): number {
  if (typeof localStorage === "undefined") return DEFAULT_FLASH;
  try {
    const raw = localStorage.getItem(FLASH_STORAGE_KEY);
    if (raw == null) return DEFAULT_FLASH;
    return clampFlash(Number(raw));
  } catch {
    return DEFAULT_FLASH;
  }
}

function applyDom(style: FxStyle) {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.fxStyle = style;
  }
}

function applyFlashDom(flash: number) {
  if (typeof document !== "undefined") {
    document.documentElement.style.setProperty("--fx-flash", String(flash));
    document.documentElement.dataset.fxFlash = flash <= 0 ? "off" : "on";
  }
}

const initialStyle = readQueryOverride() ?? readStored();
const initialFlash = readStoredFlash();
applyDom(initialStyle);
applyFlashDom(initialFlash);

interface FxStyleStore {
  style: FxStyle;
  flash: number;
  setStyle: (style: FxStyle) => void;
  setFlash: (flash: number) => void;
}

export const useFxStyle = create<FxStyleStore>((set) => ({
  style: initialStyle,
  flash: initialFlash,
  setStyle: (style) => {
    applyDom(style);
    try {
      localStorage.setItem(STORAGE_KEY, style);
    } catch {
      /* 저장 불가 환경에서는 메모리에서만 유지한다 */
    }
    set({ style });
  },
  setFlash: (value) => {
    const flash = clampFlash(value);
    applyFlashDom(flash);
    try {
      localStorage.setItem(FLASH_STORAGE_KEY, String(flash));
    } catch {
      /* 저장 불가 환경에서는 메모리에서만 유지한다 */
    }
    set({ flash });
  },
}));

/** 지금 적용된 연출 스타일(비React 모듈용) */
export function getFxStyle(): FxStyle {
  return useFxStyle.getState().style;
}

/** 화면 섬광 세기 배율(0=끔, 1=기본) */
export function getFxFlash(): number {
  return useFxStyle.getState().flash;
}

export function isRefinedFx(): boolean {
  return getFxStyle() === "refined";
}

/**
 * 신규 스타일용 캐릭터 테마 색(과채도 형광 완화 + DB·카드 일러스트·배경과의 불일치 수정).
 * 키는 fx/packs/<slug>.ts의 캐릭터 이름이다.
 */
export const REFINED_THEMES: Record<string, { hue: number; color: Rgb }> = {
  "부쿠키": { hue: 196, color: [128, 204, 238] },
  "키메라": { hue: 352, color: [216, 72, 92] },
  CMYK: { hue: 322, color: [228, 96, 178] },
  "델피": { hue: 196, color: [92, 196, 228] },
  "핀프": { hue: 72, color: [164, 186, 108] },
  "이오몽": { hue: 222, color: [186, 198, 232] },
  "이제벨": { hue: 348, color: [204, 58, 92] },
  "키스": { hue: 40, color: [232, 184, 86] },
  "미녕이": { hue: 245, color: [188, 182, 232] },
  "무영": { hue: 205, color: [92, 168, 224] },
  "니아": { hue: 147, color: [85, 201, 138] },
  "레브": { hue: 270, color: [158, 108, 222] },
  "린": { hue: 16, color: [232, 112, 58] },
  "리타": { hue: 44, color: [234, 202, 116] },
  "루트": { hue: 210, color: [118, 178, 232] },
  "세츠메이": { hue: 95, color: [136, 198, 102] },
  "타오": { hue: 330, color: [232, 152, 202] },
  "비올라": { hue: 282, color: [192, 116, 228] },
  "울프": { hue: 216, color: [122, 168, 228] },
  "요한": { hue: 40, color: [224, 190, 122] },
};

/** 신규 스타일에서 과채도 원색 RGB(인라인 지정 포함)를 보드 톤에 맞게 부드럽게 가다듬는다 */
export function refineColor(color: Rgb): Rgb {
  const [r, g, b] = color;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const span = max - min;
  if (span < 40) return color;
  const avg = (r + g + b) / 3;
  // 채도가 극단적으로 높은 색만 18~24% 정도 차분하게 당긴다
  const sat = max > 0 ? span / max : 0;
  const mix = sat > 0.72 ? Math.min(0.24, (sat - 0.52) * 0.48) : 0.08;
  return [
    Math.round(r + (avg - r) * mix),
    Math.round(g + (avg - g) * mix),
    Math.round(b + (avg - b) * mix),
  ];
}

/** play/public/effects/refined/fx_<name>.webp 에 새 스타일 그림이 있는 이름 목록 */
export const REFINED_ART = new Set<string>(["bird", "cat", "dragon", "eye", "fist", "mech", "pan", "rabbit", "skull", "spider"]);

/** 신규 스타일에서 특정 카드의 인라인 강조 색을 정확히 보정(루트 올 인 차지: 붉은 번개) */
export function refinedCardTint(cardCode: string | null | undefined, color: Rgb): Rgb {
  if (cardCode?.toUpperCase() === "AWL-SP-001") return [234, 72, 72];
  return refineColor(color);
}

/** UI·상태 기호(신규 스타일에서 크기와 투명도를 더 깔끔하게) */
const ICON_NAMES = new Set([
  "chevron", "fast", "combo", "swap", "plus", "lock", "chain",
  "dial", "reticle", "hourglass", "rewind", "card", "eye", "star5", "gear",
]);

/** 직역 소품·생물(신규 스타일에서 카드 일러스트를 덜 가리도록 축소) */
const PROP_NAMES = new Set([
  "bird", "cat", "dragon", "drum", "lantern", "mech", "note", "pan",
  "rabbit", "rose", "skull", "snake", "spider", "staff", "butterfly",
]);

/** 신규 스타일에서 그림 이름별 크기·투명도 절제 배율(타이밍은 바꾸지 않는다) */
export function refinedArtAdjust(name: string, hasTo: boolean): { size: number; alpha: number } {
  if (hasTo) return { size: 0.94, alpha: 0.96 };
  if (ICON_NAMES.has(name)) return { size: 0.78, alpha: 0.96 };
  if (PROP_NAMES.has(name)) return { size: 0.78, alpha: 0.94 };
  if (name === "lines") return { size: 0.76, alpha: 0.72 };
  if (name === "smoke") return { size: 0.8, alpha: 0.72 };
  if (name === "cut") return { size: 0.9, alpha: 0.98 };
  return { size: 0.83, alpha: 0.92 };
}

/** 현재 스타일에 맞는 빛 그림 URL */
export function styledArtUrl(name: string, baseUrl: (slug: string) => string): string {
  return isRefinedFx() && REFINED_ART.has(name) ? baseUrl(`refined/fx_${name}`) : baseUrl(`fx_${name}`);
}

export function rgbToHex(color: Rgb): string {
  return `#${color.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("")}`;
}
