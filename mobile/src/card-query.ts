/**
 * 카드 검색창에 글자로 적은 조건("5 상단 손")을 읽는다. 규칙 설명은 서버의 LumenGG/card/query.py에 있고,
 * 그 파일·mobile/src/card-query.ts·play/src/cardQuery.ts가 같은 규칙이다(docs/card-query-cases.json으로 확인).
 * 이 파일과 mobile/src/card-query.ts는 내용이 같으므로 함께 고친다.
 */
export interface QueryCard {
  frame?: number | null;
  damage?: number | null;
  pos?: string | null;
  body?: string | null;
  type?: string | null;
  special?: string | null;
  ultimate?: boolean | null;
}

const WORDS: Record<"pos" | "body" | "type" | "ultimate" | "special", Record<string, string[]>> = {
  pos: { 상단: ["상단", "high", "上段"], 중단: ["중단", "mid", "中段"], 하단: ["하단", "low", "下段"] },
  body: { 손: ["손", "hand", "手"], 발: ["발", "foot", "足"], 잔향: ["잔향", "echo", "残響"] },
  type: {
    공격: ["공격", "attack", "攻撃"],
    수비: ["수비", "방어", "defense", "防御"],
    특수: ["특수", "special", "特殊"],
    특성: ["특성", "passive", "特性"],
    토큰: ["토큰", "token", "トークン"],
  },
  ultimate: { 얼티밋: ["얼티밋", "ultimate", "アルティメット"] },
  special: {
    회피: ["회피", "dodge", "回避"],
    상쇄: ["상쇄", "clash", "相殺"],
    그랩: ["그랩", "잡기", "grab", "投げ"],
  },
};
type Kind = keyof typeof WORDS;

const fold = (value: string) => value.normalize("NFKC").toLowerCase();
const LOOKUP = new Map<string, [Kind, string]>();
for (const kind of Object.keys(WORDS) as Kind[])
  for (const [value, words] of Object.entries(WORDS[kind]))
    for (const word of words) LOOKUP.set(fold(word), [kind, value]);

const DAMAGE = "대미지|데미지|damage|ダメージ";
const UNIT = `속도|속|speed|速度|${DAMAGE}`;
const COMPARE = "이상|이하|以上|以下|\\+";
const IS_UNIT = new RegExp(`^(?:${UNIT})$`);
const IS_DAMAGE = new RegExp(`^(?:${DAMAGE})$`);
const IS_SUFFIX = new RegExp(`^(?:${UNIT})?(?:${COMPARE})?$`);
const NUMBER = new RegExp(`^(${UNIT})?(\\d{1,4})(?:[~\\-–](\\d{1,4}))?(${UNIT})?(${COMPARE})?$`);

interface NumberFilter {
  exact: Set<number>;
  min: number | null;
  max: number | null;
}
const numberFilter = (): NumberFilter => ({ exact: new Set(), min: null, max: null });
const isActive = (filter: NumberFilter) => filter.exact.size > 0 || filter.min !== null || filter.max !== null;
function inRange(filter: NumberFilter, value: number | null | undefined): boolean {
  if (!isActive(filter)) return true;
  return (
    typeof value === "number" &&
    (!filter.exact.size || filter.exact.has(value)) &&
    (filter.min === null || value >= filter.min) &&
    (filter.max === null || value <= filter.max)
  );
}

function readNumber(token: string) {
  const found = NUMBER.exec(token);
  if (!found || (found[1] && found[4]) || (found[3] && found[5])) return null;
  return { label: found[1] ?? found[4], low: found[2]!, high: found[3], compare: found[5] };
}

/** 띄어 쓴 "속도 5", "5 이상", "400 대미지 이하"를 한 낱말로 붙인다. */
function joinNumbers(tokens: string[]): string[] {
  const joined: string[] = [];
  tokens.forEach((token, index) => {
    const last = joined[joined.length - 1] ?? "";
    const label = IS_UNIT.test(last) && /^\d/.test(token);
    // "5 대미지 400"의 대미지는 뒤 숫자의 이름이다.
    const suffix = IS_SUFFIX.test(token) && !(IS_UNIT.test(token) && /^\d/.test(tokens[index + 1] ?? ""));
    if (last && (label || (suffix && readNumber(last))) && readNumber(last + token)) joined[joined.length - 1] = last + token;
    else joined.push(token);
  });
  return joined;
}

