/**
 * 대회 둘러보기·상세(overview)의 응답 모양과 화면 규칙. 네이티브 모듈 없이 테스트한다.
 * 서버: LumenGG/mobile_api/tournament_ops.py (/tournaments/browse, /tournaments/<id>/overview …)
 */
import type { TournamentDetail, TournamentMatch } from "./tournaments";

export interface TournamentListItem {
  id: number;
  name: string;
  status: string;
  format: string;
  play_mode: string;
  event_date: string;
  venue: string;
  organizer: string;
  visibility: string;
  tags: string[];
  participant_count: number | null;
  max_players: number | null;
  joined: boolean;
  is_operator: boolean;
}

export interface SubmittedDeck {
  submission_id: number;
  slot: number;
  /** 볼 수 없는 덱이면 null */
  deck_id: number | null;
  name: string;
  character_id: number;
  /** 내 제출 덱이 대회용 복사본인지(예전 서버는 보내지 않는다) */
  is_copy?: boolean;
  /** 내 제출 덱의 공개 범위(예전 서버는 보내지 않는다) */
  visibility?: string;
  /** 끝난 대회라 공개 범위를 바꿀 수 있는지 */
  can_set_visibility?: boolean;
  validation: {
    is_valid?: boolean | null;
    issues?: { message: string; severity: string }[];
  };
}

export interface OverviewPlayer {
  id: number;
  name: string;
  is_ai: boolean;
}

export interface OverviewMatch {
  id: number;
  table: string;
  status: string;
  is_bye: boolean;
  /** 3·4위전(결승과 같은 라운드) */
  third_place?: boolean;
  players: { p1: OverviewPlayer; p2: OverviewPlayer | null };
  score: { p1: number; p2: number };
  winner: "" | "p1" | "p2" | "draw";
  reported_at: string | null;
  /** 지금 이 계정이 결과를 입력·수정할 수 있다(운영자, 또는 오프라인 대회의 미제출 내 경기). */
  can_report: boolean;
  /** 온라인 대회: 시뮬레이터 진행 상황 */
  online?: {
    game_number: number;
    wins: { p1: number; p2: number };
    over: boolean;
    preparing: boolean;
    expired: boolean;
  } | null;
  /** 운영자·온라인 대회: 웹 저지 화면 경로 */
  judge_url?: string;
}

export interface OverviewRound {
  id: number;
  number: number;
  stage: string;
  status: string;
  set_count: number;
  duration_minutes: number;
  started_at: string;
  ends_at: string;
  ended_at: string | null;
  points: { win: number; draw: number; loss: number };
  matches: OverviewMatch[];
}

export interface Standing {
  rank: number;
  participant_id: number;
  name: string;
  is_ai: boolean;
  is_me: boolean;
  points: number;
  wins: number;
  draws: number;
  losses: number;
  byes: number;
  tiebreaker: string;
  in_top_cut: boolean;
  decks: SubmittedDeck[];
}

export interface RoundForm {
  stages: { value: string; label: string }[];
  stage: string;
  duration_minutes: number | null;
  set_count: number | null;
  win_points: number | null;
  draw_points: number | null;
  loss_points: number | null;
}

export interface TournamentOverview extends TournamentListItem {
  description: string;
  settings: {
    elimination_mode: string;
    tiebreaker: string;
    swiss_round_count: number;
    top_cut_count: number;
    round_duration_minutes: number;
    round_set_count: number;
    later_round_label: string;
    later_round_set_count: number | null;
    points: { win: number; draw: number; loss: number };
    decklist_required_count: number;
    /** 온라인 대회 대전 제한 시간(초, 0은 제한 없음) */
    ready_timeout_seconds?: number;
    effect_timeout_seconds?: number;
    regulation: { id: number; name: string; version: string } | null;
  } | null;
  registration: {
    open: boolean;
    needs_join_code: boolean;
    decklist_required_count: number;
  };
  me: {
    participant_id: number;
    name: string;
    display_name: string;
    dropped: boolean;
    decks: SubmittedDeck[];
    can_edit: boolean;
    can_drop: boolean;
  } | null;
  my_matches: TournamentMatch[];
  standings: Standing[];
  /** 접수 중이라 다른 참가자를 가렸는지(옛 서버에는 없다). */
  participants_hidden?: boolean;
  rounds: OverviewRound[];
  winner: string;
  operator: {
    join_code: string;
    can_delete: boolean;
    can_start_round: boolean;
    can_finish: boolean;
    /** 끝난 대회의 제출 덱 수: 공개할 수 있는 덱, 안내 없이 내서 비공개로 남는 덱(예전 서버는 보내지 않는다) */
    submitted_decks?: { publishable: number; private: number } | null;
    /** 지금 더할 수 있는 3·4위전 대진(준결승 패자) */
    third_place?: { p1: OverviewPlayer; p2: OverviewPlayer } | null;
    /** 대회 시작 전에 내보낼 수 있는 참가자. 시작한 뒤에는 비어 있다. */
    kickable?: OverviewPlayer[];
    round_form: RoundForm;
    web_url: string;
  } | null;
  /** 앱이 예전 서버의 참가자 화면(/tournaments/<id>)으로 대신 채웠다. 순위·라운드·참가 신청이 없다. */
  legacy?: boolean;
}

