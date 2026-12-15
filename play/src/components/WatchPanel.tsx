import { useEffect, useState } from "react";
import { t } from "../i18n";
import { watchRandomGame } from "../net/watch";

const LIVE_COUNT_MS = 15000;

/** 진행 중인 게임 수(서버 퀵 매치 상태의 live). 예전 서버는 보내지 않으므로 null이면 숫자를 숨긴다. */
function useLiveCount(): number | null {
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const response = await fetch("/battlelog/play/api/quick/status/", { credentials: "same-origin" });
        const data = (await response.json()) as { ok?: boolean; live?: number };
        if (alive && data.ok && typeof data.live === "number") setCount(data.live);
      } catch {
        /* 숫자를 못 받으면 표시하지 않는다 */
      }
    };
    void load();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, LIVE_COUNT_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  return count;
}

/** 로비의 랜덤 관전: 지금 진행 중인 게임 하나에 관전자로 들어간다. 비공개 카드는 보이지 않는다. */
export function WatchPanel() {
  const live = useLiveCount();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const watch = async () => {
    setBusy(true);
    setError(null);
    try {
      await watchRandomGame();
    } catch (exception) {
      setError((exception as Error).message);
      setBusy(false);
    }
  };
  return (
    <section className="lobby-card lobby-watch" aria-label={t("랜덤 관전")}>
      <span className="lobby-kicker">{t("랜덤 관전")}</span>
      <p className="muted">
        {live == null
          ? t("지금 진행 중인 게임 하나에 관전자로 들어갑니다.")
          : live > 0
            ? t("지금 진행 중인 게임 {n}개", { n: live })
            : t("지금 진행 중인 게임이 없습니다.")}
      </p>
      <button type="button" className="btn-secondary" disabled={busy || live === 0} onClick={() => void watch()}>
        {busy ? t("찾는 중…") : t("아무 게임 관전하기")}
      </button>
      <p className="muted lobby-watch-note">{t("양쪽 모두 공개된 카드만 보입니다.")}</p>
      {error && <p className="lobby-error">{error}</p>}
    </section>
  );
}
