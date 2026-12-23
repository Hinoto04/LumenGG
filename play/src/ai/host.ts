/**
 * "어려움" AI의 레디 판단을 이 브라우저가 계산한다(docs/CLIENT_AI.md).
 *
 * 서버가 envelope.ai_client로 받을 파일을 알려 주면 워커를 띄우고, 준비되면 ai_host로 알린다. 그 뒤 ai_job이 오면
 * 계산해 ai_answer로 돌려준다. 준비하지 못했거나 늦으면 서버가 계산하므로 실패해도 화면에는 알리지 않는다.
 */
import type { AiOffer, ClientMessage } from "../protocol";
import type { AiReply, AiRequest } from "./worker";

type Send = (message: ClientMessage) => boolean;

/** 이 크롬 버전부터 확인했다. 앱(WebView)과 엣지·웨일·삼성 인터넷도 같은 엔진이다. */
const MIN_CHROME = 120;
const MIN_MEMORY_GB = 4;

let worker: Worker | null = null;
let version = "";
let ready = false;
let send: Send = () => false;

/**
 * 맡아도 되는 기기인지. 사파리(아이폰·아이패드·맥)와 파이어폭스는 아직 확인하지 못해 서버에 맡긴다.
 * 처음 한 번 약 12MB를 받으므로 데이터 절약 모드나 느린 통신에서도 하지 않는다.
 */
function capable(): boolean {
  if (typeof Worker === "undefined" || typeof WebAssembly === "undefined") return false;
  const chrome = Number(/Chrome\/(\d+)/.exec(navigator.userAgent)?.[1] ?? 0);
  if (chrome < MIN_CHROME) return false;
  const device = navigator as { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
  if ((device.deviceMemory ?? MIN_MEMORY_GB) < MIN_MEMORY_GB) return false;
  return !device.connection?.saveData && !/2g|3g/.test(device.connection?.effectiveType ?? "");
}

function receive(reply: AiReply): void {
  if (reply.type === "ready") {
    ready = true;
    announceAi();
  } else if (reply.type === "result") {
    send({ type: "ai_answer", id: reply.id, decision: JSON.parse(reply.decision), ms: reply.ms });
  } else {
    console.warn("[play] AI 계산 실패", reply.error);
    // 빈 답을 보내면 서버가 기다리지 않고 바로 계산한다.
    if (reply.id) send({ type: "ai_answer", id: reply.id, decision: null });
    else shutdown();
  }
}

function shutdown(): void {
  worker?.terminate();
  worker = null;
  ready = false;
}

/** 상태를 받을 때마다 부른다. 맡을 대전이면 파일을 미리 받아 둔다(덱을 준비하는 동안 시작한다). */
export function syncAi(offer: AiOffer | null | undefined, sender: Send): void {
  send = sender;
  if (!offer || offer.version === version) return;
  shutdown();
  version = offer.version;      // 맡지 못하는 기기도 같은 파일로 다시 시도하지 않는다.
  if (!capable()) return;
  worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
  worker.onmessage = (event: MessageEvent<AiReply>) => receive(event.data);
  worker.onerror = (event) => {
    console.warn("[play] AI 워커 오류", event.message);
    shutdown();
  };
  const { runtime, engine, model, ruleset, setup } = offer;
  worker.postMessage({ type: "init", files: { runtime, engine, model, ruleset, setup } } satisfies AiRequest);
}

/** 계산할 수 있다고 서버에 알린다. 다시 접속하거나 탭으로 돌아왔을 때도 부른다. */
export function announceAi(): void {
  if (ready) send({ type: "ai_host", version });
}

export function runAiJob(id: string, data: string): void {
  if (worker && ready) worker.postMessage({ type: "job", id, data } satisfies AiRequest);
  else send({ type: "ai_answer", id, decision: null });
}

/** 대전 화면을 떠난다. */
export function stopAi(): void {
  shutdown();
  version = "";
  send = () => false;
}
