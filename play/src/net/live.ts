import { create } from "zustand";
import { announceAi, rememberSlow, runAiJob, stopAi, syncAi } from "../ai/host";
import { pushEnvelope, pushEvents, resetPlayback } from "../anim/playback";
import { syncCatalog } from "../catalog";
import { installErrorReporter } from "./report";
import { rememberGame } from "./lastGame";
import { abandonPredictions, acknowledge, predict, predictCommand, predictManual, reject, resetPredictions } from "./optimistic";
import type { LiveTarget } from "../mode";
import type { ClientMessage, GameEvent, LegalAction, PlayCommand, PlayEnvelope, Role, ServerMessage, Side, ZoneName } from "../protocol";
import { usePlay } from "../store";
import { LANGUAGE, t } from "../i18n";

export type LiveStatus = "connecting" | "open" | "reconnecting" | "closed";

interface LiveStore {
  status: LiveStatus;
  /** 보낸 명령의 결과(새 상태)를 기다리는 중. 그동안 조작을 막는다. */
  busy: boolean;
  /** 최근 이벤트. seq 순. */
  events: GameEvent[];
  /** 더 진행할 수 없는 이유(세션 없음, 수동 모드 전환 등) */
  fatal: string | null;
  /** 역할별 접속 수. 서버가 접속·종료 때마다 보낸다. */
  presence: Partial<Record<Role, number>> | null;
}

export const useLive = create<LiveStore>(() => ({
  status: "connecting",
  busy: false,
  events: [],
  fatal: null,
  presence: null,
}));

export type Selections = NonNullable<PlayCommand["selections"]>;

const EVENT_KEEP = 300;
const COMMAND_TIMEOUT_MS = 15000;

