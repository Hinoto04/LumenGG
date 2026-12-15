import { useEffect, useState } from "react";
import { getJson } from "./net/http";
import { t } from "./i18n";
import { arrangeDecks, deckCharacters, DECK_SCOPES, DECK_SORTS, loadDeckListView, saveDeckListView, type DeckListView, type DeckSort } from "./deckListView";

/* 덱 고르기. 로비와 대전 준비 화면이 함께 쓴다(대전 준비 화면이 로비 번들 조각을 받지 않게 따로 둔다). */

export interface DeckRow {
  id: number;
  name: string;
  author: string;
  character: string;
  character_id: number;
  is_owner?: boolean;
  bookmarked?: boolean;
}

const RECENT_KEY = "lumen-play-recent-decks";

function recentDecks(): DeckRow[] {
  try {
    const rows = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]") as DeckRow[];
    return Array.isArray(rows) ? rows.slice(0, 8) : [];
  } catch {
    return [];
  }
}

function rememberDeck(deck: DeckRow) {
  try {
    const rows = [deck, ...recentDecks().filter((row) => row.id !== deck.id)].slice(0, 8);
    localStorage.setItem(RECENT_KEY, JSON.stringify(rows));
  } catch {
    /* 최근 목록은 편의 기능일 뿐이다 */
  }
}

