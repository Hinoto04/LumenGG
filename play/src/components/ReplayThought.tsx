import { useMemo } from "react";
import { t } from "../i18n";
import { useCatalog } from "../catalog";
import type { VisibleCard } from "../protocol";
import { showCardInfo } from "../store";
import { Card } from "./Card";

/** AI가 한 수를 고를 때 견준 선택지 하나(서버 battlelog/game/ai_thought.py) */
interface ThoughtOption {
  type?: string;
  /** 카드 코드. 카드를 고르는 선택이 아니면 없고 label이 있다. */
  codes?: string[];
  label?: string;
  /** 고를 확률(0~1) */
  p: number;
  /** 그 수를 둬 봤을 때의 예상 승률(0~1). 재지 않았으면 없다. */
  win?: number;
  picked?: boolean;
  /** 상대가 반드시 이기는 카드를 남기는 수라 고르기 전에 뺐다. */
  out?: boolean;
}

export interface Thought {
  kind: "ready" | "get" | "discard" | "catch" | "combo" | "decision" | "other";
  /** mix: 적힌 확률대로 뽑는다. best: 가장 높은 것을 고른다. plan: 콤보 계획 */
  how: "mix" | "best" | "plan";
  options?: ThoughtOption[];
  prompt?: string;
  /** 상대가 낼 카드의 예측 */
  rival?: { code: string; p: number }[];
  damage?: number;
  route?: string[];
  more?: number;
  side: "p1" | "p2";
  turn: number;
  by: "client" | "server";
  ms?: number;
  /** 붙여 본 상대 카드 수, 둬 본 배틀 수 */
  cols?: number;
  cells?: number;
}

type ThoughtCards = Record<string, { card_id: number; name: string }>;

export interface ReplayThoughts {
  /** 장면 번호(0부터) → 그 장면에 이른 판단들 */
  thoughts: Record<string, Thought[]>;
  cards: ThoughtCards;
}

const TITLES: Record<Thought["kind"], string> = {
  ready: t("레디할 카드"),
  get: t("겟할 카드"),
  discard: t("버릴 카드"),
  catch: t("캐치"),
  combo: t("콤보"),
  decision: t("선택"),
  other: t("행동"),
};

const ACTIONS: Record<string, string> = {
  none: t("고르지 않음"),
  pass_phase: t("넘기기"),
  decline_catch: t("캐치하지 않음"),
  end_combo: t("콤보 종료"),
};

/** 1% 미만도 0%와 구별한다. */
function percent(value: number): string {
  if (value > 0 && value < 0.01) return "<1%";
  return `${Math.round(value * 100)}%`;
}

/** 이 장면에서 AI가 고르던 것. 판단은 결과가 보이는 다음 장면에 붙어 있다. */
export function thoughtsAt(ai: ReplayThoughts | null | undefined, index: number): Thought[] {
  return ai?.thoughts[String(index + 1)] ?? (index === 0 ? ai?.thoughts["0"] : undefined) ?? [];
}

/** AI 판단이 있는 장면 번호들(그 판단을 보여 주는 장면) */
export function thoughtScenes(ai: ReplayThoughts | null | undefined): number[] {
  const scenes = Object.keys(ai?.thoughts ?? {}).map((key) => Math.max(Number(key) - 1, 0));
  return [...new Set(scenes)].sort((a, b) => a - b);
}

/** 리플레이: AI가 이 장면에서 무엇을 몇 %로 고르려 했는지. 대전할 때 실제로 쓴 값이고 다시 계산하지 않는다. */
export function ReplayThought({ ai, index, onJump }: { ai: ReplayThoughts; index: number; onJump: (index: number) => void }) {
  const thoughts = thoughtsAt(ai, index);
  const scenes = useMemo(() => thoughtScenes(ai), [ai]);
  const before = scenes.filter((scene) => scene < index).pop();
  const after = scenes.find((scene) => scene > index);
  return (
    <section className="replay-thought" aria-label={t("AI 판단")}>
      <div className="thought-nav">
        <button type="button" disabled={before === undefined} onClick={() => before !== undefined && onJump(before)}>
          {t("◀ 이전 판단")}
        </button>
        <button type="button" disabled={after === undefined} onClick={() => after !== undefined && onJump(after)}>
          {t("다음 판단 ▶")}
        </button>
      </div>
      {thoughts.length ? (
        thoughts.map((thought, position) => <ThoughtView key={position} thought={thought} cards={ai.cards} />)
      ) : (
        <p className="replay-save-note">{t("이 장면에는 AI가 견준 선택지가 없습니다.")}</p>
      )}
    </section>
  );
}

