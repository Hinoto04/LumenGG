import { clearFx } from "../../anim/fx";
import { pushEnvelope, pushEvents } from "../../anim/playback";
import { runSteps, type FxPlace, type FxZone } from "../../fx/recipe";
import type { FxStep } from "../../fx/types";
import type { GameEvent, PlayEnvelope, Side } from "../../protocol";
import { perspective, usePlay } from "../../store";
import { leadMs, tailMs } from "./schema";

/**
 * 편집 중인 단계를 지금 보드(픽스처 대전 판) 위에 그린다.
 * "단계만"은 recipe.runSteps로 바로 그리고, "실전처럼"은 가짜 이벤트를 실제 재생기에 넣는다(카드 충돌·데미지 숫자까지).
 */

export interface PreviewSetup {
  /** self를 내 쪽 배틀 카드로 할지 상대 쪽으로 할지 */
  side: "me" | "opp";
  fromZone: string;
  toZone: string;
  /** 세트 색 순환 미리보기: 숫자면 그 색, null이면 색 없이 */
  hue?: number | null;
  monoParticles?: string;
}

export interface Board {
  envelope: PlayEnvelope;
  me: Side;
  rival: Side;
  mine?: string;
  theirs?: string;
}

export function board(): Board | null {
  const envelope = usePlay.getState().envelope;
  if (!envelope?.state?.players) return null;
  const { me } = perspective(envelope);
  const rival: Side = me === "p1" ? "p2" : "p1";
  const id = (side: Side) => {
    const value = envelope.state.players[side]?.zones.battle?.[0]?.instance_id;
    return value == null ? undefined : String(value);
  };
  return { envelope, me, rival, mine: id(me), theirs: id(rival) };
}

/** 단계 목록이 차지하는 시간 범위(ms, 맞는 순간 = 0) */
export function spanOf(steps: FxStep[]): { start: number; end: number } {
  let start = 0;
  let end = 600;
  for (const step of steps) {
    const t = step.t ?? 0;
    start = Math.min(start, t - leadMs(step));
    end = Math.max(end, t + tailMs(step), t + (step.hold ?? 0));
  }
  return { start, end };
}

/** 단계만 그린다. 맞는 순간(0)이 몇 ms 뒤인지 돌려준다(재생 위치 표시용, 배속 반영 전) */
export function playSteps(steps: FxStep[], setup: PreviewSetup, speed: number): number {
  const b = board();
  if (!b) return 0;
  const self = setup.side === "me" ? b.me : b.rival;
  const field = setup.side;
  const zone = (name: string): FxZone => ({ owner: self, zone: name, field });
  const place: FxPlace = {
    field,
    source: setup.side === "me" ? b.mine : b.theirs,
    target: setup.side === "me" ? b.theirs : b.mine,
    fromZone: zone(setup.fromZone),
    toZone: zone(setup.toZone),
    hue: setup.hue,
    monoParticles: setup.monoParticles,
  };
  const moment = Math.max(0, -spanOf(steps).start);
  runSteps(steps, place, moment, speed, (ms) => ms / speed);
  return moment;
}

export function stopAll() {
  clearFx();
}

function send(next: PlayEnvelope, events: Record<string, unknown>[]) {
  let seq = next.event_count;
  const numbered = events.map((event) => ({ ...event, seq: ++seq }) as unknown as GameEvent);
  next.event_count = seq;
  next.version = (next.version ?? 0) + 1;
  pushEvents(numbered);
  pushEnvelope(next);
}

/** 내 배틀 카드를 이 코드로 바꾼 상태 */
function withMine(b: Board, code: string): PlayEnvelope {
  const next = structuredClone(b.envelope);
  const card = next.state.players[b.me]?.zones.battle?.[0] as Record<string, unknown> | undefined;
  if (card) card.code = code;
  usePlay.getState().setEnvelope(next);
  return structuredClone(next);
}

/** 배틀 판정 이벤트로 실제 재생(카드 충돌·결과 표시까지). 할 수 없으면 이유를 돌려준다 */
export function playJudged(code: string, result: "hit" | "counter" = "hit"): string | null {
  const b = board();
  if (!b?.mine || !b.theirs) return "양쪽 배틀 존에 카드가 있는 단계를 고르세요(위 픽스처 막대, 예: 20-battle)";
  send(withMine(b, code), [
    {
      type: "battle_judged",
      actor: "system",
      payload: {
        cards: { [b.me]: { card_code: code, card_instance_id: b.mine }, [b.rival]: { card_code: "", card_instance_id: b.theirs } },
        result: { [b.me]: result, [b.rival]: result === "counter" ? "failed_attack" : "failed_defense" },
      },
    },
  ]);
  return null;
}

/** 이 카드가 상대에게 n번 데미지를 주는 이벤트로 실제 재생 */
export function playHits(code: string, n: number, amount = 100): string | null {
  const b = board();
  if (!b?.mine || !b.theirs) return "양쪽 배틀 존에 카드가 있는 단계를 고르세요(위 픽스처 막대, 예: 20-battle)";
  const next = withMine(b, code);
  let hp = Number(next.state.players[b.rival]?.hp ?? 4000);
  const events = Array.from({ length: n }, () => {
    const before = hp;
    hp -= amount;
    return { type: "hp_changed", actor: b.rival, payload: { before, after: hp, amount: -amount, source: "effect", source_card_instance_id: b.mine } };
  });
  send(next, events);
  return null;
}

/** 내 패시브 상태를 켜고 끈다(오라·켜질 때 연출을 실제 경로로 본다) */
export function toggleState(key: string): boolean {
  const b = board();
  if (!b) return false;
  const next = structuredClone(b.envelope);
  const player = next.state.players[b.me]!;
  const on = (player.passive_state?.[key] as { value?: unknown } | undefined)?.value === true;
  player.passive_state = { ...(player.passive_state ?? {}), [key]: { value: !on } } as typeof player.passive_state;
  usePlay.getState().setEnvelope(next);
  return !on;
}

export function stateOn(key: string): boolean {
  const b = board();
  return (b?.envelope.state.players[b.me]?.passive_state?.[key] as { value?: unknown } | undefined)?.value === true;
}