function uid(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

function socketUrl(target: LiveTarget): string {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const query = new URLSearchParams({ seat: target.seat, seat_token: target.token, language: LANGUAGE });
  if (target.judge) {
    // 운영자 관전: 서버가 토큰을 확인해 카드 공개 여부를 정한다(조작 권한은 없다).
    query.set("seat", target.judge.reveal ? "judge" : "judge-hidden");
    query.set("seat_token", target.judge.token);
  }
  return `${scheme}://${location.host}/ws/battlelog/simulator/${encodeURIComponent(target.view)}/?${query}`;
}

interface Connection {
  target: LiveTarget;
  manual: (action: string, payload: Record<string, unknown>) => void;
  submit: (action: LegalAction, selections?: Selections) => void;
  apply: (envelope: PlayEnvelope) => void;
  seen: (clockId: string) => void;
  practice: (message: Parameters<typeof sendPractice>[0]) => void;
  close: () => void;
}

let current: Connection | null = null;

/** 지금 접속한 좌석. HTTP 요청(덱 준비)에 쓴다. */
export function currentTarget(): LiveTarget | null {
  return current?.target ?? null;
}

/** HTTP 응답으로 받은 상태를 WebSocket 소식보다 먼저 반영한다. */
export function applyEnvelope(envelope: PlayEnvelope): void {
  current?.apply(envelope);
}

/**
 * 덱 준비 중인 envelope에는 엔진 필드가 없다. 화면이 같은 모양을 기대할 수 있게 채운다.
 */
export function normalizeEnvelope(envelope: PlayEnvelope): PlayEnvelope {
  const preparing = envelope.preparation?.status === "editing";
  if (!preparing && envelope.mode === "automatic") return labelPracticeActions(envelope);
  // 덱 준비 중이거나 수동 모드: 엔진이 없으므로 행동 목록·타이머·엔진 상태를 비워 둔다.
  return {
    ...envelope,
    legal_actions: envelope.legal_actions ?? [],
    pending_decision: null,
    clocks: null,
    engine_status: { status: preparing ? "preparing" : "running", step: null, winner: null, reason: "" },
  };
}

/**
 * 훈련장: 한 화면이 양쪽 자리의 행동을 함께 받는다(LegalAction.seat). 상대 자리의 행동은 이름 앞에
 * "상대 ·"를 붙여 구분한다(양쪽에 같은 "단계 넘기기"가 있을 수 있다).
 */
function labelPracticeActions(envelope: PlayEnvelope): PlayEnvelope {
  if (!envelope.practice?.enabled) return envelope;
  const me = envelope.role === "p2" ? "p2" : "p1";
  const decision = envelope.pending_decision;
  return {
    ...envelope,
    pending_decision:
      decision && decision.owner !== me ? { ...decision, prompt: `${t("상대")} · ${decision.prompt}` } : decision,
    legal_actions: envelope.legal_actions.map((action) =>
      action.seat && action.seat !== me ? { ...action, label: `${t("상대")} · ${action.label}` } : action,
    ),
  };
}

/** 훈련장 화면인지 */
export function isPractice(envelope: PlayEnvelope | null): boolean {
  return !!envelope?.practice?.enabled;
}

/** 훈련장: 자동 판정 시작(practice_start) · 배치로 돌아가기(practice_arrange) */
export function sendPractice(
  message:
    | { type: "practice_start"; priority_player: Side }
    | { type: "practice_arrange"; restore: boolean }
    | { type: "practice_take"; card_instance_id: string; to_zone: ZoneName }
    | { type: "practice_put_back"; card_instance_id: string }
    | { type: "practice_set"; card_instance_id: string; attached: boolean },
): void {
  current?.practice(message);
}

export function isManual(envelope: PlayEnvelope | null): boolean {
  return envelope?.mode === "manual" && !envelope.automation_failure;
}

/**
 * 수동 모드 행동(move_card, hp, set_phase ...)을 보낸다. 서버가 그대로 적용하고
 * 모두에게 state_dirty를 보내므로 결과는 새 상태로 돌아온다.
 */
export function sendManual(action: string, payload: Record<string, unknown> = {}): void {
  current?.manual(action, payload);
}

export function isPreparing(envelope: PlayEnvelope | null): boolean {
  return envelope?.preparation?.status === "editing";
}

/** 내 차례의 제한 시간이 화면에 표시되었다고 알린다. 서버는 그때부터 시간을 센다. */
export function clockSeen(clockId: string): void {
  current?.seen(clockId);
}

/** 서버 시각 대신 받은 순간 + 남은 시간으로 마감을 잡는다(기기 시계 차이 보정). */
export function clockDeadline(clock: PlayEnvelope["clocks"]): number | null {
  if (!clock) return null;
  if (typeof clock.local_deadline === "number") return clock.local_deadline;
  return clock.deadline ? Date.parse(String(clock.deadline)) : null;
}

/** 지금 연결로 행동을 보낸다. 연결이 없으면 무시한다. */
export function submitAction(action: LegalAction, selections?: Selections): void {
  current?.submit(action, selections);
}

/**
 * 시뮬레이터 WebSocket에 붙는다. 끊기면 지수 백오프로 다시 붙고,
 * 다시 붙으면 서버가 상태를 새로 보내 주므로 따로 복구할 것이 없다.
 */
export function connectLive(target: LiveTarget): () => void {
  let socket: WebSocket | null = null;
  let stopped = false;
  let retry = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let heartbeat: ReturnType<typeof setInterval> | undefined;
  let commandTimer: ReturnType<typeof setTimeout> | undefined;
  let clockTimer: ReturnType<typeof setTimeout> | undefined;
  /** 이 버전보다 새 상태가 오면 busy를 푼다. */
  let awaitingAbove: number | null = null;
  let pendingRequest: string | null = null;
  let requestedVersion = 0;
  /** 받은 상태 중 가장 새 버전. 화면은 재생 중이라 이보다 뒤처질 수 있다. */
  let latestVersion = 0;
  /** 받은 상태 중 가장 새 것. 연출 재생 중에 행동하면 이것으로 따라잡는다. */
  let latestEnvelope: PlayEnvelope | null = null;
  let lastSeq = 0;
  /** 표시했다고 이미 알린 제한 시간 */
  const seenClocks = new Set<string>();

  const send = (message: ClientMessage): boolean => {
    if (socket?.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(message));
    return true;
  };

  const clearBusy = () => {
    clearTimeout(commandTimer);
    awaitingAbove = null;
    pendingRequest = null;
    useLive.setState({ busy: false });
  };

  const applyEnvelope = (incoming: PlayEnvelope) => {
    if (incoming.version < latestVersion) return;
    if (incoming.clocks && typeof incoming.clocks.remaining_ms === "number") {
      incoming = { ...incoming, clocks: { ...incoming.clocks, local_deadline: Date.now() + incoming.clocks.remaining_ms } };
    }
    const prepClock = incoming.preparation?.clock;
    if (incoming.preparation && prepClock) {
      incoming = {
        ...incoming,
        preparation: { ...incoming.preparation, clock: { ...prepClock, local_deadline: Date.now() + prepClock.remaining_ms } },
      };
    }
    const envelope = normalizeEnvelope(incoming);
    latestVersion = envelope.version;
    latestEnvelope = envelope;
    if (envelope.event_count < lastSeq) {
      // 수동 모드 되돌리기: 서버 이벤트가 줄었다. 기록을 잘라 내고 구독 위치를 다시 맞춘다.
      // 그대로 두면 서버가 이전 위치 이후의 새 이벤트를 보내지 않는다.
      lastSeq = envelope.event_count;
      useLive.setState({ events: useLive.getState().events.filter((event) => event.seq <= lastSeq) });
      send({ type: "log_subscribe", since_seq: lastSeq });
      resetPlayback(envelope);
    } else if (envelope.mode === "manual" && envelope.automation_failure) {
      useLive.setState({ fatal: t("엔진 오류로 이 대전은 수동 모드로 바뀌었습니다. 새 대전을 시작해 주세요.") });
      resetPlayback(envelope);
    } else {
      // 앞선 이벤트를 재생한 뒤에 화면에 반영된다.
      pushEnvelope(envelope);
    }
    syncCatalog(target.view, envelope);
    syncAi(envelope.ai_client, send);
    if (awaitingAbove !== null && envelope.version > awaitingAbove) clearBusy();
    scheduleClock(envelope);
    if (target.seat) rememberGame(["running", "preparing"].includes(envelope.engine_status.status) ? target : null);
  };

  /**
   * 서버는 시간 초과를 읽기·명령 때 정산한다. 마감이 지나면 상태를 요청해서 정산을 일으키고,
   * 시계 차이로 아직이면 2초마다 다시 묻는다.
   */
  const scheduleClock = (envelope: PlayEnvelope) => {
    clearTimeout(clockTimer);
    const prepClock = isPreparing(envelope) ? envelope.preparation?.clock : null;
    if (prepClock?.local_deadline != null) {
      const due = prepClock.local_deadline + prepClock.grace_seconds * 1000 - Date.now() + 400;
      clockTimer = setTimeout(() => send({ type: "state" }), due > 0 ? due : 2000);
      return;
    }
    const clock = envelope.clocks;
    if (!clock?.deadline || clock.paused || envelope.engine_status.status !== "running") return;
    const due = (clockDeadline(clock) ?? Date.now()) - Date.now() + 400;
    clockTimer = setTimeout(() => send({ type: "state" }), due > 0 ? due : 2000);
  };

  const requestState = (version: number) => {
    if (version <= requestedVersion) return;
    requestedVersion = version;
    send({ type: "state" });
  };

  const handle = (message: ServerMessage) => {
    switch (message.type) {
      case "state":
        applyEnvelope(message.state);
        return;
      case "state_dirty":
        if (message.version > latestVersion) requestState(message.version);
        return;
      case "ai_job":
        runAiJob(message.id, message.data);
        return;
      case "ai_slow":
        rememberSlow();
        return;
      case "log_events": {
        const events = message.reset ? message.events : [...useLive.getState().events, ...message.events];
        const fresh = events.filter((event, index, all) => index === 0 || event.seq > all[index - 1].seq);
        lastSeq = Math.max(lastSeq, message.event_count ?? 0, ...fresh.map((event) => event.seq));
        useLive.setState({ events: fresh.slice(-EVENT_KEEP) });
        pushEvents(message.events);
        // 첫 카드 목록은 이어질 카드를 미리 확인하지 않기도 한다. 고른 카드가 반려되면 알린다.
        const role = usePlay.getState().envelope?.role;
        if (!message.reset && message.events.some((event) => event.type === "combo_first_unavailable" && event.actor === role)) {
          usePlay.getState().flash(t("고른 첫 카드에 이어 낼 콤보 카드가 없습니다. 다른 카드를 골라 주세요."));
        }
        return;
      }
      case "command_ack":
        // 새 상태는 곧 state_dirty로 온다. busy는 그 상태를 받을 때 푼다.
        acknowledge(message.request_id);
        if (message.request_id && message.request_id === pendingRequest) pendingRequest = null;
        return;
      case "action_ack":
        acknowledge(message.request_id);
        return;
      case "practice_start_ack":
      case "practice_arrange_ack":
      case "practice_take_ack":
      case "practice_put_back_ack":
      case "practice_set_ack":
        // 새 상태는 곧 state_dirty로 온다.
        return;
      case "error": {
        // 거절된 행동의 예측은 버린다(수동 모드 행동도 여기로 온다).
        reject(message.request_id);
        if (message.request_id && pendingRequest && message.request_id !== pendingRequest) return;
        clearBusy();
        if (message.code === "automatic_fallback") {
          useLive.setState({ fatal: message.error || t("엔진 오류로 대전이 중단되었습니다.") });
        } else {
          usePlay.getState().flash(message.error || t("요청이 거부되었습니다."));
        }
        if (message.state) applyEnvelope(message.state);
        else send({ type: "state" });
        return;
      }
      case "presence":
        useLive.setState({ presence: message.presence });
        return;
      default:
        return;
    }
  };

  const open = () => {
    useLive.setState({ status: retry ? "reconnecting" : "connecting" });
    socket = new WebSocket(socketUrl(target));
    socket.onopen = () => {
      retry = 0;
      requestedVersion = 0;
      useLive.setState({ status: "open" });
      send({ type: "log_subscribe", since_seq: lastSeq });
      announceAi();
      heartbeat = setInterval(() => send({ type: "presence" }), 20000);
    };
    socket.onmessage = (event) => {
      try {
        handle(JSON.parse(String(event.data)) as ServerMessage);
      } catch (error) {
        console.error("[play] bad message", error);
      }
    };
    socket.onclose = (event) => {
      clearInterval(heartbeat);
      clearBusy();
      // 보낸 행동의 응답을 못 받고 끊겼다. 예측을 남겨 두면 다시 연결된 뒤 받은 상태에도
      // 계속 얹혀 legal_actions가 비고, 효과 선언·레디를 할 수 없게 된다.
      abandonPredictions();
      if (stopped) return;
      if (event.code === 4404) {
        useLive.setState({ status: "closed", fatal: t("대전을 찾을 수 없습니다. 만료되었거나 주소가 잘못되었습니다.") });
        return;
      }
      useLive.setState({ status: "reconnecting" });
      retryTimer = setTimeout(open, Math.min(10000, 500 * 2 ** retry++));
    };
  };

  /** 탭으로 돌아오거나 네트워크가 돌아오면 기다리지 않고 바로 다시 붙거나 따라잡는다. */
  const wake = () => {
    if (stopped) return;
    if (socket?.readyState === WebSocket.OPEN) {
      send({ type: "state" });
      announceAi();
      return;
    }
    if (socket?.readyState === WebSocket.CONNECTING) return;
    clearTimeout(retryTimer);
    retry = Math.max(retry, 1);
    open();
  };
  const onVisibility = () => {
    if (document.visibilityState === "visible") wake();
  };
  const onOffline = () => {
    if (!stopped) useLive.setState({ status: "reconnecting" });
  };
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("online", wake);
  window.addEventListener("offline", onOffline);

  const connection: Connection = {
    target,
    manual(action, payload) {
      if (socket?.readyState !== WebSocket.OPEN) {
        usePlay.getState().flash(t("연결이 끊겨 있습니다. 다시 연결되면 시도해 주세요."));
        return;
      }
      const requestId = uid();
      predict(requestId, predictManual(action, payload));
      send({ type: "action", request_id: requestId, payload: { action, payload } });
    },
    apply: (envelope) => applyEnvelope(envelope),
    practice(message) {
      if (socket?.readyState !== WebSocket.OPEN) {
        usePlay.getState().flash(t("연결이 끊겨 있습니다. 다시 연결되면 시도해 주세요."));
        return;
      }
      if (message.type === "practice_start") {
        send({ type: "practice_start", request_id: uid(), payload: { priority_player: message.priority_player } });
      } else if (message.type === "practice_take") {
        send({ type: "practice_take", request_id: uid(), payload: { card_instance_id: message.card_instance_id, to_zone: message.to_zone } });
      } else if (message.type === "practice_put_back") {
        send({ type: "practice_put_back", request_id: uid(), payload: { card_instance_id: message.card_instance_id } });
      } else if (message.type === "practice_set") {
        send({ type: "practice_set", request_id: uid(), payload: { card_instance_id: message.card_instance_id, attached: message.attached } });
      } else {
        send({ type: "practice_arrange", request_id: uid(), payload: { restore: message.restore } });
      }
    },
    seen(clockId) {
      if (seenClocks.has(clockId)) return;
      // 끊긴 동안에는 보내지 못한다. 기록해 두면 다시 연결된 뒤에도 알리지 않아 타이머가 멈춰 보인다.
      if (send({ type: "clock_seen", clock_id: clockId })) seenClocks.add(clockId);
    },
    submit(action, selections) {
      let envelope = usePlay.getState().envelope;
      if (!envelope) return;
      if (socket?.readyState !== WebSocket.OPEN) {
        usePlay.getState().flash(t("연결이 끊겨 있습니다. 다시 연결되면 시도해 주세요."));
        return;
      }
      if (useLive.getState().busy) {
        usePlay.getState().flash(t("앞선 행동을 처리하는 중입니다."));
        return;
      }
      if (envelope.version !== latestVersion && latestEnvelope) {
        // 연출 재생 중이라 화면이 최신 상태보다 뒤처져 있다. 예전에는 여기서 행동을 조용히 버려
        // 짧은 레디 제한 시간 안에 레디할 수 없는 일이 생겼다. 연출을 건너뛰고 최신 상태의 같은 행동을 보낸다.
        const latest: PlayEnvelope = latestEnvelope;
        const key = (item: LegalAction) => `${item.seat ?? ""}:${item.type}:${JSON.stringify(item.payload ?? {})}`;
        const match = latest.legal_actions.find((item) => key(item) === key(action));
        resetPlayback(latest);
        if (!match) {
          usePlay.getState().flash(t("상황이 바뀌었습니다. 최신 화면에서 다시 선택해 주세요."));
          return;
        }
        action = match;
        envelope = latest;
      }
      const requestId = uid();
      pendingRequest = requestId;
      awaitingAbove = envelope.version;
      useLive.setState({ busy: true });
      // 결과를 기다리지 않고 내 행동을 바로 화면에 반영한다.
      predict(requestId, predictCommand(envelope, action, selections));
      commandTimer = setTimeout(() => {
        reject(requestId);
        clearBusy();
        usePlay.getState().flash(t("응답이 늦습니다. 상태를 다시 불러옵니다."));
        send({ type: "state" });
      }, COMMAND_TIMEOUT_MS);
      send({
        type: "command",
        request_id: requestId,
        payload: {
          command_id: uid(),
          action_id: action.action_id,
          expected_version: envelope.version,
          selections: selections ?? {},
          // 훈련장: 상대 자리의 행동은 그 자리로 낸다.
          ...(action.seat ? { act_as: action.seat } : {}),
        },
      });
    },
    close() {
      stopped = true;
      stopAi();
      clearTimeout(retryTimer);
      clearInterval(heartbeat);
      clearTimeout(commandTimer);
      clearTimeout(clockTimer);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("online", wake);
      window.removeEventListener("offline", onOffline);
      socket?.close();
    },
  };

  current = connection;
  resetPredictions();
  installErrorReporter();
  resetPlayback(null);
  useLive.setState({ status: "connecting", busy: false, events: [], fatal: null, presence: null });
  open();
  return () => {
    connection.close();
    if (current === connection) current = null;
  };
}
