import type { BoardCard, PlayEnvelope, Side, VisibleCard } from "../protocol";
import { later } from "./fx";
import { cardRectAnywhere, playBurst, playCrawl, playMissile, playProjectile, playScreenStroke, playStamp, sideZoneRect } from "./boardFx";
import { along, bolt, burst, missile, snowstorm } from "./particles";

/**
 * 캐릭터 카드 연출 2차(이제벨·린·무영·부쿠키·핀프·미녕이·CMYK·리타·루트·이오몽). 비올라·타오·울프는 cardFx.ts.
 * 리타·루트·미녕이 달빛화살·이오몽·핀프 파츠 낙하는 그림 없이 파티클(anim/particles.ts)로만 그린다.
 * 차지·암야·하이텐션·서리처럼 켜져 있는 동안의 연출은 components/StateAuras.tsx.
 * 요한 홀짝 적중은 공개 배너의 카드 뒤 배경(playback.ts card_guess_resolved)으로만 보인다.
 * 재생기(playback.ts)가 이벤트마다 부르고, 보드 위 그림 연출(boardFx.ts)을 예약한다.
 * 그림은 play/public/effects/(원본·프롬프트: docs/gemini/CARD_EFFECT_IMAGES_BATCH2.md). 없으면 보이지 않을 뿐 진행은 같다.
 */

export interface FxContext {
  envelope: PlayEnvelope;
  me: Side;
  speed: number;
  dur: (ms: number) => number;
}

const LANDED = new Set(["hit", "counter"]);

/** 이제벨 */
const JEZEBEL_BROOD = "CB03-AT-024"; // 스파이더링 브루드: 상대 리스트에 거미
const JEZEBEL_LULLABY = "CB04-AT-027"; // 머시풀 럴러바이: 거미를 데려와 1장당 200
/** 린 */
/** 무영 */
const MUYOUNG_RAIN = "DFR-AT-037"; // 폭우참: 깃털 1장당 100을 여러 번
const MUYOUNG_ULTIMATE = "RFS-AT-001"; // 극검 -무영참-
/** 부쿠키 */
const BUKUKI_CHILL = "CB04-AT-013"; // 냉기 방출: 상대 8FP 잃음 + 서리
const BUKUKI_ULTIMATE = "CB04-AT-001"; // 설국
/** 핀프 */
const FINF_DRILL = "DFR-AT-040"; // 스핀 드릴: 100을 2~3번
const FINF_PART = /(^|\s)(R ARM|L ARM|ARM|LEG|OPTION)\s*:/i;
/** 미녕이 */
const MINYEONG_MARK = "CB03-AT-002"; // 너 내가 찍었어: 상대 루멘 존으로
const MINYEONG_ARROW = "CB03-AT-006"; // 달빛화살
/** 리타 */
const RITA_JUDGMENT = "CB01-AT-028"; // 별의 심판(얼티밋)
const RITA_SHOOTING_STAR = "CB02-AT-035"; // 슈팅스타
const RITA_STARLIGHT = "LMI-AT-006"; // 스타라이트
/** 루트 */
const ROOT_HIGH_VOLTAGE = "CB01-AT-010"; // 하이 볼티지
/** 이오몽 */
const IOMONG_SNOW_DANCE = "CB02-AT-007"; // 설풍비무
/** 니아 */

/** CMYK 세트 음표 색: 시안 → 마젠타 → 노랑 → 흰색(K) 순서로 돈다 */
const CMYK_HUES: (number | null)[] = [188, 318, 52, null];
let cmykIndex = 0;

/** 같은 원인 카드가 연달아 주는 데미지 순번(폭우참·스핀 드릴 연타를 조금씩 비껴 쏜다) */
let streak = { id: "", count: 0 };

const other = (side: Side): Side => (side === "p1" ? "p2" : "p1");
const fieldOf = (ctx: FxContext, side: Side) => (side === ctx.me ? "me" : "opp") as "me" | "opp";

function codeOf(card: BoardCard | undefined): string {
  return card && !card.hidden ? String(card.code ?? "").toUpperCase() : "";
}

function findCard(envelope: PlayEnvelope, instanceId: unknown): { side: Side; card: VisibleCard } | null {
  if (!instanceId) return null;
  for (const side of ["p1", "p2"] as const) {
    for (const cards of Object.values(envelope.state.players[side]?.zones ?? {})) {
      const card = (cards as BoardCard[]).find((item) => !item.hidden && item.instance_id === instanceId);
      if (card) return { side, card: card as VisibleCard };
    }
  }
  return null;
}

function battleCardOf(envelope: PlayEnvelope, side: Side): string | undefined {
  return envelope.state.players[side]?.zones.battle?.find((item) => !item.hidden)?.instance_id;
}

