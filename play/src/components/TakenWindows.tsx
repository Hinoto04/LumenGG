import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { create } from "zustand";
import { requestCards, useCatalog } from "../catalog";
import { t } from "../i18n";
import { useLive } from "../net/live";
import type { GameEvent, PlayEnvelope, Side } from "../protocol";
import { perspective } from "../store";
import { takenGroups, type TakenGroup } from "../takenCards";
import { LogCardThumb } from "./LogPanel";
import { setTakenHidden, setTakenPresent, usePanels } from "./PanelToggle";
import { useCompact } from "./Selection";

/** 리플레이는 게임 전체 이벤트를 여기에 넣는다(실제 대전은 useLive의 기록을 쓴다). */
export const useReplayEvents = create<{ events: GameEvent[] | null }>(() => ({ events: null }));

/**
 * 상대가 겟 페이즈나 효과로 손패에 가져간 카드를 원인마다 작은 창으로 보여 준다(takenCards.ts).
 * - 왼쪽 위에 원인(겟 페이즈·카드명), 오른쪽 위에 닫기. 닫지 않아도 다음 턴 리커버리 페이즈에 사라진다.
 * - PC는 눈 버튼·Tab(PanelToggle)으로 다른 창과 함께 숨기고 보인다. 그 버튼이 없는 좁은 화면은 접기 버튼이 따로 있다.
 * - 숨긴 동안 상대가 또 가져가면 다시 보인다.
 * 보드 조작을 막지 않도록 창이 없는 자리는 누를 수 있다.
 */
export function TakenWindows({ envelope }: { envelope: PlayEnvelope }) {
  const live = useLive((s) => s.events);
  const replay = useReplayEvents((s) => s.events);
  const events = replay ?? (live.length ? live : (envelope.events ?? []));
  const compact = useCompact();
  const hidden = usePanels((s) => s.takenHidden);
  const [closed, setClosed] = useState<Record<number, number>>({});
  const viewer = envelope.role !== "p1" && envelope.role !== "p2";
  const { opp } = perspective(envelope);

  const groups = useMemo(() => {
    const sides: Side[] = viewer ? ["p1", "p2"] : [opp];
    // 새로 가져간 것이 앞에 온다.
    return takenGroups(events, sides, envelope.event_count, closed).reverse();
  }, [events, envelope.event_count, closed, viewer, opp]);

  const latest = Math.max(0, ...groups.flatMap((group) => group.cards.map((card) => card.seq)));
  const seen = useRef(0);
  useEffect(() => {
    if (latest > seen.current) setTakenHidden(false);
    seen.current = latest;
  }, [latest]);

  const present = groups.length > 0;
  useEffect(() => setTakenPresent(present), [present]);
  useEffect(() => () => setTakenPresent(false), []);

  // 원인 카드의 이름도 화면 언어로 보이게 받아 둔다(가져간 카드는 LogCardThumb가 받는다).
  useEffect(() => {
    requestCards(groups.map((group) => (group.cause.kind === "card" ? group.cause.card_id : null)));
  }, [groups]);

  const close = (group: TakenGroup) => setClosed((current) => ({ ...current, [group.id]: group.cards[group.cards.length - 1].seq }));

  if (compact && hidden && present) {
    return (
      <button type="button" className="taken-tab" onClick={() => setTakenHidden(false)}>
        {t("가져간 카드")} {groups.reduce((sum, group) => sum + group.cards.length, 0)}
      </button>
    );
  }
  return (
    <div className="taken-windows" aria-live="polite">
      {compact && present && (
        <button type="button" className="taken-fold" onClick={() => setTakenHidden(true)}>
          {t("접기")}
        </button>
      )}
      <AnimatePresence>
        {!hidden &&
          groups.map((group) => (
            <TakenWindow key={group.id} group={group} who={viewer ? String(envelope.state.players[group.side].name ?? "") : ""} onClose={() => close(group)} />
          ))}
      </AnimatePresence>
    </div>
  );
}

function TakenWindow({ group, who, onClose }: { group: TakenGroup; who: string; onClose: () => void }) {
  const { cause } = group;
  const catalogName = useCatalog((s) => (cause.kind === "card" && cause.card_id != null ? s.cards[String(cause.card_id)]?.name : undefined));
  const title =
    cause.kind === "get"
      ? t("겟 페이즈")
      : cause.kind === "card"
        ? String(catalogName ?? cause.name) || t("카드 효과")
        : cause.reason === "battle_cleanup"
          ? t("배틀 정리")
          : t("카드 효과");
  const label = who ? `${who} · ${title}` : title;
  return (
    <motion.section
      className="taken-window"
      aria-label={t("상대가 가져간 카드 · {cause}", { cause: label })}
      initial={{ opacity: 0, x: -24 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -24 }}
      transition={{ type: "spring", stiffness: 420, damping: 36 }}
    >
      <header>
        <strong title={label}>{label}</strong>
        <button type="button" className="taken-close" aria-label={t("닫기")} onClick={onClose}>
          ×
        </button>
      </header>
      <div className="taken-cards">
        {group.cards.map((card) => (
          <LogCardThumb key={card.seq} card={{ ...card, owner: group.side }} seq={card.seq} index={0} />
        ))}
      </div>
    </motion.section>
  );
}
