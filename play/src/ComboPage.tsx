import { ComboLibrary } from "./components/ComboResearch";
import { t } from "./i18n";
import { appBridge } from "./net/account";

/**
 * 콤보 루트 목록만 여는 화면(?combos). 앱의 훈련장 탭이 WebView로 연다. 웹은 로비 훈련장 탭에 같은 목록이 있다.
 * 닫기 링크(로비 주소)는 앱이 받아 화면을 닫는다.
 */
export function ComboPage() {
  const bridge = appBridge();
  return (
    <main className="lobby combo-page">
      <section className="lobby-card combo-lobby">
        <a className="btn-ghost combo-page-close" href={location.pathname}>
          ← {t("나가기")}
        </a>
        <h2 className="combo-lobby-title">{t("콤보 루트 연구")}</h2>
        <p className="muted">
          {t(
            '훈련장 자동 판정에서 콤보를 마치고 "콤보 연구"를 누르면 루트와 조건을 기록해 저장할 수 있습니다. 공개한 루트는 누구나 봅니다.',
          )}
        </p>
        <ComboLibrary loginRequired={bridge ? !bridge.signedIn : false} />
      </section>
    </main>
  );
}
