import { useEffect, useRef, type RefObject } from "react";
import { bolt, burst, stream } from "../anim/particles";
import { stateOn } from "../backdrops";
import { packStateFx } from "../fx/loader";
import { runSteps } from "../fx/recipe";
import type { PlayerState } from "../protocol";

/**
 * 패시브 상태가 켜져 있는 동안 필드 위에 계속 피어오르는 파티클(배경 그림 위에 얹힌다).
 *
 * 차지(루트)        배틀 존 카드 둘레에 전기 불티, 가끔 작은 번개
 * 암야(레브)        필드에 검은 깃털이 내려앉고 보랏빛 그림자
 * 하이텐션(미녕이)  필드 곳곳과 배틀 존 카드에 분홍·금빛 반짝임
 * 서리(부쿠키)      서리가 걸린 쪽 배틀 존 카드 둘레에 얼음 알갱이와 냉기
 * 청염(무영)        배틀 존 카드 아래·옆에서 푸른 도깨비불이 피어오른다
 * 오버 리밋(니아)   배틀 존 카드에서 청록·분홍 불티와 조각이 넘쳐 나오고 가끔 전기가 튄다
 * 다운 스탠스(델피) 필드 바닥을 주황 먼지가 양옆으로 스친다
 * 제로 슈트(핀프)   배틀 존 카드에 붉은 경고 빛이 맥박치고 불티가 떨어진다
 * 예고(키스)        필드 위쪽에서 빈 카드 조각이 팔랑이며 내려앉는다
 * 디제스터 원(요한) 필드 위로 보랏빛 별똥이 비스듬히 떨어진다
 *
 * 캐릭터 연출 묶음(fx/packs)의 states에 켜질 때(onset) 연출이 있으면 그것도 낸다(예: 리타 레기온).
 * 켜지는 순간(처음 그릴 때는 빼고) 한 번 크게 터진다. 특성 무효(매혹)면 멈춘다.
 */

type Point = { x: number; y: number; scale?: number };

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const rand = (a: number, b: number) => a + Math.random() * (b - a);

function battleRect(field: "me" | "opp"): DOMRect | null {
  const selectors = [`.field-${field} .battle-zone .card`, `.field-${field} .battle-zone`];
  for (const selector of selectors) {
    const rect = document.querySelector<HTMLElement>(selector)?.getBoundingClientRect();
    if (rect && rect.width > 4 && rect.height > 4) return rect;
  }
  return null;
}

/** 사각형 둘레의 아무 점 */
function onEdge(rect: DOMRect): Point {
  const along = Math.random() * 2 * (rect.width + rect.height);
  const scale = Math.max(0.5, Math.min(1.3, rect.height / (vmin() * 12)));
  if (along < rect.width) return { x: rect.left + along, y: rect.top, scale };
  if (along < rect.width * 2) return { x: rect.left + along - rect.width, y: rect.bottom, scale };
  const y = rect.top + ((along - rect.width * 2) % rect.height);
  return { x: along < rect.width * 2 + rect.height ? rect.left : rect.right, y, scale };
}

function inside(rect: DOMRect | null | undefined, top = 0, bottom = 1): Point[] {
  if (!rect || rect.width < 4) return [];
  return [{ x: rect.left + Math.random() * rect.width, y: rect.top + rect.height * rand(top, bottom) }];
}

