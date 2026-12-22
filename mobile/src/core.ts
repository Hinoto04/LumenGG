import { deckIssues } from "./deck-rules";
import type {
  Action,
  Card,
  Catalog,
  Character,
  Condition,
  Deck,
  PassiveDefinition,
  Player,
  CalcState,
} from "./types";
import { passiveActive } from "./calculator-display";
import {
  applyHealthDelta,
  shieldAmount,
  setShield,
  supportsShield,
  MAX_SHIELD_DELTA,
} from "./calculator-shield";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}

export function normalizeSearch(value: string): string {
  // The exporter writes Python NFKC+casefold values. These replacements cover
  // casefold differences used by the current ko/en/ja catalog.
  return value
    .normalize("NFKC")
    .toLowerCase()
    .replace(/ß/g, "ss")
    .replace(/ς/g, "σ")
    .replace(/[^\p{L}\p{N}]/gu, "");
}
export function localized(
  value: { localized: any },
  language: string,
  key = "name",
): any {
  return value.localized?.[language]?.[key] || value.localized?.ko?.[key] || "";
}
export function deckError(deck: Deck, catalog: Catalog): string | null {
  if (!deck.name.trim()) return "덱 이름을 입력해주세요.";
  if (!catalog.characters.some((c) => c.id === deck.character_id))
    return "캐릭터를 선택해주세요.";
  if (deck.schema_version === 2)
    return (
      deckIssues(deck, catalog, "draft").find((i) => i.severity === "error")
        ?.message || null
    );
  let main = 0,
    hand = 0,
    ultimate = 0;
  const seen = new Set<number>();
  for (const entry of deck.cards) {
    const card = catalog.cards.find((c) => c.id === entry.card_id);
    if (!card) return "사용할 수 없는 카드가 있습니다.";
    if (seen.has(entry.card_id)) return "중복 카드 항목이 있습니다.";
    seen.add(entry.card_id);
    if (
      ![entry.count, entry.hand, entry.side].every(
        (n) => Number.isInteger(n) && n >= 0 && n <= 32767,
      )
    )
      return "수량이 올바르지 않습니다.";
    if (entry.hand + entry.side > entry.count)
      return "손패와 사이드 수량이 전체 수량보다 많습니다.";
    if (card.ultimate) ultimate += entry.count;
    else main += entry.count;
    hand += entry.hand;
  }
  if (ultimate > 1) return "얼티밋 카드는 1장까지만 넣을 수 있습니다.";
  if (hand > catalog.rules.max_hand) return "손패 매수는 최대 5장입니다.";
  if (main < catalog.rules.min_deck_size) return "덱 매수가 너무 적습니다.";
  if (main > (catalog.rules.max_deck_sizes[String(deck.character_id)] ?? 21))
    return "덱 매수가 너무 많습니다.";
  return null;
}
export function adjustEntry(
  deck: Deck,
  card: Card,
  field: "count" | "hand" | "side",
  delta: number,
  copyLimits: Record<string, number>,
): Deck {
  const entries = deck.cards.map((e) => ({ ...e }));
  let entry = entries.find((e) => e.card_id === card.id);
  if (!entry) {
    entry = {
      card_id: card.id,
      count: 0,
      hand: 0,
      side: 0,
      name: card.localized.ko.name || card.code || String(card.id),
    };
    entries.push(entry);
  }
  const forcedSide = !card.ultimate && card.type.includes("특수");
  if (field === "count") {
    const maximum = card.ultimate
      ? 1
      : Number(copyLimits[String(card.id)] || 1);
    entry.count = Math.max(0, Math.min(maximum, entry.count + delta));
    entry.hand = Math.min(entry.hand, entry.count);
    entry.side = Math.min(entry.side, entry.count - entry.hand);
  } else if (!card.ultimate && !forcedSide) {
    if (
      field === "hand" &&
      delta > 0 &&
      entries.reduce((sum, e) => sum + e.hand, 0) >= 5
    )
      return deck;
    entry[field] = Math.max(
      0,
      Math.min(
        entry.count - entry[field === "hand" ? "side" : "hand"],
        entry[field] + delta,
      ),
    );
  }
  if (card.ultimate) {
    entry.hand = 0;
    entry.side = 0;
  }
  if (forcedSide) {
    entry.hand = 0;
    entry.side = entry.count;
  }
  return { ...deck, cards: entries.filter((e) => e.count > 0) };
}
export function passiveGet(player: Player, key = "", fallback: any = 0): any {
  const entry = player.passive_state[key];
  return entry?.value ?? entry?.count ?? fallback;
}
export function conditionMet(
  condition: Condition | undefined,
  player: Player,
): boolean {
  if (!condition) return false;
  if (condition.all) return condition.all.every((c) => conditionMet(c, player));
  if (condition.any) return condition.any.some((c) => conditionMet(c, player));
  const v = passiveGet(player, condition.key);
  switch (condition.type) {
    case "all":
      return (condition.conditions || []).every((c) => conditionMet(c, player));
    case "any":
      return (condition.conditions || []).some((c) => conditionMet(c, player));
    case "hpAtMost":
      return player.hp <= Number(condition.value);
    case "counterAtLeast":
      return Number(v) >= Number(condition.value);
    case "counterAtMost":
      return Number(v) <= Number(condition.value);
    case "active":
    case "truthy":
    case "keyActive":
      return v === true || v === "true" || v === "on" || v === "ON";
    case "equals":
    case "valueEquals":
    case "keyEquals":
      return v === condition.value;
    case "allEquals":
      return (condition.keys || []).every(
        (k) => Number(passiveGet(player, k)) === Number(condition.value),
      );
    case "allAtLeast":
      return (condition.keys || []).every(
        (k) => Number(passiveGet(player, k)) >= Number(condition.value),
      );
    case "not":
      return !conditionMet(condition.conditions?.[0], player);
    default:
      return false;
  }
}
export function passiveActions(
  player: Player,
  definition: PassiveDefinition,
  target: "p1" | "p2",
  key: string,
  value: any,
  label: string,
): Action {
  const action = (k: string, v: any, l = k): Action => ({
    action: "passive",
    target,
    key: k,
    value: v,
    label: l,
    passive_action: "set",
  });
  const actions: Action[] = [action(key, value, label)];
  const next: Player = {
    ...player,
    passive_state: { ...player.passive_state, [key]: { value } },
  };
  for (const status of definition.latchedStatuses || []) {
    const stored = passiveActive(passiveGet(player, status.key, false));
    const active = conditionMet(status.activateWhen, next);
    const keep = conditionMet(status.keepWhile || status.activateWhen, next);
    if (active && !stored) actions.push(action(status.key, true, status.label));
    else if (stored && !keep)
      actions.push(action(status.key, false, status.label));
  }
  if (
    definition.adapter === "tao" &&
    ["yang_counter", "yin_counter"].includes(key)
  ) {
    const yang = Number(passiveGet(next, "yang_counter")),
      yin = Number(passiveGet(next, "yin_counter"));
    const harmony = passiveActive(passiveGet(player, "harmony", false));
    if (yang === 4 && yin === 4 && !harmony)
      actions.push(action("harmony", true, "조화"));
    else if (harmony && (yang < 3 || yin < 3))
      actions.push(
        action("harmony_effect", "", "조화 효과"),
        action("harmony", false, "조화"),
      );
  }
  return actions.length === 1 ? actions[0]! : { action: "batch", actions };
}
export function newCalculator(
  p1: Character,
  p2: Character,
  language: string,
): CalcState {
  const player = (c: Character): Player => ({
    name: localized(c, language),
    hp: c.initial_hp,
    initial_hp: c.initial_hp,
    fp: 0,
    passive_state: clone(c.initial_passive_state),
    character: {
      id: c.id,
      trait_card_id: (c as any).selected_trait_id,
      trait_config: (c as any).selected_trait_config,
      name: localized(c, language),
      img: c.img,
      color: c.color,
      calculator_ui: c.calculator_ui,
      hand_table: c.hand_table,
      initial_passive_state: c.initial_passive_state,
      passive: localized(c, language, "passive"),
    },
  });
  return {
    version: 1,
    players: { p1: player(p1), p2: player(p2) },
    timer: { is_running: false, duration_seconds: 10 },
    events: [],
    sudden_death: false,
    sudden_death_turns_remaining: 0,
    can_control: true,
  };
}
export function reduceCalculator(
  state: CalcState,
  action: Action,
  now = Date.now(),
): CalcState {
  if (action.action === "batch")
    return (action.actions || []).reduce(
      (s, a) => reduceCalculator(s, a, now),
      state,
    );
  const next = clone(state),
    player = action.target ? next.players[action.target] : undefined;
  const amount = action.amount || 0;
  let event: any = {
    id: `${now}-${state.version}`,
    type: action.action,
    target: action.target,
    amount,
    created_at: new Date(now).toISOString(),
    player_name: player?.name,
  };
  switch (action.action) {
    case "hp":
      if (player) {
        event.hp_before = player.hp;
        const shield = applyHealthDelta(player, amount);
        if (shield.shield_absorbed) event.payload = shield;
        event.hp_after = player.hp;
        if (amount > 0) {
          // 이미 최대 체력이면 기록을 남기지 않고, 일부만 회복했으면 실제로 오른 만큼 적는다.
          event.amount = player.hp - event.hp_before;
          if (!event.amount) return state;
        }
      }
      break;
    case "shield":
    case "shield_reset":
      if (
        !player ||
        !supportsShield(player) ||
        (action.action === "shield" &&
          (!Number.isSafeInteger(amount) ||
            !amount ||
            Math.abs(amount) > MAX_SHIELD_DELTA))
      )
        return state;
      {
        const before = shieldAmount(player);
        setShield(
          player,
          action.action === "shield_reset" ? 0 : before + amount,
        );
        event.type = "passive";
        event.amount = shieldAmount(player) - before;
        event.payload = {
          key: "finf_shield",
          label: "보호막",
          value: shieldAmount(player),
          before_state: { value: before },
          after_state: { value: shieldAmount(player) },
          reset: action.action === "shield_reset",
        };
      }
      break;
    case "fp":
      if (player) {
        event.fp_before = player.fp;
        player.fp += amount;
        event.fp_after = player.fp;
      }
      break;
    case "fp_reset":
      if (player) {
        event.fp_before = player.fp;
        player.fp = 0;
        event.fp_after = 0;
      }
      break;
    case "passive":
      if (player?.character?.trait_card_id) {
        const definition = player.character.passive || {};
        const controls = [
          ...(definition.controls || []),
          ...(definition.badges || []),
          ...(definition.latchedStatuses || []),
        ];
        const keys = new Set([
          "memo",
          String(player.character.trait_card_id),
          ...Object.keys(player.character.initial_passive_state || {}),
          ...controls.flatMap((c: any) => [c.key, ...(c.resetKeys || [])]),
        ]);
        if (!keys.has(action.key || "memo")) return state;
      }
      if (player && action.key) {
        const control = (player.character?.passive?.controls || []).find(
          (c: any) => c.key === action.key,
        );
        const before = player.passive_state[action.key] || {
          value: control?.default ?? control?.initial ?? 0,
        };
        const label =
          action.label || control?.label || before.label || action.key;
        player.passive_state[action.key] = {
          value: action.value,
          label,
        };
        event.payload = {
          key: action.key,
          label,
          before_state: clone(before),
          after_state: clone(player.passive_state[action.key]),
          value: action.value,
        };
      }
      break;
    case "timer":
      next.timer =
        next.timer.ends_at && Date.parse(next.timer.ends_at) > now
          ? { is_running: false, duration_seconds: 10, ends_at: null }
          : {
              is_running: true,
              duration_seconds: 10,
              ends_at: new Date(now + 10000).toISOString(),
            };
      break;
    case "undo": {
      const prior = [...next.events]
        .reverse()
        .find((e) => e.type === "hp" && !e.undone);
      if (prior && (prior.target === "p1" || prior.target === "p2")) {
        event.target = prior.target;
        event.player_name = next.players[prior.target as "p1" | "p2"].name;
        event.hp_before = next.players[prior.target as "p1" | "p2"].hp;
        next.players[prior.target as "p1" | "p2"].hp = prior.hp_before;
        const restored = Number(prior.payload?.shield_absorbed || 0);
        const restoredPlayer = next.players[prior.target as "p1" | "p2"];
        if (restored && supportsShield(restoredPlayer))
          setShield(restoredPlayer, shieldAmount(restoredPlayer) + restored);
        event.payload = { shield_restored: restored };
        event.hp_after = prior.hp_before;
        prior.undone = true;
      }
      break;
    }
    case "reset_session":
      for (const p of Object.values(next.players)) {
        p.hp = p.initial_hp;
        p.fp = 0;
        p.passive_state = clone(p.character.initial_passive_state || {});
      }
      next.events = [];
      next.timer = { is_running: false, duration_seconds: 10 };
      next.sudden_death = false;
      next.sudden_death_turns_remaining = 0;
      break;
    case "sudden_death":
      next.sudden_death = !!action.enabled;
      next.sudden_death_turns_remaining = action.enabled ? 3 : 0;
      if (action.enabled) {
        for (const p of Object.values(next.players)) {
          p.hp = 1000;
          p.fp = 0;
          p.passive_state = clone(p.character.initial_passive_state || {});
        }
        next.timer = { is_running: false, duration_seconds: 10 };
      }
      break;
    case "sudden_turn":
      next.sudden_death_turns_remaining = Math.max(
        0,
        next.sudden_death_turns_remaining - 1,
      );
      break;
    default:
      return state;
  }
  next.version++;
  if (action.action !== "timer") next.events.push(event);
  return next;
}
export function shouldOverlayPending(
  item: { entity: string; entity_id: string | number },
  pending: { entity: string; entity_id: string | number }[],
): boolean {
  return pending.some(
    (p) => p.entity === item.entity && p.entity_id === item.entity_id,
  );
}
