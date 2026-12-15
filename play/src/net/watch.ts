import { t } from "../i18n";

/** 랜덤 관전으로 고른 게임(서버 play_watch.py). url은 자리 토큰이 없는 관전자 주소다. */
export interface WatchGame {
  view_token: string;
  url: string;
}

/**
 * 진행 중인 게임 하나를 골라 그 관전자 주소로 옮긴다. ``exclude``는 지금 보던 게임으로, 고르지 않는다.
 * 볼 게임이 없으면 오류 문구를 던진다.
 */
export async function watchRandomGame(exclude = ""): Promise<void> {
  const query = exclude ? `?exclude=${encodeURIComponent(exclude)}` : "";
  let response: Response;
  try {
    response = await fetch(`/battlelog/play/api/watch/random/${query}`, { credentials: "same-origin" });
  } catch {
    throw new Error(t("진행 중인 게임을 불러오지 못했습니다."));
  }
  if (response.status === 404) {
    throw new Error(exclude ? t("다른 진행 중인 게임이 없습니다.") : t("지금 진행 중인 게임이 없습니다."));
  }
  const data = (await response.json().catch(() => ({}))) as Partial<WatchGame> & { ok?: boolean };
  if (!response.ok || !data.ok || !data.url) throw new Error(t("진행 중인 게임을 불러오지 못했습니다."));
  location.assign(data.url);
}
