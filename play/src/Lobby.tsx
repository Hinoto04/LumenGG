import { useEffect, useState } from "react";
import { liveUrl } from "./mode";
import { getJson, postJson } from "./net/http";
import { QuickPanel, RoomPanel, rememberedRoom } from "./RoomLobby";
import { completedLessons, startTutorial } from "./tutorialProgress";
import { ComboLibrary } from "./components/ComboResearch";
import { RecordsPanel } from "./components/Records";
import { ResumePanel } from "./components/Resume";
import { WatchPanel } from "./components/WatchPanel";
import { seconds as formatSeconds, t } from "./i18n";
import { DeckPicker, type DeckRow } from "./DeckPicker";

export type { DeckRow } from "./DeckPicker";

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

type AIDifficulty = "auto" | "easy" | "normal" | "hard";

const AI_DIFFICULTIES: [AIDifficulty, string][] = [
  ["auto", "자동"],
  ["easy", "쉬움"],
  ["normal", "보통"],
  ["hard", "어려움"],
];

/** AI 난이도: 자동은 내 최근 AI 대전 전적으로 서버가 강도를 맞춘다(battlelog/game/ai_difficulty.py). */
function DifficultySelect({ value, onChange }: { value: AIDifficulty; onChange: (value: AIDifficulty) => void }) {
  return (
    <label>
      <span>{t("AI 난이도")}</span>
      <select value={value} onChange={(event) => onChange(event.target.value as AIDifficulty)}>
        {AI_DIFFICULTIES.map(([level, label]) => (
          <option key={level} value={level}>
            {t(label)}
          </option>
        ))}
      </select>
    </label>
  );
}

/** 서버가 등록된 AI 덱에서 무작위로 상대를 뽑는다(battlelog/play_start.py RANDOM_AI_DECK) */
const RANDOM_AI = "random";
type AIChoice = AIDeckRow | typeof RANDOM_AI;

/** AI 상대 고르기: 등록된 AI 덱 하나, 또는 랜덤 */
function AIDeckPicker({ value, onChange }: { value: AIChoice | null; onChange: (choice: AIChoice) => void }) {
  const [rows, setRows] = useState<AIDeckRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const picked = value === RANDOM_AI ? null : value?.id;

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
          <li>
            <button
              type="button"
              className={value === RANDOM_AI ? "is-active" : ""}
              aria-pressed={value === RANDOM_AI}
              onClick={() => onChange(RANDOM_AI)}
            >
              <span className="ai-deck-face ai-deck-random" aria-hidden="true">
                ?
              </span>
              <span className="ai-deck-text">
                <b>{t("랜덤 캐릭터")}</b>
                <small>{t("무작위로 뽑은 AI 덱과 대전합니다.")}</small>
              </span>
            </button>
          </li>
          {rows.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                className={picked === row.id ? "is-active" : ""}
                aria-pressed={picked === row.id}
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

type LobbyTab = "ai" | "room" | "quick" | "practice";

const TABS: [LobbyTab, string][] = [
  ["ai", t("AI와 대전")],
  ["room", t("방")],
  ["quick", t("퀵 매치")],
  ["practice", t("훈련장")],
];

interface TutorialRow {
  id: string;
  title: string;
  summary?: string;
  steps: number;
  available: boolean;
  /** basic(기초) | intermediate(중급) | advanced(고급, 캐릭터별). 예전 서버는 보내지 않는다. */
  level?: string;
}

const TUTORIAL_LEVELS: [string, string][] = [
  ["basic", "기초"],
  ["intermediate", "중급"],
  ["advanced", "고급"],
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
 * 훈련장: 내 덱과 상대 덱을 골라 한 사람이 양쪽을 조작하는 대전을 만든다(battlelog/play_practice.py).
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
      const data = await postJson<NewGame>("/battlelog/play/api/new/", {
        p1_deck: p1.id,
        p2_deck: p2.id,
        opponent: "practice",
      });
      location.assign(liveUrl({ view: data.view_token, seat: "p1", token: data.seats.p1 }));
    } catch (exception) {
      setError((exception as Error).message);
      setCreating(false);
    }
  };
  return (
    <>
      <section className="lobby-card lobby-split">
        <div className="lobby-pane">
          <DeckPicker label={t("내 덱")} value={p1} onChange={setP1} mine={mine} loginRequired={loginRequired} />
        </div>
        <div className="lobby-pane">
          <DeckPicker label={t("상대 덱")} value={p2} onChange={setP2} mine={mine} loginRequired={loginRequired} />
          <p className="muted">
            {t(
              "양쪽 카드를 모두 직접 조작합니다. 카드의 영역을 정하고, 양쪽 배틀 존에 기술을 1장씩 놓으면 자동 판정을 시작할 수 있습니다.",
            )}
          </p>
          <button type="button" className="btn-primary lobby-start" disabled={creating || loginRequired || !p1 || !p2} onClick={start}>
            {creating ? t("만드는 중…") : t("훈련장 열기")}
          </button>
          {error && <p className="lobby-error">{error}</p>}
        </div>
      </section>
      <section className="lobby-card combo-lobby">
        <h2 className="combo-lobby-title">{t("콤보 루트 연구")}</h2>
        <p className="muted">
          {t(
            '훈련장 자동 판정에서 콤보를 마치고 "콤보 연구"를 누르면 루트와 조건을 기록해 저장할 수 있습니다. 공개한 루트는 누구나 봅니다.',
          )}
        </p>
        <ComboLibrary loginRequired={loginRequired} />
      </section>
    </>
  );
}

