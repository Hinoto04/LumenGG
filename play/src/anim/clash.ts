import { burst } from "./particles";
import { handTarget, playDodgeWind, playScreen } from "./boardFx";
import { buildStrikePlan, isPanCard, isSlashCard, spawnGhost, spawnSyncedProp, strikeSpecOf, type StrikePlanResult } from "./strikeChoreo";
import { timeWarp } from "./timeWarp";
import { isRefinedFx } from "../fx/style";
import type { Side } from "../protocol";
import { playFxSound, playSound, type SoundName } from "../sound/sfx";

/**
 * 배틀 판정 연출: 배틀존의 두 카드가 서로에게 돌진한다.
 *
 * hit      공격이 수비를 뚫음. 맞은 카드는 흑백이 된다.
 * counter  빠른 공격이 상대 공격을 끊음. 끊긴 공격 카드는 흑백이 된다.
 * grab     잡기. 히트와 같고 소리만 다르다.
 * trade    같은 속도의 공격끼리 서로 맞는다(둘 다 히트).
 * clash    상쇄. 두 카드가 가운데에서 부딪혀 튕겨 난다.
 * guarded  방어당함. 공격 카드가 수비 카드에 부딪혀 튕겨 나온다.
 * dodge    회피. 공격이 지나가고 수비 카드는 옆으로 비킨다.
 *
 * 보드 카드(Card.tsx의 data-instance-id)를 Web Animations로 움직인다. motion이 쓰는 transform이 아니라
 * 개별 속성(translate·rotate·filter)만 건드리므로 레이아웃 애니메이션과 겹치지 않는다.
 * 흑백은 카드가 배틀존을 떠날 때까지 남고, 새 페이즈·초기화 때 clearClash()로 지운다.
 */

export type ClashKind = "hit" | "counter" | "grab" | "trade" | "clash" | "guarded" | "dodge" | "double_dodge";

export interface ClashPlan {
  kind: ClashKind;
  /** 돌진하는 쪽(clash·trade·double_dodge는 양쪽) */
  attacker: Side;
}

/** 판정 결과(side → result)에서 연출을 고른다. 둘 다 수비 등 부딪힘이 없으면 null. */
export function clashPlan(result: Partial<Record<Side, string>>): ClashPlan | null {
  const p1 = result.p1 ?? "";
  const p2 = result.p2 ?? "";
  const pair = (a: string, b: string): Side | null => (p1 === a && p2 === b ? "p1" : p2 === a && p1 === b ? "p2" : null);
  if (p1 === "clash" || p2 === "clash") return { kind: "clash", attacker: "p1" };
  if (p1 === "hit" && p2 === "hit") return { kind: "trade", attacker: "p1" };
  if (p1 === "dodge" && p2 === "dodge") return { kind: "double_dodge", attacker: "p1" };
  const counter = pair("counter", "countered");
  if (counter) return { kind: "counter", attacker: counter };
  const guarded = pair("guarded", "guard");
  if (guarded) return { kind: "guarded", attacker: guarded };
  const dodged = pair("opponent_dodge", "dodge");
  if (dodged) return { kind: "dodge", attacker: dodged };
  const grabbed = pair("hit", "grabbed");
  if (grabbed) return { kind: "grab", attacker: grabbed };
  const hit = pair("hit", "failed_defense") ?? pair("hit", "none") ?? pair("counter", "failed_defense") ?? pair("counter", "none");
  if (hit) return { kind: p1 === "counter" || p2 === "counter" ? "counter" : "hit", attacker: hit };
  return null;
}

/** 이 연출 전체 길이(×1 기준, ms). 재생기는 이만큼 기다린다. */
export const CLASH_MS = 1100;

/** 부딪힐 때 뿌릴 파티클. directed면 돌진한 방향으로 튄다 */
const IMPACT_PARTICLES: Partial<Record<ClashKind, { preset: string; scale?: number; amount?: number; directed?: boolean }>> = {
  hit: { preset: "impact", directed: true },
  counter: { preset: "impact", scale: 1.3, amount: 1.5, directed: true },
  trade: { preset: "impact", scale: 1.15, amount: 1.3 },
  clash: { preset: "clash" },
  guarded: { preset: "guard", scale: 1.2 },
  grab: { preset: "impact", scale: 0.8, amount: 0.5 },
};

const IMPACT_SOUND: Record<ClashKind, SoundName> = {
  hit: "hit",
  counter: "counter",
  grab: "grab",
  trade: "hit",
  clash: "clash",
  guarded: "guard",
  dodge: "dodge",
  double_dodge: "dodge",
};

let running: Animation[] = [];
let lifted: HTMLElement[] = [];
let timers: ReturnType<typeof setTimeout>[] = [];
let tempNodes: HTMLElement[] = [];
let savedOrigins: [HTMLElement, string][] = [];

function trackAnim(animation: Animation) {
  running.push(animation);
}

function trackNode(node: HTMLElement | null) {
  if (node) tempNodes.push(node);
}

