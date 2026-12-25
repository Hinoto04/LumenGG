import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef } from "react";
import type { BoardCard, CardRef, DecisionOption, LegalAction, PlayEnvelope, VisibleCard, ZoneName } from "../protocol";
import { moveCard } from "../net/optimistic";
import { triggerLabel, ZONE_LABELS } from "../labels";
import { actionSeat, perspective, refKey, usePlay, type ConvenienceItem } from "../store";
import { Card } from "./Card";
import { ClockBadge } from "./Clock";
import { setDecisionHidden, usePanels } from "./PanelToggle";
import { t } from "../i18n";

export type SubmitAction = (action: LegalAction, selections?: { selected?: string[]; reason?: string; mute_turn?: boolean }) => void;

/**
 * 카드를 옮기는 선택(손패 제한 버리기, 효과로 카드 이동 …): 모든 선택지가 카드이고 도착 존을 알면
 * 선택 창을 띄우지 않고 보드에서 끌어 옮긴다. 옮긴 카드는 확정 전까지 도착 존에 노란 테두리로
 * 보이고(stageDecision), 다시 끌거나 눌러서 되돌릴 수 있다.
 */
export function movesOnBoard(options: DecisionOption[]): boolean {
  // 튜토리얼은 고를 카드가 정해져 있고 화면을 덮어 안내하므로, 끌어 옮기지 않고 선택 창에서 고른다.
  if (usePlay.getState().envelope?.tutorial) return false;
  const cards = options.filter((option) => option.ui?.card);
  // 카드가 아닌 선택지(예: 사이드 보충의 "보충하지 않음")는 위쪽 안내의 버튼으로 고른다.
  return cards.length > 0 && cards.every((option) => option.ui.to_zone);
}

/** 옮긴 카드가 공개되는 존 */
const FACE_UP_ZONES = new Set<ZoneName>(["list", "break", "ultimate"]);

/**
 * 고른 카드들을 도착 존으로 옮긴 화면용 상태. 서버에는 확정할 때 한꺼번에 보낸다.
 * 보드 모드가 아니면(선택 창으로 고르는 선택) 그대로 돌려준다.
 */
export function stageDecision(envelope: PlayEnvelope, picks: string[]): PlayEnvelope {
  const candidates = decisionCandidates(envelope);
  if (!candidates.action || !picks.length || !movesOnBoard([...candidates.options.values()])) return envelope;
  const moving = [...candidates.options.values()]
    .filter((option) => picks.includes(option.id))
    // 같은 존에서 여러 장을 뺄 때 위치가 밀리지 않게 뒤에서부터
    .sort((a, b) => b.ui.card!.index - a.ui.card!.index);
  if (!moving.length) return envelope;
  const copy = structuredClone(envelope);
  for (const option of moving) {
    const ref = option.ui.card!;
    const zone = option.ui.to_zone!;
    moveCard(copy, { ref, instanceId: ref.instance_id }, { owner: ref.owner, zone }, FACE_UP_ZONES.has(zone) ? true : undefined);
  }
  return copy;
}

/** 확정 전에 옮겨 둔 카드들의 instance id */
export function stagedIds(envelope: PlayEnvelope | null, picks: string[]): Set<string> {
  const ids = new Set<string>();
  if (!envelope) return ids;
  const first = comboFirstId(envelope);
  if (first) ids.add(first);
  if (!picks.length) return ids;
  const candidates = decisionCandidates(envelope);
  if (!movesOnBoard([...candidates.options.values()])) return ids;
  for (const option of candidates.options.values()) {
    const id = option.ui.card?.instance_id;
    if (id && picks.includes(option.id)) ids.add(String(id));
  }
  return ids;
}

/**
 * 콤보: 1콤보 카드를 고르고 2콤보 카드를 고르기 전. 서버는 두 장을 함께 받을 때까지 1콤보 카드를
 * 손패에 두므로, 화면에서는 배틀 존에 놓아 두고(노란 테두리) 되돌리기(cancel_combo_first)를 받는다.
 */
