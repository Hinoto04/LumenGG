import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Linking, View } from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { WebView } from "react-native-webview";
import { SITE_ORIGIN } from "../src/battle";
import { classifyRulesNavigation, rulesUrl } from "../src/encyclopedia-model";
import { useApp } from "../src/provider";
import { EmptyState, colors, styles } from "../src/ui";

// 앱이 머리글과 뒤로 가기를 대신하므로 사이트의 머리글·바닥글은 감춘다.
// 부드러운 스크롤은 긴 룰북에서 조항까지 한참 미끄러지므로 끄고, 그림까지 받은 뒤 그 조항에 다시 맞춘다.
const PREPARE_PAGE = `(function () {
  if (!document.getElementById("app-rules-style")) {
    var style = document.createElement("style");
    style.id = "app-rules-style";
    style.textContent = ".v2-header, .v2-footer { display: none !important; } html { scroll-behavior: auto !important; }";
    (document.head || document.documentElement).appendChild(style);
  }
  function align() {
    var target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (target) target.scrollIntoView({ behavior: "instant", block: "start" });
  }
  if (document.readyState === "complete") align();
  else window.addEventListener("load", align, { once: true });
})(); true;`;

/** 룰북: 도해와 규칙 실험실이 있는 사이트의 룰북(/rules/)을 WebView로 연다. path로 조항을 바로 연다. */
export default function Rules() {
  const { path } = useLocalSearchParams<{ path?: string }>();
  const { language } = useApp();
  const web = useRef<WebView>(null);
  const canGoBack = useRef(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  // 안드로이드 뒤로 가기: 룰북 안에서 먼저 돌아가고, 더 갈 곳이 없으면 화면을 닫는다.
  useEffect(() => {
    const subscription = BackHandler.addEventListener(
      "hardwareBackPress",
      () => {
        if (canGoBack.current) web.current?.goBack();
        else if (router.canGoBack()) router.back();
        else router.replace("/");
        return true;
      },
    );
    return () => subscription.remove();
  }, []);

  if (failed)
    return (
      <View style={styles.screen}>
        <EmptyState
          icon="cloud-offline-outline"
          title="룰북을 불러오지 못했습니다."
          action={{
            label: "다시 시도",
            icon: "refresh",
            onPress: () => {
              setLoading(true);
              setFailed(false);
            },
          }}
        />
      </View>
    );
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <WebView
        ref={web}
        source={{ uri: rulesUrl(path, language, SITE_ORIGIN) }}
        originWhitelist={["*"]}
        domStorageEnabled
        setSupportMultipleWindows={false}
        injectedJavaScript={PREPARE_PAGE}
        onLoadEnd={() => setLoading(false)}
        onError={() => setFailed(true)}
        onHttpError={(event) => {
          // 룰북 문서 자체가 실패했을 때만(그림 하나가 없는 것은 넘어간다)
          if (event.nativeEvent.url.startsWith(`${SITE_ORIGIN}/rules/`))
            setFailed(true);
        }}
        onRenderProcessGone={() => setFailed(true)}
        onNavigationStateChange={(state) => {
          canGoBack.current = state.canGoBack;
        }}
        onShouldStartLoadWithRequest={(request) => {
          if (request.isTopFrame === false) return true;
          const target = classifyRulesNavigation(request.url, SITE_ORIGIN);
          if (target.kind === "allow") return true;
          if (target.kind === "app") router.push(target.href as Href);
          else if (/^(https?|mailto):/.test(request.url))
            void Linking.openURL(request.url);
          return false;
        }}
        style={{ flex: 1, backgroundColor: colors.bg }}
      />
      {loading && (
        <View
          pointerEvents="none"
          style={{
            position: "absolute",
            inset: 0,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: colors.bg,
          }}
        >
          <ActivityIndicator color={colors.accent} />
        </View>
      )}
    </View>
  );
}
