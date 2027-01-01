import { animate, motion, useIsPresent, useMotionValue, type MotionStyle } from "motion/react";
import { useEffect, useRef, useState } from "react";
import type { BoardCard, CardRef, Side, VisibleCard, ZoneName } from "../protocol";
import { showCardInfo, usePlay } from "../store";
import { imageSource, SAVE_DATA } from "../net/appImages";
import { cardImage, isImageLoaded, loadedFallbackImage, preloadImage, useCardView, type CardView, type ImageSize } from "../catalog";
import { cardTypeClass } from "../labels";
import { useSleeveClass } from "../profile";
import { t } from "../i18n";
import { StatChangeOverlay, type StatChanges } from "./StatChanges";

export type CardSize = "hand" | "board" | "mini" | "large";

interface CardProps {
  card: BoardCard;
  size?: CardSize;
  playable?: boolean;
  selected?: boolean;
  /** 확정 전에 옮겨 둔 카드(노란 테두리, 다시 끌거나 눌러 되돌린다) */
  staged?: boolean;
  onClick?: () => void;
  style?: MotionStyle;
  /** 보드의 같은 카드와 이동 애니메이션을 공유하지 않는다(선택 창 등 사본). */
  detached?: boolean;
  /** 처음 나타날 때 연출. flip은 뒷면에서 뒤집히며 공개되는 모습 */
  enter?: "flip";
  /** 선택했을 때 사용 버튼을 이 카드 위에 띄우기 위한 표식(owner:zone:index) */
  selectKey?: string;
  /** 끌어 놓기. start가 false를 돌려주면 끌지 않은 것으로 친다. */
  dragHandlers?: {
    start: () => void;
    move: (point: { x: number; y: number }) => void;
    end: (point: { x: number; y: number }) => void;
  };
}

/**
 * 끌기 좌표: 포인터 이벤트의 화면(client) 좌표를 그대로 쓴다. motion의 info.point는 프레임 단위로
 * 처리된 마지막 위치라 화면 갱신이 늦을 때 실제로 놓은 곳과 어긋날 수 있다.
 */
function client(event: MouseEvent | TouchEvent | PointerEvent, point: { x: number; y: number }) {
  if ("clientX" in event && Number.isFinite(event.clientX)) return { x: event.clientX, y: event.clientY };
  const touch = "changedTouches" in event ? event.changedTouches[0] : undefined;
  if (touch) return { x: touch.clientX, y: touch.clientY };
  return { x: point.x - window.scrollX, y: point.y - window.scrollY };
}

/** 우클릭 정보에 쓰는 위치: 보드 카드는 selectKey(owner:zone:index), 사본(선택 창·더미 목록)은 카드의 owner·zone */
function infoRef(card: BoardCard, selectKey?: string): CardRef {
  const visible = card as VisibleCard;
  if (selectKey) {
    const [owner, zone, index] = selectKey.split(":");
    return { owner: owner as Side, zone: zone as ZoneName, index: Number(index), instance_id: visible.instance_id };
  }
  return { owner: visible.owner as Side, zone: visible.zone as ZoneName, index: 0, instance_id: visible.instance_id };
}

const IMAGE_SIZE: Record<CardSize, ImageSize> = { mini: "sm", board: "md", hand: "md", large: "lg" };
const POSITION_MARK: Record<string, string> = { 상단: "上", 중단: "中", 하단: "下" };

/** 이미지가 없을 때 쓰는 그린 카드 면 */
function DrawnFace({ view }: { view: CardView }) {
  const isDefense = cardTypeClass(view.type) === "type-defense";
  const pos = String(view.pos ?? "");
  return (
    <>
      <div className="card-art" aria-hidden>
        <span>{String(view.name ?? "").slice(0, 1)}</span>
      </div>
      {view.frame != null && <span className="card-stat card-speed">{view.frame}</span>}
      {view.damage != null && <span className="card-stat card-damage">{view.damage}</span>}
      {pos && <span className="card-pos">{POSITION_MARK[pos] ?? pos}</span>}
      {isDefense && (
        <span className="card-guard">
          {(
            [
              [t("상"), view.g_top],
              [t("중"), view.g_mid],
              [t("하"), view.g_bot],
            ] as const
          ).map(([label, value]) => (
            <i key={label} className={value ? "is-on" : ""}>
              {label}
            </i>
          ))}
        </span>
      )}
      <span className="card-name">{view.name}</span>
      <span className="card-type">{String(view.type_label || view.type || "")}</span>
    </>
  );
}

