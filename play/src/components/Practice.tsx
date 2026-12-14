import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useCardView } from "../catalog";
import { ZONE_LABELS } from "../labels";
import { sendManual, sendPractice, useLive } from "../net/live";
import type { BoardCard, PlayEnvelope, Side, VisibleCard, ZoneName } from "../protocol";
import { perspective, usePlay } from "../store";
import { t } from "../i18n";

/**
 * 연습장(battlelog/play_practice.py): 한 사람이 양쪽 카드를 조작해 자동 판정을 시험한다.
 * - 배치: 수동 모드. 카드를 끌어 옮기거나 "카드 배치" 표에서 영역을 고른다. HP·FP는 이름표를 눌러 바꾼다.
 * - 판정: 양쪽 배틀 존에 기술이 1장씩이면 배틀 페이즈부터 자동 판정. 양쪽 행동(캐치·콤보·유발 효과)을
 *   이 화면에서 모두 고른다(상대 자리의 행동은 "상대 ·"가 붙는다).
 */

/** 배치할 수 있는 영역(캐릭터·패시브 존은 옮기지 않는다) */
const ARRANGE_ZONES: ZoneName[] = ["hand", "battle", "side", "list", "lumen", "break", "ultimate"];

function sideName(envelope: PlayEnvelope, side: Side): string {
  const { me } = perspective(envelope);
  const player = envelope.state.players[side];
  const who = side === me ? t("나") : t("상대");
  return `${who} · ${String(player.character?.name ?? player.name ?? side.toUpperCase())}`;
}

/** 대전판 위 연습장 조작 줄. 배치 중에는 수동 대전 도구 자리(ManualDock)를 대신한다. */
export function PracticeDock({ envelope }: { envelope: PlayEnvelope }) {
  const [sheet, setSheet] = useState(false);
  const [priority, setPriority] = useState<Side>("p1");
  const busy = useLive((s) => s.busy);
  const practice = envelope.practice;
  if (!practice?.enabled || envelope.role === "viewer") return null;
  const arranging = practice.stage === "arrange";
  return (
    <>
      <div className="practice-dock" role="toolbar" aria-label={t("연습장")}>
        <span className="practice-tag">{arranging ? t("연습장 · 배치") : t("연습장 · 자동 판정")}</span>
        {arranging ? (
          <>
            <button type="button" className="btn-secondary" onClick={() => setSheet(true)}>
              {t("카드 배치")}
            </button>
            <label className="practice-priority">
              {t("우선권")}
              <select value={priority} onChange={(event) => setPriority(event.target.value as Side)}>
                {(["p1", "p2"] as Side[]).map((side) => (
                  <option key={side} value={side}>
                    {sideName(envelope, side)}
                  </option>
                ))}
              </select>
            </label>
            {practice.has_arrangement && (
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => sendPractice({ type: "practice_arrange", restore: true })}>
                {t("판정 전 배치로")}
              </button>
            )}
            <button
              type="button"
              className="btn-primary"
              disabled={busy || !practice.can_start}
              title={practice.start_issues.join("\n")}
              onClick={() => sendPractice({ type: "practice_start", priority_player: priority })}
            >
              {t("자동 판정 시작")}
            </button>
          </>
        ) : (
          <>
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => sendPractice({ type: "practice_arrange", restore: false })}>
              {t("지금 상태로 배치")}
            </button>
            {practice.has_arrangement && (
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => sendPractice({ type: "practice_arrange", restore: true })}>
                {t("판정 전 배치로")}
              </button>
            )}
          </>
        )}
        {arranging && !practice.can_start && practice.start_issues.length > 0 && (
          <p className="practice-issues" role="status">
            {practice.start_issues.join(" ")}
          </p>
        )}
      </div>
      <ArrangeSheet envelope={envelope} open={sheet && arranging} onClose={() => setSheet(false)} />
    </>
  );
}

/** 양쪽 카드를 영역별로 늘어놓고, 카드마다 옮길 영역을 고른다. */
function ArrangeSheet({ envelope, open, onClose }: { envelope: PlayEnvelope; open: boolean; onClose: () => void }) {
  const { me, opp } = perspective(envelope);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div
            className="zone-sheet practice-sheet"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 380, damping: 36 }}
            onClick={(event) => event.stopPropagation()}
          >
            <header>
              <h2>{t("카드 배치")}</h2>
              <button type="button" className="btn-ghost" onClick={onClose}>
                {t("닫기")}
              </button>
            </header>
            <p className="muted">{t("카드마다 놓을 영역을 고르세요. 양쪽 배틀 존에 기술이 1장씩 있으면 자동 판정을 시작할 수 있습니다.")}</p>
            <div className="practice-columns">
              {[me, opp].map((side) => (
                <section key={side} className="practice-side" aria-label={sideName(envelope, side)}>
                  <h3>{sideName(envelope, side)}</h3>
                  {ARRANGE_ZONES.map((zone) => {
                    const cards = envelope.state.players[side].zones[zone] ?? [];
                    return (
                      <div key={zone} className="practice-zone">
                        <h4>
                          {ZONE_LABELS[zone]} <span className="muted">{cards.length}</span>
                        </h4>
                        {cards.map((card, index) => (
                          <ArrangeRow key={card.hidden ? `${side}-${zone}-${index}` : String(card.instance_id)} card={card} side={side} zone={zone} />
                        ))}
                      </div>
                    );
                  })}
                </section>
              ))}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function ArrangeRow({ card, side, zone }: { card: BoardCard; side: Side; zone: ZoneName }) {
  const view = useCardView(card);
  if (card.hidden) return null;
  const visible = card as VisibleCard;
  const name = String(view?.name ?? visible.name ?? visible.instance_id);
  const type = view?.type ? String(view.type) : "";
  return (
    <div className="practice-row">
      <button
        type="button"
        className="practice-card-name"
        onClick={() => usePlay.setState({ peek: { card, ref: { owner: side, zone, index: 0, instance_id: visible.instance_id } } })}
        title={t("카드 정보")}
      >
        {name}
        {type && <span className="muted"> · {type}</span>}
      </button>
      <select
        aria-label={t("{card} 영역", { card: name })}
        value={zone}
        onChange={(event) =>
          sendManual("move_card", { card_instance_id: visible.instance_id, to_zone: event.target.value, to_player: side })
        }
      >
        {ARRANGE_ZONES.map((target) => (
          <option key={target} value={target}>
            {ZONE_LABELS[target]}
          </option>
        ))}
      </select>
    </div>
  );
}
