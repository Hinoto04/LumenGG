import { useEffect } from "react";
import { create } from "zustand";
import { t } from "../i18n";
import { usePlay } from "../store";

/**
 * 보드를 뺀 창들을 한꺼번에 숨기고 보이는 토글. Tab 키나 오른쪽 아래 눈 버튼으로 쓴다.
 * 대상: 기록, 선택 창(목록·보드 안내), 펼친 더미(ZoneDock), 상대가 가져간 카드(TakenWindows), 카드 정보 패널(CardSidePanel)과 사용 버튼, 영역 목록(ZoneSheet).
 *
 * - 하나라도 보이면 숨긴다: 기록을 닫고 나머지를 모두 가린다.
 * - 아무것도 보이지 않으면 보인다: 기록을 열고, 가린 창을 모두 다시 보인다.
 * 숨긴 뒤에도 새 선택이 오거나(DecisionPanel·ZoneDock) 카드를 새로 고르면 그 창은 다시 보인다.
 * 자동 확정 등은 숨겨도 그대로 돈다.
 */
interface PanelStore {
  logOpen: boolean;
  decisionHidden: boolean;
  /** 카드 정보 패널(과 사용 버튼)을 가렸는지 */
  cardHidden: boolean;
  /** 한꺼번에 숨긴 중(펼친 더미의 "펼치기" 탭도 가린다) */
  allHidden: boolean;
  /** 펼친 더미가 지금 펼쳐질 더미가 있는지(ZoneDock이 알린다) */
  dockPresent: boolean;
  /** 상대가 가져간 카드 창을 가렸는지, 보여 줄 창이 있는지(TakenWindows가 알린다) */
  takenHidden: boolean;
  takenPresent: boolean;
}

export const usePanels = create<PanelStore>(() => ({
  logOpen: false,
  decisionHidden: false,
  cardHidden: false,
  allHidden: false,
  dockPresent: false,
  takenHidden: false,
  takenPresent: false,
}));

export function setLogOpen(logOpen: boolean) {
  usePanels.setState(logOpen ? { logOpen, allHidden: false } : { logOpen });
}

export function setDecisionHidden(decisionHidden: boolean) {
  usePanels.setState(decisionHidden ? { decisionHidden } : { decisionHidden, allHidden: false });
}

export function setDockPresent(dockPresent: boolean) {
  if (usePanels.getState().dockPresent !== dockPresent) usePanels.setState({ dockPresent });
}

export function setTakenHidden(takenHidden: boolean) {
  usePanels.setState(takenHidden ? { takenHidden } : { takenHidden, allHidden: false });
}

export function setTakenPresent(takenPresent: boolean) {
  if (usePanels.getState().takenPresent !== takenPresent) usePanels.setState({ takenPresent });
}

// 카드를 새로 고르거나 우클릭하면 카드 정보 패널을 다시 보인다.
usePlay.subscribe((state, previous) => {
  if ((state.selected && state.selected !== previous.selected) || (state.peek && state.peek !== previous.peek)) {
    if (usePanels.getState().cardHidden) usePanels.setState({ cardHidden: false, allHidden: false });
  }
});

/** 지금 보이는 창이 있는가 */
function anyOpen(state: PanelStore, decisionPresent: boolean, cardPresent: boolean, dockHidden: boolean): boolean {
  return (
    state.logOpen ||
    (decisionPresent && !state.decisionHidden) ||
    (cardPresent && !state.cardHidden) ||
    (state.dockPresent && !dockHidden) ||
    (state.takenPresent && !state.takenHidden)
  );
}

function cardShown(): boolean {
  const play = usePlay.getState();
  return !!(play.selected || play.peek);
}

export function togglePanels(decisionPresent: boolean) {
  const play = usePlay.getState();
  if (anyOpen(usePanels.getState(), decisionPresent, cardShown(), play.dockHidden) || play.openZone) {
    usePanels.setState({ logOpen: false, decisionHidden: true, cardHidden: true, takenHidden: true, allHidden: true });
    play.setDockHidden(true);
    play.setOpenZone(null);
  } else {
    // 보이기는 언제나 기록을 연다(기록이 없는 픽스처 화면에서는 열 것이 없다).
    usePanels.setState({ logOpen: true, decisionHidden: false, cardHidden: false, takenHidden: false, allHidden: false });
    play.setDockHidden(false);
  }
}

/** 글을 쓰는 중(입력칸·설정 텍스트박스)에는 Tab을 가로채지 않는다. */
function typing(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  return !!element?.closest?.("input, textarea, select, [contenteditable='true']");
}

export function PanelToggle({ decisionPresent }: { decisionPresent: boolean }) {
  const cardPresent = usePlay((s) => !!(s.selected || s.peek));
  const dockHidden = usePlay((s) => s.dockHidden);
  const open = usePanels((s) => anyOpen(s, decisionPresent, cardPresent, dockHidden));

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (typing(event.target)) return;
      // 메뉴 시트·카드 정보 등 대화 상자 안에서는 Tab을 원래대로(포커스 이동) 둔다.
      if ((event.target as HTMLElement | null)?.closest?.("[role='dialog']:not(.decision)")) return;
      event.preventDefault();
      togglePanels(decisionPresent);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [decisionPresent]);

  const label = open ? t("창 숨기기") : t("창 보이기");
  return (
    <button
      type="button"
      className={`panel-toggle ${open ? "is-open" : ""}`}
      aria-label={`${label} (Tab)`}
      aria-pressed={!open}
      title={`${label} (Tab)`}
      onClick={() => togglePanels(decisionPresent)}
    >
      <svg viewBox="0 0 24 24" width="1.25em" height="1.25em" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
        <circle cx="12" cy="12" r="3" />
        {open && <path d="M3 3l18 18" />}
      </svg>
    </button>
  );
}