function ThoughtView({ thought, cards }: { thought: Thought; cards: ThoughtCards }) {
  const hasWin = thought.options?.some((option) => option.win !== undefined);
  return (
    <div className="thought">
      <p className="thought-title">
        <b>{TITLES[thought.kind]}</b> {thought.prompt && <span>{thought.prompt}</span>}
      </p>
      {thought.options && (
        <>
          <p className="thought-columns" aria-hidden>
            <span>{thought.how === "mix" ? t("낼 확률") : t("선호도")}</span>
            {hasWin && <span>{t("예상 승률")}</span>}
          </p>
          <ul className="thought-options">
            {thought.options.map((option, position) => (
              <OptionRow key={position} option={option} cards={cards} hasWin={!!hasWin} />
            ))}
          </ul>
          {!!thought.more && <p className="replay-save-note">{t("그 밖에 {n}개", { n: thought.more })}</p>}
        </>
      )}
      {thought.how === "plan" && (
        <>
          <p>{t("앞으로 줄 데미지 {n}", { n: thought.damage ?? 0 })}</p>
          <div className="thought-cards">
            {thought.route?.map((code, position) => <ThoughtCard key={position} code={code} cards={cards} named />)}
          </div>
        </>
      )}
      {thought.rival && (
        <>
          <p className="thought-title">
            <b>{t("상대가 낼 카드 예측")}</b>
          </p>
          <div className="thought-cards">
            {thought.rival.map((rival) => (
              <span key={rival.code} className="thought-rival">
                <ThoughtCard code={rival.code} cards={cards} />
                {percent(rival.p)}
              </span>
            ))}
          </div>
        </>
      )}
      <p className="replay-save-note">
        {thought.how === "mix" && t("AI는 읽히지 않도록 이 확률대로 뽑아서 냅니다.")}
        {thought.how === "best" && t("AI는 선호도가 가장 높은 것을 고릅니다.")}
        {thought.how === "plan" && t("AI가 끝까지 이어 보고 정한 콤보입니다.")}
        {(thought.ms ?? 0) >= 100 && ` ${thoughtCost(thought)}`}
      </p>
    </div>
  );
}

function thoughtCost({ by, ms = 0, cells = 0 }: Thought): string {
  const vars = { sec: (ms / 1000).toFixed(1), n: cells };
  if (by === "client") return cells ? t("플레이어 기기가 {sec}초 동안 배틀 {n}번을 둬 봤습니다.", vars) : t("플레이어 기기가 {sec}초 동안 계산했습니다.", vars);
  return cells ? t("서버가 {sec}초 동안 배틀 {n}번을 둬 봤습니다.", vars) : t("서버가 {sec}초 동안 계산했습니다.", vars);
}

function OptionRow({ option, cards, hasWin }: { option: ThoughtOption; cards: ThoughtCards; hasWin: boolean }) {
  const codes = option.codes ?? [];
  const other = option.label || (codes.length ? "" : (ACTIONS[option.type ?? ""] ?? option.type));
  return (
    <li className={`thought-option${option.picked ? " is-picked" : ""}${option.p === 0 ? " is-unlikely" : ""}`}>
      <span className="thought-what">
        {codes.map((code, position) => (
          <ThoughtCard key={position} code={code} cards={cards} named zone={option.type?.startsWith("select_") ? "list" : "hand"} />
        ))}
        {other && <span>{other}</span>}
        {option.picked && <em>{t("고름")}</em>}
        {option.out && <small title={t("상대가 반드시 이기는 카드가 남아서 뺐습니다.")}>{t("위험해서 제외")}</small>}
      </span>
      <span className="thought-odds">
        <i style={{ width: `${option.p * 100}%` }} />
        <b>{percent(option.p)}</b>
      </span>
      {hasWin && <span className="thought-win">{option.win === undefined ? "–" : percent(option.win)}</span>}
    </li>
  );
}

function ThoughtCard({ code, cards, named, zone = "hand" }: { code: string; cards: ThoughtCards; named?: boolean; zone?: "hand" | "list" }) {
  const known = cards[code];
  const meta = useCatalog((state) => (known ? state.cards[String(known.card_id)] : undefined));
  const name = String(meta?.name ?? known?.name ?? code);
  if (!known) return <span>{name}</span>;
  const card = {
    hidden: false, instance_id: `thought-${code}`, kind: "card", owner: "p1", zone, face_up: false, card_id: known.card_id, code, name: known.name,
  } as VisibleCard;
  return (
    <span className="thought-card" title={name}>
      <Card
        card={card}
        size="mini"
        detached
        onClick={() => showCardInfo({ card, ref: { owner: "p1", zone, index: 0, instance_id: card.instance_id } })}
      />
      {named && <span>{name}</span>}
    </span>
  );
}
