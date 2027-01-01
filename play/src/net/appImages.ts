import { useEffect, useState } from "react";
import { appBridge } from "./account";
import { uid } from "./http";

/**
 * 앱(LumenDB) 기기에 저장된 그림 쓰기.
 *
 * 앱 WebView는 기기의 파일을 직접 읽을 수 없으므로, 그림 서버 주소의 그림을 앱에 부탁해 받은 내용으로
 * blob 주소를 만들어 쓴다(앱 쪽은 mobile/src/play-images.ts). 앱이 답하지 못하면 원래 주소로 직접 받는다.
 * 브라우저와 그림을 건네지 못하는 예전 앱에서는 모든 함수가 주소를 그대로 돌려준다.
 */

export type StoredSize = "sm" | "md" | "lg";

const IMAGE_ORIGIN = "https://images.hinoto.kr/";
const REPLY_EVENT = "lumen-app-image";
/** 앱이 저장된 파일이 없어 새로 받는 시간까지 기다린다. 넘으면 직접 받는다. */
const REPLY_TIMEOUT_MS = 12000;
const MAX_ACTIVE = 6;

/** 휴대폰·태블릿: 데이터를 아끼도록 원본 크기는 카드를 직접 확대할 때만 받는다. */
export const SAVE_DATA = !!appBridge() || (typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches);

/** 주소 → 어느 카드의 어떤 크기인지. 앱이 카탈로그에서 저장된 그림을 찾는 데 쓴다. */
const cards = new Map<string, { card: number; size: StoredSize }>();
/** 주소 → 실제로 쓸 주소(blob, 또는 앱이 못 구했으면 원래 주소) */
const sources = new Map<string, string>();
const loading = new Map<string, Promise<string>>();
const waiting: (() => void)[] = [];
let active = 0;

function fromApp(url: string): boolean {
  return !!appBridge()?.images && url.startsWith(IMAGE_ORIGIN);
}

export function registerCardImage(url: unknown, card: number, size: StoredSize): void {
  if (typeof url === "string" && url && !cards.has(url)) cards.set(url, { card, size });
}

/** 지금 쓸 수 있는 주소. 앱에서 아직 받지 못했으면 원래 주소. */
export function imageSource(url: string): string {
  return sources.get(url) ?? url;
}

const MIME: Record<string, string> = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif" };

function blobUrl(base64: string, url: string): string {
  const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
  const type = MIME[url.split(/[?#]/)[0].split(".").pop()?.toLowerCase() ?? ""] ?? "image/webp";
  return URL.createObjectURL(new Blob([bytes], { type }));
}

function ask(url: string): Promise<string | null> {
  return new Promise((resolve) => {
    const id = uid();
    const finish = (data: string | null) => {
      clearTimeout(timer);
      window.removeEventListener(REPLY_EVENT, onReply);
      resolve(data);
    };
    const onReply = (event: Event) => {
      const reply = (event as CustomEvent<{ id: string; data: string | null }>).detail;
      if (reply?.id === id) finish(reply.data);
    };
    const timer = setTimeout(() => finish(null), REPLY_TIMEOUT_MS);
    window.addEventListener(REPLY_EVENT, onReply);
    window.ReactNativeWebView!.postMessage(JSON.stringify({ type: "image-request", id, url, ...cards.get(url) }));
  });
}

/** 쓸 주소를 구한다. 앱이면 저장된 그림을 기다리고, 아니면 바로 원래 주소. 거부하지 않는다. */
export function loadImageSource(url: string): Promise<string> {
  const ready = sources.get(url);
  if (ready || !fromApp(url)) return Promise.resolve(ready ?? url);
  const current = loading.get(url);
  if (current) return current;
  const promise = (async () => {
    if (active >= MAX_ACTIVE) await new Promise<void>((next) => waiting.push(next));
    else active += 1;
    let source = url;
    try {
      const data = await ask(url);
      if (data) source = blobUrl(data, url);
    } catch {
      /* 읽을 수 없는 내용: 직접 받는다 */
    } finally {
      // 기다리던 요청이 있으면 자리를 그대로 넘긴다.
      const next = waiting.shift();
      if (next) next();
      else active -= 1;
    }
    sources.set(url, source);
    loading.delete(url);
    return source;
  })();
  loading.set(url, promise);
  return promise;
}

/** <img src>에 넣을 주소. 앱이 그림을 찾는 동안은 undefined라서 같은 그림을 두 번 받지 않는다. */
export function useImageSource(url: string | null | undefined): string | undefined {
  const [, refresh] = useState(0);
  const ready = !url ? undefined : sources.get(url) ?? (fromApp(url) ? undefined : url);
  useEffect(() => {
    if (!url || ready) return;
    let alive = true;
    void loadImageSource(url).then(() => alive && refresh((n) => n + 1));
    return () => {
      alive = false;
    };
  }, [url, ready]);
  return ready;
}
