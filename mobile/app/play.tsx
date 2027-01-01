import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Linking, Pressable, Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { WebView } from "react-native-webview";
import { ApiError, request as apiRequest } from "../src/api";
import { SITE_ORIGIN } from "../src/battle";
import { classifyNavigation } from "../src/battle-nav";
import { playImage } from "../src/catalog";
import { playImageReplyScript, playImageRequest } from "../src/play-images";
import { bridgeReplyScript, bridgeRequest, bridgeSetupScript } from "../src/play-bridge";
import { useApp } from "../src/provider";
import { colors, styles } from "../src/ui";

/**
 * 대전 화면: 사이트의 게임 클라이언트(/battlelog/play/)를 WebView로 연다.
 * 좌석 토큰이 주소에 들어 있으므로 WebView에 로그인 정보를 넘기지 않는다.
 * 카드 그림은 기기에 저장된 것을 건네 데이터를 아낀다(src/play-images.ts).
 * 콤보 루트·리플레이 저장처럼 계정이 필요한 요청은 앱이 대신 보낸다(src/play-bridge.ts).
 */
export default function Play() {
  const { url } = useLocalSearchParams<{ url?: string }>();
  const web = useRef<WebView>(null);
  const canGoBack = useRef(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const { language, user, catalog } = useApp();
  const allowed = typeof url === "string" && classifyNavigation(url, SITE_ORIGIN) === "allow" ? url : null;
  // 대전 화면은 앱 언어로 연다. 웹은 ?lang=을 세션에 담아 이어지는 요청도 같은 언어로 답한다.
  const target = allowed ? withLanguage(allowed, language) : null;

  const answerPage = async (raw: string, pageUrl: string) => {
    const wanted = playImageRequest(raw, pageUrl, SITE_ORIGIN);
    if (wanted) {
      const data = await playImage(catalog, wanted).catch(() => null);
      web.current?.injectJavaScript(playImageReplyScript(wanted.id, data));
      return;
    }
    const call = bridgeRequest(raw, pageUrl, SITE_ORIGIN);
    if (!call) return;
    let status = 200;
    let data: unknown = null;
    try {
      data = await apiRequest(call.path, call.init);
    } catch (error) {
      // 서버까지 가지 못했으면 0
      status = error instanceof ApiError ? error.status : 0;
      data = error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail : null;
    }
    web.current?.injectJavaScript(bridgeReplyScript(call.id, status, data));
  };

  // 안드로이드 뒤로 가기: WebView 안에서 먼저 돌아가고, 더 갈 곳이 없으면 화면을 닫는다.
  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      if (canGoBack.current) {
        web.current?.goBack();
        return true;
      }
      return false;
    });
    return () => subscription.remove();
  }, []);

  if (!target) {
    return (
      <SafeAreaView style={styles.screen}>
        <Text style={styles.text}>대전 주소가 올바르지 않습니다.</Text>
      </SafeAreaView>
    );
  }

  return (
    // 가로 화면에서는 안드로이드 탐색 버튼·카메라 구멍이 왼쪽이나 오른쪽에 온다.
    // 좌우 안전 영역도 비워야 오른쪽 위 메뉴와 오른쪽 아래 창 토글이 가려지지 않는다.
    <SafeAreaView edges={["top", "bottom", "left", "right"]} style={{ flex: 1, backgroundColor: "#111111" }}>
      {failed ? (
        <View style={[styles.screen, { justifyContent: "center", alignItems: "center", gap: 12 }]}>
          <Text style={styles.text}>대전 화면을 불러오지 못했습니다.</Text>
          <Pressable
            accessibilityRole="button"
            onPress={() => {
              setFailed(false);
              setLoading(true);
              web.current?.reload();
            }}
            style={styles.button}
          >
            <Text style={styles.buttonText}>다시 시도</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={() => router.back()} style={styles.button}>
            <Text style={styles.buttonText}>돌아가기</Text>
          </Pressable>
        </View>
      ) : (
        <WebView
          ref={web}
          source={{ uri: target }}
          originWhitelist={[SITE_ORIGIN]}
          javaScriptEnabled
          injectedJavaScriptBeforeContentLoaded={bridgeSetupScript(!!user)}
          onMessage={(event) => void answerPage(event.nativeEvent.data, event.nativeEvent.url)}
          domStorageEnabled
          sharedCookiesEnabled
          // 효과음(Web Audio): 안드로이드 WebView는 기본으로 사용자 제스처 없이는 오디오를 막고,
          // iOS는 인라인 재생을 허용해야 오디오 세션이 열린다.
          mediaPlaybackRequiresUserAction={false}
          allowsInlineMediaPlayback
          allowsBackForwardNavigationGestures={false}
          setSupportMultipleWindows={false}
          overScrollMode="never"
          bounces={false}
          onLoadEnd={() => setLoading(false)}
          onError={() => setFailed(true)}
          onHttpError={(event) => {
            if (event.nativeEvent.statusCode >= 500) setFailed(true);
          }}
          onRenderProcessGone={() => setFailed(true)}
          onNavigationStateChange={(state) => {
            canGoBack.current = state.canGoBack;
          }}
          onShouldStartLoadWithRequest={(request) => {
            const kind = classifyNavigation(request.url, SITE_ORIGIN);
            if (kind === "allow") return true;
            if (kind === "close") router.back();
            else void Linking.openURL(request.url);
            return false;
          }}
          style={{ flex: 1, backgroundColor: "#111111" }}
        />
      )}
      {loading && !failed && (
        <View
          pointerEvents="none"
          style={{ position: "absolute", inset: 0, alignItems: "center", justifyContent: "center" }}
        >
          <ActivityIndicator color={colors.accent} />
        </View>
      )}
    </SafeAreaView>
  );
}

function withLanguage(url: string, language: string): string {
  try {
    const parsed = new URL(url);
    parsed.searchParams.set("lang", language);
    return parsed.toString();
  } catch {
    return url;
  }
}
