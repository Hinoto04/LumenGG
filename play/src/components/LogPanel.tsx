import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { requestCards, useCatalog } from "../catalog";
import { logEntries, type LogCard, type LogEntry } from "../logEntries";
import type { PlayEnvelope, VisibleCard } from "../protocol";
import { useLive } from "../net/live";
import { showCardInfo } from "../store";
import { Card } from "./Card";
import { useCompact } from "./Selection";
import { t } from "../i18n";

/** 리플레이 기록: 항목마다 그 일이 끝난 장면 번호가 붙는다. */
export type ReplayLogEntry = LogEntry & { frame: number };

export interface ReplayLog {
  entries: ReplayLogEntry[];
  /** 지금 보고 있는 장면 */
  frame: number;
  /** 항목을 누르면 그 장면으로 간다 */
  onJump: (frame: number) => void;
}

/** 검색어가 항목의 제목·설명·카드 이름(화면 언어 이름 포함)에 들어 있는지 */
function matches(entry: LogEntry, query: string, names: (card: LogCard) => string): boolean {
  const haystack = [entry.title, entry.detail ?? "", ...entry.cards.map(names)].join("\n").toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}

/**
 * 기록. PC는 오른쪽 사이드 패널, 좁은 화면은 아래에서 올라오는 모달.
 * 항목마다 관련 카드 그림을 붙이고, 내 일은 옅은 초록, 상대 일은 옅은 빨강 배경, +수치는 초록 · -수치는 빨강.
 * 위쪽 검색창으로 카드 이름·내용이 든 항목만 추린다.
 * 리플레이(replay)는 게임 전체 기록을 처음부터 보여 주고, 항목을 누르면 그 장면으로 간다.
 * 지금 장면 뒤의 일은 흐리게 보인다.
 */
