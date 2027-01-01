import type { Catalog } from "./types";

/**
 * 대전 화면(WebView)에 기기에 저장된 그림을 건넨다.
 *
 * 페이지는 그림 주소(images.hinoto.kr)와 카드 번호·크기를 보내고(play/src/net/appImages.ts), 앱은 카탈로그에서
 * 같은 카드의 그림을 찾아 저장된 파일을 돌려준다. 없으면 한 번 받아 저장하므로 다음 판부터는 데이터를 쓰지 않는다.
 */

export type PlayImageSize = "sm" | "md" | "lg";

export interface PlayImageRequest {
  id: string;
  /** 페이지가 쓰려던 주소. 저장된 파일이 없으면 여기서 받는다. */
  url: string;
  card: number | null;
  size: PlayImageSize | null;
}

/** 앱이 대신 받아 줄 수 있는 곳. 페이지가 아무 주소나 받게 할 수 없도록 그림 서버로 한정한다. */
const IMAGE_ORIGIN = "https://images.hinoto.kr";
const FIELDS = { sm: "img_sm", md: "img_mid", lg: "img" } as const;

/** 페이지가 보낸 메시지가 우리 대전 화면의 그림 요청이면 읽고, 아니면 null. */
export function playImageRequest(raw: string, pageUrl: string, origin: string): PlayImageRequest | null {
  if (!pageUrl.startsWith(origin + "/battlelog/play/")) return null;
  let message: Record<string, unknown>;
  try {
    message = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!message || message.type !== "image-request") return null;
  const { id, url, card, size } = message;
  if (typeof id !== "string" || !/^[\w-]{1,64}$/.test(id) || typeof url !== "string" || url.length > 500) return null;
  try {
    if (new URL(url).origin !== IMAGE_ORIGIN) return null;
  } catch {
    return null;
  }
  return {
    id,
    url,
    card: typeof card === "number" && Number.isInteger(card) ? card : null,
    size: size === "sm" || size === "md" || size === "lg" ? size : null,
  };
}

/**
 * 저장소에서 찾을 이름. 카드는 카탈로그의 주소를 써서 앱의 카드 화면이 저장한 그림과 같은 파일을 쓴다.
 * 카탈로그에 없는 그림(캐릭터 등)은 주소에 카탈로그 판을 붙여, 새 판이 나오면 다시 받게 한다.
 */
export function playImageKey(
  catalog: Pick<Catalog, "cards" | "version"> | null,
  request: PlayImageRequest,
): { key: string; thumbnail: boolean } {
  const card = request.card && request.size ? catalog?.cards.find((item) => item.id === request.card) : undefined;
  const stored = card && request.size ? card[FIELDS[request.size]] : "";
  return stored
    ? { key: stored, thumbnail: request.size === "sm" }
    : { key: `${request.url}#${catalog?.version ?? ""}`, thumbnail: false };
}

/** 그림을 페이지에 돌려주는 스크립트. 못 구했으면 null을 보내 페이지가 직접 받게 한다. */
export function playImageReplyScript(id: string, base64: string | null): string {
  return `window.dispatchEvent(new CustomEvent("lumen-app-image",{detail:${JSON.stringify({ id, data: base64 })}}));true;`;
}
