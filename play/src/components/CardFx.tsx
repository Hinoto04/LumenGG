import { AnimatePresence, motion } from "motion/react";
import type { CSSProperties, ReactNode } from "react";
import { useFx, type ComboMeter, type CutIn } from "../anim/fx";
import { backdropUrl } from "../backdrops";
import { Card } from "./Card";

/** 화면 전체 카드 연출(얼티밋 컷인·밤의 장막·이단처형·라스트 워드)과 콤보 미터 */
export function CardFxLayer() {
  const cutin = useFx((s) => s.cutin);
  const combo = useFx((s) => s.combo);
  return (
    <>
      <AnimatePresence>{cutin && <CutInView key={cutin.id} cutin={cutin} />}</AnimatePresence>
      <AnimatePresence>{combo && <ComboMeterView key={combo.id} combo={combo} />}</AnimatePresence>
    </>
  );
}

function CutInView({ cutin }: { cutin: CutIn }) {
  const style = { "--cut-color": cutin.color || (cutin.mine ? "#e0b45b" : "#d96969") } as CSSProperties;
  const className = `fx-cutin kind-${cutin.kind} ${cutin.mine ? "is-mine" : "is-theirs"}`;
  return (
    <motion.div
      className={className}
      style={style}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, transition: { duration: 0.3 } }}
      transition={{ duration: 0.15 }}
    >
      {cutin.image && <img className="fx-cutin-image" src={backdropUrl(cutin.image)} alt="" draggable={false} />}
      {cutin.kind === "ultimate" && <UltimateBand cutin={cutin} />}
      {cutin.kind === "night_veil" && <NightVeil cutin={cutin} />}
      {cutin.kind === "execution" && <Execution cutin={cutin} />}
      {cutin.kind === "last_word" && <LastWord cutin={cutin} />}
      {cutin.kind === "combo_start" && <ComboStartBand cutin={cutin} />}
      {cutin.kind === "combo_end" && <ComboEndBand cutin={cutin} />}
      {cutin.kind === "custom" && <CustomBand cutin={cutin} />}
    </motion.div>
  );
}

function Title({ cutin, delay = 0.12 }: { cutin: CutIn; delay?: number }) {
  return (
    <motion.div
      className="fx-cutin-title"
      initial={{ opacity: 0, x: cutin.mine ? -60 : 60 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ delay, type: "spring", stiffness: 380, damping: 28 }}
    >
      {cutin.sub && <span>{cutin.sub}</span>}
      <strong>{cutin.title}</strong>
    </motion.div>
  );
}

/**
 * 비스듬한 띠. 화면보다 훨씬 길게 그려 양 끝이 화면 밖으로 넘어가고,
 * 띠 바탕에는 word(ULTIMATE, COMBO)가 큰 외곽선 글자로 반복해서 흐른다.
 */
function Band({ cutin, word, children }: { cutin: CutIn; word: string; children: ReactNode }) {
  const words = Array.from({ length: 14 }, () => word).join("  ");
  return (
    <div className="fx-band">
      <div className="fx-band-bar">
        <div className="fx-band-word" aria-hidden>
          <span>{words}</span>
          <span>{words}</span>
        </div>
        <span className="fx-cutin-streaks" aria-hidden />
      </div>
      <div className={`fx-band-content ${cutin.mine ? "" : "is-reverse"}`}>{children}</div>
    </div>
  );
}

function BandTitle({ cutin, delay = 0.12 }: { cutin: CutIn; delay?: number }) {
  return (
    <motion.div
      className="fx-band-title"
      initial={{ opacity: 0, x: cutin.mine ? -60 : 60 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ delay, type: "spring", stiffness: 380, damping: 28 }}
    >
      <strong>{cutin.title}</strong>
      {cutin.sub && <span>{cutin.sub}</span>}
    </motion.div>
  );
}

/** 얼티밋: 띠가 화면을 가로지르고, 카드가 띠를 타고 들어와 멈춘다. */
function UltimateBand({ cutin }: { cutin: CutIn }) {
  return (
    <Band cutin={cutin} word="ULTIMATE">
      {cutin.card && (
        <motion.div
          className="fx-cutin-card"
          initial={{ x: cutin.mine ? -240 : 240, rotate: cutin.mine ? -8 : 8, scale: 0.8 }}
          animate={{ x: 0, rotate: cutin.mine ? -3 : 3, scale: 1 }}
          transition={{ delay: 0.08, type: "spring", stiffness: 300, damping: 24 }}
        >
          <Card card={cutin.card} size="large" detached />
          <span className="fx-activation-shine" aria-hidden />
        </motion.div>
      )}
      <BandTitle cutin={cutin} />
    </Band>
  );
}

/** 연출 묶음의 cutin 단계: 띠 위에 그림(또는 카드)과 제목 */
function CustomBand({ cutin }: { cutin: CutIn }) {
  return (
    <Band cutin={cutin} word={(cutin.word || cutin.title || "").toUpperCase()}>
      {cutin.picture ? (
        <motion.img
          className="fx-cutin-picture"
          src={cutin.picture}
          alt=""
          draggable={false}
          initial={{ x: cutin.mine ? -280 : 280, opacity: 0, scale: 0.9 }}
          animate={{ x: 0, opacity: 1, scale: 1 }}
          transition={{ delay: 0.06, type: "spring", stiffness: 300, damping: 24 }}
        />
      ) : (
        cutin.card && (
          <motion.div
            className="fx-cutin-card"
            initial={{ x: cutin.mine ? -240 : 240, rotate: cutin.mine ? -8 : 8, scale: 0.8 }}
            animate={{ x: 0, rotate: cutin.mine ? -3 : 3, scale: 1 }}
            transition={{ delay: 0.08, type: "spring", stiffness: 300, damping: 24 }}
          >
            <Card card={cutin.card} size="large" detached />
            <span className="fx-activation-shine" aria-hidden />
          </motion.div>
        )
      )}
      <BandTitle cutin={cutin} />
    </Band>
  );
}

