import { create } from "zustand";
import type { BoardCard, CardMeta, PlayEnvelope, VisibleCard } from "./protocol";
import { LANGUAGE } from "./i18n";
import { plainMarkup } from "./markup";
import { loadImageSource, registerCardImage, SAVE_DATA } from "./net/appImages";

const LOCALIZED_FIELDS = ["name", "text", "text_label", "detail_text", "detail_text_label", "type_label", "pos_label"];

/**
 * card_id → 카드 메타데이터(이미지, 효과문). 상태 응답에는 이미지가 없으므로
 * 여기서 보충한다. 픽스처 모드는 cards.json, 실제 연결은 card-metadata 엔드포인트.
 */
interface CatalogStore {
  cards: Record<string, CardMeta>;
  merge: (cards: Record<string, CardMeta>) => void;
}

export const useCatalog = create<CatalogStore>((set) => ({
  cards: {},
  merge: (cards) => {
    set((state) => ({ cards: { ...state.cards, ...cards } }));
    preloadCardImages(Object.values(cards));
  },
}));

// ---------------------------------------------------------------------------
// 이미지 미리 받기: 효과 발동·겟 강조처럼 카드가 갑자기 크게 뜰 때 이미지가 아직 없어
// 흰 화면이나 테두리만 보이지 않도록, 카드 정보를 받는 즉시 받아 둔다. 원본(img_lg)은 한 장에 700KB쯤이라
// 휴대폰·태블릿에서는 미리 받지 않고, 확대해서 볼 때 받는다(그동안은 중간 크기를 보인다).

const loadedImages = new Set<string>();
const loadingImages = new Map<string, Promise<boolean>>();

/** 받아 두기(이미 받았거나 받는 중이면 그 약속을 돌려준다). 실패해도 거부하지 않고 false. */
export function preloadImage(url: string): Promise<boolean> {
  if (loadedImages.has(url)) return Promise.resolve(true);
  const loading = loadingImages.get(url);
  if (loading) return loading;
  const promise = new Promise<boolean>((resolve) => {
    const image = new Image();
    image.decoding = "async";
    image.onload = () => {
      loadedImages.add(url);
      loadingImages.delete(url);
      resolve(true);
    };
    image.onerror = () => {
      loadingImages.delete(url);
      resolve(false);
    };
    void loadImageSource(url).then((source) => {
      image.src = source;
    });
  });
  loadingImages.set(url, promise);
  return promise;
}

export function isImageLoaded(url: string | null | undefined): boolean {
  return !!url && loadedImages.has(url);
}

/** 작은 이미지부터 받는다(보드에 먼저 쓰이고, 큰 이미지를 받는 동안 대신 보여 줄 수 있다). */
function preloadCardImages(cards: CardMeta[]): void {
  for (const card of cards) {
    registerCardImage(card.img_sm, card.card_id, "sm");
    registerCardImage(card.img, card.card_id, "md");
    registerCardImage(card.img_lg, card.card_id, "lg");
  }
  const keys = SAVE_DATA ? (["img_sm", "img"] as const) : (["img_sm", "img", "img_lg"] as const);
  for (const key of keys) {
    for (const card of cards) {
      const url = (card as Record<string, unknown>)[key];
      if (typeof url === "string" && url) void preloadImage(url);
    }
  }
}

/** 상태의 카드 값(게임 중 바뀐 수치)이 우선이고, 비어 있는 것만 카탈로그로 채운다. */
export interface CardView extends Partial<CardMeta> {
  name?: string;
}

