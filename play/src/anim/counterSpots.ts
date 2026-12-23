/**
 * 카운터가 화면의 어디에 그려져 있는지. 줄어들 때 실제로 사라지는 그 자리에 연출을 내려고 쓴다(charFx.ts의 charCounterSpent).
 *
 * 배경에 하나씩 그려지는 것(PassiveBackdrop: 불씨·상흔·등불·거미)은 그 하나하나의 자리이고,
 * 배경에 개수가 보이지 않는 것(음·양, 단검, 예지)은 체력 아래의 개수 표시다. 음·양은 배경 태극의 그 색 반쪽도 함께다.
 * 배경 연출을 껐거나 위압처럼 자리가 가려졌으면 개수 표시로 간다.
 */

import { cardRectAnywhere, POPUP_ID } from "./boardFx";

export interface CounterSpot {
  rect: DOMRect;
  /** 첫 것부터 얼마나 뒤에(ms, ×1) */
  delay: number;
  /** 배경의 태극: 개수가 아니라 색만 보여 주는 곳이라 카드로 날아가는 그림은 내지 않는다 */
  mark?: boolean;
}

interface Slots {
  /** 앞에서부터 켜지는 순서대로. 앞 목록이 차면 다음 목록이 이어진다 */
  lists: { selector: string; max: number; size: (rect: DOMRect) => number }[];
  /** 하나씩 사라지는 간격(ms, ×1) */
  gap: number;
}

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const fixed = (units: number) => () => vmin() * units;

const SLOTS: Record<string, Slots> = {
  ember: { gap: 55, lists: [{ selector: ".ember-slot", max: 9, size: fixed(7) }, { selector: ".ember-spark.is-on", max: 24, size: fixed(4) }] },
  spider_token: { gap: 70, lists: [{ selector: ".spider-hang > :last-child", max: 8, size: fixed(7) }, { selector: ".spider-crawler", max: 22, size: fixed(4.5) }] },
  howling: { gap: 70, lists: [{ selector: ".wolf-scar", max: 5, size: (rect) => Math.max(rect.width, rect.height) * 0.7 }] },
  // 등불은 배경에서도 하나씩 이 간격으로 꺼진다(PassiveBackdrop의 BOND_STEP_MS)
  hidden_bond: { gap: 320, lists: [{ selector: ".bond-slot", max: 3, size: fixed(8) }] },
};

/** 다음 이벤트가 온 뒤에도 효과 카드가 더 떠 있는 시간(ms, ×1) */
const POPUP_LEFT_MS = 520;
/** 한 번에 그리는 자리 수. 더 많으면 고르게 골라낸다 */
const MOST = 12;
/** 개수 표시에서 여럿이 사라질 때 그리는 수 */
const BADGE_MOST = 4;

const square = (rect: DOMRect, size: number, dx = 0) => new DOMRect(rect.left + rect.width / 2 - size / 2 + dx, rect.top + rect.height / 2 - size / 2, size, size);
const shown = (element: Element | undefined): DOMRect | null => {
  const rect = element?.getBoundingClientRect();
  return rect && rect.width > 1 && rect.height > 1 ? rect : null;
};

/** before개에서 after개로 줄 때 사라지는 것들의 자리. 화면이 바뀌기 전에 잰다 */
export function counterSpots(field: "me" | "opp", owner: string, key: string, before: number, after: number): CounterSpot[] {
  const slots = SLOTS[key];
  if (slots) {
    const found: DOMRect[] = [];
    let base = 0;
    for (const { selector, max, size } of slots.lists) {
      const elements = document.querySelectorAll(`.field-${field} ${selector}`);
      for (let index = Math.max(after, base); index < Math.min(before, base + max); index++) {
        const rect = shown(elements[index - base]);
        if (rect) found.unshift(square(rect, size(rect)));
      }
      base += max;
    }
    if (found.length) {
      const every = Math.max(1, found.length / MOST);
      return Array.from({ length: Math.min(MOST, found.length) }, (_, index) => ({ rect: found[Math.floor(index * every)], delay: index * slots.gap }));
    }
  }
  const spots: CounterSpot[] = [];
  const badge = shown(document.querySelector(`.portrait.side-${owner} [data-passive="${CSS.escape(key)}"]`) ?? undefined);
  if (badge) {
    const size = Math.max(30, vmin() * 5);
    const count = Math.min(BADGE_MOST, before - after);
    for (let index = 0; index < count; index++) spots.push({ rect: square(badge, size, (index - (count - 1) / 2) * size * 0.45), delay: index * 90 });
  }
  if (key === "yin" || key === "yang") {
    for (const half of document.querySelectorAll(`.field-${field} .tao-half.is-${key}`)) {
      const rect = shown(half);
      if (rect) spots.push({ rect: square(rect, vmin() * 10), delay: 0, mark: true });
    }
  }
  // 가로 화면에서는 떠 있는 효과 카드가 초상을 가린다. 카드가 사라진 뒤에 낸다
  const popup = cardRectAnywhere(POPUP_ID);
  const covered = popup && spots.some(({ rect }) => rect.left < popup.right && rect.right > popup.left && rect.top < popup.bottom && rect.bottom > popup.top);
  return covered ? spots.map((spot) => ({ ...spot, delay: spot.delay + POPUP_LEFT_MS })) : spots;
}
