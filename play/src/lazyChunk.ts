import { lazy, type ComponentType } from "react";

/**
 * 따로 떼어 둔 번들 조각(chunks/*.js)을 불러온다.
 * 조각 이름에는 내용 해시가 붙어 배포하면 바뀐다. 배포 전에 연 화면이 예전 조각을 찾다가 실패하면
 * 페이지를 한 번만 새로 고쳐 새 번들을 받는다(잠깐 사이 두 번 실패하면 오류를 그대로 둔다).
 */
const RELOAD_KEY = "lumen-play-chunk-reload";

/** 저장소를 막아 둔 WebView에서도 멈추지 않게 */
function stored(value?: string | null): number {
  try {
    if (value === null) sessionStorage.removeItem(RELOAD_KEY);
    else if (value !== undefined) sessionStorage.setItem(RELOAD_KEY, value);
    return Number(sessionStorage.getItem(RELOAD_KEY) ?? 0);
  } catch {
    // 기록을 못 남기면 새로 고침을 되풀이할 수 있으므로 방금 고친 것으로 친다
    return Date.now();
  }
}

export function loadChunk<T>(load: () => Promise<T>): Promise<T> {
  return load().then(
    (module) => {
      stored(null);
      return module;
    },
    (error: unknown) => {
      if (Date.now() - stored() > 30_000) {
        stored(String(Date.now()));
        window.location.reload();
        return new Promise<T>(() => {});
      }
      throw error;
    },
  );
}

/** React.lazy + loadChunk. pick으로 모듈에서 컴포넌트를 고른다 */
export function lazyChunk<M, P>(load: () => Promise<M>, pick: (module: M) => ComponentType<P>) {
  return lazy(() => loadChunk(load).then((module) => ({ default: pick(module) })));
}
