import React, { useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { router, Stack } from "expo-router";
import { request } from "../src/api";
import { CharacterAvatar } from "../src/character-picker";
import { localized } from "../src/core";
import { userMessage } from "../src/errors";
import { useApp } from "../src/provider";
import { tournamentStatus } from "../src/tournaments";
import {
  Button,
  Chip,
  ListRow,
  ListSection,
  Notice,
  Skeleton,
  colors,
  radius,
  space,
  styles,
} from "../src/ui";

interface Stats {
  tag: string;
  summary: Record<
    | "tournament_count"
    | "finished_tournament_count"
    | "participant_count"
    | "round_count"
    | "reported_match_count"
    | "submitted_deck_count",
    number
  >;
  statuses: { label: string; count: number }[];
  formats: { label: string; count: number }[];
  tags: { name: string; count: number }[];
  characters: {
    character_id: number;
    name: string;
    decks: number;
    players: number;
    tournaments: number;
  }[];
  tournaments: {
    id: number;
    name: string;
    status: string;
    event_date: string;
  }[];
}

const SUMMARY: [keyof Stats["summary"], string][] = [
  ["tournament_count", "대회"],
  ["finished_tournament_count", "종료 대회"],
  ["participant_count", "참가자"],
  ["round_count", "라운드"],
  ["reported_match_count", "보고된 매치"],
  ["submitted_deck_count", "제출 덱"],
];

/** 대회 통계(웹의 대회 통계·태그별 통계). 태그를 고르면 그 태그가 붙은 대회만 모아 본다. */
export default function TournamentStats() {
  const { catalog, user, online, language, t } = useApp();
  const [tag, setTag] = useState("");
  const [loaded, setLoaded] = useState<{ key: string; data: Stats } | null>(
    null,
  );
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState(0);
  const key = `${tag}:${user?.id ?? ""}`;
  useEffect(() => {
    let live = true;
    setMessage("");
    request(
      "/tournaments/stats" + (tag ? `?tag=${encodeURIComponent(tag)}` : ""),
      {},
      !!user,
    )
      .then((data: Stats) => live && setLoaded({ key, data }))
      .catch((error) => live && setMessage(userMessage(error)));
    return () => {
      live = false;
    };
  }, [key, online, attempt]);
  const data = loaded?.key === key ? loaded.data : null;
  const most = Math.max(1, ...(data?.characters.map((row) => row.decks) ?? []));
  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={{
        width: "100%",
        maxWidth: 760,
        alignSelf: "center",
        paddingBottom: 48,
      }}
    >
      <Stack.Screen options={{ title: tag ? "#" + tag : t("대회 통계") }} />
      {!!tag && (
        <Button
          label="모든 대회"
          icon="arrow-back"
          size="sm"
          onPress={() => setTag("")}
        />
      )}
      <Notice text={message} />
      {!!message && (
        <Button
          label="다시 시도"
          icon="refresh"
          size="sm"
          onPress={() => setAttempt((value) => value + 1)}
        />
      )}
      {!data && !message && <Skeleton height={220} rounded={radius.lg} />}
      {data && (
        <>
          <View style={statStyles.grid}>
            {SUMMARY.map(([field, label]) => (
              <View key={field} style={statStyles.cell}>
                <Text style={statStyles.number}>
                  {data.summary[field].toLocaleString()}
                </Text>
                <Text style={styles.muted}>{t(label)}</Text>
              </View>
            ))}
          </View>
          <Text style={[styles.muted, { marginTop: space.sm }]}>
            {[...data.statuses, ...data.formats]
              .map((row) => `${t(row.label)} ${row.count}`)
              .join(" · ")}
          </Text>

          {data.tags.length > 0 && (
            <>
              <Text style={statStyles.heading}>{t("태그별 통계")}</Text>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                {data.tags.map((row) => (
                  <Chip
                    key={row.name}
                    label={`#${row.name} ${row.count}`}
                    selected={row.name === tag}
                    onPress={() => setTag(row.name === tag ? "" : row.name)}
                  />
                ))}
              </View>
            </>
          )}

          <Text style={statStyles.heading}>{t("캐릭터 분포")}</Text>
          <Text style={[styles.muted, { marginBottom: space.sm }]}>
            {t("종료된 대회의 제출 덱을 기준으로 집계합니다.")}
          </Text>
          {!data.characters.length && (
            <Notice text="종료된 대회에서 확인 가능한 제출 덱이 없습니다." />
          )}
          {data.characters.map((row) => {
            const character = catalog?.characters.find(
              (item) => item.id === row.character_id,
            );
            return (
              <View key={row.character_id} style={statStyles.row}>
                <CharacterAvatar character={character} size={32} />
                <View style={{ flex: 1, gap: 4 }}>
                  <View style={{ flexDirection: "row", gap: space.sm }}>
                    <Text
                      style={[styles.text, { flex: 1, fontWeight: "700" }]}
                      numberOfLines={1}
                    >
                      {character ? localized(character, language) : row.name}
                    </Text>
                    <Text style={styles.muted}>
                      {t("덱")} {row.decks} · {t("참가자")} {row.players} ·{" "}
                      {t("대회")} {row.tournaments}
                    </Text>
                  </View>
                  <View style={statStyles.track}>
                    <View
                      style={[
                        statStyles.fill,
                        { width: `${(row.decks / most) * 100}%` },
                      ]}
                    />
                  </View>
                </View>
              </View>
            );
          })}

          {data.tournaments.length > 0 && (
            <View style={{ marginTop: space.xl }}>
              <ListSection title="대회">
                {data.tournaments.map((row) => (
                  <ListRow
                    key={row.id}
                    icon="trophy-outline"
                    title={row.name}
                    subtitle={`${t(tournamentStatus[row.status] || row.status)} · ${new Date(row.event_date).toLocaleDateString(language)}`}
                    onPress={() =>
                      router.push({
                        pathname: "/tournament/[id]",
                        params: { id: String(row.id) },
                      })
                    }
                  />
                ))}
              </ListSection>
            </View>
          )}
        </>
      )}
    </ScrollView>
  );
}

const statStyles = StyleSheet.create({
  grid: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  cell: {
    flexGrow: 1,
    flexBasis: "30%",
    alignItems: "center",
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.panel,
  },
  number: { color: colors.accent, fontSize: 20, fontWeight: "800" },
  heading: {
    color: colors.muted,
    fontSize: 13,
    fontWeight: "700",
    marginTop: space.xl,
    marginBottom: space.sm,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingVertical: space.sm,
  },
  track: {
    height: 6,
    borderRadius: radius.pill,
    backgroundColor: colors.surface2,
    overflow: "hidden",
  },
  fill: { height: "100%", backgroundColor: colors.accent },
});
