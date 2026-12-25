import { viewerName } from "../viewerName";
import { motion } from "motion/react";
import { useState } from "react";
import { useFx, type PlaybackSpeed } from "../anim/fx";
import { LogPanel } from "./LogPanel";
import { setLogOpen, usePanels } from "./PanelToggle";
import { SoundSettings } from "./SoundSettings";
import { useBackdropSettings } from "../backdrops";
import { useFxStyle, type FxStyle } from "../fx/style";
import { FINISH_REASONS } from "../labels";
import { currentTarget, useLive } from "../net/live";
import { watchRandomGame } from "../net/watch";
import type { PlayEnvelope, TournamentLink } from "../protocol";
import { perspective, usePlay } from "../store";
import { GameMenu, type SystemSubmit } from "./SystemUi";
import { TutorialFinished, tutorialOf, useTutorial } from "./TutorialCoach";
import { sendPreparation } from "../prep/model";
import { matchScoreText } from "../matchFormat";
import { t } from "../i18n";

const STATUS_TEXT = {
  connecting: t("연결 중…"),
  open: "",
  reconnecting: t("다시 연결하는 중…"),
  closed: t("연결 끊김"),
} as const;

const SPEEDS: { value: PlaybackSpeed; label: string }[] = [
  { value: 1, label: "×1" },
  { value: 2, label: "×2" },
];

const FX_STYLES: { value: FxStyle; label: string }[] = [
  { value: "classic", label: "기존" },
  { value: "refined", label: "신규" },
];

/**
 * '나가기': 사이트의 시뮬레이터 시작 화면(/battlelog/simulator/)으로 돌아간다.
 * 앱(WebView)에서는 예전처럼 대전 클라이언트 로비 주소로 보내, 이미 배포된 앱도 대전 화면을 닫게 한다.
 */
function exitUrl(envelope?: PlayEnvelope | null): string {
  const inApp = typeof window !== "undefined" && "ReactNativeWebView" in window;
  if (inApp) return location.pathname;
  // 대회 대전은 시뮬레이터 로비 대신 대회 화면으로 나간다.
  return envelope?.tournament?.url || "/battlelog/simulator/";
}

/**
 * 실제 대전 화면 위쪽의 메뉴 버튼 하나. 보드를 가리지 않도록 버튼만 두고
 * 연결 상태·연출 속도·효과음·기록·나가기와 게임 메뉴는 누르면 열리는 시트에 모았다.
 * 연결이 끊겼거나 상대가 나갔으면 버튼에 점을 띄운다.
 */
export function LiveBar({ envelope, onSubmit }: { envelope: PlayEnvelope | null; onSubmit: SystemSubmit }) {
  const status = useLive((s) => s.status);
  const presence = useLive((s) => s.presence);
  const [menuOpen, setMenuOpen] = useState(false);
  // 기록은 Tab·눈 버튼(PanelToggle)으로도 열고 닫는다.
  const logOpen = usePanels((s) => s.logOpen);
  const away = opponentAway(envelope, presence);
  const alert = status !== "open" || away;
  return (
    <>
      <button
        type="button"
        className={`live-menu-btn ${alert ? "has-alert" : ""} ${status === "closed" ? "is-closed" : ""}`}
        aria-label={alert ? `${t("메뉴")} (${STATUS_TEXT[status] || t("상대 연결 끊김")})` : t("메뉴")}
        title={STATUS_TEXT[status] || (away ? t("상대 연결 끊김") : t("메뉴"))}
        onClick={() => setMenuOpen(true)}
      >
        <span aria-hidden="true" className="live-menu-icon">
          <i />
          <i />
          <i />
        </span>
        {alert && <span className="live-menu-dot" aria-hidden="true" />}
      </button>
      {envelope?.tournament?.judge && <JudgeBar envelope={envelope} />}
      {envelope && <LogPanel envelope={envelope} open={logOpen} onClose={() => setLogOpen(false)} />}
      <GameMenu
        envelope={envelope}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        onSubmit={onSubmit}
        screen={
          <ScreenSection
            envelope={envelope}
            onSubmit={onSubmit}
            onLog={() => {
              setMenuOpen(false);
              setLogOpen(true);
            }}
          />
        }
      />
    </>
  );
}

