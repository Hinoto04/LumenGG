import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { pushEnvelope, pushEvents, resetPlayback } from "../anim/playback";
import { useFx } from "../anim/fx";
import { requestCards, syncReplayCatalog } from "../catalog";
import { t } from "../i18n";
import { PHASE_LABELS } from "../labels";
import { replayUrl, type ReplayTarget } from "../mode";
import { accountGet, accountPost, appBridge } from "../net/account";
import { getJson } from "../net/http";
import type { GameEvent, PlayEnvelope, Side } from "../protocol";
import { usePlay } from "../store";
import { RESULT_LABELS } from "./recordResult";
import { logEntries } from "../logEntries";
import { LogPanel, type ReplayLogEntry } from "./LogPanel";
import { setLogOpen, usePanels } from "./PanelToggle";
import { useReplayEvents } from "./TakenWindows";
import { ReplayChoice, replayAnswer } from "./ReplayChoice";
import { ReplayThought, thoughtsAt, type ReplayThoughts } from "./ReplayThought";

/** GET /battlelog/play/api/replays/<token>/ (서버 battlelog/play_records.py) */
export interface RecordRow {
  token: string;
  side: Side;
  result: "win" | "loss" | "draw" | "abandoned" | "playing";
  reason: string;
  turns: number;
  game_number: number;
  match_format: string;
  kind: "ai" | "pvp";
  me: { name: string; character: { id?: number; name?: string; icon_img?: string } };
  opponent: { name: string; character: { id?: number; name?: string; icon_img?: string }; controller: string };
  started_at: string | null;
  finished_at: string | null;
  replay: boolean;
  replay_url: string;
  /** 저장·공개 리플레이 목록에만 있다. */
  title?: string;
  public?: boolean;
  saved?: boolean;
  saved_at?: string | null;
  mine?: boolean;
  /** 내가 플레이한 게임의 상대 프로필(최근·저장). AI·비로그인 상대면 빈 문자열 */
  opponent_profile_url?: string;
}

interface SavedInfo {
  title: string;
  public: boolean;
  seat: Side;
  saved_at: string | null;
}

interface ReplayData {
  record: RecordRow;
  seat: Side;
  seats: Side[];
  frames: PlayEnvelope[];
  /** AI가 고를 때의 선택지와 확률. AI가 없거나 이 기능 전의 리플레이면 null */
  ai?: ReplayThoughts | null;
  can_save?: boolean;
  can_publish?: boolean;
  saved?: SavedInfo | null;
}

/** 자동 재생: 장면 연출이 끝난 뒤 다음 장면까지 쉬는 시간 */
const AUTOPLAY_PAUSE_MS = 900;
/** 플레이어의 선택을 보여 주는 장면은 읽을 수 있게 더 쉰다. */
const AUTOPLAY_CHOICE_MS = 2400;
/** AI 판단 패널을 펴 두었는지. 다음 리플레이에서도 그대로 연다. */
const THOUGHT_KEY = "lumen-play-replay-ai";

