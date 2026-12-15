import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { liveUrl } from "../mode";
import type { Selections } from "../net/live";
import { reportIssue } from "../net/report";
import type { LegalAction, PlayEnvelope } from "../protocol";
import { perspective, usePlay, type ConvenienceItem } from "../store";
import { seconds, t } from "../i18n";

export type SystemSubmit = (
  action: LegalAction,
  selections?: Selections,
) => void;

const PAUSE_REASONS = [t("룰 확인"), t("자리 비움"), t("연결 문제")];

function systemActions(envelope: PlayEnvelope, type: string) {
  return envelope.legal_actions.filter((action) => action.type === type);
}

/** 기존 사이트 좌석 주소(/battlelog/simulator/<view>/<seat>/<token>/)를 새 클라이언트 주소로 바꾼다. */
function seatLink(
  envelope: PlayEnvelope,
  key: "player1_url" | "player2_url",
): string | null {
  const match = String(envelope[key] ?? "").match(
    /simulator\/([^/]+)\/(p[12])\/([^/]+)\/?$/,
  );
  if (!match) return null;
  return (
    location.origin +
    liveUrl({ view: match[1], seat: match[2] as "p1" | "p2", token: match[3] })
  );
}

/** 수동 대전을 예전 시뮬레이터 화면으로 연다(전용 패시브, 운영진 도구 등). */
function LegacyLink() {
  const query = new URLSearchParams(location.search);
  const view = query.get("game");
  const seat = query.get("seat");
  const token = query.get("token");
  if (!view) return null;
  const path =
    (seat === "p1" || seat === "p2") && token
      ? `/battlelog/simulator/${view}/${seat}/${token}/?legacy=1`
      : `/battlelog/simulator/${view}/?legacy=1`;
  return (
    <a className="btn-secondary menu-legacy" href={path}>
      {t("예전 화면으로 보기")}
    </a>
  );
}

function viewToken(): string {
  return new URLSearchParams(location.search).get("game") ?? "";
}

/** 자동 판정이 이상할 때 서버에 남기는 제보. 관리자 검수 화면에서 본다. */
function IssueReport() {
  const [text, setText] = useState("");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);
  const send = async () => {
    if (!text.trim()) return;
    setSending(true);
    try {
      const id = await reportIssue(text.trim());
      setText("");
      setStatus(t("제보했습니다 · {id}", { id }));
    } catch (error) {
      setStatus((error as Error).message);
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="menu-row">
      <span>{t("판정 문제 제보")}</span>
      <textarea
        className="menu-textarea"
        rows={3}
        maxLength={4000}
        value={text}
        placeholder={t("어떤 상황에서 무엇이 기대와 달랐는지 적어 주세요.")}
        onChange={(event) => setText(event.target.value)}
      />
      <div className="menu-buttons">
        <button
          type="button"
          className="btn-secondary"
          disabled={sending || !text.trim()}
          onClick={send}
        >
          {sending ? t("보내는 중…") : t("제보 보내기")}
        </button>
        {status && <span className="muted">{status}</span>}
      </div>
    </div>
  );
}

function CopyRow({ label, url }: { label: string; url: string }) {
  const flash = usePlay((s) => s.flash);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      flash(t("{label} 주소를 복사했습니다", { label }));
    } catch {
      flash(t("복사하지 못했습니다. 주소를 직접 선택해 주세요"));
    }
  };
  return (
    <div className="menu-copy">
      <span>{label}</span>
      <code>{url}</code>
      <button type="button" className="btn-secondary" onClick={copy}>
        {t("복사")}
      </button>
    </div>
  );
}

