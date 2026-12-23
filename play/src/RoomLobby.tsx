import { useCallback, useEffect, useRef, useState } from "react";
import { DeckPicker, type DeckRow } from "./DeckPicker";
import { TimerSelect } from "./Lobby";
import { getJson, postJson, postLeaving } from "./net/http";
import { startTicker } from "./net/ticker";
import { LANGUAGE, plural, seconds as formatSeconds, t } from "./i18n";
import { playSound } from "./sound/sfx";
import { panelStyle } from "./profile";
import type { PlayerProfile } from "./protocol";
import { MATCH_FORMATS, matchFormatLabel, matchFormatsLabel, type MatchFormat } from "./matchFormat";

/**
 * 사람끼리 대전: 방(코드로 참가)과 퀵 매치. 각 플레이어는 자기 덱만 고른다.
 * 방은 비공개(초대 링크·코드로만)와 공개(공개 방 목록·퀵 매치로 누구나)로 만들 수 있다.
 * 서버: battlelog/play_rooms.py. 자리 토큰은 이 브라우저에만 보관하고 POST 본문으로만 보낸다.
 */

interface SeatView {
  present: boolean;
  name: string;
  /** 로그인한 플레이어가 꾸민 프로필(예전 서버는 보내지 않는다) */
  profile?: PlayerProfile | null;
  deck: { character: string; id?: number; name?: string } | null;
  ready: boolean;
  me: boolean;
}

export interface RoomView {
  code: string;
  kind: "room" | "quick";
  status: "waiting" | "started" | "closed";
  options: { mode?: string; ready_timeout_seconds?: number; effect_timeout_seconds?: number; format?: MatchFormat; formats?: MatchFormat[] };
  /** 공개 방인가(예전 서버는 보내지 않는다) */
  public?: boolean;
  seat: "host" | "guest" | null;
  seats: { host: SeatView; guest: SeatView };
  error: string;
  play_url?: string;
  /** 퀵 매치 대기 중: 지금 같은 진행 방식으로 매칭을 기다리는 플레이어 수(나 포함) */
  quick_waiting?: number;
}

interface RoomResponse {
  ok: boolean;
  token: string;
  room: RoomView;
}

const ROOM_KEY = "lumen-play-room";
const POLL_MS = 1500;
/** 응답이 없는 갱신을 이만큼 기다린 뒤 새로 보낸다(느린 연결에서 요청이 쌓이지 않게) */
const POLL_TIMEOUT_MS = 8000;

interface StoredRoom {
  code: string;
  token: string;
  kind: "room" | "quick";
}

function storedRoom(): StoredRoom | null {
  try {
    const value = JSON.parse(localStorage.getItem(ROOM_KEY) ?? "null") as StoredRoom | null;
    return value?.code && value?.token ? value : null;
  } catch {
    return null;
  }
}

function storeRoom(value: StoredRoom | null) {
  try {
    if (value) localStorage.setItem(ROOM_KEY, JSON.stringify(value));
    else localStorage.removeItem(ROOM_KEY);
  } catch {
    /* 저장하지 못하면 새로고침 때 방을 다시 찾지 못할 뿐이다 */
  }
}

/** 퀵 매치가 공개 방의 빈자리에 넣어 준 방을 이 브라우저의 방으로 기억한다(방 탭이 이어받는다). */
export function adoptRoom(code: string, token: string) {
  storeRoom({ code, token, kind: "room" });
}

/** 이 브라우저가 참가 중인 방(새로고침해도 이어진다) */
export function rememberedRoom(kind: "room" | "quick"): StoredRoom | null {
  const room = storedRoom();
  return room?.kind === kind ? room : null;
}

const api = (code: string, action: string) => `/battlelog/play/api/rooms/${encodeURIComponent(code)}/${action}/`;

/** 퀵 매치가 잡히면 다른 탭·창을 보고 있어도 알 수 있게 알리고, 잠깐 보여 준 뒤 대전으로 옮긴다. */
const MATCHED_DELAY_MS = 1600;

