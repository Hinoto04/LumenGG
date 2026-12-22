import assert from "node:assert/strict";
import { test } from "node:test";
import { classifyNavigation } from "../src/battle-nav";

const origin = "https://lumen.hinoto.kr";

test("the game stays in the WebView", () => {
  assert.equal(classifyNavigation(`${origin}/battlelog/play/?game=v&seat=p1&token=t`, origin), "allow");
  assert.equal(classifyNavigation(`${origin}/battlelog/play/?game=v`, origin), "allow");
  assert.equal(classifyNavigation(`${origin}/battlelog/play/?replay=r&seat=p1`, origin), "allow");
  assert.equal(classifyNavigation(`${origin}/battlelog/play/?combos=1`, origin), "allow");
  assert.equal(classifyNavigation(`${origin}/battlelog/simulator/v/p1/t/`, origin), "allow");
  assert.equal(classifyNavigation(`${origin}/battlelog/simulator/`, origin), "close");
  assert.equal(classifyNavigation(`${origin}/battlelog/simulator/?x=1`, origin), "close");
  assert.equal(classifyNavigation("about:blank", origin), "allow");
});

test("leaving the game returns to the app", () => {
  assert.equal(classifyNavigation(`${origin}/battlelog/play/`, origin), "close");
  // 온라인 대회 대전에서 '대회로 돌아가기'는 앱의 대회 화면으로 돌아간다.
  assert.equal(classifyNavigation(`${origin}/tournament/12/`, origin), "close");
  assert.equal(classifyNavigation(`${origin}/tournament/12/judge/`, origin), "external");
});

test("other pages open in the browser", () => {
  assert.equal(classifyNavigation(`${origin}/login/?next=/battlelog/play/`, origin), "external");
  assert.equal(classifyNavigation("https://evil.example/battlelog/play/?game=v", origin), "external");
  assert.equal(classifyNavigation(`${origin}.evil.example/battlelog/play/?game=v`, origin), "external");
});
