import { t } from "./i18n";

/**
 * 덱 고르기 목록의 필터·정렬. 고른 값은 이 기기(localStorage)에 남겨 다음에도 쓴다.
 * 모바일 앱도 같은 규칙을 쓴다(mobile/src/deck-list-view.ts).
 */
export type DeckSort = "recent" | "bookmark" | "oldest" | "name" | "character";

/** mine: 내 덱(과 최근 사용), public: 모든 공개 덱(서버에서 거르고 정렬해 받는다) */
export type DeckScope = "mine" | "public";

export interface DeckListView {
  scope: DeckScope;
  sort: DeckSort;
  /** null: 모든 캐릭터 */
  character: number | null;
}

export const DECK_SORTS: [DeckSort, string][] = [
  ["recent", t("최신순")],
  ["bookmark", t("북마크순")],
  ["oldest", t("오래된순")],
  ["name", t("이름순")],
  ["character", t("캐릭터순")],
];

export const DECK_SCOPES: [DeckScope, string][] = [
  ["mine", t("내 덱")],
  ["public", t("공개 덱")],
];

const KEY = "lumen-play-deck-list";
const DEFAULT_VIEW: DeckListView = { scope: "mine", sort: "recent", character: null };

export function loadDeckListView(): DeckListView {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<DeckListView> | null;
    const sort = DECK_SORTS.some(([value]) => value === saved?.sort) ? (saved!.sort as DeckSort) : DEFAULT_VIEW.sort;
    const character = typeof saved?.character === "number" ? saved.character : null;
    const scope: DeckScope = saved?.scope === "public" ? "public" : "mine";
    return { scope, sort, character };
  } catch {
    return DEFAULT_VIEW;
  }
}

export function saveDeckListView(view: DeckListView) {
  try {
    localStorage.setItem(KEY, JSON.stringify(view));
  } catch {
    // 저장소를 쓸 수 없으면 이번 화면에서만 쓴다.
  }
}

interface SortableDeck {
  id: number;
  name: string;
  character: string;
  character_id: number;
  /** 로그인한 사용자가 북마크한 덱 */
  bookmarked?: boolean;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/** 캐릭터로 거르고 정렬한다. 덱 번호가 클수록 나중에 만든 덱이다. */
export function arrangeDecks<T extends SortableDeck>(rows: T[], view: DeckListView, sort = true): T[] {
  const filtered = view.character == null ? rows : rows.filter((deck) => deck.character_id === view.character);
  if (!sort) return filtered;
  const sorted = [...filtered];
  switch (view.sort) {
    case "recent":
      return sorted.sort((a, b) => b.id - a.id);
    case "bookmark":
      // 북마크한 덱을 먼저(최신순), 나머지는 그 아래 최신순
      return sorted.sort((a, b) => Number(!!b.bookmarked) - Number(!!a.bookmarked) || b.id - a.id);
    case "oldest":
      return sorted.sort((a, b) => a.id - b.id);
    case "name":
      return sorted.sort((a, b) => collator.compare(a.name, b.name) || b.id - a.id);
    case "character":
      return sorted.sort((a, b) => collator.compare(a.character, b.character) || b.id - a.id);
  }
}

/** 필터에 보여 줄 캐릭터(목록에 있는 것만, 이름순) */
export function deckCharacters(rows: SortableDeck[]): { id: number; name: string }[] {
  const seen = new Map<number, string>();
  for (const deck of rows) if (!seen.has(deck.character_id)) seen.set(deck.character_id, deck.character);
  return [...seen].map(([id, name]) => ({ id, name })).sort((a, b) => collator.compare(a.name, b.name));
}
