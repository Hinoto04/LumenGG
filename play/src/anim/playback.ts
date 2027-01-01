import { cardImage, requestCards, useCatalog } from "../catalog";
import { imageSource } from "../net/appImages";
import { withPending } from "../net/optimistic";
import { PHASE_LABELS, PHASE_ORDER, ZONE_LABELS } from "../labels";
import type { BoardCard, GameEvent, PlayEnvelope, Side, VisibleCard, ZoneName } from "../protocol";
import { perspective, usePlay } from "../store";
import { addFloat, clearFx, comboCardChanged, comboDamage, comboHit, comboStart, shake, showActivation, showBanner, showReveal, showRibbon, useFx } from "./fx";
import {
  abilityCutIn,
  BALLARE_ABILITY,
  BALLARE_RIBBON_ENABLED,
  catchBanner,
  comboEndCutIn,
  comboStartCutIn,
  executionCheck,
  taoComboBeam,
  taoJudged,
  ultimateCutIn,
  ultimateHitCheck,
  violaPierce,
  WOLF_EXECUTION_ABILITY,
  WOLF_EXECUTION_REASON,
  wolfFinaleCutIn,
} from "./cardFx";
import { useExecutionNight } from "../backdrops";
import { ensureFxPacks } from "../fx/loader";
import { isRefinedFx } from "../fx/style";
import { isPanCard, isSlashCard } from "./strikeChoreo";
import { charAbility, charGuessed, charStrike, charCardAttached, charCardMoved, charComboOpened, charCounterSpent, charEffectMoved, charFpChanged, charTokenGone, charHpChanged, charJudged, armEffectMoves, clearActivations, isUltimateAttack, settleActivations, judgedLead, judgedReplacesClashOf, type FxContext } from "./charFx";
import {
  BEAM_HIT_MS,
  BEAM_MS,
  DART_HIT_MS,
  DART_MS,
  NEEDLE_HIT_MS,
  NEEDLE_MS,
  cardSpot,
  playBeam,
  playCatchRush,
  playConfetti,
  playHeal,
  playHeavyHit,
  playCinder,
  playClaw,
  playDart,
  playFootGuard,
  playFpScatter,
  playNeedles,
  playPawStamp,
  playRibbonToReady,
  playScreen,
  bodyId,
  bodyRect,
  playShatter,
  RIBBON_MS,
} from "./boardFx";
import { clearMoves, flushMoves, queueMove } from "./moves";
import { flyStat, holdStat } from "./stats";
import { throwCard, volleyImpact, volleyTarget, VOLLEY_FLIGHT_MS, VOLLEY_SETTLE_MS, VOLLEY_STEP_MS } from "./volley";
import { playCardShatter } from "./shatter";
import { CLASH_MS, clashPlan, clearClash, playClash, playReady, playStrike, settleClash } from "./clash";
import { clearFinish, FINISH_MS, finishWord, playFinish } from "./finish";
import { soundForEvent } from "../sound/events";
import { playSound } from "../sound/sfx";
import { plainMarkup } from "../markup";
import { t } from "../i18n";

/**
 * 이벤트 재생기.
 *
 * 서버는 행동 하나(와 이어지는 AI 행동)의 최종 상태만 보낸다. 대신 그 사이 이벤트에
 * 카드 이동·HP 변화·배틀 공개·판정이 다 들어 있으므로, 지금 보이는 상태에 이벤트를
 * 하나씩 적용한 중간 상태를 차례로 보여 주고 마지막에 서버 상태로 맞춘다.
 * 중간 상태는 화면용일 뿐이라 틀려도 마지막 맞춤에서 바로잡힌다.
 *
 * 기준: 보이는 envelope의 event_count = 이미 반영된 마지막 이벤트 seq.
 */

const WAIT_FOR_EVENTS_MS = 1500;
const FAST_FORWARD_BACKLOG = 40;
const SKIP_BACKLOG = 160;

let target: PlayEnvelope | null = null;
/** 엔드리스 발라레 ②가 발동했다: 이어지는 레디 재시작을 천 띠로 보여 준다 */
let ballarePending = false;
let queue: GameEvent[] = [];
let lastQueued = 0;
let running = false;
let generation = 0;
/** 이번 배틀에서 카드별로 상대에게 준 데미지(키: 피해자:카드). 콤보를 연 기술의 데미지를 콤보 합계에 넣는 데 쓴다. */
const cardDamage = new Map<string, number>();
/**
 * 판정 때 미리 맞히지 않고 데미지를 처리할 때(hp_changed) 타격하기로 한 배틀 카드.
 * 판정 시점에 데미지 이벤트가 이미 대기열에 있으면 여기에 넣고, 데미지 이벤트에서 꺼내 타격한다.
 */
const deferredStrikes = new Set<string>();
/** 미룬 타격이 부딪힐 때 낼 판정 연출·컷인(카드 id → 부딪히는 시각(ms ×1)을 받아 컷인 길이를 돌려준다) */
const strikeHooks = new Map<string, (at: number) => number>();
/** 카드 대신 기술 연출(빔·다트·가시·판정 연출)이 맞히는 카드. 데미지를 처리하는 순간에 쏘고(play), impact 뒤에 닿는다 */
const techniques = new Map<string, { impact: number; total: number; hitDelay?: number; play?: () => void }>();

/** refined 전용 원거리 기술의 도착 지연(ms ×1): 연출 시작 후 이 시간이 지난 순간 데미지·타격음이 터진다 */
const REFINED_HIT_DELAYS: Record<string, { delay: number; tail: number }> = {
  "CB01-AT-028": { delay: 880, tail: 740 }, // 별의 심판: 메테오 성장·낙하 도착
  "LMI-AT-006": { delay: 360, tail: 680 },  // 스타라이트: 거대 성광 빔 도착
  "CB02-AT-035": { delay: 560, tail: 600 }, // 슈팅스타: 마법진 곡선 광선 도착
  "RFS-AT-001": { delay: 1060, tail: 540 }, // 극검 -무영참-: 다중 절단·유리 균열 → 복귀 폭발
  "CB01-AT-008": { delay: 520, tail: 460 }, // 라이! 개틀링!: 개틀링 탄환 사격(카드 돌진 없음)
  "AWL-AT-015": { delay: 440, tail: 520 },  // 라이! 레피! 캐논!: 쌍둥이 광선 도착
  "LMI-AT-012": { delay: 460, tail: 420 },  // 라이! 레피! 러시!: 3연타 피니시
  "AWL-AT-013": { delay: 380, tail: 420 },  // 레피! 스크류!
  "ST1-005": { delay: 320, tail: 400 },     // 라이! 촙!
  "ST1-009": { delay: 480, tail: 480 },     // 라이! 레피! 로켓!
  "UNC-AT-011": { delay: 380, tail: 420 },  // 라이! 레피! 캐치!
  "ST1-003": { delay: 360, tail: 420 },     // 라이! 바운스!
  "ST1-007": { delay: 420, tail: 500 },     // 라이! 레피! 봄버!
  "PMP-AT-013": { delay: 480, tail: 520 },  // 라이! 레피! 블래스트!
  "ST1-006": { delay: 460, tail: 500 },     // 버스트 레이: 다중 광원 레이저 도착
  "ST6-004": { delay: 380, tail: 420 },     // 블랙 다트: 암자색 다트 투사체 도착
  "RFS-AT-035": { delay: 400, tail: 460 },  // 프렐류드: 은자색 음파 화살 도착
  "AWL-AT-042": { delay: 360, tail: 420 },  // 니들 스파이크: 수정 가시 솟구침
  "ST6-009": { delay: 420, tail: 460 },     // 페인 프리즌: 그림자 감옥 가시 봉쇄
};
/**
 * 히트·카운터로 얻은 FP처럼 그 카드의 타격과 함께 보일 변화(카드 id → 연출들).
 * 각 연출은 부딪히는 순간까지의 지연(실제 ms)을 받아 숫자가 닿는 시각(ms ×1)을 돌려준다.
 */
const strikeStats = new Map<string, ((delay: number) => number)[]>();

/** 그 카드의 타격에 묶어 둔 변화를 지금(delay 뒤 부딪히는 순간에) 보인다. 숫자가 닿는 시각(ms ×1) */
function runStrikeStats(id: string, delay: number): number {
  const list = strikeStats.get(id);
  if (!list) return 0;
  strikeStats.delete(id);
  return Math.max(0, ...list.map((run) => run(delay)));
}

/** 타격이 오지 않고 끝난 묶음은 바로 보인다(붙잡아 둔 초상 값을 놓는다) */
function flushStrikeStats() {
  for (const id of [...strikeStats.keys()]) runStrikeStats(id, 0);
}

/**
 * 같은 배틀에서 같은 카드로 이어 캐치하기(무영 「귀섬」). 두 번째부터는 같은 연출이 되풀이되므로
 * 배너·효과 카드를 줄이고 이동과 타격을 겹쳐 짧게 보여 준다.
 * made: 이번 배틀에 그쪽이 이어서 캐치한 수, id: 지금 캐치 중인 카드, quick: 짧게 보여 주는 중
 */
let catchRun: { side: string; made: number; code: string; id: string; quick: boolean } = { side: "", made: 0, code: "", id: "", quick: false };
/** 짧게 보여 줄 때의 배속. 재생 속도 ×2와 곱해도 따라잡기(4배속, 연출 생략)에 닿지 않게 한다 */
const QUICK_CATCH_SPEED = 1.8;
/** 타격이 부딪힌 뒤 카드를 돌려보내기까지(ms ×1) */
const QUICK_CATCH_HIT_MS = CLASH_MS * 0.3 + 330;

/**
 * 편의성 · 귀섬 연속 캐치(catch_chain_started): 고른 장수만큼 루멘 존에서 바로 날아가 맞히는 연출로 보여 준다.
 * left: 아직 날리지 않은 장수, id·card: 지금 날아간 카드, hits: 맞힌 수, seen: 이미 띄운 효과
 */
let volley: { side: Side; code: string; left: number; id: string; card: VisibleCard | null; hits: number; seen: Set<string> } | null = null;

/** 라스트 워드(RFS-AT-013)가 1500 데미지와 함께 자해 1000 데미지·브레이크를 동시 처리한 카드 */
const lwSynced = new Set<string>();

function resetCatchRun() {
  catchRun = { side: "", made: 0, code: "", id: "", quick: false };
  volley = null;
  lwSynced.clear();
}

