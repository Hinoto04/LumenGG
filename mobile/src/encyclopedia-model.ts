/** 룰북·관련 규칙·관련 카드·캐릭터 정보의 순수 함수. 네이티브 모듈 없이 테스트한다. */
import type { Card } from "./types";

/** 규칙 링크 한 줄(서버 mobile_api/encyclopedia.py). href는 사이트 안의 룰북 주소다. */
export interface RuleLink {
  book_slug: string;
  book_label: string;
  number: string;
  title: string;
  label: string;
  summary: string;
  href: string;
}

/** 룰북 WebView로 열 주소. /rules/ 밖의 주소는 룰북 첫 화면으로 바꾼다. 앱 언어를 ?lang=으로 알린다. */
export function rulesUrl(
  path: string | undefined,
  language: string,
  origin: string,
): string {
  const safe =
    path && /^\/rules\/(?!manage(?:\/|$))[^\\]*$/.test(path) ? path : "/rules/";
  const [page = "", ...hash] = safe.split("#");
  const url = `${origin}${page}${page.includes("?") ? "&" : "?"}lang=${encodeURIComponent(language)}`;
  return hash.length ? `${url}#${hash.join("#")}` : url;
}

/** 규칙 실험실을 여는 룰북 주소 */
export const ruleLabPath = (tab: string) =>
  `/rules/?lab=${encodeURIComponent(tab)}#rule-lab`;

export type RulesNavigation =
  { kind: "allow" } | { kind: "app"; href: string } | { kind: "external" };

/** 룰북 안의 링크: 룰북은 그대로, 카드·Q&A는 앱 화면으로, 나머지는 바깥 브라우저로 연다. */
export function classifyRulesNavigation(
  url: string,
  origin: string,
): RulesNavigation {
  if (url === "about:blank") return { kind: "allow" };
  if (!url.startsWith(origin + "/")) return { kind: "external" };
  const path = url.slice(origin.length).replace(/[?#].*$/, "");
  if (/^\/rules\/manage(?:\/|$)/.test(path)) return { kind: "external" };
  if (path === "/rules" || path.startsWith("/rules/")) return { kind: "allow" };
  const card = /^\/(?:v2\/)?detail\/(\d+)\/?$/.exec(path);
  if (card) return { kind: "app", href: `/card/${card[1]}` };
  const qna = /^\/qna\/(?:v2\/)?detail\/(\d+)\/?$/.exec(path);
  if (qna) return { kind: "app", href: `/qna/${qna[1]}` };
  if (/^\/qna\/(?:v2\/)?$/.test(path)) return { kind: "app", href: "/qna" };
  return { kind: "external" };
}

/** 룰북을 열지 못한 까닭. code는 실패 화면에 작게 보여 문의할 때 원인을 알 수 있게 한다. */
export type RulesFailure =
  | { kind: "http"; status: number }
  | { kind: "network"; code: number; description?: string }
  | { kind: "process"; crashed: boolean };

const RETRY_DELAYS_MS = [500, 2000, 5000];

/**
 * attempt번째 실패 뒤 몇 ms 뒤에 다시 시도할지. null이면 그만두고 실패 화면을 보인다.
 * 연결 끊김·서버 재시작·WebView 프로세스 종료는 잠깐이면 풀리므로 다시 시도하고, 없는 주소(404)는 하지 않는다.
 */
export function rulesRetryDelay(
  failure: RulesFailure,
  attempt: number,
): number | null {
  if (
    failure.kind === "http" &&
    (failure.status === 404 || failure.status === 410)
  )
    return null;
  return RETRY_DELAYS_MS[attempt - 1] ?? null;
}

export function rulesFailureCode(failure: RulesFailure): string {
  if (failure.kind === "http") return `HTTP ${failure.status}`;
  if (failure.kind === "process")
    return failure.crashed ? "WebView crashed" : "WebView stopped";
  return [failure.description || "network error", `(${failure.code})`].join(
    " ",
  );
}

/**
 * 관련 카드: 이 카드가 찾는 태그(search)마다 그 태그를 가진(keyword) 카드를 모은다.
 * 웹 카드 상세(card/views/views.py detail)처럼 한국어 원문으로 찾고, 마지막 '/' 뒤는 버린다.
 */
export function relatedCards(
  card: Card,
  cards: Card[],
): { keyword: string; cards: Card[] }[] {
  const keywords = String(card.localized?.ko?.search || "")
    .split("/")
    .slice(0, -1)
    .filter((keyword) => keyword.trim());
  return [...new Set(keywords)]
    .map((keyword) => ({
      keyword,
      cards: cards.filter(
        (item) =>
          item.id !== card.id &&
          String(item.localized?.ko?.keyword || "").includes(keyword),
      ),
    }))
    .filter((group) => group.cards.length);
}

export const SCORE_KEYS = [
  "power",
  "combo",
  "reversal",
  "safety",
  "tempo",
] as const;
export type ScoreKey = (typeof SCORE_KEYS)[number];
export const SCORE_LABELS: Record<ScoreKey, string> = {
  power: "화력",
  combo: "연계",
  reversal: "변수창출",
  safety: "안정성",
  tempo: "템포",
};
export type Scores = Record<ScoreKey, number | null>;

/** 웹처럼 0점과 빈 점수는 미평가로 본다. 보낼 때는 null로 바꾼다. */
export function scoresToSend(scores: Record<ScoreKey, number>): Scores {
  return Object.fromEntries(
    SCORE_KEYS.map((key) => [key, scores[key] > 0 ? scores[key] : null]),
  ) as Scores;
}