export function LogPanel({
  envelope,
  open,
  onClose,
  replay,
}: {
  envelope: PlayEnvelope;
  open: boolean;
  onClose: () => void;
  replay?: ReplayLog;
}) {
  const events = useLive((s) => s.events);
  const compact = useCompact();
  const catalog = useCatalog((s) => s.cards);
  const [query, setQuery] = useState("");
  // 실제 대전은 최신 항목이 위로 온다. 리플레이는 처음부터 차례로 읽는다.
  const all = useMemo<(LogEntry & { frame?: number })[]>(
    () => replay?.entries ?? logEntries(events, envelope).reverse(),
    [replay?.entries, events, envelope],
  );
  const searching = query.trim().length > 0;
  const entries = useMemo(() => {
    if (!searching) return all;
    const names = (card: LogCard) => [card.name ?? "", card.card_id != null ? String(catalog[String(card.card_id)]?.name ?? "") : ""].join(" ");
    return all.filter((entry) => !entry.divider && matches(entry, query, names));
  }, [all, catalog, query, searching]);

  // 리플레이: 지금 장면의 마지막 항목을 보이게 스크롤한다(검색 중에는 그대로 둔다).
  const list = useRef<HTMLOListElement>(null);
  const frame = replay?.frame;
  useEffect(() => {
    if (!open || frame === undefined || searching) return;
    const rows = list.current?.querySelectorAll<HTMLElement>(".log-item.is-past, .log-item.is-current");
    rows?.[rows.length - 1]?.scrollIntoView({ block: "nearest" });
  }, [frame, open, searching]);

  const body = (
    <>
      <header className="log-head">
        <h2>{t("기록")}</h2>
        <span className="log-legend">
          <i className="is-me" /> {t("나")} <i className="is-opp" /> {t("상대")}
        </span>
        <button type="button" className="btn-ghost" onClick={onClose}>
          {t("닫기")}
        </button>
      </header>
      <div className="log-search">
        <input
          type="search"
          value={query}
          placeholder={t("카드 이름·내용 검색")}
          aria-label={t("기록 검색")}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => event.key === "Escape" && query && (event.stopPropagation(), setQuery(""))}
        />
        {searching && <span className="muted">{t("{n}건", { n: entries.length })}</span>}
      </div>
      {replay && <p className="log-hint muted">{t("항목을 누르면 그 장면으로 이동합니다.")}</p>}
      <ol className="log-list" ref={list}>
        {entries.length === 0 && (
          <li className="muted log-empty">{searching ? t("찾는 기록이 없습니다.") : t("아직 기록이 없습니다.")}</li>
        )}
        {entries.map((entry) => (
          <LogRow
            key={entry.seq}
            entry={entry}
            when={
              replay && entry.frame !== undefined
                ? entry.frame < replay.frame
                  ? "past"
                  : entry.frame === replay.frame
                    ? "current"
                    : "future"
                : undefined
            }
            onJump={
              replay && entry.frame !== undefined
                ? () => {
                    // 좁은 화면은 기록이 보드를 덮으므로 닫고 그 장면을 보여 준다.
                    // 장면을 바로 바꾸면 시트가 내려가는 연출이 멈춰 남으므로, 닫는 연출 뒤에 옮긴다.
                    if (compact) {
                      onClose();
                      window.setTimeout(() => replay.onJump(entry.frame!), 320);
                    } else {
                      replay.onJump(entry.frame!);
                    }
                  }
                : undefined
            }
          />
        ))}
      </ol>
    </>
  );
  return (
    <AnimatePresence>
      {open && !compact && (
        <motion.aside
          key="log-side"
          className="log-panel"
          aria-label={t("기록")}
          initial={{ opacity: 0, x: 32 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 32 }}
          transition={{ type: "spring", stiffness: 420, damping: 38 }}
        >
          {body}
        </motion.aside>
      )}
      {open && compact && (
        <motion.div key="log-modal" className="overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div
            className="zone-sheet log-sheet"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 380, damping: 36 }}
            onClick={(event) => event.stopPropagation()}
          >
            {body}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function LogRow({ entry, when, onJump }: { entry: LogEntry; when?: "past" | "current" | "future"; onJump?: () => void }) {
  if (entry.divider) {
    return (
      <li className={`log-divider ${when ? `is-${when}` : ""} ${onJump ? "is-jump" : ""}`} onClick={onJump}>
        <span>{entry.title}</span>
      </li>
    );
  }
  const jump = onJump
    ? {
        role: "button",
        tabIndex: 0,
        title: t("이 장면으로 이동"),
        onClick: onJump,
        onKeyDown: (event: KeyboardEvent) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          // 리플레이의 스페이스(재생·멈춤) 단축키로 번지지 않게 한다.
          event.preventDefault();
          event.stopPropagation();
          onJump();
        },
      }
    : {};
  return (
    <li className={`log-item is-${entry.side} ${when ? `is-${when}` : ""} ${onJump ? "is-jump" : ""}`} {...jump}>
      {entry.cards.length > 0 && (
        <span className="log-cards">
          {entry.cards.map((card, index) => (
            <LogCardThumb key={index} card={card} seq={entry.seq} index={index} />
          ))}
        </span>
      )}
      <span className="log-text">
        <strong>{entry.title}</strong>
        {entry.detail && <small>{entry.detail}</small>}
      </span>
      {entry.deltas.length > 0 && (
        <span className="log-deltas">
          {entry.deltas.map((delta, index) => (
            <b key={index} className={delta.amount > 0 ? "is-plus" : delta.amount < 0 ? "is-minus" : ""}>
              {delta.label} {delta.amount > 0 ? "+" : ""}
              {delta.amount}
            </b>
          ))}
        </span>
      )}
    </li>
  );
}

/** 기록 속 카드 그림. 누르거나 우클릭하면 카드 정보를 연다. */
export function LogCardThumb({ card, seq, index }: { card: LogCard; seq: number; index: number }) {
  // 보드에 보이지 않는 카드(상대 시작 패 등)도 그림·이름을 받아 온다. 이미 받은 카드는 다시 묻지 않는다.
  useEffect(() => {
    if (card.card_id != null) requestCards([card.card_id]);
  }, [card.card_id]);
  const board = {
    hidden: false,
    instance_id: `log-${seq}-${index}`,
    kind: "card",
    owner: card.owner ?? "p1",
    zone: "list",
    face_up: true,
    card_id: card.card_id ?? null,
    code: card.code ?? null,
    name: card.name,
  } as VisibleCard;
  const ref = { owner: board.owner, zone: board.zone, index: 0, instance_id: board.instance_id };
  return (
    // 카드 그림을 누르면 장면 이동 대신 카드 정보만 연다.
    <span onClick={(event) => event.stopPropagation()} onKeyDown={(event) => event.stopPropagation()}>
      <Card card={board} size="mini" detached onClick={() => showCardInfo({ card: board, ref })} />
    </span>
  );
}
