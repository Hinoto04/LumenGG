import { useEffect } from "react";
import { create } from "zustand";
import { t } from "../i18n";

/**
 * 사이드 패널(기록)과 선택 창을 한꺼번에 숨기고 보이는 토글. Tab 키나 오른쪽 아래 눈 버튼으로 쓴다.
 *
 * - 하나라도 열려 있으면 숨긴다: 기록을 닫고 선택 창(목록·보드 안내)을 숨긴다.
 * - 아무것도 없으면 보인다: 선택이 기다리고 있으면 선택 창을, 아니면 기록을 연다.
 * 숨긴 선택 창은 다음 선택이 오면 다시 보인다(DecisionPanel). 자동 확정 등은 숨겨도 그대로 돈다.
 */
interface PanelStore {
  logOpen: boolean;
  decisionHidden: boolean;
}

export const usePanels = create<PanelStore>(() => ({ logOpen: false, decisionHidden: false }));

export function setLogOpen(logOpen: boolean) {
  usePanels.setState({ logOpen });
}

export function setDecisionHidden(decisionHidden: boolean) {
  usePanels.setState({ decisionHidden });
}

/** 지금 보이는 창이 있는가. 기록을 열 수 없는 화면(픽스처)에서는 선택 창만 본다. */
function anyOpen(state: PanelStore, decisionPresent: boolean): boolean {
  return state.logOpen || (decisionPresent && !state.decisionHidden);
}

export function togglePanels(decisionPresent: boolean, logAvailable: boolean) {
  const state = usePanels.getState();
  if (anyOpen(state, decisionPresent)) {
    usePanels.setState({ logOpen: false, decisionHidden: true });
  } else if (decisionPresent) {
    usePanels.setState({ decisionHidden: false });
  } else if (logAvailable) {
    usePanels.setState({ logOpen: true });
  }
}

/** 글을 쓰는 중(입력칸·설정 텍스트박스)에는 Tab을 가로채지 않는다. */
function typing(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  return !!element?.closest?.("input, textarea, select, [contenteditable='true']");
}

export function PanelToggle({ decisionPresent, logAvailable }: { decisionPresent: boolean; logAvailable: boolean }) {
  const open = usePanels((s) => anyOpen(s, decisionPresent));

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (typing(event.target)) return;
      // 메뉴 시트·카드 정보 등 대화 상자 안에서는 Tab을 원래대로(포커스 이동) 둔다.
      if ((event.target as HTMLElement | null)?.closest?.("[role='dialog']:not(.decision)")) return;
      event.preventDefault();
      togglePanels(decisionPresent, logAvailable);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [decisionPresent, logAvailable]);

  if (!decisionPresent && !logAvailable) return null;
  const label = open ? t("창 숨기기") : t("창 보이기");
  return (
    <button
      type="button"
      className={`panel-toggle ${open ? "is-open" : ""}`}
      aria-label={`${label} (Tab)`}
      aria-pressed={!open}
      title={`${label} (Tab)`}
      onClick={() => togglePanels(decisionPresent, logAvailable)}
    >
      <svg viewBox="0 0 24 24" width="1.25em" height="1.25em" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
        <circle cx="12" cy="12" r="3" />
        {open && <path d="M3 3l18 18" />}
      </svg>
    </button>
  );
}
