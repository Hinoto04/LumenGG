/**
 * 대회 상세 화면(app/tournament/[id].tsx)의 구역: 참가 신청 시트, 순위, 라운드 표, 운영자 도구.
 * 서버: LumenGG/mobile_api/tournament_ops.py
 */
import React, { useState } from "react";
import {
  Alert,
  Linking,
  Modal,
  Pressable,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { absoluteUrl } from "./api";
import { userMessage } from "./errors";
import { useApp } from "./provider";
import { tournamentAction } from "./tournaments";
import {
  pendingTables,
  recordText,
  roundStartBody,
  roundTimeOver,
  runningRound,
  stageLabels,
  type OverviewMatch,
  type OverviewPlayer,
  type OverviewRound,
  type Standing,
  type SubmittedDeck,
  type TournamentOverview,
} from "./tournament-model";
import { BottomSheet, CharacterAvatar } from "./character-picker";
import {
  Badge,
  Button,
  Choices,
  Icon,
  Input,
  ListRow,
  ListSection,
  Notice,
  colors,
  radius,
  space,
  styles,
} from "./ui";

export function openSubmittedDeck(deck: SubmittedDeck) {
  if (deck.deck_id == null) return;
  router.push({
    pathname: "/deck/[id]",
    params: {
      id: String(deck.deck_id),
      submission: String(deck.submission_id),
    },
  });
}

/** 제출한 덱 목록(내 덱 또는 순위표의 덱). */
export function SubmittedDecks({
  title,
  decks,
}: {
  title: string;
  decks: SubmittedDeck[];
}) {
  const { catalog, language } = useApp();
  if (!decks.length) return null;
  return (
    <ListSection title={title}>
      {decks.map((deck) => {
        const character = catalog?.characters.find(
          (c) => c.id === deck.character_id,
        );
        const invalid = deck.validation?.is_valid === false;
        return (
          <ListRow
            key={deck.submission_id}
            icon={invalid ? "alert-circle-outline" : "layers-outline"}
            title={deck.name}
            subtitle={
              "#" +
              deck.slot +
              (character
                ? " · " + (character.localized?.[language]?.name ?? "")
                : "") +
              (invalid ? " · 규정 위반" : "")
            }
            onPress={
              deck.deck_id != null ? () => openSubmittedDeck(deck) : undefined
            }
          />
        );
      })}
    </ListSection>
  );
}

const deckVisibilities = [
  { key: "public", label: "공개" },
  { key: "unlisted", label: "일부 공개" },
  { key: "private", label: "비공개" },
];

/** 끝난 대회에 낸 내 덱의 공개 범위. 제출 덱은 잠겨 있어 덱 편집 화면에서는 바꿀 수 없다. */
export function SubmittedDeckVisibility({
  overview,
  onUpdated,
}: {
  overview: TournamentOverview;
  onUpdated: (data: TournamentOverview, message: string) => void;
}) {
  const { user, online, language, t } = useApp();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const decks = overview.me?.decks.filter((deck) => deck.can_set_visibility);
  if (!decks?.length) return null;
  const change = async (deck: SubmittedDeck, visibility: string) => {
    if (!user || busy || visibility === deck.visibility) return;
    if (!online) {
      setMessage("인터넷에 연결한 뒤 바꿀 수 있습니다.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const result = await tournamentAction(
        user.id,
        `/tournaments/${overview.id}/submissions/${deck.submission_id}/visibility?language=${language}`,
        { visibility },
      );
      if (result.tournament)
        onUpdated(result.tournament, "제출 덱의 공개 범위를 바꿨습니다.");
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <View style={[styles.panel, { gap: space.sm }]}>
      <Text style={[styles.text, { fontWeight: "800" }]}>
        {t("내 제출 덱 공개 범위")}
      </Text>
      <Text style={styles.muted}>
        {t("공개하면 덱 목록에 나옵니다. 원본 덱은 바뀌지 않습니다.")}
      </Text>
      {decks.map((deck) => (
        <View key={deck.submission_id}>
          <Text style={sectionStyles.label} numberOfLines={1}>
            #{deck.slot} {deck.name}
          </Text>
          <Choices
            values={deckVisibilities}
            value={deck.visibility || ""}
            onChange={(value) => void change(deck, value)}
          />
        </View>
      ))}
      <Notice text={message} />
    </View>
  );
}

// ── 참가 신청 ───────────────────────────────────────────────

/** 참가 신청·수정 화면. 표시 이름, (일부 공개 대회 첫 참가) 참가 코드, 요구 수만큼의 덱을 고른다. */
export function JoinSheet({
  overview,
  initialCode,
  onClose,
  onSaved,
}: {
  overview: TournamentOverview;
  initialCode: string;
  onClose: () => void;
  onSaved: (data: TournamentOverview, message: string) => void;
}) {
  const { user, online, decks, catalog, language, t, sync } = useApp();
  const required = overview.registration.decklist_required_count;
  const [name, setName] = useState(overview.me?.display_name || "");
  const [code, setCode] = useState(initialCode);
  // 이미 제출한 덱 중 내 덱(서버 id가 같은 것)을 처음 선택으로 둔다.
  const [slots, setSlots] = useState<(number | null)[]>(() =>
    Array.from(
      { length: required },
      (_, index) => overview.me?.decks[index]?.deck_id ?? null,
    ),
  );
  const [picking, setPicking] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const options = decks
    .filter((deck) => deck.id && !deck.deleted)
    .map((deck) => ({
      id: deck.id!,
      name: deck.name,
      character_id: deck.character_id,
    }));
  const unsynced = decks.filter((deck) => !deck.id && !deck.deleted).length;
  const deckOf = (id: number | null) => options.find((deck) => deck.id === id);
  const submittedName = (index: number) => overview.me?.decks[index]?.name;
  const characterOf = (id?: number) =>
    catalog?.characters.find((c) => c.id === id);
  const needsCode = overview.registration.needs_join_code;
  const ready =
    slots.every((id) => id != null) && (!needsCode || !!code.trim());
  const submit = async () => {
    if (!user || !online || busy || !ready) return;
    setBusy(true);
    setMessage("");
    try {
      const result = await tournamentAction(
        user.id,
        `/tournaments/${overview.id}/join?language=${language}`,
        {
          display_name: name.trim(),
          join_code: code.trim(),
          deck_ids: slots,
          // 아래 공개 안내를 보고 냈다고 서버에 남긴다.
          deck_publish_notice: true,
        },
      );
      if (result.tournament)
        onSaved(
          result.tournament,
          result.submitted_copies
            ? "대회용 덱 복사본을 만들어 제출했습니다. 대회 시작 전에 덱을 고치려면 원본이 아니라 복사본을 수정해주세요."
            : "참가 정보를 저장했습니다.",
        );
      // 서버가 만든 복사본을 덱 목록으로 받아 바로 수정할 수 있게 한다.
      if (result.submitted_copies) sync().catch(() => undefined);
      onClose();
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      visible
      animationType="slide"
      presentationStyle="fullScreen"
      supportedOrientations={["portrait", "landscape"]}
      onRequestClose={() => {
        if (!busy) onClose();
      }}
    >
      <SafeAreaView style={styles.screen}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{
            width: "100%",
            maxWidth: 640,
            alignSelf: "center",
            paddingBottom: 32,
          }}
        >
          <Text style={styles.title}>
            {t(
              overview.me && !overview.me.dropped
                ? "참가 정보 수정"
                : "참가 신청",
            )}
          </Text>
          <Text style={[styles.muted, { marginBottom: space.md }]}>
            {overview.name}
          </Text>

          <Text style={sectionStyles.label}>{t("표시 이름")}</Text>
          <Input
            accessibilityLabel={t("표시 이름")}
            placeholder={t("비워두면 계정 이름 사용")}
            value={name}
            maxLength={40}
            onChangeText={setName}
          />
          {needsCode && (
            <>
              <Text style={sectionStyles.label}>{t("참가 코드")}</Text>
              <Input
                accessibilityLabel={t("참가 코드")}
                placeholder={t("대회 참가 코드를 입력")}
                autoCapitalize="characters"
                autoCorrect={false}
                value={code}
                onChangeText={setCode}
              />
            </>
          )}
          {required > 0 && (
            <>
              <Text style={sectionStyles.label}>
                {t("제출 덱")} · {required}
              </Text>
              <Notice text="제출하면 대회용 복사본이 만들어집니다. 제출한 뒤에는 원본이 아니라 복사본을 수정해야 대회에 반영되며, 대회가 시작되면 복사본은 수정할 수 없습니다." />
              <Notice text="대회가 끝나면 주최자가 제출 덱을 공개할 수 있습니다. 비공개로 둔 덱도 포함됩니다." />
              {overview.play_mode === "online" && (
                <Notice text="온라인 대회는 첫 번째 제출 덱으로 시뮬레이터에서 대전합니다." />
              )}
              {slots.map((id, index) => {
                const deck = deckOf(id);
                const fallback =
                  !deck && id != null ? submittedName(index) : undefined;
                return (
                  <Pressable
                    key={index}
                    accessibilityRole="button"
                    accessibilityLabel={`${t("제출 덱")} ${index + 1}`}
                    onPress={() => setPicking(index)}
                    style={({ pressed }) => [
                      sectionStyles.slot,
                      pressed && { backgroundColor: colors.surface2 },
                    ]}
                  >
                    <CharacterAvatar
                      character={characterOf(deck?.character_id)}
                      size={36}
                    />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.muted}>#{index + 1}</Text>
                      <Text
                        style={[styles.text, { fontWeight: "700" }]}
                        numberOfLines={1}
                      >
                        {deck?.name || fallback || t("덱 선택")}
                      </Text>
                    </View>
                    <Icon
                      name="chevron-forward"
                      size={18}
                      color={colors.subtle}
                    />
                  </Pressable>
                );
              })}
              {!options.length && (
                <Notice text="서버에 저장된 덱이 없습니다. 덱 화면에서 덱을 만들어 주세요." />
              )}
              {unsynced > 0 && (
                <Text style={styles.muted}>
                  {t(`동기화되지 않은 덱 ${unsynced}개는 제출할 수 없습니다.`)}
                </Text>
              )}
            </>
          )}
          <Notice text={message} />
          {!online && (
            <Notice text="연결이 끊겼습니다. 참가 신청은 온라인에서 해주세요." />
          )}
          <View style={[styles.row, { marginTop: space.md }]}>
            <Button label="취소" onPress={onClose} disabled={busy} />
            <Button
              label={overview.me && !overview.me.dropped ? "저장" : "참가 신청"}
              variant="primary"
              icon="checkmark-outline"
              loading={busy}
              disabled={!online || !ready}
              onPress={submit}
            />
          </View>
        </ScrollView>
        <BottomSheet
          visible={picking !== null}
          title="덱 선택"
          onClose={() => setPicking(null)}
        >
          {() =>
            options.map((deck) => {
              const selected = picking !== null && slots[picking] === deck.id;
              const taken = slots.some(
                (id, index) => id === deck.id && index !== picking,
              );
              return (
                <Pressable
                  key={deck.id}
                  accessibilityRole="radio"
                  accessibilityState={{ selected, disabled: taken }}
                  disabled={taken}
                  onPress={() => {
                    if (picking === null) return;
                    setSlots((current) =>
                      current.map((id, index) =>
                        index === picking ? deck.id : id,
                      ),
                    );
                    setPicking(null);
                  }}
                  style={[
                    sectionStyles.slot,
                    selected && sectionStyles.selected,
                    taken && { opacity: 0.4 },
                  ]}
                >
                  <CharacterAvatar
                    character={characterOf(deck.character_id)}
                    size={32}
                  />
                  <View style={{ flex: 1 }}>
                    <Text
                      style={[styles.text, { fontWeight: "700" }]}
                      numberOfLines={1}
                    >
                      {deck.name}
                    </Text>
                    <Text style={styles.muted}>
                      {characterOf(deck.character_id)?.localized?.[language]
                        ?.name ?? ""}
                      {taken ? " · " + t("다른 칸에 제출") : ""}
                    </Text>
                  </View>
                  {selected && (
                    <Icon
                      name="checkmark-circle"
                      size={20}
                      color={colors.accent}
                    />
                  )}
                </Pressable>
              );
            })
          }
        </BottomSheet>
      </SafeAreaView>
    </Modal>
  );
}

// ── 순위 ───────────────────────────────────────────────────

export function StandingsSection({
  standings,
  finished,
  hidden = false,
}: {
  standings: Standing[];
  finished: boolean;
  hidden?: boolean;
}) {
  const { t } = useApp();
  const [open, setOpen] = useState<number | null>(null);
  const hiddenNotice = hidden && (
    <Notice text="다른 참가자의 정보는 대회가 시작된 뒤 공개됩니다." />
  );
  if (!standings.length)
    return hiddenNotice || <Notice text="아직 참가자가 없습니다." />;
  const table = (
    <View style={sectionStyles.table}>
      {standings.map((row, index) => {
        const expanded = open === row.participant_id;
        const cut = row.in_top_cut && !standings[index + 1]?.in_top_cut;
        return (
          <View key={row.participant_id}>
            <Pressable
              accessibilityRole={row.decks.length ? "button" : undefined}
              disabled={!row.decks.length}
              onPress={() => setOpen(expanded ? null : row.participant_id)}
              style={[
                sectionStyles.standing,
                row.is_me && { backgroundColor: colors.accentSoft },
                cut && {
                  borderBottomColor: colors.accent,
                  borderBottomWidth: 2,
                },
              ]}
            >
              <Text
                style={[
                  sectionStyles.rank,
                  row.rank <= 3 && finished && { color: colors.accent },
                ]}
              >
                {row.rank}
              </Text>
              <View style={{ flex: 1 }}>
                <Text
                  style={[styles.text, { fontWeight: "700" }]}
                  numberOfLines={1}
                >
                  {row.name}
                  {row.is_ai ? " (AI)" : ""}
                  {row.is_me ? ` · ${t("나")}` : ""}
                </Text>
                <Text style={styles.muted}>
                  {t(recordText(row))} · {t("타이브레이크")} {row.tiebreaker}
                </Text>
              </View>
              <Text style={sectionStyles.points}>{row.points}</Text>
              {!!row.decks.length && (
                <Icon
                  name={expanded ? "chevron-up" : "chevron-down"}
                  size={16}
                  color={colors.subtle}
                />
              )}
            </Pressable>
            {expanded &&
              row.decks.map((deck) => (
                <Pressable
                  key={deck.submission_id}
                  accessibilityRole="button"
                  onPress={() => openSubmittedDeck(deck)}
                  style={sectionStyles.deckLine}
                >
                  <Icon name="layers-outline" size={14} color={colors.accent} />
                  <Text style={[styles.text, { flex: 1 }]} numberOfLines={1}>
                    #{deck.slot} {deck.name}
                  </Text>
                  <Icon
                    name="chevron-forward"
                    size={14}
                    color={colors.subtle}
                  />
                </Pressable>
              ))}
          </View>
        );
      })}
    </View>
  );
  return (
    <>
      {hiddenNotice}
      {table}
    </>
  );
}

// ── 라운드 ─────────────────────────────────────────────────

function matchState(match: OverviewMatch): {
  label: string;
  tone: "neutral" | "success" | "accent";
} {
  if (match.is_bye) return { label: "부전승", tone: "neutral" };
  if (match.status === "reported")
    return { label: "결과 입력", tone: "success" };
  if (match.online?.preparing) return { label: "덱 준비 중", tone: "accent" };
  return { label: "결과 대기", tone: "accent" };
}

export function RoundsSection({
  rounds,
  operator,
  online,
  onReport,
  onWatch,
}: {
  rounds: OverviewRound[];
  operator: boolean;
  online: boolean;
  onReport: (round: OverviewRound, match: OverviewMatch) => void;
  onWatch: (match: OverviewMatch) => void;
}) {
  const { language, t } = useApp();
  // 진행 중인 라운드(또는 가장 최근 라운드)를 펼쳐 둔다.
  const [open, setOpen] = useState<number | null>(rounds[0]?.id ?? null);
  if (!rounds.length) return <Notice text="아직 시작한 라운드가 없습니다." />;
  return (
    <View style={{ gap: space.sm }}>
      {rounds.map((round) => {
        const expanded = open === round.id;
        return (
          <View key={round.id} style={sectionStyles.round}>
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ expanded }}
              onPress={() => setOpen(expanded ? null : round.id)}
              style={sectionStyles.roundHead}
            >
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={[styles.text, { fontWeight: "800" }]}>
                  R{round.number} · {t(stageLabels[round.stage] || round.stage)}{" "}
                  · Bo{round.set_count}
                </Text>
                <Text style={styles.muted}>
                  {round.status === "running"
                    ? `${t("라운드 종료 시각")} ${new Date(round.ends_at).toLocaleTimeString(language)} · ${t("남은 테이블")} ${pendingTables(round)}`
                    : t("종료")}
                </Text>
              </View>
              <Badge
                label={round.status === "running" ? "진행 중" : "종료"}
                tone={round.status === "running" ? "accent" : "neutral"}
              />
              <Icon
                name={expanded ? "chevron-up" : "chevron-down"}
                size={18}
                color={colors.subtle}
              />
            </Pressable>
            {expanded &&
              round.matches.map((match) => {
                const state = matchState(match);
                const winner = match.winner;
                return (
                  <View key={match.id} style={sectionStyles.match}>
                    <View style={sectionStyles.matchTop}>
                      <Text style={sectionStyles.tableLabel}>
                        {match.table}
                      </Text>
                      {match.third_place && <Badge label="3·4위전" />}
                      <Badge label={state.label} tone={state.tone} />
                      {!!match.online &&
                        !match.is_bye &&
                        match.status !== "reported" && (
                          <Text style={styles.muted}>
                            G{match.online.game_number} · {match.online.wins.p1}
                            :{match.online.wins.p2}
                          </Text>
                        )}
                    </View>
                    <View style={sectionStyles.matchPlayers}>
                      <Text
                        style={[
                          styles.text,
                          { flex: 1 },
                          winner === "p1" && sectionStyles.winner,
                        ]}
                        numberOfLines={2}
                      >
                        {match.players.p1.name}
                      </Text>
                      <Text style={sectionStyles.score}>
                        {match.is_bye
                          ? "—"
                          : `${match.score.p1} : ${match.score.p2}`}
                      </Text>
                      <Text
                        style={[
                          styles.text,
                          { flex: 1, textAlign: "right" },
                          winner === "p2" && sectionStyles.winner,
                        ]}
                        numberOfLines={2}
                      >
                        {match.players.p2?.name || "BYE"}
                      </Text>
                    </View>
                    {(match.can_report ||
                      (operator && online && !match.is_bye)) && (
                      <View style={sectionStyles.matchActions}>
                        {match.can_report && (
                          <Button
                            label={
                              match.status === "reported"
                                ? "결과 수정"
                                : "결과 입력"
                            }
                            icon="create-outline"
                            size="sm"
                            onPress={() => onReport(round, match)}
                          />
                        )}
                        {operator && online && !match.is_bye && (
                          <Button
                            label="관전"
                            icon="eye-outline"
                            size="sm"
                            onPress={() => onWatch(match)}
                          />
                        )}
                        {operator && !!match.judge_url && (
                          <Button
                            label="저지 화면"
                            icon="hammer-outline"
                            size="sm"
                            variant="ghost"
                            onPress={() =>
                              void Linking.openURL(
                                absoluteUrl(match.judge_url!),
                              )
                            }
                          />
                        )}
                      </View>
                    )}
                  </View>
                );
              })}
          </View>
        );
      })}
    </View>
  );
}

