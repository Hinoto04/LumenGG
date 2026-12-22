/**
 * 계산기 아래쪽 도구: 스톱워치와 첫 우선권 뽑기(웹 calculator-match-tools.js와 같은 규칙).
 * 서버 상태가 아니라 이 기기에만 저장한다. key가 다른 계산기의 기록은 이어 쓰지 않는다.
 */
export type MatchTools = {
  key: string;
  /** 멈출 때까지 쌓인 시간(ms). */
  elapsed: number;
  /** 흐르는 중이면 시작 시각. */
  startedAt: number | null;
  first: "p1" | "p2" | null;
};

export const newMatchTools = (key: string): MatchTools => ({ key, elapsed: 0, startedAt: null, first: null });

export function elapsedMs(tools: MatchTools, now: number) {
  return tools.elapsed + (tools.startedAt === null ? 0 : Math.max(0, now - tools.startedAt));
}

export function toggleWatch(tools: MatchTools, now: number): MatchTools {
  return tools.startedAt === null
    ? { ...tools, startedAt: now }
    : { ...tools, elapsed: elapsedMs(tools, now), startedAt: null };
}

export const resetWatch = (tools: MatchTools): MatchTools => ({ ...tools, elapsed: 0, startedAt: null });

export function formatElapsed(ms: number) {
  const total = Math.floor(ms / 1000);
  const two = (value: number) => String(value).padStart(2, "0");
  const hours = Math.floor(total / 3600);
  return `${hours ? `${hours}:` : ""}${two(Math.floor(total / 60) % 60)}:${two(total % 60)}`;
}

export const rollFirst = (random: () => number = Math.random): "p1" | "p2" => (random() < 0.5 ? "p1" : "p2");
