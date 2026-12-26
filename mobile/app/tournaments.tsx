import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router, type Href } from "expo-router";
import { useApp } from "../src/provider";
import {
  browseTournaments,
  findByJoinCode,
  useTournamentResource,
  tournamentStatus,
  type TournamentSummary,
} from "../src/tournaments";
import {
  formatLabels,
  participantText,
  type TournamentListItem,
} from "../src/tournament-model";
import { userMessage } from "../src/errors";
import {
  Badge,
  Button,
  Chip,
  EmptyState,
  Icon,
  Input,
  Notice,
  SearchInput,
  Segmented,
  Skeleton,
  colors,
  radius,
  space,
  styles,
} from "../src/ui";
import { PageRules } from "../src/site-info";
import { InfoLine, statusTone } from "../src/tournament-ui";
import { cellStyle, listColumns, useScreen } from "../src/layout";

type Scope = "mine" | "all" | "operating";
const STATUS_FILTERS = ["", "registration", "running", "finished"];

function openTournament(id: number) {
  router.push({ pathname: "/tournament/[id]", params: { id: String(id) } });
}

export default function Tournaments() {
  const { user } = useApp();
  const [scope, setScope] = useState<Scope>(user ? "mine" : "all");
  useEffect(() => {
    if (!user && scope !== "all") setScope("all");
  }, [user, scope]);
  return (
    <View style={[styles.screen, { paddingBottom: 0 }]}>
      <Segmented
        values={[
          { key: "mine", label: "참가한 대회", icon: "person-outline" },
          { key: "all", label: "전체 대회", icon: "trophy-outline" },
          { key: "operating", label: "운영", icon: "construct-outline" },
        ]}
        value={scope}
        onChange={(value) => {
          if (!user && value !== "all") {
            router.push("/settings");
            return;
          }
          setScope(value as Scope);
        }}
      />
      {scope === "mine" ? <MyTournaments /> : <Browse scope={scope} />}
    </View>
  );
}

/** 참가한 대회(예전 앱과 같은 목록). */
function MyTournaments() {
  const { language } = useApp();
  const { width } = useScreen();
  const listCols = listColumns(width);
  const { data, busy, message, refresh } = useTournamentResource<{
    tournaments: TournamentSummary[];
  }>("/tournaments");
  return (
    <>
      <Notice text={message} />
      <FlatList
        key={"columns-" + listCols}
        numColumns={listCols}
        columnWrapperStyle={listCols > 1 ? { gap: 12 } : undefined}
        data={data?.tournaments || []}
        keyExtractor={(d) => String(d.id)}
        contentContainerStyle={{ paddingBottom: 32 }}
        refreshControl={
          <RefreshControl
            refreshing={busy && !!data}
            onRefresh={refresh}
            tintColor={colors.accent}
            colors={[colors.accent]}
            progressBackgroundColor={colors.panel}
          />
        }
        ListEmptyComponent={
          busy ? (
            <View style={{ gap: space.md }}>
              {[0, 1].map((n) => (
                <Skeleton key={n} height={120} rounded={radius.lg} />
              ))}
            </View>
          ) : (
            <EmptyState
              icon="trophy-outline"
              title="참가한 대회가 없습니다."
              action={{ label: "새로고침", icon: "refresh", onPress: refresh }}
            />
          )
        }
        renderItem={({ item: d }) => (
          <TournamentCard
            width={width}
            columns={listCols}
            id={d.id}
            name={d.name}
            status={d.status}
            badges={d.dropped ? [{ label: "중도 탈락", tone: "danger" }] : []}
            lines={[
              {
                icon: "calendar-outline",
                text: new Date(d.event_date).toLocaleString(language),
              },
              ...(d.venue
                ? [{ icon: "location-outline" as const, text: d.venue }]
                : []),
              { icon: "person-outline", text: d.participant_name },
            ]}
          />
        )}
      />
    </>
  );
}

