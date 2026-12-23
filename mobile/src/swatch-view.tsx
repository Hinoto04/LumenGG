import React, { forwardRef } from "react";
import type { StyleProp, ViewStyle } from "react-native";
import { WebView } from "react-native-webview";
import { SITE_ORIGIN } from "./battle";

/** 꾸미기 견본 문서(profile-swatches.ts)를 그린다. 그림 주소(/static/…)를 위해 사이트를 기준 주소로 쓰고, 다른 곳으로는 가지 않는다. */
export const SwatchView = forwardRef<
  WebView,
  {
    html: string;
    onMessage?: (raw: string) => void;
    scrollEnabled?: boolean;
    style?: StyleProp<ViewStyle>;
  }
>(function SwatchView({ html, onMessage, scrollEnabled = true, style }, ref) {
  return (
    <WebView
      ref={ref}
      source={{ html, baseUrl: `${SITE_ORIGIN}/` }}
      originWhitelist={[SITE_ORIGIN, "about:*"]}
      onShouldStartLoadWithRequest={(request) =>
        request.url === `${SITE_ORIGIN}/` || request.url.startsWith("about:")
      }
      onMessage={(event) => onMessage?.(event.nativeEvent.data)}
      setSupportMultipleWindows={false}
      scrollEnabled={scrollEnabled}
      showsVerticalScrollIndicator={false}
      overScrollMode="never"
      bounces={false}
      style={[{ flex: 1, backgroundColor: "transparent" }, style]}
    />
  );
});
