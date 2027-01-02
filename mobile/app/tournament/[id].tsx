import React, { useEffect, useRef, useState } from "react";
import {
  Alert,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router, Stack, useLocalSearchParams } from "expo-router";
import { useApp } from "../../src/provider";
import { request } from "../../src/api";
import { saveShared } from "../../src/shared";
import { userMessage } from "../../src/errors";
import { useCalculatorEntry } from "../../src/calculator-entry";
import { rememberBattle } from "../../src/battle";
import {
  tournamentAction,
  tournamentStatus,
  useTournamentOverview,
  type TournamentMatch,
} from "../../src/tournaments";
import {
  eliminationLabels,
  formatLabels,
  participantText,
  tiebreakerLabels,
  type OverviewMatch,
  type OverviewRound,
  type TournamentOverview,
} from "../../src/tournament-model";
import {
  TournamentResult,
  type ResultTarget,
} from "../../src/tournament-result";
import {
  JoinSheet,
  OperatorPanel,
  RoundsSection,
  StandingsSection,
  SubmittedDeckVisibility,
  SubmittedDecks,
} from "../../src/tournament-sections";
import { deckDescription } from "../../src/deck-display";
import {
  Badge,
  Button,
  EmptyState,
  ListSection,
  Notice,
  Segmented,
  Skeleton,
  colors,
  radius,
  space,
  styles,
  type,
} from "../../src/ui";
import {
  TournamentAlertsRow,
  alertsSupported,
} from "../../src/tournament-alerts";
import { PageRules } from "../../src/site-info";
import { InfoLine, statusTone } from "../../src/tournament-ui";

type Section = "info" | "standings" | "rounds" | "operator";

