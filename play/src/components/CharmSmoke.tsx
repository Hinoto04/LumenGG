import { useEffect, useRef } from "react";
import { stream } from "../anim/particles";
import { t } from "../i18n";

/**
 * 매혹(비올라): 서로의 특성이 무효인 동안 패시브 카드 위로 분홍 연기와 하트가 계속 피어오른다(파티클).
 * 자리(.pile-charm)만 잡고, 그림은 화면 전체 파티클 캔버스에 그린다.
 */
export function CharmSmoke() {
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
    return stream(
      () => {
        const rect = box.current?.getBoundingClientRect();
        if (!rect || rect.width < 2) return [];
        // 카드 아래쪽 가운데 언저리에서 피어오른다
        return [{ x: rect.left + rect.width * (0.35 + Math.random() * 0.3), y: rect.top + rect.height * 0.78, scale: Math.max(0.5, Math.min(1.3, rect.width / (vmin() * 10))) }];
      },
      "charm",
      14,
    );
  }, []);
  return <span ref={box} className="pile-charm" role="img" aria-label={t("특성 무효")} />;
}
