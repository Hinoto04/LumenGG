import { isButtonMode, type ButtonMode, type Side } from "./calculator-pad";

/** Device presentation only: never included in a battle action or session. */
export type CalculatorAppearance = {
  style: "illustrated" | "clean";
  brightness: number;
  /** 플레이어별 버튼 방식. null이면 아직 고르지 않아 처음 접속 때 묻는다. */
  buttons: Record<Side, ButtonMode | null>;
  /** 버튼 글자에서 00을 뺀다(500 → 5). */
  shortNumbers: boolean;
  sound: boolean;
};
export const appearanceKey = "lumengg-calculator-appearance-v1";
export const defaultAppearance: CalculatorAppearance = {
  style: "illustrated",
  brightness: 35,
  buttons: { p1: null, p2: null },
  shortNumbers: false,
  sound: true,
};
export function calculatorAppearance(value: unknown): CalculatorAppearance {
  const raw =
    value && typeof value === "object"
      ? (value as Record<string, unknown>)
      : {};
  const brightness =
    typeof raw.brightness === "number" && Number.isFinite(raw.brightness)
      ? Math.round(Math.max(0, Math.min(100, raw.brightness)))
      : defaultAppearance.brightness;
  // 예전에는 두 플레이어가 함께 쓰는 hpButtons 하나만 저장했다.
  const legacy = isButtonMode(raw.hpButtons) ? raw.hpButtons : null;
  const saved = raw.buttons && typeof raw.buttons === "object" ? (raw.buttons as Record<string, unknown>) : {};
  const mode = (side: Side) => (isButtonMode(saved[side]) ? saved[side] : legacy);
  return {
    style: raw.style === "clean" ? "clean" : "illustrated",
    brightness,
    buttons: { p1: mode("p1"), p2: mode("p2") },
    shortNumbers: raw.shortNumbers === true,
    sound: raw.sound !== false,
  };
}
