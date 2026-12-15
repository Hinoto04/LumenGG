import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { ZONE_LABELS } from "../labels";
import type { BoardCard, CardRef, LegalAction, PlayEnvelope, Side, ZoneName } from "../protocol";
import { actionSeat, perspective, usePlay, type ActionIndex } from "../store";
import { t } from "../i18n";
import { Card } from "./Card";
import { useCardHandlers } from "./Board";
import { decisionCandidates, movesOnBoard } from "./Decision";

/**
 * 손패가 아닌 영역의 카드로 할 수 있는 행동이 있을 때, 그 카드만 모아 손패 바로 위에 보여 준다(모바일 전용).
 * 세로 화면에서는 배틀 존에 카드가 여러 장이면 넘쳐 잘리고, 루멘·브레이크·사이드는 장 수만 보이므로
 * 배틀 존 카드 재사용이나 루멘에 둔 세트 카드의 콤보 사용처럼 그 카드를 직접 눌러야 하는 순간을 놓치기 쉽다.
 * 여기 카드는 보드의 카드와 같은 동작(누르면 크게 보기·사용, 끌어 놓기)을 한다.
 */

/** 패널에 모을 영역. 손패·리스트는 이미 보드에서 끌어 쓸 수 있고, 패시브·얼티밋은 카드 자체가 보드에 앞면으로 놓인다. */
const TRAY_ZONES = new Set<ZoneName>(["battle", "lumen", "break", "side"]);

interface TrayEntry {
  key: string;
  card: BoardCard;
  ref: CardRef;
}

function resolve(envelope: PlayEnvelope, ref: CardRef): { card: BoardCard; index: number } | null {
  const cards = envelope.state.players[ref.owner]?.zones[ref.zone];
  if (!cards) return null;
  if (ref.instance_id) {
    const index = cards.findIndex((card) => !card.hidden && String(card.instance_id) === String(ref.instance_id));
    if (index >= 0) return { card: cards[index], index };
  }
  const card = cards[ref.index];
  return card ? { card, index: ref.index } : null;
}

function overTray(point: { x: number; y: number }): boolean {
  const rect = document.querySelector(".usable-tray")?.getBoundingClientRect();
  return !!rect && point.x >= rect.left && point.x <= rect.right && point.y >= rect.top && point.y <= rect.bottom;
}

export function usableEntries(envelope: PlayEnvelope): TrayEntry[] {
  const found = new Map<string, TrayEntry>();
  const add = (ref: CardRef) => {
    if (!TRAY_ZONES.has(ref.zone)) return;
    const hit = resolve(envelope, ref);
    if (!hit) return;
    const id = !hit.card.hidden && hit.card.instance_id ? String(hit.card.instance_id) : `${hit.index}`;
    const key = `${ref.owner}:${ref.zone}:${id}`;
    if (!found.has(key)) found.set(key, { key, card: hit.card, ref: { ...ref, index: hit.index } });
  };
  for (const action of envelope.legal_actions) {
    if (action.ui.kind !== "card") continue;
    // 상대 카드에 붙은 행동(대상 지정 등)은 빼고, 이 행동을 하는 자리의 카드만 모은다.
    const seat = actionSeat(envelope, action);
    for (const ref of action.ui.cards) if (ref.owner === seat) add(ref);
  }
  // 보드에서 카드를 눌러 고르는 효과 선택(선택 창에 카드가 따로 나오지 않는 경우)
  const candidates = decisionCandidates(envelope);
  const options = [...candidates.options.values()];
  if (candidates.action && movesOnBoard(options)) for (const option of options) add(option.ui.card!);
  return [...found.values()];
}

export function UsableTray({
  envelope,
  actions,
  onAction,
}: {
  envelope: PlayEnvelope;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const entries = useMemo(() => usableEntries(envelope), [envelope]);
  const { me } = perspective(envelope);
  // 내 체력 줄을 가릴 수 있으므로 접을 수 있다. 쓸 수 있는 카드가 바뀌면 다시 펼친다.
  const signature = entries.map((entry) => entry.key).join("|");
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => setCollapsed(false), [signature]);
  return (
    <AnimatePresence>
      {entries.length > 0 && (
        <motion.div
          key="usable-tray"
          className={`usable-tray ${collapsed ? "is-collapsed" : ""}`}
          aria-label={t("지금 쓸 수 있는 카드")}
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 12, transition: { duration: 0.15 } }}
        >
          <button
            type="button"
            className="usable-tray-title"
            aria-expanded={!collapsed}
            aria-label={`${t("지금 쓸 수 있는 카드")} ${entries.length} · ${collapsed ? t("펼치기") : t("접기")}`}
            onClick={() => setCollapsed(!collapsed)}
          >
            <span>{collapsed ? t("쓸 수 있는 카드") : t("사용")}</span>
            <b>{entries.length}</b>
          </button>
          {!collapsed && (
            <div className="usable-tray-cards">
              {entries.map((entry) => (
                <TrayCard key={entry.key} entry={entry} me={me} actions={actions} onAction={onAction} />
              ))}
            </div>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function TrayCard({
  entry,
  me,
  actions,
  onAction,
}: {
  entry: TrayEntry;
  me: Side;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const handlers = useCardHandlers(entry.ref.owner, entry.ref.zone, actions, onAction);
  const props = handlers(entry.card, entry.ref.index);
  // 패널은 내 필드 위에 떠 있으므로, 패널 안에서 놓으면 그 아래 영역(배틀 존 등)으로 옮기지 않고 끌기를 취소한다.
  const drag = props.dragHandlers;
  const dragHandlers = drag && {
    ...drag,
    end: (point: { x: number; y: number }) => {
      if (overTray(point)) {
        usePlay.getState().setDrag(null);
        return;
      }
      drag.end(point);
    },
  };
  const zone = ZONE_LABELS[entry.ref.zone];
  const label = entry.ref.owner === me ? zone : t("상대 {zone}", { zone });
  return (
    <div className={`usable-tray-item zone-${entry.ref.zone}`}>
      {/* 보드의 같은 카드와 이동 연출·위치 찾기를 섞지 않도록 사본으로 그린다. */}
      <Card card={entry.card} size="mini" detached {...props} dragHandlers={dragHandlers} />
      <span className="usable-tray-zone">{label}</span>
    </div>
  );
}
