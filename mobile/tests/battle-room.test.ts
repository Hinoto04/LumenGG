import assert from "node:assert/strict";
import { test } from "node:test";
import {
  MATCH_FORMATS,
  battleTab,
  createdAgo,
  isMatchFormat,
  matchFormatLabel,
  matchFormatsLabel,
  mySeat,
  normalizeRoomCode,
  publicRoomRules,
  roomOptionsText,
  roomOutcome,
  savedFormats,
  seatDeckText,
  toggleFormat,
  type PublicRoom,
  type RoomSeat,
  type RoomView,
} from "../src/battle-room";

test("저장한 대전 메뉴를 읽고, 모르는 값이면 AI와 대전으로 연다", () => {
  assert.deepEqual(["ai", "room", "quick", "practice"].map(battleTab), ["ai", "room", "quick", "practice"]);
  assert.deepEqual([null, undefined, "bogus", 3].map(battleTab), ["ai", "ai", "ai", "ai"]);
});

const seat = (over: Partial<RoomSeat> = {}): RoomSeat => ({ present: true, name: "p", deck: null, ready: false, me: false, ...over });

const room = (over: Partial<RoomView> = {}): RoomView => ({
  code: "ABC234",
  kind: "room",
  status: "waiting",
  options: { mode: "automatic", ready_timeout_seconds: 30, effect_timeout_seconds: 60 },
  seat: "guest",
  seats: { host: seat(), guest: seat({ me: true, name: "me" }) },
  error: "",
  ...over,
});

test("room codes are cleaned up while typing", () => {
  assert.equal(normalizeRoomCode(" abc-23 4x "), "ABC234X");
  assert.equal(normalizeRoomCode("abcdefghijk"), "ABCDEFGH");
});

test("my seat follows the seat the server gave this device", () => {
  assert.equal(mySeat(room()).name, "me");
  assert.equal(mySeat(room({ seat: "host" })).name, "p");
});

test("room options summary", () => {
  assert.equal(roomOptionsText({ mode: "automatic", ready_timeout_seconds: 30, effect_timeout_seconds: 0 }), "자동 판정 · 레디 30초 · 효과 선택 제한 없음");
  assert.equal(roomOptionsText({ mode: "manual" }), "수동(샌드박스)");
});

test("the opponent's deck shows only its character", () => {
  assert.equal(seatDeckText(seat({ present: false })), "상대를 기다리는 중…");
  assert.equal(seatDeckText(seat()), "덱을 고르는 중");
  assert.equal(seatDeckText(seat({ deck: { character: "루나" } })), "루나 덱");
  assert.equal(seatDeckText(seat({ me: true, deck: { character: "루나", id: 1, name: "내 덱" } })), "루나 · 내 덱");
});

test("a started room opens my seat, a closed one ends the wait", () => {
  assert.deepEqual(roomOutcome(room()), { kind: "wait" });
  assert.deepEqual(roomOutcome(room({ status: "started" })), { kind: "wait" });
  assert.deepEqual(roomOutcome(room({ status: "started", play_url: "https://x/battlelog/play/?seat=p2" })), {
    kind: "play",
    url: "https://x/battlelog/play/?seat=p2",
  });
  assert.deepEqual(roomOutcome(room({ status: "closed" })), { kind: "closed" });
});

test("quick match formats match the server and older rooms read as endless", () => {
  assert.deepEqual(MATCH_FORMATS.map((item) => item.key), ["single", "bo3", "endless"]);
  assert.ok(isMatchFormat("bo3"));
  assert.ok(!isMatchFormat("bo5"));
  assert.ok(!isMatchFormat(null));
  assert.equal(matchFormatLabel("bo3"), "매치(3판 2선승)");
  assert.equal(matchFormatLabel("single"), "단판");
  // 방식을 모르는 예전 방은 서버 기본값(무한)으로 보여 준다.
  assert.equal(matchFormatLabel(undefined), "무한");
});

test("several quick match formats can be chosen and at least one stays on", () => {
  assert.deepEqual(toggleFormat(["single"], "endless"), ["single", "endless"]);
  assert.deepEqual(toggleFormat(["endless", "single"], "bo3"), ["single", "bo3", "endless"]);
  assert.deepEqual(toggleFormat(["single", "bo3"], "single"), ["bo3"]);
  // 마지막 하나는 끌 수 없다.
  assert.deepEqual(toggleFormat(["bo3"], "bo3"), ["bo3"]);
  assert.equal(matchFormatsLabel(["single", "endless"]), "단판 / 무한");
  assert.equal(matchFormatsLabel(["single", "bo3", "endless"]), "모든 방식");
  // 예전 버전이 저장한 방식 하나도 읽는다.
  assert.deepEqual(savedFormats("bo3"), ["bo3"]);
  assert.deepEqual(savedFormats(["endless", "bo5", "single"]), ["single", "endless"]);
  assert.equal(savedFormats([]), null);
  assert.equal(savedFormats(null), null);
});

test("공개 방 줄: 규칙 요약에 정해진 진행 방식을 붙인다", () => {
  const row: PublicRoom = {
    code: "ABC234", host_name: "호스트", character: "루트", host_ready: false, mode: "automatic",
    ready_timeout_seconds: 10, effect_timeout_seconds: 0, format: null, created_at: "2026-12-09T00:00:00Z", mine: false,
  };
  assert.equal(publicRoomRules(row), "자동 판정 · 레디 10초 · 효과 선택 제한 없음");
  assert.equal(publicRoomRules({ ...row, format: "bo3" }), "자동 판정 · 레디 10초 · 효과 선택 제한 없음 · 매치(3판 2선승)");
  assert.equal(publicRoomRules({ ...row, mode: "manual" }), "수동(샌드박스)");
});

test("공개 방을 만든 지 얼마나 됐는지 보여 준다", () => {
  const made = Date.parse("2026-12-09T00:00:00Z");
  assert.deepEqual(createdAgo("2026-12-09T00:00:00Z", made + 30_000), { key: "방금", n: 0 });
  assert.deepEqual(createdAgo("2026-12-09T00:00:00Z", made + 5 * 60_000), { key: "{n}분 전", n: 5 });
  assert.deepEqual(createdAgo("2026-12-09T00:00:00Z", made + 125 * 60_000), { key: "{n}시간 전", n: 2 });
  // 기기 시계가 조금 느려도 음수로 보이지 않는다.
  assert.deepEqual(createdAgo("2026-12-09T00:00:00Z", made - 10_000), { key: "방금", n: 0 });
  assert.equal(createdAgo("nope", made), null);
});