export default function TournamentScreen() {
  const {
    id,
    code,
    section: linkedSection,
    enter,
  } = useLocalSearchParams<{
    id: string;
    code?: string;
    /** 알림에서 온 바로 가기: 열 탭, 바로 입장할 내 매치 */
    section?: string;
    enter?: string;
  }>();
  const { user, online, scope, language, t } = useApp();
  const ownerRef = useRef(user?.id);
  ownerRef.current = user?.id;
  const { data, message, busy, refresh, apply } = useTournamentOverview(id);
  const [section, setSection] = useState<Section>("info");
  const [report, setReport] = useState<{
    scope: string;
    match: ResultTarget;
    operator: boolean;
  } | null>(null);
  const [joining, setJoining] = useState(false);
  const [opening, setOpening] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const { chooseUi, entrySheet } = useCalculatorEntry();

  const updated = (next: TournamentOverview, text: string) => {
    apply(next);
    setNotice(text);
    setError("");
  };

  async function open(match: TournamentMatch) {
    if (!user || !online || opening) return;
    const owner = user.id;
    const ui = await chooseUi();
    if (!ui || ownerRef.current !== owner) return;
    setOpening(true);
    setError("");
    try {
      const result = await request(
        `/tournaments/${id}/matches/${match.id}/calculator?language=${language}`,
        { method: "POST" },
        true,
        false,
        owner,
      );
      if (ownerRef.current !== owner) return;
      await saveShared({
        view_token: result.view_token,
        control_token: "",
        tournament: {
          tournament_id: Number(id),
          match_id: match.id,
          user_id: owner,
        },
      });
      if (ownerRef.current === owner)
        router.push({
          pathname: "/calculator",
          params: { tournament: "1", ui },
        });
    } catch (err) {
      setError(userMessage(err));
    } finally {
      setOpening(false);
    }
  }
  // 온라인 대회: 서버가 내 좌석 대전 주소를 주고, 대전 화면(WebView)으로 연다.
  async function enterBattle(match: TournamentMatch) {
    if (!user || !online || opening) return;
    const owner = user.id;
    setOpening(true);
    setError("");
    try {
      const result = await request(
        `/tournaments/${id}/matches/${match.id}/battle`,
        { method: "POST" },
        true,
        false,
        owner,
      );
      if (ownerRef.current !== owner || typeof result?.url !== "string") return;
      await rememberBattle(
        result.url,
        `${data?.name || t("대회")} R${match.round_number} · ${match.table}`,
      );
      router.push({ pathname: "/play", params: { url: result.url } });
    } catch (err) {
      setError(userMessage(err));
    } finally {
      setOpening(false);
    }
  }
  const loaded = !!data;
  // 알림의 바로 가기. 저장해 둔 옛 상세가 먼저 보일 수 있으므로 새 응답에서 그 매치를 찾을 때까지 기다린다.
  useEffect(() => {
    // 꺼진 앱이 알림으로 열리면 첫 화면이 준비되기 전이라 주소를 고칠 수 없다(고치면 앱이 죽는다). 상세를 받은 뒤에 한다.
    if (!linkedSection || !loaded) return;
    if (linkedSection in { info: 1, standings: 1, rounds: 1, operator: 1 })
      setSection(linkedSection as Section);
    router.setParams({ section: undefined });
  }, [linkedSection, loaded]);
  const enterRef = useRef<(match: TournamentMatch) => Promise<void>>(
    async () => {},
  );
  enterRef.current = (match) =>
    match.game_entry_path ? enterBattle(match) : open(match);
  const linkedMatch = enter
    ? data?.my_matches.find((match) => String(match.id) === enter)
    : undefined;
  const canEnter =
    linkedMatch?.round_status === "running" &&
    linkedMatch.status === "pending" &&
    !linkedMatch.is_bye;
  useEffect(() => {
    if (!enter || !linkedMatch || !user || !online) return;
    router.setParams({ enter: undefined });
    setSection("info");
    if (canEnter) void enterRef.current(linkedMatch);
  }, [enter, linkedMatch, canEnter, user, online]);
  // 운영자: 온라인 대회 테이블을 관전한다(대전 화면을 WebView로 연다).
  async function watch(match: OverviewMatch) {
    if (!user || !online || opening) return;
    setOpening(true);
    setError("");
    try {
      const result = await tournamentAction(
        user.id,
        `/tournaments/${id}/matches/${match.id}/watch`,
      );
      if (typeof result?.url === "string")
        router.push({ pathname: "/play", params: { url: result.url } });
    } catch (err) {
      setError(userMessage(err));
    } finally {
      setOpening(false);
    }
  }
  const reportRound = (round: OverviewRound, match: OverviewMatch) => {
    if (!data || !match.players.p2) return;
    setReport({
      scope,
      operator: !!data.operator,
      match: {
        id: match.id,
        tournament_id: data.id,
        round_number: round.number,
        table: match.table,
        set_count: round.set_count,
        stage: round.stage,
        players: match.players as ResultTarget["players"],
        score: match.score,
        winner: match.winner,
      },
    });
  };
  const drop = () => {
    if (!user || !data) return;
    Alert.alert(t("참가 취소"), t("대회 참가를 취소합니다."), [
      { text: t("닫기"), style: "cancel" },
      {
        text: t("참가 취소"),
        style: "destructive",
        onPress: async () => {
          try {
            const result = await tournamentAction(
              user.id,
              `/tournaments/${data.id}/drop`,
            );
            if (result.tournament)
              updated(result.tournament, "대회 참가를 취소했습니다.");
          } catch (err) {
            setError(userMessage(err));
          }
        },
      },
    ]);
  };

  const matchState = (match: TournamentMatch) =>
    match.is_bye
      ? { label: "부전승", tone: "neutral" as const }
      : match.status === "reported"
        ? { label: "결과 제출 완료", tone: "success" as const }
        : match.round_status === "finished"
          ? { label: "라운드 종료", tone: "neutral" as const }
          : { label: "결과 대기", tone: "accent" as const };

  const sections: { key: Section; label: string }[] = data?.legacy
    ? []
    : [
        { key: "info", label: "정보" },
        { key: "standings", label: "순위" },
        { key: "rounds", label: "라운드" },
        ...(data?.operator
          ? [{ key: "operator" as const, label: "운영" }]
          : []),
      ];
  const active: Section = sections.some((item) => item.key === section)
    ? section
    : "info";
  const me = data?.me;
  const joined = !!me && !me.dropped;

  const registrationCard = data &&
    !data.legacy &&
    data.status === "registration" && (
      <View style={[styles.panel, { gap: space.sm, marginTop: space.md }]}>
        <Text style={[styles.text, { fontWeight: "800" }]}>
          {t(joined ? "참가 신청 완료" : "참가 접수 중")}
        </Text>
        <Text style={styles.muted}>
          {[
            participantText(data.participant_count, data.max_players),
            data.registration.decklist_required_count
              ? `${t("제출 덱")} ${data.registration.decklist_required_count}`
              : t("덱 제출 없음"),
          ]
            .filter(Boolean)
            .join(" · ")}
        </Text>
        {!user ? (
          <Button
            label="로그인하고 참가 신청"
            icon="log-in-outline"
            variant="primary"
            onPress={() => router.push("/settings")}
          />
        ) : joined ? (
          <View style={styles.row}>
            {me.can_edit && (
              <Button
                label="참가 정보 수정"
                icon="create-outline"
                disabled={!online}
                onPress={() => setJoining(true)}
              />
            )}
            {me.can_drop && (
              <Button
                label="참가 취소"
                danger
                disabled={!online}
                onPress={drop}
              />
            )}
          </View>
        ) : data.registration.open ? (
          <Button
            label="참가 신청"
            icon="enter-outline"
            variant="primary"
            disabled={!online}
            onPress={() => setJoining(true)}
          />
        ) : (
          <Text style={styles.muted}>
            {t("현재 참가할 수 없는 대회입니다.")}
          </Text>
        )}
      </View>
    );

  const myMatches = data && data.my_matches.length > 0 && (
    <>
      <Text style={matchStyles.heading}>{t("내 경기")}</Text>
      {data.my_matches.map((match) => {
        const state = matchState(match);
        return (
          <View key={match.id} style={matchStyles.match}>
            <View style={matchStyles.matchHead}>
              <Text style={matchStyles.round}>
                {"R" + match.round_number + " · " + match.table}
                {match.third_place ? " · " + t("3·4위전") : ""}
              </Text>
              <Badge label={state.label} tone={state.tone} />
            </View>
            <View style={matchStyles.score}>
              <Text style={matchStyles.player} numberOfLines={2}>
                {match.players.p1.name}
              </Text>
              <Text style={matchStyles.points}>
                {match.score.p1 + " : " + match.score.p2}
              </Text>
              <Text
                style={[matchStyles.player, { textAlign: "right" }]}
                numberOfLines={2}
              >
                {match.players.p2?.name || "BYE"}
              </Text>
            </View>
            <InfoLine
              icon="time-outline"
              text={
                match.set_count +
                " " +
                t("세트") +
                " · " +
                t("라운드 종료 시각") +
                " " +
                new Date(match.round_ends_at).toLocaleTimeString(language)
              }
            />
            {!!match.game_entry_path && (
              <>
                <Text style={styles.muted}>
                  {t(
                    "온라인 대회는 시뮬레이터로 대전하고 결과가 자동으로 들어갑니다.",
                  )}
                </Text>
                {match.round_status === "running" && (
                  <View style={matchStyles.actions}>
                    <Button
                      label="대전 입장"
                      icon="game-controller-outline"
                      variant="primary"
                      style={{ flex: 1 }}
                      loading={opening}
                      disabled={!online}
                      onPress={() => enterBattle(match)}
                    />
                  </View>
                )}
              </>
            )}
            {(match.can_open_calculator || match.can_report) && (
              <View style={matchStyles.actions}>
                {match.can_open_calculator && (
                  <Button
                    label="경기 계산기"
                    icon="calculator-outline"
                    variant="primary"
                    style={{ flex: 1 }}
                    loading={opening}
                    disabled={!online}
                    onPress={() => open(match)}
                  />
                )}
                {match.can_report && (
                  <Button
                    label="결과 제출"
                    icon="checkmark-done-outline"
                    style={{ flex: 1 }}
                    disabled={!online}
                    onPress={() => setReport({ scope, match, operator: false })}
                  />
                )}
              </View>
            )}
          </View>
        );
      })}
    </>
  );

  const settings = data?.settings;
  const limit = (seconds: number) =>
    seconds ? `${seconds}${t("초")}` : t("제한 없음");
  const info = data && (
    <>
      {registrationCard}
      {myMatches}
      {alertsSupported &&
        !!user &&
        data.status !== "finished" &&
        (joined || data.is_operator) && (
          <View style={{ marginTop: space.lg }}>
            <ListSection>
              <TournamentAlertsRow />
            </ListSection>
          </View>
        )}
      {me && (
        <View style={{ marginTop: space.lg }}>
          <SubmittedDecks title="제출한 덱" decks={me.decks} />
          <SubmittedDeckVisibility overview={data} onUpdated={updated} />
          {data.registration.open && me.decks.some((deck) => deck.is_copy) && (
            <Notice text="제출한 덱은 대회용 복사본입니다. 대회 시작 전까지 덱 목록의 복사본을 수정하면 대회에 반영됩니다." />
          )}
        </View>
      )}
      {settings && (
        <>
          <Text style={matchStyles.heading}>{t("대회 설정")}</Text>
          <View style={[styles.panel, { gap: 6 }]}>
            <InfoLine
              icon="git-network-outline"
              text={
                t(formatLabels[data.format] || data.format) +
                (data.format !== "swiss"
                  ? " · " +
                    t(eliminationLabels[settings.elimination_mode] || "")
                  : "") +
                (settings.swiss_round_count
                  ? ` · ${t("스위스")} ${settings.swiss_round_count}R`
                  : "") +
                (settings.top_cut_count
                  ? ` · ${t("탑 컷")} ${settings.top_cut_count}`
                  : "")
              }
            />
            <InfoLine
              icon="time-outline"
              text={
                `${t("라운드")} ${settings.round_duration_minutes}${t("분")} · Bo${settings.round_set_count}` +
                (settings.later_round_set_count
                  ? ` · ${settings.later_round_label} Bo${settings.later_round_set_count}`
                  : "")
              }
            />
            <InfoLine
              icon="podium-outline"
              text={`${t("승")} ${settings.points.win} · ${t("무")} ${settings.points.draw} · ${t("패")} ${settings.points.loss} · ${tiebreakerLabels[settings.tiebreaker] || settings.tiebreaker}`}
            />
            {data.play_mode === "online" &&
              settings.ready_timeout_seconds != null &&
              settings.effect_timeout_seconds != null && (
                <InfoLine
                  icon="timer-outline"
                  text={`${t("레디 제한 시간")} ${limit(settings.ready_timeout_seconds)} · ${t("효과 선택 제한 시간")} ${limit(settings.effect_timeout_seconds)}`}
                />
              )}
            {settings.regulation && (
              <InfoLine
                icon="document-text-outline"
                text={`${settings.regulation.name} ${settings.regulation.version}`}
              />
            )}
            <InfoLine
              icon={
                data.play_mode === "online" ? "globe-outline" : "people-outline"
              }
              text={t(
                data.play_mode === "online"
                  ? "온라인(시뮬레이터)"
                  : "오프라인(계산기)",
              )}
            />
          </View>
        </>
      )}
      <PageRules page="tournament_detail" />
      {!!data.description && (
        <>
          <Text style={matchStyles.heading}>{t("대회 안내")}</Text>
          <View style={styles.panel}>
            <Text selectable style={[styles.text, { lineHeight: 22 }]}>
              {deckDescription(data.description)}
            </Text>
          </View>
        </>
      )}
    </>
  );

  return (
    <ScrollView
      style={styles.screen}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{
        width: "100%",
        maxWidth: 760,
        alignSelf: "center",
        paddingBottom: 48,
      }}
      refreshControl={
        <RefreshControl
          refreshing={busy && !!data}
          onRefresh={refresh}
          tintColor={colors.accent}
          colors={[colors.accent]}
          progressBackgroundColor={colors.panel}
        />
      }
    >
      <Stack.Screen options={{ title: data?.name || t("대회") }} />
      {entrySheet}
      {report?.scope === scope && (
        <TournamentResult
          key={`${scope}:${report.match.id}`}
          match={report.match}
          operator={report.operator}
          onClose={() => setReport(null)}
          onSaved={refresh}
        />
      )}
      {joining && data && (
        <JoinSheet
          overview={data}
          initialCode={typeof code === "string" ? code : ""}
          onClose={() => setJoining(false)}
          onSaved={updated}
        />
      )}
      <Notice text={message || error || notice} />
      {!data && busy && (
        <View style={{ gap: space.md }}>
          <Skeleton height={130} rounded={radius.lg} />
          <Skeleton height={170} rounded={radius.lg} />
        </View>
      )}
      {!data && !busy && !!message && (
        <EmptyState
          icon="trophy-outline"
          title="대회를 불러오지 못했습니다."
          action={{ label: "다시 시도", icon: "refresh", onPress: refresh }}
        />
      )}
      {data && (
        <>
          <View style={matchStyles.hero}>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
              <Badge
                label={tournamentStatus[data.status] || data.status}
                tone={statusTone(data.status)}
              />
              {data.play_mode === "online" && (
                <Badge label="온라인" tone="accent" />
              )}
              {data.visibility === "unlisted" && <Badge label="일부 공개" />}
              {data.is_operator && <Badge label="운영" />}
            </View>
            <Text style={type.title}>{data.name}</Text>
            <InfoLine
              icon="calendar-outline"
              text={new Date(data.event_date).toLocaleString(language)}
            />
            {!!data.venue && (
              <InfoLine icon="location-outline" text={data.venue} />
            )}
            {!!data.organizer && (
              <InfoLine icon="person-circle-outline" text={data.organizer} />
            )}
            {me && <InfoLine icon="person-outline" text={me.name} />}
            {!!data.winner && (
              <InfoLine
                icon="trophy-outline"
                text={`${t("우승")} · ${data.winner}`}
              />
            )}
            {data.tags.length > 0 && (
              <Text style={styles.muted}>
                {data.tags.map((tag) => "#" + tag).join(" ")}
              </Text>
            )}
          </View>

          {sections.length > 1 && (
            <View style={{ marginTop: space.md }}>
              <Segmented
                values={sections}
                value={active}
                onChange={(value) => setSection(value as Section)}
              />
            </View>
          )}
          {active === "info" && info}
          {active === "standings" && (
            <StandingsSection
              standings={data.standings}
              finished={data.status === "finished"}
              hidden={data.participants_hidden}
            />
          )}
          {active === "rounds" && (
            <RoundsSection
              rounds={data.rounds}
              operator={!!data.operator}
              online={data.play_mode === "online"}
              onReport={reportRound}
              onWatch={watch}
            />
          )}
          {active === "operator" && data.operator && (
            <OperatorPanel overview={data} onUpdated={updated} />
          )}
        </>
      )}
    </ScrollView>
  );
}

const matchStyles = StyleSheet.create({
  hero: {
    gap: 6,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.panel,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
  },
  heading: {
    color: colors.muted,
    fontSize: 13,
    fontWeight: "700",
    marginTop: space.xl,
    marginBottom: space.sm,
    marginLeft: space.xs,
  },
  match: {
    gap: space.sm,
    padding: space.lg,
    marginBottom: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.panel,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
  },
  matchHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  round: { color: colors.muted, fontSize: 14, fontWeight: "700" },
  score: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingVertical: space.sm,
  },
  player: { flex: 1, color: colors.text, fontSize: 16, fontWeight: "600" },
  points: {
    color: colors.accent,
    fontSize: 26,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  actions: { flexDirection: "row", gap: space.sm, marginTop: space.xs },
});
