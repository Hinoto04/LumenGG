import { sleeveClass } from "../profile";
import type { Side, ZoneName } from "../protocol";
import { usePlay } from "../store";

/**
 * 카드 이동 연출. 이벤트 재생기(playback.ts)가 카드 이동 하나를 적용하기 직전에 queueMove로
 * 출발 위치를 재 두고, 새 상태를 그린 뒤 flushMoves가 도착 위치를 재어 연출한다.
 *
 * 화면 위에 카드 사본(유령)을 띄워 출발 자리에서 도착 영역까지 날리고, 도착 영역 위에서 잠깐
 * 커졌다 작아지게 해 "이 카드가 방금 이 영역으로 왔다"는 것을 보여 준다.
 * - 도착 영역에 카드가 그려지면(배틀·리스트·손패 등) 연출하는 동안 진짜 카드를 가리고, 끝나면 드러낸다.
 * - 장 수만 보이는 더미(루멘·브레이크·사이드)나 상대의 뒷면 손패로 가면 그 영역 위에서 커졌다 사라진다.
 */

interface PlannedMove {
  instanceId: string | null;
  toOwner: Side;
  toZone: ZoneName;
  fromRect: DOMRect | null;
  /** 출발 자리의 카드 모습(사본). 출발 자리에 카드가 그려져 있지 않았으면 null */
  ghost: HTMLElement | null;
  hidden: boolean;
  /** 도착해서 커진 채로 거의 머물지 않는다(연속 캐치) */
  brief: boolean;
}

const FLIGHT_MS = 380;
/** 도착 영역 위에서 커지기 · 커진 채로 머물기(카드를 알아볼 시간) · 작아지기 */
const GROW_MS = 160;
const HOLD_MS = 650;
const BRIEF_HOLD_MS = 60;
const SHRINK_MS = 200;
/** 더미 위에 내려앉을 때 유령 카드의 폭 */
const PILE_CARD_WIDTH = 64;
/** 커질 때 적어도 이 폭까지 키운다 */
const POP_TARGET_WIDTH = 72;

let planned: PlannedMove[] = [];
let layer: HTMLDivElement | null = null;

