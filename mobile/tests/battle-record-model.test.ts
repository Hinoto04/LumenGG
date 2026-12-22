import assert from "node:assert/strict";
import { test } from "node:test";
import { filterRecords, recordHeading } from "../src/battle-record-model";

test("kind and result filters combine", () => {
  const rows = [
    { kind: "ai", result: "win" },
    { kind: "pvp", result: "win" },
    { kind: "pvp", result: "loss" },
  ] as const;
  assert.equal(filterRecords([...rows], "", "").length, 3);
  assert.deepEqual(filterRecords([...rows], "pvp", "win"), [rows[1]]);
  assert.deepEqual(filterRecords([...rows], "ai", "loss"), []);
});

test("a titled replay moves the players to the second line", () => {
  const row = { me: { name: "A", character: {} }, opponent: { name: "B", character: {}, controller: "human" } };
  assert.deepEqual(recordHeading(row, false), { heading: "vs B", versus: "" });
  assert.deepEqual(recordHeading(row, true), { heading: "A vs B", versus: "" });
  assert.deepEqual(recordHeading({ ...row, title: "명경기" }, true), { heading: "명경기", versus: "A vs B" });
});