export function comboFirstId(envelope: PlayEnvelope | null): string | null {
  const action = envelope?.legal_actions.find((item) => item.type === "select_combo_followup");
  const proposal = action?.payload?.proposal as { card_instance_ids?: string[] } | undefined;
  return proposal?.card_instance_ids?.[0] ?? null;
}

export function comboCancelAction(envelope: PlayEnvelope | null): LegalAction | null {
  return envelope?.legal_actions.find((item) => item.type === "cancel_combo_first") ?? null;
}

/** 고른 1콤보 카드를 배틀 존에 놓은 화면용 상태 */
export function stageCombo(envelope: PlayEnvelope): PlayEnvelope {
  const id = comboFirstId(envelope);
  if (!id) return envelope;
  const followup = envelope.legal_actions.find((item) => item.type === "select_combo_followup");
  const me = followup ? actionSeat(envelope, followup) : perspective(envelope).me;
  if (envelope.state.players[me].zones.battle.some((card) => !card.hidden && card.instance_id === id)) return envelope;
  const copy = structuredClone(envelope);
  moveCard(copy, { instanceId: id }, { owner: me, zone: "battle" }, true);
  return copy;
}

/** 끌어 놓기: 이미 고른 카드면 그대로 두고, 아니면 고른다(놓았는데 선택이 풀리지 않게). */
export function addDecisionPick(id: string, maximum: number) {
  if (!usePlay.getState().decisionPicks.includes(id)) toggleDecisionPick(id, maximum);
}

/** 선택 창과 보드가 함께 쓰는 선택 토글. 하나만 고르면 바꿔 끼운다. */
export function toggleDecisionPick(id: string, maximum: number) {
  const current = usePlay.getState().decisionPicks;
  let next: string[];
  if (current.includes(id)) next = current.filter((item) => item !== id);
  else if (maximum <= 1) next = [id];
  else next = current.length >= maximum ? current : [...current, id];
  usePlay.getState().setDecisionPicks(next);
}

export interface DecisionCandidates {
  /** refKey → 그 카드를 고르는 선택지 id */
  byRef: Map<string, string>;
  /** refKey → 선택지(도착 존 힌트 ui.to_zone 포함) */
  options: Map<string, DecisionOption>;
  /** 카드 instance id → 선택지. 옮겨 둔 카드(위치가 바뀜)도 찾을 수 있다. */
  byInstance: Map<string, DecisionOption>;
  minimum: number;
  maximum: number;
  action: LegalAction | null;
}

/** 보드 카드 → 그 카드를 고르는 선택지. 내가 고르는 선택이 있을 때만. */
export function decisionCandidates(envelope: PlayEnvelope): DecisionCandidates {
  const result: DecisionCandidates = { byRef: new Map(), options: new Map(), byInstance: new Map(), minimum: 1, maximum: 1, action: null };
  const action = envelope.legal_actions.find((item) => item.ui.kind === "decision");
  const decision = envelope.pending_decision;
  if (!action || (decision && decision.owner !== actionSeat(envelope, action))) return result;
  for (const option of action.options ?? decision?.options ?? []) {
    if (!option.ui?.card) continue;
    result.byRef.set(refKey(option.ui.card), option.id);
    result.options.set(refKey(option.ui.card), option);
    if (option.ui.card.instance_id) result.byInstance.set(String(option.ui.card.instance_id), option);
  }
  result.minimum = Number(action.minimum ?? decision?.minimum ?? 1);
  result.maximum = Number(action.maximum ?? decision?.maximum ?? 1);
  result.action = action;
  return result;
}

/** 보드에 보이는 카드(옮겨 둔 카드 포함) → 그 카드를 고르는 선택지 */
export function optionForCard(candidates: DecisionCandidates, ref: CardRef | Pick<CardRef, "owner" | "zone" | "index">, card: BoardCard): DecisionOption | undefined {
  if (!card.hidden && (card as VisibleCard).instance_id) {
    const found = candidates.byInstance.get(String((card as VisibleCard).instance_id));
    if (found) return found;
    if (candidates.byInstance.size) return undefined;
  }
  return candidates.options.get(refKey(ref));
}

