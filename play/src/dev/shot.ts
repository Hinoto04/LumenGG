import { useFx } from "../anim/fx";
import { pushEnvelope, pushEvents, resetPlayback } from "../anim/playback";
import { ensureFxPacks, packCardFx } from "../fx/loader";
import type { MoveTag } from "../fx/types";
import type { CardMeta, GameEvent, PlayEnvelope, Side, VisibleCard, ZoneName } from "../protocol";
import { perspective } from "../store";

/**
 * 픽스처 판의 배틀 카드와 캐릭터를 바꿔 놓고, 실제 재생기에 진짜와 같은 이벤트를 넣어 카드 한 장의 연출 한 순간을 보인다.
 * 연출 고르기(CardFxPanel)와 스크린샷(capture.ts)이 함께 쓴다.
 */

export interface Shot {
  card: CardMeta & { card_id: number };
  character: { id: number; name: string };
  /** fx:<효과 키>: 그 번호의 효과 발동(fx:n2) / healed·fpGained·backlash·right·wrong: 효과 결과 / hit·counter·guard·dodge·clash: 판정 / combo: 콤보 데미지 / ability: 효과 발동 / place: 루멘 존에 놓임 / extra: 효과 데미지 */
  moment: string;
  side?: "me" | "opp";
  states?: string[];
  /** fx: 이 효과가 카드를 옮기는 도착 영역들. 발동에 이어 실제로 옮긴다(연출 묶음에 적힌 길이 있으면 그 길로) */
  moves?: string[];
  /** fx: 이 효과가 없애는 카운터·토큰. 판에 놓아 두고 발동에 이어 없앤다. amount가 없으면 모두 */
  spends?: Spend[];
  /** fx: 이 효과가 주는 데미지. 발동에 이어 실제로 들어간다 */
  hits?: Hit[];
  rival?: CardMeta & { card_id: number };
  /** 재생 배속. 안 주면 화면에서 고른 배속 */
  speed?: number;
}

export interface Hit {
  to: "rival" | "self";
  amount: number;
  repeat: number;
}

export interface Spend {
  key: string;
  amount?: number | null;
}

/** 없애기 전에 놓아 두는 개수와 이름. 여기 없는 것(garage)은 개수로 세지 않는 토큰이다 */
const COUNTERS: Record<string, { label: string; count: number; token?: boolean }> = {
  ember: { label: "불씨", count: 7 },
  howling: { label: "하울링", count: 5 },
  hidden_bond: { label: "은연", count: 3 },
  yin: { label: "음", count: 4 },
  yang: { label: "양", count: 4 },
  foresight: { label: "예지", count: 3 },
  spider: { label: "거미", count: 6, token: true },
  dagger: { label: "단검", count: 6, token: true },
};

/** 카운터·토큰을 판에 놓고, 그것을 없애는 이벤트를 돌려준다 */
function placeSpends(player: PlayEnvelope["state"]["players"][Side], by: Side, spends: Spend[] = []): Record<string, unknown>[] {
  const passive = (player!.passive_state ??= {}) as Record<string, unknown>;
  const events: Record<string, unknown>[] = [];
  for (const { key, amount } of spends) {
    const known = COUNTERS[key];
    const before = known ? Math.max(known.count, amount ?? 0) : 1;
    const gone = Math.min(before, amount ?? before);
    if (known && !known.token) {
      passive[key] = { label: known.label, count: before, ...(key === "yin" || key === "yang" ? { value: true } : {}) };
      events.push({ type: "counter_changed", actor: by, payload: { counter: key, before, count: before - gone, amount: -gone } });
      continue;
    }
    if (known) passive[`${key}_token`] = { label: known.label, count: before, derived: true };
    const lumen = (player!.zones.lumen ??= []);
    for (let index = 0; index < before; index++) {
      const id = `shot-token-${key}-${index}`;
      lumen.push({ hidden: false, kind: "token", instance_id: id, owner: by, zone: "lumen", face_up: true, card_id: null, code: null, name: known?.label ?? "토큰", ...(known ? { state_counter_token: `${key}_token` } : {}) } as never);
      if (index < gone) events.push({ type: "token_deleted", actor: by, payload: { card_instance_id: id, zone: "lumen" } });
    }
  }
  if (passive.yin && passive.yang && spends.length) passive.harmony = { value: true };
  return events;
}

