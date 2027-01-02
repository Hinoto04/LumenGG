import React, { useEffect, useState, useSyncExternalStore } from "react";
import {
  Alert,
  AppState,
  Linking,
  PermissionsAndroid,
  Platform,
  Switch,
} from "react-native";
import native from "../modules/tournament-alerts";
import { request } from "./api";
import { useApp } from "./provider";
import { preference, setPreference } from "./storage";
import { ListRow, colors } from "./ui";

/**
 * 대회 알림(docs/TOURNAMENT_ALERTS.md). 켜 두면 참가하거나 주최한 대회의 라운드·남은 시간·남은 매치가 알림에 뜬다.
 * 앱이 꺼져 있을 때는 푸시가, 열려 있을 때는 여기서 받은 목록이 같은 알림을 고친다.
 */
export const alertsSupported = !!native;

const ENABLED = "tournament-alerts";
const TOKEN = "tournament-alerts-token";
/** 푸시를 쓸 수 없을 때 앱을 보는 동안 다시 묻는 간격 */
const POLL_INTERVAL = 30_000;

let enabled = false;
const listeners = new Set<() => void>();
function setEnabled(value: boolean) {
  enabled = value;
  listeners.forEach((listener) => listener());
}
const loaded = alertsSupported
  ? preference(ENABLED, false).then(setEnabled, () => undefined)
  : Promise.resolve();

function useEnabled() {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => enabled,
  );
}

/** 이 기기로 오는 푸시를 끊는다. 로그인이 풀린 뒤에도, 오프라인이어도 실패로 막히지 않는다. */
async function forgetDevice() {
  native?.setAccount(0);
  const token = await preference<string>(TOKEN, "");
  if (!token) return;
  await setPreference(TOKEN, "");
  await request(
    "/push/devices/remove",
    { method: "POST", body: JSON.stringify({ token }) },
    false,
  ).catch(() => undefined);
  // 서버에 닿지 못했어도 토큰을 버리면 더는 오지 않는다.
  await native?.deletePushToken().catch(() => undefined);
}

async function askPermission(): Promise<boolean> {
  if (Platform.OS === "android" && Number(Platform.Version) >= 33)
    await PermissionsAndroid.request(
      PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS!,
    );
  return !!native?.allowed();
}

/** 앱 전체에서 한 번만 둔다. 계정·언어·연결 상태에 맞춰 기기를 등록하고 떠 있는 알림을 맞춘다. */
export function TournamentAlerts() {
  const { user, online, language, loading } = useApp();
  const on = useEnabled();
  const owner = user?.id ?? 0;
  useEffect(() => {
    if (!native || loading) return;
    let active = true;
    let timer: ReturnType<typeof setInterval> | undefined;
    let busy = false;
    let registered = "";
    const refresh = async () => {
      if (busy || !active || AppState.currentState !== "active") return;
      busy = true;
      try {
        const token = await native!.pushToken().catch(() => null);
        if (token && active && token !== registered) {
          await request(
            "/push/devices",
            { method: "POST", body: JSON.stringify({ token, language }) },
            true,
            false,
            owner,
          );
          registered = token;
          await setPreference(TOKEN, token);
        }
        if (!active) return;
        const data = await request(
          `/tournaments/live?language=${language}`,
          {},
          true,
          false,
          owner,
        );
        if (!active) return;
        await native!.sync(data.notifications);
        if (timer) clearInterval(timer);
        timer =
          token && data.push ? undefined : setInterval(refresh, POLL_INTERVAL);
      } catch {
        /* 서버가 아직 알림을 모르거나 연결이 끊겼다. 앱을 다시 열 때 묻는다. */
      } finally {
        busy = false;
      }
    };
    void loaded.then(async () => {
      if (!active) return;
      if (!owner || !on) {
        await forgetDevice();
        return;
      }
      native!.setAccount(owner);
      if (online) await refresh();
    });
    const app = AppState.addEventListener("change", (state) => {
      if (state === "active" && owner && on && online) void refresh();
    });
    return () => {
      active = false;
      if (timer) clearInterval(timer);
      app.remove();
    };
  }, [owner, on, online, language, loading]);
  return null;
}

/** 알림을 켜고 끄는 줄. 지원하지 않는 기기에서는 나오지 않는다(``alertsSupported``로 먼저 확인한다). */
export function TournamentAlertsRow() {
  const { t } = useApp();
  const on = useEnabled();
  const [allowed, setAllowed] = useState(() => !!native?.allowed());
  useEffect(() => {
    const app = AppState.addEventListener("change", (state) => {
      if (state === "active") setAllowed(!!native?.allowed());
    });
    return () => app.remove();
  }, []);
  const toggle = async (value: boolean) => {
    if (value) {
      const granted = await askPermission();
      setAllowed(granted);
      if (!granted) {
        Alert.alert(
          t("대회 알림"),
          t("기기 설정에서 LumenDB의 알림을 허용해주세요."),
          [
            { text: t("닫기"), style: "cancel" },
            { text: t("설정"), onPress: () => void Linking.openSettings() },
          ],
        );
        return;
      }
    }
    await setPreference(ENABLED, value);
    setEnabled(value);
  };
  return (
    <ListRow
      icon="notifications-outline"
      title="대회 알림"
      subtitle="라운드 시작, 남은 시간, 남은 매치를 알림으로 봅니다."
      right={
        <Switch
          accessibilityLabel={t("대회 알림")}
          value={on && allowed}
          onValueChange={(value) => void toggle(value)}
          trackColor={{ true: colors.accent }}
        />
      }
    />
  );
}
