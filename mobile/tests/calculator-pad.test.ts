import test from "node:test";
import assert from "node:assert/strict";
import {
  boardMode, emptySlots, flipSlots, HP_KEYS, hpSetInputs, keypadKeys, keypadOpeners, keypadRects, moveItem, padButtons, padInput, padItem,
  padLabel, padLayout, padLayouts, PAD_PRESETS, placeItem, rectAt, stepLabel, typeHp, type PadSlots,
} from "../src/calculator-pad";
import { applyHealthDelta, setShield, shieldAmount } from "../src/calculator-shield";

const hit = padItem("damage", 100);
const heal = padItem("heal", 100);
const shrink = padItem("shrink");
const size = { width: 396, height: 204, gap: 4 };
const grid = (...items: (typeof hit | null)[]): PadSlots => [...items, ...emptySlots()].slice(0, 8);

test("adjacent equal buttons merge horizontally; different values stay apart", () => {
  const merged = padButtons(grid(hit, hit, heal, padItem("heal", 200)), size);
  assert.equal(merged.length, 3);
  assert.equal(merged[0]!.pieces.length, 1);
  assert.deepEqual([merged[0]!.pieces[0]!.x, merged[0]!.pieces[0]!.w], [0, 196]);
  assert.deepEqual([merged[1]!.pieces[0]!.x, merged[1]!.pieces[0]!.w], [200, 96]);
  assert.equal(padButtons(grid(hit, null, hit), size).length, 2);
});
test("an L shape becomes one button with a seam and square joined corners", () => {
  const [button, ...rest] = padButtons(grid(hit, hit, null, null, hit), size);
  assert.equal(rest.length, 0);
  assert.equal(button!.pieces.length, 2);
  assert.deepEqual(button!.seams, [{ x: 0, y: 100, w: 96, h: 4 }]);
  // 위 조각: 왼쪽 아래만 이어지고, 아래 조각: 위쪽 두 모서리가 이어진다.
  assert.deepEqual(button!.pieces[0]!.corners, [true, true, true, false]);
  assert.deepEqual(button!.pieces[1]!.corners, [false, false, true, true]);
  // 글자는 가로로 긴 위 조각이나 세로로 이어진 칸처럼 가장 크게 들어가는 곳에 둔다.
  assert.ok(button!.box.w >= 96 && button!.fontSize >= 30);
});
test("U shapes and full blocks merge; diagonal neighbours do not", () => {
  assert.equal(padButtons(grid(hit, heal, hit, null, hit, hit, hit), size).length, 2);
  const block = padButtons(grid(hit, hit, hit, hit, hit, hit, hit, hit), size);
  assert.equal(block.length, 1);
  assert.deepEqual(block[0]!.box, { x: 0, y: 0, w: 396, h: 204 });
  assert.equal(padButtons(grid(hit, null, null, null, null, hit), size).length, 2);
});
test("shrink removes a column from its row and merges across uneven rows", () => {
  const thirds = padButtons(grid(shrink, hit, heal, hit, heal, null, null, null), size);
  assert.deepEqual(thirds.slice(0, 3).map((b) => Math.round(b.pieces[0]!.w)), [129, 129, 129]);
  // 3등분 첫 칸과 4등분 첫 두 칸은 일부만 겹쳐도 이어진다.
  const uneven = padButtons(grid(hit, heal, heal, shrink, null, hit), size);
  assert.equal(uneven.filter((b) => b.item.kind === "damage").length, 1);
  // 한 행을 모두 줄이면 남은 행이 높이를 다 쓴다.
  const single = padButtons([hit, heal, hit, heal, shrink, shrink, shrink, shrink], size);
  assert.equal(single[0]!.pieces[0]!.h, 204);
});
test("P2 mirrors positions, not contents", () => {
  const mirrored = padButtons(grid(hit, null, null, heal), { ...size, mirrored: true });
  assert.equal(mirrored.find((b) => b.item.kind === "damage")!.pieces[0]!.x, 300);
  assert.deepEqual(flipSlots(grid(hit, null, null, heal)).slice(0, 4), [heal, null, null, hit]);
});
test("editing swaps slots and saved layouts are validated", () => {
  const slots = placeItem(grid(hit, heal), 5, padItem("shield_reset"));
  assert.deepEqual(moveItem(slots, 0, 1).slice(0, 2), [heal, hit]);
  assert.equal(moveItem(slots, 3, 1), slots);
  assert.equal(padLayout({ slots: [shrink, null] }), null);
  assert.deepEqual(padLayout({ slots: [{ kind: "damage", value: "250" }, { kind: "evil", value: 1 }, { kind: "heal", value: -5 }] })!.slots.slice(0, 3), [
    { kind: "damage", value: 250 }, null, { kind: "heal", value: 100 },
  ]);
  assert.deepEqual(Object.keys(padLayouts({ 3: { slots: [hit] }, __proto__x: { slots: [hit] }, 4: {} })), ["3"]);
});
test("labels drop 00 only for multiples of 100", () => {
  assert.equal(stepLabel(-500, true), "−5");
  assert.equal(stepLabel(1000, true), "+10");
  assert.equal(stepLabel(-250, true), "−250");
  assert.equal(stepLabel(500), "+500");
  assert.equal(padLabel(padItem("shield_down", 300), true), "−3");
});
test("board mode falls back to 4 buttons", () => {
  assert.equal(boardMode("8", true, null), "4");
  assert.equal(boardMode("custom", false, null), "4");
  assert.equal(boardMode("custom", true, { slots: PAD_PRESETS["4"], mirror: true }), "custom");
  assert.equal(boardMode("3", true, null), "3");
  assert.equal(boardMode(null, false, null), "4");
});
test("keypad follows the numeric pad and the shield pad puts RESET over 789", () => {
  const damage = keypadKeys("damage");
  assert.deepEqual(damage.map((key) => key.label).join(""), "789456123");
  assert.deepEqual(padInput(damage.find((key) => key.id === "7")!.item), { kind: "hp", amount: -700 });
  const shield = keypadRects("shield", { x: 10, y: 50, w: 308, h: 308 }, 4);
  assert.deepEqual([shield[0]!.label, shield[0]!.w], ["RESET", 308]);
  assert.equal(rectAt(shield, 15, 160)!.id, "4");
  assert.equal(rectAt(shield, 300, 350)!.id, "3");
  assert.equal(rectAt(shield, 5, 5), null);
  assert.deepEqual(padInput(shield.find((key) => key.id === "6")!.item), { kind: "shield", amount: 600 });
  assert.deepEqual(keypadOpeners(true), ["heal", "shield", "damage"]);
});
test("the FP pad changes FP by the digit and puts RESET under 123", () => {
  const up = keypadKeys("fp_up");
  assert.equal(up.map((key) => key.label).join(""), "789456123RESET");
  assert.deepEqual(padInput(up.find((key) => key.id === "3")!.item), { kind: "fp", amount: 3 });
  assert.deepEqual(padInput(keypadKeys("fp_down").find((key) => key.id === "3")!.item), { kind: "fp", amount: -3 });
  assert.deepEqual(padInput(up.find((key) => key.id === "reset")!.item), { kind: "fp_reset", amount: 0 });
  const rects = keypadRects("fp_up", { x: 0, y: 0, w: 308, h: 412 }, 4);
  assert.deepEqual([rectAt(rects, 150, 405)!.id, rectAt(rects, 5, 300)!.id], ["reset", "1"]);
  // 자율 레이아웃에는 FP 버튼을 넣지 않는다.
  assert.equal(padLayout({ slots: [{ kind: "fp_up", value: 1 }] }), null);
});
test("HP entry types digits, deletes one and stops at the maximum", () => {
  assert.deepEqual(HP_KEYS.map((key) => key.label).join(" "), "7 8 9 4 5 6 1 2 3 00 000 ←");
  const type = (...keys: string[]) => keys.reduce((text, key) => typeHp(text, key, 5000), "");
  assert.equal(type("4", "000"), "4000");
  assert.equal(type("3", "5", "00", "back"), "350");
  assert.equal(type("9", "000"), "5000");
  assert.equal(type("00", "7"), "7");
  assert.equal(type("4", "back", "back"), "");
});
test("setting HP lands on the value and keeps the shield", () => {
  const run = (hp: number, shield: number, value: number) => {
    const player: any = { hp, initial_hp: 5000, passive_state: {}, character: { id: 1 } };
    if (shield) setShield(player, shield);
    for (const next of hpSetInputs(hp, shield, value))
      if (next.kind === "hp") applyHealthDelta(player, next.amount);
      else setShield(player, shieldAmount(player) + next.amount);
    return [player.hp, shieldAmount(player)];
  };
  assert.deepEqual(run(5000, 0, 3200), [3200, 0]);
  assert.deepEqual(run(5000, 300, 3200), [3200, 300]);
  assert.deepEqual(run(1000, 300, 4000), [4000, 300]);
  assert.deepEqual(hpSetInputs(4000, 300, 4000), []);
});
