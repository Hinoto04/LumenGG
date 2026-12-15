import { test } from "node:test";
import assert from "node:assert/strict";
import {
  legacyOverview,
  participantText,
  pendingTables,
  recordText,
  resultProblem,
  roundStartBody,
  roundTimeOver,
  runningRound,
  type OverviewMatch,
  type OverviewRound,
} from "../src/tournament-model";
import type { TournamentDetail } from "../src/tournaments";

const match = (
  id: number,
  fields: Partial<OverviewMatch> = {},
): OverviewMatch => ({
  id,
  table: `T${id}`,
  status: "pending",
  is_bye: false,
  players: {
    p1: { id: 1, name: "A", is_ai: false },
    p2: { id: 2, name: "B", is_ai: false },
  },
  score: { p1: 0, p2: 0 },
  winner: "",
  reported_at: null,
  can_report: false,
  ...fields,
});
const round = (
  id: number,
  status: string,
  matches: OverviewMatch[] = [],
): OverviewRound => ({
  id,
  number: id,
  stage: "swiss",
  status,
  set_count: 1,
  duration_minutes: 30,
  started_at: "2026-12-15T10:00:00+09:00",
  ends_at: "2026-12-15T10:30:00+09:00",
  ended_at: null,
  points: { win: 3, draw: 1, loss: 0 },
  matches,
});

test("진행 중 라운드와 남은 테이블(BYE·입력 완료 제외)", () => {
  const current = round(2, "running", [
    match(1),
    match(2, { status: "reported" }),
    match(3, {
      is_bye: true,
      players: { p1: { id: 3, name: "C", is_ai: false }, p2: null },
    }),
  ]);
  assert.equal(
    runningRound({ rounds: [current, round(1, "finished")] })?.id,
    2,
  );
  assert.equal(runningRound({ rounds: [round(1, "finished")] }), null);
  assert.equal(pendingTables(current), 1);
  assert.equal(
    roundTimeOver(current, Date.parse("2026-12-15T10:29:00+09:00")),
    false,
  );
  assert.equal(
    roundTimeOver(current, Date.parse("2026-12-15T10:30:00+09:00")),
    true,
  );
});

test("결과 입력 검사는 서버 set_match_result와 같은 규칙을 쓴다", () => {
  assert.equal(resultProblem("p1", "2", "1", 3, true), "");
  assert.equal(
    resultProblem("p1", "1", "1", 3, true),
    "승자의 세트 점수가 더 높아야 합니다.",
  );
  assert.equal(resultProblem("p2", "0", "1", 1, true), "");
  assert.equal(resultProblem("", "1", "0", 1, true), "승자를 선택해주세요.");
  assert.equal(resultProblem("draw", "1", "1", 3, true), "");
  assert.equal(
    resultProblem("draw", "1", "0", 3, true),
    "무승부는 양쪽 세트 점수가 같아야 합니다.",
  );
  assert.equal(
    resultProblem("draw", "0", "0", 1, false),
    "토너먼트 라운드는 무승부를 입력할 수 없습니다.",
  );
  assert.equal(
    resultProblem("p1", "2", "0", 1, true),
    "세트 점수 합계는 1세트를 넘을 수 없습니다.",
  );
  assert.equal(
    resultProblem("p1", "-1", "0", 1, true),
    "점수는 0 이상의 정수로 입력해주세요.",
  );
});

test("라운드 시작 양식은 빈 칸을 빼고 숫자만 보낸다", () => {
  const empty = {
    duration_minutes: "",
    set_count: "",
    win_points: "",
    draw_points: "",
    loss_points: "",
  };
  assert.deepEqual(roundStartBody("swiss", empty), { stage: "swiss" });
  assert.deepEqual(
    roundStartBody("elimination", {
      ...empty,
      set_count: " 3 ",
      win_points: "0",
    }),
    {
      stage: "elimination",
      set_count: 3,
      win_points: 0,
    },
  );
  assert.equal(
    roundStartBody("swiss", { ...empty, duration_minutes: "30분" }),
    null,
  );
});

test("전적·참가 인원 문구", () => {
  assert.equal(
    recordText({ wins: 3, draws: 1, losses: 0, byes: 0 }),
    "3승 1무 0패",
  );
  assert.equal(
    recordText({ wins: 2, draws: 0, losses: 1, byes: 1 }),
    "2승 0무 1패 · BYE 1",
  );
  assert.equal(participantText(8, 16), "8 / 16명");
  assert.equal(participantText(8, null), "8명");
  assert.equal(participantText(null, 16), "");
});

test("예전 서버의 참가자 상세를 overview 모양으로 옮긴다", () => {
  const detail: TournamentDetail = {
    id: 7,
    name: "대회",
    status: "running",
    format: "swiss",
    event_date: "2026-12-15T10:00:00+09:00",
    venue: "온라인",
    participant_name: "앨리스",
    dropped: false,
    description: "안내",
    matches: [],
    decks: [{ id: 3, submission_id: 9, slot: 1, name: "덱" }],
  };
  const overview = legacyOverview(detail);
  assert.equal(overview.legacy, true);
  assert.equal(overview.joined, true);
  assert.equal(overview.me?.name, "앨리스");
  assert.deepEqual(
    overview.me?.decks.map((deck) => [
      deck.deck_id,
      deck.submission_id,
      deck.slot,
    ]),
    [[3, 9, 1]],
  );
  assert.equal(overview.registration.open, false);
  assert.equal(overview.operator, null);
});
