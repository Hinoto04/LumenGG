import { AnimatePresence, motion } from "motion/react";
import { useState, type ReactNode } from "react";
import { liveUrl } from "../mode";
import type { Selections } from "../net/live";
import { reportIssue } from "../net/report";
import type { LegalAction, PlayEnvelope } from "../protocol";
import { perspective, usePlay } from "../store";
import { seconds, t } from "../i18n";
import { saveAutoActivate, usePlayerSettings } from "../autoActivate";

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

/**
 * 설정 · 자동 발동 기술. 펼치면 카드 이름을 줄마다 적는 칸이 나온다.
 * 계정에 저장하므로 로그인했거나(앱은 앱 계정) 이 자리에 계정이 있어야 쓸 수 있다.
 */
function AutoActivateSettings() {
  const available = usePlayerSettings((s) => s.available);
  const names = usePlayerSettings((s) => s.autoActivate);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const saved = names.join("\n");
  const value = text ?? saved;
  const save = async () => {
    setSaving(true);
    try {
      const list = await saveAutoActivate(value);
      setText(null);
      setStatus(list.length ? t("저장했습니다 · {n}장", { n: list.length }) : t("저장했습니다"));
    } catch (error) {
      setStatus((error as Error).message);
    } finally {
      setSaving(false);
    }
  };
  return (
    <section className="auto-activate">
      <button
        type="button"
        className="menu-row menu-toggle auto-activate-head"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span>
          {t("자동 발동 기술 설정")}
          <small className="muted">
            {available === false
              ? t("로그인하면 사용할 수 있습니다.")
              : names.length
                ? t("{n}장 자동 발동", { n: names.length })
                : t("혼자 뜬 임의 효과를 항상 발동할 카드를 정합니다.")}
          </small>
        </span>
        <span aria-hidden className="auto-activate-caret">
          {open ? "▴" : "▾"}
        </span>
      </button>
      {open &&
        (available ? (
          <div className="menu-row">
            <small className="muted">
              {t("카드 이름을 한 줄에 하나씩 적으면, 그 카드의 임의 효과만 발동 선택에 떴을 때 항상 \"발동\"을 고릅니다. 여러 효과가 함께 떠서 순서를 고를 때는 그대로 묻습니다.")}
            </small>
            <textarea
              className="menu-textarea"
              rows={4}
              value={value}
              placeholder={t("예) 나찰염희")}
              aria-label={t("자동 발동할 카드 이름")}
              onChange={(event) => {
                setText(event.target.value);
                setStatus("");
              }}
            />
            <div className="menu-buttons">
              <button type="button" className="btn-secondary" disabled={saving || value === saved} onClick={save}>
                {saving ? t("저장하는 중…") : t("저장")}
              </button>
              {status && <span className="muted">{status}</span>}
            </div>
          </div>
        ) : (
          <p className="muted auto-activate-note">
            {available === false ? t("로그인한 플레이어만 계정에 설정을 저장해 쓸 수 있습니다.") : t("불러오는 중…")}
          </p>
        ))}
    </section>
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
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="overlay"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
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
              <h2>{t("메뉴")}</h2>
              <button type="button" className="btn-ghost" onClick={onClose}>
                {t("닫기")}
              </button>
            </header>
            {screen}
            {envelope && (
              <GameMenuSections
                envelope={envelope}
                onClose={onClose}
                onSubmit={onSubmit}
              />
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
}: {
  envelope: PlayEnvelope;
  onClose: () => void;
  onSubmit: SystemSubmit;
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
  return (
    <>
      <QuickConfirmRow />
      {envelope.role !== "viewer" && envelope.mode === "automatic" && <AutoActivateSettings />}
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
