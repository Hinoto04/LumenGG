import { useEffect } from "react";
import type { LiveTarget } from "./mode";

declare global {
  interface Window {
    /** 해금 알림(LumenGG/static/common/unlocks.js). templates/battlelog/play.html이 불러온다. 개발 서버(Vite)에는 없다. */
    LumenUnlocks?: { check: (account: { game: string; seat: string; seat_token: string }) => Promise<void> };
  }
}

/** 내가 앉은 대전이 끝나면 새로 열린 패널·슬리브를 알린다. 앱(WebView)은 로그인이 없어 자리 토큰으로 계정을 찾는다. */
export function useUnlockNotice(target: LiveTarget | null, finished: boolean): void {
  useEffect(() => {
    if (!finished || !target?.seat) return;
    void window.LumenUnlocks?.check({ game: target.view, seat: target.seat, seat_token: target.token });
  }, [finished, target?.view, target?.seat, target?.token]);
}
