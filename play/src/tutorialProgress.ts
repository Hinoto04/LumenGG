import { liveUrl } from "./mode";
import { postJson } from "./net/http";

/* 튜토리얼 진행 기록과 시작. 로비가 튜토리얼 코치(보드 코드)를 받지 않도록 따로 둔다. */

const PROGRESS_KEY = "lumen-play-tutorial";

/** 이 기기에서 마친 단원(로비의 "다시 하기" 표시용) */
export function completedLessons(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(PROGRESS_KEY) || "{}") as Record<string, string>;
  } catch {
    return {};
  }
}

export function rememberCompleted(lesson: string) {
  try {
    localStorage.setItem(PROGRESS_KEY, JSON.stringify({ ...completedLessons(), [lesson]: new Date().toISOString() }));
  } catch {
    // 저장소를 못 쓰면 기록만 남기지 않는다.
  }
}

/** 튜토리얼 단원을 새로 만들고 그 대전으로 옮겨 간다. 실패하면 서버 메시지를 던진다. */
export async function startTutorial(lesson: string): Promise<void> {
  const data = await postJson<{ view_token: string; seats: { p1: string } }>("/battlelog/play/api/tutorial/", { lesson });
  location.assign(liveUrl({ view: data.view_token, seat: "p1", token: data.seats.p1 }));
}
