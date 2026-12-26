import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Linking, View } from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { WebView } from "react-native-webview";
import { SITE_ORIGIN } from "../src/battle";
import {
  classifyRulesNavigation,
  rulesFailureCode,
  rulesRetryDelay,
  rulesUrl,
  type RulesFailure,
} from "../src/encyclopedia-model";
import { useApp } from "../src/provider";
import { EmptyState, Notice, colors, styles } from "../src/ui";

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
  // 룰북이 실제로 그려졌을 때만 알린다(오류 화면에도 이 스크립트가 들어갈 수 있다).
  if (document.querySelector(".v2-content")) window.ReactNativeWebView.postMessage("rules-ready");
})(); true;`;

/** 룰북: 도해와 규칙 실험실이 있는 사이트의 룰북(/rules/)을 WebView로 연다. path로 조항을 바로 연다. */
export default function Rules() {
  const { path } = useLocalSearchParams<{ path?: string }>();
  const { language, online } = useApp();
  const web = useRef<WebView>(null);
  const canGoBack = useRef(false);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<RulesFailure | null>(null);
  // 다시 시도할 때마다 WebView를 새로 만든다(프로세스가 죽은 WebView는 되살릴 수 없다). 보던 문서에서 잇는다.
  const [page, setPage] = useState(() => ({
    key: 0,
    uri: rulesUrl(path, language, SITE_ORIGIN),
  }));
  const current = useRef(page.uri);
  const attempts = useRef(0);
  const retryTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const reload = () => {
    if (retryTimer.current) clearTimeout(retryTimer.current);
    retryTimer.current = null;
    canGoBack.current = false;
    setLoading(true);
    setFailure(null);
    setPage((value) => ({ key: value.key + 1, uri: current.current }));
  };
  const fail = (next: RulesFailure) => {
    // 한 번의 실패가 여러 신호로 올 수 있으므로 기다리는 동안에는 더 세지 않는다.
    if (retryTimer.current) return;
    attempts.current += 1;
    const delay = rulesRetryDelay(next, attempts.current);
    console.warn(
      "rulebook",
      rulesFailureCode(next),
      "attempt",
      attempts.current,
    );
    if (delay === null) {
      setFailure(next);
      return;
    }
    setLoading(true);
    retryTimer.current = setTimeout(reload, delay);
  };
  const retry = () => {
    attempts.current = 0;
    reload();
  };
  useEffect(
    () => () => {
      if (retryTimer.current) clearTimeout(retryTimer.current);
    },
    [],
  );
  // 끊겼던 인터넷이 돌아오면 바로 다시 연다.
  useEffect(() => {
    if (online && failure) retry();
  }, [online]);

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

  if (failure)
    return (
      <View style={styles.screen}>
        <EmptyState
          icon="cloud-offline-outline"
          title="룰북을 불러오지 못했습니다."
          action={{
            label: "다시 시도",
            icon: "refresh",
            onPress: retry,
          }}
        />
        <Notice text={rulesFailureCode(failure)} />
      </View>
    );
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <WebView
        key={page.key}
        ref={web}
        source={{ uri: page.uri }}
        originWhitelist={["*"]}
        domStorageEnabled
        setSupportMultipleWindows={false}
        injectedJavaScript={PREPARE_PAGE}
        onMessage={(event) => {
          if (event.nativeEvent.data !== "rules-ready") return;
          attempts.current = 0;
          setLoading(false);
        }}
        onLoadEnd={() => {
          if (!retryTimer.current) setLoading(false);
        }}
        onError={({ nativeEvent }) =>
          fail({
            kind: "network",
            code: nativeEvent.code,
            description: nativeEvent.description,
          })
        }
        onHttpError={({ nativeEvent }) => {
          // 룰북 문서 자체가 실패했을 때만(그림 하나가 없는 것은 넘어간다)
          if (nativeEvent.url.startsWith(`${SITE_ORIGIN}/rules/`))
            fail({ kind: "http", status: nativeEvent.statusCode });
        }}
        onRenderProcessGone={({ nativeEvent }) =>
          fail({ kind: "process", crashed: nativeEvent.didCrash })
        }
        onContentProcessDidTerminate={() =>
          fail({ kind: "process", crashed: false })
        }
        onNavigationStateChange={(state) => {
          canGoBack.current = state.canGoBack;
          if (
            state.url !== "about:blank" &&
            classifyRulesNavigation(state.url, SITE_ORIGIN).kind === "allow"
          )
            current.current = state.url;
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