/** 배틀 판정: 부딪히는 순간(impact, ms ×1)에 낼 연출을 예약한다. 예약했으면 true(카드 돌진 대신 이 연출로 보인다) */
export function charJudged(ctx: FxContext, payload: Record<string, unknown>, impact: number): boolean {
  let staged = false;
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    const code = String(cards[side]?.card_code ?? "").toUpperCase();
    if (!code) continue;
    const landed = LANDED.has(String(result[side] ?? ""));
    const target = cards[other(side)]?.card_instance_id;
    const targetField = fieldOf(ctx, other(side));
    // ahead: 날아가는 시간만큼 먼저 쏜다(ms ×1). replace면 카드끼리 부딪히는 돌진 대신 이 연출로 맞힌다
    const run = (fn: () => void, ahead = 0, replace = true) => {
      if (replace) staged = true;
      later(ctx.dur(Math.max(0, impact - ahead)), fn);
    };
    const source = cards[side]?.card_instance_id;
    if (code === JEZEBEL_BROOD && landed) {
      run(() => playBurst("jezebel_web", target, targetField, ctx.speed, { scale: 1.9, ms: 1500 }));
    } else if (code === MUYOUNG_ULTIMATE && landed) {
      run(() => playScreenStroke("muyoung_slash", ctx.speed, { ms: 1200, angle: 0, height: 0.42 }));
    } else if (code === BUKUKI_ULTIMATE) {
      // 수비 얼티밋: 막아 내는 순간 눈보라가 화면을 쓸고 지나간다(그림 없이 파티클로만)
      run(() => snowstorm(1800, { speed: ctx.speed }));
    } else if (code === RITA_JUDGMENT && landed) {
      run(() => meteorShower(target, targetField, ctx.speed), SHOWER_AHEAD);
    } else if (code === RITA_SHOOTING_STAR && landed) {
      run(() => shootingStar(target, targetField, ctx.speed), METEOR_MS);
    } else if (code === RITA_STARLIGHT && landed) {
      run(() => starlight(target, targetField, ctx.speed));
    } else if (code === ROOT_HIGH_VOLTAGE && landed) {
      run(() => highVoltage(target, targetField, ctx.speed));
    } else if (code === MINYEONG_ARROW && landed) {
      run(() => moonArrow(source, target, targetField, ctx.speed), ARROW_MS);
    } else if (code === IOMONG_SNOW_DANCE && landed) {
      // 발로 쓸어 차는 기술이라 돌진은 그대로 두고 눈바람만 함께 스친다
      run(() => snowGust(target, targetField, ctx.speed), 120, false);
    }
  }
  return staged;
}

// ---------------------------------------------------------------------------- 리타·루트·미녕이·이오몽(파티클)

