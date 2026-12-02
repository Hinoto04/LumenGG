/**
 * 대전 덱 고르기 목록의 필터·정렬. 고른 값은 앱 설정(battle.deckList)에 남겨 다음에도 쓴다.
 * 웹 대전 클라이언트도 같은 규칙을 쓴다(play/src/deckListView.ts). 덱 번호가 클수록 나중에 만든 덱이다.
 */
export type DeckSort = "recent" | "bookmark" | "oldest" | "name" | "character";

/** mine: 내 덱(기기에 동기화된 목록), public: 모든 공개 덱(서버에서 거르고 정렬해 받는다) */
export type DeckScope = "mine" | "public";

export const DECK_SCOPES: { key: DeckScope; label: string }[] = [
  { key: "mine", label: "내 덱" },
  { key: "public", label: "공개 덱" },
];

export interface DeckListView {
  scope: DeckScope;
  sort: DeckSort;
  /** null: 모든 캐릭터 */
  character: number | null;
}

export const DECK_SORTS: { key: DeckSort; label: string }[] = [
  { key: "recent", label: "최신순" },
  { key: "bookmark", label: "북마크순" },
  { key: "oldest", label: "오래된순" },
  { key: "name", label: "이름순" },
  { key: "character", label: "캐릭터순" },
];

export const DEFAULT_DECK_LIST_VIEW: DeckListView = { scope: "mine", sort: "recent", character: null };

export function isDeckSort(value: unknown): value is DeckSort {
  return DECK_SORTS.some((item) => item.key === value);
}

/** 저장된 값을 읽는다. 모르는 값은 기본값으로 바꾼다. */
export function deckListView(saved: unknown): DeckListView {
  const value = (saved && typeof saved === "object" ? saved : {}) as Partial<Record<keyof DeckListView, unknown>>;
  return {
    scope: value.scope === "public" ? "public" : "mine",
    sort: isDeckSort(value.sort) ? value.sort : DEFAULT_DECK_LIST_VIEW.sort,
    character: typeof value.character === "number" && Number.isFinite(value.character) ? value.character : null,
  };
}

interface SortableDeck {
  id: number;
  name: string;
  character_id: number;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/**
 * 캐릭터로 거르고 정렬한다. 저장해 둔 캐릭터의 덱이 목록에 없으면 거르지 않는다.
 * `characterName`은 캐릭터순 정렬에 쓰는 화면 언어 이름, `bookmarks`는 북마크한 덱 번호다.
 */
export function arrangeDecks<T extends SortableDeck>(
  rows: T[],
  view: DeckListView,
  characterName: (id: number) => string,
  bookmarks: readonly number[] = [],
): T[] {
  const character = rows.some((deck) => deck.character_id === view.character) ? view.character : null;
  const sorted = character == null ? [...rows] : rows.filter((deck) => deck.character_id === character);
  switch (view.sort) {
    case "recent":
      return sorted.sort((a, b) => b.id - a.id);
    case "bookmark": {
      // 북마크한 덱을 먼저(최신순), 나머지는 그 아래 최신순
      const marked = new Set(bookmarks);
      return sorted.sort((a, b) => Number(marked.has(b.id)) - Number(marked.has(a.id)) || b.id - a.id);
    }
    case "oldest":
      return sorted.sort((a, b) => a.id - b.id);
    case "name":
      return sorted.sort((a, b) => collator.compare(a.name, b.name) || b.id - a.id);
    case "character":
      return sorted.sort(
        (a, b) => collator.compare(characterName(a.character_id), characterName(b.character_id)) || b.id - a.id,
      );
  }
}

/** 필터에 보여 줄 캐릭터(목록에 있는 것만, 이름순) */
export function deckCharacters(rows: SortableDeck[], characterName: (id: number) => string): number[] {
  return [...new Set(rows.map((deck) => deck.character_id))].sort((a, b) =>
    collator.compare(characterName(a), characterName(b)),
  );
}

/** 지금 걸린 캐릭터 필터(목록에 없는 캐릭터는 걸리지 않은 것으로 본다) */
export function activeCharacter(rows: SortableDeck[], view: DeckListView): number | null {
  return rows.some((deck) => deck.character_id === view.character) ? view.character : null;
}
