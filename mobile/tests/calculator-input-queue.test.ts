import test from "node:test";
import assert from "node:assert/strict";
import {
  InputQueue,
  compactPassiveActions,
  projectInputs,
  isQueuedInput,
} from "../src/calculator-input-queue";
import { shieldAmount } from "../src/calculator-shield";
import { newCalculator, reduceCalculator, passiveGet } from "../src/core";
import {
  visualAction,
  visualDefinition,
  harmonyState,
  taoInputLocked,
} from "../src/calculator-visual-model";
import type { Action, Character } from "../src/types";

class Clock {
  time = 0;
  serial = 0;
  tasks = new Map<number, { at: number; fn: () => void }>();
  now = () => this.time;
  later = (fn: () => void, delay: number) => {
    const id = ++this.serial;
    this.tasks.set(id, { at: this.time + delay, fn });
    return id;
  };
  cancel = (id: unknown) => {
    this.tasks.delete(id as number);
  };
  advance(ms: number) {
    const end = this.time + ms;
    for (;;) {
      const next = [...this.tasks]
        .filter(([, v]) => v.at <= end)
        .sort((a, b) => a[1].at - b[1].at)[0];
      if (!next) break;
      this.time = next[1].at;
      this.tasks.delete(next[0]);
      next[1].fn();
    }
    this.time = end;
  }
}
const settle = () => new Promise<void>((resolve) => setImmediate(resolve));
function harness(theme = "viola") {
  const c = {
    id: 1,
    initial_hp: 5000,
    initial_passive_state: {},
    hand_table: { 5000: 6 },
    localized: { ko: { name: theme, passive: visualDefinition(theme) } },
  } as unknown as Character;
  let saved = newCalculator(c, c, "ko"),
    pending: Action[] = [];
  const sent: Action[] = [];
  const clock = new Clock();
  let gate: Promise<void> | null = null;
  const queue = new InputQueue({
    base: () => saved,
    send: async (action, applied) => {
      sent.push(action);
      if (gate) await gate;
      saved = reduceCalculator(saved, action);
      applied();
    },
    changed: (actions) => {
      pending = actions;
    },
    clock,
  });
  const view = () => projectInputs(saved, pending)!;
  return {
    queue,
    clock,
    sent,
    view,
    saved: () => saved,
    /** 보내기를 붙잡아 둔다. 돌려준 함수를 부르면 저장된다. */
    block() {
      let release!: () => void;
      gate = new Promise<void>((resolve) => (release = resolve));
      return () => { gate = null; release(); };
    },
    tap(action: string, amount = 0, target: "p1" | "p2" = "p1") {
      queue.add(action.endsWith("_reset") ? { action, target } : { action, target, amount });
    },
    set(key: string, value: unknown, target: "p1" | "p2" = "p1") {
      const a = visualAction(theme, view().players[target], target, key, value);
      assert(a, key);
      queue.add(a);
    },
  };
}
test("counter preview is immediate; last input +900ms stores one final value and one record", async () => {
  const h = harness();
  h.set("silver_counter", 1);
  h.clock.advance(300);
  h.set("silver_counter", 2);
  h.clock.advance(300);
  h.set("silver_counter", 3);
  assert.equal(passiveGet(h.view().players.p1, "silver_counter"), 3);
  assert.equal(h.saved().events.length, 0);
  h.clock.advance(899);
  await settle();
  assert.equal(h.sent.length, 0);
  h.clock.advance(1);
  await settle();
  assert.equal(h.sent.length, 1);
  assert.equal(h.saved().events.length, 1);
  assert.equal(passiveGet(h.saved().players.p1, "silver_counter"), 3);
});
test("players have independent input deadlines", async () => {
  const h = harness();
  h.set("silver_counter", 1);
  h.clock.advance(200);
  h.set("silver_counter", 2, "p2");
  h.clock.advance(700);
  await settle();
  assert.equal(h.sent.length, 1);
  assert.equal(h.sent[0]!.target, "p1");
  h.clock.advance(200);
  await settle();
  assert.equal(h.sent.length, 2);
  assert.equal(h.sent[1]!.target, "p2");
});
test("Tao harmony, choice lock, retention and clearing follow the preview and commit atomically", async () => {
  const h = harness("tao");
  for (let n = 1; n <= 4; n++) h.set("yang_counter", n);
  for (let n = 1; n <= 4; n++) h.set("yin_counter", n);
  assert(harmonyState(h.view().players.p1));
  assert(taoInputLocked(h.view().players.p1));
  h.set("harmony_effect", "damage_100");
  assert(!taoInputLocked(h.view().players.p1));
  h.set("yin_counter", 3);
  assert(harmonyState(h.view().players.p1));
  h.set("yin_counter", 2);
  assert(!harmonyState(h.view().players.p1));
  h.clock.advance(900);
  await settle();
  assert.equal(h.sent.length, 1);
  assert.equal(passiveGet(h.saved().players.p1, "harmony_effect"), "");
  assert.equal(passiveGet(h.saved().players.p1, "harmony"), false);
  assert.equal(passiveGet(h.saved().players.p1, "yin_counter"), 2);
  const all = h.sent[0]!.actions!;
  assert.equal(new Set(all.map((a) => a.key)).size, all.length);
});
test("Wolf activation, token consumption and subsequent gain keep their meaning", async () => {
  const h = harness("wolf");
  for (let n = 1; n <= 5; n++) h.set("howling_counter", n);
  h.set("pressure", true);
  h.set("howling_counter", 1);
  assert.equal(passiveGet(h.view().players.p1, "howling_counter"), 1);
  assert.equal(passiveGet(h.view().players.p1, "pressure"), true);
  await h.queue.flush();
  assert.equal(h.sent.length, 1);
  assert.equal(passiveGet(h.saved().players.p1, "howling_counter"), 1);
});
test("toggles and role choices store the final selection once per key", async () => {
  const h = harness("rita");
  h.set("light_lumen", true);
  h.set("light_lumen", false);
  h.set("light_lumen", true);
  h.set("rita_role", "guardian");
  h.set("rita_role", "assassin");
  h.set("rita_role", "paladin");
  await h.queue.flush();
  assert.equal(h.sent[0]!.actions!.length, 2);
  assert.equal(passiveGet(h.saved().players.p1, "rita_role"), "paladin");
});
test("reset cancels unsent input and disconnect never replays it", async () => {
  const h = harness();
  h.set("silver_counter", 1);
  h.queue.clear();
  h.clock.advance(1000);
  await settle();
  assert.equal(h.sent.length, 0);
  h.set("silver_counter", 2);
  h.queue.setAvailable(false);
  h.queue.setAvailable(true);
  h.clock.advance(1000);
  await settle();
  assert.equal(h.sent.length, 0);
  assert.equal(passiveGet(h.view().players.p1, "silver_counter"), 0);
});
test("flush commits before a following action; dispose leaves no delayed work", async () => {
  const h = harness();
  h.set("silver_counter", 2);
  await h.queue.flush();
  assert.equal(passiveGet(h.saved().players.p1, "silver_counter"), 2);
  h.set("silver_counter", 3);
  h.queue.dispose();
  h.clock.advance(1000);
  await settle();
  assert.equal(h.sent.length, 1);
});
test("new input during a slow send keeps the newest preview and commits afterwards", async () => {
  const h = harness();
  const release = h.block();
  h.set("silver_counter", 1);
  h.clock.advance(900);
  h.set("silver_counter", 2);
  assert.equal(passiveGet(h.view().players.p1, "silver_counter"), 2);
  release();
  await settle();
  assert.equal(passiveGet(h.view().players.p1, "silver_counter"), 2);
  h.clock.advance(900);
  await settle();
  assert.equal(h.sent.length, 2);
  assert.equal(passiveGet(h.saved().players.p1, "silver_counter"), 2);
});
test("rejected send removes the preview without changing saved state", async () => {
  const errors: unknown[] = [];
  const h = harness();
  const q = new InputQueue({
    base: h.saved,
    send: async () => { throw Error("rejected"); },
    changed: () => {},
    failed: (e) => errors.push(e),
  });
  q.add({ action: "hp", target: "p1", amount: -500 });
  assert.equal(q.shown()!.players.p1.hp, 4500);
  assert.equal(await q.flush(), false);
  assert.equal(q.shown()!.players.p1.hp, 5000);
  assert.equal(errors.length, 1);
  q.dispose();
});
test("compaction never crosses HP, shield, relative increments or memo barriers", () => {
  const set = (value: number): Action => ({
    action: "passive",
    target: "p1",
    key: "counter",
    value,
  });
  const actions: Action[] = [
    set(1),
    set(2),
    { action: "hp", target: "p1", amount: -100 },
    set(3),
    { action: "shield", target: "p1", amount: 100 },
    set(4),
    { action: "passive", target: "p1", key: "counter", delta: 1 } as any,
    set(5),
  ];
  assert.deepEqual(compactPassiveActions(actions), actions.slice(1));
  assert(
    !isQueuedInput({
      action: "batch",
      actions: [set(1), { action: "timer" }],
    }),
  );
});

