import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, type CSSProperties } from "react";
import { ZONE_LABELS } from "../labels";
import { isStateCounterToken, type LegalAction, type PlayEnvelope, type Side, type ZoneName } from "../protocol";
import { actionSeat, cardActions, perspective, usePlay, type ActionIndex } from "../store";
import { zoneEntries } from "../counterTokens";
import { Card } from "./Card";
import { useCardHandlers } from "./Board";
import { decisionCandidates, movesOnBoard, optionForCard } from "./Decision";
import { t, cardCount } from "../i18n";
import { isManual, isPractice } from "../net/live";
import { OUTSIDE_ZONE, outsideAvailable, type DropZone } from "../dragMoves";
import { OutsideDockSection } from "./OutsidePile";
import { setDockPresent, usePanels } from "./PanelToggle";

/** 장 수만 보이는 더미 */
const DOCK_ZONES = new Set<ZoneName>(["lumen", "break", "ultimate", "side"]);
/**
 * 수동 모드·훈련장에서 이 더미를 눌러 패널로 펼쳐 둘 수 있는지. 펼친 패널의 카드는 끌어서 바로 옮긴다
 * (목록 시트의 카드는 끌 수 없다). 훈련장은 상대 더미도 옮긴다.
 */
export function pileMovable(envelope: PlayEnvelope, owner: Side, zone: ZoneName): boolean {
  if (!isManual(envelope) || !envelope.can_control || envelope.role === "viewer" || !DOCK_ZONES.has(zone)) return false;
  return owner === perspective(envelope).me || isPractice(envelope);
}

/** 끄는 동안에만 펼칠 때, 도착 더미가 이보다 많으면(수동 모드) 펼치지 않는다 */
const MAX_DRAG_DOCKS = 2;

interface DockZone {
  owner: Side;
  /** 훈련장의 게임 바깥(OUTSIDE_ZONE)은 펼쳐 둔 패널로만 온다 */
  zone: DropZone;
  role: "from" | "to";
  /** 수동 모드에서 더미를 눌러 펼쳐 둔 패널(× 로 닫는다) */
  pinned?: boolean;
}

/**
 * 카드를 더미(루멘·브레이크·얼티밋·사이드)로 옮기거나 더미에서 꺼내야 할 때 그 더미의 카드를 펼쳐 보여 준다.
 * 펼친 패널도 그 영역의 놓을 자리다(더미 버튼에 놓아도 된다).
 * - 카드 옮기기 선택 중에는 계속, 그 밖에는 카드를 끄는 동안 도착 더미가 있을 때만 펼친다.
 * - PC는 왼쪽 빈 곳(위아래로), 모바일은 상대 필드 아래쪽(좌우로)에 더미마다 같은 크기의 패널을 따로 놓는다.
 *   From/To 테두리와 이름표가 겹치지 않게 패널 사이를 띄운다. "가리기"로 접을 수 있다.
 */
