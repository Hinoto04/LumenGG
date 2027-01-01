/**
 * 대전 화면(WebView)의 로그인 다리.
 *
 * WebView에는 로그인이 없다. 콤보 루트·리플레이 저장처럼 계정이 필요한 요청은 페이지가 앱에 맡기고
 * (play/src/net/account.ts), 앱이 아래 목록에 있는 것만 JWT로 보낸 뒤 결과만 돌려준다. 토큰은 페이지에 넘기지 않는다.
 */

export interface BridgeRequest {
  id: string;
  /** 앱 API 경로(/api/mobile/v1 아래) */
  path: string;
  init: { method: "GET" | "POST"; body?: string };
}

const API = "/battlelog/play/api";
const TOKEN = "[A-Za-z0-9_-]{1,128}";

/** 페이지가 부를 수 있는 요청: [방식, 웹 경로, 앱 API 경로] */
const ALLOWED: [("GET" | "POST")[], RegExp, (match: RegExpMatchArray) => string][] = [
  [["GET", "POST"], new RegExp(`^${API}/combo-routes/$`), () => "/simulator/combo-routes"],
  [["GET", "POST"], new RegExp(`^${API}/combo-routes/(\\d{1,12})/$`), (m) => `/simulator/combo-routes/${m[1]}`],
  [["GET"], new RegExp(`^${API}/replays/(${TOKEN})/account/$`), (m) => `/simulator/replays/${m[1]}/account`],
  [["POST"], new RegExp(`^${API}/replays/(${TOKEN})/(save|unsave)/$`), (m) => `/simulator/replays/${m[1]}/${m[2]}`],
];

/** 페이지가 보낸 메시지를 앱 API 요청으로 바꾼다. 우리 사이트가 보낸 허용된 요청이 아니면 null. */
export function bridgeRequest(raw: string, pageUrl: string, origin: string): BridgeRequest | null {
  if (!pageUrl.startsWith(origin + "/battlelog/play/")) return null;
  let message: Record<string, unknown>;
  try {
    message = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!message || message.type !== "account-request") return null;
  const { id, method, url, body } = message;
  if (typeof id !== "string" || !/^[\w-]{1,64}$/.test(id) || typeof url !== "string") return null;
  if (method !== "GET" && method !== "POST") return null;
  const cut = url.indexOf("?");
  const path = cut < 0 ? url : url.slice(0, cut);
  const query = cut < 0 ? "" : url.slice(cut);
  for (const [methods, pattern, target] of ALLOWED) {
    const match = methods.includes(method) ? path.match(pattern) : null;
    if (!match) continue;
    return {
      id,
      path: target(match) + (method === "GET" && query.length > 1 ? query : ""),
      init: method === "POST" ? { method, body: JSON.stringify(body ?? {}) } : { method },
    };
  }
  return null;
}

/** 페이지가 뜨기 전에 넣는 스크립트: 다리가 있음을 알린다. images는 저장된 그림을 건넬 수 있다는 뜻(play-images.ts). */
export function bridgeSetupScript(signedIn: boolean): string {
  return `window.LumenAppBridge=${JSON.stringify({ version: 1, signedIn, images: true })};true;`;
}

/** 요청 결과를 페이지에 돌려주는 스크립트 */
export function bridgeReplyScript(id: string, status: number, data: unknown): string {
  // JSON은 그대로 자바스크립트 식이다. U+2028·2029는 옛 엔진에서 줄바꿈으로 읽히므로 이스케이프한다.
  const detail = JSON.stringify({ id, status, data: data ?? null })
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
  return `window.dispatchEvent(new CustomEvent("lumen-app-reply",{detail:${detail}}));true;`;
}
