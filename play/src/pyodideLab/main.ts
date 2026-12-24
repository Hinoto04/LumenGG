/**
 * AI 계산 측정 화면. 실제 대전에서 뽑은 AI의 판단 문제(jobs.json)를 게임과 같은 워커(src/ai/worker.ts)로 다시 풀어
 * 서버(CPython)와 같은 답인지, 얼마나 걸리는지, 메모리를 얼마나 쓰는지 잰다.
 *   ?auto        불러온 뒤 바로 전부 푼다
 *   ?host        워커를 직접 부르지 않고 게임이 쓰는 host.ts를 거친다(코어가 넉넉하면 워커 여럿이 나눠 계산한다).
 *                나눠 계산하면 붙여 보는 카드가 조금 달라 서버와 다른 답이 몇 개 나올 수 있다.
 * 결과는 표와 window.__aiLab에 남는다. 준비 방법은 docs/CLIENT_AI.md.
 */
import { runAiJob, syncAi } from "../ai/host";
import type { ClientMessage } from "../protocol";
import type { AiReply, AiRequest } from "../ai/worker";

interface Sample {
  data: string;
  type: string;
  game: number;
  /** 서버(CPython)가 고른 답과 걸린 시간 */
  answer: [string, unknown] | null;
  cpy_ms: number;
}
interface Row extends Sample {
  ms: number;
  same: boolean;
  /** 시간 안에 붙여 본 상대 카드 수(수읽기를 한 판단만) */
  cols?: number;
}

const FILES = "/__client-ai/";
const RUNTIME = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/";
const lab: { ready?: { ms: number; heap: number }; rows: Row[]; heap?: number; done?: boolean; error?: string; summary?: unknown } = { rows: [] };
(window as unknown as { __aiLab: typeof lab }).__aiLab = lab;

const $ = <T extends HTMLElement>(selector: string) => document.querySelector(selector) as T;
const status = (text: string) => ($("#status").textContent = text);
const viaHost = new URLSearchParams(location.search).has("host");
const worker = viaHost ? null : new Worker(new URL("../ai/worker.ts", import.meta.url), { type: "module" });
const waiting = new Map<string, (reply: AiReply) => void>();

function arrive(key: string, reply: AiReply): void {
  waiting.get(key)?.(reply);
  waiting.delete(key);
}
if (worker) worker.onmessage = (event: MessageEvent<AiReply>) => {
  const reply = event.data;
  arrive(reply.type === "ready" || !("id" in reply) || !reply.id ? "init" : reply.id, reply);
};
const shares: number[] = [];

/** host.ts가 서버로 보내려는 말을 받아 워커의 답처럼 바꾼다. */
function overheard(message: ClientMessage): boolean {
  if (message.type === "ai_host") arrive("init", { type: "ready", ms: Math.round(performance.now() - begun), heap: 0 });
  if (message.type === "ai_answer") {
    shares.push(message.workers ?? 1);
    arrive(message.id, { type: "result", id: message.id, decision: JSON.stringify(message.decision), ms: message.ms ?? 0, heap: 0 });
  }
  return true;
}
let begun = 0;
const ask = (key: string, message: AiRequest) =>
  new Promise<AiReply>((resolve) => {
    waiting.set(key, resolve);
    if (worker) worker.postMessage(message);
    else if (message.type === "init") {
      begun = performance.now();
      syncAi({ version: "lab", ...message.files }, overheard);
    } else if (message.type === "job") runAiJob(message.id, message.data);
  });

const quantile = (values: number[], q: number) => [...values].sort((a, b) => a - b)[Math.min(values.length - 1, Math.floor(values.length * q))] ?? 0;
const line = (table: string, cells: (string | number)[]) => {
  const row = document.createElement("tr");
  for (const cell of cells) row.append(Object.assign(document.createElement("td"), { textContent: String(cell) }));
  $(`${table} tbody`).append(row);
};

function summarize() {
  const groups: Record<string, Row[]> = {};
  for (const row of lab.rows) (groups[row.type] ??= []).push(row);
  $("#games tbody").replaceChildren();
  const summary = Object.entries({ 전체: lab.rows, ...groups }).map(([name, rows]) => {
    const own = rows.map((row) => row.ms);
    const server = rows.map((row) => row.cpy_ms);
    const mean = (values: number[]) => Math.round(values.reduce((sum, value) => sum + value, 0) / Math.max(1, values.length));
    const cols = rows.flatMap((row) => row.cols ?? []);
    const seen = cols.length ? (cols.reduce((sum, value) => sum + value, 0) / cols.length).toFixed(1) : "";
    return { name, count: rows.length, same: rows.filter((row) => row.same).length, mean: mean(own), p90: quantile(own, 0.9), max: Math.max(0, ...own), server: mean(server), cols: seen };
  });
  for (const row of summary) line("#games", [row.name, row.count, `${row.same}/${row.count}`, `${row.mean}ms`, `${row.p90}ms`, `${row.max}ms`, `${row.server}ms`, row.cols]);
  lab.summary = summary;
}

async function run() {
  ($("#init") as HTMLButtonElement).disabled = true;
  status("불러오는 중…");
  const samples = (await (await fetch(`${FILES}jobs.json`)).json()) as Sample[];
  const setup = await (await fetch(`${FILES}setup.json`)).text();
  const ready = await ask("init", {
    type: "init",
    files: { runtime: RUNTIME, engine: `${FILES}engine.zip`, ruleset: `${FILES}ruleset.bin`, model: `${FILES}model.zip`, setup },
  });
  if (ready.type !== "ready") throw new Error(ready.type === "error" ? ready.error : "불러오지 못했습니다.");
  lab.ready = ready;
  line("#load", ["불러오기", `${(ready.ms / 1000).toFixed(1)}초`]);
  line("#load", ["메모리(파이썬)", `${Math.round(ready.heap / 1048576)}MB`]);
  line("#load", ["기기", `${navigator.hardwareConcurrency}코어 · ${(navigator as { deviceMemory?: number }).deviceMemory ?? "?"}GB · ${navigator.userAgent}`]);
  if (viaHost) await new Promise((resolve) => setTimeout(resolve, 20_000));      // 덧붙인 워커까지 준비할 시간
  for (const [index, sample] of samples.entries()) {
    const reply = await ask(String(index), { type: "job", id: String(index), data: sample.data });
    if (reply.type !== "result") throw new Error(reply.type === "error" ? reply.error : "답이 없습니다.");
    const decision = JSON.parse(reply.decision) as { action_id: string; selections: unknown; cols?: number } | null;
    const same = decision ? decision.action_id === sample.answer?.[0] && JSON.stringify(decision.selections) === JSON.stringify(sample.answer?.[1]) : sample.answer === null;
    lab.heap = reply.heap;
    lab.rows.push({ ...sample, data: "", ms: reply.ms, same, cols: decision?.cols });
    status(`${index + 1}/${samples.length}`);
    if (index % 10 === 0) summarize();
  }
  summarize();
  line("#load", viaHost ? ["나눠 계산한 워커", `${Math.max(...shares)}개까지, 평균 ${(shares.reduce((sum, value) => sum + value, 0) / shares.length).toFixed(1)}개`] : ["메모리(끝난 뒤)", `${Math.round((lab.heap ?? 0) / 1048576)}MB`]);
  lab.done = true;
  status("끝");
}

const start = () => void run().catch((error: Error) => status(`오류: ${(lab.error = error.message)}`));
$("#init").addEventListener("click", start);
if (new URLSearchParams(location.search).has("auto")) start();
