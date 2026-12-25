import { lazy, Suspense, useCallback, useEffect, useMemo } from "react";
import { LayoutGroup } from "motion/react";
import { Board } from "./components/Board";
import { DecisionPanel, stageCombo, stageDecision, type SubmitAction } from "./components/Decision";
import { DecisionFrames } from "./components/DecisionFrames";
import { DragMask } from "./components/DragMask";
import { OpeningReview } from "./components/OpeningReview";
import { RevealPanel } from "./components/RevealPanel";
import { FxLayer } from "./components/FxLayer";
import { TutorialCoach } from "./components/TutorialCoach";
import { PlayerSheet } from "./components/Manual";
import { CardSidePanel, SelectionPopover, useCompact } from "./components/Selection";
import { GameOver, LiveBar } from "./components/GameChrome";
import { PanelToggle } from "./components/PanelToggle";
import { PauseNotice, RewindPrompt } from "./components/SystemUi";
import { CardInspector, Notice, ZoneSheet } from "./components/Overlays";
import { isEmbedded } from "./dev/DevicePreview";
import { FixtureBar } from "./dev/FixtureBar";
import { FxPreview } from "./dev/FxPreview";

/** 개발용 연출 편집기(?fixtures&studio). 운영 빌드에는 들어가지 않는다 */
const STUDIO = import.meta.env.DEV && new URLSearchParams(location.search).has("studio");
const FxStudio = import.meta.env.DEV ? lazy(() => import("./dev/studio/FxStudio").then((module) => ({ default: module.FxStudio }))) : () => null;
import { connectLive, isPreparing, submitAction, useLive } from "./net/live";
import { installDecisionSound } from "./sound/events";
import { useSleeveVars } from "./profile";
import { useUnlockNotice } from "./unlocks";
import { actionSeat, indexActions, perspective, usePlay } from "./store";
import { t } from "./i18n";
import { ensureFxPacks } from "./fx/loader";
import { lazyChunk } from "./lazyChunk";
import { stopCatchChain, useCatchChainRunner } from "./catchChain";
import type { AppMode } from "./mode";

// 대전 중에만 잠깐 쓰는 화면은 따로 받는다(대전 준비, 리플레이 바).
const PreparationScreen = lazyChunk(() => import("./prep/PreparationScreen"), (module) => module.PreparationScreen);
const ReplayBar = lazyChunk(() => import("./components/Replay"), (module) => module.ReplayBar);