/** 매칭을 시작하는 버튼을 누를 때(사용자 동작) 브라우저 알림 권한을 묻는다. */
function askNotificationPermission() {
  try {
    if ("Notification" in window && Notification.permission === "default") void Notification.requestPermission();
  } catch {
    /* 알림을 못 쓰는 브라우저(일부 WebView)는 소리·제목으로만 알린다 */
  }
}

function notifyMatched(opponent: string) {
  const body = opponent ? t("상대: {character}", { character: opponent }) : t("대전을 시작합니다…");
  playSound("prompt");
  document.title = `● ${t("매칭 완료!")}`;
  try {
    navigator.vibrate?.([120, 60, 120]);
  } catch {
    /* 진동이 없는 기기 */
  }
  try {
    if ("Notification" in window && Notification.permission === "granted" && document.visibilityState !== "visible") {
      new Notification(t("매칭 완료!"), { body, tag: "lumen-quick-match" });
    }
  } catch {
    /* 알림 생성이 막힌 환경(모바일 Chrome 등은 서비스 워커가 필요하다) */
  }
}

/** 참가 중인 방(퀵 매치 포함)을 주기적으로 갱신하고, 대전이 시작되면 내 좌석으로 옮긴다. */
function useRoom(initial: StoredRoom | null) {
  const [joined, setJoined] = useState<StoredRoom | null>(initial);
  const [room, setRoom] = useState<RoomView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const leaving = useRef(false);
  const moving = useRef(false);
  /** 이 화면에서 대전 시작 전 상태를 본 적이 있는가(이미 시작된 옛 방으로 끌려가지 않게 한다) */
  const sawOpen = useRef(false);

  const apply = useCallback((data: RoomResponse, kind: "room" | "quick") => {
    const next = { code: data.room.code, token: data.token, kind };
    if (data.room.status === "closed") {
      storeRoom(null);
      setJoined(next);
      setRoom(data.room);
      if (data.room.error) setError(data.room.error);
      return;
    }
    if (data.room.status === "started") {
      // 시작된 방은 다시 저장하지 않는다. 저장해 두면 매칭 후 대기 중의 갱신이 방을 되살려,
      // 나중에 로비에 들어올 때마다 끝난 대전으로 강제로 옮겨졌다(나가기도 누를 수 없었다).
      storeRoom(null);
      if (!sawOpen.current && !moving.current) {
        // 예전 버전이 남긴, 이미 시작된 방: 옮기지 않고 잊는다.
        setJoined(null);
        setRoom(null);
        return;
      }
    } else {
      sawOpen.current = true;
      storeRoom(next);
    }
    setJoined(next);
    setRoom(data.room);
    if (data.room.status === "started" && data.room.play_url && !moving.current) {
      moving.current = true;
      storeRoom(null);
      const url = data.room.play_url;
      if (kind === "quick") {
        const rival = data.room.seat === "guest" ? data.room.seats.host : data.room.seats.guest;
        notifyMatched(rival.deck?.character ?? "");
        setTimeout(() => location.assign(url), MATCHED_DELAY_MS);
      } else {
        location.assign(url);
      }
    }
  }, []);

  useEffect(() => {
    if (!joined) return;
    let alive = true;
    let sentAt = 0;
    const tick = async () => {
      if (sentAt && Date.now() - sentAt < POLL_TIMEOUT_MS) return;
      const mine = (sentAt = Date.now());
      try {
        const data = await postJson<RoomResponse>(api(joined.code, "state"), { token: joined.token });
        if (alive && !leaving.current) apply(data, joined.kind);
      } catch (exception) {
        if (alive) setError((exception as Error).message);
      } finally {
        if (sentAt === mine) sentAt = 0;
      }
    };
    void tick();
    const stop = startTicker(() => void tick(), POLL_MS);
    const onVisible = () => document.visibilityState === "visible" && void tick();
    // 창을 닫으면 바로 줄에서 빠진다(떠난 사람과 짝지어지지 않게). 새로고침이면 다음 갱신이 순서 그대로 되돌린다.
    const onLeave = () => postLeaving(api(joined.code, "away"), { token: joined.token });
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pagehide", onLeave);
    return () => {
      alive = false;
      stop();
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pagehide", onLeave);
    };
  }, [joined?.code, joined?.token]); // eslint-disable-line react-hooks/exhaustive-deps

  const call = async (action: string, body: Record<string, unknown> = {}) => {
    if (!joined) return;
    setError(null);
    try {
      const data = await postJson<RoomResponse>(api(joined.code, action), { token: joined.token, ...body });
      sawOpen.current = true;
      apply(data, joined.kind);
    } catch (exception) {
      setError((exception as Error).message);
    }
  };

  const leave = async () => {
    if (!joined) return;
    leaving.current = true;
    try {
      const data = await postJson<RoomResponse>(api(joined.code, "leave"), { token: joined.token });
      if (data.room?.status === "started" && data.room.play_url) {
        // 취소하는 사이 짝이 지어졌다. 상대가 혼자 남지 않게 대전으로 옮긴다.
        leaving.current = false;
        apply(data, joined.kind);
        return;
      }
    } catch {
      /* 이미 닫힌 방이어도 화면에서는 나간다 */
    }
    storeRoom(null);
    setJoined(null);
    setRoom(null);
    leaving.current = false;
  };

  /** 방 만들기·참가·퀵 매치 시작처럼 사용자가 방금 들어간 응답: 바로 시작됐어도 대전으로 옮긴다. */
  const applyJoined = useCallback((data: RoomResponse, kind: "room" | "quick") => {
    sawOpen.current = true;
    apply(data, kind);
  }, [apply]);

  return { joined, room, error, setError, apply: applyJoined, call, leave };
}

