import { useCallback, useEffect, useRef, useState } from "react";
import { pushEnvelope, pushEvents, resetPlayback } from "../anim/playback";
import { useFx } from "../anim/fx";
import { syncReplayCatalog } from "../catalog";
import { t } from "../i18n";
import { PHASE_LABELS } from "../labels";
import { replayUrl, type ReplayTarget } from "../mode";
import { getJson } from "../net/http";
import type { PlayEnvelope, Side } from "../protocol";
import { usePlay } from "../store";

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
}

interface ReplayData {
  record: RecordRow;
  seat: Side;
  seats: Side[];
  frames: PlayEnvelope[];
}

export const RESULT_LABELS: Record<RecordRow["result"], string> = {
  win: t("승리"),
  loss: t("패배"),
  draw: t("무승부"),
  abandoned: t("중단"),
  playing: t("진행 중"),
};

/** 자동 재생: 장면 연출이 끝난 뒤 다음 장면까지 쉬는 시간 */
const AUTOPLAY_PAUSE_MS = 900;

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
  const [data, setData] = useState<ReplayData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [autoplay, setAutoplay] = useState(false);
  const shown = useRef<number | null>(null);
  const playing = useFx((s) => s.playing || s.behind);
  const frames = data?.frames ?? [];
  const last = Math.max(frames.length - 1, 0);

  useEffect(() => {
    let cancelled = false;
    const query = target.seat ? `?seat=${target.seat}` : "";
    getJson<ReplayData>(`/battlelog/play/api/replays/${encodeURIComponent(target.token)}/${query}`)
      .then((loaded) => {
        if (cancelled) return;
        if (!loaded.frames.length) {
          setError(t("리플레이 장면이 없습니다."));
          return;
        }
        syncReplayCatalog(target.token, loaded.frames);
        shown.current = null;
        setData(loaded);
        setIndex(0);
      })
      .catch((exception: Error) => !cancelled && setError(exception.message));
    return () => {
      cancelled = true;
    };
  }, [target.seat, target.token]);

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

  // 화면에서 나가면 재생 상태를 비운다.
  useEffect(() => () => resetPlayback(null), []);

  useEffect(() => {
    if (!autoplay || playing) return;
    if (index >= last) {
      setAutoplay(false);
      return;
    }
    const timer = setTimeout(() => setIndex((value) => Math.min(value + 1, last)), AUTOPLAY_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [autoplay, index, last, playing]);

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
    <div className="replay-bar" role="toolbar" aria-label={t("리플레이")}>
      <div className="replay-head">
        <span className="replay-tag">{t("리플레이")}</span>
        <span className="replay-scene">{sceneLabel(frames[index])}</span>
        {atEnd && <span className={`replay-result is-${record.result}`}>{RESULT_LABELS[record.result]}</span>}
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
          <a key={seat} className="replay-seat" href={replayUrl({ token: record.token, seat })}>
            {t("상대 시점")}
          </a>
        ))}
      </div>
    </div>
  );
}

/** 리플레이 중에는 보드 조작을 받지 않는다. */
export function replaySubmit() {
  usePlay.getState().flash(t("리플레이에서는 행동할 수 없습니다"));
}