export interface CardQuery {
  /** 조건을 뺀 나머지 검색어 */
  text: string;
  hasFilters: boolean;
  matchesFilters: (card: QueryCard) => boolean;
}

export function parseCardQuery(query: string): CardQuery {
  const frame = numberFilter();
  const damage = numberFilter();
  const pos = new Set<string>();
  const body = new Set<string>();
  const type = new Set<string>();
  const special: [pos: string, kind: string][] = [];
  let ultimate = false;
  const rest: string[] = [];
  let previousPos = "";

  const addNumber = (token: string): boolean => {
    const found = readNumber(token);
    if (!found) return false;
    const { label, low, high, compare } = found;
    let target: NumberFilter;
    if (label) target = IS_DAMAGE.test(label) ? damage : frame;
    else if (Math.max(low.length, high?.length ?? 0) <= 2) target = frame;
    else if (high || compare) target = damage;
    // 숫자만 적은 세 자리는 카드 번호로 본다.
    else return false;
    if (high) {
      target.min = Math.min(Number(low), Number(high));
      target.max = Math.max(Number(low), Number(high));
    } else if (compare === "이상" || compare === "以上" || compare === "+") target.min = Number(low);
    else if (compare) target.max = Number(low);
    else target.exact.add(Number(low));
    return true;
  };

  for (const token of joinNumbers(fold(query).split(/\s+/).filter(Boolean))) {
    const [kind, value] = LOOKUP.get(token) ?? [null, ""];
    const before = previousPos;
    previousPos = "";
    if (kind === "special") {
      if (before && value !== "그랩") {
        special.push([before, value]);
        pos.delete(before);
      } else special.push(["", value]);
    } else if (kind === "ultimate") ultimate = true;
    else if (kind === "pos") {
      pos.add(value);
      previousPos = value;
    } else if (kind === "body") body.add(value);
    else if (kind === "type") type.add(value);
    else if (!addNumber(token)) rest.push(token);
  }

  return {
    text: rest.join(" "),
    hasFilters:
      isActive(frame) || isActive(damage) || ultimate || !!(pos.size || body.size || type.size || special.length),
    matchesFilters: (card) =>
      inRange(frame, card.frame) &&
      inRange(damage, card.damage) &&
      (!pos.size || pos.has(card.pos ?? "")) &&
      (!body.size || body.has(card.body ?? "")) &&
      (!type.size || [...type].some((value) => (card.type ?? "").includes(value))) &&
      (!ultimate || !!card.ultimate) &&
      // "상•중•하단 회피"처럼 줄여 적은 카드가 있어 판정은 첫 글자로 찾는다.
      (!special.length ||
        special.some(([at, value]) => (card.special ?? "").includes(at.slice(0, 1)) && (card.special ?? "").includes(value))),
  };
}

/**
 * 검색어로 카드를 거르는 함수를 만든다. matchesText는 조건을 뺀 검색어를, matchesName은 검색어 전체를 카드명에서 찾는다.
 * "하단차기"의 "하단"처럼 조건 낱말이 카드명에 들어 있을 수 있어, 이름이 맞으면 조건에 맞지 않아도 보여 준다.
 */
export function cardQueryMatcher<T extends QueryCard>(
  query: string,
  matchesText: (card: T, text: string) => boolean,
  matchesName: (card: T, text: string) => boolean,
): (card: T) => boolean {
  const parsed = parseCardQuery(query);
  if (!parsed.hasFilters) return (card) => !query.trim() || matchesText(card, query);
  return (card) =>
    (parsed.matchesFilters(card) && (!parsed.text || matchesText(card, parsed.text))) || matchesName(card, query);
}
