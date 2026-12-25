import { useEffect, useRef, useSyncExternalStore, type RefObject } from "react";
import { bolt, stream } from "../anim/particles";
import { stateOn } from "../backdrops";
import { fxPacksVersion, packStateFx, subscribeFxPacks } from "../fx/loader";
import { condContext, type FxCondContext } from "../fx/conditions";
import { battleOf, runSteps } from "../fx/recipe";
import { isRefinedFx } from "../fx/style";
import { showCutIn } from "../anim/fx";
import { perspective, usePlay } from "../store";
import type { AuraEmitter, StateFx } from "../fx/types";
import type { PlayerState } from "../protocol";

/**
 * 패시브 상태가 켜져 있는 동안 필드 위에 계속 피어오르는 파티클(배경 그림 위에 얹힌다).
 * 무엇을 뿜을지는 캐릭터 연출 묶음(fx/packs)의 states가 정한다(aura·arcs·onset). 여기는 그리는 방법만 안다.
 * 예: 루트 차지는 배틀 카드 둘레에 전기 불티와 가끔 작은 번개, 레브 암야는 필드에 검은 깃털.
 *
 * 켜지는 순간(처음 그릴 때는 빼고) onset이 한 번 터진다. 특성 무효(매혹)면 멈춘다.
 * 부쿠키 서리처럼 상대에게 거는 상태도 상태를 가진 쪽 필드에 그린다.
 */

type Point = { x: number; y: number; scale?: number };

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const rand = (a: number, b: number) => a + Math.random() * (b - a);
const fit = (rect: DOMRect) => Math.max(0.7, Math.min(1.5, rect.height / (vmin() * 12)));

/** 사각형 둘레의 아무 점 */
function onEdge(rect: DOMRect): Point {
  const along = Math.random() * 2 * (rect.width + rect.height);
  const scale = Math.max(0.5, Math.min(1.3, rect.height / (vmin() * 12)));
  if (along < rect.width) return { x: rect.left + along, y: rect.top, scale };
  if (along < rect.width * 2) return { x: rect.left + along - rect.width, y: rect.bottom, scale };
  const y = rect.top + ((along - rect.width * 2) % rect.height);
  return { x: along < rect.width * 2 + rect.height ? rect.left : rect.right, y, scale };
}

/** 사각형의 아래 변과 양옆 아래쪽(불길이 피어오르는 자리) */
function lowerEdge(rect: DOMRect): Point {
  const scale = fit(rect) * 0.85;
  const r = Math.random();
  if (r < 0.5) return { x: rect.left + Math.random() * rect.width, y: rect.bottom - rect.height * 0.04, scale };
  return { x: r < 0.75 ? rect.left : rect.right, y: rect.top + rect.height * rand(0.35, 1), scale };
}

/** 사각형 안(band: 높이 범위) */
function inside(rect: DOMRect, band: [number, number] = [0, 1], scaled = false): Point {
  return { x: rect.left + Math.random() * rect.width, y: rect.top + rect.height * rand(band[0], band[1]), scale: scaled ? fit(rect) : undefined };
}

function emitterPoints(emitter: AuraEmitter, field: "me" | "opp", box: RefObject<HTMLElement | null>): () => Point[] {
  return () => {
    if (emitter.where === "field") {
      const rect = box.current?.getBoundingClientRect();
      return rect && rect.width > 4 ? [inside(rect, emitter.band)] : [];
    }
    const rect = battleOf(field);
    if (!rect) return [];
    if (emitter.where === "edge") return [onEdge(rect)];
    if (emitter.where === "lower") return [lowerEdge(rect)];
    return [inside(rect, emitter.band ?? [0.2, 0.8], true)];
  };
}

