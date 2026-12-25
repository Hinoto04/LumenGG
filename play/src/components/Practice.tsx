import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useCardView, useCatalog } from "../catalog";
import { ZONE_LABELS } from "../labels";
import { sendManual, sendPractice, useLive } from "../net/live";
import type { BoardCard, OutsideCard, PlayEnvelope, Side, VisibleCard, ZoneName } from "../protocol";
import { perspective, usePlay } from "../store";
import { LANGUAGE, t } from "../i18n";
import { ComboResearchSheet } from "./ComboResearch";

/**
 * 훈련장(battlelog/play_practice.py): 한 사람이 양쪽 카드를 조작해 자동 판정을 시험한다.
 * - 배치: 수동 모드. 카드를 끌어 옮기거나 "카드 배치" 표에서 영역을 고른다. HP·FP는 이름표를 눌러 바꾼다.
 * - 판정: 양쪽 배틀 존에 기술이 1장씩이면 배틀 페이즈부터 자동 판정. 양쪽 행동(캐치·콤보·유발 효과)을
 *   이 화면에서 모두 고른다(상대 자리의 행동은 "상대 ·"가 붙는다).
 * - 콤보 연구: 판정에서 끝난 콤보를 루트로 다듬어 저장한다(ComboResearch.tsx).
 */

/** 배치할 수 있는 영역(캐릭터·패시브 존은 옮기지 않는다) */
const ARRANGE_ZONES: ZoneName[] = ["hand", "battle", "side", "list", "lumen", "break", "ultimate"];
/** 영역 선택 상자에서 게임 바깥을 뜻하는 값 */
const OUTSIDE = "outside";
/** 영역 선택 상자에서 배틀 존의 기술에 세트하는 값(CMYK, 서버 practice.settable) */
const SET = "set";

function sideName(envelope: PlayEnvelope, side: Side): string {
  const { me } = perspective(envelope);
  const player = envelope.state.players[side];
  const who = side === me ? t("나") : t("상대");
  return `${who} · ${String(player.character?.name ?? player.name ?? side.toUpperCase())}`;
}

/** 대전판 위 훈련장 조작 줄. 배치 중에는 수동 대전 도구 자리(ManualDock)를 대신한다. */
export function PracticeDock({ envelope }: { envelope: PlayEnvelope }) {
  const [sheet, setSheet] = useState(false);
  const [priority, setPriority] = useState<Side>("p1");
  const [research, setResearch] = useState(false);
  const busy = useLive((s) => s.busy);
  const practice = envelope.practice;
  if (!practice?.enabled || envelope.role === "viewer") return null;
  const arranging = practice.stage === "arrange";
  return (
    <>
      <div className="practice-dock" role="toolbar" aria-label={t("훈련장")}>
        <span className="practice-tag">{arranging ? t("훈련장 · 배치") : t("훈련장 · 자동 판정")}</span>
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
            <button type="button" className="btn-secondary" onClick={() => setResearch(true)}>
              {t("콤보 연구")}
            </button>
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
      <ComboResearchSheet
        open={research && !arranging}
        onClose={() => setResearch(false)}
        characterIds={(["p1", "p2"] as Side[])
          .map((side) => Number(envelope.state.players[side].character?.id))
          .filter((id) => Number.isFinite(id))}
      />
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
            {envelope.practice?.outside && (
              <p className="muted">{t("게임 바깥에는 그 캐릭터가 쓸 수 있는 카드가 넣을 수 있는 장수만큼 있습니다. 게임 바깥을 눌러 펼치고 찾은 카드의 영역을 고르면 한 장을 꺼냅니다.")}</p>
            )}
            {!!envelope.practice?.settable?.length && (
              <p className="muted">{t("CMYK의 기술은 배틀 존의 기술에 3장까지 세트해 둘 수 있습니다. 레디까지 마친 상태로 판정을 시작합니다.")}</p>
            )}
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
                          <ArrangeRow
                            key={card.hidden ? `${side}-${zone}-${index}` : String(card.instance_id)}
                            card={card}
                            side={side}
                            zone={zone}
                            outside={!!envelope.practice?.outside}
                            settable={!card.hidden && !!envelope.practice?.settable?.includes(String(card.instance_id))}
                          />
                        ))}
                      </div>
                    );
                  })}
                  {envelope.practice?.outside && (
                    <OutsideZone cards={envelope.practice.outside[side] ?? []} side={side} settable={envelope.practice.settable ?? []} />
                  )}
                </section>
              ))}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** 세츠메이(중립 카드)의 캐릭터 id. 게임 바깥에서 항상 캐릭터 카드 아래에 둔다. */
const NEUTRAL_CHARACTER_ID = 1;

/** 게임 바깥의 정렬: 캐릭터(세츠메이는 맨 아래) → 속도(빠른 순, 속도 없는 카드는 뒤) → 카드명 */
function sortOutside(cards: OutsideCard[], names: (card: OutsideCard) => string): OutsideCard[] {
  const characterRank = (card: OutsideCard) => {
    const id = Number(card.character_id ?? 0);
    return id === NEUTRAL_CHARACTER_ID ? Number.MAX_SAFE_INTEGER : id;
  };
  const speed = (card: OutsideCard) => (typeof card.frame === "number" ? card.frame : Number.MAX_SAFE_INTEGER);
  return [...cards].sort(
    (a, b) => characterRank(a) - characterRank(b) || speed(a) - speed(b) || names(a).localeCompare(names(b), LANGUAGE),
  );
}

