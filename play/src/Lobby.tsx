import { useEffect, useState } from "react";
import { liveUrl } from "./mode";
import { getJson, postJson } from "./net/http";
import { QuickPanel, RoomPanel, rememberedRoom } from "./RoomLobby";
import { completedLessons, startTutorial } from "./components/TutorialCoach";
import { RecordsPanel } from "./components/Records";
import { ResumePanel } from "./components/Resume";
import { seconds as formatSeconds, t } from "./i18n";
import { arrangeDecks, deckCharacters, DECK_SCOPES, DECK_SORTS, loadDeckListView, saveDeckListView, type DeckListView, type DeckSort } from "./deckListView";

export interface DeckRow {
  id: number;
  name: string;
  author: string;
  character: string;
  character_id: number;
  is_owner?: boolean;
  bookmarked?: boolean;
}

/** 운영진이 관리자 화면에서 등록한 AI 상대(덱 + 성향·선호 카드·콤보 루트) */
export interface AIDeckRow {
  id: number;
  name: string;
  description: string;
  style: string;
  style_label: string;
  character: string;
  character_img: string;
  deck_id: number;
  deck_name: string;
}

interface NewGame {
  view_token: string;
  seats: { p1: string; p2?: string };
  /** 전용 패시브 캐릭터가 있는 수동 대전은 예전 화면 주소가 온다 */
  legacy?: boolean;
  urls: { p1: string; p2?: string; viewer: string };
}

const TIMER_CHOICES = [0, 10, 15, 30, 45, 60, 90, 120];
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

export function TimerSelect({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <label>
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(Number(event.target.value))}>
        {TIMER_CHOICES.map((seconds) => (
          <option key={seconds} value={seconds}>
            {seconds ? formatSeconds(seconds) : t("제한 없음")}
          </option>
        ))}
      </select>
    </label>
  );
}

