/**
 * 백그라운드 탭에서도 제때 도는 주기 타이머. 브라우저는 보이지 않는 탭의 setInterval을 길게는 1분에 한 번으로
 * 늦추는데(서버는 20초 소식이 없으면 매칭 줄에서 뺀다), 워커의 타이머는 늦추지 않는다. 워커를 못 쓰면 setInterval.
 */
export function startTicker(callback: () => void, intervalMs: number): () => void {
  let stop = () => {};
  const fallback = () => {
    const timer = setInterval(callback, intervalMs);
    stop = () => clearInterval(timer);
  };
  try {
    const source = URL.createObjectURL(new Blob([`setInterval(() => postMessage(0), ${intervalMs});`], { type: "text/javascript" }));
    const worker = new Worker(source);
    stop = () => {
      worker.terminate();
      URL.revokeObjectURL(source);
    };
    worker.onmessage = callback;
    worker.onerror = () => {
      stop();
      fallback();
    };
  } catch {
    fallback();
  }
  return () => stop();
}
