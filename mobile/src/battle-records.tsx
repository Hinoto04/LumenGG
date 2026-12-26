import React, { useCallback, useEffect, useRef, useState } from "react";
import { Linking, Pressable, StyleSheet, Text, View } from "react-native";
import { router, useFocusEffect } from "expo-router";
import {
  fetchPublicReplays,
  fetchRecords,
  fetchSavedReplays,
  type BattleRecord,
  type BattleRecords,
} from "./battle";
import {
  RECORD_KINDS,
  RECORD_RESULTS,
  RECORD_RESULT_FILTERS,
  filterRecords,
  recordHeading,
  type KindFilter,
  type ResultFilter,
} from "./battle-record-model";
import { absoluteUrl } from "./api";
import { CharacterAvatar } from "./character-picker";
import { useApp } from "./provider";
import type { Character } from "./types";
import { Button, Chip, Icon, IconButton, Input, Segmented, colors, space, styles } from "./ui";

type Tab = "recent" | "saved" | "public";
const FIRST_ROWS = 5;

/** 전적·리플레이 한 줄. 저장·공개 목록(titled)은 제목이나 두 플레이어 이름을 보인다. */
function RecordRow({
  row,
  titled,
  characterOf,
}: {
  row: BattleRecord;
  titled: boolean;
  characterOf: (id?: number | null) => Character | undefined;
}) {
  const { t } = useApp();
  const color = row.result === "win" ? "#2fd58a" : row.result === "loss" ? "#ff7b7b" : colors.muted;
  const { heading, versus } = recordHeading(row, titled);
  const details = [
    versus,
    row.kind === "ai" ? "AI" : "",
    row.started_at ? new Date(row.started_at).toLocaleDateString() : "",
    row.turns > 0 ? t("{n}턴").replace("{n}", String(row.turns)) : "",
  ].filter(Boolean);
  const profile = row.opponent_profile_url;
  const line = (
    <Pressable
      accessibilityRole={row.replay ? "button" : undefined}
      disabled={!row.replay}
      onPress={() => router.push({ pathname: "/play", params: { url: row.replay_url } })}
      style={[recordStyles.row, { flex: profile ? 1 : undefined }]}
    >
      <Text style={[recordStyles.result, { color }]}>{t(RECORD_RESULTS[row.result] ?? row.result)}</Text>
      <CharacterAvatar character={characterOf(row.me.character.id)} size={32} />
      <View style={{ flex: 1 }}>
        <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
          {heading}
        </Text>
        <Text style={styles.muted} numberOfLines={1}>
          {details.join(" · ")}
        </Text>
      </View>
      {!titled && row.saved && <Icon name="star" size={16} color={colors.accent} />}
      {row.public && <Icon name="globe-outline" size={16} color={colors.muted} />}
      <CharacterAvatar character={characterOf(row.opponent.character.id)} size={32} />
      {row.replay && <Icon name="play-circle-outline" size={22} color={colors.accent} />}
    </Pressable>
  );
  if (!profile) return line;
  // 다른 사람의 프로필은 사이트 화면으로 연다.
  return (
    <View style={{ flexDirection: "row", alignItems: "center" }}>
      {line}
      <IconButton
        icon="person-circle-outline"
        label="상대 프로필 보기"
        onPress={() => void Linking.openURL(absoluteUrl(profile))}
      />
    </View>
  );
}

/**
 * 전적·리플레이(서버 battlelog/play_records.py, 웹 로비 Records.tsx와 같은 구성).
 * - 최근: 로그인한 계정의 최근 게임과 승패. 리플레이는 30일 동안 남는다.
 * - 저장: 리플레이 화면의 별 단추로 저장한 것. 보관 기간이 지나도 남는다.
 * - 공개: 플레이어가 공개한 리플레이. 로그인하지 않아도 보인다.
 */