function setTempOrigin(element: HTMLElement, origin: string) {
  savedOrigins.push([element, element.style.transformOrigin]);
  element.style.transformOrigin = origin;
}

function cardElement(instanceId: string | undefined): HTMLElement | null {
  if (!instanceId) return null;
  return document.querySelector<HTMLElement>(`.battle-zone [data-instance-id="${CSS.escape(instanceId)}"]`);
}

function center(element: HTMLElement) {
  const rect = element.getBoundingClientRect();
  return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2, h: rect.height };
}

/** 돌진하는 카드가 상대 필드 위로 지나가도록 잠시 위로 올린다. */
function lift(element: HTMLElement, z = 40) {
  for (const node of [element, element.closest<HTMLElement>(".field")]) {
    if (!node) continue;
    // .card·.field는 이미 position: relative다.
    node.style.zIndex = String(z);
    lifted.push(node);
  }
}

function run(element: HTMLElement, keyframes: Keyframe[], duration: number, options: KeyframeAnimationOptions = {}) {
  const animation = element.animate(keyframes, { duration, easing: "linear", ...options });
  running.push(animation);
  return animation;
}

function px(x: number, y: number) {
  return `${Math.round(x)}px ${Math.round(y)}px`;
}

/** 맞은 카드: 하얗게 번쩍이고 흔들린 뒤 흑백으로 남는다. gray가 false면(동시 히트) 흑백으로 남기지 않는다 */
function struck(element: HTMLElement, duration: number, strong: boolean, gray = true) {
  const amp = strong ? 9 : 6;
  run(
    element,
    [
      { translate: "0px 0px", rotate: "0deg" },
      { translate: px(amp, -amp / 2), rotate: strong ? "-3deg" : "-1.5deg", offset: 0.15 },
      { translate: px(-amp, amp / 2), rotate: strong ? "2.5deg" : "1deg", offset: 0.35 },
      { translate: px(amp / 2, 0), rotate: "-1deg", offset: 0.55 },
      { translate: "0px 0px", rotate: "0deg" },
    ],
    duration * 0.5,
  );
  if (!gray) {
    run(element, [{ filter: "brightness(1)" }, { filter: "brightness(2.2)", offset: 0.15 }, { filter: "brightness(1)" }], duration * 0.45);
    return;
  }
  run(
    element,
    [
      { filter: "brightness(2.4) saturate(0.6)" },
      { filter: "brightness(1.2) grayscale(0.6)", offset: 0.25 },
      { filter: "brightness(0.85) grayscale(1)" },
    ],
    duration * 0.45,
    { fill: "forwards" },
  );
}

/**
 * 연출을 시작한다. ids: side → 배틀 카드 instance_id. speed: 재생 배속.
 * 카드가 화면에 없으면(좁은 화면에서 접힘 등) 소리만 낸다.
 */