/** 대전 화면(실시간·리플레이·픽스처). 로비만 여는 사람은 받지 않도록 App이 따로 불러온다. */
export function GameScreen({ mode }: { mode: Exclude<AppMode, { kind: "lobby" | "combos" }> }) {
  const envelope = usePlay((s) => s.envelope);
  const picks = usePlay((s) => s.decisionPicks);
  // 카드를 옮기는 선택: 고른 카드를 확정 전에 도착 존으로 옮겨 보여 준다.
  // 콤보: 고른 1콤보 카드를 2콤보를 고를 때까지 배틀 존에 놓아 보여 준다.
  const board = useMemo(() => (envelope ? stageCombo(stageDecision(envelope, picks)) : null), [envelope, picks]);
  const flash = usePlay((s) => s.flash);
  const busy = useLive((s) => s.busy);
  const compact = useCompact();
  const live = mode.kind === "live";

  // 내가 골라야 할 선택이 오면 알림음을 낸다.
  useEffect(() => installDecisionSound(), []);
  useSleeveVars(envelope);
  useUnlockNotice(mode.kind === "live" ? mode.target : null, envelope?.engine_status.status === "finished");
  // 준비 화면에서 두 캐릭터가 정해지면 연출 묶음을 미리 받아 둔다(fx/loader.ts)
  useEffect(() => ensureFxPacks(envelope), [envelope]);

  useEffect(() => {
    if (mode.kind !== "live") return;
    return connectLive(mode.target);
  }, [mode]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const { setInspect, setOpenZone, setPlayerSheet, setSelected } = usePlay.getState();
      setSelected(null); // 우클릭 정보(peek)도 함께 닫힌다
      setInspect(null);
      setOpenZone(null);
      setPlayerSheet(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // 카드가 아닌 곳의 우클릭은 브라우저 메뉴를 띄우지 않는다(카드 우클릭은 카드 정보, Card.tsx).
  // 글을 쓰는 칸(설정 텍스트박스 등)은 붙여넣기 메뉴가 필요하므로 그대로 둔다.
  useEffect(() => {
    const onContextMenu = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest?.("input, textarea, select, [contenteditable='true']")) return;
      event.preventDefault();
    };
    window.addEventListener("contextmenu", onContextMenu);
    return () => window.removeEventListener("contextmenu", onContextMenu);
  }, []);

  const send: SubmitAction = useCallback(
    (action, selections) => {
      if (live) {
        submitAction(action, selections);
        return;
      }
      if (mode.kind === "replay") {
        flash(t("리플레이에서는 행동할 수 없습니다"));
        return;
      }
      console.info("[play] action", action.type, action.action_id, action.payload, selections);
      flash(t("픽스처 모드: \"{label}\" 행동은 보내지 않습니다", { label: action.label }));
    },
    [flash, live, mode.kind],
  );
  // 직접 행동하면 이어서 캐치하기는 그만둔다
  const onSubmit: SubmitAction = useCallback(
    (action, selections) => {
      stopCatchChain();
      send(action, selections);
    },
    [send],
  );
  const onAction = useCallback((action: Parameters<SubmitAction>[0]) => onSubmit(action), [onSubmit]);
  useCatchChainRunner(envelope, busy, send);

  const decision = useMemo(() => {
    if (!envelope) return null;
    const action = indexActions(envelope.legal_actions).decision;
    const pending = envelope.pending_decision;
    return action && (!pending || pending.owner === actionSeat(envelope, action)) ? action : null;
  }, [envelope]);

  return (
    <div className={`app ${mode.kind === "replay" ? "is-replay" : ""}`}>
      {mode.kind === "fixtures" && import.meta.env.DEV && <FixtureBar headless={isEmbedded()} />}
      {mode.kind === "fixtures" && import.meta.env.DEV && !isEmbedded() && (STUDIO ? (
        <Suspense fallback={null}>
          <FxStudio />
        </Suspense>
      ) : <FxPreview />)}
      {mode.kind === "replay" && (
        <Suspense fallback={null}>
          <ReplayBar target={mode.target} />
        </Suspense>
      )}
      {live && <LiveBar envelope={envelope} onSubmit={onSubmit} />}
      {envelope && isPreparing(envelope) ? (
        <Suspense fallback={<p className="loading">{t("불러오는 중…")}</p>}>
          <PreparationScreen key={`${envelope.preparation?.game_number}`} envelope={envelope} />
        </Suspense>
      ) : envelope ? (
        <LayoutGroup>
          {/* 시점이 바뀌면 같은 카드가 다른 진영으로 옮겨 가므로 보드를 새로 그린다 */}
          <Board key={envelope.role} envelope={board ?? envelope} onAction={onAction} busy={busy} />
          {decision && <DecisionPanel envelope={envelope} action={decision} busy={busy} onSubmit={onSubmit} />}
          <DecisionFrames envelope={envelope} />
          <DragMask />
          {!compact && <CardSidePanel />}
          {/* 선택(ref)은 보드에 그린 위치 기준이다. 콤보 1번째 카드를 배틀 존에 놓아 보여 주면 손패
              순서가 바뀌므로, 같은 보드(board)로 확인해야 선택이 바로 풀리지 않는다. */}
          {!compact && <SelectionPopover envelope={board ?? envelope} onAction={onAction} />}
          <FxLayer me={perspective(envelope).me} />
          <OpeningReview envelope={envelope} onAction={onAction} />
          <RevealPanel me={perspective(envelope).me} />
          <TutorialCoach envelope={envelope} onAction={onAction} />
          <PauseNotice envelope={envelope} onSubmit={onSubmit} />
          <RewindPrompt envelope={envelope} onSubmit={onSubmit} />
          <CardInspector envelope={envelope} onAction={onAction} />
          <ZoneSheet envelope={board ?? envelope} />
          <PlayerSheet envelope={envelope} />
          {/* PC 전용: 좁은 화면은 기록이 모달이고 선택 창은 "선택하기"로 접고 편다 */}
          {!compact && <PanelToggle decisionPresent={!!decision} />}
        </LayoutGroup>
      ) : (
        <p className="loading">{t("불러오는 중…")}</p>
      )}
      {live && <GameOver envelope={envelope} />}
      <Notice />
    </div>
  );
}