/**
 * 온라인 대회 운영자 관전 도구: 이전·다음 테이블로 바로 옮기고, 양쪽 카드 공개를 켜고 끈다.
 * 주소는 서버가 만든다(운영자 관전 토큰은 서버 비밀키로만 만들 수 있다).
 */
function JudgeBar({ envelope }: { envelope: PlayEnvelope }) {
  const tournament = envelope.tournament;
  const judge = tournament?.judge;
  if (!tournament || !judge) return null;
  return (
    <nav className="judge-bar" aria-label={t("운영자 관전")}>
      {judge.previous ? (
        <a className="judge-bar-btn" href={judge.previous.url} title={t("이전 테이블")}>
          ‹ {judge.previous.table}
        </a>
      ) : (
        <span className="judge-bar-btn is-disabled" aria-disabled="true">‹</span>
      )}
      <span className="judge-bar-table">{tournament.table}</span>
      {judge.next ? (
        <a className="judge-bar-btn" href={judge.next.url} title={t("다음 테이블")}>
          {judge.next.table} ›
        </a>
      ) : (
        <span className="judge-bar-btn is-disabled" aria-disabled="true">›</span>
      )}
      <a
        className={`judge-bar-btn judge-bar-reveal ${judge.reveal ? "is-on" : ""}`}
        href={judge.toggle_url}
        role="switch"
        aria-checked={judge.reveal}
        title={judge.reveal ? t("양쪽 카드를 가립니다") : t("양쪽 카드를 모두 봅니다")}
      >
        {judge.reveal ? t("카드 공개") : t("카드 비공개")}
      </a>
      <a className="judge-bar-btn" href={judge.judge_url} target="_blank" rel="noopener">
        {t("저지")}
      </a>
    </nav>
  );
}

function opponentAway(envelope: PlayEnvelope | null, presence: Partial<Record<string, number>> | null): boolean {
  if (!envelope || !presence || envelope.role === "viewer") return false;
  const { opp } = perspective(envelope);
  return envelope.controllers?.[opp] === "human" && (presence[opp] ?? 0) === 0;
}

/** 대회 운영자 관전이 아닌 일반 관전자: 다른 진행 중인 게임으로 바로 옮길 수 있다. */
function randomWatching(envelope: PlayEnvelope): boolean {
  return envelope.role === "viewer" && !envelope.tournament;
}

/** 대회 대전: 테이블 보드와 대회 정보 화면으로 바로 옮긴다. 나가도 게임은 계속 진행된다. */
function TournamentLinks({ tournament }: { tournament: TournamentLink }) {
  return (
    <div className="menu-buttons menu-tournament">
      {tournament.board_url && (
        <a className="btn-secondary" href={tournament.board_url}>
          {t("테이블 보드")}
        </a>
      )}
      <a className="btn-secondary" href={tournament.url}>
        {t("대회 정보")}
      </a>
    </div>
  );
}

function NextWatchButton() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const next = async () => {
    setBusy(true);
    setError(null);
    try {
      await watchRandomGame(currentTarget()?.view ?? "");
    } catch (exception) {
      setError((exception as Error).message);
      setBusy(false);
    }
  };
  return (
    <div className="menu-watch">
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => void next()}>
        {busy ? t("찾는 중…") : t("다른 게임 관전")}
      </button>
      {error && <span className="muted" role="status">{error}</span>}
    </div>
  );
}

/** 항복을 보낸 뒤 게임이 끝났다는 상태가 올 때까지(길어야 3초) 기다린다. 그 전에 나가면 명령이 끊길 수 있다. */
function waitForFinish(timeout = 3000): Promise<void> {
  const finished = () => usePlay.getState().envelope?.engine_status.status === "finished";
  if (finished()) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = setTimeout(done, timeout);
    const unsubscribe = usePlay.subscribe(() => {
      if (finished()) done();
    });
    function done() {
      clearTimeout(timer);
      unsubscribe();
      resolve();
    }
  });
}

