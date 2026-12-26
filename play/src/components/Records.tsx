import { useCallback, useEffect, useState } from "react";
import { LANGUAGE, t } from "../i18n";
import { replayUrl } from "../mode";
import { getJson } from "../net/http";
import { RESULT_LABELS } from "./recordResult";
import type { RecordRow } from "./Replay";

interface Summary {
  win: number;
  loss: number;
  draw: number;
}

interface RecordsResponse {
  records: RecordRow[];
  summary: Summary | null;
  /** 상대 종류별 합계 */
  summary_by_kind?: { pvp: Summary; ai: Summary };
  login_required?: boolean;
}

interface SavedResponse {
  saved: RecordRow[];
  limit?: number;
  login_required?: boolean;
}

interface PublicResponse {
  replays: RecordRow[];
  next_offset: number | null;
}

type Tab = "recent" | "saved" | "public";
/** 상대 종류 필터: 사람끼리(pvp) · AI와 대전(ai) */
type KindFilter = "" | "pvp" | "ai";
/** 결과 필터(내 전적·저장 목록). 공개 목록은 누구 시점이냐에 따라 달라져 쓰지 않는다. */
type ResultFilter = "" | "win" | "loss";

const KIND_FILTERS: [KindFilter, string][] = [
  ["", t("전체")],
  ["pvp", t("플레이어")],
  ["ai", t("AI")],
];
const RESULT_FILTERS: [ResultFilter, string][] = [
  ["", t("모든 결과")],
  ["win", t("승리")],
  ["loss", t("패배")],
];

function matches(row: RecordRow, kind: KindFilter, result: ResultFilter): boolean {
  return (!kind || row.kind === kind) && (!result || row.result === result);
}