export function useCardView(card: BoardCard): CardView | null {
  const cardId = card.hidden ? undefined : (card as VisibleCard).card_id;
  const meta = useCatalog((state) => (cardId != null ? state.cards[String(cardId)] : undefined));
  if (card.hidden) return null;
  const view: CardView = { ...(meta ?? {}) };
  for (const [key, value] of Object.entries(card)) {
    if (value !== null && value !== undefined && value !== "") (view as Record<string, unknown>)[key] = value;
  }
  // 상태의 이름·효과문은 한국어 원문이다. 게임 중 바뀌지 않으므로 다른 언어에서는
  // 그 언어로 받은 카탈로그(card-metadata) 값을 쓴다.
  if (meta && LANGUAGE !== "ko") {
    for (const key of LOCALIZED_FIELDS) {
      const value = (meta as Record<string, unknown>)[key];
      if (value !== null && value !== undefined && value !== "") (view as Record<string, unknown>)[key] = value;
    }
  }
  return view;
}

export type ImageSize = "sm" | "md" | "lg";

export function cardImage(view: CardView | null, size: ImageSize): string | null {
  if (!view) return null;
  if (size === "sm") return view.img_sm || view.img || null;
  if (size === "lg") return view.img_lg || view.img || null;
  return view.img || view.img_sm || null;
}

/** 원하는 크기가 아직 없으면 이미 받아 둔 다른 크기(없으면 null)를 대신 쓴다. */
export function loadedFallbackImage(view: CardView | null): string | null {
  if (!view) return null;
  return [view.img, view.img_lg, view.img_sm].find((url): url is string => isImageLoaded(url)) ?? null;
}

/** 서버가 렌더한 *_label을 우선 쓰고, 남은 마크업은 markup.ts에서 이름만 남긴다. */
function renderText(label: unknown, raw: unknown): string {
  const text = String(label || raw || "");
  return plainMarkup(text).replace(/\r\n/g, "\n");
}

export function cardText(view: CardView | null): string {
  return view ? renderText(view.text_label, view.text) : "";
}

export function cardDetailText(view: CardView | null): string {
  return view ? renderText(view.detail_text_label, view.detail_text) : "";
}

// ---------------------------------------------------------------------------
// 실제 연결: 상태에 보이는 card_id 중 아직 없는 것만 card-metadata로 받는다.

const requested = new Set<string>();
/** card-metadata 주소(대전은 세션, 리플레이는 기록) */
let source: string | null = null;

function visibleCardIds(envelope: PlayEnvelope): string[] {
  const ids = new Set<string>();
  for (const player of Object.values(envelope.state.players)) {
    for (const cards of Object.values(player.zones)) {
      for (const card of cards) {
        if (!card.hidden && (card as VisibleCard).card_id != null) ids.add(String((card as VisibleCard).card_id));
      }
    }
  }
  return [...ids];
}

export function syncCatalog(viewToken: string, envelope: PlayEnvelope): void {
  source = `/battlelog/simulator/${encodeURIComponent(viewToken)}/card-metadata/`;
  requestCards(visibleCardIds(envelope));
}

/** 리플레이: 세션이 지워진 뒤에도 기록 토큰으로 카드 정보를 받는다. */
export function syncReplayCatalog(recordToken: string, envelopes: PlayEnvelope[]): void {
  source = `/battlelog/play/api/replays/${encodeURIComponent(recordToken)}/card-metadata/`;
  requestCards(envelopes.flatMap(visibleCardIds));
}

/** 이벤트로 처음 드러난 카드처럼 상태 밖에서 알게 된 card_id도 받아 둔다. */
export function requestCards(ids: (string | number | null | undefined)[]): void {
  const endpoint = source;
  if (!endpoint) return;
  const known = useCatalog.getState().cards;
  const missing = [...new Set(ids.filter((id) => id != null).map(String))].filter(
    (id) => !known[id] && !requested.has(id),
  );
  for (let start = 0; start < missing.length; start += 200) {
    const batch = missing.slice(start, start + 200);
    batch.forEach((id) => requested.add(id));
    fetch(`${endpoint}?ids=${batch.join(",")}`)
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then((data: { cards?: Record<string, CardMeta> }) => useCatalog.getState().merge(data.cards ?? {}))
      .catch(() => batch.forEach((id) => requested.delete(id)));
  }
}
