import { t } from "../i18n";
import { getJson, postJson, RequestError, uid } from "./http";

/**
 * 로그인이 필요한 요청(콤보 루트·리플레이 저장).
 *
 * 앱(LumenDB)은 이 페이지를 로그인 없는 WebView로 연다. 다리(window.LumenAppBridge)가 있으면 요청을 앱에 맡기고,
 * 앱이 정해진 요청만 자기 계정으로 보낸 뒤 결과를 돌려준다(mobile/src/play-bridge.ts). 앱의 토큰은 이 페이지에
 * 오지 않는다. 브라우저와 다리가 없는 예전 앱은 평소처럼 직접 요청한다.
 */
interface AppBridge {
  version: number;
  signedIn: boolean;
  /** 기기에 저장된 그림을 건넬 수 있는 앱(net/appImages.ts) */
  images?: boolean;
}

interface AppReply {
  id: string;
  status: number;
  data: unknown;
}

declare global {
  interface Window {
    LumenAppBridge?: AppBridge;
    ReactNativeWebView?: { postMessage: (message: string) => void };
  }
}

const REPLY_EVENT = "lumen-app-reply";
const REPLY_TIMEOUT_MS = 30000;

/** 앱 안이면 다리, 아니면 null */
export function appBridge(): AppBridge | null {
  return window.LumenAppBridge && window.ReactNativeWebView ? window.LumenAppBridge : null;
}

function throughApp<T>(method: "GET" | "POST", url: string, body?: unknown): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const id = uid();
    const finish = () => {
      clearTimeout(timer);
      window.removeEventListener(REPLY_EVENT, onReply);
    };
    const onReply = (event: Event) => {
      const reply = (event as CustomEvent<AppReply>).detail;
      if (reply?.id !== id) return;
      finish();
      const data = reply.data as { ok?: boolean; error?: string } | null;
      if (reply.status >= 200 && reply.status < 300 && data?.ok !== false) resolve(reply.data as T);
      else reject(new RequestError(data?.error || t("요청을 처리하지 못했습니다. (HTTP {status})", { status: reply.status }), reply.status));
    };
    const timer = setTimeout(() => {
      finish();
      reject(new RequestError(t("요청을 처리하지 못했습니다. (HTTP {status})", { status: 0 }), 0));
    }, REPLY_TIMEOUT_MS);
    window.addEventListener(REPLY_EVENT, onReply);
    window.ReactNativeWebView!.postMessage(JSON.stringify({ type: "account-request", id, method, url, body }));
  });
}

export function accountGet<T>(url: string): Promise<T> {
  return appBridge() ? throughApp<T>("GET", url) : getJson<T>(url);
}

export function accountPost<T>(url: string, body: unknown): Promise<T> {
  return appBridge() ? throughApp<T>("POST", url, body) : postJson<T>(url, body);
}