/** 대전 메뉴: 초대·관전 주소, 타이머 일시정지·재개, 되감기 요청, 기권 */
export function GameMenu({
  envelope,
  open,
  onClose,
  onSubmit,
  screen,
}: {
  envelope: PlayEnvelope | null;
  open: boolean;
  onClose: () => void;
  onSubmit: SystemSubmit;
  /** 맨 위에 붙는 화면 설정(연결 상태·연출 속도·효과음·기록·나가기) */
  screen?: ReactNode;
}) {
  // 편의성 세부: 메뉴 안에서 넘어가는 페이지. 메뉴를 닫으면 처음 화면으로 돌아간다.
  const [guide, setGuide] = useState(false);
  useEffect(() => {
    if (!open) setGuide(false);
  }, [open]);
  const close = () => {
    setGuide(false);
    onClose();
  };
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="overlay"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={close}
        >
          <motion.div
            className="zone-sheet game-menu"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 380, damping: 36 }}
            onClick={(event) => event.stopPropagation()}
          >
            <header>
              <h2>{guide ? t("편의성 세부") : t("메뉴")}</h2>
              <button type="button" className="btn-ghost" onClick={close}>
                {t("닫기")}
              </button>
            </header>
            {guide ? (
              <ConvenienceDetail onBack={() => setGuide(false)} />
            ) : (
              <>
                {screen}
                {envelope && (
                  <GameMenuSections
                    envelope={envelope}
                    onClose={close}
                    onSubmit={onSubmit}
                    onGuide={() => setGuide(true)}
                  />
                )}
              </>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function GameMenuSections({
  envelope,
  onClose,
  onSubmit,
  onGuide,
}: {
  envelope: PlayEnvelope;
  onClose: () => void;
  onSubmit: SystemSubmit;
  onGuide: () => void;
}) {
  const [confirmConcede, setConfirmConcede] = useState(false);
  const pause = systemActions(envelope, "pause_clock")[0];
  const resume = systemActions(envelope, "resume_clock")[0];
  const rewind = systemActions(envelope, "request_rewind")[0];
  const concede = systemActions(envelope, "concede")[0];
  const opponentLink =
    envelope.role === "p1" ? seatLink(envelope, "player2_url") : null;
  const spectate =
    location.origin + liveUrl({ view: viewToken(), seat: "", token: "" });
  const run = (action: LegalAction, selections?: Selections) => {
    onSubmit(action, selections);
    setConfirmConcede(false);
    onClose();
  };
  const seatedAutomatic = envelope.role !== "viewer" && envelope.mode === "automatic";
  return (
    <>
      <QuickConfirmRow />
      {seatedAutomatic && <ConvenienceRow onGuide={onGuide} />}
      <section>
        {opponentLink && <CopyRow label={t("상대 좌석")} url={opponentLink} />}
        <CopyRow label={t("관전")} url={spectate} />
        {envelope.mode === "manual" && <LegacyLink />}
      </section>
      {(pause || resume || rewind) && (
        <section>
          {pause && (
            <div className="menu-row">
              <span>{t("상대 타이머 일시정지")}</span>
              <div className="menu-buttons">
                {PAUSE_REASONS.map((reason) => (
                  <button
                    key={reason}
                    type="button"
                    className="btn-secondary"
                    onClick={() => run(pause, { reason })}
                  >
                    {reason}
                  </button>
                ))}
              </div>
            </div>
          )}
          {resume && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => run(resume)}
            >
              {t("타이머 재개")}
            </button>
          )}
          {rewind && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => run(rewind)}
            >
              {t("직전 행동 되감기 요청")}
            </button>
          )}
        </section>
      )}
      {envelope.role !== "viewer" && envelope.mode === "automatic" && (
        <section>
          <IssueReport />
        </section>
      )}
      {concede && (
        <section>
          {confirmConcede ? (
            <div className="menu-row is-danger">
              <span>{t("정말 기권할까요? 되돌릴 수 없습니다.")}</span>
              <div className="menu-buttons">
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setConfirmConcede(false)}
                >
                  {t("취소")}
                </button>
                <button
                  type="button"
                  className="btn-danger"
                  onClick={() => run(concede)}
                >
                  {t("기권")}
                </button>
              </div>
            </div>
          ) : (
            <button
              type="button"
              className="btn-danger"
              onClick={() => setConfirmConcede(true)}
            >
              {t("기권하기")}
            </button>
          )}
        </section>
      )}
    </>
  );
}

/** 타이머가 일시정지된 동안 보드 위에 띄운다. 재개는 양쪽 모두 할 수 있다. */
export function PauseNotice({
  envelope,
  onSubmit,
}: {
  envelope: PlayEnvelope;
  onSubmit: SystemSubmit;
}) {
  const clock = envelope.clocks;
  const resume = systemActions(envelope, "resume_clock")[0];
  if (!clock?.paused || envelope.engine_status.status !== "running")
    return null;
  const { me } = perspective(envelope);
  const who =
    envelope.role === "viewer"
      ? String(clock.paused_by ?? "").toUpperCase()
      : clock.paused_by === me
        ? t("내가")
        : t("상대가");
  return (
    <div className="pause-notice" role="status">
      <strong>{t("타이머 일시정지")}</strong>
      <span>
        {t("{who} 멈춤", { who })}
        {clock.pause_reason ? ` · ${clock.pause_reason}` : ""} ·{" "}
        {t("남은 {seconds}", { seconds: seconds(Number(clock.remaining_seconds ?? 0)) })}
      </span>
      {resume && (
        <button
          type="button"
          className="btn-primary"
          onClick={() => onSubmit(resume)}
        >
          {t("재개")}
        </button>
      )}
    </div>
  );
}