export function Card({
  card,
  size = "board",
  playable,
  selected,
  staged,
  onClick,
  style,
  detached,
  enter,
  selectKey,
  dragHandlers: liveDragHandlers,
}: CardProps) {
  // 존을 떠나 사라지는 중인 카드(AnimatePresence의 exit)는 떠나기 전 속성을 그대로 들고 있다.
  // 이미 낸 카드가 사용 가능 강조·선택 표시를 단 채 남아 보이지 않도록 상호작용을 모두 뗀다.
  const present = useIsPresent();
  if (!present) {
    playable = false;
    selected = false;
    staged = false;
    onClick = undefined;
    selectKey = undefined;
  }
  const dragHandlers = present ? liveDragHandlers : undefined;
  // 끌었다 놓은 직후에 click이 한 번 더 오는 것을 막는다.
  const dragged = useRef(false);
  // 끄는 동안 상대 선택이 열리는 등으로 이 카드를 더는 옮길 수 없게 되어도(dragHandlers가 사라져도)
  // 놓을 때까지 끌기를 유지하고, 놓을 때 보드의 끌기 상태(DragMask)를 반드시 지운다.
  // 그러지 않으면 화면이 어두운 끌기 상태로 남는다.
  const [dragging, setDragging] = useState(false);
  const draggingRef = useRef(false);
  const handlersRef = useRef(dragHandlers);
  handlersRef.current = dragHandlers;
  useEffect(
    () => () => {
      if (draggingRef.current) usePlay.getState().setDrag(null);
    },
    [],
  );
  // 끈 거리. 놓은 뒤에는 항상 0으로 되돌린다: 놓아도 상태가 바뀌지 않으면(거절, 픽스처 모드)
  // dragSnapToOrigin만으로는 놓은 자리에 남는 경우가 있었다. 상태가 바뀌면 layout 애니메이션이 새 자리로 옮긴다.
  const dragX = useMotionValue(0);
  const dragY = useMotionValue(0);
  const lift = (up: boolean) => {
    if (draggingRef.current || (up && !onClick)) return;
    void animate(dragY, up ? (size === "hand" ? -14 : -4) : 0, { type: "spring", stiffness: 420, damping: 34 });
  };
  const view = useCardView(card);
  const sleeve = useSleeveClass(card.owner);
  // 발동 연출처럼 잠깐 크게 뜨는 사본은 휴대폰에서 중간 크기로 충분하다. 원본은 직접 확대한 카드에만 쓴다.
  const image = cardImage(view, size === "large" && detached && SAVE_DATA ? "md" : IMAGE_SIZE[size]);
  const [failed, setFailed] = useState<string | null>(null);
  // 아직 받지 않은 이미지는 받는 동안 빈 칸으로 보이므로, 받을 때까지 받아 둔 다른 크기나 그린 면을 쓴다.
  const [readyImage, setReadyImage] = useState<string | null>(null);
  const loaded = !!image && (readyImage === image || isImageLoaded(image));
  useEffect(() => {
    if (!image || loaded) return;
    let alive = true;
    void preloadImage(image).then((ok) => {
      if (!alive) return;
      if (ok) setReadyImage(image);
      else setFailed(image);
    });
    return () => {
      alive = false;
    };
  }, [image, loaded]);
  const fallback = !loaded ? loadedFallbackImage(view) : null;
  const shownImage = loaded ? image : fallback;
  const showImage = !!shownImage && failed !== shownImage;
  // 손패는 원래 비공개이므로 표시하지 않는다. 필드에 뒷면으로 놓인 내 카드만 표시한다.
  // 공개된 손패를 레디해 배틀 존에 뒷면으로 놓였지만 이미 알려진 카드(요한 예지 등)
  const knownCard = !!view && !card.face_up && !!(card as VisibleCard).publicly_known && size !== "large";
  const secretToOthers = !!view && !card.face_up && !knownCard && card.zone !== "hand" && size !== "large";
  // 효과(요한 예지 등)로 공개된 손패: 상대에게 보이는 카드임을 손패 주인도 알 수 있게 표시한다.
  const revealedInHand = !!view && !!card.face_up && card.zone === "hand" && size !== "large";
  // 효과로 바뀐 속도·대미지·판정(서버가 인쇄값과 비교해 붙인다). 기록의 작은 사본에는 표시하지 않는다.
  const statChanges = view && size !== "mini" ? ((card as VisibleCard).stat_changes as StatChanges | undefined) : undefined;
  const hasStatChanges = !!statChanges && Object.keys(statChanges).length > 0;
  const classes = [
    "card",
    `card-${size}`,
    view ? cardTypeClass(view.type) : "card-back",
    view ? "" : sleeve,
    showImage ? "has-image" : "",
    playable ? "is-playable" : "",
    selected ? "is-selected" : "",
    staged ? "is-staged" : "",
    dragHandlers ? "is-draggable" : "",
    onClick ? "is-clickable" : "",
    hasStatChanges ? "has-stat-changes" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <motion.button
      type="button"
      layout
      layoutId={view && size !== "large" && !detached ? `card-${(card as VisibleCard).instance_id}` : undefined}
      className={classes}
      style={{ ...style, x: dragX, y: dragY }}
      data-select-key={selectKey}
      // 배틀 판정 돌진 연출(anim/clash.ts)이 보드의 카드를 찾는 표식. 사본(선택 창 등)에는 달지 않는다.
      data-instance-id={view && !detached && size !== "large" ? (card as VisibleCard).instance_id : undefined}
      onClick={() => {
        if (dragged.current) {
          dragged.current = false;
          return;
        }
        onClick?.();
      }}
      drag={!!dragHandlers || dragging}
      dragSnapToOrigin
      dragElastic={0.9}
      dragMomentum={false}
      whileDrag={{ scale: 1.08, zIndex: 60, boxShadow: "0 1.2em 2.4em rgba(0,0,0,0.6)" }}
      onDragStart={() => {
        dragged.current = true;
        draggingRef.current = true;
        setDragging(true);
        handlersRef.current?.start();
      }}
      onDrag={(event, info) => handlersRef.current?.move(client(event, info.point))}
      onDragEnd={(event, info) => {
        draggingRef.current = false;
        setDragging(false);
        const handlers = handlersRef.current;
        if (handlers) handlers.end(client(event, info.point));
        else usePlay.getState().setDrag(null);
        const spring = { type: "spring", stiffness: 420, damping: 34 } as const;
        void animate(dragX, 0, spring);
        void animate(dragY, 0, spring);
        // 놓은 자리에서 click이 오지 않는 브라우저도 있으므로 잠시 뒤 풀어 준다.
        setTimeout(() => {
          dragged.current = false;
        }, 250);
      }}
      onContextMenu={(event) => {
        // 우클릭: 카드 정보(PC는 왼쪽 패널, 모바일은 모달). 비공개 카드와 정보 패널 속 큰 카드는 제외.
        if (!view || size === "large") return;
        event.preventDefault();
        showCardInfo({ card, ref: infoRef(card, selectKey) });
      }}
      disabled={!onClick}
      aria-label={view ? String(view.name ?? t("카드")) : t("비공개 카드")}
      initial={enter === "flip" && view ? { opacity: 1, rotateY: 90, scale: 1.08 } : { opacity: 0, scale: 0.85 }}
      animate={{ opacity: 1, scale: 1, rotateY: 0 }}
      exit={{ opacity: 0, scale: 0.85, transition: { duration: 0.15 } }}
      // 떠오르기도 끌기와 같은 y(dragY)를 직접 움직인다. whileHover로 y를 바꾸면, 놓는 순간 끝난 떠오르기가
      // 되돌리는 애니메이션을 끊고 끌던 위치를 원래 자리로 여겨 카드가 놓은 자리에 굳었다(리스트 → 손패).
      onHoverStart={() => lift(true)}
      onHoverEnd={() => lift(false)}
      transition={{ type: "spring", stiffness: 420, damping: 34 }}
    >
      {!view && <span className="card-back-mark">L</span>}
      {view && showImage && (
        <img className="card-image" src={imageSource(shownImage!)} alt="" draggable={false} onError={() => setFailed(shownImage)} />
      )}
      {view && !showImage && <DrawnFace view={view} />}
      {hasStatChanges && view && <StatChangeOverlay
          changes={statChanges!}
          frame={view.frame}
          pos={view.pos}
          defense={cardTypeClass(view.type) === "type-defense"}
          special={view.special}
        />}
      {view && (card as VisibleCard).attached_to && (
        <span className="card-set" title={t("다른 기술에 세트된 카드")}>
          {t("세트")}
        </span>
      )}
      {secretToOthers && (
        <span className="card-secret" title={t("상대에게는 뒷면으로 보입니다")}>
          {t("비공개")}
        </span>
      )}
      {knownCard && (
        <span className="card-secret card-revealed" title={t("손패에서 공개되었던 카드입니다(뒷면으로 놓였지만 무슨 카드인지 알려져 있습니다)")}>
          {t("공개됨")}
        </span>
      )}
      {revealedInHand && (
        <span className="card-secret card-revealed" title={t("상대에게 공개된 카드입니다")}>
          {t("공개됨")}
        </span>
      )}
    </motion.button>
  );
}
