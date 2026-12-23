import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AppState,
  Modal,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { router, usePathname, type Href } from "expo-router";
import { request } from "./api";
import { unlocksPath, type UnlockNotices } from "./profile-model";
import { NOTICE_ROW_HEIGHT, noticeHtml } from "./profile-swatches";
import { useApp } from "./provider";
import { SwatchView } from "./swatch-view";
import { Button, colors, radius, space, tapFeedback, type } from "./ui";

/** 화면을 옮길 때마다 묻지 않는다. 대전을 마치고 나올 때는 바로 묻는다. */
const CHECK_INTERVAL = 60_000;
/** 한창 쓰는 중에는 띄우지 않는다. 대전 화면은 게임이 끝나면 페이지가 직접 알린다(static/common/unlocks.js). */
const QUIET = ["/play", "/calculator", "/party"];

/**
 * 새로 열린 프로필 패널·카드 슬리브를 알린다. 앱을 열거나 다시 돌아왔을 때도 확인하므로
 * 접속하지 않은 사이에 열린 것도 나온다. 닫으면 본 것으로 적어 웹과 다른 기기에서도 다시 나오지 않는다.
 */
export function UnlockNotice() {
  const { user, online, language } = useApp();
  const pathname = usePathname();
  const { width, height } = useWindowDimensions();
  const [notice, setNotice] = useState<UnlockNotices | null>(null);
  const checked = useRef({ user: 0, at: 0 });
  const quiet = QUIET.includes(pathname);
  const wasQuiet = useRef(quiet);
  const userId = user?.id ?? 0;
  const latest = useRef({ userId, quiet });
  latest.current = { userId, quiet };

  const check = useCallback(
    async (force = false) => {
      if (!userId || !online || latest.current.quiet) return;
      const now = Date.now();
      if (
        !force &&
        checked.current.user === userId &&
        now - checked.current.at < CHECK_INTERVAL
      )
        return;
      checked.current = { user: userId, at: now };
      try {
        const data = (await request(
          unlocksPath(language),
          {},
          true,
          false,
          userId,
        )) as UnlockNotices;
        if (latest.current.userId !== userId || latest.current.quiet) return;
        if (data?.unlocks?.length) {
          tapFeedback();
          setNotice(data);
        }
      } catch {
        /* 서버가 아직 알림을 모르거나 연결이 끊겼다. 다음에 다시 묻는다. */
      }
    },
    [userId, online, language],
  );

  useEffect(() => {
    const leftQuiet = wasQuiet.current && !quiet;
    wasQuiet.current = quiet;
    void check(leftQuiet);
  }, [check, pathname, quiet]);
  useEffect(() => {
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") void check();
    });
    return () => subscription.remove();
  }, [check]);
  useEffect(() => setNotice(null), [userId]);

  if (!notice) return null;
  const close = () => {
    const seen = notice.unlocks.map((item) => item.key);
    setNotice(null);
    request(
      unlocksPath(language),
      { method: "POST", body: JSON.stringify({ seen }) },
      true,
      false,
      userId,
    ).catch(() => undefined);
  };
  return (
    <Modal
      visible
      transparent
      statusBarTranslucent
      animationType="fade"
      supportedOrientations={["portrait", "landscape"]}
      onRequestClose={close}
    >
      <View style={noticeStyles.backdrop}>
        <View
          accessibilityViewIsModal
          style={[noticeStyles.card, { width: Math.min(width - 32, 420) }]}
        >
          <Text accessibilityRole="header" style={noticeStyles.title}>
            {notice.labels.title}
          </Text>
          <View
            style={{
              height: Math.min(
                notice.unlocks.length * NOTICE_ROW_HEIGHT,
                height * 0.5,
              ),
            }}
          >
            <SwatchView html={noticeHtml(notice.unlocks)} />
          </View>
          <View style={noticeStyles.actions}>
            <Button label={notice.labels.close} onPress={close} />
            <Button
              label={notice.labels.customize}
              variant="primary"
              onPress={() => {
                close();
                router.push("/profile" as Href);
              }}
            />
          </View>
        </View>
      </View>
    </Modal>
  );
}

const noticeStyles = StyleSheet.create({
  backdrop: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(0, 0, 0, 0.6)",
  },
  card: {
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.accent,
    backgroundColor: colors.panel,
  },
  title: { ...type.heading, color: colors.accent },
  actions: {
    flexDirection: "row",
    justifyContent: "flex-end",
    gap: space.sm,
  },
});
