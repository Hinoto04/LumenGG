import { Suspense } from "react";
import { FullscreenButton } from "./fullscreen";
import { t } from "./i18n";
import { lazyChunk } from "./lazyChunk";
import type { AppMode } from "./mode";

// 로비(방 로비·기록 포함)와 대전 화면은 따로 받는다. 한 페이지는 둘 중 하나만 연다.
const Lobby = lazyChunk(() => import("./Lobby"), (module) => module.Lobby);
const ComboPage = lazyChunk(() => import("./ComboPage"), (module) => module.ComboPage);
const GameScreen = lazyChunk(() => import("./GameScreen"), (module) => module.GameScreen);

export function App({ mode }: { mode: AppMode }) {
  return (
    <>
      <Suspense fallback={<p className="loading">{t("불러오는 중…")}</p>}>
        {mode.kind === "lobby" ? <Lobby /> : mode.kind === "combos" ? <ComboPage /> : <GameScreen mode={mode} />}
      </Suspense>
      <FullscreenButton lobby={mode.kind === "lobby"} />
    </>
  );
}