export function playClash(plan: ClashPlan, ids: Partial<Record<Side, string>>, speed: number, quiet = false, still = false, codes?: Partial<Record<Side, string | undefined>>) {
  const scale = 1 / Math.max(speed, 1);
  const total = CLASH_MS * scale;
  const attackerSide = plan.attacker;
  const targetSide: Side = attackerSide === "p1" ? "p2" : "p1";
  const attacker = cardElement(ids[attackerSide]);
  const target = cardElement(ids[targetSide]);
  const impactAt = total * 0.3;
  const soundTimer = (ms: number, name: SoundName) => {
    if (!quiet) timers.push(setTimeout(() => playSound(name), ms));
  };
  soundTimer(0, "rush");
  const panGuard = isRefinedFx() && plan.kind === "guarded" && isPanCard(codes?.[targetSide]);
  const panStrike = isRefinedFx() && (plan.kind === "hit" || plan.kind === "counter" || plan.kind === "grab") && isPanCard(codes?.[attackerSide]);
  if (!quiet && (panGuard || panStrike)) {
    timers.push(setTimeout(() => playFxSound("wpn_pan", { gain: 0.92 }), impactAt));
  } else {
    soundTimer(impactAt, IMPACT_SOUND[plan.kind]);
  }
  if (!attacker) return;
  if (still) {
    settleStill(plan, attacker, target, total, impactAt);
    return;
  }

  const from = center(attacker);
  const to = target ? center(target) : { x: from.x, y: from.y + (from.y > window.innerHeight / 2 ? -1 : 1) * from.h * 1.4, h: from.h };
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const distance = Math.hypot(dx, dy) || 1;
  // 카드가 겹치기 직전(카드 높이의 약 0.55배 앞)에서 멈춘다.
  const reach = Math.max(0, 1 - (from.h * 0.55) / distance);
  const back = (k: number) => px(-dx * k, -dy * k);
  const toward = (k: number) => px(dx * k, dy * k);
  const rushEasing = "cubic-bezier(.5,0,.9,.6)";
  // 맞는 순간 접점에서 파티클이 터진다(anim/particles.ts)
  const contactK = plan.kind === "clash" ? 0.5 : Math.max(0, 1 - (from.h * 0.32) / distance);
  const contact = { x: from.x + dx * contactK, y: from.y + dy * contactK };
  const sparkAngle = (Math.atan2(dy, dx) * 180) / Math.PI;
  const particle = IMPACT_PARTICLES[plan.kind];
  if (particle) {
    timers.push(
      setTimeout(
        () =>
          burst(particle.preset, contact.x, contact.y, {
            speed,
            scale: particle.scale,
            amount: particle.amount,
            angle: particle.directed ? sparkAngle : undefined,
            spread: particle.directed ? 150 : undefined,
          }),
        impactAt,
      ),
    );
  }

  lift(attacker);
  const refined = isRefinedFx();
  switch (plan.kind) {
    case "clash": {
      // 두 카드가 가운데에서 만나 서로 튕겨 난다(신규 스타일은 짧은 힘겨루기 떨림 추가).
      const meet = Math.max(0, 0.5 - (from.h * 0.28) / distance);
      for (const [element, sign] of [
        [attacker, 1],
        [target, -1],
      ] as const) {
        if (!element) continue;
        lift(element);
        const go = (k: number) => px(dx * k * sign, dy * k * sign);
        const frames: Keyframe[] = refined
          ? [
              { translate: "0px 0px", rotate: "0deg", easing: rushEasing },
              { translate: go(-0.07), offset: 0.12, easing: rushEasing },
              { translate: go(meet), rotate: `${sign * 2.5}deg`, offset: 0.28, easing: "linear" },
              { translate: px(dx * meet * sign + sign * 4, dy * meet * sign - 3), rotate: `${sign * 1}deg`, offset: 0.32, easing: "linear" },
              { translate: px(dx * meet * sign - sign * 4, dy * meet * sign + 3), rotate: `${sign * 3.5}deg`, offset: 0.36, easing: "ease-out" },
              { translate: go(meet - 0.22), rotate: `${-sign * 7}deg`, offset: 0.54, easing: "ease-in-out" },
              { translate: go(0.03), rotate: `${sign * 1.5}deg`, offset: 0.78 },
              { translate: "0px 0px", rotate: "0deg" },
            ]
          : [
              { translate: "0px 0px", rotate: "0deg", easing: rushEasing },
              { translate: go(-0.06), offset: 0.12, easing: rushEasing },
              { translate: go(meet), rotate: `${sign * 2}deg`, offset: 0.3, easing: "ease-out" },
              { translate: go(meet - 0.18), rotate: `${-sign * 6}deg`, offset: 0.48, easing: "ease-in-out" },
              { translate: go(0.03), rotate: `${sign * 1.5}deg`, offset: 0.75 },
              { translate: "0px 0px", rotate: "0deg" },
            ];
        run(element, frames, total);
        run(element, [{ filter: "brightness(1)" }, { filter: "brightness(2)", offset: 0.3 }, { filter: "brightness(1)", offset: 0.55 }], total);
      }
      return;
    }
    case "trade": {
      // 같은 속도: 둘 다 돌진해 서로 맞는다.
      for (const [element, sign] of [
        [attacker, 1],
        [target, -1],
      ] as const) {
        if (!element) continue;
        lift(element);
        const go = (k: number) => px(dx * k * sign, dy * k * sign);
        run(
          element,
          [
            { translate: "0px 0px", easing: rushEasing },
            { translate: go(-0.06), offset: 0.12, easing: rushEasing },
            { translate: go(Math.max(0, 0.5 - (from.h * 0.2) / distance)), offset: 0.3, easing: "ease-out" },
            { translate: "0px 0px" },
          ],
          total * 0.75,
        );
        // 둘 다 맞았으니 어느 쪽도 진 것이 아니다: 번쩍이며 흔들리기만 하고 흑백으로 남지 않는다
        timers.push(setTimeout(() => struck(element, total, false, false), impactAt));
      }
      return;
    }
    case "double_dodge": {
      // 서로 비켜 지나간다(신규 스타일은 잔상 카드 2장 남김).
      for (const [element, sign] of [
        [attacker, 1],
        [target, -1],
      ] as const) {
        if (!element) continue;
        const shift = sign * from.h * 0.45;
        playDodgeWind(element.getBoundingClientRect(), shift, speed, CLASH_MS * 0.05);
        if (refined) {
          timers.push(setTimeout(() => trackNode(spawnGhost(element, shift * 0.25, 0, 340 / Math.max(speed, 1), trackAnim)), total * 0.08));
          timers.push(setTimeout(() => trackNode(spawnGhost(element, shift * 0.6, 0, 340 / Math.max(speed, 1), trackAnim)), total * 0.18));
        }
        run(
          element,
          [
            { translate: "0px 0px", opacity: 1 },
            { translate: px(shift, 0), opacity: 0.55, offset: 0.35 },
            { translate: "0px 0px", opacity: 1 },
          ],
          total * 0.8,
          { easing: "ease-in-out" },
        );
      }
      return;
    }
    case "guarded": {
      // 부딪힌 뒤 크게 튕겨 나온다. 방어한 카드는 살짝 밀렸다 버틴다.
      run(
        attacker,
        [
          { translate: "0px 0px", rotate: "0deg", easing: rushEasing },
          { translate: back(0.08), offset: 0.12, easing: rushEasing },
          { translate: toward(reach), rotate: "0deg", offset: 0.3, easing: "cubic-bezier(.2,.8,.3,1)" },
          { translate: back(0.22), rotate: "-7deg", offset: 0.55, easing: "ease-in-out" },
          { translate: toward(0.04), rotate: "2deg", offset: 0.75 },
          { translate: "0px 0px", rotate: "0deg" },
        ],
        total,
      );
      if (target) {
        run(
          target,
          [
            { translate: "0px 0px", filter: "brightness(1)" },
            { translate: "0px 0px", filter: "brightness(1)", offset: 0.29 },
            { translate: toward(0.05), filter: "brightness(1.8)", offset: 0.36 },
            { translate: "0px 0px", filter: "brightness(1)", offset: 0.6 },
            { translate: "0px 0px", filter: "brightness(1)" },
          ],
          total,
        );
      }
      return;
    }
    case "dodge": {
      // 공격이 지나쳐 가고, 수비 카드는 옆으로 비켜 반투명해진다.
      run(
        attacker,
        [
          { translate: "0px 0px", easing: rushEasing },
          { translate: back(0.08), offset: 0.12, easing: rushEasing },
          { translate: toward(Math.min(1, reach + 0.15)), offset: 0.34, easing: "ease-out" },
          { translate: toward(Math.min(1, reach + 0.2)), offset: 0.5, easing: "ease-in-out" },
          { translate: "0px 0px" },
        ],
        total,
      );
      if (target) {
        // 비켜 서는 순간 바람 줄기가 스친다(신규 스타일은 잔상 카드 2장 남김)
        const shift = from.h * 0.55;
        playDodgeWind(target.getBoundingClientRect(), shift, speed, CLASH_MS * 0.2);
        if (refined) {
          timers.push(setTimeout(() => trackNode(spawnGhost(target, shift * 0.28, 0, 360 / Math.max(speed, 1), trackAnim)), total * 0.22));
          timers.push(setTimeout(() => trackNode(spawnGhost(target, shift * 0.65, 0, 360 / Math.max(speed, 1), trackAnim)), total * 0.28));
        }
        run(
          target,
          [
            { translate: "0px 0px", opacity: 1 },
            { translate: "0px 0px", opacity: 1, offset: 0.2 },
            { translate: px(shift, 0), opacity: 0.45, offset: 0.36 },
            { translate: px(shift, 0), opacity: 0.45, offset: 0.55 },
            { translate: "0px 0px", opacity: 1 },
          ],
          total,
          { easing: "ease-in-out" },
        );
      }
      return;
    }
    default: {
      // hit·counter·grab: 돌진해 맞히고 돌아온다. 맞은 카드는 흑백으로 남는다.
      const strong = plan.kind === "counter";
      if (refined && strong) timers.push(setTimeout(() => timeWarp(0.08, 50 / Math.max(speed, 1), 70 / Math.max(speed, 1)), impactAt));
      run(
        attacker,
        [
          { translate: "0px 0px", rotate: "0deg", easing: rushEasing },
          { translate: back(strong ? 0.12 : 0.08), rotate: strong ? "-4deg" : "0deg", offset: 0.12, easing: rushEasing },
          { translate: toward(reach), rotate: strong ? "3deg" : "0deg", offset: 0.3, easing: "ease-out" },
          { translate: toward(reach - 0.06), rotate: "0deg", offset: 0.45, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg" },
        ],
        total,
      );
      if (target) timers.push(setTimeout(() => struck(target, total, strong), impactAt));
    }
  }
}

/**
 * 기술 연출이 맞히는 장면을 대신할 때: 카드는 제자리에 둔 채 판정 결과만 보인다.
 * 맞은 카드는 번쩍였다가 흑백으로 남고, 막은 카드는 빛나고, 피한 카드는 잠깐 옅어진다.
 */
function settleStill(plan: ClashPlan, attacker: HTMLElement, target: HTMLElement | null, total: number, impactAt: number) {
  const gray = (element: HTMLElement | null) => {
    if (!element) return;
    timers.push(
      setTimeout(
        () =>
          run(
            element,
            [{ filter: "brightness(2.4) saturate(0.6)" }, { filter: "brightness(1.2) grayscale(0.6)", offset: 0.25 }, { filter: "brightness(0.85) grayscale(1)" }],
            total * 0.45,
            { fill: "forwards" },
          ),
        impactAt,
      ),
    );
  };
  switch (plan.kind) {
    case "clash":
      return;
    case "trade":
      // 동시 히트: 둘 다 번쩍이기만 하고 흑백으로 남지 않는다
      for (const element of [attacker, target]) {
        if (element) run(element, [{ filter: "brightness(1)" }, { filter: "brightness(1)", offset: 0.27 }, { filter: "brightness(2.2)", offset: 0.34 }, { filter: "brightness(1)", offset: 0.6 }, { filter: "brightness(1)" }], total);
      }
      return;
    case "guarded":
      if (target) run(target, [{ filter: "brightness(1)" }, { filter: "brightness(1)", offset: 0.29 }, { filter: "brightness(1.8)", offset: 0.36 }, { filter: "brightness(1)", offset: 0.6 }], total);
      return;
    case "dodge":
    case "double_dodge":
      if (target) run(target, [{ opacity: 1 }, { opacity: 1, offset: 0.25 }, { opacity: 0.45, offset: 0.36 }, { opacity: 0.45, offset: 0.55 }, { opacity: 1 }], total);
      return;
    default:
      gray(target);
  }
}

/** 남은 연출(흑백 포함)과 예약된 소리를 지운다. */
export function clearClash() {
  timers.forEach(clearTimeout);
  timers = [];
  running.forEach((animation) => animation.cancel());
  running = [];
  for (const node of tempNodes) node.remove();
  tempNodes = [];
  for (const [node, origin] of savedOrigins) node.style.transformOrigin = origin;
  savedOrigins = [];
  for (const node of lifted) node.style.zIndex = "";
  lifted = [];
}

/** 끝난 돌진의 z-index만 되돌린다(흑백은 남긴다). */
export function settleClash() {
  for (const node of lifted) node.style.zIndex = "";
  lifted = [];
  running = running.filter((animation) => animation.playState !== "finished" || animation.effect?.getTiming().fill === "forwards");
}

/** 데미지를 줄 공격 카드가 판정 때 미리 맞히지 않고 기다린다는 표시: 카드가 잠깐 빛나며 숨을 고른다. */
export function playReady(ids: (string | undefined)[], speed: number) {
  const total = (CLASH_MS * 0.6) / Math.max(speed, 1);
  for (const id of ids) {
    const element = cardElement(id);
    if (!element) continue;
    run(
      element,
      [
        { scale: "1", filter: "brightness(1)" },
        { scale: "1.06", filter: "brightness(1.5)", offset: 0.35 },
        { scale: "1", filter: "brightness(1)" },
      ],
      total,
      { easing: "ease-in-out" },
    );
  }
}

/** 타격 하나의 시간(×1, ms): 부딪히는 순간과 전체 길이 */
export interface Strike {
  impact: number;
  total: number;
  /** 부딪힌 점(숫자를 띄울 곳, 크기 0) */
  rect: DOMRect | null;
}

/** 보드에 그려진(효과 팝업·이동 중 그림이 아닌) 그 카드 */
function boardCard(instanceId: string): HTMLElement | null {
  const inBattle = cardElement(instanceId);
  if (inBattle && inBattle.getBoundingClientRect().width) return inBattle;
  return (
    [...document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`)].find(
      (element) => element.getBoundingClientRect().width > 0 && !element.closest(".fx-layer, .move-layer, .stat-layer"),
    ) ?? null
  );
}

/** 그 쪽 배틀 존에서 맞을 카드(맨 위에 보이는 카드), 없으면 배틀 존 자리 */
function battleTarget(side: Side, preferId?: string): HTMLElement | null {
  const preferred = preferId ? cardElement(preferId) : null;
  if (preferred?.closest(`.battle-zone[data-drop-owner="${side}"]`) && preferred.getBoundingClientRect().width) return preferred;
  const zone = document.querySelector<HTMLElement>(`.battle-zone[data-drop-owner="${side}"]`);
  if (!zone) return null;
  const cards = [...zone.querySelectorAll<HTMLElement>("[data-instance-id]")].filter((element) => element.getBoundingClientRect().width > 0);
  return cards[cards.length - 1] ?? (zone.getBoundingClientRect().width ? zone : null);
}

/** 맞은 손패: 하얗게 번쩍이며 흔들린다(배틀 카드와 달리 흑백으로 남지 않는다). push가 있으면 타격 방향·스쿼시 반영 */
function handStruck(element: HTMLElement, duration: number, strong: boolean, push?: StrikePlanResult["hitPush"]) {
  if (push) {
    const frames: Keyframe[] = push.squash
      ? [
          { translate: "0px 0px", scale: "1 1", rotate: "0deg", filter: "brightness(1)" },
          { translate: px(push.x, -push.y * 0.6), scale: "1.14 0.78", rotate: `${push.tilt}deg`, filter: "brightness(2.1)", offset: 0.14 },
          { translate: px(-push.x * 0.35, push.y * 0.3), scale: "0.94 1.08", rotate: `${-push.tilt * 0.5}deg`, filter: "brightness(1.3)", offset: 0.38 },
          { translate: px(push.x * 0.15, 0), scale: "1.03 0.97", rotate: `${push.tilt * 0.2}deg`, offset: 0.65 },
          { translate: "0px 0px", scale: "1 1", rotate: "0deg", filter: "brightness(1)" },
        ]
      : [
          { translate: "0px 0px", rotate: "0deg", filter: "brightness(1)" },
          { translate: px(push.x, push.y), rotate: `${push.tilt}deg`, filter: "brightness(2.1)", offset: 0.14 },
          { translate: px(-push.x * 0.4, -push.y * 0.3), rotate: `${-push.tilt * 0.45}deg`, filter: "brightness(1.35)", offset: 0.36 },
          { translate: px(push.x * 0.2, push.y * 0.15), rotate: `${push.tilt * 0.2}deg`, offset: 0.62 },
          { translate: "0px 0px", rotate: "0deg", filter: "brightness(1)" },
        ];
    run(element, frames, duration * (strong ? 0.62 : 0.48));
    return;
  }
  const amp = strong ? 12 : 6;
  run(
    element,
    [
      { translate: "0px 0px", filter: "brightness(1)" },
      { translate: px(amp, -amp / 2), filter: "brightness(2)", offset: 0.12 },
      { translate: px(-amp, amp / 2), filter: "brightness(1.5)", offset: 0.3 },
      { translate: px(amp / 2, -amp / 3), filter: "brightness(1.2)", offset: 0.5 },
      { translate: px(-amp / 3, 0), offset: 0.7 },
      { translate: "0px 0px", filter: "brightness(1)" },
    ],
    duration * (strong ? 0.6 : 0.45),
  );
}

/** 마무리 타격: 천천히 커지며 물러나는 숨 고르기만 느리고, 출발부터는 보통 타격과 같은 속도(×1, ms) */
const FINAL_WINDUP_MS = 1000;
const FINAL_APPROACH_MS = CLASH_MS * 0.18;
const FINAL_RECOIL_MS = CLASH_MS * 0.7;

/** 신규 연출 얼티밋 공격 타격: 탄력 있게 물러나며 화면을 살짝 확대했다가 강하게 내리꽂는다(×1, ms) */
const ULT_WINDUP_MS = 780;
const ULT_APPROACH_MS = CLASH_MS * 0.17;
const ULT_RECOIL_MS = CLASH_MS * 0.72;

/** 카드의 앞(내 쪽 카드는 위, 상대 쪽 카드는 아래)이 목표를 바라보게 돌릴 각도(도, 시계 방향) */
function aimAngle(dx: number, dy: number): number {
  const angle = dy <= 0 ? Math.atan2(dx, -dy) : Math.atan2(-dx, dy);
  const deg = (angle * 180) / Math.PI;
  return Math.max(-75, Math.min(75, deg));
}

/**
 * 카드 데미지를 넣는 순간의 타격: 공격 카드가 상대 배틀 존의 카드에 돌진해 맞히고 돌아온다.
 * 판정 때가 아니라 데미지를 처리하는 시점(hp_changed)에 부른다. 콤보로 쓴 카드도 같다.
 * final이면 마무리 타격: 부딪히기 직전까지 슬로 모션으로 다가간다.
 * 공격 카드가 화면에 없으면 null(부른 쪽은 숫자만 띄운다).
 */
export function playStrike(
  attackerId: string,
  targetSide: Side,
  speed: number,
  options: { strong?: boolean; final?: boolean; ultimate?: boolean; grapple?: boolean; quiet?: boolean; code?: string | null } = {},
): Strike | null {
  if (typeof document === "undefined") return null;
  const attacker = boardCard(attackerId);
  // 상대 플레이어 쪽(손패)을 친다. 손패 자리를 못 찾으면 배틀 존
  const hand = handTarget(targetSide);
  const target = hand ?? battleTarget(targetSide);
  if (!attacker) return null;
  const scale = 1 / Math.max(speed, 1);
  const strong = !!options.strong || !!options.final || !!options.ultimate;
  const from = center(attacker);
  const to = target ? center(target) : { x: from.x, y: from.y + (from.y > window.innerHeight / 2 ? -1 : 1) * from.h * 1.4, h: from.h };
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const distance = Math.hypot(dx, dy) || 1;
  const reach = Math.max(0, 1 - (from.h * 0.55) / distance);
  const back = (k: number) => px(-dx * k, -dy * k);
  const toward = (k: number) => px(dx * k, dy * k);
  const rushEasing = "cubic-bezier(.5,0,.9,.6)";
  // 카드는 상대 손패 중앙을 바라보고 친다(옆에 놓인 콤보·캐치 카드도 비스듬히 미끄러지지 않게)
  const aim = aimAngle(dx, dy);
  const turn = (extra: number) => `${aim + extra}deg`;
  let impact: number;
  let total: number;
  let frames: Keyframe[];
  let choreo: StrikePlanResult | null = null;
  const spec = !options.final && !options.ultimate ? strikeSpecOf(options.code) : null;
  if (options.final) {
    total = FINAL_WINDUP_MS + FINAL_APPROACH_MS + FINAL_RECOIL_MS;
    impact = FINAL_WINDUP_MS + FINAL_APPROACH_MS;
    const at = (ms: number) => ms / total;
    frames = [
      { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.25,.1,.25,1)" },
      // 숨 고르기만 느리게: 목표를 향해 돌며 천천히 커지면서 물러난다
      { translate: back(0.16), rotate: turn(-5), scale: "1.16", offset: at(FINAL_WINDUP_MS), easing: rushEasing },
      // 출발부터는 보통 타격과 같은 속도
      { translate: toward(reach), rotate: turn(4), scale: "1.12", offset: at(impact), easing: "ease-out" },
      { translate: toward(reach - 0.08), rotate: turn(0), scale: "1.04", offset: at(impact + FINAL_RECOIL_MS * 0.2), easing: "ease-in-out" },
      { translate: "0px 0px", rotate: "0deg", scale: "1" },
    ];
  } else if (options.grapple) {
    // 라스트 워드: 상대를 붙잡고 과부하 떨림 뒤 자폭한다(복귀하지 않고 폭심지에서 파편화)
    total = 1360;
    impact = 1040;
    const at = (ms: number) => ms / total;
    frames = [
      { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.16,.84,.28,1)" },
      { translate: back(0.22), rotate: turn(-8), scale: "1.2", offset: at(340), easing: "cubic-bezier(.62,0,.95,.42)" },
      { translate: toward(reach), rotate: turn(4), scale: "1.18", offset: at(520), easing: "ease-out" },
      { translate: px(dx * reach + 7, dy * reach - 5), rotate: turn(-3), scale: "1.24", offset: at(640), easing: "linear" },
      { translate: px(dx * reach - 7, dy * reach + 5), rotate: turn(3), scale: "1.28", offset: at(760), easing: "linear" },
      { translate: px(dx * reach + 9, dy * reach - 6), rotate: turn(-4), scale: "1.34", offset: at(900), easing: "linear" },
      { translate: toward(reach), rotate: turn(0), scale: "1.42", offset: at(impact), easing: "ease-out" },
      { translate: toward(reach), rotate: turn(0), scale: "1.5", offset: 1 },
    ];
  } else if (options.ultimate) {
    total = ULT_WINDUP_MS + ULT_APPROACH_MS + ULT_RECOIL_MS;
    impact = ULT_WINDUP_MS + ULT_APPROACH_MS;
    const at = (ms: number) => ms / total;
    frames = [
      { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.16,.84,.28,1)" },
      // 탄력 있는 예비 동작: 빠르게 튕겨 물러났다가 살짝 숨을 고르며 한 번 더 깊게 응축한다
      { translate: back(0.2), rotate: turn(-7), scale: "1.18", offset: at(ULT_WINDUP_MS * 0.3), easing: "cubic-bezier(.45,.05,.55,.95)" },
      { translate: back(0.15), rotate: turn(-4), scale: "1.22", offset: at(ULT_WINDUP_MS * 0.62), easing: "cubic-bezier(.45,.05,.55,.95)" },
      { translate: back(0.24), rotate: turn(-9), scale: "1.28", offset: at(ULT_WINDUP_MS), easing: "cubic-bezier(.62,0,.95,.42)" },
      // 침착하게 응축한 힘을 폭발시켜 단숨에 타격
      { translate: toward(reach), rotate: turn(4), scale: "1.2", offset: at(impact), easing: "ease-out" },
      { translate: toward(reach - 0.08), rotate: turn(0), scale: "1.08", offset: at(impact + ULT_RECOIL_MS * 0.22), easing: "ease-in-out" },
      { translate: "0px 0px", rotate: "0deg", scale: "1" },
    ];
  } else if (spec) {
    total = CLASH_MS;
    impact = CLASH_MS * 0.3;
    choreo = buildStrikePlan(spec, dx, dy, reach, aim, from.h);
    frames = choreo.frames;
  } else {
    total = CLASH_MS;
    impact = CLASH_MS * 0.3;
    frames = [
      { translate: "0px 0px", rotate: "0deg", easing: rushEasing },
      { translate: back(strong ? 0.12 : 0.08), rotate: turn(strong ? -4 : 0), offset: 0.12, easing: rushEasing },
      { translate: toward(reach), rotate: turn(strong ? 3 : 0), offset: 0.3, easing: "ease-out" },
      { translate: toward(reach - 0.06), rotate: turn(0), offset: 0.45, easing: "ease-in-out" },
      { translate: "0px 0px", rotate: "0deg" },
    ];
  }
  const realTotal = total * scale;
  const realImpact = impact * scale;
  lift(attacker);
  // 얼티밋 공격은 준비 동안 카드를 중심으로 보드를 살짝 확대하고 가장자리를 조여 무게감을 준다
  if ((options.ultimate || options.grapple) && !options.final) {
    const zoomIn = options.grapple ? 340 : ULT_WINDUP_MS * 0.58;
    const zoomHold = options.grapple ? 700 : ULT_WINDUP_MS * 0.42 + ULT_APPROACH_MS;
    const zoomOut = options.grapple ? 380 : ULT_RECOIL_MS * 0.52;
    playScreen(
      {
        effect: "zoom",
        in: zoomIn,
        ms: zoomHold,
        out: zoomOut,
        strength: options.grapple ? 0.42 : 0.36,
        center: attacker.getBoundingClientRect(),
        panTo: (hand ?? target)?.getBoundingClientRect() ?? null,
      },
      speed,
    );
    playScreen({ effect: "vignette", in: zoomIn * 0.8, ms: zoomHold, out: zoomOut * 0.85, strength: options.grapple ? 0.56 : 0.4 }, speed);
  }
  const originBefore = choreo ? attacker.style.transformOrigin : null;
  if (choreo) setTempOrigin(attacker, choreo.transformOrigin);
  run(attacker, frames, realTotal);
  if (spec?.prop && choreo) {
    const sign = dy <= 0 ? 1 : -1;
    const oriented = spec.prop.offset
      ? {
          ...spec.prop,
          offset: [spec.prop.offset[0] * sign, spec.prop.offset[1] * sign] as [number, number],
          ...(spec.prop.raw && sign < 0 ? { angle: (spec.prop.angle ?? 0) + 180 } : {}),
        }
      : spec.prop;
    trackNode(spawnSyncedProp(attacker, oriented, choreo, realTotal, trackAnim));
  }
  if (choreo?.evadeAt) {
    const first = choreo.evadeAt[0];
    if (first) playDodgeWind(attacker.getBoundingClientRect(), first.dx * 2.2, speed, 0);
    for (const ghost of choreo.evadeAt) {
      timers.push(setTimeout(() => trackNode(spawnGhost(attacker, ghost.dx, ghost.dy, 320 * scale, trackAnim)), realTotal * ghost.offset));
    }
  }
  if (choreo?.tugAt && (hand || target)) {
    const grabbed = hand ?? target!;
    timers.push(
      setTimeout(
        () =>
          run(
            grabbed,
            [
              { translate: "0px 0px" },
              { translate: px(-dx * 0.09, -dy * 0.09), offset: 0.5 },
              { translate: "0px 0px" },
            ],
            140 * scale,
            { easing: "ease-in-out" },
          ),
        realTotal * choreo.tugAt,
      ),
    );
  }
  if (!options.quiet) {
    const rushAt = options.final ? FINAL_WINDUP_MS * 0.85 * scale : options.grapple ? 340 * scale : options.ultimate ? ULT_WINDUP_MS * 0.86 * scale : 0;
    const slashOnly = isRefinedFx() && isSlashCard(options.code);
    const panHit = isRefinedFx() && isPanCard(options.code);
    timers.push(setTimeout(() => playSound("rush"), rushAt));
    if (options.grapple) timers.push(setTimeout(() => playSound("grab"), 520 * scale));
    // 프라이팬 기술은 둔탁한 타격음 대신 맑고 청아한 깡!(wpn_pan) 소리만 재생한다
    if (panHit) timers.push(setTimeout(() => playFxSound("wpn_pan", { gain: 0.92 }), realImpact));
    // 베기 기술은 둔탁한 부딪힘 소리(hit/counter) 대신 실제 베기 효과음(wpn_slash)만 남긴다
    else if (!slashOnly) timers.push(setTimeout(() => playSound(strong || options.grapple ? "counter" : "hit"), realImpact));
  }
  const contactK = Math.max(0, 1 - (from.h * 0.32) / distance);
  const contact = { x: from.x + dx * contactK, y: from.y + dy * contactK };
  const sparkAngle = (Math.atan2(dy, dx) * 180) / Math.PI;
  timers.push(
    setTimeout(() => {
      if (choreo?.hitstop && !options.final) timeWarp(0.08, choreo.hitstop * scale, 80 * scale);
      burst("impact", contact.x, contact.y, {
        speed,
        scale: options.final ? 1.8 : strong ? 1.3 : 1,
        amount: options.final ? 2.4 : strong ? 1.5 : 1,
        angle: sparkAngle,
        spread: 150,
      });
      if (hand) handStruck(hand, CLASH_MS * scale, strong, choreo?.hitPush);
      else if (target && target.matches("[data-instance-id]")) struck(target, CLASH_MS * scale, strong);
      // 센 타격(500 이상)은 보드도 짧게 흔들린다. 마무리는 마무리 화면이 흔든다.
      if (strong && !options.final) playScreen({ effect: "shake", ms: 260, strength: 0.45 }, speed);
    }, realImpact),
  );
  // 돌진이 끝나면 들어 올린 카드와 회전축을 되돌린다(맞은 카드의 흑백은 남는다).
  const raised = [attacker, attacker.closest<HTMLElement>(".field")];
  timers.push(
    setTimeout(() => {
      if (originBefore !== null) {
        attacker.style.transformOrigin = originBefore;
        savedOrigins = savedOrigins.filter(([node]) => node !== attacker);
      }
      for (const node of raised) if (node) node.style.zIndex = "";
      lifted = lifted.filter((node) => !raised.includes(node));
    }, realTotal + 30),
  );
  // 숫자는 부딪힌 점(접점)에서 나온다
  return { impact, total, rect: new DOMRect(contact.x, contact.y, 0, 0) };
}
