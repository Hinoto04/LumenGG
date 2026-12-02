import assert from "node:assert/strict";
import { test } from "node:test";
import { activeCharacter, arrangeDecks, deckCharacters, deckListView } from "../src/deck-list-view";

const names: Record<number, string> = { 1: "루트", 2: "니아", 3: "린" };
const name = (id: number) => names[id] ?? `#${id}`;
const decks = [
  { id: 10, name: "나 덱", character_id: 1 },
  { id: 30, name: "가 덱", character_id: 2 },
  { id: 20, name: "다 덱 2", character_id: 1 },
  { id: 40, name: "다 덱 10", character_id: 3 },
];
const ids = (rows: { id: number }[]) => rows.map((row) => row.id);

test("저장값을 읽고 모르는 값은 기본값으로 둔다", () => {
  assert.deepEqual(deckListView(null), { sort: "recent", character: null });
  assert.deepEqual(deckListView({ sort: "name", character: 2 }), { sort: "name", character: 2 });
  assert.deepEqual(deckListView({ sort: "zzz", character: "2" }), { sort: "recent", character: null });
});

test("정렬: 최신·오래된 순은 덱 번호, 이름은 숫자를 자연스럽게, 캐릭터는 화면 언어 이름", () => {
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "recent", character: null }, name)), [40, 30, 20, 10]);
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "oldest", character: null }, name)), [10, 20, 30, 40]);
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "name", character: null }, name)), [30, 10, 20, 40]);
  // 니아 → 루트(최신 먼저) → 린
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "character", character: null }, name)), [30, 20, 10, 40]);
});

test("캐릭터 필터: 목록에 없는 캐릭터면 거르지 않는다", () => {
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "recent", character: 1 }, name)), [20, 10]);
  assert.deepEqual(ids(arrangeDecks(decks, { sort: "recent", character: 99 }, name)), [40, 30, 20, 10]);
  assert.equal(activeCharacter(decks, { sort: "recent", character: 99 }), null);
  assert.equal(activeCharacter(decks, { sort: "recent", character: 3 }), 3);
  assert.deepEqual(deckCharacters(decks, name), [2, 1, 3]);
});
