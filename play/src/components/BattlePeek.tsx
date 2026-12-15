import { AnimatePresence, motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { create } from "zustand";
import type { LegalAction, PlayEnvelope, Side } from "../protocol";
import { actionSeat, perspective, type ActionIndex } from "../store";
import { t } from "../i18n";
import { Card } from "./Card";
import { useCardHandlers } from "./Board";

/**
 * 모바일 배틀 존 임시 영역: 배틀 존에 카드가 여러 장이면 좁은 칸에 겹쳐 놓이므로,
 * 반대편 필드(더미 줄~배틀 존·리스트 줄) 위에 그 배틀 존 카드를 잠시 크게 펼쳐 보여 준다(내 배틀 존은 상대 필드 위).
 * - 배틀 존에 카드가 더해져 2장 이상이 되면 잠깐 펼쳤다가 저절로 닫는다(패널을 만지면 닫지 않는다).
 * - 배틀 존의 빈 곳이나 "펼치기"를 누르면 닫을 때까지 펼쳐 둔다.
 * - 콤보 타임에 내가 카드를 써야 할 때, CMYK가 레디할 때(배틀 존의 기술에 세트)는 누르지 않아도 펼쳐 두고,
 *   그 단계가 끝나면 닫는다.
 *   그 선택 중에 닫으면 다음 선택이 올 때까지 다시 펼치지 않는다.
 * 펼친 카드도 보드의 카드처럼 누르면 크게 보기·사용, 끌어서 옮길 수 있다.
 */

const AUTO_MS = 2800;

interface PeekState {
  side: Side | null;
  /** 저절로 닫히는 잠깐 보기인지 */
  auto: boolean;
  /** 콤보 타임·CMYK 레디라 펼친 것인지(그 단계가 끝나면 닫는다) */
  combo: boolean;
  open: (side: Side, auto?: boolean, combo?: boolean) => void;
  close: () => void;
  pin: () => void;
}

export const useBattlePeek = create<PeekState>((set) => ({
  side: null,
  auto: false,
  combo: false,
  open: (side, auto = false, combo = false) => set({ side, auto, combo }),
  close: () => set({ side: null, auto: false, combo: false }),
  pin: () => set({ auto: false }),
}));

export function toggleBattlePeek(side: Side) {
  const state = useBattlePeek.getState();
  if (state.side === side && !state.auto) state.close();
  else state.open(side);
}

interface Placement {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * 반대편 필드의 더미 줄부터 배틀 존·리스트 줄까지(초상 제외)를 덮는 자리. 카드를 크게 보이도록 화면 폭을 다 쓴다.
 * 그 자리를 못 찾으면 반대편 리스트 칸만 쓴다.
 */
function placementFor(other: Side): Placement | null {
  const list = document.querySelector<HTMLElement>(`.list-zone[data-drop-owner="${other}"]`)?.getBoundingClientRect();
  const battle = document.querySelector<HTMLElement>(`.battle-zone[data-drop-owner="${other}"]`)?.getBoundingClientRect();
  const piles = document.querySelector<HTMLElement>(`.field [data-drop-owner="${other}"][data-drop-zone="lumen"]`)?.closest(".piles")?.getBoundingClientRect();
  if (!list || !battle) return null;
  const rows = [battle, list, ...(piles ? [piles] : [])];
  const top = Math.min(...rows.map((rect) => rect.top));
  const bottom = Math.max(...rows.map((rect) => rect.bottom));
  return { left: 8, top, width: window.innerWidth - 16, height: bottom - top };
}

export function BattlePeek({
  envelope,
  actions,
  onAction,
}: {
  envelope: PlayEnvelope;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const { me, opp } = perspective(envelope);
  const side = useBattlePeek((s) => s.side);
  const auto = useBattlePeek((s) => s.auto);
  const counts = { [me]: envelope.state.players[me].zones.battle.length, [opp]: envelope.state.players[opp].zones.battle.length } as Record<Side, number>;

  // 콤보 타임에 내가 고를 차례, 또는 CMYK의 레디(배틀 존의 기술에 세트한다): 그 선택(행동 묶음)마다 한 번 펼쳐 둔다.
  const myTurn =
    envelope.role !== "viewer" &&
    envelope.legal_actions.some((action) => actionSeat(envelope, action) === me && action.ui.kind !== "system");
  const comboTurn = myTurn && envelope.engine_status.step === "combo";
  const cmykReady =
    myTurn && envelope.state.phase === "ready" && String(envelope.state.players[me].character?.name ?? "") === "CMYK";
  const holdKey =
    comboTurn || cmykReady ? `${counts[me]}|${envelope.legal_actions.map((action) => action.action_id).join("|")}` : "";
  useEffect(() => {
    const state = useBattlePeek.getState();
    if (holdKey) {
      if (counts[me] > 0) state.open(me, false, true);
    } else if (state.combo) {
      state.close();
    }
  }, [holdKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // 카드가 더해져 2장 이상이 되면 잠깐 펼친다. 줄어들거나(배틀 종료) 1장 이하면 닫는다.
  const previous = useRef(counts);
  useEffect(() => {
    const before = previous.current;
    previous.current = counts;
    const state = useBattlePeek.getState();
    for (const item of [me, opp] as Side[]) {
      if (counts[item] >= 2 && counts[item] > (before[item] ?? 0)) {
        if (!state.combo && (state.side !== item || state.auto)) state.open(item, true);
        return;
      }
    }
    if (state.side && !state.combo && counts[state.side] < 2) state.close();
  }, [counts[me], counts[opp]]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!side || !auto) return;
    const timer = window.setTimeout(() => {
      if (useBattlePeek.getState().auto) useBattlePeek.getState().close();
    }, AUTO_MS);
    return () => window.clearTimeout(timer);
  }, [side, auto, counts[me], counts[opp]]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <AnimatePresence>
      {side && counts[side] > 0 && (
        <PeekPanel
          key={side}
          envelope={envelope}
          side={side}
          other={side === me ? opp : me}
          mine={side === me}
          actions={actions}
          onAction={onAction}
        />
      )}
    </AnimatePresence>
  );
}

function PeekPanel({
  envelope,
  side,
  other,
  mine,
  actions,
  onAction,
}: {
  envelope: PlayEnvelope;
  side: Side;
  other: Side;
  mine: boolean;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const cards = envelope.state.players[side].zones.battle;
  const handlers = useCardHandlers(side, "battle", actions, onAction);
  const [place, setPlace] = useState<Placement | null>(null);
  useLayoutEffect(() => {
    const update = () => setPlace(placementFor(other));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [other, cards.length]);

  // 패널 밖을 누르면 닫는다(배틀 존을 다시 눌러 닫는 것은 toggleBattlePeek이 처리한다).
  useEffect(() => {
    const onDown = (event: PointerEvent) => {
      const target = event.target as Element | null;
      if (target?.closest(".battle-peek, .battle-zone, .inspector, .card-modal, [role='dialog']")) return;
      useBattlePeek.getState().close();
    };
    window.addEventListener("pointerdown", onDown, true);
    return () => window.removeEventListener("pointerdown", onDown, true);
  }, []);

  if (!place) return null;
  const gap = 6;
  const inner = place.width - 16;
  const cardWidth = Math.max(36, Math.min((inner - gap * (cards.length - 1)) / cards.length, (place.height - 30) * (784 / 1064), 150));
  return (
    <motion.section
      className={`battle-peek ${mine ? "is-mine" : "is-theirs"}`}
      aria-label={mine ? t("내 배틀존") : t("상대 배틀존")}
      style={{ left: place.left, top: place.top, width: place.width, "--peek-w": `${cardWidth}px` } as CSSProperties}
      initial={{ opacity: 0, scale: 0.92 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0, scale: 0.95, transition: { duration: 0.15 } }}
      onPointerDown={() => useBattlePeek.getState().pin()}
    >
      <header className="battle-peek-head">
        <span>{mine ? t("내 배틀존") : t("상대 배틀존")}</span>
        <button type="button" className="battle-peek-close" aria-label={t("닫기")} onClick={() => useBattlePeek.getState().close()}>
          ×
        </button>
      </header>
      <div className="battle-peek-cards">
        {cards.map((card, index) => (
          <Card key={card.hidden ? `peek-${index}` : `peek-${card.instance_id}`} card={card} detached {...handlers(card, index)} />
        ))}
      </div>
    </motion.section>
  );
}
