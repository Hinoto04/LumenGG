/**
 * 서버에서만 알 수 있는 부가 정보(관련 규칙, 채용률). 서버: mobile_api/encyclopedia.py
 * 본문은 오프라인 카탈로그로 보이므로, 받지 못하면 오류를 띄우지 않고 그 구역만 숨긴다.
 */
import React, { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { router, type Href } from "expo-router";
import { request } from "./api";
import { useApp } from "./provider";
import { ruleLabPath, type RuleLink } from "./encyclopedia-model";
import { Icon, colors, radius, space, styles } from "./ui";

interface RuleInfo {
  rules: RuleLink[];
  lab_tab?: string;
}
interface CardInfo extends RuleInfo {
  adoption: { rate: number; scope: string; adopted: number; total: number };
}

// 앱을 켜 둔 동안만 기억한다. 규칙과 채용률은 서버에서 바뀔 수 있다.
const cache = new Map<string, unknown>();

function useSiteInfo<T>(path: string): T | null {
  const { language, online } = useApp();
  const key = `${path}?language=${language}`;
  const [loaded, setLoaded] = useState<{ key: string; data: T } | null>(null);
  useEffect(() => {
    if (cache.has(key) || !online) return;
    let live = true;
    request(key, {}, false)
      .then((data: T) => {
        cache.set(key, data);
        if (live) setLoaded({ key, data });
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [key, online]);
  return (
    (cache.get(key) as T | undefined) ??
    (loaded?.key === key ? loaded.data : null)
  );
}

export function openRules(path?: string) {
  router.push({
    pathname: "/rules",
    params: path ? { path } : {},
  } as unknown as Href);
}

/** 관련 규칙 칩. 누르면 룰북의 그 조항을 연다. */
function RuleChips({ info }: { info: RuleInfo | null }) {
  const { t } = useApp();
  if (!info?.rules.length) return null;
  return (
    <View style={ruleStyles.box}>
      <Text style={ruleStyles.title}>{t("관련 규칙")}</Text>
      <View style={ruleStyles.chips}>
        {info.rules.map((rule) => (
          <Pressable
            key={rule.href + rule.label}
            accessibilityRole="link"
            accessibilityLabel={`${rule.book_label} ${rule.label}`}
            accessibilityHint={rule.summary || undefined}
            onPress={() => openRules(rule.href)}
            style={({ pressed }) => [
              ruleStyles.chip,
              pressed && { backgroundColor: colors.surface2 },
            ]}
          >
            <Text style={ruleStyles.book}>{rule.book_label}</Text>
            <Text style={ruleStyles.label} numberOfLines={2}>
              {rule.label}
            </Text>
          </Pressable>
        ))}
        {!!info.lab_tab && (
          <Pressable
            accessibilityRole="link"
            onPress={() => openRules(ruleLabPath(info.lab_tab!))}
            style={({ pressed }) => [
              ruleStyles.chip,
              pressed && { backgroundColor: colors.surface2 },
            ]}
          >
            <Icon name="flask-outline" size={14} color={colors.accent} />
            <Text style={ruleStyles.label}>{t("규칙 실험실")}</Text>
          </Pressable>
        )}
      </View>
    </View>
  );
}

/** 화면별 규칙 링크(웹의 관련 규칙 막대와 같은 목록). */
export function PageRules({
  page,
}: {
  page:
    | "deck"
    | "regulations"
    | "tournament_list"
    | "tournament_detail"
    | "simulator";
}) {
  return <RuleChips info={useSiteInfo<RuleInfo>(`/rule-links/${page}`)} />;
}

export function QnaRules({ id }: { id: number }) {
  return <RuleChips info={useSiteInfo<RuleInfo>(`/qna/${id}/info`)} />;
}

/** 카드 상세의 채용률과 관련 규칙. */
export function CardOnlineInfo({ id }: { id: number }) {
  const { t } = useApp();
  const info = useSiteInfo<CardInfo>(`/cards/${id}/info`);
  if (!info) return null;
  return (
    <>
      {info.adoption.total > 0 && (
        <View style={[styles.panel, ruleStyles.adoption]}>
          <Icon name="pie-chart-outline" size={18} color={colors.accent} />
          <Text style={[styles.text, { flex: 1 }]}>
            {t("채용률")} · {info.adoption.scope}
          </Text>
          <Text style={styles.muted}>
            {info.adoption.adopted}/{info.adoption.total}
          </Text>
          <Text style={ruleStyles.rate}>{info.adoption.rate}%</Text>
        </View>
      )}
      <RuleChips info={info} />
    </>
  );
}

const ruleStyles = StyleSheet.create({
  box: { marginVertical: space.sm, gap: space.xs },
  title: { color: colors.muted, fontSize: 13, fontWeight: "700" },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: space.xs },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    maxWidth: "100%",
    minHeight: 36,
    paddingHorizontal: space.md,
    paddingVertical: 6,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.panel,
  },
  book: { color: colors.accent, fontSize: 12, fontWeight: "800" },
  label: { color: colors.text, fontSize: 13, flexShrink: 1 },
  adoption: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    marginTop: space.md,
  },
  rate: { color: colors.accent, fontSize: 16, fontWeight: "800" },
});
