import { panelStyle, profileOf } from "../profile";
import { opponentName, viewerName } from "../viewerName";
import { AnimatePresence, animate as animateValue, motion, useAnimate } from "motion/react";
import { useEffect, useLayoutEffect, useMemo, useRef, type CSSProperties, type ReactNode } from "react";
import { isStateCounterToken, type BoardCard, type LegalAction, type PlayEnvelope, type PlayerState, type ProfilePanel, ProfilePicture, type Side, type VisibleCard, type ZoneName } from "../protocol";
import { PHASE_LABELS, PHASE_ORDER, PILE_ZONES, SINGLE_ZONES, ZONE_LABELS } from "../labels";
import { cardActions, indexActions, perspective, refKey, showCardInfo, usePlay, type ActionIndex } from "../store";
import { useFx } from "../anim/fx";
import { statKey } from "../anim/stats";
import { Card } from "./Card";
import { dragPlan, insideSource, targetAt } from "../dragMoves";
import { isManual, submitAction, useLive } from "../net/live";
import { ClockBadge } from "./Clock";
import { CharmSmoke } from "./CharmSmoke";
import { useFxStyle } from "../fx/style";
import { ManualDock, manualStatusText } from "./Manual";
import { PracticeDock } from "./Practice";
import { useCompact } from "./Selection";
import {
  comboCancelAction,
  comboFirstId,
  decisionCandidates,
  movesOnBoard,
  optionForCard,
  stagedIds,
  toggleDecisionPick,
} from "./Decision";
import { Floats } from "./FxLayer";
import { FieldBoard, PassiveBackdrop } from "./PassiveBackdrop";
import { traitsNegated } from "../backdrops";
import { AppImage } from "./AppImage";
import { playFxSound } from "../sound/sfx";
import { ZoneDock, pileMovable } from "./ZoneDock";
import { OutsidePileButton } from "./OutsidePile";
import { outsideAvailable } from "../dragMoves";
import { UsableTray } from "./UsableTray";
import { gwiseomCatches, sendCatchChain } from "../catchChain";
import { BattlePeek, toggleBattlePeek } from "./BattlePeek";
import { passiveItems } from "../passives";
import { setDecisionHidden } from "./PanelToggle";
import { t, cardCount } from "../i18n";

interface BoardProps {
  envelope: PlayEnvelope;
  onAction: (action: LegalAction) => void;
  /** 명령 결과를 기다리는 중이면 조작을 막는다. */
  busy?: boolean;
}