export function ZoneDock({
  envelope,
  actions,
  onAction,
}: {
  envelope: PlayEnvelope;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const drag = usePlay((s) => s.drag);
  const hidden = usePlay((s) => s.dockHidden);
  const setHidden = usePlay((s) => s.setDockHidden);
  // Tab·눈 버튼으로 한꺼번에 숨긴 동안에는 "펼치기" 탭도 가린다(PanelToggle).
  const allHidden = usePanels((s) => s.allHidden);
  const pinnedPiles = usePlay((s) => s.pinnedPiles);
  const { me } = perspective(envelope);

  const decision = useMemo(() => {
    const candidates = decisionCandidates(envelope);
    const options = [...candidates.options.values()];
    if (!candidates.action || !movesOnBoard(options)) return null;
    return { id: String(envelope.pending_decision?.id ?? candidates.action.action_id), options };
  }, [envelope]);

  // 새 선택이 오면 다시 펼친다.
  const decisionId = decision?.id;
  useEffect(() => {
    if (decisionId) setHidden(false);
  }, [decisionId, setHidden]);

  const zones = useMemo(() => {
    const found = new Map<string, DockZone>();
    const add = (owner: Side, zone: DropZone, role: DockZone["role"], pinned = false) => {
      if (DOCK_ZONES.has(zone as ZoneName) && !found.has(`${owner}:${zone}`)) found.set(`${owner}:${zone}`, { owner, zone, role, pinned });
    };
    for (const key of pinnedPiles) {
      const [owner, zone] = key.split(":") as [Side, DropZone];
      if (zone === OUTSIDE_ZONE) {
        if (outsideAvailable(envelope)) found.set(key, { owner, zone, role: "from", pinned: true });
      } else if (pileMovable(envelope, owner, zone)) add(owner, zone, "from", true);
    }
    for (const option of decision?.options ?? []) {
      const card = option.ui.card!;
      add(card.owner, card.zone, "from");
      add(card.owner, option.ui.to_zone!, "to");
    }
    // 더미 안의 카드로 쓸 수 있는 행동(예: 린 크라우칭 스타트로 브레이크 존에서 캐치)이 있으면
    // 그 더미를 출발 패널로 펼쳐 끌어 쓸 수 있게 한다.
    for (const action of envelope.legal_actions) {
      if (action.ui.kind !== "card") continue;
      for (const ref of action.ui.cards) if (ref.owner === actionSeat(envelope, action) && ref.zone !== "ultimate") add(ref.owner, ref.zone, "from");
    }
    if (drag?.active) {
      const piles = drag.targets.filter((target) => DOCK_ZONES.has(target.zone as ZoneName));
      if (piles.length <= MAX_DRAG_DOCKS) piles.forEach((target) => add(target.owner, target.zone, "to"));
    }
    return [...found.values()];
  }, [decision, drag, envelope, me, pinnedPiles]);

  // 카드 정보 패널이 더미 패널과 겹치지 않게 펼친 더미가 있는지 알린다.
  const present = zones.length > 0;
  useEffect(() => {
    setDockPresent(present);
  }, [present]);
  useEffect(() => () => setDockPresent(false), []);

  const label = (zone: DropZone) => (zone === OUTSIDE_ZONE ? t("게임 바깥") : ZONE_LABELS[zone]);
  const title = (zone: DockZone) =>
    zone.owner === me ? t("내 {zone}", { zone: label(zone.zone) }) : t("상대 {zone}", { zone: label(zone.zone) });

  return (
    <AnimatePresence>
      {zones.length > 0 && hidden && !allHidden && (
        <motion.button
          key="dock-tab"
          type="button"
          className="zone-dock-tab"
          initial={{ opacity: 0, x: -20 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0 }}
          onClick={() => setHidden(false)}
        >
          {t("펼치기")} · {zones.map(title).join(", ")}
        </motion.button>
      )}
      {zones.length > 0 && !hidden && (
        <motion.aside
          key="dock"
          className={`zone-dock ${drag?.active ? "is-dragging" : ""}`}
          // 더미마다 따로 같은 크기의 패널(겹치지 않게)
          style={{ "--docks": zones.length } as CSSProperties}
          aria-label={t("펼친 더미")}
          initial={{ opacity: 0, x: -24 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -24 }}
          transition={{ type: "spring", stiffness: 420, damping: 36 }}
        >
          <header className="zone-dock-head">
            <span>{t("더미 펼쳐 보기")}</span>
            <button type="button" className="btn-ghost" onClick={() => setHidden(true)}>
              {t("가리기")}
            </button>
          </header>
          {zones.map((zone) =>
            zone.zone === OUTSIDE_ZONE ? (
              <OutsideDockSection key={`${zone.owner}:${zone.zone}`} envelope={envelope} side={zone.owner} title={title(zone)} />
            ) : (
              <DockSection
                key={`${zone.owner}:${zone.zone}`}
                zone={zone as DockZone & { zone: ZoneName }}
                title={title(zone)}
                envelope={envelope}
                actions={actions}
                onAction={onAction}
              />
            ),
          )}
        </motion.aside>
      )}
    </AnimatePresence>
  );
}

function DockSection({
  zone,
  title,
  envelope,
  actions,
  onAction,
}: {
  zone: DockZone & { zone: ZoneName };
  title: string;
  envelope: PlayEnvelope;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const handlers = useCardHandlers(zone.owner, zone.zone, actions, onAction);
  const togglePinned = usePlay((s) => s.togglePinnedPile);
  const cards = envelope.state.players[zone.owner].zones[zone.zone];
  const candidates = decisionCandidates(envelope);
  const entries = zoneEntries(cards, (card, index) => {
    const ref = { owner: zone.owner, zone: zone.zone, index };
    return cardActions(actions, ref, card).length > 0 || !!optionForCard(candidates, ref, card);
  });
  const shown = cards.filter((card) => !isStateCounterToken(card)).length;
  return (
    <section className={`zone-dock-section is-${zone.role}`} data-drop-owner={zone.owner} data-drop-zone={zone.zone}>
      <h3>
        {title} <span className="muted">{cardCount(shown)}</span>
        {zone.pinned && (
          <button
            type="button"
            className="zone-dock-close"
            aria-label={t("{zone} 접기", { zone: title })}
            onClick={() => togglePinned(zone.owner, zone.zone)}
          >
            ×
          </button>
        )}
      </h3>
      <div className="zone-dock-cards">
        {entries.map(({ card, index, stacked }) => {
          const view = (
            <Card
              key={card.hidden ? `dock-${zone.owner}-${zone.zone}-${index}` : String(card.instance_id)}
              card={card}
              size="mini"
              {...handlers(card, index)}
            />
          );
          return stacked ? (
            <span key={`stack-${index}`} className="counter-stack" data-count={`×${stacked}`}>
              {view}
            </span>
          ) : (
            view
          );
        })}
        {!cards.length && (
          <span className="zone-dock-empty">{zone.role === "to" || zone.pinned ? t("여기에 놓으세요") : t("비어 있음")}</span>
        )}
      </div>
    </section>
  );
}