/** 덱 고르기: 내 덱(로그인), 최근에 쓴 덱, 검색(이름·작성자·캐릭터 2글자 이상 또는 덱 ID) */
export function DeckPicker({
  label,
  value,
  onChange,
  mine,
  loginRequired,
}: {
  label: string;
  value: DeckRow | null;
  onChange: (deck: DeckRow) => void;
  mine: DeckRow[];
  loginRequired: boolean;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<DeckRow[] | null>(null);
  const [open, setOpen] = useState(!value);
  const recent = recentDecks();
  // 필터·정렬: 이 기기에 남겨 다음에도 쓴다.
  const [view, setViewState] = useState<DeckListView>(loadDeckListView);
  const setView = (next: Partial<DeckListView>) =>
    setViewState((current) => {
      const merged = { ...current, ...next };
      saveDeckListView(merged);
      return merged;
    });
  // 공개 덱: 캐릭터·정렬을 서버에 맡기고 앞쪽 일부를 받는다. null이면 불러오는 중이다.
  const [publicDecks, setPublicDecks] = useState<DeckRow[] | null>(null);
  const [publicCharacters, setPublicCharacters] = useState<{ id: number; name: string }[]>([]);
  const publicScope = view.scope === "public";
  useEffect(() => {
    if (!publicScope) return;
    let alive = true;
    setPublicDecks(null);
    const params = new URLSearchParams({ public: "1", sort: view.sort });
    if (view.character != null) params.set("character", String(view.character));
    getJson<{ decks: DeckRow[]; characters: { id: number; name: string }[] }>(`/battlelog/play/api/decks/?${params}`)
      .then((data) => {
        if (!alive) return;
        setPublicDecks(data.decks);
        setPublicCharacters(data.characters);
      })
      .catch(() => alive && setPublicDecks([]));
    return () => {
      alive = false;
    };
  }, [publicScope, view.sort, view.character]);
  const characters = publicScope
    ? [...publicCharacters].sort((a, b) => a.name.localeCompare(b.name))
    : deckCharacters([...mine, ...recent, ...(results ?? [])]);
  // 저장해 둔 캐릭터가 지금 목록에 없으면 거르지 않는다(저장값은 그대로 둔다).
  const shown: DeckListView = characters.some((item) => item.id === view.character) ? view : { ...view, character: null };
  const arrange = (rows: DeckRow[], sort = true) => arrangeDecks(rows, shown, sort);

  useEffect(() => {
    const text = query.trim();
    // 한 글자 작성자명도 검색할 수 있다.
    if (!text) {
      setResults(null);
      return;
    }
    const timer = setTimeout(() => {
      getJson<{ decks: DeckRow[] }>(`/battlelog/play/api/decks/?q=${encodeURIComponent(text)}`)
        .then((data) => setResults(data.decks))
        .catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(timer);
  }, [query]);

  const choose = (deck: DeckRow) => {
    rememberDeck(deck);
    onChange(deck);
    setOpen(false);
    setQuery("");
  };

  const list = (rows: DeckRow[]) =>
    rows.map((deck) => (
      <li key={deck.id}>
        <button type="button" className={value?.id === deck.id ? "is-active" : ""} onClick={() => choose(deck)}>
          <b>{deck.character}</b>
          <span>{deck.name}</span>
          <small>
            {deck.author} · #{deck.id}
          </small>
        </button>
      </li>
    ));

  return (
    <div className="deck-picker">
      <div className="deck-picker-head">
        <span className="deck-picker-label">{label}</span>
        {value && !open && (
          <button type="button" className="deck-chosen" onClick={() => setOpen(true)}>
            <b>{value.character}</b> {value.name} <small>{t("바꾸기")}</small>
          </button>
        )}
      </div>
      {open && (
        <div className="deck-picker-body">
          <input
            type="search"
            value={query}
            placeholder={t("덱 이름·작성자·캐릭터 또는 덱 번호")}
            onChange={(event) => setQuery(event.target.value)}
            aria-label={t("{label} 검색", { label })}
          />
          <div className="deck-scope" role="group" aria-label={t("덱 범위")}>
            {DECK_SCOPES.map(([value, text]) => (
              <button
                key={value}
                type="button"
                className={view.scope === value ? "is-active" : ""}
                aria-pressed={view.scope === value}
                onClick={() => setView({ scope: value })}
              >
                {text}
              </button>
            ))}
          </div>
          {characters.length > 0 && (
            <div className="deck-list-tools">
              <select
                value={shown.character ?? ""}
                aria-label={t("캐릭터로 거르기")}
                onChange={(event) => setView({ character: event.target.value ? Number(event.target.value) : null })}
              >
                <option value="">{t("모든 캐릭터")}</option>
                {characters.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
              <select value={view.sort} aria-label={t("정렬")} onChange={(event) => setView({ sort: event.target.value as DeckSort })}>
                {DECK_SORTS.map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </div>
          )}
          {results ? (
            <ul className="deck-list">
              {arrange(results).length ? list(arrange(results)) : <li className="muted">{t("찾은 덱이 없습니다.")}</li>}
            </ul>
          ) : publicScope ? (
            publicDecks == null ? (
              <p className="muted">{t("불러오는 중…")}</p>
            ) : (
              <>
                <p className="deck-group">{t("공개 덱")}</p>
                <ul className="deck-list">
                  {arrange(publicDecks).length ? (
                    list(arrange(publicDecks))
                  ) : (
                    <li className="muted">{t("찾은 덱이 없습니다.")}</li>
                  )}
                </ul>
              </>
            )
          ) : (
            <>
              {arrange(mine).length > 0 && (
                <>
                  <p className="deck-group">{t("내 덱")}</p>
                  <ul className="deck-list">{list(arrange(mine))}</ul>
                </>
              )}
              {/* 최근 사용은 쓴 순서를 그대로 두고 캐릭터로만 거른다. */}
              {arrange(recent, false).length > 0 && (
                <>
                  <p className="deck-group">{t("최근 사용")}</p>
                  <ul className="deck-list">{list(arrange(recent, false))}</ul>
                </>
              )}
              {shown.character != null && !arrange(mine).length && !arrange(recent, false).length && (
                <p className="muted">
                  {t("이 캐릭터의 덱이 없습니다.")}{" "}
                  <button type="button" className="btn-ghost" onClick={() => setView({ character: null })}>
                    {t("모든 캐릭터 보기")}
                  </button>
                </p>
              )}
              {loginRequired && (
                <p className="muted">
                  <a href={`/login/?next=${encodeURIComponent(location.pathname)}`}>{t("로그인")}</a>
                  {t("하면 비공개 덱을 포함한 내 덱을 고를 수 있습니다.")}
                </p>
              )}
            </>
          )}
          {value && (
            <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>
              {t("취소")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
