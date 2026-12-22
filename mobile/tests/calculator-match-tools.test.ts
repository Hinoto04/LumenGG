import test from "node:test";
import assert from "node:assert/strict";
import { elapsedMs, formatElapsed, newMatchTools, resetWatch, rollFirst, toggleWatch } from "../src/calculator-match-tools";

test("stopwatch accumulates across pauses and resets without losing first priority", () => {
  let tools = { ...newMatchTools("local"), first: "p2" as const };
  const running = toggleWatch(tools, 1000);
  assert.equal(elapsedMs(running, 4000), 3000);
  const paused = toggleWatch(running, 6000);
  assert.equal(elapsedMs(paused, 99000), 5000);
  const resumed = toggleWatch(paused, 100000);
  assert.equal(elapsedMs(resumed, 101000), 6000);
  assert.equal(elapsedMs(resumed, 0), 5000);
  assert.deepEqual(resetWatch(resumed), tools);
});

test("elapsed time format adds hours only when needed", () => {
  assert.equal(formatElapsed(0), "00:00");
  assert.equal(formatElapsed(65_999), "01:05");
  assert.equal(formatElapsed(3_723_000), "1:02:03");
});

test("first priority splits evenly", () => {
  assert.equal(rollFirst(() => 0.49), "p1");
  assert.equal(rollFirst(() => 0.5), "p2");
});