/** "N From"의 N: 옮겨야 할 장 수 */
export function requiredText(minimum: number, maximum: number): string {
  return minimum === maximum || minimum <= 0 && maximum <= 1 ? String(maximum) : `${minimum}~${maximum}`;
}

/**
 * 선택지를 한 줄(넘치면 줄바꿈)에 놓는다. 존별로 줄을 나누면 동시에 유발된 효과가 많을 때
 * 창이 너무 길어지므로, 존은 카드 오른쪽 위 표시(zoneTag)로 알린다. 카드가 아닌 선택지는 마지막에.
 */
export function orderOptions(options: DecisionOption[]): DecisionOption[] {
  return [...options.filter((option) => option.ui?.card), ...options.filter((option) => !option.ui?.card)];
}

/**
 * 효과의 발동 방식. 임의 효과는 발동하지 않을 수 있고 강제 효과는 반드시 해결한다.
 * - 해결 순서 선택(effect_order): 선택지마다 서버가 effect_mode(optional·mandatory)를 준다.
 * - 임의 효과 하나(optional_effect): "발동" 선택지가 그 임의 효과다.
 */
function effectMode(kind: string | undefined, option: DecisionOption): "optional" | "mandatory" | null {
  if (kind === "effect_order") return option.effect_mode === "optional" ? "optional" : "mandatory";
  if (kind === "optional_effect" && option.id === "accept") return "optional";
  return null;
}

export function EffectModeTag({ mode }: { mode: "optional" | "mandatory" }) {
  return (
    <span className={`effect-mode is-${mode}`} title={mode === "optional" ? t("발동하지 않을 수 있는 효과") : t("반드시 해결하는 효과")}>
      {mode === "optional" ? t("임의") : t("강제")}
    </span>
  );
}

/** 카드가 있는 존: "내 손패", "상대 리스트" … */
function zoneTag(ref: CardRef, me: string): string {
  const zone = ZONE_LABELS[ref.zone] ?? ref.zone;
  return ref.owner === me ? t("내 {zone}", { zone }) : t("상대 {zone}", { zone });
}

export function optionCard(envelope: PlayEnvelope, option: DecisionOption): BoardCard | null {
  const ref = option.ui?.card;
  if (!ref) return null;
  const board = envelope.state.players[ref.owner]?.zones[ref.zone]?.[ref.index] ?? null;
  // 대응 없음 강제 레디처럼 서버가 고르는 사람에게만 카드 정보를 함께 준 선택지는
  // 보드에서 뒷면이어도 그 정보를 보여 준다.
  const disclosed = option.card as BoardCard | undefined;
  if ((!board || board.hidden) && disclosed && typeof disclosed === "object" && !disclosed.hidden) {
    return { ...disclosed, kind: "card", owner: ref.owner, zone: ref.zone, face_up: true, hidden: false } as BoardCard;
  }
  return board;
}

/**
 * 효과 선택 창. 선택지가 카드면 카드로, 아니면 버튼으로 보여 준다.
 * minimum~maximum개를 고르면 확정할 수 있다. 보드를 보려고 잠시 접을 수 있다.
 */
