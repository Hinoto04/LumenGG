import { AnimatePresence, motion } from "motion/react";
import { closeReveal, useFx } from "../anim/fx";
import type { Side } from "../protocol";
import { showCardInfo } from "../store";
import { Card } from "./Card";
import { t, cardCount } from "../i18n";

/**
 * 효과로 손패 여러 장이 한꺼번에 공개될 때(샤프 마인드 등) 시작 패 확인처럼 한 창에 모아 보여 준다.
 * 확인을 누르거나 잠시 뒤 저절로 닫히면 재생기가 다음 이벤트로 넘어간다.
 */
export function RevealPanel({ me }: { me: Side }) {
  const reveal = useFx((s) => s.reveal);
  return (
    <AnimatePresence>
      {reveal && (
        <motion.div
          key={reveal.id}
          className="opening-review-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <motion.section
            className="opening-review reveal-panel"
            role="dialog"
            aria-label={t("공개된 손패")}
            initial={{ y: 24, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 24, opacity: 0 }}
          >
            {reveal.groups.map((group) => (
              <div key={group.side} className="reveal-group">
                <header>
                  <h2>{group.side === me ? t("상대에게 공개된 내 손패") : t("공개된 상대 손패")}</h2>
                  <span className="muted">
                    {cardCount(group.cards.length)} · {t("카드를 누르면 자세히 볼 수 있습니다")}
                  </span>
                </header>
                <div className="opening-review-cards">
                  {group.cards.map((card, index) => (
                    <Card
                      key={card.instance_id}
                      card={card}
                      size="board"
                      detached
                      onClick={() =>
                        showCardInfo({
                          card,
                          ref: { owner: group.side, zone: "hand", index, instance_id: card.instance_id },
                        })
                      }
                    />
                  ))}
                </div>
              </div>
            ))}
            <footer>
              <button type="button" className="btn-primary" onClick={closeReveal}>
                {t("확인")}
              </button>
            </footer>
          </motion.section>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