// ── 운영자 도구 ─────────────────────────────────────────────

export function OperatorPanel({
  overview,
  onUpdated,
}: {
  overview: TournamentOverview;
  onUpdated: (data: TournamentOverview, message: string) => void;
}) {
  const { user, online, language, t } = useApp();
  const tools = overview.operator!;
  const form = tools.round_form;
  const text = (value: number | null) => (value == null ? "" : String(value));
  const [stage, setStage] = useState(form.stage);
  const [fields, setFields] = useState({
    duration_minutes: text(form.duration_minutes),
    set_count: text(form.set_count),
    win_points: text(form.win_points),
    draw_points: text(form.draw_points),
    loss_points: text(form.loss_points),
  });
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const current = runningRound(overview);
  const run = async (
    key: string,
    path: string,
    body: Record<string, unknown>,
    done: (result: any) => string,
  ) => {
    if (!user || !online || busy) return;
    setBusy(key);
    setMessage("");
    try {
      const result = await tournamentAction(
        user.id,
        `${path}?language=${language}`,
        body,
      );
      if (result.tournament) onUpdated(result.tournament, done(result));
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setBusy("");
    }
  };
  const startRound = () => {
    const body = roundStartBody(stage, fields);
    if (!body) {
      setMessage("라운드 시작 설정을 확인해주세요.");
      return;
    }
    void run("round", `/tournaments/${overview.id}/rounds`, body, (result) =>
      ["라운드를 시작했습니다.", ...(result.warnings || [])].join("\n"),
    );
  };
  const suddenDeath = () =>
    current &&
    Alert.alert(
      t("서든 데스"),
      t("결과가 나지 않은 테이블을 모두 서든 데스로 전환합니다."),
      [
        { text: t("취소"), style: "cancel" },
        {
          text: t("전환"),
          onPress: () =>
            void run(
              "sudden",
              `/tournaments/${overview.id}/rounds/${current.id}/sudden-death`,
              {},
              (result) => {
                const lines = [];
                if (result.converted?.length)
                  lines.push(
                    `테이블 ${result.converted.join(", ")}을(를) 서든 데스로 전환했습니다.`,
                  );
                else if (result.already)
                  lines.push("모든 미종료 테이블이 이미 서든 데스 상태입니다.");
                lines.push(...(result.skipped || []));
                return (
                  lines.join("\n") ||
                  "서든 데스로 전환할 미종료 테이블이 없습니다."
                );
              },
            ),
        },
      ],
    );
  const finish = () =>
    Alert.alert(
      t("대회 종료"),
      t("대회를 종료하면 제출 덱이 잠기고 결과가 확정됩니다."),
      [
        { text: t("취소"), style: "cancel" },
        {
          text: t("대회 종료"),
          style: "destructive",
          onPress: () =>
            void run(
              "finish",
              `/tournaments/${overview.id}/finish`,
              {},
              () => "대회를 종료했습니다.",
            ),
        },
      ],
    );
  const publishDecks = () =>
    Alert.alert(
      t("제출 덱 공개"),
      t(
        "제출 덱을 덱 목록에 공개합니다. 공개 안내가 없던 때에 비공개로 낸 덱은 바뀌지 않습니다.",
      ),
      [
        { text: t("취소"), style: "cancel" },
        {
          text: t("공개"),
          onPress: () =>
            void run(
              "publish",
              `/tournaments/${overview.id}/publish-decks`,
              {},
              () => "제출 덱을 공개했습니다.",
            ),
        },
      ],
    );
  const addThirdPlace = () =>
    void run("third", `/tournaments/${overview.id}/third-place`, {}, (result) =>
      ["3·4위전을 만들었습니다.", ...(result.warnings || [])].join("\n"),
    );
  const kick = (player: OverviewPlayer) =>
    Alert.alert(
      t("참가자 내보내기"),
      `${player.name}\n${t("참가 신청과 제출한 덱 기록을 지웁니다. 되돌릴 수 없습니다.")}`,
      [
        { text: t("취소"), style: "cancel" },
        {
          text: t("내보내기"),
          style: "destructive",
          onPress: () =>
            void run(
              "kick",
              `/tournaments/${overview.id}/participants/${player.id}/kick`,
              {},
              () => "참가자를 내보냈습니다.",
            ),
        },
      ],
    );
  const fieldInput = (key: keyof typeof fields, label: string) => (
    <View style={{ flex: 1, minWidth: 120 }}>
      <Text style={sectionStyles.label}>{t(label)}</Text>
      <Input
        accessibilityLabel={t(label)}
        keyboardType="number-pad"
        placeholder={t("비우면 대회 설정")}
        value={fields[key]}
        onChangeText={(value) =>
          setFields((currentFields) => ({ ...currentFields, [key]: value }))
        }
      />
    </View>
  );
  return (
    <View style={{ gap: space.md }}>
      {!!tools.join_code && (
        <View style={styles.panel}>
          <Text style={styles.muted}>{t("참가 코드")}</Text>
          <Text selectable style={[styles.title, { letterSpacing: 4 }]}>
            {tools.join_code}
          </Text>
          <Button
            label="참가 코드 보내기"
            icon="share-outline"
            size="sm"
            onPress={() =>
              void Share.share({
                message: `${overview.name}\n${t("참가 코드")}: ${tools.join_code}\n${absoluteUrl(`/tournament/join-code/${tools.join_code}/`)}`,
              })
            }
          />
        </View>
      )}

      {current && (
        <View style={[styles.panel, { gap: space.sm }]}>
          <Text style={[styles.text, { fontWeight: "800" }]}>
            {t("진행 중인 라운드")} · R{current.number}
          </Text>
          <Text style={styles.muted}>
            {t("남은 테이블")} {pendingTables(current)} ·{" "}
            {t("라운드 종료 시각")}{" "}
            {new Date(current.ends_at).toLocaleTimeString(language)}
          </Text>
          <Text style={styles.muted}>
            {t(
              "결과는 라운드 탭에서 테이블마다 입력·수정합니다. 모든 결과가 들어가면 라운드가 끝납니다.",
            )}
          </Text>
          <Button
            label="서든 데스 전환"
            icon="timer-outline"
            loading={busy === "sudden"}
            disabled={!online || !roundTimeOver(current)}
            onPress={suddenDeath}
          />
          {!roundTimeOver(current) && (
            <Text style={styles.muted}>
              {t("라운드 시간이 종료된 뒤에 사용할 수 있습니다.")}
            </Text>
          )}
        </View>
      )}

      {tools.third_place && (
        <View style={[styles.panel, { gap: space.sm }]}>
          <Text style={[styles.text, { fontWeight: "800" }]}>
            {t("3·4위전")}
          </Text>
          <Text style={styles.muted}>
            {tools.third_place.p1.name} vs {tools.third_place.p2.name}
          </Text>
          <Button
            label="3·4위전 만들기"
            icon="medal-outline"
            loading={busy === "third"}
            disabled={!online}
            onPress={addThirdPlace}
          />
        </View>
      )}

      {tools.can_start_round && (
        <View style={[styles.panel, { gap: space.xs }]}>
          <Text
            style={[styles.text, { fontWeight: "800", marginBottom: space.xs }]}
          >
            {t("다음 라운드 시작")}
          </Text>
          {form.stages.length > 1 && (
            <>
              <Text style={sectionStyles.label}>{t("매칭 방식")}</Text>
              <Choices
                value={stage}
                onChange={setStage}
                values={form.stages.map((item) => ({
                  key: item.value,
                  label: t(item.label),
                }))}
              />
            </>
          )}
          <View style={sectionStyles.fieldRow}>
            {fieldInput("duration_minutes", "라운드 시간(분)")}
            {fieldInput("set_count", "세트 수")}
          </View>
          <View style={sectionStyles.fieldRow}>
            {fieldInput("win_points", "승리 점수")}
            {fieldInput("draw_points", "무승부 점수")}
            {fieldInput("loss_points", "패배 점수")}
          </View>
          <Button
            label="라운드 시작"
            icon="play-outline"
            variant="primary"
            loading={busy === "round"}
            disabled={!online}
            onPress={() =>
              Alert.alert(
                t("라운드 시작"),
                t("참가자를 매칭하고 라운드를 시작합니다."),
                [
                  { text: t("취소"), style: "cancel" },
                  { text: t("라운드 시작"), onPress: startRound },
                ],
              )
            }
          />
        </View>
      )}

      <Notice text={message} />

      {!!tools.kickable?.length && (
        <View style={[styles.panel, { gap: space.sm }]}>
          <Text style={[styles.text, { fontWeight: "800" }]}>
            {t("참가자 내보내기")}
          </Text>
          <Text style={styles.muted}>
            {t("대회를 시작하기 전에만 할 수 있습니다.")}
          </Text>
          {tools.kickable.map((player) => (
            <View key={player.id} style={sectionStyles.matchPlayers}>
              <Text style={[styles.text, { flex: 1 }]} numberOfLines={1}>
                {player.name}
                {player.is_ai ? " (AI)" : ""}
              </Text>
              <Button
                label="내보내기"
                size="sm"
                variant="ghost"
                disabled={!online || !!busy}
                onPress={() => kick(player)}
              />
            </View>
          ))}
        </View>
      )}

      <ListSection title="그 밖의 운영">
        {!!tools.submitted_decks?.publishable && (
          <ListRow
            icon="eye-outline"
            title={t("제출 덱 모두 공개")}
            subtitle={`${t("공개하지 않은 제출 덱")} ${tools.submitted_decks.publishable}`}
            onPress={publishDecks}
          />
        )}
        {tools.can_finish && (
          <ListRow
            icon="flag-outline"
            title={t("대회 종료")}
            danger
            onPress={finish}
          />
        )}
        <ListRow
          icon="globe-outline"
          title={t("웹에서 운영 화면 열기")}
          subtitle={t("대회 수정·삭제·AI 참가자는 웹에서 합니다.")}
          onPress={() => void Linking.openURL(absoluteUrl(tools.web_url))}
        />
      </ListSection>
    </View>
  );
}

