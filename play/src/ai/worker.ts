/**
 * AI 상대의 한 수를 계산하는 Web Worker. 서버의 엔진·AI 파이썬 코드를 Pyodide(WebAssembly 파이썬)로 그대로 실행한다.
 * 화면은 막지 않는다. 받은 작업(국면)마다 서버의 작업 프로세스와 같은 함수(battlelog.game.ai_job)를 부른다.
 * 설명: docs/CLIENT_AI.md
 */
export interface AiFiles {
  /** Pyodide 런타임 폴더 주소(끝에 / 포함) */
  runtime: string;
  /** 엔진·AI 소스 묶음(zip) */
  engine: string;
  /** 규칙 릴리스(zlib) */
  ruleset: string;
  /** 신경망 모델(zip) */
  model: string;
  /** 미리 읽어 둘 신경망 설정(JSON 글자) */
  setup: string;
}

export type AiRequest =
  | { type: "init"; files: AiFiles }
  /** 판단 하나. tables는 여러 워커가 나눠 만든 수읽기 표(JSON 글자)이고, 있으면 표를 다시 만들지 않는다. */
  | { type: "job"; id: string; data: string; tables?: string }
  /** 판단 하나에 필요한 수읽기 표를 워커 parts개가 나눠 만든다. part는 0부터. */
  | { type: "part"; id: string; data: string; part: number; parts: number };

export type AiReply =
  | { type: "ready"; ms: number; heap: number }
  /** decision은 서버가 읽을 JSON 글자다(낼 것이 없으면 "null"). */
  | { type: "result"; id: string; decision: string; ms: number; heap: number }
  /** answer는 {"table": 표} 또는 표가 필요 없던 판단의 {"decision": 결정}(JSON 글자) */
  | { type: "part"; id: string; part: number; answer: string; ms: number; heap: number }
  | { type: "error"; id?: string; error: string };

/** Pyodide에서 쓰는 부분만 적은 타입 */
interface Pyodide {
  FS: { writeFile: (path: string, data: Uint8Array) => void };
  unpackArchive: (data: ArrayBuffer, format: string, options: { extractDir: string }) => void;
  runPython: (code: string) => unknown;
  pyimport: (name: string) => AiJob;
  _module?: { HEAPU8?: Uint8Array };
}
interface AiJob {
  load_ruleset: (key: string, path: string) => number;
  warm_up: (options: string) => void;
  run_packed: (key: string, data: string, tables?: string) => string;
  run_part: (key: string, data: string, part: number, parts: number) => string;
}

const ROOT = "/lumen";
const RULESET = "release";
let python: Pyodide | null = null;
let job: AiJob | null = null;

const post = (message: AiReply) => (self as unknown as { postMessage: (value: AiReply) => void }).postMessage(message);

async function download(url: string): Promise<ArrayBuffer> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response.arrayBuffer();
}

async function init(files: AiFiles): Promise<void> {
  const started = performance.now();
  // 모두 한꺼번에 받는다.
  const runtime = import(/* @vite-ignore */ `${files.runtime}pyodide.mjs`).then(
    (module: { loadPyodide: (options: { indexURL: string; packages: string[] }) => Promise<Pyodide> }) =>
      module.loadPyodide({ indexURL: files.runtime, packages: ["numpy"] }),
  );
  const [loaded, engine, ruleset, model] = await Promise.all([
    runtime,
    download(files.engine),
    download(files.ruleset),
    download(files.model),
  ]);
  python = loaded;
  python.unpackArchive(engine, "zip", { extractDir: ROOT });
  python.unpackArchive(model, "zip", { extractDir: ROOT });
  python.FS.writeFile(`${ROOT}/ruleset.bin`, new Uint8Array(ruleset));
  python.runPython(`import sys; sys.path.insert(0, "${ROOT}")`);
  job = python.pyimport("battlelog.game.ai_job");
  job.load_ruleset(RULESET, `${ROOT}/ruleset.bin`);
  job.warm_up(files.setup);
  post({ type: "ready", ms: Math.round(performance.now() - started), heap: heapSize() });
}

function heapSize(): number {
  return python?._module?.HEAPU8?.length ?? 0;
}

self.onmessage = async (event: MessageEvent<AiRequest>) => {
  const request = event.data;
  try {
    if (request.type === "init") {
      await init(request.files);
      return;
    }
    if (!job) throw new Error("준비되지 않았습니다.");
    const started = performance.now();
    const spent = () => Math.round(performance.now() - started);
    if (request.type === "part") {
      const answer = job.run_part(RULESET, request.data, request.part, request.parts);
      post({ type: "part", id: request.id, part: request.part, answer, ms: spent(), heap: heapSize() });
      return;
    }
    const decision = request.tables ? job.run_packed(RULESET, request.data, request.tables) : job.run_packed(RULESET, request.data);
    post({ type: "result", id: request.id, decision, ms: spent(), heap: heapSize() });
  } catch (error) {
    post({ type: "error", id: request.type === "init" ? undefined : request.id, error: String((error as Error)?.stack || error).slice(0, 2000) });
  }
};
