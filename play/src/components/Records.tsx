import { useEffect, useState } from "react";
import { LANGUAGE, t } from "../i18n";
import { replayUrl } from "../mode";
import { getJson } from "../net/http";
import { RESULT_LABELS, type RecordRow } from "./Replay";

interface RecordsResponse {
  records: RecordRow[];
  summary: { win: number; loss: number; draw: number } | null;
  login_required?: boolean;
}

/** 처음에 보여 줄 줄 수. 나머지는 "더 보기"로 편다. */
const FIRST_ROWS = 5;

function playedAt(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const locale = LANGUAGE === "ko" ? "ko-KR" : LANGUAGE === "ja" ? "ja-JP" : "en-US";
  return date.toLocaleString(locale, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function Portrait({ src, name }: { src?: string; name?: string }) {
  return src ? <img className="record-icon" src={src} alt="" title={name} /> : <span className="record-icon is-empty" aria-hidden="true" />;
}

/**
 * 로비의 전적 카드(서버 battlelog/play_records.py). 로그인한 계정의 최근 게임과 승패를 보여 주고,
 * 리플레이가 남은 게임은 다시 볼 수 있다. 로그인하지 않았으면 보이지 않는다.
 */
export function RecordsPanel() {
  const [data, setData] = useState<RecordsResponse | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    getJson<RecordsResponse>("/battlelog/play/api/records/")
      .then(setData)
      .catch(() => setData(null));
  }, []);

  if (!data || data.login_required) return null;
  const rows = expanded ? data.records : data.records.slice(0, FIRST_ROWS);
  const summary = data.summary;

  return (
    <section className="lobby-card lobby-records" aria-label={t("전적")}>
      <div className="lobby-card-head">
        <span className="lobby-kicker">{t("전적")}</span>
        {summary && (
          <span className="record-summary">
            {t("{win}승 {loss}패", { win: summary.win, loss: summary.loss })}
            {summary.draw > 0 && ` ${t("{n}무", { n: summary.draw })}`}
          </span>
        )}
      </div>
      {!data.records.length ? (
        <p className="muted">{t("아직 기록된 게임이 없습니다. 로그인한 채로 대전하면 전적과 리플레이가 남습니다.")}</p>
      ) : (
        <ol className="record-list">
          {rows.map((row) => {
            const details = [row.kind === "ai" ? "AI" : "", playedAt(row.started_at), row.turns > 0 ? t("{n}턴", { n: row.turns }) : ""];
            const content = (
              <>
                <span className={`record-result is-${row.result}`}>{RESULT_LABELS[row.result]}</span>
                <Portrait src={row.opponent.character.icon_img} name={row.opponent.character.name} />
                <span className="record-text">
                  <b>{row.opponent.name}</b>
                  <small>{details.filter(Boolean).join(" · ")}</small>
                </span>
                {row.replay && (
                  <span className="record-replay" aria-label={t("리플레이")} title={t("리플레이")}>
                    ▶
                  </span>
                )}
              </>
            );
            return (
              <li key={row.token}>
                {row.replay ? (
                  <a className="record-row" href={replayUrl({ token: row.token, seat: row.side })}>
                    {content}
                  </a>
                ) : (
                  <div className="record-row">{content}</div>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {data.records.length > FIRST_ROWS && (
        <button type="button" className="lobby-text-button" onClick={() => setExpanded((value) => !value)}>
          {expanded ? t("접기") : t("더 보기")}
        </button>
      )}
      <p className="record-note muted">{t("리플레이는 30일 동안 볼 수 있습니다.")}</p>
    </section>
  );
}
