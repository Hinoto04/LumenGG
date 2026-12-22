import assert from "node:assert/strict";
import { test } from "node:test";
import { NEUTRAL_CHARACTER_ID, drawCharacter, playableCharacters, toggleExcluded } from "../src/character-pool";

test("the neutral card set is not a playable character", () => {
  assert.deepEqual(playableCharacters([{ id: NEUTRAL_CHARACTER_ID }, { id: 2 }, { id: 3 }]), [{ id: 2 }, { id: 3 }]);
});

test("toggling removes a character from the pool and puts it back", () => {
  const start = new Set<number>();
  const once = toggleExcluded(start, 2);
  assert.deepEqual([...once], [2]);
  assert.equal(start.size, 0);
  assert.equal(toggleExcluded(once, 2).size, 0);
});

test("every character in the pool can be drawn, and nothing else", () => {
  const pool = ["a", "b", "c"];
  assert.deepEqual([0, 0.34, 0.99].map((value) => drawCharacter(pool, () => value)), pool);
  assert.equal(drawCharacter(["a"], () => 0.999), "a");
  assert.equal(drawCharacter([], () => 0), null);
});
