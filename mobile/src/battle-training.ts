/** 훈련장·튜토리얼 화면에서 쓰는 순수 함수(앱 battle.tsx). 네이티브 모듈을 쓰지 않아 테스트할 수 있다. */

/** 튜토리얼 단원(서버 battlelog/play_views.py tutorial_rows). 웹 로비와 같은 목록이다. */
export interface TutorialLesson {
  id: string;
  title: string;
  summary: string;
  steps: number;
  level: "basic" | "intermediate" | "advanced" | string;
  available: boolean;
}

export const TUTORIAL_LEVEL_LABELS: Record<string, string> = {
  basic: "기초",
  intermediate: "중급",
  advanced: "고급",
};

/** 시작할 수 있는 단원을 단계별로 묶는다(서버가 준 순서대로: 기초 → 중급 → 고급). */
export function groupTutorials(
  lessons: TutorialLesson[],
): { level: string; lessons: TutorialLesson[] }[] {
  const groups: { level: string; lessons: TutorialLesson[] }[] = [];
  for (const lesson of lessons) {
    if (!lesson.available) continue;
    const group = groups.find((item) => item.level === lesson.level);
    if (group) group.lessons.push(lesson);
    else groups.push({ level: lesson.level, lessons: [lesson] });
  }
  return groups;
}

/** 다음에 할 단원: 시작한 적 없는 첫 단원, 모두 해 봤으면 첫 단원. */
export function nextTutorial(
  lessons: TutorialLesson[],
  started: Record<string, number>,
): TutorialLesson | null {
  const available = lessons.filter((lesson) => lesson.available);
  return (
    available.find((lesson) => !started[lesson.id]) ?? available[0] ?? null
  );
}

/** 훈련장은 내 덱과 상대 덱이 모두 있어야 열 수 있다(같은 덱도 된다). */
export function canStartPractice(
  signedIn: boolean,
  mine: number | null,
  opponent: number | null,
): boolean {
  return signedIn && mine != null && opponent != null;
}
