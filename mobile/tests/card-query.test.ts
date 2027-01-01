import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { cardMatcher } from "../src/card-search";
import { cardQueryMatcher, type QueryCard } from "../src/card-query";
import type { Card } from "../src/types";

const root = path.resolve(__dirname, "../..");
const shared = JSON.parse(readFileSync(path.join(root, "docs/card-query-cases.json"), "utf8")) as {
  cards: (QueryCard & { name: string })[];
  cases: { query: string; names: string[] }[];
};
const plain = (value: string) => value.replace(/\s+/g, "").toLowerCase();

test("공통 사례(docs/card-query-cases.json)대로 카드를 찾는다", () => {
  for (const { query, names } of shared.cases) {
    const has = (card: { name: string }, text: string) => plain(card.name).includes(plain(text));
    assert.deepEqual(
      shared.cards.filter(cardQueryMatcher<QueryCard & { name: string }>(query, has, has)).map((card) => card.name),
      names,
      query,
    );
  }
});

test("앱과 대전 클라이언트는 같은 해석기를 쓴다", () => {
  const read = (file: string) => readFileSync(path.join(root, file), "utf8").replace(/\r\n/g, "\n");
  assert.equal(read("mobile/src/card-query.ts"), read("play/src/cardQuery.ts"));
});

test("카드 목록 검색은 캐릭터 이름과 조건을 함께 읽는다", () => {
  const card = (id: number, character_id: number, name: string, values: Partial<Card>) =>
    ({ id, character_id, code: `CB-${id}`, type: "공격", localized: { ko: { name } }, ...values }) as Card;
  const cards = [
    card(1, 2, "레피 스크류", { frame: 5, pos: "상단", body: "손" }),
    card(2, 3, "파이어 킥", { frame: 5, pos: "상단", body: "발" }),
    card(3, 3, "니아의 선물", { frame: 9, pos: "하단", body: "발" }),
  ];
  const characters = [{ id: 2, localized: { ko: { name: "니아" } } }] as any;
  const find = (query: string) => cards.filter(cardMatcher(query, characters)).map((c) => c.id);
  assert.deepEqual(find("니아 5 상단"), [1]);
  assert.deepEqual(find("5 상단"), [1, 2]);
  assert.deepEqual(find("니아"), [1, 3]);
  assert.deepEqual(find("CB-2"), [2]);
  assert.deepEqual(find(""), [1, 2, 3]);
});
