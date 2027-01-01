import { useState } from "react";
import { cardQueryMatcher } from "../cardQuery";
import { useCatalog } from "../catalog";
import { OUTSIDE_ZONE, outsideAvailable, outsidePlan, targetAt, insideSource } from "../dragMoves";
import { useLive } from "../net/live";
import type { OutsideCard, PlayEnvelope, Side } from "../protocol";
import { useCompact } from "./Selection";
import { usePlay } from "../store";
import { LANGUAGE, t, cardCount } from "../i18n";
import { Card } from "./Card";

/**
 * 훈련장의 게임 바깥(그 캐릭터가 쓸 수 있는 카드 전체, 서버 practice.outside).
 * - 보드 오른쪽 더미 줄의 "게임 바깥" 버튼: 누르면 펼친 더미 패널(ZoneDock)로 펼치고, 카드를 끌어 놓으면 되돌린다.
 * - 펼친 패널: 검색 입력란과 카드. 카드를 끌어 그 주인의 영역에 놓으면 한 장을 꺼낸다(practice_take).
 */

/** 세츠메이(중립 카드)의 캐릭터 id. 게임 바깥에서 항상 캐릭터 카드 아래에 둔다. */
const NEUTRAL_CHARACTER_ID = 1;

/** 정렬: 캐릭터(세츠메이는 맨 아래) → 속도(빠른 순, 속도 없는 카드는 뒤) → 카드명 */
function sortOutside(cards: OutsideCard[], nameOf: (card: OutsideCard) => string): OutsideCard[] {
  const characterRank = (card: OutsideCard) => {
    const id = Number(card.character_id ?? 0);
    return id === NEUTRAL_CHARACTER_ID ? Number.MAX_SAFE_INTEGER : id;
  };
  const speed = (card: OutsideCard) => (typeof card.frame === "number" ? card.frame : Number.MAX_SAFE_INTEGER);
  return [...cards].sort(
    (a, b) => characterRank(a) - characterRank(b) || speed(a) - speed(b) || nameOf(a).localeCompare(nameOf(b), LANGUAGE),
  );
}

const plain = (value: unknown) => String(value ?? "").normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/**
 * 정렬하고 카드명·종류·카드 번호와 "5 상단 손" 같은 조건(cardQuery.ts)으로 거른다.
 * 다른 언어에서는 카탈로그(card-metadata)의 이름·종류도 본다.
 */
export function useOutsideCards(cards: OutsideCard[], query: string): OutsideCard[] {
  const catalog = useCatalog((state) => state.cards);
  const metaOf = (card: OutsideCard) => catalog[String(card.card_id)];
  const nameOf = (card: OutsideCard) => String(metaOf(card)?.name ?? card.name ?? "");
  const has = (values: unknown[], text: string) => {
    const needle = plain(text);
    return !!needle && values.some((value) => plain(value).includes(needle));
  };
  const matches = cardQueryMatcher<OutsideCard>(
    query,
    (card, text) => has([nameOf(card), card.name, card.type, metaOf(card)?.type, card.code], text),
    (card, text) => has([nameOf(card), card.name], text),
  );
  return sortOutside(cards, nameOf).filter(matches);
}

function total(cards: OutsideCard[]): number {
  return cards.reduce((sum, card) => sum + (card.count || 0), 0);
}

/** 더미 줄의 게임 바깥 버튼. 배치 중인 훈련장에만 보인다. */
export function OutsidePileButton({ envelope, side }: { envelope: PlayEnvelope; side: Side }) {
  const pinned = usePlay((s) => s.pinnedPiles.includes(`${side}:${OUTSIDE_ZONE}`));
  const toggle = usePlay((s) => s.togglePinnedPile);
  if (!outsideAvailable(envelope)) return null;
  const count = total(envelope.practice?.outside?.[side] ?? []);
  return (
    <button
      type="button"
      className={`pile pile-outside ${count ? "" : "is-empty"} ${pinned ? "is-pinned" : ""}`}
      data-drop-owner={side}
      data-drop-zone={OUTSIDE_ZONE}
      aria-pressed={pinned}
      aria-label={`${t("게임 바깥")} ${cardCount(count)}`}
      onClick={() => toggle(side, OUTSIDE_ZONE)}
    >
      <span className="pile-thumb">{count}</span>
      <span className="pile-label">{t("게임 바깥")}</span>
    </button>
  );
}

/** 펼친 더미 패널의 게임 바깥: 검색 입력란과 끌어 꺼낼 수 있는 카드(같은 카드는 한 장에 ×장 수). */
export function OutsideDockSection({ envelope, side, title }: { envelope: PlayEnvelope; side: Side; title: string }) {
  const [query, setQuery] = useState("");
  const toggle = usePlay((s) => s.togglePinnedPile);
  const compact = useCompact();
  const all = envelope.practice?.outside?.[side] ?? [];
  const shown = useOutsideCards(all, query);
  return (
    <section className="zone-dock-section is-from zone-dock-outside" data-drop-owner={side} data-drop-zone={OUTSIDE_ZONE}>
      <h3>
        {title} <span className="muted">{cardCount(total(all))}</span>
        <button
          type="button"
          className="zone-dock-close"
          aria-label={t("{zone} 접기", { zone: title })}
          onClick={() => toggle(side, OUTSIDE_ZONE)}
        >
          ×
        </button>
      </h3>
      <input
        type="search"
        className="zone-dock-search"
        value={query}
        autoFocus={!compact}
        placeholder={t("카드명 또는 5 상단 손")}
        aria-label={t("게임 바깥 카드 검색")}
        onChange={(event) => setQuery(event.target.value)}
      />
      <div className="zone-dock-cards">
        {shown.map((card, index) => (
          <OutsideDockCard key={String(card.card_id ?? card.instance_id)} envelope={envelope} side={side} card={card} index={index} />
        ))}
        {!shown.length && <span className="zone-dock-empty">{all.length ? t("찾는 카드가 없습니다.") : t("여기에 놓으세요")}</span>}
      </div>
    </section>
  );
}

function OutsideDockCard({ envelope, side, card, index }: { envelope: PlayEnvelope; side: Side; card: OutsideCard; index: number }) {
  const plan = outsidePlan(envelope, side, card, index);
  // 카드 정보: 게임 바깥은 보드의 영역이 아니므로 사용 버튼 없이 정보만 연다.
  const peek = () => usePlay.setState({ peek: { card, ref: { owner: side, zone: "list", index: 0, instance_id: String(card.instance_id) } } });
  const dragHandlers = plan
    ? {
        start: () => {
          usePlay.getState().setSelected(null);
          usePlay.getState().setDrag({ ...plan, active: false });
        },
        move: (point: { x: number; y: number }) => {
          const drag = usePlay.getState().drag;
          if (drag && !drag.active && !insideSource(drag, point)) usePlay.getState().setDrag({ ...drag, active: true });
        },
        end: (point: { x: number; y: number }) => {
          const drag = usePlay.getState().drag;
          usePlay.getState().setDrag(null);
          if (!drag || useLive.getState().busy) return;
          targetAt(plan, point)?.run();
        },
      }
    : undefined;
  const view = <Card card={card} size="mini" detached onClick={peek} dragHandlers={dragHandlers} />;
  return card.count > 1 ? (
    <span className="counter-stack" data-count={`×${card.count}`}>
      {view}
    </span>
  ) : (
    view
  );
}
