import type { LiveTarget } from "../mode";

/* 이어하기: 마지막으로 앉은 좌석을 기억해 로비에서 다시 열 수 있게 한다.
   로비가 대전 연결 코드(net/live.ts)를 받지 않도록 따로 둔다. */

const LAST_GAME_KEY = "lumen-play-last-game";

export interface SavedGame extends LiveTarget {
  savedAt: number;
}

export function lastGame(): SavedGame | null {
  try {
    const saved = JSON.parse(localStorage.getItem(LAST_GAME_KEY) ?? "null") as SavedGame | null;
    // 시뮬레이터 세션은 하루 안팎으로 만료되므로 오래된 것은 보여 주지 않는다.
    return saved?.view && saved.seat && Date.now() - saved.savedAt < 24 * 3600 * 1000 ? saved : null;
  } catch {
    return null;
  }
}

export function rememberGame(target: LiveTarget | null) {
  try {
    if (target) localStorage.setItem(LAST_GAME_KEY, JSON.stringify({ ...target, savedAt: Date.now() }));
    else localStorage.removeItem(LAST_GAME_KEY);
  } catch {
    /* 저장하지 못해도 대전에는 지장이 없다 */
  }
}
