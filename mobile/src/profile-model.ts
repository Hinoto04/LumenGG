import type { Language } from "./types";

/**
 * 고를 수 있는(열린) 패널·슬리브. 열지 못한 것은 오지 않고 업적의 보상으로만 보인다.
 * 서버: LumenGG/mobile_api/profile.py. 모양(background·border·ink)은 서버가 정한 CSS 값이다.
 */
export interface CosmeticChoice {
  key: string;
  name: string;
  background: string;
  /** 슬리브 테두리색 */
  border?: string;
  /** 슬리브 무늬 글자색. 비어 있으면 글자를 그리지 않는다(기본 슬리브는 배경도 비어 있다). */
  ink?: string;
  /** 패널 강조색 */
  accent?: string;
}

export interface Reward {
  kind: "panel" | "sleeve";
  kind_label: string;
  key: string;
  name: string;
  background: string;
  border: string;
  ink: string;
}

export interface Achievement {
  key: string;
  name: string;
  description: string;
  goal: number;
  value: number;
  percent: number;
  earned: boolean;
  /** 달성한 날(YYYY-MM-DD) */
  earned_at: string | null;
  reward: Reward;
}

/** 업적 묶음. 제목·설명도 서버가 보내므로 새 묶음이 생겨도 앱을 고치지 않는다. */
export interface AchievementGroup {
  key: string;
  title: string;
  note: string;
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

export interface ProfileSelection {
  panel: string;
  sleeve: string;
  character_id: number | null;
}

export interface ProfileData {
  username: string;
  nickname?: string;
  selected: ProfileSelection;
  panels: CosmeticChoice[];
  sleeves: CosmeticChoice[];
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
  unlocks: Pick<Achievement, "key" | "name" | "description" | "reward">[];
  labels: { title: string; customize: string; close: string };
}

export const profilePath = (language: Language) =>
  `/profile?language=${language}`;
export const unlocksPath = (language: Language) =>
  `/unlocks?language=${language}`;

export function sameSelection(a: ProfileSelection, b: ProfileSelection) {
  return (
    a.panel === b.panel &&
    a.sleeve === b.sleeve &&
    a.character_id === b.character_id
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
