import type { Side, ZoneName } from "../protocol";
import { bodyRect } from "./boardFx";
import { cardElement, cloneCard, moveLayer, zoneElement } from "./moves";
import { burst } from "./particles";

/**
 * 귀섬 연속 캐치의 연출: 카드가 루멘 존에서 상대에게 곧장 날아가 꽂힌다.
 * 언제 날리고 언제 데미지를 넣는지는 재생기(playback.ts의 volleyEvent)가 정한다. 길이는 ×1 기준(ms).
 */

/** 날아가 맞히기까지 */
export const VOLLEY_FLIGHT_MS = 250;
/** 맞힌 뒤 다음 카드를 날리기까지 */
export const VOLLEY_STEP_MS = 110;
/** 마지막 장을 맞힌 뒤, 이어지는 효과 처리를 보여 주기 전에 숨을 고르는 시간 */
export const VOLLEY_SETTLE_MS = 520;
/** 맞은 뒤 카드가 튕기며 사라지는 시간 */
const FADE_MS = 170;

/** 맞는 자리: 상대 몸 한가운데에서 장마다 좌우로 벌린다(데미지 숫자끼리 겹쳐 읽히지 않게) */
export function volleyTarget(side: Side, index: number): DOMRect | null {
  const rect = bodyRect(side);
  if (!rect) return null;
  const step = Math.ceil(index / 2) * (index % 2 ? -1 : 1);
  const gap = Math.max(rect.width * 1.35, 84);
  // 화면이 좁아도 밖으로 나가지 않게 한다
  const left = Math.min(window.innerWidth - rect.width - 24, Math.max(24, rect.left + step * gap));
  return new DOMRect(left, rect.top, rect.width, rect.height);
}

/** 카드 한 장을 날린다. 옛 화면(카드가 아직 루멘 존에 있을 때)에서 부른다. */
export function throwCard(card: { instanceId: string; owner: Side; zone: ZoneName; image: string | null }, to: DOMRect, speed: number): void {
  const source = cardElement(card.instanceId);
  const from = (source ?? zoneElement(card.owner, card.zone))?.getBoundingClientRect();
  if (!from) return;
  let ghost: HTMLElement;
  if (source) ghost = cloneCard(source);
  else {
    // 루멘 존이 더미로만 보이는 배치(모바일 등): 카드 그림으로 만든다
    ghost = document.createElement("div");
    ghost.className = "card card-mini has-image";
    if (card.image) {
      const image = document.createElement("img");
      image.className = "card-image";
      image.src = card.image;
      image.alt = "";
      ghost.appendChild(image);
    }
  }
  Object.assign(ghost.style, {
    position: "fixed",
    left: `${to.left}px`,
    top: `${to.top}px`,
    width: `${to.width}px`,
    height: `${to.height}px`,
    margin: "0",
    pointerEvents: "none",
  });
  ghost.style.setProperty("--cw", `${to.width}px`);
  moveLayer().appendChild(ghost);
  const dx = from.left + from.width / 2 - (to.left + to.width / 2);
  const dy = from.top + from.height / 2 - (to.top + to.height / 2);
  // 카드 윗변이 날아가는 쪽을 향한다
  const aim = (Math.atan2(-dy, -dx) * 180) / Math.PI + 90;
  const turn = aim > 180 ? aim - 360 : aim;
  const total = VOLLEY_FLIGHT_MS + FADE_MS;
  const hit = VOLLEY_FLIGHT_MS / total;
  const animation = ghost.animate(
    [
      { translate: `${dx}px ${dy}px`, scale: String(Math.min(1, Math.max(0.3, Math.min(from.width, from.height) / to.width))), rotate: "0deg", opacity: 1, offset: 0, easing: "cubic-bezier(.35,.1,.75,.7)" },
      { translate: "0px 0px", scale: "1", rotate: `${turn}deg`, opacity: 1, filter: "brightness(1.5)", offset: hit, easing: "ease-out" },
      { translate: `${dx * 0.05}px ${dy * 0.05}px`, scale: "0.8", rotate: `${turn + 14}deg`, opacity: 0, filter: "brightness(2)", offset: 1 },
    ],
    { duration: total / speed, fill: "forwards" },
  );
  const finish = () => ghost.remove();
  animation.onfinish = finish;
  animation.oncancel = finish;
  setTimeout(finish, total / speed + 300);
}

/** 맞는 순간의 불티 */
export function volleyImpact(at: DOMRect, speed: number): void {
  burst("impact", at.left + at.width / 2, at.top + at.height / 2, { speed, scale: 0.8, amount: 0.7 });
}