export function DecisionPanel({
  envelope,
  action,
  busy,
  onSubmit,
}: {
  envelope: PlayEnvelope;
  action: LegalAction;
  busy: boolean;
  onSubmit: SubmitAction;
}) {
  const decision = envelope.pending_decision;
  const convenienceOn = usePlay((s) => s.convenience);
  const convenienceItems = usePlay((s) => s.convenienceItems);
  // 설정 · 편의성: 서버가 숨기라고 한 선택지(루멘·배틀 페이즈 외의 음양순환극 무진)는 없는 것처럼 다룬다.
  const hideRule = decision?.convenience_rule as ConvenienceItem | undefined;
  const hideIds =
    convenienceOn && Array.isArray(decision?.convenience_hide) && !(hideRule && hideRule in convenienceItems && !convenienceItems[hideRule])
      ? decision.convenience_hide.map(String)
      : null;
  const options = useMemo(() => {
    const all = action.options ?? decision?.options ?? [];
    return hideIds ? all.filter((option) => !hideIds.includes(String(option.id))) : all;
  }, [action, decision, hideIds?.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const minimum = Number(action.minimum ?? decision?.minimum ?? 1);
  const maximum = Number(action.maximum ?? decision?.maximum ?? 1);
  const decisionId = String(decision?.id ?? action.action_id);
  const selected = usePlay((s) => s.decisionPicks);
  const setSelected = usePlay((s) => s.setDecisionPicks);
  const collapsed = usePlay((s) => s.decisionCollapsed);
  const setCollapsed = usePlay((s) => s.setDecisionCollapsed);
  const setInspect = usePlay((s) => s.setInspect);

  // 카드를 옮기는 선택이면(예: 손패 제한 버리기 → 리스트) 선택 창으로 덮지 않고 보드에서 끌어 옮긴다.
  const onBoard = movesOnBoard(options);
  // 새 선택 창이 뜬 순간의 선택은 직전 선택 창의 것이다(초기화는 다음 렌더에 반영).
  // 빠른 확정이 이 값을 보내면 직전에 고른 카드(예: 브레이크 보충 카드)가 그대로 제출된다.
  const staleSelection = useRef<string[] | null>(null);
  useEffect(() => {
    staleSelection.current = selected;
    const valid = new Set(options.map((option) => option.id));
    // 임의 효과(발동/발동하지 않음)는 아무것도 고르지 않은 채로 연다. 기본값(발동하지 않음)을
    // 미리 골라 두면 "발동"을 누르지 않고 확정해 발동 기회를 놓친다(부스터 펀치 ② 제보).
    // 시간 초과 시 기본값 처리는 서버가 그대로 한다.
    const startEmpty = onBoard || decision?.kind === "optional_effect";
    setSelected(startEmpty ? [] : (decision?.default ?? []).filter((id) => valid.has(id)).slice(0, maximum));
    setCollapsed(onBoard);
  }, [decisionId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Tab·눈 버튼으로 숨긴 선택 창은 새 선택이 오면 다시 보인다.
  const hidden = usePanels((s) => s.decisionHidden);
  useEffect(() => {
    setDecisionHidden(false);
  }, [decisionId]);

  const toggle = (id: string) => toggleDecisionPick(id, maximum);

  // 발동하지 않기: 임의 효과 하나(발동/발동하지 않음)는 "발동하지 않음"을 선택지 대신 확정 옆 버튼으로 둔다.
  // 임의 효과만 동시에 뜬 해결 순서 선택은 아무것도 발동하지 않을 수 있음을 같은 버튼으로 알린다.
  const kind = decision?.kind;
  const singleOptional = kind === "optional_effect" && options.some((option) => option.id === "decline");
  const allOptionalOrder =
    kind === "effect_order" && minimum === 0 && options.length > 0 && options.every((option) => option.effect_mode === "optional");
  const canDecline = singleOptional || allOptionalOrder;
  const shownOptions = singleOptional ? options.filter((option) => option.id !== "decline") : options;
  const decline = () => onSubmit(action, { selected: singleOptional ? ["decline"] : [] });

  // 발동하지 않기 버튼이 있으면 확정은 고른 효과를 발동할 때만 쓴다(빈 확정과 헷갈리지 않게).
  const ready =
    selected.length >= minimum &&
    selected.length <= maximum &&
    (!canDecline || (selected.length > 0 && !selected.includes("decline")));

  // 빠른 확정(설정): 옮겨야 할 장 수(최대)를 다 옮기면 바로 보낸다. 같은 선택은 한 번만 보낸다.
  const quickConfirm = usePlay((s) => s.quickConfirm);
  const autoSent = useRef<string | null>(null);
  useEffect(() => {
    if (!quickConfirm || !onBoard || busy || autoSent.current === decisionId) return;
    if (selected === staleSelection.current) return;
    if (selected.length === maximum && selected.length >= minimum && selected.length > 0) {
      autoSent.current = decisionId;
      onSubmit(action, { selected });
    }
  }, [quickConfirm, onBoard, busy, selected, maximum, minimum, decisionId, action, onSubmit]);
  // 똑같은 개수 표시 토큰(거미·단검) 몇 장을 고르는 선택은 엔진이 고를 카드를 정해 준다(auto_select).
  // 어느 것을 골라도 같으므로 묻지 않고 바로 보낸다.
  const autoSelect = decision?.auto_select;
  useEffect(() => {
    if (!Array.isArray(autoSelect) || !autoSelect.length || busy || autoSent.current === decisionId) return;
    autoSent.current = decisionId;
    onSubmit(action, { selected: autoSelect.map(String) });
  }, [autoSelect, busy, decisionId, action, onSubmit]);
  // 설정 · 편의성: 결과가 뻔한 발동 여부 선택은 서버가 붙인 힌트(convenience)대로 바로 보낸다.
  // 게임 시작 시 유발된 효과는 순서를 묻지 않고 모두 발동한다(순서가 결과에 거의 영향이 없다).
  // 힌트가 속한 세부 항목을 꺼 두었으면 따르지 않는다.
  const hintRule = decision?.convenience_rule as ConvenienceItem | undefined;
  const hinted =
    hintRule && hintRule in convenienceItems && !convenienceItems[hintRule] ? undefined : decision?.convenience;
  // 발동 여부 선택은 "발동" 선택지에만 유발 이벤트가 붙어 있다.
  const gameStartOn = convenienceItems.game_start;
  const gameStartAccept =
    gameStartOn &&
    kind === "optional_effect" &&
    options.some((option) => option.id === "accept" && option.trigger_event === "game_start");
  const gameStartOrder =
    gameStartOn &&
    kind === "effect_order" &&
    options.length > 0 &&
    options.every((option) => option.trigger_event === "game_start");
  // X-05 자동 장착·섭리의 궤 먼저 발동: 서버가 고른 선택지를 그대로 보낸다.
  const hintedSelect =
    hintRule && hintRule in convenienceItems && !convenienceItems[hintRule]
      ? undefined
      : decision?.convenience_select;
  const autoSelection =
    convenienceOn && Array.isArray(hintedSelect) && hintedSelect.length ? hintedSelect.map(String) : null;
  const autoChoice = !convenienceOn
    ? null
    : kind === "optional_effect" && hinted && options.some((option) => option.id === hinted)
      ? hinted
      : hideIds && kind === "effect_order" && options.length === 1 && options[0].effect_mode !== "optional"
        ? String(options[0].id)
        : gameStartAccept
        ? "accept"
        : gameStartOrder
          ? String(options[0].id)
          : null;
  useEffect(() => {
    if (!autoChoice || busy || autoSent.current === decisionId) return;
    autoSent.current = decisionId;
    onSubmit(action, { selected: [autoChoice] });
  }, [autoChoice, busy, decisionId, action, onSubmit]);
  useEffect(() => {
    if (!autoSelection || busy || autoSent.current === decisionId) return;
    autoSent.current = decisionId;
    onSubmit(action, { selected: autoSelection });
  }, [autoSelection, busy, decisionId, action, onSubmit]);
  const destination = options.find((option) => option.ui?.to_zone)?.ui.to_zone;
  const fromPile = options.some((option) => option.ui?.card && !["hand", "list", "battle"].includes(option.ui.card.zone));
  const hintText = onBoard
    ? t("빨간 테두리(From)에서 파란 테두리(To)로 카드를 끌어 옮기세요") +
      (fromPile ? t(" · 더미의 카드는 펼친 패널에서 끌어 옵니다") : "") +
      (selected.length ? t(" · 노란 테두리 카드는 다시 끌거나 눌러 되돌립니다") : "")
    : options.some((option) => option.ui?.to_zone)
      ? t("{zone}(으)로 끌어 놓거나 눌러서 고르세요", { zone: ZONE_LABELS[destination!] })
      : t("빛나는 카드를 눌러서 고르세요");
  const { me } = perspective(envelope);
  const countHint = singleOptional
    ? t("발동하려면 효과를 고르고 확정하세요")
    : allOptionalOrder
      ? t("먼저 발동할 효과를 고르세요. 모두 발동하지 않을 수도 있습니다")
      : kind === "effect_order"
        ? t("먼저 해결할 효과를 고르세요")
        : maximum <= 1
          ? minimum === 0
            ? t("고르지 않아도 됩니다")
            : t("하나를 고르세요")
          : minimum === maximum
            ? t("{n}개를 고르세요", { n: minimum })
            : t("{min}~{max}개를 고르세요", { min: minimum, max: maximum });
  const modes = new Set(shownOptions.map((option) => effectMode(kind, option)).filter(Boolean));
  // 유발 효과를 고르는 창이면 어떤 타이밍에 유발된 효과인지 창 위에 적는다.
  const triggers =
    kind === "effect_order" || kind === "optional_effect"
      ? [...new Set(shownOptions.map((option) => triggerLabel(option)).filter(Boolean))]
      : [];
  const declineButton = canDecline && (
    <button type="button" className="btn-ghost decision-decline" disabled={busy} onClick={decline}>
      {t("발동하지 않기")}
    </button>
  );

  // 임의 효과를 고른 상태면 그 효과를 이번 턴 동안 묻지 않게 할 수 있다(그 카드의 그 효과만).
  // 튜토리얼은 각본대로 진행하므로 내지 않는다.
  const picked = selected.length === 1 ? shownOptions.find((option) => option.id === selected[0]) : undefined;
  const muteButton = picked && effectMode(kind, picked) === "optional" && !envelope.tutorial && (
    <button
      type="button"
      className="btn-ghost decision-mute"
      disabled={busy}
      title={t("이 카드의 이 효과는 이번 턴에 다시 유발되어도 발동하지 않고 묻지 않습니다")}
      onClick={() => onSubmit(action, { selected, mute_turn: true })}
    >
      {t("이번 턴 발동하지 않기")}
    </button>
  );

  // 자동 발동을 보내기 전·보내는 중에는 선택 창을 띄우지 않는다. 보내기에 실패해 같은 선택이
  // 남아 있으면(보낸 뒤 busy가 풀림) 창을 띄워 직접 고르게 한다.
  if ((autoChoice || autoSelection) && (autoSent.current !== decisionId || busy)) return null;
  // 서버는 뒷면 카드 선택지를 요청마다 섞어 "뒷면 카드 N"으로 보낸다. 번호가 손패 자리처럼 보이므로 알려 준다.
  const shuffled = shownOptions.filter((option) => String(option.id).includes("-hidden-")).length > 1;

  if (hidden) return null;

  return (
    <AnimatePresence>
      {collapsed && (
        <motion.div
          key="hint"
          className="decision-hint"
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
          role="status"
        >
          <strong>{decision?.prompt || action.label}</strong>
          <span>{hintText}</span>
          {onBoard && (
            <span className="decision-hint-count">
              {selected.length} / {requiredText(minimum, maximum)}
            </span>
          )}
          <span className="decision-hint-buttons">
            {onBoard &&
              options
                .filter((option) => !option.ui?.card)
                .map((option) => (
                  <button
                    key={option.id}
                    type="button"
                    className="btn-ghost"
                    disabled={busy}
                    onClick={() => onSubmit(action, { selected: [option.id] })}
                  >
                    {option.label || option.id}
                  </button>
                ))}
            {onBoard && selected.length > 0 && (
              <button type="button" className="btn-ghost" onClick={() => setSelected([])}>
                {t("모두 되돌리기")}
              </button>
            )}
            {muteButton}
            {declineButton}
            <button type="button" className="btn-ghost" onClick={() => setCollapsed(false)}>
              {t("목록으로 보기")}
            </button>
            {onBoard && (
              <button
                type="button"
                className="btn-primary"
                disabled={!ready || busy}
                onClick={() => onSubmit(action, { selected })}
              >
                {busy ? t("보내는 중…") : t("확정")}
              </button>
            )}
          </span>
        </motion.div>
      )}
      {!collapsed && (
        <motion.div
          className="decision-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <motion.section
            className="decision"
            role="dialog"
            aria-label={t("효과 선택")}
            initial={{ y: 40, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 40, opacity: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 34 }}
          >
            <header>
              {triggers.length > 0 && (
                <p className="decision-trigger">
                  <span className="decision-trigger-kicker">{t("유발 타이밍")}</span>
                  {triggers.map((label) => (
                    <span key={label} className="decision-trigger-chip">
                      {label}
                    </span>
                  ))}
                </p>
              )}
              <h2>
                {singleOptional && <EffectModeTag mode="optional" />}
                {decision?.prompt || action.label}
              </h2>
              <span className="muted">
                {countHint}
                {maximum > 1 ? ` · ${t("{n}개 선택", { n: selected.length })}` : ""}
              </span>
              {shuffled && <span className="decision-shuffled">{t("뒷면 카드의 순서는 매번 섞입니다")}</span>}
              {kind === "effect_order" && (
                <span className="effect-mode-legend">
                  {modes.has("optional") && (
                    <span>
                      <EffectModeTag mode="optional" /> {t("발동하지 않아도 됨")}
                    </span>
                  )}
                  {modes.has("mandatory") && (
                    <span>
                      <EffectModeTag mode="mandatory" /> {t("반드시 해결")}
                    </span>
                  )}
                </span>
              )}
              <ClockBadge envelope={envelope} />
            </header>
            <div className="decision-group">
            <div className="decision-options">
              {orderOptions(shownOptions).map((option) => {
                const card = optionCard(envelope, option);
                const mode = effectMode(kind, option);
                // 임의 효과 하나: 어느 카드의 효과인지 잘 보이도록 카드를 크게 띄우고 버튼에 카드 이름을 붙인다.
                const featured = singleOptional && option.id === "accept" && !!card;
                const cardName = card && !card.hidden ? String((card as VisibleCard).name ?? "") : "";
                const isOn = selected.includes(option.id);
                const ref = option.ui?.card;
                return (
                  <div
                    key={option.id}
                    className={`decision-option ${isOn ? "is-selected" : ""} ${card ? "has-card" : ""} ${mode ? `is-${mode}` : ""} ${featured ? "is-featured" : ""}`}
                  >
                    {card && ref && (
                      <span className="decision-card">
                        <Card
                          card={card}
                          size={featured ? "large" : "board"}
                          selected={isOn}
                          detached
                          onClick={() => toggle(option.id)}
                        />
                        <span className={`decision-zone ${ref.owner === me ? "is-mine" : "is-theirs"}`}>{zoneTag(ref, me)}</span>
                      </span>
                    )}
                    <button type="button" className="decision-label" onClick={() => toggle(option.id)}>
                      {mode && kind === "effect_order" && <EffectModeTag mode={mode} />}
                      {featured && cardName ? t("{card} 발동", { card: cardName }) : option.label || option.id}
                    </button>
                    {card && ref && (
                      <button type="button" className="decision-info" onClick={() => setInspect({ card, ref })}>
                        {t("카드 보기")}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
            </div>
            {!!decision?.unavailable_options?.length && (
              <div className="decision-group decision-unavailable">
                <h3 className="decision-group-title">{t("고를 수 없음")}</h3>
                <div className="decision-options">
                  {decision.unavailable_options.map((option) => (
                    <div key={option.id} className="decision-option is-disabled">
                      <button type="button" className="decision-label" disabled aria-disabled>
                        {option.label}
                      </button>
                      <span className="decision-reason">{option.reason}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <footer>
              <button type="button" className="btn-ghost" onClick={() => setCollapsed(true)}>
                {options.some((option) => option.ui?.card) ? t("보드에서 고르기") : t("보드 보기")}
              </button>
              {muteButton}
              {declineButton}
              <button
                type="button"
                className="btn-primary"
                disabled={!ready || busy}
                onClick={() => onSubmit(action, { selected })}
              >
                {busy ? t("보내는 중…") : t("확정")}
              </button>
            </footer>
          </motion.section>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