function savedThoughtOpen(): boolean {
  try {
    return localStorage.getItem(THOUGHT_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * 게임 전체 기록. 장면마다 그 장면까지 오는 사이의 이벤트가 들어 있으므로, 그 장면 상태로 항목을 만들고
 * 장면 번호를 붙인다(누르면 그 일이 끝난 장면으로 간다).
 */
function replayLog(frames: PlayEnvelope[]): ReplayLogEntry[] {
  const seen = new Set<number>();
  const entries: ReplayLogEntry[] = [];
  frames.forEach((frame, index) => {
    const fresh = (frame.events ?? []).filter((event) => !seen.has(event.seq));
    fresh.forEach((event) => seen.add(event.seq));
    for (const entry of logEntries(fresh, frame)) entries.push({ ...entry, frame: index });
  });
  return entries;
}

/** 장면마다 나뉜 이벤트를 한 줄로 잇는다(상대가 가져간 카드 창). */
function replayEvents(frames: PlayEnvelope[]): GameEvent[] {
  const bySeq = new Map<number, GameEvent>();
  for (const frame of frames) for (const event of frame.events ?? []) bySeq.set(event.seq, event);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

function sceneLabel(envelope: PlayEnvelope | undefined): string {
  const state = envelope?.state;
  if (!state) return "";
  const phase = state.phase ? (PHASE_LABELS[state.phase] ?? state.phase) : "";
  return state.turn ? t("{turn}턴 · {phase}", { turn: state.turn, phase }) : phase;
}

/**
 * 리플레이(지난 게임 다시 보기). 서버가 남긴 장면 envelope를 차례로 보드에 올린다.
 * 다음 장면으로 한 칸 갈 때는 그 사이 이벤트를 실제 대전처럼 재생하고, 건너뛸 때는 바로 그 장면을 보여 준다.
 * 장면은 그 자리에서 보이던 그대로라 상대의 비공개 카드는 리플레이에서도 가려져 있다.
 */
export function ReplayBar({ target }: { target: ReplayTarget }) {
  const [loaded, setData] = useState<ReplayData | null>(null);
  const [account, setAccount] = useState<Pick<ReplayData, "can_save" | "can_publish" | "saved"> | null>(null);
  const data = useMemo(() => (loaded && account ? { ...loaded, ...account } : loaded), [loaded, account]);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [autoplay, setAutoplay] = useState(false);
  const [panel, setPanel] = useState<"save" | "share" | null>(null);
  const shown = useRef<number | null>(null);
  const playing = useFx((s) => s.playing || s.behind);
  const frames = useMemo(() => loaded?.frames ?? [], [loaded]);
  const last = Math.max(frames.length - 1, 0);
  const logOpen = usePanels((s) => s.logOpen);
  const log = useMemo(() => replayLog(frames), [frames]);
  useEffect(() => {
    useReplayEvents.setState({ events: replayEvents(frames) });
    return () => useReplayEvents.setState({ events: null });
  }, [frames]);
  const answer = useMemo(() => replayAnswer(frames, index), [frames, index]);
  const ai = loaded?.ai ?? null;
  const [thoughtOpen, setThoughtOpen] = useState(savedThoughtOpen);
  const thinking = !!ai && thoughtOpen && thoughtsAt(ai, index).length > 0;
  // 시점은 페이지를 다시 열지 않고 바꾼다. 앱(WebView)에서 큰 리플레이를 새 페이지로 한 번 더 받으면
  // 이전 페이지의 장면까지 메모리에 남아 화면이 죽을 수 있다.
  const [seat, setSeat] = useState<Side | "">(target.seat);
  // 불러온 뒤 보여 줄 장면: 처음에는 주소의 at(타이밍 지정 공유), 시점을 바꿀 때는 보던 장면.
  // 두 자리의 장면은 같은 순간에 함께 기록되므로 번호가 맞는다.
  const keepIndex = useRef((target.at ?? 1) - 1);

  useEffect(() => {
    let cancelled = false;
    const query = seat ? `?seat=${seat}` : "";
    getJson<ReplayData>(`/battlelog/play/api/replays/${encodeURIComponent(target.token)}/${query}`)
      .then((loaded) => {
        if (cancelled) return;
        if (!loaded.frames.length) {
          setError(t("리플레이 장면이 없습니다."));
          return;
        }
        syncReplayCatalog(target.token, loaded.frames);
        requestCards(Object.values(loaded.ai?.cards ?? {}).map((card) => card.card_id));
        shown.current = null;
        setData(loaded);
        setIndex(Math.min(keepIndex.current, loaded.frames.length - 1));
        keepIndex.current = 0;
      })
      .catch((exception: Error) => !cancelled && setError(exception.message));
    return () => {
      cancelled = true;
    };
  }, [seat, target.token]);

  // 앱의 WebView에는 로그인이 없어 리플레이 응답의 저장 상태가 비어 있다. 앱을 거쳐 계정의 상태를 받는다.
  useEffect(() => {
    if (!appBridge()?.signedIn) return;
    let cancelled = false;
    accountGet<Pick<ReplayData, "can_save" | "can_publish" | "saved">>(
      `/battlelog/play/api/replays/${encodeURIComponent(target.token)}/account/`,
    )
      .then((account) => !cancelled && setAccount(account))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [target.token]);

  const toggleThought = () => {
    const next = !thoughtOpen;
    setThoughtOpen(next);
    if (next) setPanel(null);
    try {
      localStorage.setItem(THOUGHT_KEY, next ? "1" : "0");
    } catch {
      // 저장하지 못해도 이번 화면에서는 열린다.
    }
  };

  const switchSeat = (next: Side) => {
    if (!data) return;
    keepIndex.current = index;
    setAutoplay(false);
    setPanel(null);
    // 이전 시점의 장면을 먼저 놓아 메모리를 비운다.
    shown.current = null;
    resetPlayback(null);
    setData(null);
    setSeat(next);
    history.replaceState(history.state, "", replayUrl({ token: data.record.token, seat: next }));
  };

  // 장면 올리기: 바로 다음 장면이면 이벤트를 재생하고, 아니면 그 장면으로 바로 간다.
  useEffect(() => {
    const envelope = frames[index];
    if (!envelope) return;
    const previous = shown.current;
    shown.current = index;
    if (previous !== null && index === previous + 1) {
      pushEvents(envelope.events ?? []);
      pushEnvelope(envelope);
    } else {
      resetPlayback(envelope);
    }
  }, [frames, index]);

  // 화면에서 나가면 재생 상태와 기록 패널을 비운다.
  useEffect(
    () => () => {
      resetPlayback(null);
      setLogOpen(false);
    },
    [],
  );

  useEffect(() => {
    if (!autoplay || playing) return;
    if (index >= last) {
      setAutoplay(false);
      return;
    }
    const timer = setTimeout(() => setIndex((value) => Math.min(value + 1, last)), answer || thinking ? AUTOPLAY_CHOICE_MS : AUTOPLAY_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [answer, autoplay, index, last, playing, thinking]);

  const go = useCallback(
    (next: number) => {
      setAutoplay(false);
      setIndex(Math.max(0, Math.min(next, last)));
    },
    [last],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const element = event.target as HTMLElement | null;
      if (element?.closest?.("input:not([type='range']), textarea, select, [role='dialog']")) return;
      if (event.key === "ArrowRight") go(index + 1);
      else if (event.key === "ArrowLeft") go(index - 1);
      else if (event.key === "Home") go(0);
      else if (event.key === "End") go(last);
      else if (event.key === " ") setAutoplay((value) => !value);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, index, last]);

  if (error) {
    return (
      <div className="replay-error" role="alert">
        <p>{error}</p>
        <a className="btn-primary" href={location.pathname}>
          {t("로비로")}
        </a>
      </div>
    );
  }
  if (!data) return null;

  const record = data.record;
  const atEnd = index >= last;
  const otherSeats = data.seats.filter((seat) => seat !== data.seat);
  return (
    <>
    <div className="replay-bar" role="toolbar" aria-label={t("리플레이")}>
      <div className="replay-head">
        <span className="replay-tag">{t("리플레이")}</span>
        <span className="replay-scene">{sceneLabel(frames[index])}</span>
        {atEnd && <span className={`replay-result is-${record.result}`}>{RESULT_LABELS[record.result]}</span>}
        <button
          type="button"
          className={`replay-icon${data.saved ? " is-saved" : ""}`}
          aria-expanded={panel === "save"}
          aria-label={data.saved ? t("저장한 리플레이") : t("리플레이 저장")}
          title={data.saved ? t("저장한 리플레이") : t("리플레이 저장")}
          onClick={() => setPanel((value) => (value === "save" ? null : "save"))}
        >
          {data.saved ? "★" : "☆"}
        </button>
        {ai && (
          <button
            type="button"
            className="replay-icon replay-log"
            aria-expanded={thoughtOpen}
            title={t("AI가 무엇을 몇 %로 고르려 했는지 봅니다")}
            onClick={toggleThought}
          >
            {t("AI 판단")}
          </button>
        )}
        <button
          type="button"
          className="replay-icon replay-log"
          aria-expanded={logOpen}
          aria-label={t("기록")}
          title={t("기록")}
          onClick={() => setLogOpen(!logOpen)}
        >
          {t("기록")}
        </button>
        <button
          type="button"
          className="replay-icon"
          aria-expanded={panel === "share"}
          aria-label={t("공유")}
          title={t("공유")}
          onClick={() => {
            setAutoplay(false);
            setPanel((value) => (value === "share" ? null : "share"));
          }}
        >
          🔗
        </button>
        <a className="replay-exit" href={location.pathname} aria-label={t("리플레이 닫기")} title={t("리플레이 닫기")}>
          ✕
        </a>
      </div>
      <div className="replay-controls">
        <button type="button" onClick={() => go(0)} disabled={index === 0} aria-label={t("처음으로")} title={t("처음으로")}>
          ⏮
        </button>
        <button type="button" onClick={() => go(index - 1)} disabled={index === 0} aria-label={t("이전 장면")} title={t("이전 장면")}>
          ◀
        </button>
        <button
          type="button"
          className="replay-play"
          onClick={() => (atEnd ? (go(0), setAutoplay(true)) : setAutoplay((value) => !value))}
          aria-label={autoplay ? t("멈춤") : t("재생")}
          title={autoplay ? t("멈춤") : t("재생")}
        >
          {autoplay ? "⏸" : "▶"}
        </button>
        <button type="button" onClick={() => go(index + 1)} disabled={atEnd} aria-label={t("다음 장면")} title={t("다음 장면")}>
          ▶|
        </button>
        <input
          type="range"
          min={0}
          max={last}
          value={index}
          aria-label={t("장면")}
          onChange={(event) => go(Number(event.target.value))}
        />
        <span className="replay-count">
          {index + 1}/{frames.length}
        </span>
        {otherSeats.map((seat) => (
          <a
            key={seat}
            className="replay-seat"
            href={replayUrl({ token: record.token, seat })}
            onClick={(event) => {
              event.preventDefault();
              switchSeat(seat);
            }}
          >
            {t("상대 시점")}
          </a>
        ))}
      </div>
      {ai && thoughtOpen && !panel && <ReplayThought ai={ai} index={index} onJump={go} />}
      {panel === "share" && (
        <ReplayShare
          token={record.token}
          seat={data.seat}
          index={index}
          scene={`${sceneLabel(frames[index])} (${index + 1}/${frames.length})`}
          onDone={() => setPanel(null)}
        />
      )}
      {panel === "save" && (
        <ReplaySave
          key={data.saved ? "saved" : "new"}
          data={data}
          seat={data.seat}
          onSaved={(saved) => {
            setData((current) => (current ? { ...current, saved } : current));
            setAccount((current) => (current ? { ...current, saved } : current));
            if (saved) setPanel(null);
          }}
        />
      )}
    </div>
    {answer && !playing && <ReplayChoice key={index} envelope={frames[index]} answer={answer} />}
    {/* 리플레이 막대는 backdrop-filter라 고정 위치 자식의 기준이 되므로 기록 패널은 밖에 둔다. */}
    {frames[index] && (
        <LogPanel
          envelope={frames[index]}
          open={logOpen}
          onClose={() => setLogOpen(false)}
          replay={{ entries: log, frame: index, onJump: go }}
        />
      )}
    </>
  );
}

/**
 * 리플레이 주소 공유. "타이밍 지정"이면 지금 보고 있는 장면에서 시작하는 주소를 복사한다.
 * 재생 막대로 장면을 옮기면 시작 장면도 따라 바뀌므로, 보면서 고를 수 있다.
 */
function ReplayShare({ token, seat, index, scene, onDone }: { token: string; seat: Side; index: number; scene: string; onDone: () => void }) {
  const [timed, setTimed] = useState(false);
  const copy = async () => {
    const link = `${location.origin}${replayUrl({ token, seat, ...(timed ? { at: index + 1 } : {}) })}`;
    const copied = await copyText(link);
    usePlay.getState().flash(copied ? t("리플레이 링크를 복사했습니다") : link);
    if (copied) onDone();
  };
  return (
    <div className="replay-save" role="group" aria-label={t("리플레이 공유")}>
      <div className="record-chips" role="group" aria-label={t("시작 장면")}>
        <button type="button" aria-pressed={!timed} className={timed ? "" : "is-active"} onClick={() => setTimed(false)}>
          {t("처음부터")}
        </button>
        <button type="button" aria-pressed={timed} className={timed ? "is-active" : ""} onClick={() => setTimed(true)}>
          {t("타이밍 지정")}
        </button>
      </div>
      {timed && (
        <p className="replay-save-note">
          <b>{t("{scene}부터 봅니다.", { scene })}</b> {t("장면을 옮기면 시작할 곳이 바뀝니다.")}
        </p>
      )}
      <div className="replay-save-actions">
        <button type="button" className="btn-primary" onClick={copy}>
          {t("링크 복사")}
        </button>
      </div>
    </div>
  );
}

/**
 * 리플레이 저장. 저장한 리플레이는 보관 기간이 지나도 남고 로비의 "저장" 목록에 보인다.
 * 그 게임의 플레이어는 공개해서 다른 플레이어가 "공개" 목록에서 찾아 보게 할 수 있다.
 */
function ReplaySave({ data, seat, onSaved }: { data: ReplayData; seat: Side; onSaved: (saved: SavedInfo | null) => void }) {
  const saved = data.saved ?? null;
  const [title, setTitle] = useState(saved?.title ?? "");
  const [shared, setShared] = useState(saved?.public ?? false);
  const [busy, setBusy] = useState(false);
  const url = `/battlelog/play/api/replays/${encodeURIComponent(data.record.token)}`;
  const flash = (message: string) => usePlay.getState().flash(message);

  const save = () => {
    setBusy(true);
    accountPost<{ saved: SavedInfo }>(`${url}/save/`, { title, public: shared, seat })
      .then((result) => {
        onSaved(result.saved);
        flash(result.saved.public ? t("리플레이를 저장하고 공개했습니다") : t("리플레이를 저장했습니다"));
      })
      .catch((exception: Error) => flash(exception.message))
      .finally(() => setBusy(false));
  };
  const remove = () => {
    setBusy(true);
    accountPost(`${url}/unsave/`, {})
      .then(() => {
        onSaved(null);
        flash(t("저장을 해제했습니다"));
      })
      .catch((exception: Error) => flash(exception.message))
      .finally(() => setBusy(false));
  };

  if (!data.can_save) {
    return <p className="replay-save-note">{t("로그인하면 리플레이를 저장할 수 있습니다.")}</p>;
  }
  const versus = t("{me} vs {opponent}", { me: data.record.me.name, opponent: data.record.opponent.name });
  return (
    <form
      className="replay-save"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <input type="text" value={title} maxLength={80} placeholder={versus} aria-label={t("리플레이 제목")} onChange={(event) => setTitle(event.target.value)} />
      {data.can_publish ? (
        <label className="replay-save-public">
          <input type="checkbox" checked={shared} onChange={(event) => setShared(event.target.checked)} />
          {t("공개 리플레이 목록에 올리기")}
        </label>
      ) : (
        <p className="replay-save-note">{t("다른 플레이어의 리플레이는 나만 볼 수 있게 저장합니다.")}</p>
      )}
      <div className="replay-save-actions">
        {saved && (
          <button type="button" className="btn-ghost" disabled={busy} onClick={remove}>
            {t("저장 해제")}
          </button>
        )}
        <button type="submit" className="btn-primary" disabled={busy}>
          {saved ? t("변경 저장") : t("저장")}
        </button>
      </div>
    </form>
  );
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** 리플레이 중에는 보드 조작을 받지 않는다. */