function SeatCard({ seat, label }: { seat: SeatView; label: string }) {
  const panel = panelStyle(seat.profile?.panel);
  return (
    <div
      className={`room-seat ${seat.me ? "is-me" : ""} ${seat.ready ? "is-ready" : ""} ${panel ? "has-panel" : ""}`}
      style={panel}
    >
      <span className="room-seat-label">{label}</span>
      {seat.present ? (
        <>
          <b className="room-seat-name">
            {seat.profile?.icon && <img src={seat.profile.icon} alt="" draggable={false} />}
            {seat.name || t("플레이어")}
          </b>
          <span className="muted">
            {seat.deck ? (seat.me ? `${seat.deck.character} · ${seat.deck.name ?? ""}` : t("{character} 덱", { character: seat.deck.character })) : t("덱을 고르는 중")}
          </span>
          <span className={`room-ready ${seat.ready ? "is-on" : ""}`}>{seat.ready ? t("준비 완료") : t("준비 전")}</span>
        </>
      ) : (
        <span className="muted">{t("상대를 기다리는 중…")}</span>
      )}
    </div>
  );
}

/** 공개 방 목록의 한 줄(서버 play_rooms.public_rooms) */
interface PublicRoomRow {
  code: string;
  host_name: string;
  character: string;
  host_ready: boolean;
  mode: "automatic" | "manual";
  ready_timeout_seconds?: number | null;
  effect_timeout_seconds?: number | null;
  format?: MatchFormat | null;
  created_at: string;
  mine: boolean;
}

const PUBLIC_LIST_MS = 10000;