/** 켜져 있는 동안의 연출을 시작하고, 멈추는 함수를 돌려준다 */
function startAura(fx: StateFx, field: "me" | "opp", box: RefObject<HTMLElement | null>): () => void {
  const stops = (fx.aura ?? []).map((emitter) => stream(emitterPoints(emitter, field, box), emitter.preset, emitter.rate));
  const arcs = fx.arcs;
  if (arcs) {
    // 가끔 배틀 카드 둘레에서 작은 번개가 튄다
    const timer = setInterval(() => {
      const rect = battleOf(field);
      if (!rect || document.hidden) return;
      const a = onEdge(rect);
      const angle = Math.random() * Math.PI * 2;
      const len = rect.height * rand(0.3, 0.5);
      const hue = arcs.hues?.length ? arcs.hues[Math.floor(Math.random() * arcs.hues.length)] : undefined;
      bolt(a, { x: a.x + Math.cos(angle) * len, y: a.y + Math.sin(angle) * len }, { ms: arcs.ms ?? 260, scale: arcs.scale ?? 0.35, branches: 1, hue });
    }, arcs.every);
    stops.push(() => clearInterval(timer));
  }
  return () => stops.forEach((stop) => stop());
}

function Aura({ fx, field, box }: { fx: StateFx; field: "me" | "opp"; box: RefObject<HTMLElement | null> }) {
  useEffect(() => startAura(fx, field, box), [fx, field, box]);
  return null;
}

/** 켜지는 순간 연출의 조건 맥락: 지금 판에서 이 상태를 가진 쪽이 self */
function onsetCond(player: PlayerState, mine: boolean): FxCondContext {
  const envelope = usePlay.getState().envelope;
  if (!envelope?.state?.players) return { self: player, viewer: mine ? "me" : "opp" };
  const { me, opp } = perspective(envelope);
  return { ...condContext(envelope, mine ? me : opp, me), self: player };
}

export function StateAuras({ player, mine, dim, box }: { player: PlayerState; mine: boolean; dim: boolean; box: RefObject<HTMLElement | null> }) {
  const field = mine ? "me" : "opp";
  // 묶음을 늦게 받아도 이미 켜진 상태의 연출이 시작되게 다시 그린다
  useSyncExternalStore(subscribeFxPacks, fxPacksVersion);
  const onKeys = Object.keys(player.passive_state ?? {})
    .filter((key) => stateOn(player, key))
    .sort();
  const auras = dim
    ? []
    : onKeys.flatMap((key) => {
        const fx = packStateFx(key);
        return fx && (fx.aura?.length || fx.arcs) ? [{ key, fx }] : [];
      });
  const joined = onKeys.join(",");
  // 켜지는 순간 한 번 터진다. 처음 그릴 때 이미 켜져 있던 것과, 매혹이 풀려 다시 보이는 것은 빼고
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    const now = new Set(joined ? joined.split(",") : []);
    const before = seen.current;
    seen.current = now;
    if (!before || dim) return;
    for (const key of now) {
      if (before.has(key)) continue;
      if (key === "down_stance" && isRefinedFx()) {
        const envelope = usePlay.getState().envelope;
        const side = envelope ? (mine ? perspective(envelope).me : perspective(envelope).opp) : mine ? "p1" : "p2";
        showCutIn({ side, kind: "custom", mine, title: "", word: "@sig:down_stance_on" }, 920);
      }
      const onset = packStateFx(key)?.onset;
      if (onset) runSteps(onset, { field, cond: onsetCond(player, mine) }, 0, 1, (ms) => ms);
    }
    if (isRefinedFx() && before.has("down_stance") && !now.has("down_stance")) {
      const envelope = usePlay.getState().envelope;
      const side = envelope ? (mine ? perspective(envelope).me : perspective(envelope).opp) : mine ? "p1" : "p2";
      showCutIn({ side, kind: "custom", mine, title: "", word: "@sig:down_stance_off" }, 860);
    }
    // dim은 일부러 의존성에서 뺀다(풀릴 때 다시 터지지 않게)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joined, field]);
  return (
    <>
      {auras.map(({ key, fx }) => (
        <Aura key={key} fx={fx} field={field} box={box} />
      ))}
    </>
  );
}
