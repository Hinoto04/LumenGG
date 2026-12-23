import { pushEnvelope, pushEvents, resetPlayback } from "../anim/playback";
import { useFx } from "../anim/fx";
import { useCatalog } from "../catalog";
import { ensureFxPacks, loadAllFxPacks } from "../fx/loader";
import type { CardMeta, GameEvent, PlayEnvelope, Side } from "../protocol";
import { usePlay } from "../store";

/**
 * 연출 스크린샷용(개발 서버, 주소에 ?fixtures&capture). scripts/capture_play_fx.mjs가 window.__fxCapture를 부른다.
 * 픽스처 판의 배틀 카드와 캐릭터를 바꿔 놓고, 실제 재생기에 진짜와 같은 이벤트를 넣는다.
 */

interface Shot {
  card: CardMeta & { card_id: number };
  character: { id: number; name: string };
  /** fx:<효과 키>: 그 번호의 효과 발동(fx:n2) / healed·backlash·right·wrong: 효과 결과 / hit·counter·guard·dodge·clash: 판정 / combo: 콤보 데미지 / ability: 효과 발동 / place: 루멘 존에 놓임 / extra: 효과 데미지 */
  moment: string;
  side?: "me" | "opp";
  states?: string[];
  rival?: CardMeta & { card_id: number };
  speed: number;
}

const RIVAL_RESULT: Record<string, string> = { hit: "failed_defense", counter: "failed_attack", guard: "guarded", dodge: "opponent_dodge", clash: "clash", guarded: "guard", opponent_dodge: "dodge" };

let base: PlayEnvelope | null = null;

async function ready(cards: Record<string, CardMeta>) {
  useCatalog.getState().merge(cards);
  await loadAllFxPacks();
  base = structuredClone(usePlay.getState().envelope);
  return !!base;
}

function play(shot: Shot) {
  if (!base) throw new Error("ready를 먼저 부르세요");
  const envelope = structuredClone(base);
  const mine: Side = "p1";
  const by: Side = shot.side === "opp" ? "p2" : mine;
  const foe: Side = by === "p1" ? "p2" : "p1";
  const place = (side: Side, card: CardMeta & { card_id: number }) => {
    const player = envelope.state.players[side]!;
    const old = player.zones.battle![0]!;
    const { stat_changes: _drop, ...rest } = old as unknown as Record<string, unknown>;
    player.zones.battle = [{ ...rest, ...card, instance_id: `shot-${side}-${card.card_id}`, hidden: false, face_up: true, zone: "battle", owner: side } as never];
    return `shot-${side}-${card.card_id}`;
  };
  const id = place(by, shot.card);
  const other = shot.rival ? place(foe, shot.rival) : String(envelope.state.players[foe]!.zones.battle![0]!.instance_id);
  const player = envelope.state.players[by]!;
  player.character = { ...player.character, id: shot.character.id, name: shot.character.name } as typeof player.character;
  player.hp = 5000;
  envelope.state.players[foe]!.hp = 5000;
  const states: Record<string, unknown> = {};
  for (const key of shot.states ?? []) states[key] = { value: true };
  player.passive_state = { ...player.passive_state, ...states } as typeof player.passive_state;
  const code = String(shot.card.code ?? "");
  if (shot.moment === "place") {
    const card = player.zones.battle!.pop()!;
    player.zones.side = [{ ...card, zone: "side" } as never];
  }
  resetPlayback(envelope);
  if (shot.moment === "none") return;
  ensureFxPacks(envelope);
  useFx.setState({ speed: shot.speed as never });
  const next = structuredClone(envelope);
  const events: Record<string, unknown>[] = [];
  const damage = Math.max(100, Number(shot.card.damage ?? 0) || 100);
  const damageBy = (source: string) => ({
    type: "hp_changed",
    actor: foe,
    payload: { before: 5000, after: 5000 - damage, amount: -damage, source, source_card_instance_id: id },
  });
  const own = { source: "effect", source_card_instance_id: id };
  if (shot.moment === "healed") events.push({ type: "hp_changed", actor: by, payload: { before: 5000, after: 5400, amount: 400, ...own } });
  else if (shot.moment === "backlash") events.push({ type: "hp_changed", actor: by, payload: { before: 5000, after: 4800, amount: -200, ...own } });
  else if (shot.moment === "right" || shot.moment === "wrong") {
    const rivalCard = envelope.state.players[foe]!.zones.battle![0]!;
    events.push({ type: "card_guess_resolved", actor: by, payload: { guess: "odd", correct: shot.moment === "right", card: rivalCard, source_card_instance_id: id } });
  } else if (shot.moment === "ability" || shot.moment.startsWith("fx:")) {
    events.push({ type: "effect_resolved", actor: by, payload: { ability_id: `${code.toLowerCase()}-${shot.moment.slice(3) && shot.moment.startsWith("fx:") ? shot.moment.slice(3) : "n1"}`, card_instance_id: id, card_id: shot.card.card_id, card_code: code, card_label: shot.card.name, effect_label: "" } });
  } else if (shot.moment === "place") {
    events.push({ type: "card_moved", actor: by, payload: { from_player: by, to_player: by, from_zone: "side", to_zone: "lumen", card_instance_id: id, card_id: shot.card.card_id, card_code: code, card_label: shot.card.name, card_type: shot.card.type } });
  } else if (shot.moment === "combo") events.push(damageBy("combo"));
  else if (shot.moment === "extra") events.push(damageBy("effect"));
  else {
    events.push({
      type: "battle_judged",
      actor: "system",
      payload: { cards: { [by]: { card_code: code, card_instance_id: id }, [foe]: { card_code: "", card_instance_id: other } }, result: { [by]: shot.moment, [foe]: RIVAL_RESULT[shot.moment] ?? "failed_defense" } },
    });
    if (shot.moment === "hit" || shot.moment === "counter") events.push(damageBy("battle"));
  }
  let seq = next.event_count;
  next.event_count += events.length;
  next.version = (next.version ?? 0) + 1;
  pushEvents(events.map((event) => ({ ...event, seq: ++seq }) as unknown as GameEvent));
  pushEnvelope(next);
}

Object.assign(window, { __fxCapture: { ready, play } });