/** 방을 만든 지 얼마나 됐는지("방금", "3분 전"). 마우스를 올리면 만든 시각을 보여 준다. */
function createdAgo(value: string, now: number): { text: string; title: string } {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return { text: "", title: "" };
  const locale = LANGUAGE === "ko" ? "ko-KR" : LANGUAGE === "ja" ? "ja-JP" : "en-US";
  const title = date.toLocaleString(locale, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const minutes = Math.floor((now - date.getTime()) / 60000);
  if (minutes < 1) return { text: t("방금"), title };
  if (minutes < 60) return { text: plural(minutes, "{n}분 전", ["{n} min ago", "{n} min ago"], "{n}分前"), title };
  const hours = Math.floor(minutes / 60);
  return { text: plural(hours, "{n}시간 전", ["{n} hour ago", "{n} hours ago"], "{n}時間前"), title };
}

function roomRules(mode: string | undefined, ready?: number | null, effect?: number | null): string {
  if (mode === "manual") return t("수동(샌드박스)");
  return `${t("자동 판정")} · ${t("레디 {ready} · 효과 선택 {effect}", {
    ready: ready ? formatSeconds(ready) : t("제한 없음"),
    effect: effect ? formatSeconds(effect) : t("제한 없음"),
  })}`;
}

/** 로비의 공개 방 목록: 들어갈 수 있는(대기 중 · 빈자리 · 방장 접속 중) 공개 방. 10초마다, 또는 눌러서 새로 고친다. */
function PublicRoomList({ busy, onJoin }: { busy: boolean; onJoin: (code: string) => void }) {
  const [rows, setRows] = useState<PublicRoomRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [now, setNow] = useState(Date.now());

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getJson<{ rooms: PublicRoomRow[] }>("/battlelog/play/api/rooms/public/");
      setRows(data.rooms);
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      setNow(Date.now());
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, PUBLIC_LIST_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <section className="lobby-card public-rooms" aria-label={t("공개 방 목록")}>
      <div className="lobby-card-head">
        <h2>{t("공개 방 목록")}</h2>
        <button type="button" className="btn-ghost" disabled={loading} onClick={() => void load()}>
          {loading ? t("불러오는 중…") : t("새로고침")}
        </button>
      </div>
      {failed && !rows ? (
        <p className="muted">{t("공개 방 목록을 불러오지 못했습니다.")}</p>
      ) : rows === null ? (
        <p className="muted">{t("불러오는 중…")}</p>
      ) : rows.length === 0 ? (
        <p className="muted">{t("기다리는 공개 방이 없습니다. 공개 방을 만들거나 퀵 매치를 해 보세요.")}</p>
      ) : (
        <ul className="public-room-list">
          {rows.map((row) => {
            const ago = createdAgo(row.created_at, now);
            return (
              <li key={row.code}>
                <span className="public-room-who">
                  <b>{row.character || t("덱 미정")}</b>
                  <span>{row.host_name || t("플레이어")}</span>
                </span>
                <span className="public-room-rules muted">
                  {roomRules(row.mode, row.ready_timeout_seconds, row.effect_timeout_seconds)}
                  {row.format && <> · {matchFormatLabel(row.format)}</>}
                  {row.host_ready && <> · {t("방장 준비 완료")}</>}
                </span>
                <time className="public-room-time muted" dateTime={row.created_at} title={ago.title}>
                  {ago.text}
                </time>
                <button type="button" className="btn-primary" disabled={busy || row.mine} onClick={() => onJoin(row.code)}>
                  {row.mine ? t("내 방") : t("들어가기")}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** 방 만들기 · 코드로 참가 · 대기실 */
export function RoomPanel({ mine, loginRequired }: { mine: DeckRow[]; loginRequired: boolean }) {
  const invited = new URLSearchParams(location.search).get("room")?.toUpperCase() ?? "";
  const remembered = rememberedRoom("room");
  const { joined, room, error, setError, apply, call, leave } = useRoom(
    remembered && (!invited || remembered.code === invited) ? remembered : null,
  );
  const [deck, setDeck] = useState<DeckRow | null>(null);
  const [mode, setMode] = useState<"automatic" | "manual">("automatic");
  const [readyTimer, setReadyTimer] = useState(10);
  const [effectTimer, setEffectTimer] = useState(30);
  const [code, setCode] = useState(invited);
  const [isPublic, setIsPublic] = useState(false);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  // 방장: 공개 방에 상대가 들어오면 소리로 알린다(목록·퀵 매치로 모르는 사람이 들어온다).
  const guestPresent = !!room?.seats.guest.present;
  const hadGuest = useRef(guestPresent);
  useEffect(() => {
    if (guestPresent && !hadGuest.current && room?.seat === "host" && room.status === "waiting") playSound("prompt");
    hadGuest.current = guestPresent;
  }, [guestPresent]); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      apply(
        await postJson<RoomResponse>("/battlelog/play/api/rooms/", {
          deck_id: deck?.id,
          mode,
          ready_timeout_seconds: readyTimer,
          effect_timeout_seconds: effectTimer,
          public: isPublic,
        }),
        "room",
      );
    } catch (exception) {
      setError((exception as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const join = async (chosen?: string) => {
    const target = (chosen ?? code).trim().toUpperCase();
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      apply(await postJson<RoomResponse>(api(target, "join"), { deck_id: deck?.id }), "room");
    } catch (exception) {
      setError((exception as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (joined && room && room.status !== "closed") {
    const me = room.seat === "guest" ? room.seats.guest : room.seats.host;
    const link = `${location.origin}/battlelog/simulator/?room=${room.code}`;
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(link);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      } catch {
        setCopied(false);
      }
    };
    return (
      <section className="lobby-card room-card lobby-split">
        <div className="lobby-pane">
          <div className="room-head">
            <span className="muted">{t("방 코드")}</span>
            <strong className="room-code">{room.code}</strong>
            <button type="button" className="btn-secondary" onClick={copy}>
              {copied ? t("복사됨") : t("초대 링크 복사")}
            </button>
          </div>
          <p className="muted">
            {roomRules(room.options.mode, room.options.ready_timeout_seconds, room.options.effect_timeout_seconds)}
            {room.options.format && <> · {matchFormatLabel(room.options.format)}</>}
          </p>
          {room.public != null && (
            <div className="room-visibility">
              <span className={`room-visibility-badge ${room.public ? "is-public" : ""}`}>
                {room.public ? t("공개 방") : t("비공개 방")}
              </span>
              {room.seat === "host" && room.status === "waiting" && (
                <button type="button" className="btn-ghost" onClick={() => call("visibility", { public: !room.public })}>
                  {room.public ? t("비공개로 바꾸기") : t("공개로 바꾸기")}
                </button>
              )}
              {room.seat === "host" && room.public && !room.seats.guest.present && (
                <span className="muted">{t("공개 방 목록과 퀵 매치로 상대가 들어올 수 있습니다.")}</span>
              )}
            </div>
          )}
          <div className="room-seats">
            <SeatCard seat={room.seats.host} label={t("방장 (P1)")} />
            <SeatCard seat={room.seats.guest} label={t("참가자 (P2)")} />
          </div>
        </div>
        <div className="lobby-pane">
          {room.status === "started" ? (
            <p>{t("대전을 시작합니다…")}</p>
          ) : (
            <>
              <DeckPicker
                // 퀵 매치로 들어온 방처럼 덱이 이미 정해진 채 들어오면 고르기 목록을 접은 채로 다시 그린다.
                key={me.deck?.id ?? "none"}
                label={t("내 덱")}
                value={
                  deck ?? (me.deck?.id ? ({ id: me.deck.id, name: me.deck.name ?? "", character: me.deck.character } as DeckRow) : null)
                }
                onChange={(chosen) => {
                  setDeck(chosen);
                  void call("deck", { deck_id: chosen.id });
                }}
                mine={mine}
                loginRequired={loginRequired}
              />
              <div className="lobby-row">
                <button type="button" className="btn-ghost" onClick={leave}>
                  {room.seat === "host" ? t("방 닫기") : t("나가기")}
                </button>
                <button
                  type="button"
                  className={me.ready ? "btn-secondary" : "btn-primary"}
                  disabled={!me.deck}
                  onClick={() => call("ready", { ready: !me.ready })}
                >
                  {me.ready ? t("준비 취소") : t("준비 완료")}
                </button>
              </div>
              <p className="muted">{t("두 플레이어가 모두 덱을 고르고 준비하면 대전이 시작됩니다.")}</p>
            </>
          )}
        </div>
        {(room.error || error) && <p className="lobby-error">{room.error || error}</p>}
      </section>
    );
  }

  return (
    <>
    <section className="lobby-card lobby-split">
      {joined && room?.status === "closed" && <p className="lobby-error">{t("방이 닫혔습니다.")}</p>}
      <div className="lobby-pane">
        <DeckPicker label={t("내 덱")} value={deck} onChange={setDeck} mine={mine} loginRequired={loginRequired} />
      </div>
      <div className="lobby-pane">
        <div className="room-split">
          <div className="room-box">
            <h2>{t("방 만들기")}</h2>
            <div className="lobby-row segmented" role="radiogroup" aria-label={t("대전 방식")}>
              {(
                [
                  ["automatic", t("자동 판정")],
                  ["manual", t("수동(샌드박스)")],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={mode === value}
                  className={mode === value ? "is-active" : ""}
                  onClick={() => setMode(value)}
                >
                  {label}
                </button>
              ))}
            </div>
            {mode === "automatic" && (
              <div className="lobby-row lobby-timers">
                <TimerSelect label={t("레디 제한")} value={readyTimer} onChange={setReadyTimer} />
                <TimerSelect label={t("효과 선택 제한")} value={effectTimer} onChange={setEffectTimer} />
              </div>
            )}
            <div className="lobby-row segmented" role="radiogroup" aria-label={t("공개 범위")}>
              {(
                [
                  [false, t("비공개 방")],
                  [true, t("공개 방")],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={String(value)}
                  type="button"
                  role="radio"
                  aria-checked={isPublic === value}
                  className={isPublic === value ? "is-active" : ""}
                  onClick={() => setIsPublic(value)}
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="muted room-visibility-hint">
              {isPublic
                ? t("공개 방은 로비의 공개 방 목록과 퀵 매치로 누구나 들어올 수 있습니다.")
                : t("비공개 방은 초대 링크나 코드로만 들어올 수 있습니다.")}
            </p>
            <button type="button" className="btn-primary" disabled={busy} onClick={create}>
              {t("방 만들기")}
            </button>
          </div>
          <div className="room-box">
            <h2>{t("코드로 참가")}</h2>
            <div className="room-join">
              <input
                className="room-code-input"
                value={code}
                maxLength={8}
                placeholder={t("방 코드")}
                onChange={(event) => setCode(event.target.value.toUpperCase())}
                aria-label={t("방 코드")}
              />
              <button type="button" className="btn-primary" disabled={busy || code.trim().length < 4} onClick={() => void join()}>
                {t("참가")}
              </button>
            </div>
          </div>
        </div>
        <p className="muted">{t("덱은 방에 들어간 뒤에 골라도 됩니다. 상대에게는 내 덱의 캐릭터만 보입니다.")}</p>
      </div>
      {error && <p className="lobby-error">{error}</p>}
    </section>
    <PublicRoomList busy={busy} onJoin={(target) => void join(target)} />
    </>
  );
}

const QUICK_COUNT_MS = 5000;

interface QuickCounts {
  waiting: number;
  /** 진행 방식별 대기 인원(예전 서버는 보내지 않는다) */
  formats?: Partial<Record<MatchFormat, number>>;
}

/** 퀵 매치 메뉴: 지금 매칭을 기다리는 플레이어 수(대기 중이 아닐 때만 따로 묻는다). */
function useQuickWaitingCount(active: boolean): QuickCounts | null {
  const [count, setCount] = useState<QuickCounts | null>(null);
  useEffect(() => {
    if (!active) return;
    let alive = true;
    const load = async () => {
      try {
        const response = await fetch("/battlelog/play/api/quick/status/", { credentials: "same-origin" });
        const data = (await response.json()) as { ok?: boolean } & Partial<QuickCounts>;
        if (alive && data.ok) setCount({ waiting: Number(data.waiting ?? 0), formats: data.formats });
      } catch {
        /* 숫자를 못 받으면 표시하지 않는다 */
      }
    };
    void load();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, QUICK_COUNT_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [active]);
  return count;
}

const FORMATS_KEY = "lumen-play-quick-formats";
/** 하나만 고르던 예전 버전이 남긴 값 */
const LEGACY_FORMAT_KEY = "lumen-play-quick-format";

const isFormat = (value: unknown): value is MatchFormat => MATCH_FORMATS.some(([format]) => format === value);

function savedFormats(): MatchFormat[] {
  try {
    const list = JSON.parse(localStorage.getItem(FORMATS_KEY) || "null");
    if (Array.isArray(list)) {
      const formats = MATCH_FORMATS.map(([format]) => format).filter((format) => list.includes(format));
      if (formats.length) return formats;
    }
    const legacy = localStorage.getItem(LEGACY_FORMAT_KEY);
    if (isFormat(legacy)) return [legacy];
  } catch {
    /* 기본값을 쓴다 */
  }
  return ["single"];
}

function saveFormats(formats: MatchFormat[]) {
  try {
    localStorage.setItem(FORMATS_KEY, JSON.stringify(formats));
  } catch {
    /* 다음에 기본값으로 돌아갈 뿐이다 */
  }
}

/** 방식 하나를 켜고 끈다. 마지막 하나는 끌 수 없다. 순서는 MATCH_FORMATS를 따른다. */
export function toggleFormat(formats: MatchFormat[], format: MatchFormat): MatchFormat[] {
  const on = formats.includes(format);
  if (on && formats.length === 1) return formats;
  return MATCH_FORMATS.map(([value]) => value).filter((value) => (value === format ? !on : formats.includes(value)));
}

/** 퀵 매치: 덱만 정하면 같은 때 기다리는 다른 플레이어와 짝을 짓는다. */
export function QuickPanel({
  mine,
  loginRequired,
  onRoom,
  onMatched,
}: {
  mine: DeckRow[];
  loginRequired: boolean;
  /** 퀵 매치가 공개 방의 빈자리에 넣어 주면 방 탭으로 옮긴다. */
  onRoom?: () => void;
  /** 짝이 지어졌다(다른 탭을 보고 있었으면 이 탭으로 돌아온다). */
  onMatched?: () => void;
}) {
  const { joined, room, error, setError, apply, leave } = useRoom(rememberedRoom("quick"));
  const [deck, setDeck] = useState<DeckRow | null>(null);
  const [formats, setFormats] = useState<MatchFormat[]>(savedFormats);
  const [busy, setBusy] = useState(false);
  const [since, setSince] = useState<number>(Date.now());
  const [, tick] = useState(0);

  const waiting = !!joined && room?.status === "waiting";
  const matched = !!joined && room?.status === "started";
  useEffect(() => {
    if (matched) onMatched?.();
  }, [matched]); // eslint-disable-line react-hooks/exhaustive-deps
  // 줄에 서 있는 동안 공개 방으로 옮겨졌는데 아직 시작 전이면 방 탭의 대기실로 간다.
  const movedToRoom = waiting && room?.kind === "room";
  useEffect(() => {
    if (!movedToRoom || !joined || !onRoom) return;
    adoptRoom(joined.code, joined.token);
    onRoom();
  }, [movedToRoom]); // eslint-disable-line react-hooks/exhaustive-deps
  const idleCount = useQuickWaitingCount(!joined || room?.status === "closed");
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => tick((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  const start = async () => {
    if (!deck) return;
    askNotificationPermission();
    setBusy(true);
    setError(null);
    setSince(Date.now());
    try {
      const data = await postJson<RoomResponse>("/battlelog/play/api/quick/", { deck_id: deck.id, formats, rooms: true });
      if (data.room.kind === "room" && data.room.status === "waiting" && onRoom) {
        // 기다리는 공개 방에 들어갔다: 방장이 준비하면 시작한다. 대기실은 방 탭이 보여 준다.
        adoptRoom(data.room.code, data.token);
        playSound("prompt");
        onRoom();
        return;
      }
      apply(data, "quick");
    } catch (exception) {
      setError((exception as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (matched && room) {
    const rival = room.seat === "guest" ? room.seats.host : room.seats.guest;
    return (
      <section className="lobby-card quick-card quick-matched" role="status">
        <strong className="quick-matched-title">{t("매칭 완료!")}</strong>
        <p>
          {rival.deck?.character
            ? t("상대: {name} · {character}", { name: rival.name || t("플레이어"), character: rival.deck.character })
            : rival.name}
        </p>
        <p className="muted">{t("대전을 시작합니다…")}</p>
      </section>
    );
  }

  if (waiting) {
    const seconds = Math.max(0, Math.floor((Date.now() - since) / 1000));
    return (
      <section className="lobby-card quick-card">
        <div className="quick-spinner" aria-hidden />
        <p>
          {t("상대를 찾는 중…")} <span className="muted">{formatSeconds(seconds)}</span>
        </p>
        {room?.quick_waiting != null && (
          <p className="quick-count">{t("지금 매칭 중인 플레이어 {n}명", { n: room.quick_waiting })}</p>
        )}
        <p className="muted">
          {t("{character} 덱", { character: room?.seats.host.deck?.character ?? "" })}
          {room?.options.formats?.length ? (
            <> · {matchFormatsLabel(room.options.formats)}</>
          ) : (
            room?.options.format && <> · {matchFormatLabel(room.options.format)}</>
          )}{" "}
          · {t("자동 판정 · 레디 10초 · 효과 선택 30초")}
        </p>
        <button type="button" className="btn-ghost" onClick={leave}>
          {t("매칭 취소")}
        </button>
        {error && <p className="lobby-error">{error}</p>}
      </section>
    );
  }

  return (
    <section className="lobby-card lobby-split">
      <div className="lobby-pane">
        <DeckPicker label={t("내 덱")} value={deck} onChange={setDeck} mine={mine} loginRequired={loginRequired} />
      </div>
      <div className="lobby-pane">
        <p className="muted">
          {t("덱과 진행 방식을 정하면 고른 방식 중 하나로 기다리는 다른 플레이어와 자동 판정으로 대전합니다(레디 10초 · 효과 선택 30초).")}
        </p>
        <div className="lobby-row segmented quick-formats" role="group" aria-label={t("진행 방식(여러 개 선택 가능)")}>
          {MATCH_FORMATS.map(([value, label, hint]) => {
            const waitingHere = idleCount?.formats?.[value];
            const on = formats.includes(value);
            return (
              <button
                key={value}
                type="button"
                role="checkbox"
                aria-checked={on}
                className={on ? "is-active" : ""}
                onClick={() => {
                  const next = toggleFormat(formats, value);
                  setFormats(next);
                  saveFormats(next);
                }}
              >
                <span>{label}</span>
                <small>{hint}</small>
                {waitingHere ? <em className="quick-format-count">{t("{n}명 대기", { n: waitingHere })}</em> : null}
              </button>
            );
          })}
        </div>
        <p className="muted">{t("기다리는 상대가 없으면 공개 방의 빈자리에 들어가고, 공개 방도 없으면 새로 기다립니다.")}</p>
        <p className="muted quick-formats-hint">
          {formats.length === MATCH_FORMATS.length
            ? t("어느 방식이든 매칭됩니다.")
            : formats.length > 1
              ? t("{formats} 중 어느 방식이든 매칭됩니다.", { formats: matchFormatsLabel(formats) })
              : t("상관없다면 여러 방식을 함께 고르세요. 더 빨리 매칭됩니다.")}
        </p>
        {idleCount != null && (
          <p className="quick-count">
            {idleCount.waiting > 0 ? t("지금 매칭 중인 플레이어 {n}명", { n: idleCount.waiting }) : t("지금 매칭 중인 플레이어가 없습니다")}
          </p>
        )}
        <button type="button" className="btn-primary lobby-start" disabled={busy || !deck} onClick={start}>
          {busy ? t("찾는 중…") : t("퀵 매치 시작")}
        </button>
        {room?.status === "started" && <p>{t("대전을 시작합니다…")}</p>}
      </div>
      {error && <p className="lobby-error">{error}</p>}
    </section>
  );
}
