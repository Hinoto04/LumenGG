/** 전적·리플레이 목록의 필터와 문구. 네이티브 모듈 없이 테스트한다. */
import type { BattleRecord } from "./battle";

export type KindFilter = "" | "pvp" | "ai";
/** 공개 목록은 누구 시점이냐에 따라 결과가 달라져 결과 필터를 쓰지 않는다. */
export type ResultFilter = "" | "win" | "loss";

export const RECORD_KINDS: { key: KindFilter; label: string }[] = [
  { key: "", label: "전체" },
  { key: "pvp", label: "플레이어" },
  { key: "ai", label: "AI" },
];
export const RECORD_RESULT_FILTERS: { key: ResultFilter; label: string }[] = [
  { key: "", label: "모든 결과" },
  { key: "win", label: "승리" },
  { key: "loss", label: "패배" },
];
export const RECORD_RESULTS: Record<string, string> = {
  win: "승리",
  loss: "패배",
  draw: "무승부",
  abandoned: "중단",
  playing: "진행 중",
};

export function filterRecords<T extends Pick<BattleRecord, "kind" | "result">>(
  rows: T[],
  kind: KindFilter,
  result: ResultFilter,
): T[] {
  return rows.filter((row) => (!kind || row.kind === kind) && (!result || row.result === result));
}

/** 첫 줄 문구. 저장·공개 목록에서 제목을 붙인 리플레이는 두 플레이어 이름을 아랫줄(versus)로 내린다. */
export function recordHeading(
  row: Pick<BattleRecord, "me" | "opponent" | "title">,
  titled: boolean,
): { heading: string; versus: string } {
  if (!titled) return { heading: `vs ${row.opponent.name}`, versus: "" };
  const versus = `${row.me.name} vs ${row.opponent.name}`;
  return row.title ? { heading: row.title, versus } : { heading: versus, versus: "" };
}
