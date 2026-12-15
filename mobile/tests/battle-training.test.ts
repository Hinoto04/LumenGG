import test from "node:test";
import assert from "node:assert/strict";
import {
  canStartPractice,
  groupTutorials,
  nextTutorial,
  type TutorialLesson,
} from "../src/battle-training";

const lesson = (
  id: string,
  level: string,
  available = true,
): TutorialLesson => ({
  id,
  title: id,
  summary: "",
  steps: 3,
  level,
  available,
});

test("튜토리얼은 시작할 수 있는 단원만 단계별로 묶는다", () => {
  const groups = groupTutorials([
    lesson("basic-1", "basic"),
    lesson("basic-2", "basic", false),
    lesson("mid-frame", "intermediate"),
    lesson("basic-3", "basic"),
  ]);
  assert.deepEqual(
    groups.map((group) => [group.level, group.lessons.map((item) => item.id)]),
    [
      ["basic", ["basic-1", "basic-3"]],
      ["intermediate", ["mid-frame"]],
    ],
  );
});

test("다음 단원은 시작하지 않은 첫 단원이고 모두 했으면 처음으로 돌아간다", () => {
  const lessons = [
    lesson("basic-1", "basic"),
    lesson("basic-2", "basic"),
    lesson("basic-3", "basic", false),
  ];
  assert.equal(nextTutorial(lessons, {})?.id, "basic-1");
  assert.equal(nextTutorial(lessons, { "basic-1": 1 })?.id, "basic-2");
  assert.equal(
    nextTutorial(lessons, { "basic-1": 1, "basic-2": 2 })?.id,
    "basic-1",
  );
  assert.equal(nextTutorial([], {}), null);
});

test("훈련장은 로그인하고 두 덱을 골라야 열린다", () => {
  assert.equal(canStartPractice(false, 1, 2), false);
  assert.equal(canStartPractice(true, 1, null), false);
  assert.equal(canStartPractice(true, 1, 1), true);
});
