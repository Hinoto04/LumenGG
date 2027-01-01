import { opponentName, viewerName } from "../viewerName";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { PlayEnvelope, PrepActive, PrepCatalogCard, PreparationClock } from "../protocol";
import { panelStyle, profileOf } from "../profile";
import { perspective, usePlay } from "../store";
import { playSound } from "../sound/sfx";
import { plainMarkup } from "../markup";
import {
  activeKey,
  available,
  canMove,
  checkPreparation,
  isTrait,
  isUltimate,
  moveCopy,
  preparationDecks,
  sendPreparation,
  swapCounts,
  totals,
  traitChoices,
  type PrepZone,
  type ValidationReport,
} from "./model";
import { cardCount, seconds, t } from "../i18n";
import { DeckPicker, type DeckRow } from "../DeckPicker";
import { matchScoreText } from "../matchFormat";
import { AppImage } from "../components/AppImage";
import { registerCardImage } from "../net/appImages";

const ZONE_LABELS: Record<PrepZone, string> = {
  list: t("리스트"),
  hand: t("손패"),
  side: t("사이드"),
  ultimate: t("얼티밋"),
  reserve: t("교체 덱"),
};

/** 화면 좌표 아래의 영역 */
function zoneAt(x: number, y: number): PrepZone | null {
  const element = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-prep-zone]");
  return (element?.dataset.prepZone as PrepZone | undefined) ?? null;
}

interface DragState {
  cardId: number;
  from: PrepZone;
  x: number;
  y: number;
  over: PrepZone | null;
}

/** 영역 안의 카드 한 장. 끌어서 다른 영역으로 옮기고, 누르면 크게 본다. */
function CopyTile({
  card,
  zone,
  problem,
  dragging,
  onPointerDown,
  onPreview,
}: {
  card: PrepCatalogCard;
  zone: PrepZone;
  problem: boolean;
  dragging: boolean;
  onPointerDown: (event: React.PointerEvent) => void;
  onPreview: () => void;
}) {
  const image = card.img_mid || card.img_sm || card.img;
  return (
    <div
      className={`prep-copy is-${zone} ${problem ? "is-problem" : ""} ${dragging ? "is-dragging" : ""}`}
      onPointerDown={onPointerDown}
      onContextMenu={(event) => {
        event.preventDefault();
        onPreview();
      }}
      role="button"
      tabIndex={0}
      aria-label={`${card.name} (${ZONE_LABELS[zone]})`}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") onPreview();
      }}
    >
      {image ? <AppImage src={String(image)} alt="" draggable={false} loading="lazy" /> : <span>{card.name}</span>}
    </div>
  );
}

function cardText(card: PrepCatalogCard): string {
  return plainMarkup(card.text_label || card.text);
}

function Thumb({ card, onPreview }: { card: PrepCatalogCard; onPreview: (card: PrepCatalogCard) => void }) {
  const image = card.img_sm || card.img_mid || card.img;
  return (
    <button type="button" className="prep-thumb" onClick={() => onPreview(card)} aria-label={t("{card} 크게 보기", { card: card.name ?? "" })}>
      {image ? <AppImage src={image} alt="" draggable={false} loading="lazy" /> : <span>{card.name.slice(0, 2)}</span>}
    </button>
  );
}

