import { motion } from "motion/react";
import { t } from "../i18n";
import { triggerLabel } from "../labels";
import type { DecisionOption, PlayEnvelope } from "../protocol";
import { perspective } from "../store";
import { Card } from "./Card";
import { optionCard, orderOptions } from "./Decision";

export interface ReplayAnswer {
  options: DecisionOption[];
  /** 고른 선택지 id. null이면 답이 기록되지 않았다(고르기 전에 게임이 끝남 등). */
  selected: string[] | null;
  timedOut: boolean;
}

/** 답은 다음 장면의 이벤트에 있다. 그 사이에 다른 장면(제한 시간 표시 등)이 끼어도 찾을 수 있게 조금 더 본다. */
const LOOK_AHEAD = 4;

/**
 * 이 장면에서 시점 플레이어가 고르던 선택과 그 답. 고를 것이 없는 장면이나 상대의 선택(내용이 가려짐)이면 null.
 */
export function replayAnswer(frames: PlayEnvelope[], index: number): ReplayAnswer | null {
  const envelope = frames[index];
  const decision = envelope?.pending_decision;
  if (!decision?.id || !decision.options?.length || decision.owner !== perspective(envelope).me) return null;
  for (const frame of frames.slice(index + 1, index + 1 + LOOK_AHEAD)) {
    for (const event of frame.events ?? []) {
      if (event.type !== "decision_resolved" || event.payload?.decision_id !== decision.id) continue;
      return {
        options: decision.options,
        selected: ((event.payload.selected as unknown[] | undefined) ?? []).map(String),
        timedOut: !!event.payload.timed_out,
      };
    }
  }
  return { options: decision.options, selected: null, timedOut: false };
}

/** 리플레이: 플레이어에게 떴던 선택과 고른 답을 보여 준다. 조작할 수 없고 보드의 클릭도 막지 않는다. */
export function ReplayChoice({ envelope, answer }: { envelope: PlayEnvelope; answer: ReplayAnswer }) {
  const decision = envelope.pending_decision;
  if (!decision) return null;
  const { options, selected, timedOut } = answer;
  const labels = options.filter((option) => selected?.includes(option.id)).map((option) => option.label || option.id);
  const nothing = decision.kind === "effect_order" ? t("발동하지 않음") : t("없음");
  const triggers =
    decision.kind === "effect_order" || decision.kind === "optional_effect"
      ? [...new Set(options.map((option) => triggerLabel(option)).filter(Boolean))]
      : [];
  return (
    <motion.section
      className="replay-choice"
      aria-label={t("플레이어의 선택")}
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, delay: 0.1 }}
    >
      <p className="replay-choice-head">
        <span className="replay-tag">{t("플레이어의 선택")}</span>
        {triggers.map((label) => (
          <span key={label} className="decision-trigger-chip">
            {label}
          </span>
        ))}
      </p>
      <strong className="replay-choice-prompt">{decision.prompt}</strong>
      <div className="replay-choice-options">
        {orderOptions(options).map((option) => {
          const card = optionCard(envelope, option);
          return (
            <div key={option.id} className={`replay-choice-option ${selected?.includes(option.id) ? "is-picked" : ""}`}>
              {card && <Card card={card} size="mini" detached />}
              <span>{option.label || option.id}</span>
            </div>
          );
        })}
      </div>
      {selected && (
        <p className="replay-choice-answer">
          {t("선택 · {labels}", { labels: labels.join(", ") || nothing })}
          {timedOut && <em> {t("(시간 초과)")}</em>}
        </p>
      )}
    </motion.section>
  );
}