function visible(element: Element | null | undefined): element is HTMLElement {
  if (!element || element.closest(".fx-layer, .move-layer")) return false;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

export function cardElement(instanceId: string | null, owner?: Side, zone?: ZoneName): HTMLElement | null {
  if (!instanceId) return null;
  const all = document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`);
  return [...all].find((element) => visible(element) && (!zone || inZone(element, owner!, zone))) ?? null;
}

/** 이 영역(주인·존)에 그려진 카드인지. 떠나는 중인 옛 자리의 카드(사라지는 연출 중)를 도착 카드로 착각하지 않게 한다. */
function inZone(element: HTMLElement, owner: Side, zone: ZoneName): boolean {
  const area = element.closest<HTMLElement>("[data-drop-zone]");
  return !!area && area.dataset.dropZone === zone && area.dataset.dropOwner === owner;
}

/** 뒷면으로 들어간 카드(상대가 레디한 카드 등)는 표식이 없으므로 그 영역에 마지막으로 그려진 뒷면 카드를 쓴다. */
function lastHiddenCard(zone: HTMLElement | null): HTMLElement | null {
  if (!zone) return null;
  const cards = [...zone.querySelectorAll<HTMLElement>(".card.card-back:not([data-instance-id])")].filter(visible);
  return cards[cards.length - 1] ?? null;
}

/** 영역 표식. 루멘은 가로 띠(카드)와 더미가 함께 있으므로 더미를 먼저 본다. */
export function zoneElement(owner: Side, zone: ZoneName): HTMLElement | null {
  const all = [...document.querySelectorAll<HTMLElement>(`[data-drop-owner="${owner}"][data-drop-zone="${zone}"]`)].filter(
    visible,
  );
  return all.find((element) => element.classList.contains("pile")) ?? all[0] ?? null;
}

export function moveLayer(): HTMLDivElement {
  if (layer && layer.isConnected) return layer;
  layer = document.createElement("div");
  layer.className = "move-layer";
  layer.setAttribute("aria-hidden", "true");
  document.body.appendChild(layer);
  return layer;
}

/** 보드 카드의 사본. 움직임(transform)·상호작용 표시를 떼고 화면에 고정한다. */
export function cloneCard(element: HTMLElement): HTMLElement {
  const copy = element.cloneNode(true) as HTMLElement;
  copy.removeAttribute("data-instance-id");
  copy.removeAttribute("data-select-key");
  copy.classList.remove("is-playable", "is-selected", "is-staged", "is-draggable", "is-clickable");
  copy.style.cssText = "";
  return copy;
}

function backCard(owner: Side): HTMLElement {
  const back = document.createElement("div");
  back.className = `card card-mini card-back ${sleeveClass(usePlay.getState().envelope, owner)}`;
  const mark = document.createElement("span");
  mark.className = "card-back-mark";
  mark.textContent = "L";
  back.appendChild(mark);
  return back;
}

/** 카드 이동 하나를 적용하기 직전(아직 옛 화면일 때) 부른다. */
export function queueMove(move: {
  instanceId: string | null;
  fromOwner: Side;
  fromZone: ZoneName;
  toOwner: Side;
  toZone: ZoneName;
  hidden: boolean;
  brief?: boolean;
}): void {
  if (typeof document === "undefined") return;
  if (move.fromOwner === move.toOwner && move.fromZone === move.toZone) return;
  const source = cardElement(move.instanceId);
  const fromRect = (source ?? zoneElement(move.fromOwner, move.fromZone))?.getBoundingClientRect() ?? null;
  planned.push({
    instanceId: move.instanceId,
    toOwner: move.toOwner,
    toZone: move.toZone,
    fromRect,
    ghost: source ? cloneCard(source) : null,
    hidden: move.hidden,
    brief: !!move.brief,
  });
}

/** 출발 영역 안 가운데에 카드 크기로 놓은 사각형 */
function fitInside(rect: DOMRect, width: number, height: number) {
  const scale = Math.min(1, rect.width / width, rect.height / height);
  const w = width * scale;
  const h = height * scale;
  return { left: rect.left + (rect.width - w) / 2, top: rect.top + (rect.height - h) / 2, width: w, height: h };
}

/** 새 상태를 그린 뒤 부른다. speed는 연출 배속. */
export function flushMoves(speed: number): void {
  const moves = planned;
  planned = [];
  if (!moves.length || typeof window === "undefined") return;
  // 새 상태가 화면에 그려진 뒤(React 반영 + 배치) 도착 위치를 잰다.
  requestAnimationFrame(() => requestAnimationFrame(() => moves.forEach((move) => play(move, speed))));
}

export function clearMoves(): void {
  planned = [];
  layer?.replaceChildren();
}

function play(move: PlannedMove, speed: number) {
  const area = zoneElement(move.toOwner, move.toZone);
  const target =
    cardElement(move.instanceId, move.toOwner, move.toZone) ??
    (move.hidden && move.toZone !== "lumen" ? lastHiddenCard(area) : null);
  const zone = target ? null : area;
  if (!target && !zone) return;
  const ghost = move.ghost ?? (target ? cloneCard(target) : move.hidden ? backCard(move.toOwner) : null);
  if (!ghost || !ghost.animate) return;

  // 도착 사각형: 그려진 카드면 그 자리, 더미·뒷면 손패면 영역 가운데에 작은 카드 크기로.
  let to: { left: number; top: number; width: number; height: number };
  if (target) {
    const rect = target.getBoundingClientRect();
    to = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
  } else {
    const sourceWidth = move.fromRect && move.ghost ? move.fromRect.width : PILE_CARD_WIDTH;
    const sourceHeight = move.fromRect && move.ghost ? move.fromRect.height : PILE_CARD_WIDTH * 1.4;
    const width = Math.min(sourceWidth, PILE_CARD_WIDTH);
    const height = width * (sourceHeight / sourceWidth || 1.4);
    const rect = zone!.getBoundingClientRect();
    to = { left: rect.left + (rect.width - width) / 2, top: rect.top + (rect.height - height) / 2, width, height };
  }
  // 출발 사각형: 카드가 있던 자리, 없으면(더미에서 나온 카드) 출발 영역 안에 도착 카드 크기로.
  const from = move.fromRect
    ? move.ghost
      ? move.fromRect
      : fitInside(move.fromRect, to.width, to.height)
    : null;

  Object.assign(ghost.style, {
    position: "fixed",
    left: `${to.left}px`,
    top: `${to.top}px`,
    width: `${to.width}px`,
    height: `${to.height}px`,
    margin: "0",
    pointerEvents: "none",
  });
  // 카드의 모서리·글자 크기는 --cw(카드 폭)를 따른다(styles.css .card).
  ghost.style.setProperty("--cw", `${to.width}px`);
  moveLayer().appendChild(ghost);
  if (target) target.style.visibility = "hidden";

  const flight = from ? FLIGHT_MS / speed : 0;
  const grow = GROW_MS / speed;
  const hold = (move.brief ? BRIEF_HOLD_MS : HOLD_MS) / speed;
  const shrink = SHRINK_MS / speed;
  const total = flight + grow + hold + shrink + (target ? 0 : 160 / speed);
  const start = from
    ? {
        translate: `${from.left + from.width / 2 - (to.left + to.width / 2)}px ${from.top + from.height / 2 - (to.top + to.height / 2)}px`,
        scale: String(Math.max(0.2, from.width / to.width)),
      }
    : { translate: "0 0", scale: "0.85" };
  // 루멘 띠·리스트처럼 작은 카드도 눈에 띄도록 작을수록 더 크게 키운다(폭 약 70px까지).
  const peak = Math.min(2.4, Math.max(1.3, POP_TARGET_WIDTH / to.width));
  // 구간마다 속도 곡선을 따로 준다: 날아가기 → 커지기 → 커진 채로 머물기 → 작아지기(→ 더미면 사라지기).
  const frames: Keyframe[] = [
    { ...start, opacity: 1, offset: 0, easing: "cubic-bezier(0.25, 0.8, 0.3, 1)" },
    { translate: "0 0", scale: "1", opacity: 1, offset: flight / total, easing: "ease-out" },
    { translate: "0 0", scale: String(peak), opacity: 1, offset: (flight + grow) / total, easing: "linear" },
    { translate: "0 0", scale: String(peak), opacity: 1, offset: (flight + grow + hold) / total, easing: "ease-in-out" },
    { translate: "0 0", scale: "1", opacity: 1, offset: (flight + grow + hold + shrink) / total, easing: "ease-in" },
  ];
  if (!target) frames.push({ translate: "0 0", scale: "0.9", opacity: 0, offset: 1 });
  const animation = ghost.animate(frames, { duration: total, fill: "forwards" });
  // 같은 영역에 카드가 더 들어오면(콤보 1·2콤보 등) 자리가 밀리므로 유령도 진짜 카드 자리를 따라간다.
  let follow = 0;
  if (target) {
    const track = () => {
      if (!target.isConnected) return;
      const rect = target.getBoundingClientRect();
      if (rect.width > 0) {
        ghost.style.left = `${rect.left}px`;
        ghost.style.top = `${rect.top}px`;
        ghost.style.width = `${rect.width}px`;
        ghost.style.height = `${rect.height}px`;
      }
      follow = requestAnimationFrame(track);
    };
    follow = requestAnimationFrame(track);
  }
  const finish = () => {
    cancelAnimationFrame(follow);
    ghost.remove();
    if (target) target.style.visibility = "";
  };
  animation.onfinish = finish;
  animation.oncancel = finish;
  // 탭이 가려져 애니메이션이 멈춰도 카드가 계속 가려져 있지 않게 한다.
  setTimeout(finish, total + 400);
}