/**
 * 게임 바깥: 같은 카드끼리 묶어 남은 장수를 보이고, 영역을 고르면 한 장을 꺼낸다.
 * 제목을 누르면 펼쳐지고, 입력란으로 카드명·종류·카드 번호를 찾는다.
 */
function OutsideZone({ cards, side, settable }: { cards: OutsideCard[]; side: Side; settable: string[] }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const catalog = useCatalog((state) => state.cards);
  const total = cards.reduce((sum, card) => sum + (card.count || 0), 0);
  // 다른 언어에서는 카탈로그(card-metadata)의 이름으로 찾고 정렬한다.
  const nameOf = (card: OutsideCard) => String(catalog[String(card.card_id)]?.name ?? card.name ?? "");
  const needle = query.trim().toLowerCase();
  const shown = sortOutside(cards, nameOf).filter((card) => {
    if (!needle) return true;
    return [nameOf(card), card.name, card.type, catalog[String(card.card_id)]?.type, card.code].some((value) =>
      String(value ?? "").toLowerCase().includes(needle),
    );
  });
  return (
    <div className="practice-zone practice-outside">
      <h4>
        <button type="button" className="practice-outside-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "▾" : "▸"} {t("게임 바깥")} <span className="muted">{total}</span>
        </button>
      </h4>
      {open && (
        <>
          <input
            type="search"
            className="practice-outside-search"
            value={query}
            autoFocus
            placeholder={t("카드명·종류 검색")}
            aria-label={t("게임 바깥 카드 검색")}
            onChange={(event) => setQuery(event.target.value)}
          />
          {shown.map((card) => (
            <OutsideRow key={String(card.card_id ?? card.instance_id)} card={card} side={side} settable={settable.includes(String(card.instance_id))} />
          ))}
          {shown.length === 0 && <p className="muted">{t("찾는 카드가 없습니다.")}</p>}
        </>
      )}
    </div>
  );
}

function OutsideRow({ card, side, settable }: { card: OutsideCard; side: Side; settable: boolean }) {
  const view = useCardView(card);
  const name = String(view?.name ?? card.name ?? card.instance_id);
  const type = view?.type ? String(view.type) : "";
  return (
    <div className="practice-row">
      <button
        type="button"
        className="practice-card-name"
        onClick={() => usePlay.setState({ peek: { card, ref: { owner: side, zone: "list", index: 0, instance_id: card.instance_id } } })}
        title={t("카드 정보")}
      >
        {name}
        {type && <span className="muted"> · {type}</span>}
        <span className="practice-count"> ×{card.count}</span>
      </button>
      <select
        aria-label={t("{card} 꺼내기", { card: name })}
        value={OUTSIDE}
        onChange={(event) =>
          event.target.value === SET
            ? sendPractice({ type: "practice_set", card_instance_id: String(card.instance_id), attached: true })
            : sendPractice({ type: "practice_take", card_instance_id: String(card.instance_id), to_zone: event.target.value as ZoneName })
        }
      >
        <option value={OUTSIDE} disabled>
          {t("꺼낼 영역")}
        </option>
        {settable && <option value={SET}>{t("세트")}</option>}
        {ARRANGE_ZONES.map((target) => (
          <option key={target} value={target}>
            {ZONE_LABELS[target]}
          </option>
        ))}
      </select>
    </div>
  );
}

function ArrangeRow({
  card,
  side,
  zone,
  outside,
  settable,
}: {
  card: BoardCard;
  side: Side;
  zone: ZoneName;
  outside: boolean;
  settable: boolean;
}) {
  const view = useCardView(card);
  if (card.hidden) return null;
  const visible = card as VisibleCard;
  const name = String(view?.name ?? visible.name ?? visible.instance_id);
  const type = view?.type ? String(view.type) : "";
  const isSet = settable && zone === "battle" && !!visible.attached_to;
  const place = (value: string) => {
    const id = String(visible.instance_id);
    if (value === OUTSIDE) sendPractice({ type: "practice_put_back", card_instance_id: id });
    else if (value === SET) sendPractice({ type: "practice_set", card_instance_id: id, attached: true });
    // 세트를 풀어도 카드는 배틀 존에 그대로 있다.
    else if (value === "battle" && isSet) sendPractice({ type: "practice_set", card_instance_id: id, attached: false });
    else sendManual("move_card", { card_instance_id: id, to_zone: value, to_player: side });
  };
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
        value={isSet ? SET : zone}
        onChange={(event) => place(event.target.value)}
      >
        {ARRANGE_ZONES.map((target) => (
          <option key={target} value={target}>
            {ZONE_LABELS[target]}
          </option>
        ))}
        {settable && <option value={SET}>{t("세트")}</option>}
        {outside && <option value={OUTSIDE}>{t("게임 바깥")}</option>}
      </select>
    </div>
  );
}
