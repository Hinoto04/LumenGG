import assert from "node:assert/strict";
import { test } from "node:test";
import {
  joinedSummary,
  sameSelection,
  savedSelection,
  type Achievement,
  type CosmeticField,
  type ProfileData,
  type Reward,
} from "../src/profile-model";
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

const swatches = (field: string, shape: "wide" | "face" | "card", value: string, options: object[]) =>
  ({ field, type: "swatches", shape, title: field, note: "설명", value, options }) as CosmeticField;
const data: ProfileData = {
  username: `<img src=x onerror="alert(1)">`,
  selected: { character_id: 3 },
  characters: [{ id: 3, name: "루트", icon: "https://i.example/CharacterIcon/CRS.webp" }],
  form: [
    { field: "title", type: "select", title: "칭호", note: "", value: "win_streak_3", options: [{ key: "", name: "칭호 없음" }, { key: "win_streak_3", name: "<기세>" }] },
    swatches("panel", "wide", "arena", [{ key: "default", name: "기본", background: "" }, { key: "arena", name: "투기장", background: "linear-gradient(#111, #222)" }]),
    swatches("frame", "face", "flame", [{ key: "default", name: "기본", image: "" }, { key: "flame", name: "불꽃", image: "/static/flame.webp" }]),
    swatches("sleeve", "card", "default", [
      { key: "default", name: "기본", background: "" },
      { key: "lumen", name: "루멘", background: '#000 url("/static/common/sleeves/lumen.webp") center / cover', border: "#d8a24e", ink: "" },
      { key: "color-3", name: "루트", background: "#d3332b", border: "#fff", ink: "#eee" },
    ]),
    {
      field: "character_sleeves", type: "characters", title: "캐릭터별 슬리브", note: "", value: { "3": "lumen" },
      characters: [{ id: 3, name: "루트", icon: "/a.webp", tilted: true }, { id: 4, name: "델피", icon: "", tilted: false }],
      options: [{ key: "", name: "위에서 고른 슬리브" }, { key: "lumen", name: "루멘" }],
    },
  ],
  achievement_groups: [],
  tournaments: { joined_count: 0, joined: [], hosted_count: 0, hosted: [] },
};
const html = pickerHtml(data);
const button = (key: string, field: string) =>
  html.match(new RegExp(`<button[^>]*data-field="${field}" data-key="${key}"[^>]*>.*?</button>`))![0];

test("user text cannot become markup", () => {
  assert.equal(escapeHtml(`<a b="c">&'`), "&lt;a b=&quot;c&quot;&gt;&amp;&#39;");
  assert.ok(!html.includes("<img src=x"));
  assert.ok(!html.includes("<기세>"));
  assert.ok(!faceScript("", "<").includes("<"));
  assert.equal(faceHtml("", "hinoto"), "H");
});

test("the nickname is shown instead of the login id", () => {
  assert.equal(displayName({ username: "id", nickname: "이름" }), "이름");
  // 예전 서버나 저장해 둔 계정 정보에는 닉네임이 없다.
  assert.equal(displayName({ username: "id" }), "id");
  assert.equal(displayName(null), "");
  const page = pickerHtml({ ...data, username: "login-id", nickname: "보이는 이름" });
  assert.match(page, /<b>보이는 이름<\/b>/);
  assert.ok(!page.includes("login-id"));
});

test("every field the server sends is drawn with its saved value", () => {
  assert.match(button("arena", "panel"), /aria-checked="true"/);
  assert.match(button("default", "panel"), /aria-checked="false"/);
  assert.match(button("flame", "frame"), /<span class="frame"><img src="\/static\/flame\.webp"/);
  assert.match(button("default", "frame"), /<span class="frame"><\/span>/);
  assert.match(html, /<option value="win_streak_3" selected>/);
  assert.match(html, /data-field="character_sleeves" data-character="3">.*?<option value="lumen" selected>/);
  assert.match(html, /data-field="character_sleeves" data-character="4"><option value="" selected>/);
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
  assert.deepEqual(pickerMessage('{"type":"pick","field":"panel","key":"arena"}'), { field: "panel", key: "arena" });
  assert.deepEqual(pickerMessage('{"type":"pick","field":"character_sleeves","key":"","character":"3"}'), { field: "character_sleeves", key: "", character: "3" });
  for (const raw of ["", "null", "[]", '{"type":"pick","field":"panel"}', '{"type":"pick","field":"panel","key":"a","character":3}', '{"type":"x","field":"panel","key":"a"}'])
    assert.equal(pickerMessage(raw), null, raw);
});

