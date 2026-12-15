import { useEffect, useState } from "react";
import { t } from "../i18n";
import { PHASE_LABELS } from "../labels";
import { liveUrl } from "../mode";
import { getJson } from "../net/http";
import { lastGame } from "../net/lastGame";
import type { Side } from "../protocol";

/** GET /battlelog/play/api/active-games/ (서버 battlelog/play_active.py) */
interface ActiveGame {
  view_token: string;
  seat: Side;
  seat_token: string;
  url: string;
  status: "playing" | "preparing";
  kind: "ai" | "pvp";
  opponent: { name: string; character: { name?: string; icon_img?: string } };
  turn: number;
  phase: string;
}

interface ResumeRow {
  key: string;
  href: string;
  title: string;
  detail: string;
  icon?: string;
}

function gameRow(game: ActiveGame): ResumeRow {
  const phase = PHASE_LABELS[game.phase] ?? "";
  const detail =
    game.status === "preparing"
      ? t("덱 준비 중")
      : game.turn
        ? [t("{n}턴", { n: game.turn }), phase].filter(Boolean).join(" · ")
        : "";
  return {
    key: `${game.view_token}-${game.seat}`,
    // 서버가 준 주소는 /battlelog/play/ 기준이다. 이 클라이언트의 주소(언어 등)로 다시 만든다.
    href: liveUrl({ view: game.view_token, seat: game.seat, token: game.seat_token }),
    title: t("vs {name}", { name: game.opponent.name }) + (game.kind === "ai" ? " (AI)" : ""),
    detail,
    icon: game.opponent.character.icon_img,
  };
}

/**
 * 진행 중인 대전 이어하기. 로그인했으면 이 계정이 앉은 대전을 서버에서 받아(다른 기기에서 시작한 것 포함)
 * PC에서 하던 대전을 휴대폰에서, 휴대폰에서 하던 대전을 PC에서 이어 둔다. 로그인하지 않았으면
 * 이 기기에서 마지막으로 앉은 자리(localStorage)만 보인다.
 */
export function ResumePanel() {
  const [rows, setRows] = useState<ResumeRow[]>(() => {
    const local = lastGame();
    return local ? [{ key: `${local.view}-${local.seat}`, href: liveUrl(local), title: t("진행 중이던 대전이 있습니다."), detail: "" }] : [];
  });

  useEffect(() => {
    let cancelled = false;
    getJson<{ games: ActiveGame[]; login_required?: boolean }>("/battlelog/play/api/active-games/")
      .then((data) => {
        if (cancelled || data.login_required) return;
        // 계정 목록이 기준이다. 비어 있으면 이 기기에 남은 자리(계정 없이 시작한 대전 등)를 그대로 둔다.
        const server = data.games.map(gameRow);
        if (server.length) setRows(server);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  if (!rows.length) return null;
  if (rows.length === 1 && !rows[0].detail && !rows[0].icon) {
    return (
      <section className="lobby-card lobby-resume">
        <p>{rows[0].title}</p>
        <a className="btn-primary" href={rows[0].href}>
          {t("이어하기")}
        </a>
      </section>
    );
  }
  return (
    <section className="lobby-card lobby-resume is-list" aria-label={t("진행 중인 대전")}>
      <span className="lobby-kicker">{t("진행 중인 대전")}</span>
      <ul className="resume-list">
        {rows.map((row) => (
          <li key={row.key}>
            {row.icon ? <img className="record-icon" src={row.icon} alt="" /> : <span className="record-icon is-empty" aria-hidden="true" />}
            <span className="record-text">
              <b>{row.title}</b>
              {row.detail && <small>{row.detail}</small>}
            </span>
            <a className="btn-primary" href={row.href}>
              {t("이어하기")}
            </a>
          </li>
        ))}
      </ul>
      <p className="record-note muted">{t("같은 계정으로 로그인한 다른 기기에서 시작한 대전도 여기서 이어 둘 수 있습니다.")}</p>
    </section>
  );
}
