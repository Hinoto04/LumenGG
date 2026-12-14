import type { BoardCard, PlayEnvelope, Side, VisibleCard } from "../protocol";
import { later } from "./fx";
import { playBurst, playCrawl, playProjectile, playScreenStroke, playStamp, sideZoneRect } from "./boardFx";

/**
 * 캐릭터 카드 연출 2차(요한·이제벨·린·무영·부쿠키·핀프·미녕이·CMYK·니아). 비올라·타오·울프는 cardFx.ts.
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
const RIN_ULTIMATE = "CB01-AT-031"; // 나찰폭염사왕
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
/** 니아 */
const NIA_CANNONS = new Set(["AWL-AT-015", "PMP-AT-013"]); // 라이! 레피! 캐논!·블래스트!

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

/** 니아의 포격: 히트·카운터면 돌진 전에 타오 빔처럼 쏜다(그림만 다르다) */
export function niaCannon(payload: Record<string, unknown>): { side: Side; own?: string; other?: string } | null {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    if (!NIA_CANNONS.has(String(cards[side]?.card_code ?? "").toUpperCase())) continue;
    if (!LANDED.has(String(result[side] ?? ""))) continue;
    return { side, own: cards[side]?.card_instance_id, other: cards[other(side)]?.card_instance_id };
  }
  return null;
}

/** 배틀 판정: 부딪히는 순간(impact, ms ×1)에 낼 연출을 예약한다 */
export function charJudged(ctx: FxContext, payload: Record<string, unknown>, impact: number) {
  const cards = (payload.cards ?? {}) as Partial<Record<Side, { card_code?: string; card_instance_id?: string }>>;
  const result = (payload.result ?? {}) as Partial<Record<Side, string>>;
  for (const side of ["p1", "p2"] as const) {
    const code = String(cards[side]?.card_code ?? "").toUpperCase();
    if (!code) continue;
    const landed = LANDED.has(String(result[side] ?? ""));
    const target = cards[other(side)]?.card_instance_id;
    const targetField = fieldOf(ctx, other(side));
    const run = (fn: () => void) => later(ctx.dur(impact), fn);
    if (code === JEZEBEL_BROOD && landed) {
      run(() => playBurst("jezebel_web", target, targetField, ctx.speed, { scale: 1.9, ms: 1500 }));
    } else if (code === RIN_ULTIMATE && landed) {
      run(() => playBurst("rin_flame_burst", target, targetField, ctx.speed, { scale: 3.2, ms: 1300, spin: true }));
    } else if (code === MUYOUNG_ULTIMATE && landed) {
      run(() => playScreenStroke("muyoung_slash", ctx.speed, { ms: 1200, angle: 0, height: 0.42 }));
    } else if (code === BUKUKI_ULTIMATE) {
      // 수비 얼티밋: 막아 내는 순간 눈보라가 화면을 쓸고 지나간다
      run(() => playScreenStroke("bukuki_snow", ctx.speed, { ms: 1800, sweep: true, angle: 0, height: 1 }));
    }
  }
}

/** 콤보로 쓴 카드: 블래스트(H콤보)를 콤보로 이으면 포격 */
export function niaComboCannon(ctx: FxContext, side: Side, cardId: unknown): { own?: string; other?: string } | null {
  const found = findCard(ctx.envelope, cardId);
  if (!found || !NIA_CANNONS.has(codeOf(found.card))) return null;
  return { own: String(cardId), other: battleCardOf(ctx.envelope, other(side)) };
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
  if (code === JEZEBEL_LULLABY && streak.count > 0) {
    // 첫 타격은 기술 자체의 데미지, 그 뒤가 거미 한 마리당 200
    return playBurst("hit_spark", target, field, ctx.speed, { scale: 1, hue: 350, ms: 480 }) ? 380 : 0;
  }
  return 0;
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
  if (card.hidden || toZone !== "lumen") return;
  const name = String((card as VisibleCard).name ?? "");
  const code = codeOf(card);
  if (code === MINYEONG_MARK && from !== to) {
    later(ctx.dur(landing), () => playStamp("minyeong_mark", sideZoneRect(to, "lumen", fieldOf(ctx, to)), ctx.speed, "is-stamp"));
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
  return playBurst("cmyk_notes", host, fieldOf(ctx, side), ctx.speed, { scale: 2, hue, ms: 1100, shake: false }) ? 500 : 0;
}

/** 요한 홀짝 선언: 화면 가운데 예언의 마법진이 돌며 나타나고, 맞히면 금빛으로 터지고 틀리면 붉게 금이 간다 */
export function charGuess(ctx: FxContext, correct: boolean) {
  const w = window.innerWidth;
  const h = window.innerHeight;
  const size = Math.min(w, h) * 0.62;
  const rect = new DOMRect(w / 2 - size / 2, h / 2 - (size * 0.75) / 2, size, size * 0.75);
  playBurst("yohan_oracle_circle", rect, "me", ctx.speed, { scale: 1.5, ms: 2000, spin: true, shake: false });
  later(ctx.dur(1100), () => {
    if (correct) playBurst("yohan_oracle_circle", rect, "me", ctx.speed, { scale: 1.9, hue: 45, ms: 900, shake: false });
    else playBurst("viola_dart_crack", rect, "me", ctx.speed, { scale: 1.2, hue: 0, ms: 1100, shake: false });
  });
}