const brief = (actions: Action[]) => actions.flatMap((a) => a.actions || [a]).map((a) => [a.action, a.target, a.amount]);

test("taps show at once on this device, and 900ms after the last one a single sum is recorded", async () => {
  const h = harness();
  h.tap("hp", -500);
  assert.equal(h.view().players.p1.hp, 4500);
  h.clock.advance(500);
  h.tap("hp", -100);
  h.tap("fp", 1);
  h.tap("fp", 1);
  assert.equal(h.view().players.p1.hp, 4400);
  assert.equal(h.view().players.p1.fp, 2);
  assert.equal(h.saved().players.p1.hp, 5000);
  h.clock.advance(899);
  assert.equal(h.sent.length, 0);
  h.clock.advance(1);
  await settle();
  assert.deepEqual(brief(h.sent), [["hp", "p1", -600], ["fp", "p1", 2]]);
  assert.equal(h.sent.length, 1);
  assert.equal(h.saved().events.length, 2);
  assert.equal(h.view().players.p1.hp, 4400);
});
test("the saved result never shows twice, and taps during a slow send keep adding up", async () => {
  const h = harness();
  const release = h.block();
  h.tap("hp", -500);
  h.clock.advance(900);
  h.tap("hp", -100);
  h.tap("hp", -100);
  assert.equal(h.view().players.p1.hp, 4300);
  release();
  await settle();
  assert.equal(h.saved().players.p1.hp, 4500);
  assert.equal(h.view().players.p1.hp, 4300);
  h.clock.advance(900);
  await settle();
  assert.deepEqual(brief(h.sent), [["hp", "p1", -500], ["hp", "p1", -200]]);
  assert.equal(h.view().players.p1.hp, 4300);
});
test("opposite taps cancel out; healing stops at full HP", async () => {
  const h = harness();
  h.tap("hp", 300);
  h.tap("hp", -100);
  h.tap("hp", 500);
  h.tap("fp", 1);
  h.tap("fp", -1);
  h.clock.advance(2000);
  await settle();
  assert.equal(h.sent.length, 0);
  assert.equal(h.view().players.p1.hp, 5000);
});
test("damage and healing around a shield keep what was shown instead of being summed", async () => {
  const h = harness();
  h.tap("hp", -1000);
  h.tap("shield", 200);
  h.tap("hp", -100);
  h.tap("hp", 100);
  const shown = h.view().players.p1;
  assert.deepEqual([shown.hp, shieldAmount(shown)], [4100, 100]);
  await h.queue.flush();
  const saved = h.saved().players.p1;
  assert.deepEqual([saved.hp, shieldAmount(saved)], [4100, 100]);
  assert.deepEqual(brief(h.sent), [["hp", "p1", -1000], ["shield", "p1", 200], ["hp", "p1", -100], ["hp", "p1", 100]]);
});
test("resets replace the unsaved input they erase", async () => {
  const h = harness();
  h.tap("fp", 2);
  h.tap("fp_reset");
  h.tap("shield", 300);
  h.tap("hp", -500);
  h.tap("shield_reset");
  await h.queue.flush();
  assert.deepEqual(brief(h.sent), [["shield", "p1", 300], ["hp", "p1", -500]]);
  h.tap("fp", 3);
  await h.queue.flush();
  h.tap("fp", 2);
  h.tap("fp_reset");
  await h.queue.flush();
  assert.deepEqual(brief(h.sent).at(-1), ["fp_reset", "p1", undefined]);
  assert.equal(h.saved().players.p1.fp, 0);
});
test("FP sums stay within the 100 the server accepts at once", async () => {
  const h = harness();
  for (let i = 0; i < 12; i++) h.tap("fp", 9);
  await h.queue.flush();
  assert.deepEqual(brief(h.sent), [["fp", "p1", 99], ["fp", "p1", 9]]);
});
test("undo drops the last unsaved HP change locally and leaves saved ones to the server", async () => {
  const h = harness();
  h.tap("hp", -500);
  h.tap("hp", -300, "p2");
  h.tap("fp", 1, "p2");
  assert.equal(h.queue.undoHp(), true);
  assert.equal(h.view().players.p2.hp, 5000);
  assert.equal(h.view().players.p2.fp, 1);
  assert.equal(h.view().players.p1.hp, 4500);
  assert.equal(h.queue.undoHp(), false);
  await h.queue.flush();
  assert.deepEqual(brief(h.sent), [["hp", "p1", -500], ["fp", "p2", 1]]);
});
test("while sending is held, taps still show; stall ends a waiting flush", async () => {
  const h = harness();
  h.queue.setHeld(true);
  h.tap("hp", -100);
  const flushed = h.queue.flush();
  h.queue.stall();
  assert.equal(await flushed, false);
  assert.equal(h.view().players.p1.hp, 4900);
  assert.equal(h.sent.length, 0);
  h.queue.setHeld(false);
  h.clock.advance(900);
  await settle();
  assert.equal(h.sent.length, 1);
});
test("the opponent's change arriving meanwhile is kept under the unsaved input", () => {
  const h = harness();
  const base = h.saved();
  h.tap("hp", -100);
  const received = { ...base, players: { ...base.players, p1: { ...base.players.p1, hp: 4000 } } };
  assert.equal(projectInputs(received, h.queue.pending).players.p1.hp, 3900);
  assert.equal(received.players.p1.hp, 4000);
});
