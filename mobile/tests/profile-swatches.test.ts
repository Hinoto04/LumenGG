import assert from "node:assert/strict";
import { test } from "node:test";
import { joinedSummary, sameSelection } from "../src/profile-model";
import { displayName } from "../src/types";
import {
  achievementsHtml,
  escapeHtml,
  faceHtml,
  faceScript,
  noticeHtml,
  pickerHtml,
  pickerMessage,
} from "../src/profile-swatches";

const choice = (key: string, extra = {}) => ({
  key,
  name: key,
  background: "",
  ...extra,
});
const data = {
  username: `<img src=x onerror="alert(1)">`,
  selected: { panel: "arena", sleeve: "default", character_id: 3 },
  characters: [{ id: 3, name: "루트", icon: "https://i.example/CharacterIcon/CRS.webp" }],
  panels: [
    choice("default"),
    choice("arena", { background: "linear-gradient(#111, #222)" }),
  ],
  sleeves: [
    choice("default"),
    choice("lumen", { background: '#000 url("/static/common/sleeves/lumen.webp") center / cover', border: "#d8a24e", ink: "" }),
    choice("color-3", { background: "#d3332b", border: "#fff", ink: "#eee" }),
  ],
};
const html = pickerHtml(data, (key) => key);
const button = (key: string, kind: string) =>
  html.match(new RegExp(`<button[^>]*data-kind="${kind}" data-key="${key}"[^>]*>.*?</button>`))![0];

test("user text cannot become markup", () => {
  assert.equal(escapeHtml(`<a b="c">&'`), "&lt;a b=&quot;c&quot;&gt;&amp;&#39;");
  assert.ok(!html.includes("<img src=x"));
  assert.ok(!faceScript("", "<").includes("<"));
  assert.equal(faceHtml("", "hinoto"), "H");
});

test("the nickname is shown instead of the login id", () => {
  assert.equal(displayName({ username: "id", nickname: "이름" }), "이름");
  // 예전 서버나 저장해 둔 계정 정보에는 닉네임이 없다.
  assert.equal(displayName({ username: "id" }), "id");
  assert.equal(displayName(null), "");
  const page = pickerHtml({ ...data, username: "login-id", nickname: "보이는 이름" }, (key) => key);
  assert.match(page, /<b>보이는 이름<\/b>/);
  assert.ok(!page.includes("login-id"));
});

test("the current choice is checked", () => {
  assert.match(button("arena", "panel"), /aria-checked="true"/);
  assert.match(button("default", "panel"), /aria-checked="false"/);
});

test("sleeves keep their server look", () => {
  // 따옴표가 든 url()도 style 속성을 벗어나지 않는다.
  assert.match(button("lumen", "sleeve"), /style="background:#000 url\(&quot;\/static\/common\/sleeves\/lumen\.webp&quot;\)[^"]*"><\/span>/);
  assert.match(button("default", "sleeve"), /<span class="sleeve"><i>L<\/i><\/span>/);
  assert.match(button("color-3", "sleeve"), /color:#eee"><i>L<\/i>/);
});

test("tilted character icons are turned upright", () => {
  assert.match(faceHtml("https://i.example/CharacterIcon/CRS.webp", "a"), /class="tilted"/);
  assert.doesNotMatch(faceHtml("https://i.example/CharacterSD/CRS.webp", "a"), /tilted/);
});

test("only the picker's own messages are accepted", () => {
  assert.deepEqual(pickerMessage('{"type":"pick","kind":"panel","key":"arena"}'), { kind: "panel", key: "arena" });
  for (const raw of ["", "null", "[]", '{"type":"pick","kind":"character_id","key":"1"}', '{"type":"pick","kind":"panel"}'])
    assert.equal(pickerMessage(raw), null, raw);
});

test("achievements show locked rewards with progress", () => {
  const reward = { kind: "panel" as const, kind_label: "프로필 패널", key: "champion", name: "챔피언", background: 'url("/a.webp")', border: "", ink: "" };
  const row = { key: "tournament_win", name: "<챔피언>", description: "우승하기", goal: 1, value: 0, percent: 0, earned: false, earned_at: null, reward };
  const page = achievementsHtml(
    [
      { key: "general", title: "업적", note: "패널", rows: [row, { ...row, name: "첫 대전", value: 1, percent: 100, earned: true, earned_at: "2026-12-23" }] },
      { key: "mission", title: "캐릭터 달인", note: "슬리브", rows: [{ ...row, goal: 10, value: 4, percent: 40, reward: { ...reward, kind: "sleeve" } }] },
    ],
    (key) => key,
  );
  assert.match(page, /달성한 업적 1 \/ 3/);
  assert.match(page, /<li class=""><span class="panel" style="background:url\(&quot;\/a\.webp&quot;\)"><\/span><div><b>&lt;챔피언&gt;/);
  assert.match(page, /<li class="earned">.*✓ 달성 · 2026-12-23/);
  assert.match(page, /<ul class="mission"><li class="with-sleeve">.*width:40%.*4 \/ 10/);
});

test("unlock notices show the reward and the reason", () => {
  const page = noticeHtml([
    {
      key: "win-3",
      name: "루트 숙련",
      description: "루트로 5승",
      reward: { kind: "sleeve", kind_label: "카드 슬리브", key: "color-3", name: "루트", background: "#d3332b", border: "#fff", ink: "#eee" },
    },
  ]);
  assert.match(page, /카드 슬리브<\/small><b>루트<\/b><small>루트 숙련 · 루트로 5승/);
});

test("selection and tournament summary", () => {
  assert.ok(sameSelection(data.selected, { ...data.selected }));
  assert.ok(!sameSelection(data.selected, { ...data.selected, character_id: null }));
  const row = { tournament_id: 1, url: "", name: "대회", date: "2026-12-19", result: "우승", record: { wins: 3, draws: 0, losses: 1 }, decks: [{ name: "덱", character: "루트" }] };
  assert.equal(joinedSummary(row), "2026-12-19 · 3-0-1 · 루트 덱");
  assert.equal(joinedSummary({ ...row, record: null, decks: [] }), "2026-12-19");
});
