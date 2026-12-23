/**
 * AI 계산 측정 화면. 실제 대전에서 뽑은 AI의 판단 문제(jobs.json)를 게임과 같은 워커(src/ai/worker.ts)로 다시 풀어
 * 서버(CPython)와 같은 답인지, 얼마나 걸리는지, 메모리를 얼마나 쓰는지 잰다.
 *   ?auto        불러온 뒤 바로 전부 푼다
 * 결과는 표와 window.__aiLab에 남는다. 준비 방법은 docs/CLIENT_AI.md.
 */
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
}

const FILES = "/__client-ai/";
const RUNTIME = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/";
const lab: { ready?: { ms: number; heap: number }; rows: Row[]; heap?: number; done?: boolean; error?: string; summary?: unknown } = { rows: [] };
(window as unknown as { __aiLab: typeof lab }).__aiLab = lab;

const $ = <T extends HTMLElement>(selector: string) => document.querySelector(selector) as T;
const status = (text: string) => ($("#status").textContent = text);
const worker = new Worker(new URL("../ai/worker.ts", import.meta.url), { type: "module" });
const waiting = new Map<string, (reply: AiReply) => void>();

worker.onmessage = (event: MessageEvent<AiReply>) => {
  const reply = event.data;
  const key = reply.type === "ready" || !("id" in reply) || !reply.id ? "init" : reply.id;
  waiting.get(key)?.(reply);
  waiting.delete(key);
};
const ask = (key: string, message: AiRequest) =>
  new Promise<AiReply>((resolve) => {
    waiting.set(key, resolve);
    worker.postMessage(message);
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
    return { name, count: rows.length, same: rows.filter((row) => row.same).length, mean: mean(own), p90: quantile(own, 0.9), max: Math.max(0, ...own), server: mean(server) };
  });
  for (const row of summary) line("#games", [row.name, row.count, `${row.same}/${row.count}`, `${row.mean}ms`, `${row.p90}ms`, `${row.max}ms`, `${row.server}ms`]);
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
  for (const [index, sample] of samples.entries()) {
    const reply = await ask(String(index), { type: "job", id: String(index), data: sample.data });
    if (reply.type !== "result") throw new Error(reply.type === "error" ? reply.error : "답이 없습니다.");
    const decision = JSON.parse(reply.decision) as { action_id: string; selections: unknown } | null;
    const same = decision ? decision.action_id === sample.answer?.[0] && JSON.stringify(decision.selections) === JSON.stringify(sample.answer?.[1]) : sample.answer === null;
    lab.heap = reply.heap;
    lab.rows.push({ ...sample, data: "", ms: reply.ms, same });
    status(`${index + 1}/${samples.length}`);
    if (index % 10 === 0) summarize();
  }
  summarize();
  line("#load", ["메모리(끝난 뒤)", `${Math.round((lab.heap ?? 0) / 1048576)}MB`]);
  lab.done = true;
  status("끝");
}

const start = () => void run().catch((error: Error) => status(`오류: ${(lab.error = error.message)}`));
$("#init").addEventListener("click", start);
if (new URLSearchParams(location.search).has("auto")) start();
