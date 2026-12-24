/**
 * "보통"·"어려움" AI의 판단(레디·겟·버리기)을 이 브라우저가 계산한다(docs/CLIENT_AI.md).
 *
 * 서버가 envelope.ai_client로 받을 파일을 알려 주면 워커를 띄우고, 준비되면 ai_host로 알린다. 그 뒤 ai_job이 오면
 * 계산해 ai_answer로 돌려준다. 준비하지 못했거나 늦으면 서버가 계산하므로 실패해도 화면에는 알리지 않는다.
 *
 * 수읽기는 시간 제한 안에서 상대 카드를 되도록 많이 붙여 봐야 정확하다. 코어가 넉넉하면 워커 여럿이 내 카드를 나눠 맡아
 * 표를 만들고(part), 첫 워커가 합쳐서 고른다(job + tables). 하나라도 실패하면 첫 워커가 혼자 처음부터 계산한다.
 */
import type { AiOffer, ClientMessage } from "../protocol";
import type { AiFiles, AiReply, AiRequest } from "./worker";

type Send = (message: ClientMessage) => boolean;

/** 이 크롬 버전부터 확인했다. 앱(WebView)과 엣지·웨일·삼성 인터넷도 같은 엔진이다. */
const MIN_CHROME = 120;
const MIN_MEMORY_GB = 4;
/** 서버가 느리다고 알린 때를 적어 두는 곳. 이 동안은 처음부터 느린 기기라고 알린다(서버가 비어 있으면 서버가 계산한다). */
const SLOW_KEY = "lumen-play-ai-slow";
const SLOW_FOR_MS = 7 * 24 * 60 * 60 * 1000;

/** 나눠 계산하는 중인 판단 */
interface Shared {
  data: string;
  started: number;
  workers: number;
  tables: string[];
}

let workers: Worker[] = [];
/** 준비를 마친 워커 수. 앞에서부터 하나씩 띄운다. */
let ready = 0;
let version = "";
let send: Send = () => false;
const shared = new Map<string, Shared>();

const memory = () => (navigator as { deviceMemory?: number }).deviceMemory ?? MIN_MEMORY_GB;

/**
 * 맡아도 되는 기기인지. 사파리(아이폰·아이패드·맥)와 파이어폭스는 아직 확인하지 못해 서버에 맡긴다.
 * 처음 한 번 약 12MB를 받으므로 데이터 절약 모드나 느린 통신에서도 하지 않는다.
 */
function capable(): boolean {
  if (typeof Worker === "undefined" || typeof WebAssembly === "undefined") return false;
  const chrome = Number(/Chrome\/(\d+)/.exec(navigator.userAgent)?.[1] ?? 0);
  if (chrome < MIN_CHROME || memory() < MIN_MEMORY_GB) return false;
  const { connection } = navigator as { connection?: { saveData?: boolean; effectiveType?: string } };
  return !connection?.saveData && !/2g|3g/.test(connection?.effectiveType ?? "");
}

/** 띄울 워커 수. 하나가 메모리를 약 110MB 쓰고, 화면이 쓸 코어는 남긴다. 휴대폰은 큰 코어가 적어 둘까지만 띄운다. */
export function workerCount(cores: number, memoryGb: number, mobile: boolean): number {
  if (memoryGb < 8 || cores < 4) return 1;
  return mobile || cores < 8 ? 2 : 3;
}

function receive(reply: AiReply): void {
  if (reply.type === "ready") {
    ready += 1;
    if (ready === 1) announceAi();
    return;
  }
  if (reply.type === "part") return collect(reply.id, reply.answer);
  if (reply.type === "result") return answer(reply.id, reply.decision, reply.ms);
  console.warn("[play] AI 계산 실패", reply.error);
  if (!reply.id) return;
  const job = shared.get(reply.id);
  if (job && job.tables.length < job.workers) return alone(reply.id, job);
  // 빈 답을 보내면 서버가 기다리지 않고 바로 계산한다.
  shared.delete(reply.id);
  send({ type: "ai_answer", id: reply.id, decision: null });
}

/** 한 몫이 실패했다: 나머지 몫을 버리고 첫 워커가 혼자 계산한다. */
function alone(id: string, job: Shared): void {
  shared.delete(id);
  post(0, { type: "job", id, data: job.data });
}

