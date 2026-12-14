import { useEffect, useState } from "react";
import { t } from "./i18n";

/**
 * 모바일 브라우저 전체화면: 주소창을 없애 보드를 넓게 쓴다.
 * 브라우저는 사용자 입력 없이 전체화면을 허락하지 않으므로, 대전 클라이언트에 들어와 처음 화면을 누를 때 들어간다.
 * 사용자가 버튼으로 전체화면을 끄면 그 선택을 기억해 다음부터 저절로 들어가지 않는다.
 * 앱(WebView)·홈 화면에 추가한 웹앱은 이미 주소창이 없고, iPhone Safari는 전체화면 API가 없어 버튼을 감춘다.
 */

const PREF_KEY = "lumen.play.fullscreen";

type FullscreenDocument = Document & {
  webkitFullscreenEnabled?: boolean;
  webkitFullscreenElement?: Element | null;
  webkitExitFullscreen?: () => Promise<void> | void;
};
type FullscreenElement = HTMLElement & { webkitRequestFullscreen?: () => Promise<void> | void };

function doc(): FullscreenDocument {
  return document as FullscreenDocument;
}

function isMobile(): boolean {
  return window.matchMedia("(pointer: coarse)").matches;
}

function supported(): boolean {
  if (typeof window === "undefined") return false;
  if ("ReactNativeWebView" in window) return false;
  if (window.matchMedia("(display-mode: standalone), (display-mode: fullscreen)").matches) return false;
  return !!(doc().fullscreenEnabled || doc().webkitFullscreenEnabled);
}

function isFullscreen(): boolean {
  return !!(doc().fullscreenElement || doc().webkitFullscreenElement);
}

function enter(): void {
  const root = document.documentElement as FullscreenElement;
  try {
    const result = root.requestFullscreen ? root.requestFullscreen({ navigationUI: "hide" }) : root.webkitRequestFullscreen?.();
    // 거절돼도(사용자 입력이 아니라고 보는 경우 등) 화면은 그대로 쓸 수 있으므로 조용히 넘어간다.
    if (result && "catch" in result) result.catch(() => undefined);
  } catch {
    /* 무시 */
  }
}

function exit(): void {
  try {
    const result = document.exitFullscreen ? document.exitFullscreen() : doc().webkitExitFullscreen?.();
    if (result && "catch" in result) result.catch(() => undefined);
  } catch {
    /* 무시 */
  }
}

function autoEnabled(): boolean {
  try {
    return localStorage.getItem(PREF_KEY) !== "off";
  } catch {
    return true;
  }
}

function remember(on: boolean): void {
  try {
    localStorage.setItem(PREF_KEY, on ? "on" : "off");
  } catch {
    /* 저장할 수 없으면 이번 접속에서만 따른다 */
  }
}

let armed = false;

/** 모바일에서 처음 화면을 누를 때 전체화면으로 들어간다(페이지마다 한 번 준비). */
function armAutoEnter(): void {
  if (armed || !supported() || !isMobile() || !autoEnabled()) return;
  armed = true;
  const onFirstTap = (event: PointerEvent) => {
    // 전체화면 버튼을 누른 것이면 버튼이 처리한다.
    if (event.target instanceof Element && event.target.closest(".fullscreen-btn")) return;
    window.removeEventListener("pointerup", onFirstTap, true);
    if (!isFullscreen() && autoEnabled()) enter();
  };
  window.addEventListener("pointerup", onFirstTap, true);
}

/** 모바일 화면 위쪽(대전은 메뉴 버튼 옆, 로비는 오른쪽 위)에 두는 전체화면 켜고 끄기 버튼. */
export function FullscreenButton({ lobby = false }: { lobby?: boolean }) {
  const [available] = useState(() => supported() && isMobile());
  const [active, setActive] = useState(() => (available ? isFullscreen() : false));

  useEffect(() => {
    if (!available) return;
    armAutoEnter();
    const sync = () => setActive(isFullscreen());
    document.addEventListener("fullscreenchange", sync);
    document.addEventListener("webkitfullscreenchange", sync);
    return () => {
      document.removeEventListener("fullscreenchange", sync);
      document.removeEventListener("webkitfullscreenchange", sync);
    };
  }, [available]);

  if (!available) return null;
  const label = active ? t("전체화면 끄기") : t("전체화면");
  return (
    <button
      type="button"
      className={`fullscreen-btn ${lobby ? "in-lobby" : ""} ${active ? "is-active" : ""}`}
      aria-label={label}
      title={label}
      onClick={() => {
        armed = true;
        remember(!active);
        if (active) exit();
        else enter();
      }}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {active ? (
          <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" />
        ) : (
          <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
        )}
      </svg>
    </button>
  );
}