export const formatLabels: Record<string, string> = {
  swiss: "스위스",
  elimination: "토너먼트",
  hybrid: "스위스 + 토너먼트",
};
export const stageLabels: Record<string, string> = {
  swiss: "스위스",
  elimination: "토너먼트",
};
export const tiebreakerLabels: Record<string, string> = {
  buchholz: "Buchholz",
  owm: "OWM%",
};
export const eliminationLabels: Record<string, string> = {
  single: "싱글 엘리미네이션",
  double: "더블 엘리미네이션",
};

/** 예전 서버(참가자 전용 상세)의 응답을 overview 모양으로 옮긴다. 참가한 대회만 열린다. */
export function legacyOverview(detail: TournamentDetail): TournamentOverview {
  return {
    id: detail.id,
    name: detail.name,
    status: detail.status,
    format: detail.format,
    play_mode: detail.matches.find((m) => m.play_mode)?.play_mode || "offline",
    event_date: detail.event_date,
    venue: detail.venue,
    organizer: "",
    visibility: "public",
    tags: [],
    participant_count: null,
    max_players: null,
    joined: !detail.dropped,
    is_operator: false,
    description: detail.description,
    settings: null,
    registration: {
      open: false,
      needs_join_code: false,
      decklist_required_count: detail.decks.length,
    },
    me: {
      participant_id: 0,
      name: detail.participant_name,
      display_name: "",
      dropped: detail.dropped,
      decks: detail.decks.map((deck) => ({
        submission_id: deck.submission_id,
        slot: deck.slot,
        deck_id: deck.id,
        name: deck.name,
        character_id: 0,
        validation: {},
      })),
      can_edit: false,
      can_drop: false,
    },
    my_matches: detail.matches,
    standings: [],
    rounds: [],
    winner: "",
    operator: null,
    legacy: true,
  };
}

/** 진행 중인 라운드(없으면 null). 라운드는 최신순으로 온다. */
export function runningRound(
  overview: Pick<TournamentOverview, "rounds">,
): OverviewRound | null {
  return overview.rounds.find((round) => round.status === "running") ?? null;
}

/** 라운드 시간이 지났는지(서든 데스는 이때부터 쓸 수 있다). */
export function roundTimeOver(
  round: Pick<OverviewRound, "ends_at">,
  now = Date.now(),
): boolean {
  return new Date(round.ends_at).getTime() <= now;
}

/** 진행 중 라운드에서 결과가 남은 테이블 수(BYE 제외). */
export function pendingTables(round: Pick<OverviewRound, "matches">): number {
  return round.matches.filter(
    (match) => !match.is_bye && match.status !== "reported",
  ).length;
}

/** 순위 한 줄의 전적 문구(예: "3승 1무 0패 · BYE 1"). */
export function recordText(
  row: Pick<Standing, "wins" | "draws" | "losses" | "byes">,
): string {
  return (
    `${row.wins}승 ${row.draws}무 ${row.losses}패` +
    (row.byes ? ` · BYE ${row.byes}` : "")
  );
}

/** 참가 인원 문구(예: "8 / 16명", 제한이 없으면 "8명"). */
export function participantText(
  count: number | null,
  max: number | null,
): string {
  if (count == null) return "";
  return max ? `${count} / ${max}명` : `${count}명`;
}

/** 결과 입력 검사: 정수 점수, 승자 선택, 승자 점수가 높고 무승부는 같으며 합계가 세트 수 이하. 문제가 없으면 "". */
export function resultProblem(
  winner: string,
  p1: string,
  p2: string,
  setCount: number,
  allowDraw: boolean,
): string {
  if (!/^\d+$/.test(p1) || !/^\d+$/.test(p2))
    return "점수는 0 이상의 정수로 입력해주세요.";
  const a = Number(p1),
    b = Number(p2);
  if (a + b > setCount)
    return `세트 점수 합계는 ${setCount}세트를 넘을 수 없습니다.`;
  if (!winner) return "승자를 선택해주세요.";
  if (winner === "draw") {
    if (!allowDraw) return "토너먼트 라운드는 무승부를 입력할 수 없습니다.";
    return a === b ? "" : "무승부는 양쪽 세트 점수가 같아야 합니다.";
  }
  if (winner === "p1" ? a <= b : b <= a)
    return "승자의 세트 점수가 더 높아야 합니다.";
  return "";
}

/** 라운드 시작 양식 입력(빈 칸은 보내지 않아 대회 설정을 쓴다). 숫자가 아니면 null. */
export function roundStartBody(
  stage: string,
  fields: Record<
    | "duration_minutes"
    | "set_count"
    | "win_points"
    | "draw_points"
    | "loss_points",
    string
  >,
): Record<string, string | number> | null {
  const body: Record<string, string | number> = { stage };
  for (const [key, value] of Object.entries(fields)) {
    const text = value.trim();
    if (!text) continue;
    if (!/^\d+$/.test(text)) return null;
    body[key] = Number(text);
  }
  return body;
}