const center = (rect: DOMRect) => ({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
const fit = (rect: DOMRect) => Math.max(0.7, Math.min(1.5, rect.height / (vmin() * 12)));

/** 사각형의 아래 변과 양옆 아래쪽(불길이 피어오르는 자리) */
function lowerEdge(rect: DOMRect): Point {
  const scale = fit(rect) * 0.85;
  const r = Math.random();
  if (r < 0.5) return { x: rect.left + Math.random() * rect.width, y: rect.bottom - rect.height * 0.04, scale };
  return { x: r < 0.75 ? rect.left : rect.right, y: rect.top + rect.height * rand(0.35, 1), scale };
}

/** 켜질 때 배틀 카드(없으면 필드) 가운데서 한 번 터진다 */
const onsetBurst = (preset: Parameters<typeof burst>[0]) => (field: "me" | "opp", box: RefObject<HTMLElement | null>) => {
  const rect = battleRect(field) ?? box.current?.getBoundingClientRect();
  if (!rect) return;
  const c = center(rect);
  burst(preset, c.x, c.y, { scale: fit(rect) });
};

interface AuraSpec {
  key: string;
  run: (field: "me" | "opp", box: RefObject<HTMLElement | null>) => () => void;
  onset: (field: "me" | "opp", box: RefObject<HTMLElement | null>) => void;
}

const AURAS: AuraSpec[] = [
  {
    key: "charge",
    run: (field) => {
      const stop = stream(() => {
        const rect = battleRect(field);
        return rect ? [onEdge(rect)] : [];
      }, "volt", 40);
      // 가끔 카드 둘레에서 작은 번개가 튄다
      const timer = setInterval(() => {
        const rect = battleRect(field);
        if (!rect || document.hidden) return;
        const a = onEdge(rect);
        const angle = Math.random() * Math.PI * 2;
        const len = rect.height * rand(0.25, 0.45);
        bolt(a, { x: a.x + Math.cos(angle) * len, y: a.y + Math.sin(angle) * len }, { ms: 260, scale: 0.35, branches: 1 });
      }, 1700);
      return () => {
        stop();
        clearInterval(timer);
      };
    },
    onset: (field) => {
      const rect = battleRect(field);
      if (!rect) return;
      const c = center(rect);
      bolt({ x: c.x + rand(-1, 1) * rect.width * 0.4, y: c.y - rect.height * 1.6 }, c, { scale: 1, ms: 460 });
    },
  },
  {
    key: "dark_night",
    run: (_field, box) => {
      const stop = stream(() => inside(box.current?.getBoundingClientRect(), 0, 0.6), "night", 2.4);
      return stop;
    },
    onset: (field, box) => {
      const rect = battleRect(field) ?? box.current?.getBoundingClientRect();
      if (!rect) return;
      const c = center(rect);
      burst("nightBurst", c.x, c.y, { scale: Math.max(0.7, Math.min(1.5, rect.height / (vmin() * 12))) });
    },
  },
  {
    key: "high_tension",
    run: (field, box) => {
      const stops = [
        stream(() => inside(box.current?.getBoundingClientRect()), "tension", 5),
        stream(() => {
          const rect = battleRect(field);
          return rect ? [onEdge(rect)] : [];
        }, "tension", 5),
      ];
      return () => stops.forEach((stop) => stop());
    },
    onset: (field, box) => {
      const rect = battleRect(field) ?? box.current?.getBoundingClientRect();
      if (!rect) return;
      const c = center(rect);
      burst("tensionBurst", c.x, c.y, { scale: Math.max(0.7, Math.min(1.5, rect.height / (vmin() * 12))) });
    },
  },
  {
    key: "frost",
    run: (field) =>
      stream(() => {
        const rect = battleRect(field);
        return rect ? [onEdge(rect)] : [];
      }, "frost", 18),
    onset: (field) => {
      const rect = battleRect(field);
      if (!rect) return;
      const c = center(rect);
      burst("ice", c.x, c.y, { scale: 0.8, amount: 0.6 });
    },
  },
  {
    key: "blue_flame",
    run: (field) =>
      stream(() => {
        const rect = battleRect(field);
        return rect ? [lowerEdge(rect)] : [];
      }, "blueFlame", 70),
    onset: onsetBurst("blueFlameBurst"),
  },
  {
    key: "over_limit",
    run: (field) => {
      const stop = stream(() => {
        const rect = battleRect(field);
        return rect ? [onEdge(rect)] : [];
      }, "overload", 34);
      const timer = setInterval(() => {
        const rect = battleRect(field);
        if (!rect || document.hidden) return;
        const a = onEdge(rect);
        const angle = Math.random() * Math.PI * 2;
        const len = rect.height * rand(0.3, 0.5);
        bolt(a, { x: a.x + Math.cos(angle) * len, y: a.y + Math.sin(angle) * len }, { ms: 240, scale: 0.3, branches: 1, hue: Math.random() < 0.5 ? 185 : 320 });
      }, 2300);
      return () => {
        stop();
        clearInterval(timer);
      };
    },
    onset: onsetBurst("overloadBurst"),
  },
  {
    key: "down_stance",
    run: (_field, box) => stream(() => inside(box.current?.getBoundingClientRect(), 0.86, 0.98), "dust", 7),
    onset: (field, box) => {
      const rect = battleRect(field) ?? box.current?.getBoundingClientRect();
      if (!rect) return;
      burst("stanceBurst", rect.left + rect.width / 2, rect.bottom - rect.height * 0.05, { scale: fit(rect) });
    },
  },
  {
    key: "zero_suit",
    run: (field) =>
      stream(() => {
        const rect = battleRect(field);
        if (!rect) return [];
        return [{ x: rect.left + rect.width * rand(0.2, 0.8), y: rect.top + rect.height * rand(0.2, 0.8), scale: fit(rect) }];
      }, "exposed", 9),
    onset: onsetBurst("scrap"),
  },
  {
    key: "advance_notice",
    run: (_field, box) => stream(() => inside(box.current?.getBoundingClientRect(), 0, 0.45), "notice", 2),
    onset: onsetBurst("noticeBurst"),
  },
  {
    key: "disaster_one",
    run: (_field, box) => stream(() => inside(box.current?.getBoundingClientRect(), 0, 0.35), "omen", 3),
    onset: onsetBurst("omenBurst"),
  },
];

function Aura({ spec, field, box }: { spec: AuraSpec; field: "me" | "opp"; box: RefObject<HTMLElement | null> }) {
  useEffect(() => spec.run(field, box), [spec, field, box]);
  return null;
}

export function StateAuras({ player, mine, dim, box }: { player: PlayerState; mine: boolean; dim: boolean; box: RefObject<HTMLElement | null> }) {
  const field = mine ? "me" : "opp";
  const on = AURAS.filter((spec) => stateOn(player, spec.key));
  const active = dim ? [] : on;
  // 켜진 상태 키 전부(연출 묶음의 상태 연출도 여기서 찾는다)
  const onKeys = Object.keys(player.passive_state ?? {})
    .filter((key) => stateOn(player, key))
    .sort()
    .join(",");
  // 켜지는 순간 한 번 터진다. 처음 그릴 때 이미 켜져 있던 것과, 매혹이 풀려 다시 보이는 것은 빼고
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    const now = new Set(onKeys ? onKeys.split(",") : []);
    const before = seen.current;
    seen.current = now;
    if (!before || dim) return;
    for (const key of now) {
      if (before.has(key)) continue;
      const packed = packStateFx(key)?.onset;
      if (packed) runSteps(packed, { field }, 0, 1, (ms) => ms);
      else AURAS.find((spec) => spec.key === key)?.onset(field, box);
    }
    // dim은 일부러 의존성에서 뺀다(풀릴 때 다시 터지지 않게)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onKeys, field, box]);
  return (
    <>
      {active.map((spec) => (
        <Aura key={spec.key} spec={spec} field={field} box={box} />
      ))}
    </>
  );
}
