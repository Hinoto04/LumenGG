import { loadLanguage } from "./i18n";
import { loadChunk } from "./lazyChunk";
import { readMode } from "./mode";

/** 시작 조각: main.tsx(play.js)가 부른다. */
// 화면 언어 사전을 먼저 받고 앱 본체를 불러온다(모듈 중에는 불러오는 순간 문구를 옮기는 것이 있다).
// 한국어는 받을 사전이 없어 바로 넘어간다. 사전을 못 받아도 한국어 원문으로 연다.
// 앱 본체와 이 페이지가 열 화면(로비 또는 대전 화면) 조각은 한꺼번에 받는다. App의 lazy가 같은 모듈을 다시 쓴다.
const { kind } = readMode();
loadLanguage()
  .catch((error: unknown) => console.warn("[play] 화면 언어 사전을 받지 못했습니다", error))
  .then(() => {
    void (kind === "lobby" ? import("./Lobby") : kind === "combos" ? import("./ComboPage") : import("./GameScreen")).catch(() => {});
    return loadChunk(() => import("./boot"));
  })
  .then(({ boot }) => boot());