const sectionStyles = StyleSheet.create({
  label: {
    color: colors.muted,
    fontSize: 13,
    fontWeight: "700",
    marginTop: space.sm,
    marginBottom: 4,
  },
  slot: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    marginBottom: space.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.panel,
  },
  selected: { borderColor: colors.accent, backgroundColor: colors.accentSoft },
  table: {
    borderRadius: radius.lg,
    overflow: "hidden",
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
    backgroundColor: colors.panel,
  },
  standing: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingVertical: space.sm,
    paddingHorizontal: space.md,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.line,
  },
  rank: {
    width: 28,
    color: colors.muted,
    fontSize: 16,
    fontWeight: "800",
    textAlign: "center",
  },
  points: {
    color: colors.accent,
    fontSize: 18,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  deckLine: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingVertical: space.xs,
    paddingLeft: 52,
    paddingRight: space.md,
  },
  round: {
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
    backgroundColor: colors.panel,
    overflow: "hidden",
  },
  roundHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    padding: space.md,
  },
  match: {
    gap: space.xs,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.line,
  },
  matchTop: { flexDirection: "row", alignItems: "center", gap: space.sm },
  tableLabel: { color: colors.muted, fontWeight: "700" },
  matchPlayers: { flexDirection: "row", alignItems: "center", gap: space.sm },
  score: {
    color: colors.accent,
    fontSize: 18,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  winner: { color: colors.accent, fontWeight: "800" },
  matchActions: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: space.sm,
    marginTop: space.xs,
  },
  fieldRow: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
