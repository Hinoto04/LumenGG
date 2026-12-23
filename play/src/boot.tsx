import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { readMode } from "./mode";
import { installSoundUnlock } from "./sound/sfx";

/** 앱 본체. start.ts가 화면 언어 사전을 받은 뒤에 불러온다. */
export async function boot() {
  installSoundUnlock();
  const mode = readMode();
  const root = createRoot(document.getElementById("root")!);
  // 기기 미리보기는 개발 서버에서만 쓴다(배포 번들에 픽스처·재생기 코드가 따라오지 않게 동적으로 부른다).
  if (import.meta.env.DEV) {
    if (new URLSearchParams(location.search).has("capture")) await import("./dev/capture");
    const { DevicePreview, previewDevice } = await import("./dev/DevicePreview");
    const device = previewDevice();
    if (device) {
      root.render(
        <StrictMode>
          <DevicePreview device={device} mode={mode} />
        </StrictMode>,
      );
      return;
    }
  }
  root.render(
    <StrictMode>
      <App mode={mode} />
    </StrictMode>,
  );
}