/** 콤보 시작: 같은 띠 위에 "COMBO!"가 크게 박힌다. */
function ComboStartBand({ cutin }: { cutin: CutIn }) {
  return (
    <Band cutin={cutin} word="COMBO">
      <motion.strong
        className="fx-band-shout"
        initial={{ scale: 2.2, opacity: 0, filter: "blur(6px)" }}
        animate={{ scale: 1, opacity: 1, filter: "blur(0px)" }}
        transition={{ delay: 0.1, type: "spring", stiffness: 420, damping: 20 }}
      >
        {cutin.title}
      </motion.strong>
    </Band>
  );
}

/** 콤보 종료: 쓴 카드를 시작 카드부터 띠 위에 한 줄로 늘어놓고 횟수·합계를 적는다. */
function ComboEndBand({ cutin }: { cutin: CutIn }) {
  const cards = cutin.cards ?? [];
  return (
    <Band cutin={cutin} word="COMBO">
      <div className="fx-combo-row" style={{ "--n": Math.max(1, cards.length) } as CSSProperties}>
        {cards.map((card, index) => (
          <motion.div
            key={card.instance_id}
            className="fx-combo-card"
            initial={{ opacity: 0, y: 40, scale: 0.7 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ delay: 0.15 + index * 0.09, type: "spring", stiffness: 380, damping: 24 }}
          >
            <Card card={card} size="large" detached />
          </motion.div>
        ))}
      </div>
      <BandTitle cutin={cutin} delay={0.2 + cards.length * 0.09} />
    </Band>
  );
}

/** 밤의 장막: 위에서 밤이 내려와 화면을 덮고, 별이 꺼지며 이름이 떠오른다. */
function NightVeil({ cutin }: { cutin: CutIn }) {
  return (
    <>
      <motion.div
        className="fx-night"
        initial={{ y: "-100%" }}
        animate={{ y: "0%" }}
        transition={{ duration: 0.7, ease: [0.4, 0, 0.2, 1] }}
      />
      <div className="fx-night-stars" aria-hidden>
        {Array.from({ length: 14 }, (_, index) => (
          <i key={index} style={{ left: `${(index * 37) % 100}%`, top: `${(index * 53) % 70 + 8}%`, animationDelay: `${0.3 + (index % 5) * 0.12}s` }} />
        ))}
      </div>
      <Title cutin={cutin} delay={0.55} />
    </>
  );
}

/** 이단처형: 초승달 참격이 화면을 가르고 붉게 번쩍인다. */
function Execution({ cutin }: { cutin: CutIn }) {
  return (
    <>
      <span className="fx-flash tone-crimson" aria-hidden />
      <svg className={`fx-slash ${cutin.mine ? "" : "is-flipped"}`} viewBox="0 0 1000 600" preserveAspectRatio="none" aria-hidden>
        <path className="fx-slash-glow" d="M 80 520 Q 420 40 940 90" />
        <path className="fx-slash-core" d="M 80 520 Q 420 40 940 90" />
      </svg>
      <Title cutin={cutin} delay={0.25} />
    </>
  );
}

/** 라스트 워드: 하얗게 번쩍이며 장갑 조각이 사방으로 터져 나간다. */
function LastWord({ cutin }: { cutin: CutIn }) {
  return (
    <>
      <span className="fx-flash tone-white" aria-hidden />
      <div className="fx-shards" aria-hidden>
        {Array.from({ length: 16 }, (_, index) => {
          const angle = (index / 16) * Math.PI * 2 + (index % 3) * 0.2;
          const distance = 34 + (index % 4) * 9;
          return (
            <i
              key={index}
              style={
                {
                  "--dx": `${Math.cos(angle) * distance}vw`,
                  "--dy": `${Math.sin(angle) * distance}vh`,
                  "--rot": `${(index * 73) % 360}deg`,
                } as CSSProperties
              }
            />
          );
        })}
      </div>
      <Title cutin={cutin} delay={0.3} />
    </>
  );
}

/** 콤보 중 쌓이는 횟수·데미지. 기술이 이어질 때마다 숫자가 튀어 오른다(끝나면 종료 띠가 이어받는다). */
function ComboMeterView({ combo }: { combo: ComboMeter }) {
  if (combo.count <= combo.base) return null;
  return (
    <motion.div
      className={`fx-combo ${combo.mine ? "is-mine" : "is-theirs"}`}
      initial={{ opacity: 0, x: 40 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 30, transition: { duration: 0.2 } }}
    >
      <motion.b
        key={combo.count}
        initial={{ scale: 1.9, opacity: 0.4 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ type: "spring", stiffness: 520, damping: 18 }}
      >
        {combo.count}
      </motion.b>
      <span className="fx-combo-label">COMBO</span>
      <motion.span key={combo.damage} className="fx-combo-damage" initial={{ y: -6, opacity: 0 }} animate={{ y: 0, opacity: 1 }}>
        +{combo.damage}
      </motion.span>
    </motion.div>
  );
}
