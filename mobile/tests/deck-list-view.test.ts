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
  assert.deepEqual(deckListView(null), { scope: "mine", sort: "recent", character: null });
  assert.deepEqual(deckListView({ scope: "public", sort: "name", character: 2 }), { scope: "public", sort: "name", character: 2 });
  // 공개 덱 범위가 없던 예전 저장값은 내 덱으로 읽는다.
  assert.deepEqual(deckListView({ sort: "zzz", character: "2" }), { scope: "mine", sort: "recent", character: null });
});

test("정렬: 최신·오래된 순은 덱 번호, 이름은 숫자를 자연스럽게, 캐릭터는 화면 언어 이름", () => {
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "recent", character: null }, name)), [40, 30, 20, 10]);
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "oldest", character: null }, name)), [10, 20, 30, 40]);
  // 북마크한 덱(10, 30)이 최신순으로 먼저, 나머지가 그 아래 최신순
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "bookmark", character: null }, name, [10, 30])), [30, 10, 40, 20]);
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "bookmark", character: null }, name)), [40, 30, 20, 10]);
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "name", character: null }, name)), [30, 10, 20, 40]);
  // 니아 → 루트(최신 먼저) → 린
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "character", character: null }, name)), [30, 20, 10, 40]);
});

test("캐릭터 필터: 목록에 없는 캐릭터면 거르지 않는다", () => {
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "recent", character: 1 }, name)), [20, 10]);
  assert.deepEqual(ids(arrangeDecks(decks, { scope: "mine", sort: "recent", character: 99 }, name)), [40, 30, 20, 10]);
  assert.equal(activeCharacter(decks, { scope: "mine", sort: "recent", character: 99 }), null);
  assert.equal(activeCharacter(decks, { scope: "mine", sort: "recent", character: 3 }), 3);
  assert.deepEqual(deckCharacters(decks, name), [2, 1, 3]);
});
