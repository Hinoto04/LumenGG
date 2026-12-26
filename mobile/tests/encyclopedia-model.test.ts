import { test } from "node:test";
import assert from "node:assert/strict";
import {
  classifyRulesNavigation,
  relatedCards,
  ruleLabPath,
  rulesFailureCode,
  rulesRetryDelay,
  rulesUrl,
  scoresToSend,
} from "../src/encyclopedia-model";
import type { Card } from "../src/types";

const origin = "https://lumen.hinoto.kr";

test("룰북 주소는 앱 언어를 붙이고 앵커를 끝에 둔다", () => {
  assert.equal(rulesUrl(undefined, "ko", origin), `${origin}/rules/?lang=ko`);
  assert.equal(
    rulesUrl("/rules/comprehensive/#rule-7-1-2", "ja", origin),
    `${origin}/rules/comprehensive/?lang=ja#rule-7-1-2`,
  );
  assert.equal(
    rulesUrl(ruleLabPath("fp"), "en", origin),
    `${origin}/rules/?lab=fp&lang=en#rule-lab`,
  );
});

test("룰북이 아닌 주소와 관리 화면은 룰북 첫 화면으로 바꾼다", () => {
  for (const path of [
    "https://evil.example/",
    "//evil.example/rules/",
    "/common/logout/",
    "/rules/manage/",
  ])
    assert.equal(rulesUrl(path, "ko", origin), `${origin}/rules/?lang=ko`);
});

test("룰북 안의 카드·Q&A 링크는 앱 화면으로 연다", () => {
  const open = (path: string) => classifyRulesNavigation(origin + path, origin);
  assert.deepEqual(open("/rules/guide/?lang=ko#a"), { kind: "allow" });
  assert.deepEqual(open("/detail/39/"), { kind: "app", href: "/card/39" });
  assert.deepEqual(open("/qna/detail/7/"), { kind: "app", href: "/qna/7" });
  assert.deepEqual(open("/qna/"), { kind: "app", href: "/qna" });
  assert.deepEqual(open("/rules/manage/book/1/"), { kind: "external" });
  assert.deepEqual(open("/battlelog/sim/"), { kind: "external" });
  assert.deepEqual(
    classifyRulesNavigation(`${origin}.evil.example/rules/`, origin),
    { kind: "external" },
  );
});

test("관련 카드는 찾는 태그마다 묶고 자신과 빈 묶음은 뺀다", () => {
  const card = (id: number, keyword: string, search = "") =>
    ({
      id,
      localized: { ko: { keyword, search }, en: {}, ja: {} },
    }) as unknown as Card;
  const source = card(1, "검/", "검/불/없음/검/꼬리");
  const groups = relatedCards(source, [
    source,
    card(2, "검/물/"),
    card(3, "불/"),
    card(4, "꼬리/"),
  ]);
  assert.deepEqual(
    groups.map((g) => [g.keyword, g.cards.map((c) => c.id)]),
    [
      ["검", [2]],
      ["불", [3]],
    ],
  );
  assert.deepEqual(relatedCards(card(5, ""), [source]), []);
});

test("0점은 미평가로 보낸다", () => {
  assert.deepEqual(
    scoresToSend({ power: 7, combo: 0, reversal: 10, safety: 0, tempo: 1 }),
    {
      power: 7,
      combo: null,
      reversal: 10,
      safety: null,
      tempo: 1,
    },
  );
});

test("룰북은 잠깐의 실패를 세 번까지 다시 시도하고 없는 주소는 바로 알린다", () => {
  const lost = {
    kind: "network",
    code: -2,
    description: "net::ERR_CONNECTION_RESET",
  } as const;
  const delays = [1, 2, 3, 4].map((attempt) => rulesRetryDelay(lost, attempt));
  assert.ok(delays.slice(0, 3).every((delay) => delay !== null && delay > 0));
  assert.equal(delays[3], null);
  assert.notEqual(rulesRetryDelay({ kind: "http", status: 502 }, 1), null);
  assert.notEqual(rulesRetryDelay({ kind: "process", crashed: true }, 1), null);
  assert.equal(rulesRetryDelay({ kind: "http", status: 404 }, 1), null);
  assert.equal(rulesFailureCode(lost), "net::ERR_CONNECTION_RESET (-2)");
  assert.equal(rulesFailureCode({ kind: "http", status: 502 }), "HTTP 502");
});
