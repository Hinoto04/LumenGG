import type { Language } from "./types";

/**
 * 고를 수 있는(열린) 꾸미기 하나. 열지 못한 것은 오지 않고 업적의 보상으로만 보인다.
 * 서버: LumenGG/common/customization.py. 모양(background·border·ink·image)은 서버가 정한 값이다.
 */
export interface CosmeticChoice {
  key: string;
  name: string;
  background?: string;
  /** 슬리브 테두리색 */
  border?: string;
  /** 슬리브 무늬 글자색. 비어 있으면 글자를 그리지 않는다(기본 슬리브는 배경도 비어 있다). */
  ink?: string;
  /** 초상 테두리 그림의 주소 */
  image?: string;
}

/** 꾸미기 화면의 칸 하나. 서버가 보내는 순서대로 그리므로 새 꾸미기가 생겨도 앱을 고치지 않는다. */
export type CosmeticField = {
  field: string;
  title: string;
  note: string;
  options: CosmeticChoice[];
} & (
  | { type: "select"; value: string }
  | { type: "swatches"; value: string; shape: "wide" | "face" | "card" }
  | {
      type: "characters";
      value: Record<string, string>;
      characters: { id: number; name: string; icon: string; tilted: boolean }[];
    }
);

export interface Reward extends CosmeticChoice {
  /** title(칭호)은 글자뿐이라 그림이 없다 */
  kind: "panel" | "board" | "frame" | "sleeve" | "title";
  kind_label: string;
}

export interface Achievement {
  key: string;
  name: string;
  description: string;
  goal: number;
  value: number;
  percent: number;
  /** 모든 단계를 이뤘는지 */
  earned: boolean;
  /** 마지막으로 이룬 날(YYYY-MM-DD) */
  earned_at: string | null;
  /** 이룬 단계 수와 전체 단계 수 */
  stage: number;
  stage_count: number;
  stages: { number: number; goal: number; earned: boolean; rewards: Reward[] }[];
  /** 지금 도전하는(모두 이뤘으면 마지막) 단계의 보상 */
  rewards: Reward[];
  /** 이룬 단계(없으면 첫 단계)까지 달성한 유저의 비율. "12.5%" */
  ratio_text: string;
}

/** 업적 묶음. 제목·설명도 서버가 보내므로 새 묶음이 생겨도 앱을 고치지 않는다. */
export interface AchievementGroup {
  key: string;
  title: string;
  note: string;
  /** 단계마다 하나로 센 수. 이룬 것만 보이는 묶음(히든·비전서)은 전체 수가 null이다. */
  earned: number;
  total: number | null;
  rows: Achievement[];
}

export interface JoinedTournament {
  tournament_id: number | null;
  url: string;
  name: string;
  date: string;
  result: string;
  record: { wins: number; draws: number; losses: number } | null;
  decks: { name: string; character: string }[];
}

export interface HostedTournament {
  tournament_id: number;
  name: string;
  date: string;
  status: string;
  participants: number;
}

/** 저장할 값. 칸의 이름(CosmeticField.field) → 고른 것. character_id는 선호 캐릭터다. */
export type ProfileSelection = { character_id: number | null } & Record<
  string,
  string | number | null | Record<string, string>
>;

export interface ProfileData {
  username: string;
  nickname?: string;
  selected: { character_id: number | null };
  form: CosmeticField[];
  characters: { id: number; name: string; icon: string }[];
  achievement_groups: AchievementGroup[];
  tournaments: {
    joined_count: number;
    joined: JoinedTournament[];
    hosted_count: number;
    hosted: HostedTournament[];
  };
}

export interface UnlockNotices {
  unlocks: Pick<Achievement, "key" | "name" | "description" | "rewards">[];
  labels: { title: string; customize: string; close: string };
}

export const profilePath = (language: Language) =>
  `/profile?language=${language}`;
export const unlocksPath = (language: Language) =>
  `/unlocks?language=${language}`;

/** 서버에 저장되어 있는 선택 */
export function savedSelection(data: ProfileData): ProfileSelection {
  return {
    ...Object.fromEntries(data.form.map((item) => [item.field, item.value])),
    character_id: data.selected.character_id,
  };
}

/** 캐릭터별 슬리브처럼 묶음인 값은 순서와 빈 값을 무시하고 견준다. */
function comparable(value: unknown): string {
  if (!value || typeof value !== "object") return JSON.stringify(value ?? null);
  return JSON.stringify(
    Object.entries(value)
      .filter(([, item]) => item)
      .sort(([a], [b]) => a.localeCompare(b)),
  );
}

export function sameSelection(a: ProfileSelection, b: ProfileSelection) {
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].every(
    (key) => comparable(a[key]) === comparable(b[key]),
  );
}

/** 참가 기록 한 줄의 설명: 날짜 · 전적 · 덱 */
export function joinedSummary(row: JoinedTournament) {
  return [
    row.date,
    row.record &&
      `${row.record.wins}-${row.record.draws}-${row.record.losses}`,
    ...row.decks.map((deck) => `${deck.character} ${deck.name}`),
  ]
    .filter(Boolean)
    .join(" · ");
}