/** 마지막으로 보던 메뉴(기기마다). 다음에 로비를 열면 이 메뉴부터 보여 준다. */
const LAST_TAB_KEY = "lumen-play-lobby-tab";

function storedTab(): LobbyTab | null {
  try {
    const saved = localStorage.getItem(LAST_TAB_KEY);
    return TABS.find(([value]) => value === saved)?.[0] ?? null;
  } catch {
    return null;
  }
}

function initialTab(): LobbyTab {
  if (new URLSearchParams(location.search).get("room") || rememberedRoom("room")) return "room";
  // 매칭을 기다리다 새로고침했으면 이어서 기다린다.
  if (rememberedRoom("quick")) return "quick";
  return storedTab() ?? "ai";
}

/**
 * 대전 로비. 사이트의 시뮬레이터 시작 화면(/battlelog/simulator/)과 이 클라이언트(/battlelog/play/)가 같은 화면이다.
 * - AI와 대전: 내 덱과 등록된 AI 상대(관리자 화면의 AI 덱)를 고른다.
 * - 방: 방을 만들거나(비공개·공개) 코드·공개 방 목록으로 들어가 각자 자기 덱을 고른다(RoomLobby.tsx).
 * - 퀵 매치: 내 덱만 정하면 기다리는 다른 플레이어와 짝을 짓거나, 공개 방의 빈자리에 들어간다.
 */
export function Lobby() {
  const [tab, setTab] = useState<LobbyTab>(initialTab);
  useEffect(() => {
    try {
      localStorage.setItem(LAST_TAB_KEY, tab);
    } catch {
      /* 기억하지 못해도 메뉴는 그대로 쓸 수 있다 */
    }
  }, [tab]);
  const [mine, setMine] = useState<DeckRow[]>([]);
  const [loginRequired, setLoginRequired] = useState(false);
  const [p1, setP1] = useState<DeckRow | null>(null);
  const [p2, setP2] = useState<AIChoice | null>(null);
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
  const [difficulty, setDifficulty] = useState<AIDifficulty>("auto");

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
        ai_deck: p2 === RANDOM_AI ? RANDOM_AI : p2.id,
        opponent,
        mode,
        ready_timeout_seconds: readyTimer,
        effect_timeout_seconds: effectTimer,
        ai_difficulty: difficulty,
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
          {/* 줄에 서 있으면 다른 탭을 보는 동안에도 계속 기다리고, 짝이 지어지면 이 탭으로 돌아온다. */}
          {(tab === "quick" || rememberedRoom("quick")) && (
            <div className="lobby-keep" hidden={tab !== "quick"}>
              <QuickPanel mine={mine} loginRequired={loginRequired} onRoom={() => setTab("room")} onMatched={() => setTab("quick")} />
            </div>
          )}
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
                  <DifficultySelect value={difficulty} onChange={setDifficulty} />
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
            <WatchPanel />
            <TutorialPanel />
            <RecordsPanel />
          </aside>
        )}
      </div>
    </main>
  );
}