export function Board({ envelope, onAction, busy }: BoardProps) {
  const { me, opp } = perspective(envelope);
  const compact = useCompact();
  const actions = useMemo(() => indexActions(envelope.legal_actions), [envelope.legal_actions]);
  const state = envelope.state;
  return (
    <div
      className={`board role-${envelope.role} ${busy ? "is-busy" : ""} ${envelope.practice?.enabled ? "is-practice" : ""}`}
      aria-busy={busy || undefined}
      onPointerDown={(event) => {
        // 빈 곳을 누르면 카드 선택을 푼다.
        if (!(event.target as HTMLElement).closest(".card, button")) usePlay.getState().setSelected(null);
      }}
    >
      <OpponentHand player={state.players[opp]} side={opp} actions={actions} onAction={onAction} practice={!!envelope.practice?.enabled} />
      <Field side={opp} player={state.players[opp]} actions={actions} envelope={envelope} onAction={onAction} />
      <MidLine envelope={envelope} me={me} actions={actions} />
      <Field side={me} player={state.players[me]} actions={actions} envelope={envelope} onAction={onAction} mine />
      <MyHand
        side={me}
        player={state.players[me]}
        actions={actions}
        onAction={onAction}
        tray={compact ? <UsableTray envelope={envelope} actions={actions} onAction={onAction} /> : null}
      />
      <ZoneDock envelope={envelope} actions={actions} onAction={onAction} />
      {compact && <BattlePeek envelope={envelope} actions={actions} onAction={onAction} />}
      {envelope.practice?.enabled && <PracticeDock envelope={envelope} />}
      {isManual(envelope) ? (
        envelope.practice?.enabled ? null : <ManualDock envelope={envelope} />
      ) : (
        <ActionDock envelope={envelope} actions={actions} onAction={onAction} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

/**
 * 카드 누르기·끌기.
 * - 누르기: PC는 선택(위에 사용 버튼, 왼쪽에 정보), 모바일은 확대 보기 모달. 효과 선택 후보는 고르기.
 * - 끌기: 출발 영역 밖으로 나가면 도착 영역(B)과 출발 영역(A)만 남기고 어둡게 덮는다(DragMask).
 *   B에 놓으면 항상 그 영역으로 옮기는 행동을 실행한다(dragMoves.ts).
 */
export function useCardHandlers(side: Side, zone: ZoneName, actions: ActionIndex, onAction: (action: LegalAction) => void) {
  const compact = useCompact();
  const selected = usePlay((s) => s.selected);
  const picks = usePlay((s) => s.decisionPicks);
  const envelope = usePlay((s) => s.envelope);
  const candidates = useMemo(() => (envelope ? decisionCandidates(envelope) : null), [envelope]);
  const staged = useMemo(() => stagedIds(envelope, picks), [envelope, picks]);
  const selectedKey = selected ? refKey(selected.ref) : null;
  return (card: BoardCard, index: number) => {
    const ref = { owner: side, zone, index };
    const key = refKey(ref);
    const select = () => {
      if (compact) usePlay.getState().setInspect({ card, ref });
      else usePlay.getState().setSelected(selectedKey === key ? null : { card, ref });
    };
    // 끌어 놓았는데 같은 자리로 가는 행동이 여럿(예: 콤보 속도 선택 호신장·포르티시모)이면
    // 고르는 창을 연다. 누르기(select)처럼 토글하면, 끌기 전에 이미 선택돼 있던 카드는
    // 놓는 순간 선택이 풀려 속도 선택지가 뜨지 않고 손패로 돌아간다.
    const open = () => {
      if (compact) usePlay.getState().setInspect({ card, ref });
      else usePlay.getState().setSelected({ card, ref });
    };
    const optionId = candidates ? optionForCard(candidates, ref, card)?.id : undefined;
    const cancelCombo = envelope && !card.hidden && card.instance_id === comboFirstId(envelope) ? comboCancelAction(envelope) : null;
    const plan = envelope ? dragPlan(envelope, ref, card, onAction, open) : null;
    const dragHandlers = plan
      ? {
          start: () => {
            usePlay.getState().setSelected(null);
            usePlay.getState().setDrag({ ...plan, active: false });
          },
          move: (point: { x: number; y: number }) => {
            const drag = usePlay.getState().drag;
            if (drag && !drag.active && !insideSource(drag, point)) usePlay.getState().setDrag({ ...drag, active: true });
          },
          end: (point: { x: number; y: number }) => {
            const drag = usePlay.getState().drag;
            usePlay.getState().setDrag(null);
            if (!drag || useLive.getState().busy) return;
            // 끄는 동안 합법 행동이 바뀌었을 수 있으므로 시작할 때의 계획이 아니라 지금 계획으로 찾는다.
            targetAt(plan, point)?.run();
          },
        }
      : undefined;
    if (cancelCombo) {
      // 고른 1콤보 카드: 눌러서(또는 손패로 끌어서) 다시 고른다.
      return { playable: false, selected: false, staged: true, selectKey: key, onClick: () => onAction(cancelCombo), dragHandlers };
    }
    if (optionId && candidates) {
      // 효과 선택의 후보 카드: 누르면 고르고, 도착 존 힌트가 있으면 끌어 놓아도 고른다.
      return {
        playable: !picks.includes(optionId),
        selected: false,
        staged: !card.hidden && staged.has(String(card.instance_id)),
        selectKey: key,
        onClick: () => toggleDecisionPick(optionId, candidates.maximum),
        dragHandlers,
      };
    }
    return {
      playable: cardActions(actions, ref, card).length > 0,
      selected: selectedKey === key,
      selectKey: key,
      onClick: select,
      dragHandlers,
    };
  };
}

function OpponentHand({
  player,
  side,
  actions,
  onAction,
  practice,
}: {
  player: PlayerState;
  side: Side;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
  /** 훈련장: 상대 손패도 내 손패처럼 눌러 쓰고 끌어 옮긴다. */
  practice: boolean;
}) {
  const handlers = useCardHandlers(side, "hand", actions, onAction);
  const cards = player.zones.hand;
  return (
    <div className="opp-hand" data-drop-owner={side} data-drop-zone="hand" aria-label={t("상대 손패 {n}장", { n: cards.length })}>
      {cards.map((card, index) => (
        <Card
          key={card.hidden ? `${side}-hand-${index}` : String(card.instance_id)}
          card={card}
          size="mini"
          style={{ rotate: (index - (cards.length - 1) / 2) * -4 }}
          // 공개된 상대 손패(시작 패 확인, 예지)는 눌러서도 정보를 본다. onClick이 없으면 버튼이 비활성이 된다.
          {...(practice
            ? handlers(card, index)
            : {
                onClick: card.hidden ? undefined : () => showCardInfo({ card, ref: { owner: side, zone: "hand", index, instance_id: card.instance_id } }),
                selectKey: `${side}:hand:${index}`,
              })}
        />
      ))}
      <span className="count-badge">{cards.length}</span>
    </div>
  );
}

/** 패시브 전부: 카운터는 수치(상한이 있으면 n/상한), 상태는 켜짐·꺼짐(꺼짐은 흐리게) */
function PassiveBadges({ side, player, manual }: { side: Side; player: PlayerState; manual: boolean }) {
  const items = passiveItems(player, manual);
  if (!items.length) return null;
  return (
    <span className="passive-badges">
      {items.map((item) => (
        <i
          key={item.key}
          data-passive={item.key}
          data-tutorial={`${side}.passive.${item.key}`}
          className={`is-${item.kind} ${item.kind === "state" && !item.value ? "is-off" : ""} ${
            item.kind === "counter" && !item.value ? "is-zero" : ""
          } ${item.active ? "is-active" : ""}`}
          title={item.active ? t("{label} (활성)", { label: item.label }) : item.label}
        >
          {item.label}
          {item.kind === "counter" && <b>{item.max ? `${item.value}/${item.max}` : String(item.value)}</b>}
          {item.kind === "value" && <b>{String(item.value)}</b>}
        </i>
      ))}
    </span>
  );
}

/** 초상에 적을 플레이어명. 훈련장은 한 사람이 양쪽을 움직이므로 적지 않는다. */
function playerNameOf(envelope: PlayEnvelope, side: Side): string | undefined {
  if (envelope.role === "viewer" && envelope.viewer_players) return viewerName(envelope, side);
  return envelope.practice?.enabled ? undefined : profileOf(envelope, side)?.name || opponentName(envelope, side);
}

function Portrait({
  player,
  side,
  active,
  playerName,
  panel,
  frame,
  onOpen,
}: {
  player: PlayerState;
  /** 캐릭터 이름 앞에 적는 플레이어명(로그인한 플레이어와 관전 화면) */
  playerName?: string;
  /** 플레이어가 마이페이지에서 고른 프로필 패널. 초상 뒤에 깐다. */
  panel?: ProfilePanel | null;
  /** 얼굴 둘레의 테두리 */
  frame?: ProfilePicture | null;
  side: Side;
  active: boolean;
  onOpen?: () => void;
}) {
  const hit = useFx((s) => s.shake[side]);
  const [scope, animate] = useAnimate<HTMLDivElement>();
  useEffect(() => {
    if (hit && scope.current) void animate(scope.current, { x: [0, -9, 8, -5, 3, 0] }, { duration: 0.42 });
  }, [hit, animate, scope]);
  const character = player.character ?? {};
  // 날아오는 숫자(anim/stats.ts)가 닿기 전까지는 바뀌기 전 값을 보여 준다.
  const heldHp = useFx((s) => s.statHold[statKey(side, "hp")]?.value);
  const heldFp = useFx((s) => s.statHold[statKey(side, "fp")]?.value);
  const hp = heldHp ?? player.hp;
  const fp = heldFp ?? player.fp;
  const maxHp = Number(player.initial_hp ?? 5000) || 5000;
  const hpRatio = Math.max(0, Math.min(1, hp / maxHp));
  const color = character.color ? String(character.color) : undefined;
  const face = character.icon_img || character.img;
  return (
    <div
      ref={scope}
      className={`portrait side-${side} ${active ? "is-active" : ""} ${onOpen ? "is-clickable" : ""} ${panel?.background ? "has-panel" : ""}`}
      data-tutorial={`${side}.hp`}
      style={{ "--char-color": color, ...panelStyle(panel) } as CSSProperties}
      role={onOpen ? "button" : undefined}
      tabIndex={onOpen ? 0 : undefined}
      aria-label={onOpen ? t("HP·FP·패시브 조정") : undefined}
      onClick={onOpen}
      onKeyDown={onOpen ? (event) => (event.key === "Enter" || event.key === " ") && onOpen() : undefined}
    >
      {hit && (
        <motion.i
          key={hit}
          className="portrait-hit"
          initial={{ opacity: 0.75 }}
          animate={{ opacity: 0 }}
          transition={{ duration: 0.6 }}
        />
      )}
      <Floats side={side} />
      {character.img && <AppImage className="portrait-body" src={String(character.img)} alt="" draggable={false} />}
      <div className={`portrait-face ${frame?.image ? "has-frame" : ""}`}>
        {face ? (
          <AppImage src={String(face)} alt="" draggable={false} />
        ) : (
          <span>{String(character.name ?? side).slice(0, 1)}</span>
        )}
        {frame?.image && <img className="portrait-frame" src={frame.image} alt="" draggable={false} />}
      </div>
      <div className="portrait-info">
        {playerName ? (
          <span className="portrait-name is-player" title={`${playerName} · ${String(character.name ?? "")}`}>
            {playerName}
            <small>{String(character.name ?? "")}</small>
          </span>
        ) : (
          <span className="portrait-name">{String(character.name ?? player.name)}</span>
        )}
        <div className="hp-bar" aria-label={`HP ${hp}`}>
          {/* 닳은 만큼 잠깐 남았다가 따라 줄어드는 게이지 */}
          <motion.i
            className="hp-trail"
            initial={false}
            animate={{ width: `${hpRatio * 100}%` }}
            transition={{ duration: 0.6, delay: 0.35, ease: "easeInOut" }}
          />
          <motion.i className="hp-fill" initial={false} animate={{ width: `${hpRatio * 100}%` }} transition={{ duration: 0.4, ease: "easeOut" }} />
          <CountingNumber value={hp} />
        </div>
        <span className="fp" title="FP" data-tutorial={`${side}.fp`}>
          FP <CountingNumber value={fp} />
          {active && (
            <i className="priority-badge" data-tutorial="priority">
              {t("우선권")}
            </i>
          )}
        </span>
        <PassiveBadges side={side} player={player} manual={!!onOpen} />
      </div>
    </div>
  );
}

/** 값이 바뀌면 옛 값에서 새 값까지 숫자를 세어 바꾼다(HP 감소·FP 증감이 눈에 보이게). */
function CountingNumber({ value }: { value: number }) {
  const ref = useRef<HTMLElement>(null);
  const shown = useRef(value);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const from = shown.current;
    if (from === value) {
      element.textContent = String(value);
      return;
    }
    element.textContent = String(from);
    const controls = animateValue(from, value, {
      duration: Math.min(0.7, 0.25 + Math.abs(value - from) / 4000),
      ease: "easeOut",
      onUpdate: (current) => {
        shown.current = Math.round(current);
        element.textContent = String(shown.current);
      },
      onComplete: () => {
        shown.current = value;
      },
    });
    return () => {
      controls.stop();
      shown.current = value;
      element.textContent = String(value);
    };
  }, [value]);
  // 글자는 위 효과가 직접 쓴다(React가 다시 그려도 세는 도중 값으로 덮지 않게).
  return <b ref={ref} />;
}

interface FieldProps {
  side: Side;
  player: PlayerState;
  actions: ActionIndex;
  envelope: PlayEnvelope;
  onAction: (action: LegalAction) => void;
  mine?: boolean;
}

/** 매혹이 놓여 서로의 특성이 무효가 되는 순간 한 번 소리를 낸다(두 필드 중 내 쪽에서만). 처음 그릴 때는 내지 않는다. */
function useCharmSound(negated: boolean, mine: boolean) {
  const previous = useRef(negated);
  const cardFx = useFx((s) => s.cardFx);
  useEffect(() => {
    if (cardFx && mine && negated && !previous.current) playFxSound("viola_charm");
    previous.current = negated;
  }, [negated, mine, cardFx]);
}

/** 부쿠키가 건 서리 상태(상대에게 거는 상태): 그 쪽 배틀 존 카드 가장자리에 성에가 낀다 */
function isFrosted(player: PlayerState): boolean {
  const entry = player.passive_state?.frost as { value?: unknown } | undefined;
  return entry?.value === true || entry?.value === "true" || entry?.value === "on";
}

function Field({ side, player, actions, envelope, onAction, mine }: FieldProps) {
  const battleHandlers = useCardHandlers(side, "battle", actions, onAction);
  const listHandlers = useCardHandlers(side, "list", actions, onAction);
  const priority = envelope.state.priority_player === side;
  const compact = useCompact();
  const negated = traitsNegated(envelope.state.players);
  useCharmSound(negated, !!mine);
  const pileProps = { side, player, actions, onAction, negated };
  return (
    <section
      className={`field ${mine ? "field-me" : "field-opp"} ${negated ? "is-traits-negated" : ""} ${isFrosted(player) ? "is-frosted" : ""}`}
      aria-label={mine ? t("내 필드") : t("상대 필드")}
    >
      <FieldBoard background={profileOf(envelope, side)?.board?.background} />
      <PassiveBackdrop player={player} side={side} turn={envelope.state.turn} mine={mine} negated={negated} />
      {/* 가로 화면: 캐릭터 패널(가운데 선 쪽) · 패시브·얼티밋(배틀존 옆). 세로 화면에서는 감싸지 않은 것처럼 놓인다. */}
      <div className="field-lead">
        <Portrait
          player={player}
          side={side}
          active={priority}
          playerName={playerNameOf(envelope, side)}
          panel={profileOf(envelope, side)?.panel}
          frame={profileOf(envelope, side)?.frame}
          onOpen={isManual(envelope) ? () => usePlay.getState().setPlayerSheet(side) : undefined}
        />
        {!compact && <LumenStrip side={side} player={player} actions={actions} onAction={onAction} />}
        {!compact && <Piles {...pileProps} zones={SINGLE_ZONES} className="field-singles" />}
      </div>
      <div
        className="battle-zone"
        data-drop-owner={side}
        data-drop-zone="battle"
        aria-label={t("배틀존")}
        style={{ "--n": player.zones.battle.length } as CSSProperties}
        // 모바일: 여러 장이 겹쳐 놓인 배틀 존의 빈 곳을 누르면 반대편 리스트 위에 크게 펼친다(BattlePeek).
        onClick={
          compact && player.zones.battle.length >= 2
            ? (event) => {
                if (!(event.target as HTMLElement).closest(".card")) toggleBattlePeek(side);
              }
            : undefined
        }
      >
        <AnimatePresence>
          {player.zones.battle.map((card, index) => (
            <Card
              key={card.hidden ? `${side}-battle-${index}` : String(card.instance_id)}
              card={card}
              enter={!mine || envelope.role === "viewer" ? "flip" : undefined}
              {...battleHandlers(card, index)}
            />
          ))}
        </AnimatePresence>
        {!player.zones.battle.length && <span className="zone-hint">{t("배틀존")}</span>}
        {compact && player.zones.battle.length >= 2 && (
          // 누름은 배틀 존의 onClick이 받는다(여기서 또 열고 닫으면 두 번 토글된다).
          <button type="button" className="battle-peek-btn">
            {t("펼치기")}
          </button>
        )}
      </div>
      <div className="field-side">
        <div className="list-zone" data-drop-owner={side} data-drop-zone="list" aria-label={t("리스트")}>
          <span className="zone-title">{t("리스트")}</span>
          <div className="list-cards" style={listGrid(player.zones.list.length)}>
            {player.zones.list.map((card, index) => (
              <Card
                key={card.hidden ? `${side}-list-${index}` : String(card.instance_id)}
                card={card}
                size="mini"
                {...listHandlers(card, index)}
              />
            ))}
          </div>
        </div>
        {/* 세로 화면은 한 줄에 패시브·얼티밋·루멘·브레이크·사이드 순으로 놓는다. */}
        {/* 훈련장 배치 중에는 더미 줄 끝에 게임 바깥(OutsidePile)을 둔다. */}
        <Piles {...pileProps} zones={compact ? [...SINGLE_ZONES, ...PILE_ZONES] : PILE_ZONES} outside />
      </div>
    </section>
  );
}

/**
 * 가로 화면: 캐릭터 패널과 패시브·얼티밋 사이 빈 곳에 루멘 존 카드를 작게 가로로 늘어놓는다.
 * 루멘 더미(장 수)는 그대로 두고 보조로 보여 준다. 폭이 모자라면 카드를 겹치고,
 * 너무 좁으면 CSS(컨테이너 쿼리)가 숨긴다. 거미처럼 개수로 보이는 토큰은 뺀다.
 */
function LumenStrip({
  side,
  player,
  actions,
  onAction,
}: {
  side: Side;
  player: PlayerState;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const handlers = useCardHandlers(side, "lumen", actions, onAction);
  const entries = player.zones.lumen
    .map((card, index) => ({ card, index }))
    .filter(({ card }) => !isStateCounterToken(card));
  return (
    <div className="lumen-strip" data-drop-owner={side} data-drop-zone="lumen" aria-label={t("루멘")}>
      {entries.length > 0 && (
        <div className="lumen-strip-cards" style={{ "--n": entries.length } as CSSProperties}>
          <span className="zone-title">{t("루멘")}</span>
          <div className="lumen-strip-row">
            <AnimatePresence>
              {entries.map(({ card, index }) => (
                <Card
                  key={card.hidden ? `${side}-lumen-${index}` : String(card.instance_id)}
                  card={card}
                  size="mini"
                  {...handlers(card, index)}
                />
              ))}
            </AnimatePresence>
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * 리스트는 겹치지 않게 여러 줄로 놓는다: 6장까지 1줄, 12장까지 2줄, 그 이상 3줄.
 * 줄이 늘면 카드를 조금 줄이고, 그래도 폭이 모자라면 --list-len 안에 맞춘다(styles.css).
 */
function listGrid(count: number): CSSProperties {
  const rows = count <= 6 ? 1 : count <= 12 ? 2 : 3;
  const cols = Math.max(1, Math.ceil(count / rows));
  return { "--rows": rows, "--cols": cols } as CSSProperties;
}

function Piles({
  side,
  player,
  actions,
  onAction,
  zones,
  className,
  negated,
  outside,
}: {
  side: Side;
  player: PlayerState;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
  zones: ZoneName[];
  className?: string;
  /** 매혹으로 특성이 무효인 동안 패시브 칸에 사슬을 건다 */
  negated?: boolean;
  /** 훈련장 배치 중이면 끝에 게임 바깥 버튼을 붙인다 */
  outside?: boolean;
}) {
  const setOpenZone = usePlay((s) => s.setOpenZone);
  const pinnedPiles = usePlay((s) => s.pinnedPiles);
  const togglePinnedPile = usePlay((s) => s.togglePinnedPile);
  const cardFx = useFx((s) => s.cardFx);
  const ultimateHandlers = useCardHandlers(side, "ultimate", actions, onAction);
  const passiveHandlers = useCardHandlers(side, "passive", actions, onAction);
  const envelope = usePlay((s) => s.envelope);
  const picks = usePlay((s) => s.decisionPicks);
  const candidates = useMemo(() => (envelope ? decisionCandidates(envelope) : null), [envelope]);
  const staged = useMemo(() => stagedIds(envelope, picks), [envelope, picks]);
  const showOutside = !!outside && !!envelope && outsideAvailable(envelope);
  return (
    <div
      className={`piles ${className ?? ""}`}
      style={{ "--pile-count": zones.length + (showOutside ? 1 : 0) } as CSSProperties}
    >
      {zones.map((zone) => {
        const cards = player.zones[zone];
        // 거미처럼 무한히 쌓이는 토큰은 초상의 플레이어 상태에 개수로 보이므로 더미 장 수에서 뺀다.
        const shown = cards.filter((card) => !isStateCounterToken(card));
        // 이 더미 안에서 지금 쓸 수 있는 카드 수. 더미는 장 수만 보이므로 배지로 알린다.
        const usable = cards.filter((card, index) => {
          const ref = { owner: side, zone, index };
          return cardActions(actions, ref, card).length > 0 || (!!candidates && !!optionForCard(candidates, ref, card));
        }).length;
        const playable = usable > 0;
        const hasStaged = cards.some((card) => !card.hidden && staged.has(String(card.instance_id)));
        const top = shown[shown.length - 1];
        // 수동 모드·훈련장: 누르면 목록 대신 끌어 옮길 수 있는 패널로 펼친다(다시 누르면 접는다).
        const movable = !!envelope && pileMovable(envelope, side, zone);
        const pinned = movable && pinnedPiles.includes(`${side}:${zone}`);
        // 얼티밋·패시브는 1장뿐이라 장 수 대신 카드 자체를 앞면으로 보여 주고, 바로 끌어 쓰거나 볼 수 있게 한다.
        // 신규 연출: 별빛의 아이(DFR-AT-027)에 세트된 카드 수만큼 별똥별이 카드 주변을 맴돈다.
        const starlightHost =
          zone === "ultimate"
            ? (cards.find((card) => !card.hidden && String(card.code ?? "").toUpperCase() === "DFR-AT-027") as VisibleCard | undefined)
            : undefined;
        const starlightOrbitCount = starlightHost
          ? Object.values(player.zones)
              .flat()
              .filter((card) => !card.hidden && card.attached_to === starlightHost.instance_id).length
          : 0;
        if ((zone === "ultimate" || zone === "passive") && shown.length === 1) {
          const index = cards.indexOf(shown[0]);
          const handlers = zone === "ultimate" ? ultimateHandlers : passiveHandlers;
          return (
            <div
              key={zone}
              className={`pile pile-single pile-${zone} ${zone === "passive" && negated ? "is-negated" : ""}`}
              data-drop-owner={side}
              data-drop-zone={zone}
            >
              <Card card={shown[0]} size="mini" {...handlers(shown[0], index)} />
              {starlightOrbitCount > 0 && <StarlightOrbit count={starlightOrbitCount} />}
              {/* 매혹: 서로의 특성이 무효인 동안 카드는 흑백, 위로 하트 연기가 피어오른다 */}
              {zone === "passive" && negated && cardFx && (
                <CharmSmoke />
              )}
              <span className="pile-label">{ZONE_LABELS[zone]}</span>
            </div>
          );
        }
        return (
          <button
            key={zone}
            type="button"
            className={`pile ${shown.length ? "" : "is-empty"} ${playable ? "is-playable" : ""} ${hasStaged ? "is-staged" : ""} ${pinned ? "is-pinned" : ""}`}
            data-drop-owner={side}
            data-drop-zone={zone}
            aria-pressed={movable ? pinned : undefined}
            onClick={() => (movable ? togglePinnedPile(side, zone) : setOpenZone({ owner: side, zone }))}
            aria-label={`${ZONE_LABELS[zone]} ${cardCount(shown.length)}`}
          >
            <span className={`pile-thumb ${top && !top.hidden ? "is-face" : ""}`}>
              {zone === "ultimate" ? (cards.length ? cards.length : "—") : shown.length}
              {playable && (
                <span className="pile-usable" aria-label={t("쓸 수 있는 카드 {n}장", { n: usable })}>
                  {usable}
                </span>
              )}
            </span>
            {starlightOrbitCount > 0 && <StarlightOrbit count={starlightOrbitCount} />}
            <span className="pile-label">{ZONE_LABELS[zone]}</span>
          </button>
        );
      })}
      {showOutside && envelope && <OutsidePileButton envelope={envelope} side={side} />}
    </div>
  );
}

function MidLine({ envelope, me, actions }: { envelope: PlayEnvelope; me: Side; actions: ActionIndex }) {
  const phase = envelope.state.phase;
  const playing = useFx((s) => s.playing);
  return (
    <div className="midline">
      <span className="turn">{t("턴 {turn}", { turn: envelope.state.turn })}</span>
      <ol className="phases" data-tutorial="phase">
        {PHASE_ORDER.map((item) => (
          <li key={item} className={item === phase ? "is-current" : ""}>
            {PHASE_LABELS[item]}
          </li>
        ))}
      </ol>
      <span className="status-line">
        {playing ? t("진행 중…") : isManual(envelope) ? manualStatusText(envelope) : statusText(envelope, me, actions)}
      </span>
      <ClockBadge envelope={envelope} />
    </div>
  );
}

function statusText(envelope: PlayEnvelope, me: Side, actions: ActionIndex): string {
  const status = envelope.engine_status;
  if (status.status === "finished") {
    if (!status.winner) return t("무승부");
    return envelope.role === "viewer" ? t("{who} 승리", { who: viewerName(envelope, status.winner) }) : status.winner === me ? t("승리!") : t("패배");
  }
  if (envelope.role === "viewer") return t("관전 중");
  if (envelope.pending_decision && envelope.pending_decision.owner !== me && !envelope.practice?.enabled) return t("상대가 선택 중입니다");
  if (actions.decision) return t("효과를 선택하세요");
  if (actions.byCard.size) {
    const step = status.step;
    if (step === "ready_actions") return t("레디할 카드를 고르세요");
    if (step === "get_actions")
      return actions.primary.length ? t("획득할 카드를 고르세요") : t("겟: 카드 1장을 가져와야 합니다(손패가 상한 미만)");
    if (step === "combo") return t("콤보를 이어가세요");
    if (step === "catch") return t("캐치할 카드를 고르세요");
    return t("사용할 카드를 고르세요");
  }
  if (actions.primary.length) return t("준비가 끝나면 진행하세요");
  return t("상대를 기다리는 중");
}

function MyHand({
  side,
  player,
  actions,
  onAction,
  tray,
}: {
  side: Side;
  player: PlayerState;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
  /** 모바일: 손패 바로 위에 띄우는 '쓸 수 있는 카드' 패널 */
  tray?: ReactNode;
}) {
  const handlers = useCardHandlers(side, "hand", actions, onAction);
  const cards = player.zones.hand;
  const limit = player.character?.hand_limit;
  return (
    <div className="my-hand" data-drop-owner={side} data-drop-zone="hand" aria-label={t("내 손패")}>
      {tray}
      <div className="hand-cards" style={{ "--n": cards.length } as CSSProperties}>
        <AnimatePresence>
          {cards.map((card, index) => {
            const offset = index - (cards.length - 1) / 2;
            return (
              <Card
                key={card.hidden ? `${side}-hand-${index}` : String(card.instance_id)}
                card={card}
                size="hand"
                style={{ rotate: offset * 2, marginTop: Math.abs(offset) * 5 }}
                {...handlers(card, index)}
              />
            );
          })}
        </AnimatePresence>
      </div>
      <span className="hand-count" data-tutorial={`${side}.hand-count`}>
        {t("손패 {n}", { n: cards.length })}
        {limit != null ? ` / ${limit}` : ""}
      </span>
    </div>
  );
}

/** 편의성 · 귀섬 연속 캐치: 루멘 존의 귀섬 여러 장으로 캐치할 수 있으면 장수를 고르는 버튼 */
function CatchChainButtons({ envelope }: { envelope: PlayEnvelope }) {
  const on = usePlay((s) => s.convenience && s.convenienceItems.gwiseom_chain);
  const count = useMemo(() => (on && envelope.role !== "viewer" ? gwiseomCatches(envelope).length : 0), [envelope, on]);
  if (count < 2) return null;
  return (
    <span className="catch-chain" role="group" aria-label={t("귀섬 연속 캐치")}>
      <span>{t("귀섬 연속 캐치")}</span>
      {Array.from({ length: count - 1 }, (_, index) => index + 2).map((n) => (
        <button key={n} type="button" className="btn-secondary" onClick={() => sendCatchChain(envelope, n)}>
          {n === count ? t("전부({n}장)", { n }) : t("{n}장", { n })}
        </button>
      ))}
    </span>
  );
}

function ActionDock({
  envelope,
  actions,
  onAction,
}: {
  envelope: PlayEnvelope;
  actions: ActionIndex;
  onAction: (action: LegalAction) => void;
}) {
  const setDecisionCollapsed = usePlay((s) => s.setDecisionCollapsed);
  const decisionPicks = usePlay((s) => s.decisionPicks);
  const decisionPicksCount = decisionPicks.length;
  const boardMoves = useMemo(() => {
    const candidates = decisionCandidates(envelope);
    return movesOnBoard([...candidates.options.values()]) ? candidates : null;
  }, [envelope]);
  const boardReady =
    !!boardMoves && decisionPicksCount >= boardMoves.minimum && decisionPicksCount <= boardMoves.maximum;
  const playing = useFx((s) => s.playing);
  const primary = actions.primary[0];
  const waiting = envelope.role !== "viewer" && !primary && !actions.byCard.size && !actions.decision;
  return (
    <div className="action-dock">
      <CatchChainButtons envelope={envelope} />
      {actions.secondary.map((action) => (
        <button key={`${action.seat ?? ""}:${action.action_id}`} type="button" className="btn-secondary" onClick={() => onAction(action)}>
          {action.label}
        </button>
      ))}
      {actions.decision && (
        <button
          type="button"
          className="btn-primary is-decision"
          onClick={() =>
            boardReady && actions.decision
              ? submitAction(actions.decision, { selected: decisionPicks })
              : (setDecisionCollapsed(false), setDecisionHidden(false))
          }
        >
          {boardMoves
            ? boardReady
              ? t("{n}장 옮김 · 확정", { n: decisionPicksCount })
              : t("목록으로 보기")
            : decisionPicksCount
              ? t("{n}개 고름 · 확정하기", { n: decisionPicksCount })
              : t("선택하기")}
        </button>
      )}
      {primary && (
        <button
          type="button"
          className={`btn-primary ${actions.byCard.size ? "is-quiet" : ""}`}
          onClick={() => onAction(primary)}
        >
          {primary.label}
        </button>
      )}
      {waiting && envelope.engine_status.status === "running" && (
        <span className="btn-primary is-waiting">{playing ? t("진행 중…") : t("상대 차례")}</span>
      )}
    </div>
  );
}

/** 신규 연출: 별빛의 아이에 세트된 카드 수만큼 별똥별이 카드 주변을 궤도 회전한다 */
function StarlightOrbit({ count }: { count: number }) {
  const fxStyle = useFxStyle((s) => s.style);
  if (fxStyle !== "refined" || count <= 0) return null;
  const total = Math.min(8, count);
  return (
    <span className="starlight-orbit" aria-hidden>
      {Array.from({ length: total }, (_, i) => (
        <span
          key={i}
          className="starlight-orbit-track"
          style={{ animationDelay: `${-(i / total) * 3.4}s` }}
        >
          <i className="starlight-comet" />
        </span>
      ))}
    </span>
  );
}