/** 방어를 무시하고 들어가는 카드(블랙 다트, 니들 스파이크): 히트는 상대의 방어를 뚫은 것으로 보인다 */
const PIERCING = new Set(["ST6-004", "AWL-AT-042"]);

const RIVAL_RESULT: Record<string, string> = { hit: "failed_defense", counter: "countered", guard: "guarded", dodge: "opponent_dodge", clash: "clash", guarded: "guard", opponent_dodge: "dodge" };

/** 도착 영역만 알 때 흔히 떠나는 곳 */
const USUAL_FROM: Record<string, string> = { hand: "list", lumen: "side", list: "self", side: "lumen", break: "self", battle: "list" };

/** 이 효과로 카드가 옮겨지는 길들. 연출 묶음에 적힌 길이 먼저고, 거기 없는 도착 영역은 흔한 길로 채운다 */
export function effectRoutes(code: string, key: string, moves: string[] = []): MoveTag[] {
  const routes = new Map<string, MoveTag>();
  for (const { move } of packCardFx(code)?.effects?.[key] ?? []) if (move) routes.set(`${move.from}>${move.to}`, move);
  const covered = [...routes.values()].map((route) => String(route.to).replace(/^rival/, "").toLowerCase());
  for (const to of moves) if (!covered.includes(to)) routes.set(`${USUAL_FROM[to]}>${to}`, { from: USUAL_FROM[to] as MoveTag["from"], to: to as MoveTag["to"] });
  return [...routes.values()];
}