/** AI 상대 고르기: 등록된 AI 덱만 고를 수 있다 */
function AIDeckPicker({ value, onChange }: { value: AIDeckRow | null; onChange: (deck: AIDeckRow) => void }) {
  const [rows, setRows] = useState<AIDeckRow[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getJson<{ ai_decks: AIDeckRow[] }>("/battlelog/play/api/ai-decks/")
      .then((data) => setRows(data.ai_decks))
      .catch(() => setFailed(true));
  }, []);

  return (
    <div className="deck-picker">
      <span className="deck-picker-label">{t("AI 상대")}</span>
      {failed ? (
        <p className="muted">{t("AI 목록을 불러오지 못했습니다.")}</p>
      ) : rows === null ? (
        <p className="muted">{t("불러오는 중…")}</p>
      ) : rows.length === 0 ? (
        <p className="muted">{t("등록된 AI 덱이 없습니다.")}</p>
      ) : (
        <ul className="ai-deck-list">
          {rows.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                className={value?.id === row.id ? "is-active" : ""}
                aria-pressed={value?.id === row.id}
                onClick={() => onChange(row)}
              >
                {row.character_img ? <img src={row.character_img} alt="" loading="lazy" /> : <span className="ai-deck-face" />}
                <span className="ai-deck-text">
                  <b>{row.name}</b>
                  <small>
                    {row.character} · {row.style_label}
                  </small>
                  {row.description && <em>{row.description}</em>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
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

type LobbyTab = "ai" | "room" | "quick" | "practice";

const TABS: [LobbyTab, string][] = [
  ["ai", t("AI와 대전")],
  ["room", t("방")],
  ["quick", t("퀵 매치")],
  ["practice", t("연습장")],
];

interface TutorialRow {
  id: string;
  title: string;
  summary?: string;
  steps: number;
  available: boolean;
  /** basic(기초) | intermediate(중급). 예전 서버는 보내지 않는다. */
  level?: string;
}

const TUTORIAL_LEVELS: [string, string][] = [
  ["basic", "기초"],
  ["intermediate", "중급"],
];
const TUTORIAL_FOLDERS_KEY = "lumen-play-tutorial-folders";
/** 튜토리얼이 필요 없는 사용자가 로비에서 과정 카드를 접어 둔다(기기마다). */
const TUTORIAL_HIDDEN_KEY = "lumen-play-tutorial-hidden";

function storedTutorialHidden(): boolean {
  try {
    return localStorage.getItem(TUTORIAL_HIDDEN_KEY) === "1";
  } catch {
    return false;
  }
}

/** 사용자가 직접 접거나 편 단계 묶음(기기마다). 없으면 기본값(다음 단원이 있는 묶음만 펼침). */
function savedFolders(): Record<string, boolean> {
  try {
    return JSON.parse(localStorage.getItem(TUTORIAL_FOLDERS_KEY) || "{}") as Record<string, boolean>;
  } catch {
    return {};
  }
}

/**
 * 튜토리얼 과정 카드(docs/TUTORIAL.md). 준비된 단원 목록을 차례로 보여 주고, 마치지 않은 첫 단원을
 * 큰 버튼으로 권한다. 다른 단원은 줄을 눌러 바로 시작한다. 준비된 단원이 없으면 보이지 않는다.
 */
function TutorialPanel() {
  const [lessons, setLessons] = useState<TutorialRow[]>([]);
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [folders, setFolders] = useState<Record<string, boolean>>(savedFolders);
  const [hidden, setHidden] = useState(storedTutorialHidden);
  const hide = (value: boolean) => {
    setHidden(value);
    try {
      localStorage.setItem(TUTORIAL_HIDDEN_KEY, value ? "1" : "0");
    } catch {
      /* 기억하지 못해도 이번 화면에는 적용된다 */
    }
  };
  useEffect(() => {
    getJson<{ tutorials: TutorialRow[] }>("/battlelog/play/api/tutorials/")
      .then((data) => setLessons(data.tutorials.filter((row) => row.available)))
      .catch(() => setLessons([]));
  }, []);
  if (!lessons.length) return null;
  const completed = completedLessons();
  const next = lessons.find((row) => !completed[row.id]) ?? null;
  const allDone = !next;
  const start = async (lesson: string) => {
    setStarting(lesson);
    setError(null);
    try {
      await startTutorial(lesson);
    } catch (exception) {
      setError((exception as Error).message);
      setStarting(null);
    }
  };
  if (hidden) {
    return (
      <section className="lobby-card lobby-tutorial is-hidden" aria-label={t("튜토리얼")}>
        <span className="lobby-kicker">{t("튜토리얼")}</span>
        <button type="button" className="lobby-text-button" onClick={() => hide(false)}>
          {t("다시 보이기")}
        </button>
      </section>
    );
  }
  return (
    <section className="lobby-card lobby-tutorial" aria-label={t("튜토리얼")}>
      <div className="lobby-card-head">
        <span className="lobby-kicker">{t("튜토리얼")}</span>
        <button
          type="button"
          className="lobby-text-button"
          onClick={() => hide(true)}
          title={t("튜토리얼이 필요 없으면 접어 둘 수 있어요. 언제든 다시 보이게 할 수 있습니다.")}
        >
          {t("숨기기")}
        </button>
      </div>
      <p>
        {allDone
          ? t("모든 단원을 마쳤습니다. 언제든 다시 해 볼 수 있어요.")
          : t("처음이신가요? 단원마다 몇 분씩 직접 해 보며 기본 규칙을 배워 보세요.")}
      </p>
      {TUTORIAL_LEVELS.map(([level, label]) => {
        const rows = lessons.filter((row) => (row.level ?? "basic") === level);
        if (!rows.length) return null;
        const done = rows.filter((row) => completed[row.id]).length;
        const holdsNext = rows.some((row) => row.id === next?.id);
        const open = folders[level] ?? (allDone ? level === TUTORIAL_LEVELS[0][0] : holdsNext);
        const toggle = () => {
          const changed = { ...folders, [level]: !open };
          setFolders(changed);
          try {
            localStorage.setItem(TUTORIAL_FOLDERS_KEY, JSON.stringify(changed));
          } catch {
            /* 접힘 기억은 편의 기능일 뿐이다 */
          }
        };
        return (
          <div key={level} className={`tutorial-level ${open ? "is-open" : ""}`}>
            <button
              type="button"
              className="tutorial-level-title"
              aria-expanded={open}
              aria-controls={`tutorial-level-${level}`}
              onClick={toggle}
            >
              <span className="tutorial-level-chevron" aria-hidden="true">
                ▸
              </span>
              <span>{t(label)}</span>
              <span className="tutorial-level-count">
                {done} / {rows.length}
              </span>
            </button>
            <ol className="tutorial-lessons" id={`tutorial-level-${level}`} hidden={!open}>
              {rows.map((row, index) => (
                <li key={row.id}>
                  <button
                    type="button"
                    className={`${completed[row.id] ? "is-done" : ""} ${next?.id === row.id ? "is-next" : ""}`}
                    disabled={!!starting}
                    onClick={() => start(row.id)}
                  >
                    <span className="tutorial-lesson-no">{completed[row.id] ? "✓" : index + 1}</span>
                    <span className="tutorial-lesson-text">
                      <b>{row.title}</b>
                      {row.summary && <small>{row.summary}</small>}
                    </span>
                    {starting === row.id && <span className="muted">{t("만드는 중…")}</span>}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        );
      })}
      {next && (
        <button type="button" className="btn-primary" disabled={!!starting} onClick={() => start(next.id)}>
          {next.id === lessons[0].id ? t("튜토리얼 시작") : t("이어서: {title}", { title: next.title })}
        </button>
      )}
      {error && <p className="lobby-error">{error}</p>}
    </section>
  );
}

/**
 * 연습장: 내 덱과 상대 덱을 골라 한 사람이 양쪽을 조작하는 대전을 만든다(battlelog/play_practice.py).
 * 양쪽 카드의 영역을 정하고, 배틀 존에 1장씩 놓은 채로 자동 판정을 시험한다.
 */
function PracticePanel({ mine, loginRequired }: { mine: DeckRow[]; loginRequired: boolean }) {
  const [p1, setP1] = useState<DeckRow | null>(null);
  const [p2, setP2] = useState<DeckRow | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const start = async () => {
    if (!p1 || !p2) return;
    setCreating(true);
    setError(null);
    try {
      const data = await postJson<NewGame>("/battlelog/play/api/new/", { p1_deck: p1.id, p2_deck: p2.id, opponent: "practice" });
      location.assign(liveUrl({ view: data.view_token, seat: "p1", token: data.seats.p1 }));
    } catch (exception) {
      setError((exception as Error).message);
      setCreating(false);
    }
  };
  return (
    <section className="lobby-card lobby-split">
      <div className="lobby-pane">
        <DeckPicker label={t("내 덱")} value={p1} onChange={setP1} mine={mine} loginRequired={loginRequired} />
      </div>
      <div className="lobby-pane">
        <DeckPicker label={t("상대 덱")} value={p2} onChange={setP2} mine={mine} loginRequired={loginRequired} />
        <p className="muted">
          {t("양쪽 카드를 모두 직접 조작합니다. 카드의 영역을 정하고, 양쪽 배틀 존에 기술을 1장씩 놓으면 자동 판정을 시작할 수 있습니다.")}
        </p>
        <button type="button" className="btn-primary lobby-start" disabled={creating || loginRequired || !p1 || !p2} onClick={start}>
          {creating ? t("만드는 중…") : t("연습장 열기")}
        </button>
        {error && <p className="lobby-error">{error}</p>}
      </div>
    </section>
  );
}

function initialTab(): LobbyTab {
  if (new URLSearchParams(location.search).get("room") || rememberedRoom("room")) return "room";
  if (rememberedRoom("quick")) return "quick";
  return "ai";
}

/**
 * 대전 로비. 사이트의 시뮬레이터 시작 화면(/battlelog/simulator/)과 이 클라이언트(/battlelog/play/)가 같은 화면이다.
 * - AI와 대전: 내 덱과 등록된 AI 상대(관리자 화면의 AI 덱)를 고른다.
 * - 방: 방을 만들거나(비공개·공개) 코드·공개 방 목록으로 들어가 각자 자기 덱을 고른다(RoomLobby.tsx).
 * - 퀵 매치: 내 덱만 정하면 기다리는 다른 플레이어와 짝을 짓거나, 공개 방의 빈자리에 들어간다.
 */
export function Lobby() {
  const [tab, setTab] = useState<LobbyTab>(initialTab);
  const [mine, setMine] = useState<DeckRow[]>([]);
  const [loginRequired, setLoginRequired] = useState(false);
  const [p1, setP1] = useState<DeckRow | null>(null);
  const [p2, setP2] = useState<AIDeckRow | null>(null);
  // 사람끼리는 방·퀵 매치에서 만든다. 이 탭은 AI 대전만 만든다.
  const opponent = "ai" as const;
  const mode = "automatic" as const;
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [rivalUrl, setRivalUrl] = useState<{
    mine: string;
    rival: string;
    watch: string;
  } | null>(null);
  const [readyTimer, setReadyTimer] = useState(10);
  const [effectTimer, setEffectTimer] = useState(30);

  useEffect(() => {
    getJson<{ decks: DeckRow[]; login_required?: boolean }>("/battlelog/play/api/decks/?mine=1")
      .then((data) => {
        setMine(data.decks);
        setLoginRequired(!!data.login_required);
      })
      .catch(() => setError(t("서버에 연결하지 못했습니다.")));
  }, []);

  const start = async () => {
    if (!p1 || !p2) return;
    setCreating(true);
    setError(null);
    try {
      const data = await postJson<NewGame>("/battlelog/play/api/new/", {
        p1_deck: p1.id,
        ai_deck: p2.id,
        opponent,
        mode,
        ready_timeout_seconds: readyTimer,
        effect_timeout_seconds: effectTimer,
      });
      // 예전 화면이 필요한 수동 대전은 서버가 준 주소를, 나머지는 이 클라이언트 주소를 쓴다.
      const mineUrl = data.legacy ? data.urls.p1 : liveUrl({ view: data.view_token, seat: "p1", token: data.seats.p1 });
      if (data.seats.p2) {
        setRivalUrl({
          mine: mineUrl,
          rival:
            data.legacy && data.urls.p2
              ? data.urls.p2
              : liveUrl({
                  view: data.view_token,
                  seat: "p2",
                  token: data.seats.p2,
                }),
          watch: data.legacy ? data.urls.viewer : liveUrl({ view: data.view_token, seat: "", token: "" }),
        });
        return;
      }
      location.assign(mineUrl);
    } catch (exception) {
      setError((exception as Error).message);
    } finally {
      setCreating(false);
    }
  };

  return (
    <main className="lobby">
      <div className="lobby-layout">
        <div className="lobby-main">
          <header className="lobby-head">
            <span className="lobby-kicker">LUMEN CONDENSOR SIMULATOR</span>
            <h1>{t("루멘콘덴서 대전")}</h1>
          </header>
          {!rivalUrl && <ResumePanel />}
          <div className="lobby-row segmented lobby-tabs" role="tablist" aria-label={t("대전 종류")}>
            {TABS.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={tab === value}
                className={tab === value ? "is-active" : ""}
                onClick={() => setTab(value)}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === "room" && <RoomPanel mine={mine} loginRequired={loginRequired} />}
          {tab === "quick" && <QuickPanel mine={mine} loginRequired={loginRequired} onRoom={() => setTab("room")} />}
          {tab === "practice" && <PracticePanel mine={mine} loginRequired={loginRequired} />}
          {tab === "ai" && (
            <section className="lobby-card lobby-split">
              <div className="lobby-pane">
                <DeckPicker label={t("내 덱")} value={p1} onChange={setP1} mine={mine} loginRequired={loginRequired} />
              </div>
              <div className="lobby-pane">
                <AIDeckPicker value={p2} onChange={setP2} />
                <div className="lobby-row lobby-timers">
                  <TimerSelect label={t("레디 제한")} value={readyTimer} onChange={setReadyTimer} />
                  <TimerSelect label={t("효과 선택 제한")} value={effectTimer} onChange={setEffectTimer} />
                </div>
                <button type="button" className="btn-primary lobby-start" disabled={creating || !p1 || !p2} onClick={start}>
                  {creating ? t("만드는 중…") : t("대전 시작")}
                </button>
              </div>
            </section>
          )}
          {error && <p className="lobby-error">{error}</p>}
          {import.meta.env.DEV && (
            <p className="muted">
              <a href="?fixtures">픽스처 보기</a> · <a href="/play-dev/login/">개발 사용자로 로그인</a>
            </p>
          )}
        </div>
        {/* 넓은 화면은 오른쪽 옆 열에 늘 붙어 있고, 좁은 화면은 대전 설정 아래에 온다. */}
        {!rivalUrl && (
          <aside className="lobby-aside" aria-label={t("튜토리얼과 전적")}>
            <TutorialPanel />
            <RecordsPanel />
          </aside>
        )}
      </div>
    </main>
  );
}