function Preview({ card, onClose }: { card: PrepCatalogCard | null; onClose: () => void }) {
  return (
    <AnimatePresence>
      {card && (
        <motion.div className="overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div className="inspector" initial={{ scale: 0.92 }} animate={{ scale: 1 }} exit={{ scale: 0.92 }}>
            {(card.img || card.img_mid) && <AppImage className="prep-preview-image" src={String(card.img || card.img_mid)} alt="" />}
            <div className="inspector-body">
              <h2>{card.name}</h2>
              <span className="inspector-code">{card.code}</span>
              <p className="inspector-meta">
                {[card.type_label || card.type, card.frame != null ? t("속도 {speed}", { speed: card.frame }) : null, card.damage != null ? t("데미지 {damage}", { damage: card.damage }) : null, card.pos_label || card.pos]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {card.text && <p className="inspector-text">{cardText(card)}</p>}
              <button type="button" className="btn-ghost" onClick={onClose}>
                {t("닫기")}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/**
 * 다음 게임(게임 2부터)을 준비할 때 덱을 바꾼다. 서버가 덱 권한·규정·자동 모드 지원 카드를 확인하고,
 * 바꾸면 상대 준비 완료도 풀린다(상대도 바뀐 캐릭터를 보고 다시 준비한다).
 */
function DeckChange({ envelope, disabled }: { envelope: PlayEnvelope; disabled: boolean }) {
  const flash = usePlay((s) => s.flash);
  const [open, setOpen] = useState(false);
  const [mine, setMine] = useState<DeckRow[]>([]);
  const [loginRequired, setLoginRequired] = useState(false);
  const [sending, setSending] = useState(false);
  // 고른 뒤 덱 목록이 닫히므로, 서버가 거절하면 목록을 다시 연다.
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!open) return;
    preparationDecks<DeckRow>()
      .then((data) => {
        setMine(data.decks);
        setLoginRequired(!!data.login_required);
      })
      .catch(() => undefined);
  }, [open]);

  const choose = async (deck: DeckRow) => {
    setSending(true);
    try {
      await sendPreparation(envelope, "select_deck", undefined, { deck_id: deck.id });
      setOpen(false);
    } catch (error) {
      flash((error as Error).message);
      setAttempt((value) => value + 1);
    } finally {
      setSending(false);
    }
  };

  if (!open) {
    return (
      <button type="button" className="btn-secondary prep-deck-change" disabled={disabled} onClick={() => setOpen(true)}>
        {t("덱 바꾸기")}
      </button>
    );
  }
  return (
    <section className="prep-section prep-deck-picker">
      <DeckPicker key={attempt} label={t("다음 게임에 쓸 덱")} value={null} onChange={choose} mine={mine} loginRequired={loginRequired} />
      <p className="muted">{t("덱을 바꾸면 상대에게 새 캐릭터가 보이고, 상대도 준비를 다시 합니다.")}</p>
      <button type="button" className="btn-ghost" disabled={sending} onClick={() => setOpen(false)}>
        {t("닫기")}
      </button>
    </section>
  );
}

/** 준비 제한 시간. 다 되면 `onEnd`를 한 번 부르고, 잠시 뒤 서버가 게임을 시작한다. */
function PrepClock({ clock, onEnd }: { clock: PreparationClock; onEnd: () => void }) {
  const deadline = clock.local_deadline ?? 0;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [deadline]);
  const total = clock.duration_seconds;
  const remaining = Math.min(total, Math.max(0, Math.ceil((deadline - now) / 1000)));
  const ended = remaining <= 0;
  const end = useRef(onEnd);
  end.current = onEnd;
  useEffect(() => {
    if (ended) end.current();
  }, [ended]);
  useEffect(() => {
    if (remaining > 0 && remaining <= 5) playSound("tick");
  }, [remaining]);
  return (
    <span
      className={`clock-badge is-mine ${remaining <= 10 ? "is-urgent" : ""}`}
      role="timer"
      aria-label={t("준비 남은 시간 {seconds}초", { seconds: remaining })}
      title={t("시간이 다 되면 지금 배치로 게임을 시작합니다.")}
    >
      <i style={{ width: `${total ? (remaining / total) * 100 : 0}%` }} />
      <span>{ended ? t("곧 시작합니다") : `${t("준비")} ${seconds(remaining)}`}</span>
    </span>
  );
}

function limitText(count: number, limit: number | undefined): string {
  return limit == null ? `${count}` : `${count}/${limit}`;
}

/**
 * 대전 전 덱 준비. 등록한 덱과 교체 덱 안에서 레귤레이션 한도만큼 바꾸고,
 * 손패·사이드 시작 배치를 정한 뒤 '준비 완료'를 누른다. 판정은 서버가 한다.
 */
export function PreparationScreen({ envelope }: { envelope: PlayEnvelope }) {
  const preparation = envelope.preparation!;
  const { me, opp } = perspective(envelope);
  const mine = envelope.role === "viewer" ? null : preparation.players[me];
  const rival = preparation.players[opp];
  const rivalProfile = profileOf(envelope, opp);
  const rivalName = rivalProfile?.name || opponentName(envelope, opp);
  const flash = usePlay((s) => s.flash);
  const suddenDeath = preparation.sudden_death ?? null;
  const title = suddenDeath ? t("서든 데스 준비") : t("게임 {n} 준비", { n: preparation.game_number });
  const registered = mine?.registered;
  const [draft, setDraft] = useState<PrepActive | null>(mine?.active ?? null);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [sending, setSending] = useState(false);
  const [preview, setPreview] = useState<PrepCatalogCard | null>(null);
  const [drag, setDrag] = useState<DragState | null>(null);
  const checkSeq = useRef(0);

  // 서버에 있는 내 구성이 바뀌었을 때(내 저장·준비·덱 바꾸기)만 초안을 서버 구성으로 다시 맞춘다.
  // 준비 버전은 상대의 준비 완료·취소·덱 바꾸기로도 올라가므로, 버전으로 맞추면 편집 중이던 손패·사이드가 날아간다.
  const serverActive = activeKey(mine?.active);
  useEffect(() => {
    setDraft(mine?.active ?? null);
  }, [serverActive, preparation.game_number]); // eslint-disable-line react-hooks/exhaustive-deps

  // 고칠 때마다 서버에 검사만 맡긴다(저장하지 않음).
  useEffect(() => {
    if (!draft || !registered || mine?.ready) return;
    const seq = ++checkSeq.current;
    const timer = setTimeout(() => {
      checkPreparation(draft)
        .then((result) => {
          if (seq === checkSeq.current) setReport(result);
        })
        .catch(() => undefined);
    }, 250);
    return () => clearTimeout(timer);
  }, [draft, registered, mine?.ready]);

  const derived = useMemo(() => {
    if (!registered || !draft) return null;
    return {
      swaps: swapCounts(registered, draft),
      spare: available(registered, draft),
      traits: traitChoices(registered),
      sum: totals(draft, registered),
    };
  }, [registered, draft]);

  const send = async (action: "ready" | "cancel") => {
    if (!draft) return;
    setSending(true);
    try {
      await sendPreparation(envelope, action, action === "ready" ? draft : undefined);
    } catch (error) {
      flash((error as Error).message);
    } finally {
      setSending(false);
    }
  };

  // 시간이 다 되면 고치던 구성을 그대로 보낸다. 아직 시작할 수 없는 배치면 저장만 하고,
  // 모자란 손패·리스트는 서버가 채워 시작한다.
  const submitDraft = async () => {
    if (!draft || !mine || mine.ready) return;
    try {
      const checked = await checkPreparation(draft);
      const valid = !checked.issues.some((issue) => issue.severity === "error");
      await sendPreparation(envelope, valid ? "ready" : "save", draft);
    } catch {
      /* 보내지 못해도 서버가 마지막으로 저장된 구성으로 시작한다 */
    }
  };

  if (!mine || !registered || !draft || !derived) {
    return (
      <main className="prep">
        <header className="prep-head">
          <h1>{title}</h1>
          <p className="muted">
            {viewerName(envelope, "p1")} {preparation.players.p1.ready ? t("준비 완료") : t("준비 중")} · {viewerName(envelope, "p2")}{" "}
            {preparation.players.p2.ready ? t("준비 완료") : t("준비 중")}
          </p>
        </header>
      </main>
    );
  }

  const rules = registered.regulation_rules;
  const ready = mine.ready;
  const catalog = registered.catalog;
  for (const card of Object.values(catalog)) {
    registerCardImage(card.img_sm, card.id, "sm");
    registerCardImage(card.img_mid, card.id, "md");
    registerCardImage(card.img, card.id, "lg");
  }
  const rows = [...draft.cards].sort((a, b) => String(catalog[a.card_id]?.code).localeCompare(String(catalog[b.card_id]?.code)));
  const techniqueRows = rows.filter((row) => !isUltimate(catalog[row.card_id]));
  const ultimateRows = rows.filter((row) => isUltimate(catalog[row.card_id]));
  const spare = [...derived.spare].filter(([id]) => !isTrait(catalog[id]));
  const errors = report?.issues.filter((issue) => issue.severity === "error") ?? [];
  const problemCards = new Set(errors.flatMap((issue) => issue.card_ids));
  const over = (count: number, limit?: number) => limit != null && count > limit;

  const edit = (next: PrepActive) => {
    if (!ready) setDraft(next);
  };

  const startDrag = (event: React.PointerEvent, cardId: number, from: PrepZone) => {
    if (event.button !== 0) return;
    const card = catalog[cardId];
    const sx = event.clientX;
    const sy = event.clientY;
    const touch = event.pointerType !== "mouse";
    let armed = !touch;
    let active = false;
    let cancelled = false;
    const hold = touch
      ? setTimeout(() => {
          armed = true;
          if (!ready) {
            active = true;
            setDrag({ cardId, from, x: sx, y: sy, over: from });
          }
        }, 220)
      : undefined;
    const block = (e: TouchEvent) => {
      if (active) e.preventDefault();
    };
    // 끄는 중 화면 위·아래 끝에 가면 저절로 스크롤한다(휴대폰에서 아래 영역으로 옮길 때).
    const scroller = (event.currentTarget as HTMLElement).closest<HTMLElement>(".prep");
    let lastY = sy;
    let lastX = sx;
    let frame = 0;
    const tick = () => {
      if (active && scroller) {
        const edge = 70;
        const step = lastY < edge ? -14 : lastY > window.innerHeight - edge ? 14 : 0;
        if (step) {
          scroller.scrollTop += step;
          setDrag({ cardId, from, x: lastX, y: lastY, over: zoneAt(lastX, lastY) });
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    const finish = () => {
      cancelAnimationFrame(frame);
      clearTimeout(hold);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("touchmove", block);
      setDrag(null);
    };
    const move = (e: PointerEvent) => {
      const far = Math.hypot(e.clientX - sx, e.clientY - sy) > 6;
      lastX = e.clientX;
      lastY = e.clientY;
      if (!armed) {
        // 길게 누르기 전에 움직였다: 스크롤로 본다.
        if (far) {
          cancelled = true;
          finish();
        }
        return;
      }
      if (!active && far && !ready) active = true;
      if (active) setDrag({ cardId, from, x: e.clientX, y: e.clientY, over: zoneAt(e.clientX, e.clientY) });
    };
    const up = (e: PointerEvent) => {
      finish();
      if (cancelled) return;
      if (!active) {
        setPreview(card);
        return;
      }
      const to = zoneAt(e.clientX, e.clientY);
      if (to && canMove(card, from, to)) {
        if (to !== from) playSound("card_move");
        setDraft((current) => (current ? moveCopy(current, cardId, from, to) : current));
      }
    };
    const cancel = () => {
      cancelled = true;
      finish();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("touchmove", block, { passive: false });
  };

  const dragCard = drag ? catalog[drag.cardId] : undefined;
  const zoneClass = (zone: PrepZone) => {
    if (!drag || !dragCard) return "";
    if (!canMove(dragCard, drag.from, zone)) return drag.from === zone ? "is-from" : "is-blocked";
    return drag.over === zone ? "is-over" : "is-target";
  };
  // 카탈로그에 없는 카드(릴리스에서 빠진 카드 등)는 이미지 없이 자리만 보여 준다.
  // 없는 카드를 그대로 넘기면 화면 전체가 오류로 멈춘다.
  const copies = (zone: PrepZone, ids: number[]) =>
    ids.map((cardId, index) => !catalog[cardId] ? (
      <div key={`${zone}-${cardId}-${index}`} className={`prep-copy is-${zone} is-problem`} aria-label={t("알 수 없는 카드")}>
        <span>?</span>
      </div>
    ) : (
      <CopyTile
        key={`${zone}-${cardId}-${index}`}
        card={catalog[cardId]}
        zone={zone}
        problem={problemCards.has(cardId)}
        dragging={!!drag && drag.cardId === cardId && drag.from === zone && index === ids.indexOf(cardId)}
        onPointerDown={(event) => startDrag(event, cardId, zone)}
        onPreview={() => setPreview(catalog[cardId])}
      />
    ));
  const repeat = (rows: { card_id: number; n: number }[]) => rows.flatMap((row) => Array<number>(Math.max(0, row.n)).fill(row.card_id));
  const listIds = repeat(techniqueRows.map((row) => ({ card_id: row.card_id, n: row.count - (row.hand ?? 0) - (row.side ?? 0) })));
  const handIds = repeat(techniqueRows.map((row) => ({ card_id: row.card_id, n: row.hand ?? 0 })));
  const sideIds = repeat(techniqueRows.map((row) => ({ card_id: row.card_id, n: row.side ?? 0 })));
  const ultimateIds = repeat(ultimateRows.map((row) => ({ card_id: row.card_id, n: row.count })));
  const reserveIds = repeat(spare.map(([id, left]) => ({ card_id: id, n: left })));
  const hasReserve = registered.reserve_cards.length > 0;
  // 서든 데스는 맞춰야 할 장수가 보통 준비와 달라 칸마다 "지금/목표"로 보인다. 사이드는 손패·리스트를 뺀 나머지다.
  const suddenHand = suddenDeath?.hand[me];
  const suddenList = suddenDeath?.list?.[me];
  const targets: Partial<Record<PrepZone, number>> = { hand: suddenHand, list: suddenList };
  if (suddenHand != null && suddenList != null) {
    targets.side = listIds.length + handIds.length + sideIds.length - suddenHand - suddenList;
  }
  const zone = (id: PrepZone, ids: number[], extra = "") => (
    <section className={`prep-zone prep-zone-${id} ${zoneClass(id)} ${extra}`} data-prep-zone={id}>
      <header className="prep-zone-head">
        <h2>{ZONE_LABELS[id]}</h2>
        <span>{targets[id] != null ? `${ids.length}/${cardCount(targets[id])}` : cardCount(ids.length)}</span>
      </header>
      <div className={`prep-zone-cards is-${id}`}>
        {copies(id, ids)}
        {!ids.length && <p className="prep-zone-empty">{ready ? t("없음") : t("여기로 끌어 놓기")}</p>}
      </div>
    </section>
  );

  return (
    <main className="prep">
      <header className="prep-head">
        <div>
          <h1>{title}</h1>
          <p className="muted">
            {registered.character?.name} · {registered.name}
          </p>
          {envelope.match && <p className="prep-match">{matchScoreText(envelope.match, me)}</p>}
        </div>
        {rival.character?.name && (
          <div
            className={`prep-rival ${rivalProfile?.panel.background ? "has-panel" : ""}`}
            style={{ "--char-color": rival.character.color, ...panelStyle(rivalProfile?.panel) } as CSSProperties}
          >
            {(rival.character.icon_img || rival.character.img) && (
              <AppImage src={String(rival.character.icon_img || rival.character.img)} alt="" draggable={false} />
            )}
            <span>
              <small className="muted">
                {envelope.controllers?.[opp] === "ai" && !rivalName ? t("상대 AI") : t("상대")}
                {rivalName && ` · ${rivalName}`}
              </small>
              <b>{rival.character.name}</b>
            </span>
            {rivalProfile?.icon && (
              <span className="prep-rival-face">
                <img className="prep-rival-icon" src={rivalProfile.icon} alt="" draggable={false} />
                {rivalProfile.frame?.image && <img className="portrait-frame" src={rivalProfile.frame.image} alt="" draggable={false} />}
              </span>
            )}
          </div>
        )}
        <div className="prep-status">
          {preparation.clock && <PrepClock clock={preparation.clock} onEnd={submitDraft} />}
          <span className={`btn-chip is-static ${ready ? "is-online" : ""}`}>{ready ? t("나 준비 완료") : t("나 준비 중")}</span>
          <span className={`btn-chip is-static ${rival.ready ? "is-online" : ""}`}>
            {envelope.controllers?.[opp] === "ai" ? t("상대 AI") : rival.ready ? t("상대 준비 완료") : t("상대 준비 중")}
          </span>
        </div>
      </header>

      {/* 게임이 끝난 뒤 다음 게임 준비에서만 덱을 바꿀 수 있다(첫 게임은 고른 덱으로 시작한다). */}
      {/* 대회 대전은 제출한 덱으로만 겨룬다(서버도 거절한다) */}
      {preparation.game_number > 1 && !suddenDeath && !ready && !envelope.tournament && <DeckChange key={registered.deck_id} envelope={envelope} disabled={sending} />}

      <section className="prep-summary">
        <span className={over(derived.swaps.technique, rules?.technique_swap_limit) ? "is-over" : ""}>
          {t("기술 교체")} {limitText(derived.swaps.technique, rules?.technique_swap_limit)}
        </span>
        <span className={over(derived.swaps.trait, rules?.trait_swap_limit) ? "is-over" : ""}>
          {t("특성 교체")} {limitText(derived.swaps.trait, rules?.trait_swap_limit)}
        </span>
        <span className={over(derived.swaps.ultimate, rules?.ultimate_swap_limit) ? "is-over" : ""}>
          {t("얼티밋 교체")} {limitText(derived.swaps.ultimate, rules?.ultimate_swap_limit)}
        </span>
        <span>
          {t("덱 {deck}장 · 손패 {hand} · 사이드 {side}", { deck: derived.sum.deck, hand: derived.sum.hand, side: derived.sum.side })}
        </span>
        {!rules && <span className="muted">{t("레귤레이션 없음")}</span>}
      </section>

      {derived.traits.length > 1 && (
        <section className="prep-section">
          <h2>{t("특성")}</h2>
          <div className="prep-grid">
            {derived.traits.map((id) => (
              <div key={id} className={`prep-tile ${draft.trait_card_id === id ? "is-chosen" : ""}`}>
                {catalog[id] ? <Thumb card={catalog[id]} onPreview={setPreview} /> : <span className="prep-thumb">?</span>}
                <button
                  type="button"
                  className="prep-tile-name"
                  disabled={ready}
                  onClick={() => edit({ ...draft, trait_card_id: id })}
                >
                  {draft.trait_card_id === id ? t("사용 중") : t("이 특성 사용")}
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {suddenDeath && (
        <p className="prep-sudden">
          {t("양쪽 HP가 동시에 0이 되어 서든 데스로 다시 시작합니다. HP 1000·FP 0으로 3턴을 겨룹니다. 시작 패 {n}장을 고르세요. 사이드 매수는 처음 준비와 같습니다.", {
            n: suddenDeath.hand[me] ?? 0,
          })}
        </p>
      )}
      <p className="prep-help muted">
        {hasReserve
            ? t("카드를 끌어서 리스트·손패·사이드로 옮기세요. 교체 덱과도 주고받을 수 있습니다. 누르면 크게 봅니다.")
            : t("카드를 끌어서 리스트·손패·사이드로 옮기세요. 누르면 크게 봅니다.")}
      </p>
      <div className={`prep-board ${hasReserve ? "has-reserve" : ""} ${ultimateIds.length || spare.some(([id]) => isUltimate(catalog[id])) ? "has-ultimate" : ""}`}>
        {zone("list", listIds)}
        {zone("hand", handIds)}
        {zone("side", sideIds)}
        {(ultimateIds.length > 0 || spare.some(([id]) => isUltimate(catalog[id]))) && zone("ultimate", ultimateIds)}
        {hasReserve && zone("reserve", reserveIds)}
      </div>

      <footer className="prep-footer">
        <ul className="prep-issues" aria-live="polite">
          {errors.map((issue, index) => (
            <li key={`${issue.code}-${index}`}>{issue.message}</li>
          ))}
          {!errors.length && report && !ready && <li className="is-ok">{t("시작할 수 있는 구성입니다.")}</li>}
        </ul>
        <div className="prep-actions">
          {ready ? (
            <>
              <span className="muted">{rival.ready ? t("곧 시작합니다") : t("상대의 준비를 기다리는 중")}</span>
              <button type="button" className="btn-ghost" disabled={sending} onClick={() => send("cancel")}>
                {t("준비 철회")}
              </button>
            </>
          ) : (
            <>
              <button type="button" className="btn-ghost" disabled={sending} onClick={() => setDraft(mine.active ?? null)}>
                {t("되돌리기")}
              </button>
              <button type="button" className="btn-primary" disabled={sending || errors.length > 0} onClick={() => send("ready")}>
                {sending ? t("보내는 중…") : t("준비 완료")}
              </button>
            </>
          )}
        </div>
      </footer>
      <Preview card={preview} onClose={() => setPreview(null)} />
      {drag && dragCard && (
        <div className="prep-drag-ghost" style={{ left: drag.x, top: drag.y }} aria-hidden>
          {(dragCard.img_mid || dragCard.img_sm || dragCard.img) && <AppImage src={String(dragCard.img_mid || dragCard.img_sm || dragCard.img)} alt="" />}
        </div>
      )}
    </main>
  );
}