/** base: 카드를 놓기 전 픽스처 판. 연출이 끝나면 shot의 카드가 놓인 판이 남는다(fx_shot 표시) */
export function playShot(base: PlayEnvelope, shot: Shot) {
  const envelope = structuredClone(base);
  Object.assign(envelope, { fx_shot: true });
  const mine: Side = perspective(envelope).me;
  const by: Side = shot.side === "opp" ? (mine === "p1" ? "p2" : "p1") : mine;
  const foe: Side = by === "p1" ? "p2" : "p1";
  const place = (side: Side, card: CardMeta & { card_id: number }) => {
    const player = envelope.state.players[side]!;
    // 배틀 존이 빈 단계에서는 손패·리스트 카드의 틀을 빌린다
    const old = player.zones.battle?.[0] ?? player.zones.hand?.[0] ?? player.zones.list?.[0] ?? {};
    const { stat_changes: _drop, ...rest } = old as unknown as Record<string, unknown>;
    player.zones.battle = [{ ...rest, ...card, instance_id: `shot-${side}-${card.card_id}`, hidden: false, face_up: true, zone: "battle", owner: side } as never];
    return `shot-${side}-${card.card_id}`;
  };
  const id = place(by, shot.card);
  const other = shot.rival ? place(foe, shot.rival) : String(envelope.state.players[foe]!.zones.battle?.[0]?.instance_id ?? "");
  const player = envelope.state.players[by]!;
  player.character = { ...player.character, id: shot.character.id, name: shot.character.name } as typeof player.character;
  player.hp = 5000;
  envelope.state.players[foe]!.hp = 5000;
  const states: Record<string, unknown> = {};
  for (const key of shot.states ?? []) states[key] = { value: true };
  player.passive_state = { ...player.passive_state, ...states } as typeof player.passive_state;
  const code = String(shot.card.code ?? "");
  const removals = placeSpends(player, by, shot.moment.startsWith("fx:") ? shot.spends : []);
  if (shot.moment === "place") {
    const card = player.zones.battle!.pop()!;
    player.zones.side = [{ ...card, zone: "side" } as never];
  }
  if (shot.moment.startsWith("persist:")) {
    // 루멘/얼티밋 존에 놓여 지속적으로 효과를 내는 모습을 그대로 판에 배치한다.
    const spec = shot.moment.slice(8);
    const card = player.zones.battle!.pop()!;
    const upper = code.toUpperCase();
    if (upper === "DFR-AT-027") {
      const count = Math.max(1, Number(spec) || 3);
      player.zones.ultimate = [{ ...card, zone: "ultimate" } as never];
      const baseAttached = card as unknown as Record<string, unknown>;
      const attached = Array.from({ length: count }, (_, i) => ({
        ...baseAttached,
        instance_id: `shot-star-set-${i}`,
        zone: "lumen",
        hidden: true,
        face_up: false,
        attached_to: id,
      }));
      // Board.tsx는 !card.hidden && attached_to === host.instance_id를 세므로 앞면으로 둔다
      player.zones.lumen = [
        ...(player.zones.lumen ?? []).filter((c) => !String(c.instance_id ?? "").startsWith("shot-star-set-")),
        ...attached.map((c) => ({ ...c, hidden: false, face_up: true })),
      ] as never;
    } else if (upper === "CB01-AT-020") {
      player.zones.lumen = [...(player.zones.lumen ?? []).filter((c) => String(c.code ?? "").toUpperCase() !== upper), { ...card, zone: "lumen" } as never];
      player.passive_state = { ...(player.passive_state ?? {}), hidden_bond: { count: 3, value: 3 } } as typeof player.passive_state;
      for (const side of ["p1", "p2"] as const) {
        const target = envelope.state.players[side];
        if (target && !target.zones.passive?.length) {
          target.zones.passive = [{ ...card, instance_id: `shot-passive-${side}`, code: `PS-${side}`, name: "패시브", type: "패시브", zone: "passive" } as never];
        }
      }
    } else if (upper === "AWL-SP-003") {
      player.zones.lumen = [...(player.zones.lumen ?? []).filter((c) => String(c.code ?? "").toUpperCase() !== upper), { ...card, zone: "lumen" } as never];
      for (const side of ["p1", "p2"] as const) {
        const target = envelope.state.players[side];
        if (target && !target.zones.passive?.length) {
          target.zones.passive = [{ ...card, instance_id: `shot-passive-${side}`, code: `PS-${side}`, name: "패시브", type: "패시브", zone: "passive" } as never];
        }
      }
    } else if (upper === "CB03-AT-002") {
      const rival = envelope.state.players[foe]!;
      rival.zones.lumen = [...(rival.zones.lumen ?? []).filter((c) => String(c.code ?? "").toUpperCase() !== upper), { ...card, zone: "lumen", owner: foe } as never];
    } else {
      player.zones.lumen = [...(player.zones.lumen ?? []).filter((c) => c.instance_id !== id), { ...card, zone: "lumen" } as never];
    }
    resetPlayback(envelope);
    ensureFxPacks(envelope);
    return;
  }
  resetPlayback(envelope);
  if (shot.moment === "none") return;
  ensureFxPacks(envelope);
  if (shot.speed) useFx.setState({ speed: shot.speed as never });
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
  else if (shot.moment === "fpGained") events.push({ type: "fp_changed", actor: by, payload: { before: 5, after: 8, amount: 3, ...own } });
  else if (shot.moment === "backlash") events.push({ type: "hp_changed", actor: by, payload: { before: 5000, after: 4800, amount: -200, ...own } });
  else if (shot.moment === "right" || shot.moment === "wrong") {
    const rivalCard = envelope.state.players[foe]!.zones.battle![0]!;
    events.push({ type: "card_guess_resolved", actor: by, payload: { guess: "odd", correct: shot.moment === "right", card: rivalCard, source_card_instance_id: id } });
  } else if (shot.moment === "ability" || shot.moment.startsWith("fx:")) {
    events.push({ type: "effect_resolved", actor: by, payload: { ability_id: `${code.toLowerCase()}-${shot.moment.slice(3) && shot.moment.startsWith("fx:") ? shot.moment.slice(3) : "n1"}`, card_instance_id: id, card_id: shot.card.card_id, card_code: code, card_label: shot.card.name, effect_label: "" } });
    if (shot.moment.startsWith("fx:")) {
      const zoneOf = (anchor: string): [Side, ZoneName] => (anchor.startsWith("rival") ? [foe, anchor.slice(5).toLowerCase() as ZoneName] : [by, anchor as ZoneName]);
      events.push(...removals);
      effectRoutes(code, shot.moment.slice(3), shot.moves).forEach((route, index) => {
        const own = route.from === "self";
        const [toSide, toZone] = zoneOf(route.to ?? "list");
        const [fromSide, fromZone] = own ? ([by, "battle"] as [Side, ZoneName]) : zoneOf(route.from ?? "side");
        // 떠나는 영역에 카드가 없으면 하나 놓는다(이 카드의 사본). 앞에서 이미 옮긴 카드는 쓰지 않는다
        const cards = (next.state.players[fromSide]!.zones[fromZone] ??= []);
        let at = cards.findIndex((card) => (own ? !card.hidden && card.instance_id === id : !card.hidden && card.instance_id !== id));
        if (at < 0 && own) return;
        if (at < 0) {
          const extra = { ...envelope.state.players[by]!.zones.battle![0]!, instance_id: `shot-move-${index}`, zone: fromZone, owner: fromSide } as never;
          envelope.state.players[fromSide]!.zones[fromZone] = [...(envelope.state.players[fromSide]!.zones[fromZone] ?? []), extra];
          at = cards.push(extra) - 1;
        }
        const card = cards.splice(at, 1)[0] as VisibleCard;
        (next.state.players[toSide]!.zones[toZone] ??= []).push({ ...card, zone: toZone, owner: toSide } as never);
        events.push({ type: "card_moved", actor: by, payload: { card_instance_id: card.instance_id, card_id: card.card_id, card_code: card.code, card_label: card.name, from_player: fromSide, to_player: toSide, from_zone: fromZone, to_zone: toZone, reason: toZone === "break" ? "break" : "effect" } });
      });
      // 데미지는 카드를 옮기고 카운터를 없앤 뒤에 넣는다(비용을 먼저 치르는 효과가 많다)
      const hp: Record<string, number> = { [by]: 5000, [foe]: 5000 };
      for (const { to, amount, repeat } of shot.hits ?? []) {
        const victim = to === "self" ? by : foe;
        for (let i = 0; i < repeat; i++) {
          events.push({ type: "hp_changed", actor: victim, payload: { before: hp[victim], after: hp[victim] - amount, amount: -amount, ...own } });
          hp[victim] -= amount;
        }
      }
      // 놓은 카드까지 그려진 판에서 시작한다
      resetPlayback(envelope);
    }
  } else if (shot.moment === "place") {
    events.push({ type: "card_moved", actor: by, payload: { from_player: by, to_player: by, from_zone: "side", to_zone: "lumen", card_instance_id: id, card_id: shot.card.card_id, card_code: code, card_label: shot.card.name, card_type: shot.card.type } });
  } else if (shot.moment === "combo") events.push(damageBy("combo"));
  else if (shot.moment === "extra") events.push(damageBy("effect"));
  else {
    events.push({
      type: "battle_judged",
      actor: "system",
      payload: { cards: { [by]: { card_code: code, card_instance_id: id }, [foe]: { card_code: "", card_instance_id: other } }, result: { [by]: shot.moment, [foe]: RIVAL_RESULT[shot.moment] ?? "failed_defense" }, ...(shot.moment === "hit" && PIERCING.has(code) ? { negated_judgment: { [foe]: "guard" } } : {}) },
    });
    if (shot.moment === "hit" || shot.moment === "counter") events.push(damageBy("battle"));
  }
  for (const { type, payload } of removals as { type: string; payload: Record<string, unknown> }[]) {
    const after = next.state.players[by]!;
    if (type === "counter_changed") (after.passive_state as Record<string, { count: number }>)[String(payload.counter)].count = Number(payload.count);
    else {
      const token = after.zones.lumen!.find((card) => !card.hidden && card.instance_id === payload.card_instance_id) as VisibleCard & { state_counter_token?: string };
      after.zones.lumen = after.zones.lumen!.filter((card) => card !== token);
      if (token.state_counter_token) (after.passive_state as Record<string, { count: number }>)[token.state_counter_token].count -= 1;
    }
  }
  // 연출이 끝난 판에도 바뀐 체력이 남는다
  for (const event of events) {
    if (event.type === "hp_changed") next.state.players[event.actor as Side]!.hp = Number((event.payload as { after: number }).after);
  }
  let seq = next.event_count;
  next.event_count += events.length;
  next.version = (next.version ?? 0) + 1;
  pushEvents(events.map((event) => ({ ...event, seq: ++seq }) as unknown as GameEvent));
  pushEnvelope(next);
}
