import { existsSync } from "node:fs";
import type { ExpoConfig } from "expo/config";

// 대회 알림 푸시용 Firebase 설정(docs/TOURNAMENT_ALERTS.md). 저장소에 올리지 않으며, 없으면 푸시 없이 빌드된다.
const googleServices = "./google-services.json";

const config: ExpoConfig = {
  name: "LumenDB",
  icon: "./assets/icon.png",
  slug: "lumendb",
  version: "1.12.1",
  scheme: "lumendb",
  orientation: "default",
  userInterfaceStyle: "dark",
  ios: {
    supportsTablet: true,
    requireFullScreen: true,
    bundleIdentifier: "kr.hinoto.lumen",
  },
  android: {
    package: "kr.hinoto.lumen",
    versionCode: 38,
    ...(existsSync(`${__dirname}/${googleServices}`)
      ? { googleServicesFile: googleServices }
      : {}),
    // Android 13–15 must deliver Back to React Native's navigation handlers.
    // React Native registers the Android 16 dispatcher callback itself.
    predictiveBackGestureEnabled: false,
    blockedPermissions: [
      "android.permission.READ_EXTERNAL_STORAGE",
      "android.permission.WRITE_EXTERNAL_STORAGE",
      "android.permission.SYSTEM_ALERT_WINDOW",
      "android.permission.RECORD_AUDIO",
    ],
  },
  plugins: [
    "expo-router",
    "expo-sqlite",
    "expo-secure-store",
    "expo-image",
    "expo-status-bar",
    "./plugins/with-screen-orientations",
    "./plugins/with-optional-hardware",
    "./plugins/with-relaunch-links",
    "./plugins/with-upload-signing",
    "./plugins/with-release-optimization",
  ],
  experiments: { typedRoutes: true },
};
export default config;