/** 메뉴 맨 위: 연결 상태, 연출 속도, 효과음, 기록, 항복, 나가기 */
function ScreenSection({
  envelope,
  onLog,
  onSubmit,
}: {
  envelope: PlayEnvelope | null;
  onLog: () => void;
  onSubmit: SystemSubmit;
}) {
  const status = useLive((s) => s.status);
  // 항복은 서버가 진행 중인 게임의 플레이어에게만 준다(선택·확인 중에도 쓸 수 있다).
  const concede = envelope?.legal_actions.find((action) => action.type === "concede") ?? null;
  // "concede": 항복만 확인, "exit": 나가기 전에 항복할지 묻기
  const [confirm, setConfirm] = useState<"concede" | "exit" | null>(null);
  const [leaving, setLeaving] = useState(false);
  const surrender = async (thenExit: boolean) => {
    if (!concede) return;
    onSubmit(concede);
    setConfirm(null);
    if (!thenExit) return;
    setLeaving(true);
    await waitForFinish();
    location.assign(exitUrl(envelope));
  };
  const presence = useLive((s) => s.presence);
  const speed = useFx((s) => s.speed);
  const setSpeed = useFx((s) => s.setSpeed);
  return (
    <>
      <section className="menu-screen">
        <div className="menu-status">
          <span className={`live-status is-${status}`}>{STATUS_TEXT[status] || t("연결됨")}</span>
          {status === "open" && envelope && <PresenceChip envelope={envelope} presence={presence} />}
        </div>
        <div className="menu-buttons">
          {envelope && (
            <button type="button" className="btn-secondary" onClick={onLog}>
              {t("기록 보기")}
            </button>
          )}
          {concede && (
            <button type="button" className="btn-danger" disabled={leaving} onClick={() => setConfirm("concede")}>
              {t("항복")}
            </button>
          )}
          <a
            className="btn-secondary"
            href={exitUrl(envelope)}
            onClick={(event) => {
              // 진행 중인 게임에서 나가면 항복할지 먼저 묻는다. 그냥 나가도 게임은 이어진다.
              if (!concede) return;
              event.preventDefault();
              setConfirm("exit");
            }}
          >
            {t("나가기")}
          </a>
        </div>
        {confirm === "concede" && concede && (
          <div className="menu-row is-danger menu-confirm" role="alertdialog" aria-label={t("항복")}>
            <span>{t("정말 항복할까요? 되돌릴 수 없습니다.")}</span>
            <div className="menu-buttons">
              <button type="button" className="btn-ghost" onClick={() => setConfirm(null)}>
                {t("취소")}
              </button>
              <button type="button" className="btn-danger" onClick={() => void surrender(false)}>
                {t("항복")}
              </button>
            </div>
          </div>
        )}
        {confirm === "exit" && concede && (
          <div className="menu-row is-danger menu-confirm" role="alertdialog" aria-label={t("나가기")}>
            <span>{t("나가기 전에 항복할까요? 항복하지 않고 나가면 게임은 계속 진행됩니다.")}</span>
            <div className="menu-buttons">
              <button type="button" className="btn-ghost" onClick={() => setConfirm(null)}>
                {t("취소")}
              </button>
              <a className="btn-secondary" href={exitUrl(envelope)}>
                {t("그냥 나가기")}
              </a>
              <button type="button" className="btn-danger" onClick={() => void surrender(true)}>
                {t("항복하고 나가기")}
              </button>
            </div>
          </div>
        )}
        {leaving && <p className="muted menu-confirm">{t("항복하고 나가는 중…")}</p>}
        {envelope?.tournament && <TournamentLinks tournament={envelope.tournament} />}
        {envelope && randomWatching(envelope) && <NextWatchButton />}
      </section>
      <section>
        <div className="menu-row menu-toggle is-static">
          <span>{t("연출 속도")}</span>
          <div className="segmented menu-speed" role="radiogroup" aria-label={t("연출 속도")}>
            {SPEEDS.map((item) => (
              <button
                key={item.value}
                type="button"
                role="radio"
                aria-checked={speed === item.value}
                className={speed === item.value ? "is-active" : ""}
                onClick={() => setSpeed(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <CardFxToggle />
        <FxStyleSelector />
        <FlashSettings />
        <BackdropToggle />
        <SoundSettings />
      </section>
    </>
  );
}

/** 얼티밋 컷인, 카드별 효과 연출(밤의 장막, 블랙 다트 등). 끄면 일반 효과 팝업·판정 연출만 나온다. */
function CardFxToggle() {
  const cardFx = useFx((s) => s.cardFx);
  const setCardFx = useFx((s) => s.setCardFx);
  return (
    <label className="menu-row menu-toggle">
      <span>{t("카드 효과 연출")}</span>
      <input type="checkbox" checked={cardFx} onChange={(event) => setCardFx(event.target.checked)} />
    </label>
  );
}

/** 연출 스타일: 기존(기본값)과 원작 카드 톤에 맞춰 절제한 신규 스타일을 바꿔 본다. */
function FxStyleSelector() {
  const style = useFxStyle((s) => s.style);
  const setStyle = useFxStyle((s) => s.setStyle);
  return (
    <div className="menu-row menu-toggle is-static">
      <span>{t("연출 스타일")}</span>
      <div className="segmented menu-speed" role="radiogroup" aria-label={t("연출 스타일")}>
        {FX_STYLES.map((item) => (
          <button
            key={item.value}
            type="button"
            role="radio"
            aria-checked={style === item.value}
            className={style === item.value ? "is-active" : ""}
            onClick={() => setStyle(item.value)}
          >
            {t(item.label)}
          </button>
        ))}
      </div>
    </div>
  );
}

/** 화면 전체 섬광(플래티나·스타라이트·라이트닝 차지 등)의 세기 조절. 0%로 내리면 완전히 끈다. */
function FlashSettings() {
  const flash = useFxStyle((s) => s.flash);
  const setFlash = useFxStyle((s) => s.setFlash);
  const percent = Math.round(flash * 100);
  return (
    <div className="menu-sound">
      <div className="menu-row menu-toggle is-static">
        <span>{t("섬광 세기")}</span>
        <span className="muted">{percent <= 0 ? t("끔") : `${percent}%`}</span>
      </div>
      <div className="sound-row">
        <input
          type="range"
          min={0}
          max={100}
          step={10}
          value={percent}
          aria-label={t("섬광 세기")}
          onChange={(event) => setFlash(Number(event.target.value) / 100)}
        />
      </div>
    </div>
  );
}

/** 필드 뒤에 까는 그림: 플레이어가 고른 대전판과 패시브 상태(리타 레기온 축복 등)의 배경 */
function BackdropToggle() {
  const { enabled, setEnabled } = useBackdropSettings();
  return (
    <label className="menu-row menu-toggle">
      <span>{t("대전판·패시브 배경")}</span>
      <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
    </label>
  );
}

/** 사람 상대의 접속 여부. AI 상대는 표시하지 않는다. 관전자에게는 관전 인원을 보여 준다. */
function PresenceChip({
  envelope,
  presence,
}: {
  envelope: PlayEnvelope;
  presence: Partial<Record<string, number>> | null;
}) {
  if (!presence) return null;
  if (envelope.role === "viewer") {
    return <span className="btn-chip is-static">{t("관전 {n}", { n: presence.viewer ?? 0 })}</span>;
  }
  const { opp } = perspective(envelope);
  if (envelope.controllers?.[opp] !== "human") return null;
  const online = (presence[opp] ?? 0) > 0;
  return (
    <span className={`btn-chip is-static ${online ? "is-online" : "is-offline"}`}>
      {online ? t("상대 접속 중") : t("상대 연결 끊김")}
    </span>
  );
}

function ManualLink() {
  const target = currentTarget();
  if (!target) return null;
  const path = target.seat
    ? `/battlelog/simulator/${target.view}/${target.seat}/${target.token}/`
    : `/battlelog/simulator/${target.view}/`;
  return (
    <a className="btn-secondary" href={path}>
      {t("수동 모드로 이어하기")}
    </a>
  );
}

/** 대전 종료·중단 화면 */
export function GameOver({ envelope }: { envelope: PlayEnvelope | null }) {
  const fatal = useLive((s) => s.fatal);
  const [nextError, setNextError] = useState<string | null>(null);
  const status = envelope?.engine_status;
  const finished = status?.status === "finished";
  const tutorial = tutorialOf(envelope);
  const tutorialFinishSeen = useTutorial((s) => s.finishSeen);
  if (!fatal && !finished) return null;
  if (!fatal && tutorial?.status === "completed") {
    // 튜토리얼은 완료 메시지(코치)를 다 본 뒤에 완료 화면을 띄운다.
    return tutorialFinishSeen ? <TutorialFinished view={tutorial} /> : null;
  }
  let title = t("대전 중단");
  const match = !fatal ? envelope?.match ?? null : null;
  let matchTitle: string | null = null;
  let score: string | null = null;
  if (!fatal && envelope && status) {
    const { me } = perspective(envelope);
    if (!status.winner) title = t("무승부");
    else if (envelope.role === "viewer") title = t("{who} 승리", { who: viewerName(envelope, status.winner) });
    else title = status.winner === me ? t("승리") : t("패배");
    if (match) {
      score = matchScoreText(match, envelope.role === "viewer" ? "p1" : me);
      // 3판 2선승이 끝났으면 이번 게임보다 매치 결과를 크게 보여 준다.
      if ((match.format === "bo3" || match.format === "bestof") && match.over && match.winner) {
        matchTitle =
          envelope.role === "viewer"
            ? t("{who} 매치 승리", { who: viewerName(envelope, match.winner) })
            : match.winner === me
              ? t("매치 승리")
              : t("매치 패배");
      }
    }
  }
  // 단판·끝난 매치는 다음 게임이 없다(서버도 거절한다).
  const canContinue = !fatal && !!envelope?.preparation && envelope.role !== "viewer" && !match?.over;
  return (
    <motion.div className="game-over" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
      <div className="game-over-card">
        {matchTitle && <p className="game-over-match">{matchTitle}</p>}
        <h2>{matchTitle ? t("게임 {n}: {result}", { n: match?.game_number ?? 1, result: title }) : title}</h2>
        {score && <p className="game-over-score">{score}</p>}
        {fatal ? <p>{fatal}</p> : status?.reason ? <p className="muted">{FINISH_REASONS[String(status.reason)] ?? String(status.reason)}</p> : null}
        {nextError && <p className="lobby-error">{nextError}</p>}
        <div className="lobby-row">
          {/* 덱 준비가 있는 대전은 같은 상대와 다음 게임을 이어 할 수 있다 */}
          {canContinue && envelope && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => sendPreparation(envelope, "next_game").catch((error: Error) => setNextError(error.message))}
            >
              {match?.format === "bo3" || match?.format === "bestof" ? t("게임 {n} 준비", { n: match.game_number + 1 }) : t("다음 게임")}
            </button>
          )}
          {/* 엔진 오류로 수동 모드가 된 대전은 예전 화면에서 손으로 이어 갈 수 있다 */}
          {fatal && envelope?.mode === "manual" && <ManualLink />}
          {/* 대회 대전은 결과가 대회에 자동으로 들어간다. 새 대전 대신 대회 화면으로 돌아간다. */}
          {envelope?.tournament ? (
            <a className={canContinue ? "btn-secondary" : "btn-primary"} href={envelope.tournament.url}>
              {t("대회로 돌아가기")}
            </a>
          ) : (
            <a className={canContinue ? "btn-secondary" : "btn-primary"} href={location.pathname}>
              {t("새 대전")}
            </a>
          )}
        </div>
      </div>
    </motion.div>
  );
}
