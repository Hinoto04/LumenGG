import test from "node:test";
import assert from "node:assert/strict";
import {
  calculatorAppearance,
  defaultAppearance,
} from "../src/calculator-appearance";
test("old or malformed display preferences use a dark readable default", () => {
  for (const value of [
    undefined,
    null,
    "clean",
    { style: "unknown", brightness: "0" },
    { brightness: NaN },
  ])
    assert.deepEqual(calculatorAppearance(value), defaultAppearance);
  assert.deepEqual(calculatorAppearance({ style: "clean", brightness: 0 }), {
    style: "clean",
    brightness: 0,
    buttons: { p1: null, p2: null },
    shortNumbers: false,
    sound: true,
  });
  // 예전 설정(hpButtons 하나)은 두 플레이어 모두에 적용하고, 플레이어별 설정이 있으면 그것을 쓴다.
  assert.deepEqual(calculatorAppearance({ hpButtons: "8" }).buttons, { p1: "8", p2: "8" });
  assert.deepEqual(
    calculatorAppearance({ hpButtons: "8", buttons: { p1: "custom", p2: "x" } }).buttons,
    { p1: "custom", p2: "8" },
  );
  assert.equal(calculatorAppearance({ brightness: 120 }).brightness, 100);
  assert.equal(calculatorAppearance({ brightness: -2 }).brightness, 0);
});
