import { t } from "../i18n";
import type { RecordRow } from "./Replay";

/** 대전 기록의 결과 이름(로비 기록 목록과 리플레이가 함께 쓴다. 로비가 리플레이 코드를 받지 않도록 따로 둔다) */
export const RESULT_LABELS: Record<RecordRow["result"], string> = {
  win: t("승리"),
  loss: t("패배"),
  draw: t("무승부"),
  abandoned: t("중단"),
  playing: t("진행 중"),
};
