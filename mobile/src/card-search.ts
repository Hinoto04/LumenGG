import { cardQueryMatcher, parseCardQuery } from "./card-query";
import { localized, normalizeSearch } from "./core";
import type { Card, Catalog, Character, Language } from "./types";

export const CARD_SORT_OPTIONS = [
  { key: "code_asc", label: "번호 오름차순" },
  { key: "code_desc", label: "번호 내림차순" },
  { key: "name_asc", label: "이름 오름차순" },
  { key: "name_desc", label: "이름 내림차순" },
  { key: "frame_asc", label: "속도 오름차순" },
  { key: "frame_desc", label: "속도 내림차순" },
  { key: "damage_asc", label: "대미지 오름차순" },
  { key: "damage_desc", label: "대미지 내림차순" },
  { key: "hit_asc", label: "히트 오름차순" },
  { key: "hit_desc", label: "히트 내림차순" },
  { key: "counter_asc", label: "카운터 오름차순" },
  { key: "counter_desc", label: "카운터 내림차순" },
  { key: "guard_asc", label: "가드 오름차순" },
  { key: "guard_desc", label: "가드 내림차순" },
  { key: "release_desc", label: "출시일 최신순" },
  { key: "release_asc", label: "출시일 오래된순" },
] as const;
export type CardSort = (typeof CARD_SORT_OPTIONS)[number]["key"];
export type CardDisplay = "grid" | "detail";
export function isCardSort(value: unknown): value is CardSort {
  return CARD_SORT_OPTIONS.some((option) => option.key === value);
}
/**
 * 검색어에서 띄어쓰기로 구분된 캐릭터 이름(모든 언어)을 떼어 낸다.
 * 이름 전체가 맞을 때만 캐릭터로 본다. 웹의 split_character_query(card/search.py)와 같은 규칙이다.
 */
export function splitCharacterQuery(
  query: string,
  characters: Pick<Character, "id" | "localized">[],
): { ids: Set<number>; rest: string } {
  const names = new Map<string, number>();
  for (const character of characters)
    for (const fields of Object.values(character.localized)) {
      const name = normalizeSearch(fields?.name || "");
      if (name && !names.has(name)) names.set(name, character.id);
    }
  const words = query.split(/\s+/).filter(Boolean);
  const ids = new Set<number>();
  const rest: string[] = [];
  let index = 0;
  while (index < words.length) {
    // 이름에 띄어쓰기가 있을 수 있어 긴 묶음부터 맞춰 본다.
    let end = words.length;
    let id: number | undefined;
    for (; end > index; end--) {
      id = names.get(normalizeSearch(words.slice(index, end).join("")));
      if (id !== undefined) break;
    }
    if (id === undefined) rest.push(words[index++]!);
    else {
      ids.add(id);
      index = end;
    }
  }
  return { ids, rest: rest.join(" ") };
}
/**
 * 검색어에 맞는 카드인지 보는 함수. 카드명·번호·키워드와 "5 상단 손" 같은 조건(card-query.ts)을 함께 읽는다.
 * characters를 주면 그 캐릭터의 이름("니아 5 상단")도 조건으로 본다. 웹의 filter_cards(card/search.py)와 같은 규칙이다.
 */
export function cardMatcher(
  query: string,
  characters: Pick<Character, "id" | "localized">[] = [],
): (card: Card) => boolean {
  const { ids, rest } = splitCharacterQuery(query, characters);
  const matchesText = (card: Card, text: string) => {
    const needle = normalizeSearch(text);
    return (card.search || namesOf(card) + normalizeSearch(card.code || "")).includes(needle);
  };
  const matchesName = (card: Card, text: string) => {
    const needle = normalizeSearch(text);
    return !!needle && namesOf(card).includes(needle);
  };
  const matches = cardQueryMatcher<Card>(rest, matchesText, matchesName);
  if (!ids.size) return matches;
  // 캐릭터 이름이 카드명·키워드에 든 다른 카드도 예전처럼 함께 보여 준다.
  const fallback = parseCardQuery(rest).hasFilters ? matchesName : matchesText;
  return (card) =>
    (ids.has(card.character_id) && matches(card)) || fallback(card, query);
}
/** 모든 언어의 카드명. 이름끼리 이어져 잘못 맞지 않게 빈칸으로 나눈다. */
function namesOf(card: Card): string {
  return Object.values(card.localized)
    .flatMap((fields) => [fields?.name, fields?.ruby])
    .map((name) => normalizeSearch(String(name || "")))
    .join(" ");
}
function numeric(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string") return null;
  const normalized = value.trim().replace(/[−–]/g, "-");
  return /^[+-]?\d+(?:\.\d+)?$/.test(normalized) ? Number(normalized) : null;
}
export function sortCards(
  cards: Card[],
  sort: CardSort,
  language: Language,
  catalog: Pick<Catalog, "packs" | "collection">,
): Card[] {
  const collator = new Intl.Collator(language, {
    numeric: true,
    sensitivity: "base",
  });
  const releases = new Map<number, number>();
  if (sort.startsWith("release")) {
    const dates = new Map(
      catalog.packs.map((pack) => [
        pack.id,
        pack.released ? Date.parse(pack.released) : NaN,
      ]),
    );
    for (const item of catalog.collection) {
      const date = item.pack_id === null ? NaN : dates.get(item.pack_id);
      if (item.card_id !== null && date !== undefined && Number.isFinite(date))
        releases.set(
          item.card_id,
          Math.min(releases.get(item.card_id) ?? Infinity, date),
        );
    }
  }
  const [field, direction] = sort.split("_");
  const sign = direction === "desc" ? -1 : 1;
  const tie = (a: Card, b: Card) =>
    collator.compare(a.code || "", b.code || "") || a.id - b.id;
  return [...cards].sort((a, b) => {
    if (field === "name")
      return (
        sign *
          collator.compare(localized(a, language), localized(b, language)) ||
        tie(a, b)
      );
    if (field === "code") {
      if (!a.code || !b.code)
        return !a.code && !b.code ? a.id - b.id : !a.code ? 1 : -1;
      return sign * collator.compare(a.code, b.code) || a.id - b.id;
    }
    const left =
      field === "release"
        ? (releases.get(a.id) ?? null)
        : numeric(a[field as "frame" | "damage" | "hit" | "counter" | "guard"]);
    const right =
      field === "release"
        ? (releases.get(b.id) ?? null)
        : numeric(b[field as "frame" | "damage" | "hit" | "counter" | "guard"]);
    if (left === null || right === null)
      return left === null && right === null
        ? tie(a, b)
        : left === null
          ? 1
          : -1;
    return sign * (left - right) || tie(a, b);
  });
}