const METEOR_MS = 420;
const SHOWER_COUNT = 7;
const SHOWER_GAP = 85;
/** 마지막(가장 큰) 별똥별이 부딪히는 순간에 닿도록 먼저 쏘기 시작하는 시간 */
const SHOWER_AHEAD = METEOR_MS + (SHOWER_COUNT - 1) * SHOWER_GAP;
const ARROW_MS = 340;

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const centerOf = (rect: DOMRect) => ({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
/** 맞는 카드(없으면 그쪽 배틀 존) */
const targetRect = (id: string | undefined, field: "me" | "opp") =>
  cardRectAnywhere(id) ?? document.querySelector<HTMLElement>(`.field-${field} .battle-zone`)?.getBoundingClientRect() ?? null;
const cardScale = (rect: DOMRect) => Math.max(0.6, Math.min(1.4, rect.height / (vmin() * 12)));

/** 별의 심판: 별똥별이 위에서 연달아 쏟아져 상대 카드에 떨어진다 */
function meteorShower(targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  if (!rect) return;
  const c = centerOf(rect);
  const scale = cardScale(rect);
  const count = SHOWER_COUNT;
  for (let i = 0; i < count; i++) {
    const last = i === count - 1;
    const to = last ? c : { x: c.x + (Math.random() - 0.5) * rect.width * 1.6, y: c.y + (Math.random() - 0.5) * rect.height * 0.9 };
    const from = { x: to.x + window.innerWidth * (0.18 + Math.random() * 0.12), y: -vmin() * 8 };
    missile(from, to, {
      speed,
      ms: METEOR_MS,
      delay: i * SHOWER_GAP,
      arc: 0.04,
      lift: 0,
      hue: 46,
      scale: scale * (last ? 1.5 : 0.8 + Math.random() * 0.3),
      head: 0.8,
      trail: "stardust",
      impact: "starHit",
    });
  }
}

/** 슈팅스타: 별똥별 하나가 꼬리를 끌며 떨어진다 */
function shootingStar(targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  if (!rect) return;
  const c = centerOf(rect);
  missile({ x: c.x - window.innerWidth * 0.3, y: -vmin() * 6 }, c, {
    speed,
    ms: METEOR_MS,
    arc: -0.05,
    lift: 0,
    hue: 46,
    scale: cardScale(rect) * 1.2,
    head: 0.8,
    trail: "stardust",
    impact: "starHit",
  });
}

/** 스타라이트: 맞은 카드에서 별빛이 흩어진다 */
function starlight(targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  if (!rect) return;
  const c = centerOf(rect);
  burst("starHit", c.x, c.y, { speed, scale: cardScale(rect) * 0.8 });
  burst("starlight", c.x, c.y, { speed, scale: cardScale(rect) });
}

/** 하이 볼티지: 상대 카드 위로 번개가 내리꽂힌다 */
function highVoltage(targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  if (!rect) return;
  const c = centerOf(rect);
  const scale = cardScale(rect);
  bolt({ x: c.x + (Math.random() - 0.5) * rect.width * 0.8, y: Math.max(-vmin() * 4, c.y - rect.height * 2.6) }, c, { speed, scale: scale * 1.2, ms: 460 });
}

/** 달빛화살: 미녕이 카드에서 푸른 달빛 화살이 곧게 날아가 꽂힌다 */
function moonArrow(sourceId: string | undefined, targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  const from = cardRectAnywhere(sourceId);
  if (!rect || !from) return;
  missile(centerOf(from), centerOf(rect), {
    speed,
    ms: ARROW_MS,
    arc: 0.06,
    lift: 0.04,
    hue: 215,
    scale: cardScale(rect),
    head: 0.65,
    trail: "moonTrail",
    impact: "moonHit",
  });
}

/** 설풍비무: 상대 카드 아랫단을 눈바람이 옆으로 쓸고 지나간다 */
function snowGust(targetId: string | undefined, field: "me" | "opp", speed: number) {
  const rect = targetRect(targetId, field);
  if (!rect) return;
  const y = rect.top + rect.height * 0.72;
  const scale = cardScale(rect);
  along("gust", { x: rect.left - rect.width * 1.2, y }, { x: rect.right + rect.width * 1.2, y: y - rect.height * 0.12 }, { speed, scale, density: 1.6, delayMs: 260 });
}

/** 체력 변화: 폭우참 깃털, 스핀 드릴, 머시풀 럴러바이 거미 한 마리당 타격. 연출 길이(ms ×1), 없으면 0 */
export function charHpChanged(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  if (Number(payload.amount ?? 0) >= 0) return 0;
  const sourceId = payload.source_card_instance_id ? String(payload.source_card_instance_id) : "";
  if (!sourceId) return 0;
  const found = findCard(ctx.envelope, sourceId);
  const code = codeOf(found?.card);
  streak = streak.id === sourceId ? { id: sourceId, count: streak.count + 1 } : { id: sourceId, count: 0 };
  const target = battleCardOf(ctx.envelope, side);
  const field = fieldOf(ctx, side);
  if (code === MUYOUNG_RAIN) return playProjectile("muyoung_feather", sourceId, target, field, ctx.speed, { index: streak.count, sparkHue: 200 });
  if (code === FINF_DRILL) return playProjectile("finf_drill", sourceId, target, field, ctx.speed, { index: streak.count, glow: false, spin: true, sparkHue: 30 });
  // 핀프의 효과 데미지(복서 건 100×2, 리니어 버스터, 아머 피어서 등): 파츠에서 미사일을 쏴 꽂는다
  if (found && found.side !== side && payload.source === "effect" && isFinf(ctx.envelope, found.side)) {
    return playMissile(launcherRect(ctx, found.side, sourceId), target, field, ctx.speed, streak.count);
  }
  if (code === JEZEBEL_LULLABY && streak.count > 0) {
    // 첫 타격은 기술 자체의 데미지, 그 뒤가 거미 한 마리당 200
    return playBurst("hit_spark", target, field, ctx.speed, { scale: 1, hue: 350, ms: 480 }) ? 380 : 0;
  }
  return 0;
}

/** 핀프(캐릭터 이름, 또는 루멘 존에 파츠를 둔 플레이어) */
function isFinf(envelope: PlayEnvelope, side: Side): boolean {
  const player = envelope.state.players[side];
  const name = String(player?.character?.name ?? "").trim().toLowerCase();
  if (name === "핀프" || name === "finf" || name === "フィンフ") return true;
  return (player?.zones.lumen ?? []).some((card) => !card.hidden && FINF_PART.test(String((card as VisibleCard).name ?? "")));
}

/** 미사일 발사 자리: 루멘 존의 R ARM(리볼버 런처) → 다른 ARM → 원인 카드 → 핀프 루멘 존 */
function launcherRect(ctx: FxContext, side: Side, sourceId: string): DOMRect | null {
  const parts = (ctx.envelope.state.players[side]?.zones.lumen ?? []).filter(
    (card): card is VisibleCard => !card.hidden && FINF_PART.test(String((card as VisibleCard).name ?? "")),
  );
  const order = [/R ARM/i, /ARM/i, /./];
  for (const pattern of order) {
    for (const card of parts) {
      if (!pattern.test(String(card.name ?? ""))) continue;
      const rect = cardRectAnywhere(card.instance_id);
      if (rect) return rect;
    }
  }
  return cardRectAnywhere(sourceId) ?? sideZoneRect(side, "lumen", fieldOf(ctx, side));
}

/** FP 변화: 냉기 방출로 상대가 FP를 잃으면 얼음이 깨진다 */
export function charFpChanged(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  if (Number(payload.amount ?? 0) >= 0) return 0;
  const found = findCard(ctx.envelope, payload.source_card_instance_id);
  if (codeOf(found?.card) !== BUKUKI_CHILL) return 0;
  return playBurst("bukuki_ice_burst", battleCardOf(ctx.envelope, side), fieldOf(ctx, side), ctx.speed, { scale: 2.2, ms: 1000, spin: true }) ? 600 : 0;
}

/**
 * 카드 이동(재생기가 카드를 옮긴 뒤): 거미가 기어 오고, 핀프 파츠가 장착되고, 미녕이가 도장을 찍는다.
 * landing: 날아가는 카드가 도착하는 때(ms ×1).
 */
export function charCardMoved(
  ctx: FxContext,
  move: { from: Side; to: Side; fromZone: string; toZone: string; card: BoardCard; counterKey: string; owner?: Side },
  landing: number,
) {
  const { from, to, fromZone, toZone, card, counterKey } = move;
  if (counterKey === "spider_token" && fromZone === "list" && toZone === "lumen" && from !== to) {
    const index = streak.id === "spider-crawl" ? streak.count + 1 : 0;
    streak = { id: "spider-crawl", count: index };
    // 재생기가 이미 한 마리씩 간격을 두므로 따로 늦추지 않는다. 수십 마리면 열 마리 뒤로는 셋 중 하나만 그린다.
    if (index >= 10 && index % 3) return;
    playCrawl("jezebel_spiderling", sideZoneRect(from, "list", fieldOf(ctx, from)), sideZoneRect(to, "lumen", fieldOf(ctx, to)), ctx.speed, 0);
    return;
  }
  // 핀프 파츠가 떨어져 나간다(특성 ①·부스터 펀치·라스트 워드 등): 카드가 떠나기 전 자리에서 쇳조각이 튄다
  if (!card.hidden && fromZone === "lumen" && toZone !== "lumen" && FINF_PART.test(String((card as VisibleCard).name ?? ""))) {
    // 카드를 못 찾으면(루멘 존이 더미로 접혀 있으면) 루멘 존 가운데
    const rect = cardRectAnywhere(card.instance_id) ?? sideZoneRect(from, "lumen", fieldOf(ctx, from));
    if (rect) {
      const c = centerOf(rect);
      burst("scrap", c.x, c.y, { speed: ctx.speed, scale: cardScale(rect) });
    }
    return;
  }
  if (card.hidden || toZone !== "lumen") return;
  const name = String((card as VisibleCard).name ?? "");
  const code = codeOf(card);
  if (code === MINYEONG_MARK && from !== to) {
    // 옮겨진 그 카드 가운데에 작게 찍는다(카드를 못 찾으면 루멘 존 가운데)
    later(ctx.dur(landing), () =>
      playStamp("minyeong_mark", cardRectAnywhere(card.instance_id) ?? sideZoneRect(to, "lumen", fieldOf(ctx, to)), ctx.speed, "is-stamp", 0.55),
    )
    return;
  }
  if (FINF_PART.test(name)) {
    later(ctx.dur(landing), () =>
      playBurst("finf_assemble", (card as VisibleCard).instance_id, fieldOf(ctx, to), ctx.speed, { scale: 2.8, ms: 1200, shake: false }),
    );
  }
}

/** CMYK 세트: 세트된 기술 위로 음표가 터진다(시안·마젠타·노랑·흰색 순서) */
export function charCardAttached(ctx: FxContext, side: Side, payload: Record<string, unknown>): number {
  const hue = CMYK_HUES[cmykIndex++ % CMYK_HUES.length];
  const host = payload.host_instance_id ? String(payload.host_instance_id) : undefined;
  // 흰색(K)은 색을 입히지 않은 은빛 음표
  return playBurst("cmyk_notes", host, fieldOf(ctx, side), ctx.speed, { scale: 2, hue, ms: 1100, shake: false, particles: hue == null ? "notesMono" : undefined }) ? 500 : 0;
}