/** 나눠 만든 표가 하나 왔다. 다 모이면 첫 워커가 합쳐서 고른다. */
function collect(id: string, text: string): void {
  const job = shared.get(id);
  if (!job) return;
  const part = JSON.parse(text) as { table?: unknown; decision?: unknown };
  if (part.table === undefined) {
    // 수읽기가 필요 없는 판단이라 어느 워커나 같은 답을 이미 냈다.
    answer(id, JSON.stringify(part.decision ?? null), Math.round(performance.now() - job.started));
    return;
  }
  job.tables.push(JSON.stringify(part.table));
  if (job.tables.length === job.workers) post(0, { type: "job", id, data: job.data, tables: `[${job.tables.join(",")}]` });
}

function answer(id: string, decision: string, ms: number): void {
  const job = shared.get(id);
  shared.delete(id);
  send({
    type: "ai_answer",
    id,
    decision: JSON.parse(decision),
    ms: job ? Math.round(performance.now() - job.started) : ms,
    ...(job ? { workers: job.workers } : {}),
  });
}

function post(index: number, request: AiRequest): void {
  workers[index]?.postMessage(request);
}

/** index번째부터의 워커를 치운다. 첫 워커가 남아 있으면 계속 계산할 수 있다. */
function drop(index: number): void {
  for (const worker of workers.splice(index)) worker.terminate();
  ready = Math.min(ready, index);
  for (const [id, job] of [...shared]) if (index > 0 && job.workers > index && job.tables.length < job.workers) alone(id, job);
}

function shutdown(): void {
  shared.clear();
  drop(0);
}

/** 워커를 하나 띄운다. 준비되면 다음 것을 띄운다: 첫 준비를 늦추지 않고, 파일은 브라우저 캐시에서 읽는다. */
function start(files: AiFiles, count: number): void {
  const worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
  const index = workers.push(worker) - 1;
  worker.onmessage = (event: MessageEvent<AiReply>) => {
    if (workers[index] !== worker) return;
    const reply = event.data;
    receive(reply);
    if (reply.type === "error" && !reply.id) drop(index);      // 준비하지 못했다. 덧붙인 워커면 있는 것만으로 계산한다.
    else if (reply.type === "ready" && workers.length < count) start(files, count);
  };
  worker.onerror = (event) => {
    console.warn("[play] AI 워커 오류", event.message);
    if (workers[index] === worker) drop(index);
  };
  worker.postMessage({ type: "init", files } satisfies AiRequest);
}

/** 상태를 받을 때마다 부른다. 맡을 대전이면 파일을 미리 받아 둔다(덱을 준비하는 동안 시작한다). */
export function syncAi(offer: AiOffer | null | undefined, sender: Send): void {
  send = sender;
  if (!offer || offer.version === version) return;
  shutdown();
  version = offer.version;      // 맡지 못하는 기기도 같은 파일로 다시 시도하지 않는다.
  if (!capable()) return;
  const { runtime, engine, model, ruleset, setup } = offer;
  start({ runtime, engine, model, ruleset, setup }, workerCount(navigator.hardwareConcurrency || 2, memory(), /Android|Mobile/.test(navigator.userAgent)));
}

/** 서버가 이 기기를 느리다고 알렸다. 저장소를 못 쓰면 대전마다 다시 잰다. */
export function rememberSlow(): void {
  try {
    localStorage.setItem(SLOW_KEY, String(Date.now()));
  } catch {
    // 적어 두지 못해도 이번 대전은 서버가 알고 있다.
  }
}

function wasSlow(): boolean {
  try {
    return Date.now() - Number(localStorage.getItem(SLOW_KEY) ?? 0) < SLOW_FOR_MS;
  } catch {
    return false;
  }
}

/** 계산할 수 있다고 서버에 알린다. 다시 접속하거나 탭으로 돌아왔을 때도 부른다. */
export function announceAi(): void {
  if (ready) send({ type: "ai_host", version, ...(wasSlow() ? { slow: true } : {}) });
}

export function runAiJob(id: string, data: string): void {
  if (!ready) {
    send({ type: "ai_answer", id, decision: null });
    return;
  }
  if (ready === 1) {
    post(0, { type: "job", id, data });
    return;
  }
  const parts = ready;
  shared.set(id, { data, started: performance.now(), workers: parts, tables: [] });
  for (let part = 0; part < parts; part += 1) post(part, { type: "part", id, data, part, parts });
}

/** 대전 화면을 떠난다. */
export function stopAi(): void {
  shutdown();
  version = "";
  send = () => false;
}