export function RecordList({ characterOf }: { characterOf: (id?: number | null) => Character | undefined }) {
  const { user, t } = useApp();
  const signedIn = !!user;
  const [chosen, setTab] = useState<Tab>("recent");
  const tab: Tab = signedIn ? chosen : "public";
  const [data, setData] = useState<BattleRecords | null>(null);
  const [saved, setSaved] = useState<BattleRecord[] | null>(null);
  const [shared, setShared] = useState<BattleRecord[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<KindFilter>("");
  const [result, setResult] = useState<ResultFilter>("");
  // 검색어·필터가 바뀐 뒤 도착한 이전 공개 목록은 버린다.
  const publicRequest = useRef(0);

  useEffect(() => {
    setData(null);
    setSaved(null);
  }, [user?.id]);

  // 리플레이 화면에서 저장하고 돌아오면 다시 받는다.
  useFocusEffect(
    useCallback(() => {
      if (!signedIn || tab === "public") return;
      let alive = true;
      setFailed(false);
      const load =
        tab === "recent"
          ? fetchRecords().then((loaded) => alive && setData(loaded))
          : fetchSavedReplays().then((rows) => alive && setSaved(rows));
      load.catch(() => alive && setFailed(true));
      return () => {
        alive = false;
      };
    }, [signedIn, user?.id, tab]),
  );

  const loadPublic = useCallback(
    (offset: number) => {
      const current = ++publicRequest.current;
      setFailed(false);
      fetchPublicReplays(query, kind, offset)
        .then((page) => {
          if (current !== publicRequest.current) return;
          setShared((rows) => (offset && rows ? [...rows, ...page.replays] : page.replays));
          setNext(page.next_offset);
        })
        .catch(() => current === publicRequest.current && setFailed(true));
    },
    [query, kind],
  );
  useEffect(() => {
    if (tab !== "public") return;
    const timer = setTimeout(() => loadPublic(0), query ? 300 : 0);
    return () => clearTimeout(timer);
  }, [tab, loadPublic, query]);

  const source = tab === "recent" ? data?.records : tab === "saved" ? saved : shared;
  const rows = tab === "public" ? source ?? [] : filterRecords(source ?? [], kind, result);
  const shown = tab === "public" || expanded ? rows : rows.slice(0, FIRST_ROWS);
  // 고른 상대 종류의 승패(결과 필터와는 상관없다). 승률은 무승부를 빼고 센다.
  const summary = tab === "recent" ? (kind ? data?.summary_by_kind?.[kind] : data?.summary) : null;
  const decided = summary ? summary.win + summary.loss : 0;
  const empty = source?.length || query || (tab === "public" && kind)
    ? "조건에 맞는 게임이 없습니다."
    : tab === "recent"
      ? "아직 기록된 게임이 없습니다. 로그인한 채로 대전하면 전적과 리플레이가 남습니다."
      : tab === "saved"
        ? "저장한 리플레이가 없습니다. 리플레이 화면의 ☆ 단추로 저장합니다."
        : "아직 공개된 리플레이가 없습니다.";
  return (
    <View style={[styles.panel, { marginTop: space.lg, gap: space.sm }]}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Text style={styles.title}>{t("전적")}</Text>
        {summary && (
          <Text style={[styles.text, { fontWeight: "700" }]}>
            {t("{win}승 {loss}패").replace("{win}", String(summary.win)).replace("{loss}", String(summary.loss))}
            {summary.draw > 0 && ` ${t("{n}무").replace("{n}", String(summary.draw))}`}
            {decided > 0 && ` · ${t("승률 {n}%").replace("{n}", String(Math.round((summary.win / decided) * 100)))}`}
          </Text>
        )}
      </View>
      {signedIn ? (
        <Segmented
          values={[
            { key: "recent", label: "최근" },
            { key: "saved", label: "저장 목록" },
            { key: "public", label: "공개" },
          ]}
          value={tab}
          onChange={(value) => {
            setTab(value as Tab);
            setExpanded(false);
          }}
        />
      ) : (
        <Text style={styles.muted}>{t("공개 리플레이입니다. 로그인하면 내 전적과 저장한 리플레이도 보입니다.")}</Text>
      )}
      <View style={recordStyles.filters}>
        {RECORD_KINDS.map((item) => (
          <Chip
            key={"kind" + item.key}
            label={item.label}
            selected={kind === item.key}
            onPress={() => {
              setKind(item.key);
              setExpanded(false);
            }}
          />
        ))}
      </View>
      {tab !== "public" && (
        <View style={recordStyles.filters}>
          {RECORD_RESULT_FILTERS.map((item) => (
            <Chip
              key={"result" + item.key}
              label={item.label}
              selected={result === item.key}
              onPress={() => {
                setResult(item.key);
                setExpanded(false);
              }}
            />
          ))}
        </View>
      )}
      {tab === "public" && (
        <Input
          accessibilityLabel={t("공개 리플레이 찾기")}
          placeholder={t("제목, 플레이어, 캐릭터로 찾기")}
          value={query}
          onChangeText={setQuery}
          autoCorrect={false}
        />
      )}
      {failed ? (
        <Text style={styles.muted}>{t("기록을 불러오지 못했습니다.")}</Text>
      ) : !source ? (
        <Text style={styles.muted}>{t("불러오는 중…")}</Text>
      ) : !rows.length ? (
        <Text style={styles.muted}>{t(empty)}</Text>
      ) : (
        shown.map((row) => (
          <RecordRow
            key={`${tab}-${row.token}-${row.side}`}
            row={tab === "public" ? { ...row, public: false } : row}
            titled={tab !== "recent"}
            characterOf={characterOf}
          />
        ))
      )}
      {tab !== "public" && rows.length > FIRST_ROWS && (
        <Button label={expanded ? "접기" : "더 보기"} size="sm" onPress={() => setExpanded((value) => !value)} />
      )}
      {tab === "public" && next != null && <Button label="더 보기" size="sm" onPress={() => loadPublic(next)} />}
      {tab === "recent" && (
        <Text style={styles.muted}>{t("리플레이는 30일 동안 볼 수 있습니다. 저장하면 계속 남습니다.")}</Text>
      )}
    </View>
  );
}

const recordStyles = StyleSheet.create({
  filters: { flexDirection: "row", flexWrap: "wrap", gap: space.xs },
  row: { flexDirection: "row", alignItems: "center", gap: space.sm, paddingVertical: space.xs },
  result: { width: 44, fontSize: 13, fontWeight: "800", textAlign: "center" },
});