/** 상대가 되감기를 요청하면 수락·거절을 묻는다. */
export function RewindPrompt({
  envelope,
  onSubmit,
}: {
  envelope: PlayEnvelope;
  onSubmit: SystemSubmit;
}) {
  const answers = systemActions(envelope, "answer_rewind");
  if (!answers.length) return null;
  const accept = answers.find((action) => action.payload.accept === true);
  const decline = answers.find((action) => action.payload.accept === false);
  return (
    <div className="decision-backdrop">
      <section
        className="decision rewind-prompt"
        role="dialog"
        aria-label={t("되감기 요청")}
      >
        <header>
          <h2>{t("상대가 직전 행동 되감기를 요청했습니다")}</h2>
        </header>
        <footer>
          {decline && (
            <button
              type="button"
              className="btn-ghost"
              onClick={() => onSubmit(decline)}
            >
              {t("거절")}
            </button>
          )}
          {accept && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => onSubmit(accept)}
            >
              {t("수락")}
            </button>
          )}
        </footer>
      </section>
    </div>
  );
}

/** 설정 · 빠른 확정 */
function QuickConfirmRow() {
  const on = usePlay((s) => s.quickConfirm);
  const setOn = usePlay((s) => s.setQuickConfirm);
  return (
    <section>
      <label className="menu-row menu-toggle">
        <span>
          {t("빠른 확정")}
          <small className="muted">
            {t("카드를 옮기는 선택에서 옮겨야 할 장 수를 다 옮기면 확정 버튼 없이 바로 보냅니다.")}
          </small>
        </span>
        <input
          type="checkbox"
          checked={on}
          onChange={(event) => setOn(event.target.checked)}
        />
      </label>
    </section>
  );
}

/** 설정 · 편의성. 옆의 "세부"에서 항목별로 켜고 끌 수 있다. */
function ConvenienceRow({ onGuide }: { onGuide: () => void }) {
  const on = usePlay((s) => s.convenience);
  const setOn = usePlay((s) => s.setConvenience);
  return (
    <section>
      <div className="menu-row menu-toggle convenience-row">
        <label className="convenience-label">
          <span>
            {t("편의성")}
            <small className="muted">{t("일부 효과가 자동으로 결정됩니다")}</small>
          </span>
          <input type="checkbox" checked={on} onChange={(event) => setOn(event.target.checked)} />
        </label>
        <button type="button" className="btn-secondary convenience-guide-button" onClick={onGuide}>
          {t("세부")} ›
        </button>
      </div>
    </section>
  );
}

/** 편의성 세부 항목: 켰을 때 자동으로 처리되는 것들 */
const CONVENIENCE_ITEMS: { key: ConvenienceItem; card: string; rules: string[] }[] = [
  {
    key: "game_start",
    card: "게임 시작 시 효과",
    rules: ["게임 시작 시 유발된 효과들을 순서를 묻지 않고 모두 자동으로 발동합니다."],
  },
  {
    key: "safety_distance",
    card: "세이프티 디스턴스",
    rules: [
      "배틀 페이즈에 자신만 히트 또는 카운터하게 되면 효과를 \"발동하지 않기\"로 고릅니다.",
      "자신이 방어나 회피에 성공하게 되어도 효과를 \"발동하지 않기\"로 고릅니다.",
      "이렇게 \"발동하지 않기\"를 고른 턴에는, 다른 효과와 동시에 발동하지 않는 한 그 턴 동안 계속 \"발동하지 않기\"로 고릅니다.",
    ],
  },
  {
    key: "pandora_box",
    card: "판도라 박스",
    rules: [
      "사이드 덱에서의 효과(루멘 존에 배치)를 자동으로 발동합니다.",
      "루멘 존에서의 효과는 \"디제스터 원\" 상태가 아니면 자동으로 발동하고, \"디제스터 원\" 상태라면 \"발동하지 않기\"로 고릅니다.",
    ],
  },
];

function ConvenienceDetail({ onBack }: { onBack: () => void }) {
  const on = usePlay((s) => s.convenience);
  const setOn = usePlay((s) => s.setConvenience);
  const items = usePlay((s) => s.convenienceItems);
  const setItem = usePlay((s) => s.setConvenienceItem);
  return (
    <section className="convenience-guide">
      <button type="button" className="btn-ghost convenience-back" onClick={onBack}>
        ‹ {t("메뉴로 돌아가기")}
      </button>
      <label className="menu-row menu-toggle">
        <span>{t("편의성")}</span>
        <input type="checkbox" checked={on} onChange={(event) => setOn(event.target.checked)} />
      </label>
      <p className="muted">
        {t("편의성을 켜면 체크한 항목의 선택을 묻지 않고 바로 고릅니다. 다른 선택은 지금처럼 직접 고릅니다.")}
      </p>
      <ul className={`convenience-list${on ? "" : " convenience-off"}`}>
        {CONVENIENCE_ITEMS.map((item) => (
          <li key={item.key}>
            <label className="convenience-item">
              <strong>{t(item.card)}</strong>
              <input
                type="checkbox"
                checked={items[item.key]}
                onChange={(event) => setItem(item.key, event.target.checked)}
              />
            </label>
            <ul>
              {item.rules.map((rule) => (
                <li key={rule}>{t(rule)}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
