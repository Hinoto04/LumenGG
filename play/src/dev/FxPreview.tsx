import { useState } from "react";
import { pushEnvelope, pushEvents } from "../anim/playback";
import { perspective, usePlay } from "../store";
import { BALLARE_RIBBON_ENABLED } from "../anim/cardFx";
import type { BoardCard, GameEvent, PlayEnvelope, Side } from "../protocol";

/**
 * 개발용(?fixtures): 카드 전용 연출을 버튼으로 바로 본다.
 * 다트·가시·천 띠는 가짜 이벤트를 실제 재생기에 넣어 대전 때와 같은 경로로 재생한다.
 * 매혹·팜므파탈은 지금 보드 상태에 카드를 얹었다 뺀다(픽스처 단계를 옮기면 원래대로).
 */

const CHARM = "AWL-SP-003";
const FEMME = "CB01-AT-020";

function fakeCard(code: string, name: string, type = "특수"): BoardCard {
  return { instance_id: `preview-${code}`, code, name, card_id: null, face_up: true, hidden: false, type } as unknown as BoardCard;
}

/** 이벤트를 재생기에 넣고, 끝난 뒤 보일 상태(이벤트 번호만 올린 지금 상태)를 넘긴다. */
function play(envelope: PlayEnvelope, events: Omit<GameEvent, "seq">[], finalize?: (next: PlayEnvelope) => void) {
  let seq = envelope.event_count;
  const numbered = events.map((event) => ({ ...event, seq: ++seq }) as GameEvent);
  const next = structuredClone(envelope);
  next.event_count = seq;
  next.version = (envelope.version ?? 0) + 1;
  finalize?.(next);
  pushEvents(numbered);
  pushEnvelope(next);
}

function battleIds(envelope: PlayEnvelope, me: Side) {
  const rival: Side = me === "p1" ? "p2" : "p1";
  return {
    mine: envelope.state.players[me]?.zones.battle?.[0]?.instance_id,
    theirs: envelope.state.players[rival]?.zones.battle?.[0]?.instance_id,
    rival,
  };
}

export function FxPreview() {
  const envelope = usePlay((state) => state.envelope);
  const [open, setOpen] = useState(true);
  if (!envelope?.state?.players) return null;
  const { me } = perspective(envelope);
  const { mine, theirs, rival } = battleIds(envelope, me);
  const canBattle = !!mine && !!theirs;
  const lumen = envelope.state.players[me]?.zones.lumen ?? [];
  const has = (code: string) => lumen.some((card) => !card.hidden && String(card.code ?? "").toUpperCase() === code);

  const pierce = (code: string, negated: "guard" | "dodge") =>
    play(envelope, [
      {
        type: "battle_judged",
        actor: "system",
        payload: {
          cards: { [me]: { card_code: code, card_instance_id: mine }, [rival]: { card_code: "", card_instance_id: theirs } },
          result: { [me]: "hit", [rival]: "failed_defense" },
          negated_judgment: { [rival]: negated },
        },
      } as unknown as Omit<GameEvent, "seq">,
    ]);

  const ballare = () =>
    play(
      envelope,
      [
        {
          type: "effect_resolved",
          actor: me,
          payload: { ability_id: "dfr-at-020-n2", card_label: "엔드리스 발라레", effect_label: "콤보 타임 종료: 기술을 패로 되돌린다" },
        },
        { type: "phase_started", actor: "system", payload: { phase: "ready", turn: envelope.state.turn, restarted: true } },
      ] as unknown as Omit<GameEvent, "seq">[],
      (next) => {
        next.state.phase = "ready";
      },
    );

  /** 내 루멘 존에 카드를 얹거나 빼고, 은연 카운터 3개와 양쪽 패시브 카드를 채운다 */
  const toggle = (code: string, name: string) => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const zone = player.zones.lumen ?? [];
    player.zones.lumen = has(code)
      ? zone.filter((card) => String(card.code ?? "").toUpperCase() !== code)
      : [...zone, fakeCard(code, name)];
    for (const side of ["p1", "p2"] as const) {
      const target = next.state.players[side];
      if (target && !target.zones.passive?.length) target.zones.passive = [fakeCard(`ST6-PS1-${side}`, "매튜드", "패시브")];
    }
    player.passive_state = { ...(player.passive_state ?? {}), hidden_bond: { count: 3, value: 3 } } as typeof player.passive_state;
    usePlay.getState().setEnvelope(next);
  };

  /** 은연 카운터를 하나 쓴다(등불이 꺼지는 모습) */
  const spendBond = () => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const bond = player.passive_state?.hidden_bond as { count?: number } | undefined;
    const count = Math.max(0, Number(bond?.count ?? 3) - 1);
    player.passive_state = { ...(player.passive_state ?? {}), hidden_bond: { count, value: count } } as typeof player.passive_state;
    usePlay.getState().setEnvelope(next);
  };

  if (!open) {
    return (
      <button type="button" className="fx-preview-toggle" onClick={() => setOpen(true)}>
        연출
      </button>
    );
  }
  const battleHint = canBattle ? undefined : "양쪽 배틀 존에 카드가 있는 단계(예: 20-battle)에서 쓸 수 있습니다";
  return (
    <div className="fx-preview" aria-label="연출 미리보기">
      <div className="fx-preview-head">
        <b>연출 미리보기</b>
        <button type="button" onClick={() => setOpen(false)} aria-label="닫기">
          ×
        </button>
      </div>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => pierce("ST6-004", "guard")}>
        블랙 다트(방어 무시)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => pierce("AWL-AT-042", "guard")}>
        니들 스파이크(방어 무시)
      </button>
      {BALLARE_RIBBON_ENABLED && (
        <button type="button" onClick={ballare}>
          엔드리스 발라레(레디로)
        </button>
      )}
      <button type="button" className={has(CHARM) ? "is-on" : ""} onClick={() => toggle(CHARM, "매혹")}>
        매혹 {has(CHARM) ? "끄기" : "켜기"}
      </button>
      <button type="button" className={has(FEMME) ? "is-on" : ""} onClick={() => toggle(FEMME, "팜므파탈")}>
        팜므파탈 {has(FEMME) ? "끄기" : "켜기"}
      </button>
      <button type="button" onClick={spendBond}>
        은연 1개 쓰기
      </button>
      {!canBattle && <small>{battleHint}</small>}
    </div>
  );
}