/** 전체 대회(웹 대회 목록과 같은 범위) 또는 내가 운영하는 대회. */
function Browse({ scope }: { scope: "all" | "operating" }) {
  const { user, online, language, t } = useApp();
  const { width } = useScreen();
  const listCols = listColumns(width);
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<TournamentListItem[] | null>(null);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [code, setCode] = useState("");
  const [finding, setFinding] = useState(false);
  const ticket = useRef(0);
  const signedIn = !!user;
  const load = useCallback(
    async (next: number) => {
      const mine = ++ticket.current;
      setBusy(true);
      setMessage("");
      try {
        const data = await browseTournaments(
          scope === "operating" ? "operating" : "",
          status,
          next,
          signedIn,
          query,
        );
        if (mine !== ticket.current) return;
        setRows((current) =>
          next === 1
            ? data.tournaments
            : [...(current || []), ...data.tournaments],
        );
        setPage(data.page);
        setHasNext(data.has_next);
      } catch (err) {
        if (mine === ticket.current) {
          setMessage(userMessage(err));
          if (next === 1) setRows([]);
        }
      } finally {
        if (mine === ticket.current) setBusy(false);
      }
    },
    [scope, status, signedIn, query],
  );
  useEffect(() => {
    setRows(null);
    const timer = setTimeout(() => void load(1), query ? 350 : 0);
    return () => clearTimeout(timer);
  }, [load, query]);

  const find = async () => {
    if (!code.trim() || finding) return;
    setFinding(true);
    setMessage("");
    try {
      const found = await findByJoinCode(code, signedIn);
      router.push({
        pathname: "/tournament/[id]",
        params: { id: String(found.id), code: found.join_code },
      });
      setCode("");
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setFinding(false);
    }
  };

  const header = (
    <View style={{ gap: space.xs, marginBottom: space.sm }}>
      {scope === "all" && (
        <View style={browseStyles.codeRow}>
          <View style={{ flex: 1 }}>
            <Input
              accessibilityLabel={t("참가 코드")}
              placeholder={t("참가 코드로 비공개 대회 찾기")}
              autoCapitalize="characters"
              autoCorrect={false}
              value={code}
              onChangeText={setCode}
              onSubmitEditing={find}
              returnKeyType="search"
            />
          </View>
          <Button
            label="찾기"
            icon="key-outline"
            loading={finding}
            disabled={!online || !code.trim()}
            onPress={find}
          />
        </View>
      )}
      <SearchInput
        value={query}
        onChangeText={setQuery}
        placeholder="대회 이름 검색"
      />
      {scope === "all" && (
        <>
          <Button
            label="대회 통계"
            icon="bar-chart-outline"
            size="sm"
            onPress={() => router.push("/tournament-stats" as Href)}
          />
          <PageRules page="tournament_list" />
        </>
      )}
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={{ gap: space.xs }}
      >
        {STATUS_FILTERS.map((value) => (
          <Chip
            key={value || "all"}
            label={value ? tournamentStatus[value] || value : "전체"}
            selected={status === value}
            onPress={() => setStatus(value)}
          />
        ))}
      </ScrollView>
      <Notice text={message} />
    </View>
  );
  return (
    <FlatList
      key={scope + "-columns-" + listCols}
      numColumns={listCols}
      columnWrapperStyle={listCols > 1 ? { gap: 12 } : undefined}
      data={rows || []}
      keyExtractor={(d) => String(d.id)}
      contentContainerStyle={{ paddingBottom: 32 }}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={header}
      refreshControl={
        <RefreshControl
          refreshing={busy && !!rows}
          onRefresh={() => void load(1)}
          tintColor={colors.accent}
          colors={[colors.accent]}
          progressBackgroundColor={colors.panel}
        />
      }
      onEndReachedThreshold={0.4}
      onEndReached={() => {
        if (hasNext && !busy) void load(page + 1);
      }}
      ListFooterComponent={
        busy && rows?.length ? (
          <ActivityIndicator
            color={colors.accent}
            style={{ marginVertical: space.md }}
          />
        ) : null
      }
      ListEmptyComponent={
        rows === null ? (
          <View style={{ gap: space.md }}>
            {[0, 1].map((n) => (
              <Skeleton key={n} height={120} rounded={radius.lg} />
            ))}
          </View>
        ) : (
          <EmptyState
            icon="trophy-outline"
            title={
              scope === "operating"
                ? "운영하는 대회가 없습니다."
                : "찾은 대회가 없습니다."
            }
            action={{
              label: "새로고침",
              icon: "refresh",
              onPress: () => void load(1),
            }}
          />
        )
      }
      renderItem={({ item: d }) => (
        <TournamentCard
          width={width}
          columns={listCols}
          id={d.id}
          name={d.name}
          status={d.status}
          badges={[
            ...(d.play_mode === "online"
              ? [{ label: "온라인", tone: "accent" as const }]
              : []),
            ...(d.joined
              ? [{ label: "참가 중", tone: "success" as const }]
              : []),
            ...(d.is_operator
              ? [{ label: "운영", tone: "neutral" as const }]
              : []),
            ...(d.visibility === "unlisted"
              ? [{ label: "일부 공개", tone: "neutral" as const }]
              : []),
          ]}
          lines={[
            {
              icon: "calendar-outline",
              text: new Date(d.event_date).toLocaleString(language),
            },
            ...(d.venue
              ? [{ icon: "location-outline" as const, text: d.venue }]
              : []),
            {
              icon: "people-outline",
              text: [
                t(formatLabels[d.format] || d.format),
                participantText(d.participant_count, d.max_players),
              ]
                .filter(Boolean)
                .join(" · "),
            },
            { icon: "person-circle-outline", text: d.organizer },
          ]}
        />
      )}
    />
  );
}

function TournamentCard({
  width,
  columns,
  id,
  name,
  status,
  badges,
  lines,
}: {
  width: number;
  columns: number;
  id: number;
  name: string;
  status: string;
  badges: {
    label: string;
    tone: "accent" | "success" | "neutral" | "danger";
  }[];
  lines: {
    icon: React.ComponentProps<typeof InfoLine>["icon"];
    text: string;
  }[];
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={name}
      onPress={() => openTournament(id)}
      style={({ pressed }) => [
        listStyles.item,
        cellStyle(width, columns),
        status === "running" && listStyles.running,
        pressed && { backgroundColor: colors.surface2 },
      ]}
    >
      <View style={listStyles.badges}>
        <Badge
          label={tournamentStatus[status] || status}
          tone={statusTone(status)}
        />
        {badges.map((badge) => (
          <Badge key={badge.label} label={badge.label} tone={badge.tone} />
        ))}
      </View>
      <Text style={listStyles.name} numberOfLines={2}>
        {name}
      </Text>
      {lines.map((line, index) => (
        <InfoLine key={index} icon={line.icon} text={line.text} />
      ))}
      <View style={listStyles.chevron}>
        <Icon name="chevron-forward" size={18} color={colors.subtle} />
      </View>
    </Pressable>
  );
}

const browseStyles = StyleSheet.create({
  codeRow: { flexDirection: "row", alignItems: "flex-start", gap: space.sm },
});

const listStyles = StyleSheet.create({
  item: {
    padding: space.lg,
    paddingRight: 40,
    gap: 6,
    marginBottom: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.panel,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
  },
  running: { borderColor: colors.accent },
  badges: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  name: {
    color: colors.text,
    fontSize: 18,
    fontWeight: "700",
    marginBottom: 2,
  },
  chevron: {
    position: "absolute",
    right: space.md,
    top: 0,
    bottom: 0,
    justifyContent: "center",
  },
});