const reward = (kind: Reward["kind"], name: string, extra = {}): Reward => ({ kind, kind_label: kind, key: name, name, ...extra });
const row = (extra: Partial<Achievement> = {}): Achievement => ({
  key: "tournament_win", name: "<챔피언>", description: "우승하기", goal: 1, value: 0, percent: 0, earned: false, earned_at: null,
  stage: 0, stage_count: 1, stages: [], rewards: [reward("panel", "챔피언", { background: 'url("/a.webp")' })], ratio_text: "0.1% 미만", ...extra,
});

test("achievements show locked rewards, progress and the share of players", () => {
  const page = achievementsHtml(
    [
      { key: "general", title: "일반 업적", note: "", earned: 1, total: 2, rows: [row(), row({ name: "첫 대전", earned: true, stage: 1, earned_at: "2026-12-23" })] },
      { key: "hidden", title: "히든 업적", note: "", earned: 1, total: null, rows: [row({ name: "기사회생", earned: true, stage: 1 })] },
      { key: "mission", title: "캐릭터 달인", note: "", earned: 0, total: 1, rows: [row({ goal: 50, value: 20, percent: 40, rewards: [reward("sleeve", "니아"), reward("title", "니아 달인")] })] },
    ],
    (key) => key,
  );
  // 목차: 전체와 묶음마다 이룬 수. 히든 업적은 몇 개가 있는지 알리지 않는다.
  const choices = [...page.matchAll(/<button type="button" data-group="([^"]*)" aria-pressed="(true|false)">([^<]*) <small>([^<]*)<\/small>/g)].map((match) => match.slice(1));
  assert.deepEqual(choices, [["", "true", "전체", "2 / 4"], ["general", "false", "일반 업적", "1 / 2"], ["hidden", "false", "히든 업적", "1"], ["mission", "false", "캐릭터 달인", "0 / 1"]]);
  assert.deepEqual([...page.matchAll(/<section data-group="([^"]*)">/g)].map((match) => match[1]), ["general", "hidden", "mission"]);
  assert.match(page, /<li class=""><span class="panel" style="background:url\(&quot;\/a\.webp&quot;\)"><\/span><div><b>&lt;챔피언&gt;/);
  assert.match(page, /<li class="earned">.*✓ 달성 · 2026-12-23/);
  assert.match(page, /<ul class="mission"><li class="with-sleeve">.*title · 니아 달인.*width:40%.*20 \/ 50/);
  assert.match(page, /달성한 유저 0\.1% 미만/);
});

test("staged achievements list every stage", () => {
  const stages = [
    { number: 1, goal: 3, earned: true, rewards: [reward("title", "기세")] },
    { number: 2, goal: 5, earned: false, rewards: [] },
  ];
  const page = achievementsHtml([{ key: "general", title: "", note: "", earned: 1, total: 2, rows: [row({ stage: 1, stage_count: 2, stages, rewards: [], goal: 5, value: 4, percent: 80 })] }], (key) => key);
  assert.match(page, /<li class="started"><div>/);
  assert.match(page, /<span class="chip">1\/2<\/span>/);
  assert.match(page, /<span class="on">● 3 {2}title · 기세<\/span><span>○ 5 {2}<\/span>/);
  assert.match(page, /이룬 단계까지 달성한 유저/);
});

test("notices show the achievement and what it opened", () => {
  const item = { key: "win-3", name: "루트 숙련", description: "루트로 5승" };
  const page = noticeHtml([
    { ...item, rewards: [reward("title", "기세"), reward("sleeve", "루트", { background: "#d3332b" })] },
    { ...item, rewards: [] },
  ]);
  assert.match(page, /<li><span class="sleeve custom".*?<b>루트 숙련<\/b><small>루트로 5승<\/small><small class="reward">title · 기세/);
  assert.match(page, /<li><span class="trophy">/);
});

test("selection and tournament summary", () => {
  const saved = savedSelection(data);
  assert.equal(saved.panel, "arena");
  assert.equal(saved.character_id, 3);
  assert.ok(sameSelection(saved, { ...saved, character_sleeves: { "4": "", "3": "lumen" } }));
  assert.ok(!sameSelection(saved, { ...saved, character_sleeves: {} }));
  assert.ok(!sameSelection(saved, { ...saved, character_id: null }));
  const entry = { tournament_id: 1, url: "", name: "대회", date: "2026-12-19", result: "우승", record: { wins: 3, draws: 0, losses: 1 }, decks: [{ name: "덱", character: "루트" }] };
  assert.equal(joinedSummary(entry), "2026-12-19 · 3-0-1 · 루트 덱");
  assert.equal(joinedSummary({ ...entry, record: null, decks: [] }), "2026-12-19");
});