function FilterChips<T extends string>({ label, options, value, onChange }: { label: string; options: [T, string][]; value: T; onChange: (value: T) => void }) {
  return (
    <div className="record-chips" role="group" aria-label={label}>
      {options.map(([id, text]) => (
        <button key={id || "all"} type="button" aria-pressed={value === id} className={value === id ? "is-active" : ""} onClick={() => onChange(id)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/** 승패와 승률. 승률은 무승부를 빼고 센다. */
function SummaryText({ summary }: { summary: Summary }) {
  const decided = summary.win + summary.loss;
  return (
    <span className="record-summary">
      {t("{win}승 {loss}패", { win: summary.win, loss: summary.loss })}
      {summary.draw > 0 && ` ${t("{n}무", { n: summary.draw })}`}
      {decided > 0 && <small>{t("승률 {n}%", { n: Math.round((summary.win / decided) * 100) })}</small>}
    </span>
  );
}

/** 처음에 보여 줄 줄 수. 나머지는 "더 보기"로 편다. */
const FIRST_ROWS = 5;

function playedAt(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const locale = LANGUAGE === "ko" ? "ko-KR" : LANGUAGE === "ja" ? "ja-JP" : "en-US";
  return date.toLocaleString(locale, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function Portrait({ src, name }: { src?: string; name?: string }) {
  return src ? <img className="record-icon" src={src} alt={name ?? ""} title={name} /> : <span className="record-icon is-empty" aria-hidden="true" />;
}

/**
 * 전적·리플레이 한 줄.
 * 윗단은 양쪽 캐릭터 얼굴(왼쪽이 나 또는 그 시점, 오른쪽이 상대) 사이에 이름, 아랫단은 결과와 날짜.
 * - 내 전적(recent): 결과, "vs 상대", 날짜. 저장한 게임은 ★.
 * - 저장·공개 리플레이: 제목(없으면 "나 vs 상대")과 그 시점의 결과.
 * 내가 플레이한 게임의 상대가 로그인한 플레이어면 상대 얼굴 아래에 프로필 버튼을 둔다.
 */
function RecordLine({ row, titled }: { row: RecordRow; titled: boolean }) {
  const details = [
    row.kind === "ai" ? "AI" : "",
    playedAt(row.started_at),
    row.turns > 0 ? t("{n}턴", { n: row.turns }) : "",
  ];
  const versus = t("{me} vs {opponent}", { me: row.me.name, opponent: row.opponent.name });
  const heading = titled ? row.title || versus : t("vs {opponent}", { opponent: row.opponent.name });
  if (titled && row.title) details.unshift(versus);
  const content = (
    <>
      <span className="record-match">
        <Portrait src={row.me.character.icon_img} name={row.me.character.name} />
        <b title={heading}>{heading}</b>
        <Portrait src={row.opponent.character.icon_img} name={row.opponent.character.name} />
      </span>
      <span className={`record-result is-${row.result}`}>{RESULT_LABELS[row.result]}</span>
      <small className="record-details">{details.filter(Boolean).join(" · ")}</small>
      {row.public && (
        <span className="record-flag" title={t("공개한 리플레이")} aria-label={t("공개한 리플레이")}>
          🌐
        </span>
      )}
      {!titled && row.saved && (
        <span className="record-flag" title={t("저장한 리플레이")} aria-label={t("저장한 리플레이")}>
          ★
        </span>
      )}
      {row.replay && (
        <span className="record-replay" aria-label={t("리플레이")} title={t("리플레이")}>
          ▶
        </span>
      )}
      {row.opponent_profile_url && <span className="record-profile-space" aria-hidden="true" />}
    </>
  );
  return (
    <li className="record-item">
      {row.replay ? (
        <a className="record-row" href={replayUrl({ token: row.token, seat: row.side })}>
          {content}
        </a>
      ) : (
        <div className="record-row">{content}</div>
      )}
      {row.opponent_profile_url && (
        <a className="record-profile" href={row.opponent_profile_url} title={t("상대 프로필 보기")} aria-label={t("상대 프로필 보기")}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="8" r="4" />
            <path d="M4 20.5c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z" />
          </svg>
          <span>{t("프로필")}</span>
        </a>
      )}
    </li>
  );
}

function RecordList({ rows, titled, empty }: { rows: RecordRow[]; titled: boolean; empty: string }) {
  const [expanded, setExpanded] = useState(false);
  if (!rows.length) return <p className="muted record-empty">{empty}</p>;
  const shown = expanded ? rows : rows.slice(0, FIRST_ROWS);
  return (
    <>
      <ol className="record-list">
        {shown.map((row) => (
          <RecordLine key={`${row.token}-${row.side}`} row={row} titled={titled} />
        ))}
      </ol>
      {rows.length > FIRST_ROWS && (
        <button type="button" className="lobby-text-button" onClick={() => setExpanded((value) => !value)}>
          {expanded ? t("접기") : t("더 보기")}
        </button>
      )}
    </>
  );
}

/** 공개 리플레이: 다른 플레이어가 공개한 리플레이를 찾아 본다. 로그인하지 않아도 볼 수 있다. */
function PublicReplays({ kind }: { kind: KindFilter }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<RecordRow[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((q: string, offset: number, filter: KindFilter) => {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (filter) params.set("kind", filter);
    if (offset) params.set("offset", String(offset));
    getJson<PublicResponse>(`/battlelog/play/api/replays/public/?${params}`)
      .then((data) => {
        setError(null);
        setRows((current) => (offset && current ? [...current, ...data.replays] : data.replays));
        setNext(data.next_offset);
      })
      .catch((exception: Error) => setError(exception.message));
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => load(query, 0, kind), query ? 300 : 0);
    return () => clearTimeout(timer);
  }, [load, query, kind]);

  return (
    <>
      <input
        type="search"
        className="record-search"
        value={query}
        placeholder={t("제목, 플레이어, 캐릭터로 찾기")}
        aria-label={t("공개 리플레이 찾기")}
        onChange={(event) => setQuery(event.target.value)}
      />
      {error && <p className="muted record-empty">{error}</p>}
      {rows && (
        <ol className="record-list">
          {rows.map((row) => (
            <RecordLine key={`${row.token}-${row.side}`} row={{ ...row, public: false }} titled />
          ))}
        </ol>
      )}
      {rows && !rows.length && (
        <p className="muted record-empty">{query || kind ? t("찾는 리플레이가 없습니다.") : t("아직 공개된 리플레이가 없습니다.")}</p>
      )}
      {next !== null && (
        <button type="button" className="lobby-text-button" onClick={() => load(query, next, kind)}>
          {t("더 보기")}
        </button>
      )}
    </>
  );
}

/**
 * 로비의 전적·리플레이 카드(서버 battlelog/play_records.py).
 * - 최근: 로그인한 계정의 최근 게임과 승패. 리플레이는 30일 동안 남는다.
 * - 저장: 리플레이 화면에서 저장한 것. 보관 기간이 지나도 남는다.
 * - 공개: 플레이어가 공개한 리플레이. 로그인하지 않아도 보인다.
 */
export function RecordsPanel() {
  const [records, setRecords] = useState<RecordsResponse | null>(null);
  const [saved, setSaved] = useState<SavedResponse | null>(null);
  const [tab, setTab] = useState<Tab | null>(null);
  const [kind, setKind] = useState<KindFilter>("");
  const [result, setResult] = useState<ResultFilter>("");

  useEffect(() => {
    getJson<RecordsResponse>("/battlelog/play/api/records/")
      .then((data) => {
        setRecords(data);
        setTab((current) => current ?? (data.login_required ? "public" : "recent"));
      })
      .catch(() => setTab((current) => current ?? "public"));
  }, []);

  const signedIn = !!records && !records.login_required;
  useEffect(() => {
    if (tab !== "saved" || saved) return;
    getJson<SavedResponse>("/battlelog/play/api/replays/saved/")
      .then(setSaved)
      .catch(() => setSaved({ saved: [] }));
  }, [saved, tab]);

  if (!tab) return null;
  // 고른 상대 종류의 합계(결과 필터와는 상관없다)
  const summary = kind ? records?.summary_by_kind?.[kind] : records?.summary;
  const tabs: [Tab, string][] = signedIn
    ? [
        ["recent", t("최근")],
        ["saved", t("저장")],
        ["public", t("공개")],
      ]
    : [];

  return (
    <section className="lobby-card lobby-records" aria-label={t("전적과 리플레이")}>
      <div className="lobby-card-head">
        <span className="lobby-kicker">{signedIn ? t("전적과 리플레이") : t("공개 리플레이")}</span>
        {summary && tab === "recent" && <SummaryText summary={summary} />}
      </div>
      {tabs.length > 0 && (
        <div className="record-tabs" role="tablist">
          {tabs.map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? "is-active" : ""} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </div>
      )}
      <div className="record-filters">
        <FilterChips label={t("상대")} options={KIND_FILTERS} value={kind} onChange={setKind} />
        {tab !== "public" && <FilterChips label={t("결과")} options={RESULT_FILTERS} value={result} onChange={setResult} />}
      </div>
      {tab === "recent" && records && (
        <>
          <RecordList
            key={`${kind}-${result}`}
            rows={records.records.filter((row) => matches(row, kind, result))}
            titled={false}
            empty={
              records.records.length
                ? t("조건에 맞는 게임이 없습니다.")
                : t("아직 기록된 게임이 없습니다. 로그인한 채로 대전하면 전적과 리플레이가 남습니다.")
            }
          />
          <p className="record-note muted">{t("리플레이는 30일 동안 볼 수 있습니다. 리플레이 화면에서 저장하면 계속 남습니다.")}</p>
        </>
      )}
      {tab === "saved" &&
        (saved ? (
          <>
            <RecordList
              key={`${kind}-${result}`}
              rows={saved.saved.filter((row) => matches(row, kind, result))}
              titled
              empty={saved.saved.length ? t("조건에 맞는 리플레이가 없습니다.") : t("저장한 리플레이가 없습니다. 리플레이 화면의 ☆ 저장으로 남겨 둘 수 있습니다.")}
            />
            {saved.limit && <p className="record-note muted">{t("{n}개까지 저장할 수 있습니다.", { n: saved.limit })}</p>}
          </>
        ) : (
          <p className="muted record-empty">{t("불러오는 중…")}</p>
        ))}
      {tab === "public" && <PublicReplays kind={kind} />}
    </section>
  );
}