/** 이어지는 캐치의 연출이면 다음 이벤트까지 기다릴 가장 긴 시간(ms ×1), 아니면 null(보통대로) */
function quickCatchWait(event: GameEvent): number | null {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  const actor = String(event.actor ?? "");
  const same = catchRun.made > 0 && catchRun.side === actor;
  switch (event.type) {
    case "phase_started":
    case "battle_revealed":
      resetCatchRun();
      return null;
    case "catch_started":
      catchRun = { ...catchRun, id: "", quick: false };
      return same ? 120 : null;
    case "card_moved": {
      const id = String(payload.card_instance_id ?? "");
      if (payload.reason === "catch" && payload.to_zone === "battle") {
        const code = String(payload.card_code ?? "");
        const mine = catchRun.made > 0 && catchRun.side === String(payload.to_player ?? "");
        const quick = mine && !!code && code === catchRun.code;
        catchRun = { side: String(payload.to_player ?? ""), made: mine ? catchRun.made + 1 : 1, code, id, quick };
        return quick ? 560 : null;
      }
      return catchRun.quick && id === catchRun.id ? 260 : null;
    }
    case "fp_changed":
      if (payload.source === "catch_declared") return same ? 0 : null;
      return catchRun.quick && String(payload.source_card_instance_id ?? "") === catchRun.id ? 120 : null;
    case "effect_resolved":
      return catchRun.quick && String(payload.card_instance_id ?? "") === catchRun.id ? 0 : null;
    case "hp_changed":
      // 게임을 끝내는 타격은 제대로 보여 준다
      return catchRun.quick && payload.source === "catch" && String(payload.source_card_instance_id ?? "") === catchRun.id && Number(payload.after ?? 0) > 0
        ? QUICK_CATCH_HIT_MS
        : null;
    default:
      return null;
  }
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
/** 한꺼번에 공개 창(showReveal)이 닫히기를 기다리는 약속. 재생기가 다음 이벤트 전에 기다린다. */
let revealWait: Promise<void> | null = null;

/** 재생 세대가 바뀌면(초기화) 실행하지 않는 지연 호출 */
function later(ms: number, run: () => void) {
  const runGeneration = generation;
  setTimeout(() => {
    if (runGeneration === generation) run();
  }, ms);
}

function displayed(): PlayEnvelope | null {
  return usePlay.getState().envelope;
}

function show(envelope: PlayEnvelope) {
  usePlay.getState().setEnvelope(envelope);
}

/** 서버 상태를 올릴 때는 아직 확인되지 않은 내 행동 예측을 다시 얹는다(net/optimistic.ts). */
function showServer(envelope: PlayEnvelope) {
  show(withPending(envelope));
}

/** 연출 없이 바로 이 상태를 보여 준다(첫 접속, 시점 전환 등). */
export function resetPlayback(envelope: PlayEnvelope | null) {
  generation++;
  target = null;
  queue = [];
  lastQueued = envelope?.event_count ?? 0;
  running = false;
  resetCatchRun();
  cardDamage.clear();
  deferredStrikes.clear();
  strikeHooks.clear();
  techniques.clear();
  strikeStats.clear();
  clearFinish();
  clearFx();
  clearMoves();
  clearActivations();
  useExecutionNight.setState({ nights: {}, finale: null });
  useFx.setState({ playing: false, behind: false });
  usePlay.getState().setEnvelope(envelope ? withPending(envelope) : envelope);
}

/** 서버가 보낸 새 상태. 앞선 이벤트를 다 재생한 뒤에 보여 준다. */
/** 덱 준비와 대전, 게임 번호가 바뀌면 이어서 재생할 것이 없다. */
function stageKey(envelope: PlayEnvelope): string {
  const preparation = envelope.preparation;
  return preparation ? `${preparation.game_number}:${preparation.status}` : "";
}

/** 하던 게임이 서든 데스 준비로 넘어가는 상태. 양쪽 HP가 0이 되는 장면까지 보여 주고 준비 화면으로 간다. */
function entersSuddenDeath(current: PlayEnvelope, envelope: PlayEnvelope): boolean {
  return (
    !!envelope.preparation?.sudden_death &&
    current.preparation?.status === "playing" &&
    current.preparation.game_number === envelope.preparation.game_number
  );
}

export function pushEnvelope(envelope: PlayEnvelope) {
  const current = displayed();
  if (
    !current || current.id !== envelope.id || current.role !== envelope.role ||
    (stageKey(current) !== stageKey(envelope) && !entersSuddenDeath(current, envelope))
  ) {
    resetPlayback(envelope);
    return;
  }
  if (target && envelope.version < target.version) return;
  if (!target && envelope.version < current.version) return;
  target = envelope;
  useFx.setState({ behind: true });
  kick();
}

/** 새 이벤트. 이미 반영됐거나 대기열에 있는 것은 버린다. */
export function pushEvents(events: GameEvent[]) {
  const baseline = Math.max(lastQueued, displayed()?.event_count ?? 0);
  const fresh = events.filter((event) => event.seq > baseline).sort((a, b) => a.seq - b.seq);
  if (!fresh.length) return;
  queue.push(...fresh);
  lastQueued = fresh[fresh.length - 1].seq;
  requestCards(fresh.flatMap(eventCardIds));
  kick();
}

function kick() {
  if (running) return;
  running = true;
  void run(generation);
}

async function run(runGeneration: number) {
  let waitedForEvents = 0;
  const alive = () => runGeneration === generation;
  try {
    while (alive()) {
      const current = displayed();
      if (!current) break;
      const next = queue.shift();
      if (next) {
        waitedForEvents = 0;
        if (next.seq <= current.event_count) continue;
        const speed = useFx.getState().speed;
        // 연속 캐치는 한 번에 많은 이벤트가 오지만 밀린 것이 아니므로 따라잡기로 건너뛰지 않는다.
        const backlog = volley || next.type === "catch_chain_started" ? 0 : queue.length;
        if (backlog > SKIP_BACKLOG) {
          if (target) {
            resetPlayback(target);
            return;
          }
          continue;
        }
        useFx.setState({ playing: true });
        const quickWait = quickCatchWait(next);
        const thrown = volleyEvent(current, next, speed);
        if (thrown) {
          show(thrown.envelope);
          if (thrown.ms > 0) await sleep(thrown.ms / speed);
          continue;
        }
        const quick = quickWait !== null && backlog <= FAST_FORWARD_BACKLOG;
        const fast = backlog > FAST_FORWARD_BACKLOG ? 4 : quick ? QUICK_CATCH_SPEED : 1;
        const applied = applyEvent(current, next, speed * fast, quick);
        const envelope = applied.envelope;
        const ms = quick ? Math.min(applied.ms, quickWait) : applied.ms;
        show(envelope);
        flushMoves(speed * fast);
        if (revealWait) {
          const wait = revealWait;
          revealWait = null;
          await wait;
        } else if (ms > 0) await sleep(ms / (speed * fast));
        continue;
      }
      if (!target) break;
      // 상태가 이벤트보다 먼저 오면 이벤트를 잠시 기다린다.
      if (target.event_count > current.event_count && waitedForEvents < WAIT_FOR_EVENTS_MS) {
        await sleep(100);
        waitedForEvents += 100;
        continue;
      }
      const final = target;
      if (final.preparation?.sudden_death) {
        // 준비 화면으로 넘어간다. 판에 남은 연출은 지운다.
        resetPlayback(final);
        return;
      }
      target = null;
      useFx.setState({ behind: false });
      showServer(final);
      lastQueued = Math.max(lastQueued, final.event_count);
      break;
    }
  } finally {
    if (alive()) {
      running = false;
      useFx.setState({ playing: false });
      // 기다리는 동안 새로 들어온 것이 있으면 이어서 처리한다.
      if (queue.length || target) kick();
    }
  }
}

// ---------------------------------------------------------------------------
// 이벤트 → 중간 상태 + 연출

const GUESS_LABELS: Record<string, string> = {
  odd: t("홀수"),
  even: t("짝수"),
  attack: t("공격 기술"),
  defense: t("수비 기술"),
  odd_attack: t("홀수 공격"),
  even_attack: t("짝수 공격"),
};

export const JUDGE_LABELS: Record<string, string> = {
  hit: t("히트"),
  counter: t("카운터"),
  countered: t("카운터 당함"),
  guard: t("가드"),
  guarded: t("가드당함"),
  dodge: t("회피"),
  opponent_dodge: t("회피당함"),
  clash: t("상쇄"),
  grabbed: t("잡기"),
  failed_defense: t("방어 실패"),
  none: "-",
};


function eventCardIds(event: GameEvent): (number | null | undefined)[] {
  const payload = event.payload as Record<string, unknown>;
  const ids = [payload.card_id as number | undefined];
  for (const side of ["p1", "p2"] as const) {
    const entry = payload[side] as { card_id?: number } | undefined;
    if (entry && typeof entry === "object") ids.push(entry.card_id);
  }
  return ids;
}

function clone(envelope: PlayEnvelope, seq: number): PlayEnvelope {
  const copy = structuredClone(envelope);
  // 재생 중에는 조작할 수 없다. 최종 상태가 오면 다시 생긴다.
  copy.legal_actions = [];
  copy.pending_decision = null;
  copy.event_count = seq;
  return copy;
}

function locate(envelope: PlayEnvelope, instanceId: unknown) {
  if (!instanceId) return null;
  for (const side of ["p1", "p2"] as const) {
    const zones = envelope.state.players[side].zones;
    for (const zone of Object.keys(zones) as ZoneName[]) {
      const index = zones[zone].findIndex((card) => !card.hidden && card.instance_id === instanceId);
      if (index >= 0) return { side, zone, index };
    }
  }
  return null;
}

/** 보드에 공개된 그 카드(없으면 undefined) */
function visibleAt(envelope: PlayEnvelope, instanceId: unknown): VisibleCard | undefined {
  const found = locate(envelope, instanceId);
  return found ? (envelope.state.players[found.side].zones[found.zone][found.index] as VisibleCard) : undefined;
}

/** 효과를 발동한 카드. 보드에 공개된 카드가 있으면 그것을, 없으면 카드 번호로 카탈로그에서 그린다. */
function activationCard(envelope: PlayEnvelope, payload: Record<string, unknown>, side: Side | "system"): VisibleCard | null {
  const found = locate(envelope, payload.card_instance_id);
  if (found) {
    const card = envelope.state.players[found.side].zones[found.zone][found.index] as VisibleCard;
    const { stat_changes: _ignored, ...rest } = card;
    return { ...rest, face_up: true };
  }
  if (payload.card_id == null) return null;
  requestCards([payload.card_id as number]);
  return {
    hidden: false,
    instance_id: String(payload.card_instance_id ?? `effect-${payload.card_id}`),
    kind: "card",
    owner: side === "system" ? "p1" : side,
    zone: "battle",
    face_up: true,
    card_id: Number(payload.card_id),
    code: (payload.card_code as string | undefined) ?? null,
  };
}

/** 보드 위 카드의 화면 위치(가운데·너비). 카드가 보이지 않으면 없음. */
function boardRect(instanceId: string) {
  const element = document.querySelector<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`);
  const rect = element?.getBoundingClientRect();
  if (!rect || !rect.width) return undefined;
  return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2, width: rect.width };
}

function takeFrom(envelope: PlayEnvelope, side: Side, zone: ZoneName, preferHidden: boolean): BoardCard | null {
  const cards = envelope.state.players[side]?.zones[zone];
  if (!cards?.length) return null;
  let index = cards.length - 1;
  if (preferHidden) {
    const hidden = cards.map((card) => card.hidden).lastIndexOf(true);
    if (hidden >= 0) index = hidden;
  }
  return cards.splice(index, 1)[0];
}

function hiddenStub(side: Side, zone: ZoneName): BoardCard {
  return { hidden: true, kind: "card", owner: side, zone, face_up: false, name: "" };
}

/** 새로 앞면이 된 카드 공개 이벤트인지 */
function isNewReveal(event: GameEvent): boolean {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  return event.type === "card_visibility_changed" && !!payload.face_up && !payload.was_face_up;
}

/** 공개된 손패를 손패에 앞면으로 두고, 공개 창에 보여 줄 카드를 돌려준다(손패가 아니면 null). */
function revealInHand(envelope: PlayEnvelope, event: GameEvent): VisibleCard | null {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  const owner = event.actor as Side;
  const players = envelope.state.players;
  if (!players[owner]) return null;
  const detail = { ...((payload.card as Record<string, unknown> | undefined) ?? {}) };
  const found = locate(envelope, payload.card_instance_id);
  if (found?.zone && found.zone !== "hand") return null;
  const hand = players[owner].zones.hand;
  if (found) {
    const { stat_changes: _ignored, ...card } = hand[found.index] as VisibleCard;
    hand[found.index] = { ...(hand[found.index] as VisibleCard), face_up: true };
    return { ...card, face_up: true };
  }
  // 상대 손패는 뒷면 자리만 있으므로 그중 하나를 공개된 카드로 바꾼다(최종 상태가 다시 맞춘다).
  const shown = { ...visibleStub(owner, "hand", payload), ...detail, face_up: true } as VisibleCard;
  const slot = hand.map((card) => card.hidden).lastIndexOf(true);
  if (slot >= 0) hand[slot] = shown;
  if (payload.card_id != null) requestCards([payload.card_id as number]);
  return shown;
}

function visibleStub(side: Side, zone: ZoneName, payload: Record<string, unknown>): VisibleCard {
  return {
    hidden: false,
    kind: "card",
    owner: side,
    zone,
    face_up: true,
    instance_id: String(payload.card_instance_id),
    card_id: (payload.card_id as number) ?? null,
    code: (payload.card_code as string) ?? null,
    name: String(payload.card_label ?? ""),
    type: (payload.card_type as string) ?? null,
  };
}

/** 이 역할에게 상대 손패 등은 뒷면이다. 이동한 카드를 도착 존에 맞게 보여 준다. */
function placeVisible(card: VisibleCard, to: Side, zone: ZoneName, me: Side, role: string): BoardCard {
  if (zone === "hand" && to !== me) return hiddenStub(to, zone);
  if (zone === "hand" && role === "viewer") return hiddenStub(to, zone);
  return { ...card, owner: to, zone };
}

/**
 * 수동 모드 이벤트(move_card, hp, set_phase ...)를 자동 엔진 이벤트 모양으로 바꿔
 * 같은 연출을 쓴다. 대상이 actor가 아니라 payload.target인 것에 주의.
 */
function adaptManual(event: GameEvent, base: PlayEnvelope): GameEvent {
  const payload = event.payload as Record<string, unknown>;
  const target = payload.target as Side;
  const delta = (before: unknown, after: unknown) => Number(after ?? 0) - Number(before ?? 0);
  switch (event.type) {
    case "move_card":
      return { ...event, type: "card_moved" };
    case "hp":
      return { ...event, type: "hp_changed", actor: target };
    case "fp":
    case "fp_reset":
      return { ...event, type: "fp_changed", actor: target, payload: { ...payload, reset: true, amount: delta(payload.before, payload.after) } };
    case "set_phase":
    case "phase_advance":
      if (!payload.to_phase) return event;
      return { ...event, type: "phase_started", payload: { phase: payload.to_phase, turn: payload.to_turn ?? base.state.turn } };
    case "next_turn":
      return { ...event, type: "phase_started", payload: { phase: "lumen", turn: Number(base.state.turn) + 1 } };
    default:
      return event;
  }
}

// ---------------------------------------------------------------------------
// 효과로 바뀐 속도·대미지·판정(stat_changes)
//
// 배틀 중 수정자는 대개 그 배틀 동안만 있어(duration: battle) 서버가 보내는 최종 상태에는 남지 않는다.
// 그래서 재생 중에 modifier_added·speed_fixed·judgment_modified 이벤트로 중간 상태의 카드에 붙여
// 판정 전에 바뀐 값을 보여 준다. 카드가 다른 존으로 옮겨지면 떼고, 최종 상태가 오면 서버 값으로 맞춘다.

type StatChangeMap = NonNullable<VisibleCard["stat_changes"]>;

/** 카드의 인쇄값. 배틀 공개 때 만든 사본에는 수치가 없으므로 카탈로그로 채운다. */
function printedValue(card: VisibleCard, field: string): unknown {
  const own = (card as Record<string, unknown>)[field];
  if (own !== undefined && own !== null && own !== "") return own;
  const meta = card.card_id != null ? useCatalog.getState().cards[String(card.card_id)] : undefined;
  return meta ? (meta as Record<string, unknown>)[field] : undefined;
}

function updateStatChange(
  envelope: PlayEnvelope,
  instanceId: unknown,
  field: string,
  next: (change: StatChangeMap[string]) => Partial<Omit<StatChangeMap[string], "base">> | null,
  baseOverride?: unknown,
): boolean {
  const found = locate(envelope, instanceId);
  if (!found) return false;
  const cards = envelope.state.players[found.side].zones[found.zone];
  const card = cards[found.index] as VisibleCard;
  const changes: StatChangeMap = { ...(card.stat_changes ?? {}) };
  const previous = changes[field];
  const base = (previous ? previous.base : baseOverride !== undefined ? baseOverride : printedValue(card, field)) as
    | string
    | number
    | null
    | undefined;
  if (base === undefined) return false;
  const result = next(previous ?? { base, current: base });
  if (!result) return false;
  // 고정 여부는 이어 간다. FP 표시·설명은 이번에 돌려준 값만 쓴다.
  const value: StatChangeMap[string] = { base, current: result.current ?? null };
  if (result.fixed ?? previous?.fixed) value.fixed = true;
  if (result.fp_reference != null) value.fp_reference = result.fp_reference;
  if (result.note) value.note = result.note;
  if (String(value.current ?? "") === String(base ?? "") && !value.note) delete changes[field];
  else changes[field] = value;
  cards[found.index] = { ...card, stat_changes: changes };
  return true;
}

/** 수정자가 걸린 카드: where.instance_id가 있으면 그 카드, 없으면 대상 플레이어의 배틀 카드. */
function modifierTargets(envelope: PlayEnvelope, modifier: Record<string, unknown>): string[] {
  const where = (modifier.where ?? {}) as Record<string, unknown>;
  if (where.instance_id) return [String(where.instance_id)];
  if (Object.keys(where).length) return [];
  const side = (modifier.player ?? modifier.controller) as Side;
  const battle = envelope.state.players[side]?.zones.battle ?? [];
  return battle.filter((card) => !card.hidden).map((card) => String((card as VisibleCard).instance_id));
}

function applyStatEvent(envelope: PlayEnvelope, type: string, payload: Record<string, unknown>): boolean {
  if (type === "modifier_added") {
    const modifier = (payload.modifier ?? {}) as Record<string, unknown>;
    const stat = String(modifier.stat ?? "");
    if (stat !== "frame" && stat !== "damage") return false;
    const fixes = modifier.op === "fix_speed" || !!modifier.fixed;
    // 효과 면역(스톰슬레이어 "효과로 느려지지 않는다")으로 엔진이 무시한 대상은 바꾸지 않는다.
    const ignored = new Set(((payload.ignored_card_instance_ids ?? []) as unknown[]).map(String));
    let changed = false;
    for (const id of modifierTargets(envelope, modifier)) {
      if (ignored.has(id)) continue;
      changed =
        updateStatChange(envelope, id, stat, (change) => {
          if (fixes) return modifier.value == null ? null : { current: Number(modifier.value), fixed: true };
          // 고정된 속도에는 증감이 더해지지 않는다(엔진 card_stat과 같다).
          if (change.fixed) return null;
          const value = Number(change.current) + Number(modifier.amount ?? 0);
          return { current: stat === "frame" ? Math.max(1, value) : value, note: change.note };
        }) || changed;
    }
    return changed;
  }
  if (type === "speed_fixed") {
    if (payload.speed == null) return false;
    return updateStatChange(envelope, payload.card_instance_id, "frame", () => ({ current: Number(payload.speed), fixed: true }));
  }
  if (type === "judgment_modified") {
    const field = String(payload.field ?? "");
    if (!field) return false;
    return updateStatChange(envelope, payload.card_instance_id, field, () => ({ current: (payload.after ?? null) as string | null }), payload.before ?? null);
  }
  if (type === "battle_judged") {
    // 모든 효과를 처리한 뒤의 판정 속도(FP 반영). FP로 달라졌으면 카드에 보여 준다.
    const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_instance_id?: string }>>;
    const reference = (payload.reference_speed ?? {}) as Partial<Record<Side, number>>;
    const final = (payload.speed ?? {}) as Partial<Record<Side, number>>;
    let changed = false;
    for (const side of ["p1", "p2"] as const) {
      const id = cards[side]?.card_instance_id;
      const after = final[side];
      const before = reference[side];
      if (!id || after == null || before == null || Number(after) === Number(before)) continue;
      changed =
        updateStatChange(envelope, id, "frame", () => ({ current: Number(after), fp_reference: Number(before), note: "FP" })) ||
        changed;
    }
    return changed;
  }
  if (type === "combo_started") {
    // 콤보 타임: FP로 줄인 속도는 판정에만 쓰였으므로 FP 전 속도로 되돌린다.
    let changed = false;
    for (const side of ["p1", "p2"] as const) {
      for (const card of envelope.state.players[side]?.zones.battle ?? []) {
        if (card.hidden) continue;
        const reference = card.stat_changes?.frame?.fp_reference;
        if (reference == null) continue;
        changed = updateStatChange(envelope, card.instance_id, "frame", () => ({ current: reference })) || changed;
      }
    }
    return changed;
  }
  if (type === "combo_card_used") {
    // 콤보로 잇는 기술의 대미지(콤보 보정·효과 포함). 엔진이 계산한 값을 그대로 쓴다.
    if (payload.damage == null) return false;
    return updateStatChange(envelope, payload.card_instance_id, "damage", () => ({ current: Number(payload.damage) }));
  }
  return false;
}

/** 콤보 타임 중 FP 변화(엔진 change_fp/set_fp의 source): 콤보 기술 사용, 콤보 타임 종료 초기화 */
const COMBO_FP_SOURCES = new Set(["combo", "combo_cleanup", "mutual_combo_cleanup"]);

/** HP·FP 변화의 원인 카드와 그 카드가 지금 있는 영역 */
function statSource(envelope: PlayEnvelope, payload: Record<string, unknown>) {
  const id = payload.source_card_instance_id;
  if (id == null || id === "") return { sourceId: null, sourceZone: null };
  const found = locate(envelope, id);
  return { sourceId: String(id), sourceZone: found ? { owner: found.side, zone: String(found.zone) } : null };
}

/** 연타 숫자 사이 간격(ms ×1). 여섯 번째, 열두 번째부터 더 촘촘하게 */
const HIT_STEP_MS = 160;
const HIT_STEP_FAST_MS = 100;
const HIT_STEP_RUSH_MS = 60;
/** 연타 중인 쪽과 몇 번째인지(숫자 시작 자리를 흩는 데 쓴다) */
let hpRun: { side: string; index: number } = { side: "", index: 0 };
/** 연타 중 마지막 타격이 부딪힌 점(다음 대의 숫자도 거기서 나온다) */
let strikePoint: DOMRect | null = null;
/** 타격이 세게(크게 흔들리고 초상에 충격파) 들어가는 데미지 */
const STRONG_STRIKE = 500;

/** 재생기가 연출하는 이벤트. 나머지(damage_dealt 같은 기록)는 시간이 들지 않으므로 연타 판단에서 건너뛴다 */
const ANIMATED_EVENTS = new Set([
  "phase_started", "card_moved", "private_event", "card_visibility_changed", "battle_revealed", "battle_judged",
  "hp_changed", "fp_changed", "modifier_added", "speed_fixed", "judgment_modified", "effect_resolved", "signal",
  "judge_action", "judge_ready_warning", "log_note", "combo_started", "combo_card_used", "combo_ended",
  "game_finished", "catch_started", "card_broken", "card_inspected", "card_attached", "card_guess_resolved",
  "counter_changed", "token_deleted",
]);

/** 카드 자체 데미지(판정·상쇄·콤보·캐치). 데미지를 처리하는 순간 원인 카드가 상대 배틀 존을 타격한다 */
const STRIKE_SOURCES = new Set(["battle", "clash", "combo", "catch"]);
const DAMAGE_PLANS = new Set(["hit", "counter", "grab", "trade", "clash"]);
/** 타격 없이 끝나는 마무리 데미지가 화면을 바꾸기까지 숨을 고르는 시간(×1, ms) */
const FINISH_LEAD_MS = 420;

/** 판정 직후 이어질 배틀 데미지(대기열에 이미 와 있는 것)를 넣을 배틀 카드들. 없으면 빈 배열 */
function battleDamageAhead(kind: string, ids: Partial<Record<Side, string>>): string[] {
  if (!DAMAGE_PLANS.has(kind)) return [];
  const own = new Set(Object.values(ids).filter(Boolean).map(String));
  const found: string[] = [];
  for (const event of queue.slice(0, 60)) {
    if (event.type === "battle_judged" || event.type === "battle_revealed" || event.type === "phase_started") break;
    if (event.type !== "hp_changed") continue;
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    const id = String(payload.source_card_instance_id ?? "");
    const source = String(payload.source ?? "");
    if ((source === "battle" || source === "clash") && Number(payload.amount ?? 0) < 0 && own.has(id) && !found.includes(id)) found.push(id);
  }
  return found;
}

/**
 * 이 데미지로 게임이 끝나는지: 뒤이어 게임 종료가 오고, 그 사이 다른 쓰러뜨리는 데미지가 없으면
 * 승자(무승부면 null)를 돌려준다. 끝나지 않으면 undefined.
 */
function finishAhead(): { winner: Side | null } | undefined {
  for (const event of queue.slice(0, 60)) {
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    if (event.type === "game_finished") {
      const winner = payload.winner;
      return { winner: winner === "p1" || winner === "p2" ? winner : null };
    }
    if (event.type === "hp_changed" && Number(payload.amount ?? 0) < 0 && Number(payload.after ?? 1) <= 0) return undefined;
    if (event.type === "phase_started" || event.type === "battle_judged") return undefined;
  }
  return undefined;
}

/** 대기열에서 다음으로 보일 이벤트가 match인지(같은 연출이 곧바로 이어지는지) */
function nextIsRepeat(match: (event: GameEvent) => boolean): boolean {
  for (const event of queue.slice(0, 12)) {
    if (match(event)) return true;
    if (ANIMATED_EVENTS.has(event.type)) return false;
  }
  return false;
}

/**
 * 연속 캐치 중인 귀섬의 이벤트를 "날아가 맞히기"로 보여 준다. 맡지 않는 이벤트(다른 효과, 게임을 끝내는
 * 마지막 타격, 연속 캐치가 끝난 뒤의 처리)는 null을 돌려주어 보통 연출로 보인다.
 */
function volleyEvent(base: PlayEnvelope, event: GameEvent, speed: number): { envelope: PlayEnvelope; ms: number } | null {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  const actor = event.actor as Side;
  if (event.type === "catch_chain_started") {
    volley = { side: actor, code: String(payload.card_code ?? ""), left: Number(payload.count ?? 0), id: "", card: null, hits: 0, seen: new Set() };
    return { envelope: clone(base, event.seq), ms: 0 };
  }
  if (!volley) return null;
  const run = volley;
  const isThrow = (item: GameEvent) =>
    item.type === "card_moved" && item.payload?.reason === "catch" && item.payload?.to_player === run.side && item.payload?.card_code === run.code;
  const id = String(payload.card_instance_id ?? "");
  const sourceId = String(payload.source_card_instance_id ?? "");

  // 상대에게 가려진 카드 이동은 private_event로 온다
  switch (event.type === "private_event" && payload.event_type === "card_moved" ? "card_moved" : event.type) {
    case "catch_started":
      // 다음 장이 이어지면 배너 없이 바로 날린다. 다 날렸거나 더 이어지지 않으면 보통 캐치 창이다.
      if (actor === run.side && run.left > 0 && queue.some(isThrow)) return { envelope: clone(base, event.seq), ms: 0 };
      volley = null;
      return null;

    case "catch_ended":
      if (run.left > 0) return null;
      // 마지막 장: 숫자가 체력에 닿은 뒤에 이어지는 효과 처리를 보여 준다
      volley = null;
      return { envelope: clone(base, event.seq), ms: run.hits ? VOLLEY_SETTLE_MS : 0 };

    case "fp_changed": {
      const mine = !!run.id && sourceId === run.id;
      if (payload.source !== "catch_declared" && !mine) return null;
      // 마지막 장으로 얻은 FP는 남아서 이어지므로 보통대로 보여 준다
      if (mine && run.left === 0) return null;
      const envelope = clone(base, event.seq);
      const player = envelope.state.players[actor];
      if (player) player.fp = Number(payload.after ?? player.fp);
      return { envelope, ms: 0 };
    }

    case "card_moved": {
      const throwing = run.left > 0 && isThrow(event);
      // 상대 화면에는 사이드 덱으로 간 카드가 무엇인지 가려져 온다. 방금 맞힌 귀섬이 배틀 존을 떠나는 것이다.
      const masked = !id && !!run.card && payload.from_player === run.side && payload.from_zone === "battle";
      if (!throwing && !masked && (!run.id || id !== run.id)) return null;
      const from = payload.from_player as Side;
      const to = payload.to_player as Side;
      const fromZone = payload.from_zone as ZoneName;
      const toZone = payload.to_zone as ZoneName;
      const envelope = clone(base, event.seq);
      const players = envelope.state.players;
      if (!players[from]?.zones[fromZone] || !players[to]?.zones[toZone]) return null;
      const found = locate(envelope, id);
      if (!throwing) {
        // 맞힌 귀섬은 사이드 덱으로 조용히 들어간다
        const card = found ? (players[found.side].zones[found.zone].splice(found.index, 1)[0] as VisibleCard) : run.card ?? visibleStub(to, toZone, payload);
        players[to].zones[toZone].push(masked ? hiddenStub(to, toZone) : placeVisible(card, to, toZone, perspective(envelope).me, envelope.role));
        run.card = null;
        return { envelope, ms: 0 };
      }
      run.left -= 1;
      // 게임을 끝내는 한 장은 배틀 존에서 제대로 마무리한다
      if (queue.some((item) => item.type === "hp_changed" && String(item.payload?.source_card_instance_id ?? "") === id && Number(item.payload?.after ?? 1) <= 0)) {
        volley = null;
        return null;
      }
      // 맞히기 전에 직접 골라야 할 선택이 생긴 한 장은 배틀 존에 놓고 기다린다. 답한 뒤 거기서 타격하고, 나머지를 이어 날린다.
      if (!queue.some((item) => String(item.payload?.source_card_instance_id ?? item.payload?.card_instance_id ?? "") === id)) {
        run.id = "";
        return null;
      }
      const card = found ? (players[found.side].zones[found.zone].splice(found.index, 1)[0] as VisibleCard) : visibleStub(to, toZone, payload);
      run.id = id;
      run.card = card;
      const at = volleyTarget(from === "p1" ? "p2" : "p1", run.hits);
      if (at) {
        const meta = useCatalog.getState().cards[String(payload.card_id ?? card.card_id ?? "")];
        const smallImage = cardImage(meta ?? null, "sm");
        throwCard({ instanceId: id, owner: from, zone: fromZone, image: smallImage && imageSource(smallImage) }, at, speed);
      }
      playSound("card_move");
      return { envelope, ms: at ? VOLLEY_FLIGHT_MS : 0 };
    }

    case "hp_changed": {
      const amount = Number(payload.amount ?? 0);
      if (payload.source !== "catch" || amount >= 0 || !base.state.players[actor]) return null;
      // 선택을 기다리느라 배틀 존에 놓아 둔 귀섬: 이제 거기서 날아간다
      const waiting = !run.id && visibleAt(base, sourceId)?.code === run.code && Number(payload.after ?? 1) > 0;
      if (!waiting && (!run.id || sourceId !== run.id)) return null;
      const envelope = clone(base, event.seq);
      const player = envelope.state.players[actor];
      const before = player.hp;
      player.hp = Number(payload.after ?? player.hp);
      const lost = before - player.hp;
      const key = `${actor}:${sourceId}`;
      cardDamage.set(key, (cardDamage.get(key) ?? 0) + lost);
      const at = volleyTarget(actor, run.hits);
      run.hits += 1;
      let flight = 0;
      const found = waiting ? locate(envelope, sourceId) : null;
      if (found) {
        run.id = sourceId;
        run.card = envelope.state.players[found.side].zones[found.zone].splice(found.index, 1)[0] as VisibleCard;
        if (at) {
          throwCard({ instanceId: sourceId, owner: found.side, zone: found.zone, image: null }, at, speed);
          flight = VOLLEY_FLIGHT_MS;
        }
      }
      const impact = () => {
        playSound("hit");
        playSound("damage");
        if (at) volleyImpact(at, speed);
        if (lost >= STRONG_STRIKE) playScreen({ effect: "shake", ms: 160, strength: 0.3 }, speed);
      };
      if (flight) later(flight / speed, impact);
      else impact();
      if (!at || !flyStat({ side: actor, kind: "hp", before, after: player.hp, sourceId: null, at, speed, delay: flight / speed })) {
        addFloat({ side: actor, text: String(lost), tone: "damage" });
        shake(actor);
      }
      return { envelope, ms: flight + VOLLEY_STEP_MS };
    }

    case "effect_resolved": {
      // 귀섬 자신의 효과(사이드 덱으로·1FP)는 띄우지 않는다. 다른 카드의 효과는 처음 한 번만 보통대로 띄운다.
      const effect = `${id}:${payload.ability_id ?? ""}`;
      if (id !== run.id && !run.seen.has(effect)) {
        run.seen.add(effect);
        return null;
      }
      return { envelope: clone(base, event.seq), ms: 0 };
    }

    // 날아간 카드에 붙는 수치 변화(데미지+100 등)는 맞힌 데미지로 보인다
    case "modifier_added":
      return run.card ? { envelope: clone(base, event.seq), ms: 0 } : null;

    default:
      return null;
  }
}

/** quick: 이어지는 캐치라 짧게 보여 준다(quickCatchWait) */
function applyEvent(base: PlayEnvelope, rawEvent: GameEvent, speed: number, quick = false): { envelope: PlayEnvelope; ms: number } {
  const event = base.mode === "manual" ? adaptManual(rawEvent, base) : rawEvent;
  const envelope = clone(base, event.seq);
  const players = envelope.state.players;
  const { me } = perspective(envelope);
  const payload = event.payload as Record<string, unknown>;
  const actor = event.actor as Side;
  const dur = (ms: number) => ms / Math.max(speed, 1);
  // 카드 전용 연출: 메뉴에서 껐거나 따라잡는 중(4배속)이면 하지 않는다.
  const cardFx = speed < 4 && useFx.getState().cardFx;
  const fxContext: FxContext = { envelope, me, speed, dur, upcoming: queue.slice(0, 40) };
  // 판에 나온 캐릭터의 연출 묶음(fx/packs)을 받아 둔다. 이미 받았으면 아무것도 하지 않는다.
  ensureFxPacks(envelope);
  // 4배속으로 밀린 이벤트를 따라잡을 때는 소리를 내지 않는다.
  if (speed < 4) soundForEvent(event, base, me);

  switch (event.type) {
    case "phase_started": {
      settleActivations();
      // 판정 연출의 흑백 등은 그 배틀까지만 남긴다.
      clearClash();
      cardDamage.clear();
      const phase = String(payload.phase ?? "");
      const ballare = ballarePending;
      ballarePending = false;
      if (payload.restarted && phase === "ready" && ballare) {
        // 화면은 아직 이전 페이즈를 강조하고 있다: 그 자리에서 천 띠가 강조 표시를 레디로 옮긴다.
        if (cardFx && playRibbonToReady(PHASE_ORDER.indexOf("ready"), speed)) {
          envelope.state.phase = phase;
          return { envelope, ms: RIBBON_MS - 300 };
        }
      }
      const turnChanged = Number(payload.turn) !== Number(envelope.state.turn);
      envelope.state.phase = phase;
      if (payload.turn != null) envelope.state.turn = Number(payload.turn);
      showBanner(
        {
          kind: "phase",
          title: t("{phase} 페이즈", { phase: PHASE_LABELS[phase] ?? phase }),
          sub: turnChanged ? t("턴 {turn}", { turn: String(payload.turn) }) : undefined,
        },
        // 페이즈·턴 전환 연출은 1초 안에 끝낸다(AI는 그사이·그 뒤에 생각해도 된다).
        dur(turnChanged ? 950 : 750),
      );
      return { envelope, ms: turnChanged ? 900 : 650 };
    }

    case "card_moved":
    case "private_event": {
      const isPrivate = event.type === "private_event";
      if (isPrivate && payload.event_type !== "card_moved") return { envelope, ms: 0 };
      const from = payload.from_player as Side;
      const to = payload.to_player as Side;
      const fromZone = payload.from_zone as ZoneName;
      const toZone = payload.to_zone as ZoneName;
      if (!players[from] || !players[to] || !players[from].zones[fromZone] || !players[to].zones[toZone]) {
        return { envelope, ms: 0 };
      }
      const found = isPrivate ? null : locate(envelope, payload.card_instance_id);
      // 겟: 상대가 가져간 카드를 효과 발동처럼 화면 가운데에 한 번 띄운다(리스트·얼티밋은 공개 영역).
      const opponentGet = !isPrivate && payload.reason === "get" && to !== me && toZone === "hand" && speed < 4;
      const getCard = opponentGet ? activationCard(envelope, payload, to) : null;
      if (getCard) {
        showActivation(
          {
            side: to,
            card: getCard,
            label: t("겟"),
            text: t("상대가 {zone}에서 패로 가져간 카드", { zone: ZONE_LABELS[fromZone] ?? t("리스트") }),
            from: found ? boardRect(String(payload.card_instance_id)) : undefined,
          },
          dur(1700),
        );
      }
      // 패로 들어가는 카드는 공개된다. 내 화면에서 보이지 않던 카드(사이드·뒷면 카드 등)였다면
      // 상대(관전자 포함)에게 잠시 보여 준다. 이미 보이던 카드는 기록으로 충분하다.
      if (!getCard && !isPrivate && payload.revealed && to !== me && !found) {
        showBanner(
          {
            kind: "card",
            title: t("상대가 {zone}에서 패로 가져간 카드", { zone: ZONE_LABELS[fromZone] ?? t("비공개 영역") }),
            card: { ...visibleStub(to, toZone, payload), face_up: true, hidden: false },
            tone: "neutral",
          },
          dur(1800),
        );
      }
      let moved: BoardCard | null;
      if (found) {
        moved = players[found.side].zones[found.zone].splice(found.index, 1)[0];
        if (!moved.hidden) moved = placeVisible(moved, to, toZone, me, envelope.role);
        else moved = hiddenStub(to, toZone);
      } else {
        const taken = takeFrom(envelope, from, fromZone, true);
        if (!taken && isPrivate) return { envelope, ms: 0 };
        moved =
          isPrivate || !payload.card_instance_id
            ? hiddenStub(to, toZone)
            : placeVisible(visibleStub(to, toZone, payload), to, toZone, me, envelope.role);
      }
      if (moved.hidden === false && toZone === "battle" && payload.reason === "ready") moved = { ...moved, face_up: false };
      // 존을 옮기면 걸려 있던 효과(배틀 동안 등)는 끝난다. 남아 있으면 최종 상태가 다시 붙인다.
      if (moved.hidden === false && fromZone !== toZone && moved.stat_changes) {
        const { stat_changes: _dropped, ...rest } = moved;
        moved = rest as VisibleCard;
      }
      // 거미·단검처럼 개수로만 보여 주는 토큰(Q-AUTO-012)은 카드를 날리지 않고 체력 아래 개수만 바꾼다.
      const counterKey = typeof payload.counter_token === "string" ? payload.counter_token : "";
      if (counterKey) {
        const bump = (side: Side, delta: number) => {
          const state = (players[side].passive_state ??= {});
          const entry = state[counterKey] ?? { label: t("{card} 토큰", { card: String(payload.card_label ?? t("토큰")).replace(/[「」]/g, "") }), derived: true };
          state[counterKey] = { ...entry, count: Math.max(0, Number(entry.count ?? 0) + delta) };
        };
        if (fromZone === "lumen") bump(from, -1);
        if (toZone === "lumen") {
          bump(to, 1);
          if (!moved.hidden) moved = { ...moved, state_counter_token: counterKey };
        }
        players[to].zones[toZone].push(moved);
        if (cardFx) {
          const move = { from, to, fromZone, toZone, card: moved, counterKey };
          charEffectMoved(fxContext, move, String(payload.reason ?? ""), null, charCardMoved(fxContext, move, 0));
        }
        // 토큰을 여럿 한꺼번에 옮길 때(거미 30마리 등)는 짧게 이어 붙인다.
        const more = nextIsRepeat((next) => next.type === "card_moved" && next.payload?.counter_token === counterKey);
        return { envelope, ms: more ? 70 : 200 };
      }
      // 브레이크: 카드가 떠나기 전 자리에서 카드가 조각나 흩어진다(anim/shatter.ts). 카드를 그리지 않는 자리면 파편 알갱이만.
      // 린 기술이면 불티가 불씨 묶음으로 날아간다.
      let shattered = false;
      // 효과 연출이 떠난 자리를 알 수 있게, 옛 화면이 남아 있을 때 잰다
      const leftFrom = cardFx && !isPrivate && payload.card_instance_id != null ? cardSpot(String(payload.card_instance_id)) : null;
      if (toZone === "break" && fromZone !== "break" && !isPrivate && speed < 4) {
        const brokenId = payload.card_instance_id != null ? String(payload.card_instance_id) : undefined;
        if (brokenId && lwSynced.has(brokenId)) {
          shattered = true;
        } else {
          const spot = cardSpot(brokenId);
          shattered = playCardShatter(brokenId, speed);
          if (!shattered) playShatter(spot, speed);
          if (cardFx && players[from].passive_state?.ember != null) playCinder(spot, from === me ? "me" : "opp", speed);
        }
      }
      // 어느 카드가 어디로 갔는지 보이도록 영역 사이를 날아가 도착 영역 위에서 커졌다 작아진다(anim/moves.ts).
      // 4배속으로 밀린 이벤트를 따라잡을 때는 건너뛴다.
      // 조각난 카드는 브레이크 존으로 날아가지 않는다(조각이 흩어진 뒤 브레이크 존에 쌓여 있다).
      if (speed < 4 && !shattered) {
        queueMove({
          instanceId: !isPrivate && payload.card_instance_id != null ? String(payload.card_instance_id) : null,
          fromOwner: from,
          fromZone,
          toOwner: to,
          toZone,
          hidden: !!moved.hidden,
          brief: quick,
        });
      }
      players[to].zones[toZone].push(moved);
      // 거미가 기어 오고, 핀프 파츠가 장착되고, 미녕이가 상대 루멘 존에 도장을 찍는다(카드가 도착할 무렵)
      if (cardFx) {
        const move = { from, to, fromZone, toZone, card: moved, counterKey };
        const staged = charCardMoved(fxContext, move, 650);
        // 효과가 옮긴 카드면 그 효과의 이동 연출(발동할 때가 아니라 지금)
        charEffectMoved(fxContext, move, String(payload.reason ?? ""), leftFrom, staged);
      }
      // 다음 이동은 앞 카드가 커진 채로 머무는 동안 보이고 나서 시작한다(겹쳐도 작아지는 동안만).
      return { envelope, ms: getCard ? 1250 : 1000 };
    }

    case "card_visibility_changed": {
      // 손패 여러 장이 연달아 공개되면(샤프 마인드 등) 한 장씩 띄우지 않고 시작 패 확인처럼 한 창에 모아 보여 준다.
      if (speed < 4 && isNewReveal(event) && queue[0] && isNewReveal(queue[0])) {
        const group = [event];
        while (queue[0] && isNewReveal(queue[0])) group.push(queue.shift()!);
        envelope.event_count = group[group.length - 1].seq;
        const groups: { side: Side; cards: VisibleCard[] }[] = [];
        for (const item of group) {
          const card = revealInHand(envelope, item);
          if (!card) continue;
          const side = item.actor as Side;
          const entry = groups.find((candidate) => candidate.side === side);
          if (entry) entry.cards.push(card);
          else groups.push({ side, cards: [card] });
        }
        if (!groups.length) return { envelope, ms: 0 };
        // 상대 손패를 먼저 보여 준다.
        groups.sort((left, right) => Number(left.side === me) - Number(right.side === me));
        revealWait = showReveal(groups, dur(8000));
        return { envelope, ms: 0 };
      }
      // 효과로 공개된 손패(요한 예지 등): 카드를 효과 발동처럼 한 번 띄워 강조하고, 손패에도 앞면으로 둔다.
      const owner = actor as Side;
      if (!payload.face_up || payload.was_face_up || !players[owner]) return { envelope, ms: 0 };
      const detail = { ...((payload.card as Record<string, unknown> | undefined) ?? {}) };
      const found = locate(envelope, payload.card_instance_id);
      if (found?.zone && found.zone !== "hand") return { envelope, ms: 0 };
      const hand = players[owner].zones.hand;
      if (found) {
        const card = hand[found.index];
        if (!card.hidden) hand[found.index] = { ...card, face_up: true };
      } else {
        // 상대 손패는 뒷면 자리만 있으므로 그중 하나를 공개된 카드로 바꾼다(최종 상태가 다시 맞춘다).
        const slot = hand.map((card) => card.hidden).lastIndexOf(true);
        const shown = { ...visibleStub(owner, "hand", payload), ...detail, face_up: true } as VisibleCard;
        if (slot >= 0) hand[slot] = shown;
      }
      const popup = speed < 4 ? activationCard(envelope, payload, owner) : null;
      if (!popup) return { envelope, ms: 0 };
      const handRect = owner === me ? undefined : document.querySelector(".opp-hand")?.getBoundingClientRect();
      showActivation(
        {
          side: owner,
          card: { ...popup, ...(found ? {} : detail), face_up: true } as VisibleCard,
          label: t("공개"),
          text: owner === me ? t("상대에게 공개된 내 손패") : t("공개된 상대 손패"),
          from: found
            ? boardRect(String(payload.card_instance_id))
            : handRect && { x: handRect.left + handRect.width / 2, y: handRect.top + handRect.height / 2, width: handRect.height * 0.7 },
        },
        dur(1700),
      );
      return { envelope, ms: 1250 };
    }

    case "battle_revealed": {
      const revealed: Side[] = [];
      for (const side of ["p1", "p2"] as const) {
        const entry = payload[side] as Record<string, unknown> | undefined;
        if (!entry) continue;
        const battle = players[side].zones.battle;
        const index = battle.findIndex((card) => !card.hidden && card.instance_id === entry.card_instance_id);
        revealed.push(side);
        if (index >= 0) {
          battle[index] = { ...(battle[index] as VisibleCard), face_up: true };
          continue;
        }
        const hidden = battle.findIndex((card) => card.hidden);
        const stub = visibleStub(side, "battle", entry);
        if (hidden >= 0) battle[hidden] = stub;
        else battle.push(stub);
      }
      // 수비·특수 얼티밋은 공개될 때 컷인(둘 다면 우선권 쪽 하나만). 공격 얼티밋은 판정에서 들어갔을 때 띄운다.
      // 따라잡는 중에는 건너뛴다.
      let cutin = 0;
      if (cardFx) {
        const order = envelope.state.priority_player === "p2" ? (["p2", "p1"] as const) : (["p1", "p2"] as const);
        for (const side of order) {
          if (!revealed.includes(side)) continue;
          const entry = payload[side] as Record<string, unknown>;
          const card = players[side].zones.battle.find((item) => !item.hidden && item.instance_id === entry.card_instance_id) as VisibleCard | undefined;
          if (card) cutin = ultimateCutIn(envelope, side, card, me, dur);
          if (cutin) break;
        }
      }
      return { envelope, ms: 900 + cutin };
    }

    case "battle_judged": {
      settleActivations();
      // 1) 판정 속도(FP 반영)를 카드에 보여 주고, 2) 잠시 뒤 두 카드가 돌진하는 연출을 한다.
      // 앞 배틀에서 미뤄 두고 데미지가 오지 않은 타격은 버린다.
      deferredStrikes.clear();
      strikeHooks.clear();
  techniques.clear();
      flushStrikeStats();
      const showedSpeed = applyStatEvent(envelope, event.type, payload);
      const plan = clashPlan((payload.result ?? {}) as Partial<Record<Side, string>>);
      const shownPause = showedSpeed ? 700 : 150;
      // 블랙 다트·니들 스파이크가 방어를 무시하고 들어가면, 돌진 전에 보드 위 그림 연출을 먼저 한다.
      const pierce = plan && cardFx ? violaPierce(payload) : null;
      let pierceMs = 0;
      const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_instance_id?: string }>>;
      const ids = { p1: cards.p1?.card_instance_id, p2: cards.p2?.card_instance_id };
      const sideOf = (id: string | undefined): Side | null => (id && ids.p1 === id ? "p1" : id && ids.p2 === id ? "p2" : null);
      // 카드 데미지가 이어지면 지금은 맞히지 않고, 데미지를 처리하는 순간(hp_changed)에 타격한다. 기술 연출이 대신 맞히는 카드도 같다.
      const strikers = plan && speed < 4 ? battleDamageAhead(plan.kind, ids) : [];
      /** 기술 연출을 데미지 순간으로 미룬다. 데미지가 없으면 지금 쏘고 그 시간을 돌려준다 */
      const technique = (id: string | undefined, impact: number, total: number, play: () => void) => {
        if (id && strikers.includes(id)) {
          techniques.set(id, { impact, total, play });
          return 0;
        }
        later(dur(shownPause), play);
        return total;
      };
      if (pierce) {
        const dart = pierce.kind === "dart";
        pierceMs = technique(pierce.from, dart ? DART_HIT_MS : NEEDLE_HIT_MS, dart ? DART_MS : NEEDLE_MS, () => {
          // 방어를 뚫고 상대 몸(손패 쪽, 명치)에 꽂힌다
          (dart ? playDart : playNeedles)(pierce.from, bodyId(ids.p1 === pierce.to ? "p1" : "p2"), speed);
        });
      }
      // 타오: 패왕포효권 -동-이 들어가면 돌진 전에 빔을 쏜다. 손 판정 적중의 젤리, -발- 방어의 젤리 두 손은 부딪히는 순간.
      const tao = plan && cardFx ? taoJudged(envelope, payload) : [];
      const beam = tao.find((item) => item.kind === "beam");
      const fieldOf = (side: Side) => (side === me ? "me" : "opp") as "me" | "opp";
      const otherOf = (side: Side) => (side === "p1" ? "p2" : "p1") as Side;
      if (beam && !pierce) {
        pierceMs = technique(beam.own, BEAM_HIT_MS, BEAM_MS, () => playBeam(beam.own, bodyId(otherOf(beam.side)), fieldOf(otherOf(beam.side)), speed));
      }
      const pause = shownPause + pierceMs;
      // 공격 얼티밋 적중, 이단처형 마무리 등 판정에 걸린 카드 연출은 카드가 부딪히는 순간에 하나만 띄운다.
      const impact = pause + CLASH_MS * 0.45;
      // 카드끼리 실제로 부딪히는 순간(playClash의 접촉)
      const contactAt = pause + CLASH_MS * 0.3;
      // 기술 연출(다트·니들·빔·캐릭터 판정 연출)이 맞히는 장면을 대신하는 쪽. 그 쪽 카드만 돌진하지 않는다.
      const replaced = new Set<Side>();
      if (pierce) {
        const side = sideOf(pierce.from);
        if (side) replaced.add(side);
      }
      if (beam && !pierce) replaced.add(beam.side);
      if (plan && cardFx) for (const side of ["p1", "p2"] as const) {
        if (!judgedReplacesClashOf(payload, side)) continue;
        replaced.add(side);
        const id = ids[side];
        const lead = judgedLead(payload, side);
        const cardsMap = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string }>>;
        const upper = String(cardsMap[side]?.card_code ?? "").toUpperCase();
        const sigTiming = isRefinedFx() ? REFINED_HIT_DELAYS[upper] : undefined;
        if (id && strikers.includes(id) && !techniques.has(id)) {
          techniques.set(id, {
            impact: lead,
            total: lead + (sigTiming ? sigTiming.delay + sigTiming.tail : 500),
            ...(sigTiming ? { hitDelay: sigTiming.delay } : {}),
          });
        }
      }
      // 손 판정 적중의 젤리 도장은 그 카드가 맞히는 순간 몸(명치)에 찍힌다. 막은 -발-의 젤리 두 손은 카드가 부딪히기 직전에 펼쳐진다.
      const paws = tao.filter((item) => item.kind === "paw");
      for (const item of tao) {
        if (item.kind === "foot") later(dur(Math.max(pause, contactAt - 250)), () => playFootGuard(item.own, item.other, fieldOf(item.side), speed));
      }
      let deferred = false;
      let finisher = 0;
      if (plan) {
        // 4배속으로 밀린 이벤트를 따라잡을 때는 소리를 내지 않는다.
        const quiet = speed >= 4;
        if (strikers.length) {
          deferred = true;
          for (const id of strikers) {
            deferredStrikes.add(id);
            // 그 카드의 판정 연출(fx/packs)과 공격 얼티밋·이단처형 컷인도 그 카드가 타격하는 순간에 낸다.
            const side = sideOf(id) as Side;
            strikeHooks.set(id, (at: number) => {
              if (!cardFx) return 0;
              charJudged(fxContext, payload, at, side);
              for (const item of paws) if (item.side === side) later(dur(at), () => playPawStamp(bodyId(otherOf(side)), fieldOf(otherOf(side)), speed));
              return ultimateHitCheck(envelope, payload, me, at, dur, side) || executionCheck(envelope, payload, me, at, dur, side);
            });
          }
          // 타격하지 않는 쪽의 판정 연출은 판정 때 낸다
          for (const side of ["p1", "p2"] as const) {
            if (strikers.includes(String(ids[side] ?? ""))) continue;
            if (cardFx) charJudged(fxContext, payload, impact, side);
            for (const item of paws) if (item.side === side) later(dur(impact), () => playPawStamp(bodyId(otherOf(side)), fieldOf(otherOf(side)), speed));
          }
          const clashCards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string }>>;
          const clashCodes: Partial<Record<Side, string | undefined>> = {
            p1: clashCards.p1?.card_code,
            p2: clashCards.p2?.card_code,
          };
          if (plan.kind === "clash") {
            // 상쇄는 가운데에서 부딪혀 튕겨 나는 판정 장면이다. 데미지 차이는 이긴 쪽이 이어서 타격한다.
            later(dur(pause), () => playClash(plan, ids, speed, quiet, false, clashCodes));
            later(dur(pause + CLASH_MS), settleClash);
          } else {
            later(dur(pause), () => playReady(strikers.filter((id) => !replaced.has(sideOf(id) as Side)), speed));
          }
        } else {
          // 기술 연출이 맞히는 장면을 모두 대신하면 카드는 제자리에서 결과만 보인다.
          // 동시 히트에서 한쪽만 대신하면 다른 쪽 카드는 그대로 돌진한다.
          const still = replaced.size > 0 && (plan.kind !== "trade" || replaced.size === 2);
          const clashCards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string }>>;
          const clashCodes: Partial<Record<Side, string | undefined>> = {
            p1: clashCards.p1?.card_code,
            p2: clashCards.p2?.card_code,
          };
          if (cardFx) charJudged(fxContext, payload, impact);
          for (const item of paws) later(dur(still ? impact : contactAt), () => playPawStamp(bodyId(otherOf(item.side)), fieldOf(otherOf(item.side)), speed));
          later(dur(pause), () => playClash(plan, ids, speed, quiet, still, clashCodes));
          later(dur(pause + CLASH_MS), settleClash);
          finisher = cardFx ? ultimateHitCheck(envelope, payload, me, impact, dur) || executionCheck(envelope, payload, me, impact, dur) : 0;
        }
      }
      const clashMs = plan ? (deferred && plan.kind !== "clash" ? CLASH_MS * 0.6 : CLASH_MS + 250) : 400;
      return { envelope, ms: pause + clashMs + (finisher ? finisher * 0.6 : 0) };
    }

    case "hp_changed": {
      if (!players[actor]) return { envelope, ms: 0 };
      const amount = Number(payload.amount ?? 0);
      const before = players[actor].hp;
      players[actor].hp = Number(payload.after ?? players[actor].hp);
      const lost = before - players[actor].hp;
      if (lost > 0) {
        comboDamage(actor, lost);
        const sourceId = payload.source_card_instance_id;
        if (sourceId) {
          const key = `${actor}:${sourceId}`;
          cardDamage.set(key, (cardDamage.get(key) ?? 0) + lost);
        }
      }
      // 연타(양극 유성연섬권 100×12, 럴러바이 거미 수만큼 등): 다음 숫자를 기다리지 않고 겹쳐 띄운다.
      const spread = hpRun.side === actor ? hpRun.index + 1 : 0;
      const repeat = amount < 0 && nextIsRepeat((next) => next.type === "hp_changed" && next.actor === actor && Number(next.payload?.amount ?? 0) < 0);
      hpRun = repeat ? { side: actor, index: spread } : { side: "", index: 0 };
      // 상대를 쓰러뜨려 게임이 끝나는 데미지: 숫자 없이 타격과 함께 VICTORY·FINISH 화면
      const finish = amount < 0 && players[actor].hp <= 0 && before > 0 && speed < 4 ? finishAhead() : undefined;
      // 카드 자체 데미지면 원인 카드가 지금 상대 배틀 존을 타격하고, 숫자는 맞은 자리에서 부딪히는 순간 나온다.
      const sourceId = String(payload.source_card_instance_id ?? "");
      const source = String(payload.source ?? "");
      if (amount < 0 && sourceId && lwSynced.has(sourceId) && source !== "battle" && source !== "clash") {
        // 라스트 워드 자해 1000 데미지는 1500 폭발 때 이미 동시에 띄웠으므로 상태만 갱신한다
        lwSynced.delete(sourceId);
        return { envelope, ms: 0 };
      }
      let strike: ReturnType<typeof playStrike> = null;
      let hitDelay = 0;
      let isLastWordGrapple = false;
      const attackerCardObj = sourceId
        ? (Object.values(players)
            .flatMap((player) => Object.values(player?.zones ?? {}).flat())
            .find((card) => !card.hidden && card.instance_id === sourceId) as VisibleCard | undefined)
        : undefined;
      const slashSoundOnly = isRefinedFx() && (isSlashCard(attackerCardObj?.code) || isPanCard(attackerCardObj?.code));
      if (amount < 0 && sourceId && STRIKE_SOURCES.has(source) && speed < 4 && (spread === 0 || finish)) {
        const battleSource = source === "battle" || source === "clash";
        if (!battleSource || deferredStrikes.has(sourceId)) {
          // 콤보로 쓴 패왕포효권 -동-도 카드 대신 빔이 맞힌다
          const beam = cardFx && source === "combo" ? taoComboBeam(envelope, actor === "p1" ? "p2" : "p1", sourceId) : null;
          const technique = beam
            ? { impact: BEAM_HIT_MS, total: BEAM_MS, play: () => playBeam(beam.own, bodyId(actor), actor === me ? "me" : "opp", speed) }
            : battleSource ? techniques.get(sourceId) : undefined;
          if (technique) {
            const { impact, total, hitDelay: delay = 0, play } = technique;
            hitDelay = delay;
            play?.();
            strike = { impact, total, rect: bodyRect(actor) };
            later(dur(impact + hitDelay), () => {
              if (!slashSoundOnly) playSound("hit");
              if (lost >= STRONG_STRIKE && !finish) playScreen({ effect: "shake", ms: 260, strength: 0.45 }, speed);
            });
          } else {
            const attackerCard = Object.values(players)
              .flatMap((player) => Object.values(player?.zones ?? {}).flat())
              .find((card) => !card.hidden && card.instance_id === sourceId) as VisibleCard | undefined;
            const upperCode = String(attackerCard?.code ?? "").toUpperCase();
            const comboSig = isRefinedFx() && source === "combo" ? REFINED_HIT_DELAYS[upperCode] : undefined;
            if (comboSig) {
              // 원거리 시그니처 콤보(별의 심판·스타라이트·슈팅스타): 카드가 직접 때리지 않고 빔/메테오만 쏘며 도착 순간 데미지가 들어간다
              strike = { impact: comboSig.delay, total: comboSig.delay + comboSig.tail, rect: bodyRect(actor) };
            } else {
              isLastWordGrapple = isRefinedFx() && !finish && upperCode === "RFS-AT-013";
              strike = playStrike(sourceId, actor, speed, {
                final: !!finish,
                grapple: isLastWordGrapple,
                ultimate: isRefinedFx() && !finish && !isLastWordGrapple && isUltimateAttack(attackerCard),
                strong: lost >= STRONG_STRIKE,
                code: attackerCard?.code,
              });
            }
          }
        }
        techniques.delete(sourceId);
        deferredStrikes.delete(sourceId);
      }
      // 연타(폭우참 깃털)와 효과 데미지는 한 대마다 날아와 꽂히고, 숫자는 그것이 닿는 순간 나온다(anim/charFx.ts)
      const hitFx = cardFx ? charHpChanged(fxContext, actor, payload, strike ? strike.impact : finish ? FINISH_LEAD_MS : 0, repeat || spread > 0) : { impact: 0, wait: 0 };
      // 미뤄 둔 판정 연출(fx/packs)·얼티밋 컷인을 타격이 부딪히는 순간에 낸다
      let hookMs = 0;
      const hook = sourceId ? strikeHooks.get(sourceId) : undefined;
      if (hook && amount < 0) {
        strikeHooks.delete(sourceId);
        const cut = hook(strike ? strike.impact : 0);
        if (cut) hookMs = (strike ? strike.impact : 0) + cut * 0.6;
      } else if (cardFx && strike && (source === "combo" || source === "catch")) {
        // 콤보·캐치로 쓴 카드도 부딪히는 순간 판정 때와 같은 연출을 낸다
        charStrike(fxContext, actor, payload, strike.impact);
      }
      // 히트·카운터로 얻은 FP도 이 타격이 부딪히는 순간 함께 오른다
      const damageAt = strike ? strike.impact + hitDelay : hitFx.impact;
      const statMs = sourceId && amount < 0 ? runStrikeStats(sourceId, dur(damageAt)) : 0;
      if (statMs) hookMs = Math.max(hookMs, statMs + 150);
      // 연타의 다음 대는 앞 타격이 부딪힌 점에서, 판정 연출이 이미 맞힌 데미지는 맞은 몸(명치) 자리에서 바로 숫자를 띄운다.
      if (strike) strikePoint = strike.rect;
      else if (spread === 0) strikePoint = null;
      const struckAt =
        strike?.rect ??
        (amount < 0 && (STRIKE_SOURCES.has(source) || source === "effect") && speed < 4
          ? (spread > 0 ? strikePoint : null) ?? bodyRect(actor)
          : null);
      const impactDelay = dur(damageAt);
      if (amount < 0 && speed < 4 && !slashSoundOnly) later(impactDelay, () => playSound("damage"));
      // 효과로 크게 맞아도 카드가 때릴 때처럼 화면이 흔들린다
      if (!strike && !finish && source === "effect" && lost >= STRONG_STRIKE && speed < 4) later(impactDelay, () => playScreen({ effect: "shake", ms: 260, strength: 0.45 }, speed));
      if (finish) {
        // 마무리: 숫자를 띄우지 않는다. 부딪히는 순간 체력이 0이 되고 화면이 바뀌며 글자가 나온다.
        // 타격 없이(효과 데미지) 끝나면 화면 가장자리가 어두워지며 잠깐 숨을 고른 뒤 나온다.
        const word = finishWord(finish.winner, me, envelope.role === "viewer");
        const lead = strike ? damageAt : Math.max(FINISH_LEAD_MS, hitFx.impact);
        if (strike) {
          // 슬로 모션 동안 위아래가 영화처럼 가려지고 가장자리가 어두워진다. 부딪히는 순간 걷힌다.
          const hold = Math.max(0, lead - 420);
          playScreen({ effect: "bars", in: 260, ms: hold, out: 160, strength: 0.7 }, speed);
          playScreen({ effect: "vignette", in: 300, ms: hold - 40, out: 120, strength: 0.85 }, speed);
        } else {
          playScreen({ effect: "vignette", in: 200, ms: 200, out: 260, strength: 0.75 }, speed);
        }
        flyStat({ side: actor, kind: "hp", before, after: players[actor].hp, sourceId: null, at: struckAt ?? new DOMRect(), speed, delay: dur(lead), silent: true });
        later(dur(lead), () => playFinish(word, speed));
        hpRun = { side: "", index: 0 };
        return { envelope, ms: Math.max(lead + FINISH_MS * 0.8, hitFx.wait, hookMs) };
      }
      // 원인 카드 자리에서 숫자를 크게 띄워 체력으로 날려 보낸다(anim/stats.ts). 원인을 모르면 초상 위에 띄운다.
      const arrive = flyStat({
        side: actor,
        kind: "hp",
        before,
        after: players[actor].hp,
        ...statSource(envelope, payload),
        speed,
        spread,
        at: struckAt,
        delay: impactDelay,
      });
      // 라스트 워드(1500 데미지로 끝나지 않았을 때): 폭발과 동시에 자신의 1000 자해·브레이크 파편을 터뜨린다
      if (isLastWordGrapple && sourceId) {
        const casterSide: Side = actor === "p1" ? "p2" : "p1";
        const lwSelf = queue.slice(0, 20).find(
          (ev) =>
            ev.type === "hp_changed" &&
            ev.actor === casterSide &&
            Number(ev.payload?.amount ?? 0) < 0 &&
            String(ev.payload?.source_card_instance_id ?? "") === sourceId,
        );
        if (lwSelf && players[casterSide]) {
          lwSynced.add(sourceId);
          const selfBefore = players[casterSide].hp;
          const selfAfter = Number(lwSelf.payload?.after ?? Math.max(0, selfBefore + Number(lwSelf.payload?.amount ?? -1000)));
          const arriveSelf = flyStat({
            side: casterSide,
            kind: "hp",
            before: selfBefore,
            after: selfAfter,
            sourceId: null,
            at: bodyRect(casterSide),
            speed,
            delay: impactDelay,
          });
          later(impactDelay, () => {
            if (!playCardShatter(sourceId, speed)) playShatter(struckAt ?? bodyRect(actor), speed);
          });
          if (arriveSelf && speed < 4) playHeavyHit(casterSide, speed, arriveSelf * Math.max(speed, 1));
        }
      }
      // 숫자가 체력에 닿는 순간: 회복이면 게이지에서 빛이 피어오르고, 1000 이상(타격이면 500 이상) 한 방이면 초상에서 충격파
      if (speed < 4 && !repeat && spread === 0) {
        const delay = arrive * Math.max(speed, 1);
        if (players[actor].hp > before) playHeal(actor, speed, delay);
        else if (lost >= (strike ? STRONG_STRIKE : 1000)) playHeavyHit(actor, speed, delay);
      }
      // 연타의 첫 대는 타격이 부딪힐 때까지 기다린 뒤 다음 숫자로 넘어간다.
      if (arrive && repeat) return { envelope, ms: (strike ? strike.impact : 0) + (spread >= 12 ? HIT_STEP_RUSH_MS : spread >= 6 ? HIT_STEP_FAST_MS : HIT_STEP_MS) };
      if (arrive) return { envelope, ms: Math.max(arrive + 350, hitFx.wait, strike ? strike.total + 100 : 0, hookMs) };
      addFloat({ side: actor, text: String(Math.abs(amount)), tone: amount < 0 ? "damage" : "heal" });
      if (amount < 0) shake(actor);
      return { envelope, ms: 650 };
    }

    case "fp_changed": {
      if (!players[actor]) return { envelope, ms: 0 };
      const amount = Number(payload.amount ?? 0);
      const before = players[actor].fp;
      players[actor].fp = Number(payload.after ?? players[actor].fp);
      // 콤보 타임에 얻은 FP는 콤보 타임이 끝나면 초기화되므로 얻을 때도, 초기화될 때도 연출하지 않는다.
      if (COMBO_FP_SOURCES.has(String(payload.source ?? ""))) return { envelope, ms: 0 };
      // 히트·카운터로 얻는 FP: 데미지처럼 그 카드가 타격하는 순간에 오른다. 그때까지 초상은 이전 값
      const judgedBy = String(payload.source_card_instance_id ?? "");
      if (payload.source === "judgment" && amount > 0 && deferredStrikes.has(judgedBy)) {
        const after = players[actor].fp;
        const sourceInfo = statSource(envelope, payload);
        const release = holdStat(actor, "fp", before);
        const list = strikeStats.get(judgedBy) ?? [];
        list.push((delay) => {
          const arrive = flyStat({ side: actor, kind: "fp", before, after, ...sourceInfo, speed, delay });
          release();
          if (arrive) return arrive;
          if (delay > 0) later(delay, () => addFloat({ side: actor, text: `FP +${amount}`, tone: "fp" }));
          else addFloat({ side: actor, text: `FP +${amount}`, tone: "fp" });
          return delay * Math.max(speed, 1) + 380;
        });
        strikeStats.set(judgedBy, list);
        return { envelope, ms: 0 };
      }
      const chillFx = cardFx ? charFpChanged(fxContext, actor, payload) : 0;
      const arrive = flyStat({ side: actor, kind: "fp", before, after: players[actor].fp, ...statSource(envelope, payload), speed });
      // 효과(네버모어·밤의 장막 등)로 FP가 0이 되면 FP 자리에서 별빛이 흩어진다. 배틀마다 하는 속도 초기화는 빼고.
      const wiped = players[actor].fp === 0 && before > 0 && (payload.reset || payload.source === "effect");
      if (wiped && speed < 4) playFpScatter(actor, speed, arrive * Math.max(speed, 1));
      if (arrive) return { envelope, ms: Math.max(arrive + 150, chillFx) };
      addFloat({ side: actor, text: `FP ${amount > 0 ? "+" : ""}${amount}`, tone: "fp" });
      return { envelope, ms: 380 };
    }

    case "modifier_added":
    case "speed_fixed":
    case "judgment_modified":
      if (!applyStatEvent(envelope, event.type, payload)) return { envelope, ms: 0 };
      comboCardChanged((id) => visibleAt(envelope, id));
      // 카드 위 표시가 튀어나오는 것을 볼 수 있게 잠시 머문다.
      return { envelope, ms: 900 };

    // 카운터: 바뀌는 순간에 개수와 배경(불씨·상흔·등불)을 바꾸고, 줄면 사라지는 그 자리에 연출을 낸다
    case "counter_changed": {
      if (actor !== "p1" && actor !== "p2") return { envelope, ms: 0 };
      const key = String(payload.counter ?? "");
      const state = players[actor].passive_state;
      const entry = state?.[key];
      // 처음 생기는 카운터는 이름을 모르므로 최종 상태가 올 때 나타난다
      if (!state || !entry || typeof entry !== "object") return { envelope, ms: 0 };
      const after = Number(payload.count ?? 0);
      const ms = cardFx && speed < 4 ? charCounterSpent(fxContext, actor, key, Number(payload.before ?? 0), after) : 0;
      state[key] = { ...entry, count: after };
      return { envelope, ms };
    }

    // 토큰 제거: 거미·단검은 개수로, 나머지(개러지 토큰)는 카드로 보인다
    case "token_deleted": {
      const found = locate(envelope, payload.card_instance_id);
      if (!found) return { envelope, ms: 0 };
      const live = cardFx && speed < 4;
      const rect = live ? cardSpot(String(payload.card_instance_id)) : null;
      const [token] = players[found.side].zones[found.zone].splice(found.index, 1);
      const key = !token.hidden ? String(token.state_counter_token ?? "") : "";
      const entry = key ? players[found.side].passive_state?.[key] : undefined;
      if (!entry || typeof entry !== "object") return { envelope, ms: live ? charTokenGone(fxContext, found.side, rect) : 0 };
      const before = Number(entry.count ?? 0);
      const ms = live ? charCounterSpent(fxContext, found.side, key, before, before - 1) : 0;
      players[found.side].passive_state![key] = { ...entry, count: Math.max(0, before - 1) };
      return { envelope, ms: nextIsRepeat((next) => next.type === "token_deleted") ? Math.min(ms, 70) : ms };
    }

    case "effect_resolved": {
      if (isRefinedFx() && String(payload.ability_id ?? "").toLowerCase() === "rfs-at-013-n2" && lwSynced.has(String(payload.card_instance_id ?? ""))) {
        return { envelope, ms: 0 };
      }
      // 이 효과가 카드를 옮길 때 낼 연출은 실제로 옮겨지는 이벤트까지 기다린다(charEffectMoved)
      if (cardFx && (actor === "p1" || actor === "p2")) armEffectMoves(fxContext, actor, payload);
      if (BALLARE_RIBBON_ENABLED && payload.ability_id === BALLARE_ABILITY) ballarePending = true;
      // 처형의 밤: 그 턴 동안 붉은 밤(상태로 남지 않으므로 턴을 기억한다). 컷인이 끝날 무렵 바꾼다.
      if (payload.ability_id === WOLF_EXECUTION_ABILITY && (actor === "p1" || actor === "p2")) {
        const turn = envelope.state.turn;
        later(cardFx && speed < 4 ? dur(1200) : 0, () => useExecutionNight.getState().mark(actor, turn));
      }
      const text = plainMarkup(payload.effect_label);
      const side = actor === "p1" || actor === "p2" ? actor : "system";
      const label = String(payload.card_label ?? "");
      // 발동한 카드를 잠깐 크게 띄운다. 따라잡는 중(4배속)이거나 카드를 알 수 없으면 효과문 띠만 보여 준다.
      const card = speed < 4 ? activationCard(envelope, payload, side) : null;
      // 전용 연출이 있는 효과(밤의 장막, 라스트 워드)는 카드 팝업 대신 화면 연출로 보여 준다.
      if (cardFx && side !== "system") {
        const special = abilityCutIn(envelope, payload.ability_id, side, card, me, dur);
        if (special) return { envelope, ms: special - 300 };
      }
      // 이어지는 캐치: 방금 본 같은 효과이므로 카드를 다시 띄우지 않는다
      if (quick) return { envelope, ms: 0 };
      if (card) {
        showActivation({ side, card, label, text, from: boardRect(card.instance_id) }, dur(1700));
        if (cardFx && side !== "system") charAbility(fxContext, side, card, payload.ability_id);
        return { envelope, ms: 1250 };
      }
      if (!text) return { envelope, ms: 0 };
      showRibbon({ side, card: label, text }, dur(1500));
      return { envelope, ms: 900 };
    }

    // 수동 모드: 신호(효과 발동·콤보 타임·캐치 타임)와 기록 메모
    case "signal":
      showBanner({ kind: "text", title: String(payload.label ?? payload.signal ?? ""), tone: actor === me ? "good" : "bad" }, dur(900));
      return { envelope, ms: 600 };

    case "judge_action":
    case "judge_ready_warning":
      showBanner({ kind: "text", title: t("운영자 조치"), tone: "bad" }, dur(1200));
      return { envelope, ms: 600 };

    case "log_note":
      showRibbon({ side: actor === "p1" || actor === "p2" ? actor : "system", card: actor === me ? t("나") : t("상대"), text: String(payload.text ?? "") }, dur(1800));
      return { envelope, ms: 300 };

    case "combo_started":
      applyStatEvent(envelope, event.type, payload);
      // 동시 콤보 정리(mutual)는 실제 콤보가 아니다.
      if (payload.mutual) return { envelope, ms: 0 };
      if (actor !== "p1" && actor !== "p2") return { envelope, ms: 0 };
      // 콤보를 연 카드의 연출(펜리르 스틱스 X자 등, fx/packs). 콤보 컷인과 함께 나온다.
      if (cardFx) charComboOpened(fxContext, actor, payload.source_card_instance_id);
      // 일반 콤보의 시작 카드는 히트·카운터로 콤보 타임을 연 공격 기술(1콤보)이다. 특수 콤보는 시작 카드를 세지 않는다.
      // 합계에는 콤보 타임을 연 기술이 준 데미지부터 넣는다.
      comboStart(
        actor,
        actor === me,
        visibleAt(envelope, payload.source_card_instance_id),
        !payload.special,
        cardDamage.get(`${actor === "p1" ? "p2" : "p1"}:${payload.source_card_instance_id}`) ?? 0,
      );
      if (speed >= 4) return { envelope, ms: 0 };
      return { envelope, ms: comboStartCutIn(envelope, actor, me, dur) - 250 };

    case "combo_card_used": {
      const base = applyStatEvent(envelope, event.type, payload) ? 900 : 350;
      if (actor !== "p1" && actor !== "p2") return { envelope, ms: base };
      const card = visibleAt(envelope, payload.card_instance_id);
      comboHit(actor, actor === me, card);
      // 콤보로 쓴 카드의 연출은 그 카드가 데미지를 넣는 순간에 낸다(charStrike)
      return { envelope, ms: base };
    }

    case "combo_ended":
      if (speed >= 4) {
        useFx.setState({ combo: null });
        return { envelope, ms: 0 };
      }
      return { envelope, ms: comboEndCutIn(envelope, me, dur) };

    // 처형의 밤으로 특수 승리: 달이 타오르고, 상대 필드 전체를 붉은 X자로 벤 뒤 컷인
    case "game_finished": {
      const winner = payload.winner;
      // 보통 승리: 내가 이겼거나(관전이면 누가 이기든) 꽃가루가 쏟아진다
      if (payload.reason !== WOLF_EXECUTION_REASON && (winner === "p1" || winner === "p2") && speed < 4 && (winner === me || envelope.role === "viewer")) {
        playConfetti();
      }
      if (payload.reason !== WOLF_EXECUTION_REASON || (winner !== "p1" && winner !== "p2")) return { envelope, ms: 0 };
      const night = useExecutionNight.getState();
      night.mark(winner, envelope.state.turn);
      night.setFinale(winner);
      if (!cardFx) return { envelope, ms: 0 };
      playClaw(undefined, winner === me ? "opp" : "me", speed, "finale");
      return { envelope, ms: 900 + wolfFinaleCutIn(envelope, winner, me, 900, dur) * 0.7 };
    }

    case "catch_started":
      if (speed >= 4) return { envelope, ms: 0 };
      if (quick) {
        // 두 번째부터는 화면을 덮지 않는 작은 횟수 표시만
        showBanner({ kind: "text", title: `CATCH ×${catchRun.made + 1}`, scale: 0.6, tone: actor === me ? "good" : "bad" }, dur(1100));
        return { envelope, ms: 120 };
      }
      playCatchRush(speed, actor === me);
      return { envelope, ms: catchBanner(payload, actor === me, dur) };

    case "card_broken":
      if (isRefinedFx() && lwSynced.has(String(payload.card_instance_id ?? ""))) {
        return { envelope, ms: 0 };
      }
      if (players[actor]) addFloat({ side: actor, text: t("브레이크"), tone: "info" });
      return { envelope, ms: 350 };

    // 요한 선언(디제스터 원·판도라 박스 등): 고른 상대 패를 양쪽이 잠시 함께 확인한다.
    case "card_inspected": {
      // 오더: 아이기스 ①: 상대 패 1장을 골라 서로 확인한다(mutual). 요한의 추측은
      // card_guess_resolved가 같은 카드를 보여 주므로 여기서는 띄우지 않는다.
      if (!payload.mutual) return { envelope, ms: 0 };
      const card = payload.card as VisibleCard | undefined;
      if (!card || card.hidden) return { envelope, ms: 0 };
      const mine = actor === me;
      const copied = !!payload.defense_copied;
      showBanner(
        {
          kind: "card",
          title: mine ? t("상대 패 확인") : t("상대가 내 패를 확인"),
          sub: copied ? t("수비 기술: 수비 판정을 모두 얻음") : t("수비 기술이 아님"),
          card: { ...card, face_up: true, hidden: false },
          tone: envelope.role === "viewer" ? "neutral" : copied === mine ? "good" : "bad",
        },
        dur(2200),
      );
      return { envelope, ms: 1200 };
    }

    // CMYK 세트: 세트된 기술 위로 음표
    case "card_attached":
      return { envelope, ms: cardFx && (actor === "p1" || actor === "p2") ? charCardAttached(fxContext, actor, payload) : 0 };

    case "card_guess_resolved": {
      const card = payload.card as VisibleCard | undefined;
      if (!card || card.hidden) return { envelope, ms: 0 };
      const guess = GUESS_LABELS[String(payload.guess ?? "")] ?? String(payload.guess ?? "");
      const correct = !!(payload.correct ?? payload.guess_correct);
      if (cardFx && (actor === "p1" || actor === "p2")) charGuessed(fxContext, actor, payload, correct);
      const mine = actor === me;
      showBanner(
        {
          kind: "card",
          title: mine ? t("내 선언: {guess}", { guess }) : t("상대 선언: {guess}", { guess }),
          sub: correct ? t("적중!") : t("빗나감"),
          card: { ...card, face_up: true, hidden: false },
          tone: envelope.role === "viewer" ? "neutral" : correct === mine ? "good" : "bad",
          // 요한: 적중하면 공개된 카드 뒤에 예언의 마법진을 잠깐 깐다(빗나가면 아무것도 없음)
          backdrop: cardFx && correct ? "yohan_oracle_circle" : undefined,
          // 배틀 존을 가리지 않게, 선언한 쪽의 효과 발동 카드가 뜨는 자리에 띄운다
          side: actor === "p1" || actor === "p2" ? actor : undefined,
        },
        dur(2000),
      );
      // 가로 화면에서는 이 자리가 초상을 가린다. 결과(FP·데미지)가 초상에 닿기 전에 사라지게 한다
      return { envelope, ms: 1500 };
    }

    default:
      return { envelope, ms: 0 };
  }
}
