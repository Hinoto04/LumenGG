import test from "node:test";
import assert from "node:assert/strict";
import { badgeScale, ghostRatio, hpChange, rolledHp } from "../src/calculator-feedback";

test("consecutive hits build one total from the original HP", () => {
  const first = hpChange(null, 5000, 4500, 5000, 1000)!;
  assert.deepEqual([first.from, first.amount, first.tier, first.sound], [5000, -500, 1, "hit2"]);
  const second = hpChange(first, 4500, 4200, 5000, 1400)!;
  assert.deepEqual([second.from, second.amount, second.tier, second.sound], [5000, -800, 2, "hit2"]);
  assert.equal(ghostRatio(second, 5000), 0.16);
  assert.equal(hpChange(second, 4200, 4100, 5000, 9000)!.from, 4200);
  // 회복은 피해와 합치지 않는다.
  assert.deepEqual([hpChange(second, 4200, 4300, 5000, 1500)!.from, hpChange(second, 4200, 4300, 5000, 1500)!.sound], [4200, "heal"]);
  assert.equal(hpChange(null, 5000, 5000, 5000, 0), null);
});
test("knock-out sound, badge scale and rolling numbers", () => {
  const down = hpChange(null, 300, -200, 5000, 0)!;
  assert.equal(down.sound, "down");
  assert.equal(ghostRatio(down, 5000), 0.06);
  assert.equal(badgeScale(0), 1);
  assert.equal(badgeScale(0.5), 2);
  assert.equal(rolledHp(5000, 4500, 0), 5000);
  assert.equal(rolledHp(5000, 4500, 1), 4500);
  const middle = rolledHp(5000, 4500, 0.3);
  assert.ok(middle < 5000 && middle > 4500);
});
