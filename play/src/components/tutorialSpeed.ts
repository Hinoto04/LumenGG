import { t } from "../i18n";
import type { LegalAction } from "../protocol";
import { usePlay } from "../store";

/** 튜토리얼에서 이번 단계와 다른 속도를 골랐으면 알려 주고 true(보내지 않는다). */
export function wrongTutorialSpeed(action: LegalAction): boolean {
  if (action.tutorial_speed == null) return false;
  usePlay.getState().flash(t("이번에는 {speed}속도를 골라 보세요.", { speed: action.tutorial_speed }));
  return true;
}
