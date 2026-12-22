import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Share, StyleSheet, Text, View } from "react-native";
import { router, useFocusEffect } from "expo-router";
import * as Haptics from "expo-haptics";
import { ApiError } from "../src/api";
import {
  chooseRoomDeck,
  createBattle,
  createPractice,
  fetchTutorials,
  rememberTutorial,
  startTutorial,
  startedTutorials,
  createRoom,
  fetchAiDecks,
  fetchPublicDecks,
  fetchActiveGames,
  fetchPublicRooms,
  fetchRecords,
  joinRoom,
  joinedRoom,
  lastBattle,
  leaveRoom,
  quickMatch,
  quickStatus,
  rememberBattle,
  rememberQuickFormat,
  rememberRoom,
  roomState,
  savedQuickFormat,
  savedDeckListView,
  rememberDeckListView,
  setRoomReady,
  setRoomPublic,
  type ActiveGame,
  type AiDeck,
  type BattleMode,
  type BattleRecords,
  type LastBattle,
} from "../src/battle";
import {
  MATCH_FORMATS,
  createdAgo,
  publicRoomRules,
  matchFormatLabel,
  matchFormatsLabel,
  savedFormats,
  toggleFormat,
  mySeat,
  normalizeRoomCode,
  roomOptionsText,
  roomOutcome,
  seatDeckText,
  type JoinedRoom,
  type MatchFormat,
  type PublicRoom,
  type QuickStatus,
  type RoomKind,
  type RoomResponse,
  type RoomSeat,
  type RoomView,
} from "../src/battle-room";
import {
  TUTORIAL_LEVEL_LABELS,
  canStartPractice,
  groupTutorials,
  nextTutorial,
  type TutorialLesson,
} from "../src/battle-training";
import { useApp } from "../src/provider";
import {
  DECK_SCOPES,
  DECK_SORTS,
  DEFAULT_DECK_LIST_VIEW,
  activeCharacter,
  arrangeDecks,
  deckCharacters,
  type DeckListView,
} from "../src/deck-list-view";
import {
  Badge,
  Button,
  Chip,
  Choices,
  Icon,
  Input,
  Notice,
  Segmented,
  colors,
  radius,
  space,
  styles,
} from "../src/ui";
import { BottomSheet, CharacterAvatar, PlayerSlot, Versus } from "../src/character-picker";
import type { Character } from "../src/types";

interface DeckOption {
  id: number;
  name: string;
  character_id: number;
  note?: string;
}

type Tab = "ai" | RoomKind | "practice";

const AI_ACCENT = "#5fc8c0";
const TIMERS = [0, 10, 15, 30, 45, 60, 90, 120];
const POLL_MS = 1500;
/** 퀵 매치 메뉴의 대기 인원 갱신 주기 */
const QUICK_COUNT_MS = 5000;
const PUBLIC_ROOMS_MS = 10000;

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail;
    if (detail && typeof detail === "object" && "error" in detail) return String(detail.error);
    if (error.status === 401 || error.status === 403) return "덱을 볼 권한이 없습니다. 로그인 상태를 확인해 주세요.";
  }
  return error instanceof Error ? error.message : String(error);
}

function DeckRow({
  deck,
  selected,
  character,
  characterName,
  onPress,
}: {
  deck: DeckOption;
  selected: boolean;
  character?: Character;
  characterName: string;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ selected }}
      accessibilityLabel={`${characterName} · ${deck.name}`}
      onPress={onPress}
      style={({ pressed }) => [
        battleStyles.deckRow,
        selected && battleStyles.deckRowSelected,
        pressed && { opacity: 0.8 },
      ]}
    >
      <CharacterAvatar character={character} size={44} selected={selected} />
      <View style={{ flex: 1 }}>
        <Text style={battleStyles.deckName} numberOfLines={1}>
          {deck.name}
        </Text>
        <Text style={styles.muted} numberOfLines={1}>
          {characterName}
          {deck.note ? ` · ${deck.note}` : ""}
        </Text>
      </View>
      {selected && <Icon name="checkmark-circle" size={22} color={colors.accent} />}
    </Pressable>
  );
}

/** 등록된 AI 상대 한 줄: 캐릭터 얼굴, 이름, 캐릭터 · 성향, 설명(웹 로비 AIDeckPicker와 같은 내용) */
function AiDeckRow({
  ai,
  selected,
  character,
  characterName,
  onPress,
}: {
  ai: AiDeck;
  selected: boolean;
  character?: Character;
  characterName: string;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ selected }}
      accessibilityLabel={`${ai.name} · ${characterName} · ${ai.style_label}`}
      onPress={onPress}
      style={({ pressed }) => [
        battleStyles.deckRow,
        selected && battleStyles.aiRowSelected,
        pressed && { opacity: 0.8 },
      ]}
    >
      <CharacterAvatar character={character} size={52} selected={selected} ring={AI_ACCENT} />
      <View style={{ flex: 1 }}>
        <Text style={battleStyles.deckName} numberOfLines={1}>
          {ai.name}
        </Text>
        <Text style={styles.muted} numberOfLines={1}>
          {characterName} · {ai.style_label}
        </Text>
        {ai.description ? (
          <Text style={[styles.muted, { fontSize: 12 }]} numberOfLines={2}>
            {ai.description}
          </Text>
        ) : null}
      </View>
      {selected && <Icon name="checkmark-circle" size={22} color={AI_ACCENT} />}
    </Pressable>
  );
}

function TimerChoices({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  return (
    <View>
      <Text style={[styles.muted, { marginBottom: 6 }]}>{label}</Text>
      <Choices
        values={TIMERS.map((seconds) => ({ key: String(seconds), label: seconds ? `${seconds}초` : "없음" }))}
        value={String(value)}
        onChange={(v) => onChange(Number(v))}
      />
    </View>
  );
}

/**
 * 참가 중인 방(퀵 매치 포함)을 1.5초마다 갱신하고, 대전이 시작되면 onStart로 내 좌석 주소를 넘긴다.
 * 참가 정보(코드·자리 토큰)는 기기에 저장해 화면을 떠났다 와도 이어진다.
 */
function useRoom(onStart: (url: string, room: RoomView) => void) {
  const [joined, setJoined] = useState<JoinedRoom | null>(null);
  const [room, setRoom] = useState<RoomView | null>(null);
  const [closed, setClosed] = useState(false);
  const [error, setError] = useState("");
  // 나가기·시작 뒤에 도착한 이전 응답은 버린다.
  const generation = useRef(0);
  const startRef = useRef(onStart);
  startRef.current = onStart;

  useEffect(() => {
    joinedRoom().then((saved) => {
      if (saved) setJoined(saved);
    });
  }, []);

  const reset = useCallback(() => {
    generation.current += 1;
    setJoined(null);
    setRoom(null);
    void rememberRoom(null);
  }, []);

  const apply = useCallback(
    (data: RoomResponse, kind: RoomKind, from: number) => {
      if (from !== generation.current) return;
      const outcome = roomOutcome(data.room);
      if (outcome.kind === "closed") {
        reset();
        setClosed(true);
        return;
      }
      if (outcome.kind === "play") {
        reset();
        startRef.current(outcome.url, data.room);
        return;
      }
      const next: JoinedRoom = { code: data.room.code, token: data.token, kind };
      setClosed(false);
      setJoined((current) => (current?.code === next.code && current.token === next.token ? current : next));
      setRoom(data.room);
      void rememberRoom(next);
    },
    [reset],
  );

  useEffect(() => {
    if (!joined) return;
    const from = generation.current;
    let alive = true;
    const tick = async () => {
      try {
        const data = await roomState(joined);
        if (alive) apply(data, data.room.kind === "room" ? "room" : joined.kind, from);
      } catch (exception) {
        if (!alive) return;
        // 방을 찾을 수 없으면(만료·정리됨) 기다림을 끝낸다.
        if (exception instanceof ApiError && exception.status === 400) {
          reset();
          setClosed(true);
        } else setError(errorText(exception));
      }
    };
    void tick();
    const timer = setInterval(tick, POLL_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [joined, apply, reset]);

  /** 방을 만들거나 참가하는 요청(퀵 매치 포함) */
  const enter = async (kind: RoomKind, call: () => Promise<RoomResponse>) => {
    setError("");
    setClosed(false);
    const from = generation.current;
    try {
      const data = await call();
      // 퀵 매치가 공개 방의 빈자리에 넣어 주면 응답 kind가 "room"이다. 그 방은 방 탭의 대기실로 이어 간다.
      apply(data, data.room.kind === "room" ? "room" : kind, from);
    } catch (exception) {
      setError(errorText(exception));
    }
  };

  /** 참가 중인 방에 대한 요청(덱 · 준비) */
  const act = async (call: (room: JoinedRoom) => Promise<RoomResponse>) => {
    if (!joined) return;
    setError("");
    const from = generation.current;
    try {
      apply(await call(joined), joined.kind, from);
    } catch (exception) {
      setError(errorText(exception));
    }
  };

  const leave = async () => {
    const current = joined;
    reset();
    setError("");
    if (!current) return;
    try {
      const data = await leaveRoom(current);
      // 취소하는 사이 짝이 지어졌으면 상대가 혼자 남지 않게 대전으로 옮긴다.
      const outcome = roomOutcome(data.room);
      if (current.kind === "quick" && outcome.kind === "play") startRef.current(outcome.url, data.room);
    } catch {
      /* 이미 닫힌 방이어도 화면에서는 나간다 */
    }
  };

  return { joined, room, closed, error, enter, act, leave };
}

function SeatCard({ seat, label, character }: { seat: RoomSeat; label: string; character?: Character }) {
  const { t } = useApp();
  return (
    <View style={[battleStyles.seat, seat.me && { borderColor: colors.accent }]}>
      <Text style={battleStyles.seatLabel}>{t(label)}</Text>
      <CharacterAvatar character={seat.present ? character : null} size={56} selected={!!seat.me} dim={!seat.present} />
      {seat.present && (
        <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
          {seat.name || t("플레이어")}
        </Text>
      )}
      <Text style={[styles.muted, { textAlign: "center" }]} numberOfLines={2}>
        {t(seatDeckText(seat))}
      </Text>
      {seat.present && <Badge label={seat.ready ? "준비 완료" : "준비 전"} tone={seat.ready ? "success" : "neutral"} />}
    </View>
  );
}

/**
 * 대전: AI와 대전 · 방 · 퀵 매치. 웹 로비(/battlelog/play/)와 같은 방식이다.
 * 사람끼리 대전은 각자 자기 덱만 고른다(서버 battlelog/play_rooms.py). 덱은 서버에 저장된(동기화된) 덱만 쓸 수 있다.
 * 대전 화면은 WebView(/play)로 연다.
 */
const RECORD_RESULTS: Record<string, string> = {
  win: "승리",
  loss: "패배",
  draw: "무승부",
  abandoned: "중단",
  playing: "진행 중",
};

/**
 * 최근 전적(서버 battlelog/play_records.py). 로그인한 계정만 보인다.
 * 리플레이가 남은 게임은 눌러서 대전 화면(WebView)으로 다시 본다.
 */
function RecordList({ characterOf }: { characterOf: (id?: number | null) => Character | undefined }) {
  const { user, t } = useApp();
  const [data, setData] = useState<BattleRecords | null>(null);
  const [expanded, setExpanded] = useState(false);
  // 상대 종류 필터: 전체 · 플레이어(사람끼리) · AI
  const [kind, setKind] = useState<"all" | "pvp" | "ai">("all");

  useFocusEffect(
    React.useCallback(() => {
      if (!user) {
        setData(null);
        return;
      }
      let alive = true;
      fetchRecords()
        .then((loaded) => alive && setData(loaded))
        .catch(() => alive && setData(null));
      return () => {
        alive = false;
      };
    }, [user?.id]),
  );

  if (!user || !data || data.login_required) return null;
  const filtered = kind === "all" ? data.records : data.records.filter((row) => row.kind === kind);
  const rows = expanded ? filtered : filtered.slice(0, 5);
  // 고른 상대 종류의 승패. 승률은 무승부를 빼고 센다.
  const summary = kind === "all" ? data.summary : data.summary_by_kind?.[kind];
  const decided = summary ? summary.win + summary.loss : 0;
  return (
    <View style={[styles.panel, { marginTop: space.lg }]}>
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
      {data.records.length > 0 && (
        <Segmented
          values={[
            { key: "all", label: "전체" },
            { key: "pvp", label: "플레이어" },
            { key: "ai", label: "AI" },
          ]}
          value={kind}
          onChange={(value) => {
            setKind(value as typeof kind);
            setExpanded(false);
          }}
        />
      )}
      {!filtered.length ? (
        <Text style={styles.muted}>
          {data.records.length
            ? t("조건에 맞는 게임이 없습니다.")
            : t("아직 기록된 게임이 없습니다. 로그인한 채로 대전하면 전적과 리플레이가 남습니다.")}
        </Text>
      ) : (
        rows.map((row) => {
          const color = row.result === "win" ? "#2fd58a" : row.result === "loss" ? "#ff7b7b" : colors.muted;
          const details = [
            row.kind === "ai" ? "AI" : "",
            row.started_at ? new Date(row.started_at).toLocaleDateString() : "",
            row.turns > 0 ? t("{n}턴").replace("{n}", String(row.turns)) : "",
          ].filter(Boolean);
          return (
            <Pressable
              key={row.token}
              accessibilityRole={row.replay ? "button" : undefined}
              disabled={!row.replay}
              onPress={() => router.push({ pathname: "/play", params: { url: row.replay_url } })}
              style={battleStyles.recordRow}
            >
              <Text style={[battleStyles.recordResult, { color }]}>{t(RECORD_RESULTS[row.result] ?? row.result)}</Text>
              <CharacterAvatar character={characterOf(row.me.character.id)} size={32} />
              <View style={{ flex: 1 }}>
                <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
                  {`vs ${row.opponent.name}`}
                </Text>
                <Text style={styles.muted} numberOfLines={1}>
                  {details.join(" · ")}
                </Text>
              </View>
              <CharacterAvatar character={characterOf(row.opponent.character.id)} size={32} />
              {row.replay && <Icon name="play-circle-outline" size={22} color={colors.accent} />}
            </Pressable>
          );
        })
      )}
      {filtered.length > 5 && (
        <Button label={expanded ? "접기" : "더 보기"} size="sm" onPress={() => setExpanded((value) => !value)} />
      )}
      <Text style={styles.muted}>{t("리플레이는 30일 동안 볼 수 있습니다.")}</Text>
    </View>
  );
}

export default function Battle() {
  const { decks, catalog, language, user, bookmarks, t } = useApp();
  const [tab, setTab] = useState<Tab>("ai");
  const [mine, setMine] = useState<number | null>(null);
  // AI 상대: 운영진이 등록한 AI 목록(웹 로비와 같은 목록)에서 고른다. null은 불러오는 중.
  const [aiDecks, setAiDecks] = useState<AiDeck[] | null>(null);
  const [aiFailed, setAiFailed] = useState(false);
  const [aiDeck, setAiDeck] = useState<AiDeck | null>(null);
  const [aiReadyTimer, setAiReadyTimer] = useState(10);
  const [aiEffectTimer, setAiEffectTimer] = useState(30);
  // 훈련장: 내 덱과 상대 덱(내 덱·공개 덱 어느 것이든)을 골라 한 사람이 양쪽을 조작한다.
  const [practiceOpponent, setPracticeOpponent] = useState<number | null>(null);
  // 튜토리얼 단원 목록(null은 불러오는 중)과 이 기기에서 시작한 단원.
  const [tutorials, setTutorials] = useState<TutorialLesson[] | null>(null);
  const [tutorialsFailed, setTutorialsFailed] = useState(false);
  const [tutorialsOpen, setTutorialsOpen] = useState(false);
  const [tutorialsStarted, setTutorialsStarted] = useState<Record<string, number>>({});
  const [mode, setMode] = useState<BattleMode>("automatic");
  const [readyTimer, setReadyTimer] = useState(10);
  const [effectTimer, setEffectTimer] = useState(30);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [resume, setResume] = useState<LastBattle | null>(null);
  // 계정이 앉은 진행 중인 대전(다른 기기에서 시작한 것 포함). 있으면 이 기기의 기억(resume)보다 우선한다.
  const [activeGames, setActiveGames] = useState<ActiveGame[]>([]);
  const [waitingSince, setWaitingSince] = useState(() => Date.now());
  const [, setClock] = useState(0);
  // 퀵 매치 진행 방식. 웹 로비처럼 마지막에 고른 방식을 기억한다.
  // 여러 개를 고르면 그중 어느 방식이든 매칭된다.
  const [quickFormats, setQuickFormats] = useState<MatchFormat[]>(["single"]);
  const [quickCounts, setQuickCounts] = useState<QuickStatus | null>(null);
  // 방 만들기의 공개 범위(기본 비공개)와 공개 방 목록(null은 불러오는 중).
  const [isPublic, setIsPublic] = useState(false);
  const [publicRooms, setPublicRooms] = useState<PublicRoom[] | null>(null);
  const [publicRoomsFailed, setPublicRoomsFailed] = useState(false);
  const [publicRoomsLoading, setPublicRoomsLoading] = useState(false);
  const [publicRoomsAt, setPublicRoomsAt] = useState(() => Date.now());

  // 덱 고르기 목록의 필터·정렬. 앱 설정에 남겨 다음에도 쓴다.
  const [deckView, setDeckViewState] = useState<DeckListView>(DEFAULT_DECK_LIST_VIEW);
  useEffect(() => {
    savedDeckListView().then(setDeckViewState);
  }, []);
  const setDeckView = (next: Partial<DeckListView>) =>
    setDeckViewState((current) => {
      const merged = { ...current, ...next };
      void rememberDeckListView(merged);
      return merged;
    });

  useEffect(() => {
    savedQuickFormat().then((saved) => {
      const formats = savedFormats(saved);
      if (formats) setQuickFormats(formats);
    });
  }, []);

  useFocusEffect(
    React.useCallback(() => {
      lastBattle().then(setResume);
      if (!user) {
        setActiveGames([]);
        return;
      }
      let alive = true;
      fetchActiveGames()
        .then((data) => alive && setActiveGames(data.games ?? []))
        .catch(() => alive && setActiveGames([]));
      return () => {
        alive = false;
      };
    }, [user?.id]),
  );

  const characterName = (id: number) =>
    catalog?.characters.find((c) => c.id === id)?.localized?.[language]?.name ?? `#${id}`;
  const characterOf = (id?: number | null) => catalog?.characters.find((c) => c.id === id);
  // 방 좌석에는 캐릭터 이름만 오므로 이름으로 얼굴을 찾는다.
  const characterNamed = (name?: string | null) =>
    name
      ? catalog?.characters.find((c) =>
          Object.values(c.localized || {}).some((l: any) => l?.name === name),
        )
      : undefined;
  const [picker, setPicker] = useState<{
    title: string;
    selected: number | null | undefined;
    onPick: (id: number) => void;
  } | null>(null);

  // 서버 id가 있는(동기화된) 덱만 대전에 쓸 수 있다.
  const synced: DeckOption[] = useMemo(
    () =>
      decks
        .filter((deck) => deck.id && !deck.deleted)
        .map((deck) => ({ id: deck.id!, name: deck.name, character_id: deck.character_id })),
    [decks],
  );
  const unsynced = decks.filter((deck) => !deck.id && !deck.deleted).length;
  const deckCharacterIds = deckCharacters(synced, characterName);
  const deckCharacter = activeCharacter(synced, deckView);
  const arrangedDecks = arrangeDecks(synced, deckView, characterName, bookmarks);
  const publicScope = deckView.scope === "public";

  // 공개 덱: 서버가 캐릭터로 거르고 정렬한 첫 쪽. null은 불러오는 중, 실패하면 빈 목록이다.
  // 고른 공개 덱은 목록이 바뀌어도 이름이 보이도록 따로 기억한다.
  const [publicDecks, setPublicDecks] = useState<DeckOption[] | null>(null);
  const [publicFailed, setPublicFailed] = useState(false);
  const [knownDecks, setKnownDecks] = useState<Record<number, DeckOption>>({});
  const pickerOpen = !!picker;
  useEffect(() => {
    if (!pickerOpen || !publicScope) return;
    let alive = true;
    setPublicDecks(null);
    setPublicFailed(false);
    fetchPublicDecks(deckView, !!user)
      .then((rows) => {
        if (!alive) return;
        const options = rows.map((row) => ({
          id: row.id,
          name: row.name,
          character_id: row.character_id,
          note: row.author?.username,
        }));
        setPublicDecks(options);
        setKnownDecks((current) => ({ ...current, ...Object.fromEntries(options.map((deck) => [deck.id, deck])) }));
      })
      .catch(() => {
        if (!alive) return;
        setPublicDecks([]);
        setPublicFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [pickerOpen, publicScope, deckView.sort, deckView.character, user?.id]);
  const deckById = (id: number | null | undefined) =>
    id == null ? undefined : synced.find((d) => d.id === id) ?? knownDecks[id];
  // 공개 덱 범위에서는 앱 카탈로그의 모든 캐릭터로 거를 수 있다.
  const filterCharacterIds = publicScope
    ? (catalog?.characters ?? [])
        .map((c) => c.id)
        .sort((a, b) => characterName(a).localeCompare(characterName(b)))
    : deckCharacterIds;
  const filterCharacter = publicScope ? deckView.character : deckCharacter;
  const shownDecks = publicScope ? publicDecks ?? [] : arrangedDecks;

  const openSeat = async (url: string, label: string) => {
    await rememberBattle(url, label);
    setResume(await lastBattle());
    router.push({ pathname: "/play", params: { url } });
  };

  const lobby = useRoom((url, started) => {
    if (started.kind === "quick") void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => undefined);
    const kind =
      started.kind === "quick"
        ? `퀵 매치 · ${t(matchFormatLabel(started.options.format))}`
        : started.options.mode === "manual"
          ? "수동 대전"
          : "친구 대전";
    void openSeat(url, `${mySeat(started).deck?.character ?? ""} · ${kind}`);
  });
  const { joined, room } = lobby;

  // 저장된 방으로 이어질 때 그 탭을 연다.
  useEffect(() => {
    if (joined) setTab(joined.kind);
  }, [joined?.kind]); // eslint-disable-line react-hooks/exhaustive-deps

  const quickWaiting = joined?.kind === "quick" && room?.status === "waiting";
  useEffect(() => {
    if (!quickWaiting) return;
    const timer = setInterval(() => setClock((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [quickWaiting]);

  // 퀵 매치 메뉴: 진행 방식별로 지금 기다리는 플레이어 수. 대기 중에는 방 응답(quick_waiting)을 쓴다.
  const quickIdle = tab === "quick" && !joined;
  useEffect(() => {
    if (!quickIdle) return;
    let alive = true;
    const load = () =>
      quickStatus()
        .then((data) => {
          if (alive) setQuickCounts({ waiting: Number(data.waiting ?? 0), formats: data.formats });
        })
        .catch(() => undefined);
    void load();
    const timer = setInterval(load, QUICK_COUNT_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [quickIdle]);

  // 공개 방 목록: 방 탭에서 방에 들어가 있지 않을 때 10초마다, 또는 "새로고침"으로 읽는다.
  const roomIdle = tab === "room" && !joined;
  const loadPublicRooms = useCallback(() => {
    setPublicRoomsLoading(true);
    return fetchPublicRooms()
      .then((rows) => {
        setPublicRooms(rows);
        setPublicRoomsFailed(false);
      })
      .catch(() => setPublicRoomsFailed(true))
      .finally(() => {
        setPublicRoomsAt(Date.now());
        setPublicRoomsLoading(false);
      });
  }, []);
  useEffect(() => {
    if (!roomIdle) return;
    void loadPublicRooms();
    const timer = setInterval(() => void loadPublicRooms(), PUBLIC_ROOMS_MS);
    return () => clearInterval(timer);
  }, [roomIdle, loadPublicRooms]);

  // 방장: 공개 방에 상대가 들어오면 진동으로 알린다(목록·퀵 매치로 모르는 사람이 들어온다).
  const guestPresent = !!room?.seats.guest.present;
  const hadGuest = useRef(guestPresent);
  useEffect(() => {
    if (guestPresent && !hadGuest.current && room?.seat === "host" && room.status === "waiting") {
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => undefined);
    }
    hadGuest.current = guestPresent;
  }, [guestPresent]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadAiDecks = useCallback(() => {
    setAiFailed(false);
    fetchAiDecks(language)
      .then((rows) => {
        setAiDecks(rows);
        // 고른 AI가 목록에서 빠졌으면(비활성화) 선택을 푼다.
        setAiDeck((current) => (current ? rows.find((row) => row.id === current.id) ?? null : null));
      })
      .catch(() => setAiFailed(true));
  }, [language]);

  useEffect(() => {
    if (tab === "ai") loadAiDecks();
  }, [tab, loadAiDecks]);

  const loadTutorials = useCallback(() => {
    setTutorialsFailed(false);
    fetchTutorials(language)
      .then(setTutorials)
      .catch(() => setTutorialsFailed(true));
    startedTutorials().then(setTutorialsStarted).catch(() => undefined);
  }, [language]);
  useEffect(() => {
    loadTutorials();
  }, [loadTutorials]);

  const openTutorial = async (lesson: TutorialLesson) => {
    setBusy(true);
    setError("");
    try {
      const session = await startTutorial(lesson.id);
      await rememberTutorial(lesson.id);
      setTutorialsStarted(await startedTutorials());
      await openSeat(session.urls.p1, `${t("튜토리얼")} · ${lesson.title}`);
    } catch (exception) {
      setError(errorText(exception));
    } finally {
      setBusy(false);
    }
  };

  const startPractice = async () => {
    if (!mine || !practiceOpponent) return;
    setBusy(true);
    setError("");
    try {
      const session = await createPractice(mine, practiceOpponent);
      const opponentDeck = deckById(practiceOpponent);
      await openSeat(
        session.urls.p1,
        `${characterName(deckById(mine)?.character_id ?? 0)} vs ${opponentDeck ? characterName(opponentDeck.character_id) : ""} · ${t("훈련장")}`,
      );
    } catch (exception) {
      setError(errorText(exception));
    } finally {
      setBusy(false);
    }
  };

  const startAi = async () => {
    if (!mine || !aiDeck) return;
    setBusy(true);
    setError("");
    try {
      const session = await createBattle({
        p1_deck: mine,
        ai_deck: aiDeck.id,
        opponent: "ai",
        mode: "automatic",
        ready_timeout_seconds: aiReadyTimer,
        effect_timeout_seconds: aiEffectTimer,
      });
      await openSeat(
        session.urls.p1,
        `${characterName(deckById(mine)?.character_id ?? 0)} vs ${aiDeck.name} · AI 대전`,
      );
    } catch (exception) {
      setError(errorText(exception));
    } finally {
      setBusy(false);
    }
  };

  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    try {
      await task();
    } finally {
      setBusy(false);
    }
  };

  const myDecks = (selected: number | null | undefined, onPress: (id: number) => void) => (
    <>
      <View style={battleStyles.deckScope}>
        <Segmented
          values={DECK_SCOPES}
          value={deckView.scope}
          onChange={(scope) => setDeckView({ scope: scope === "public" ? "public" : "mine" })}
        />
      </View>
      {!publicScope && !user && <Notice text={t("로그인하고 덱을 동기화하면 내 덱으로 대전할 수 있습니다.")} />}
      {!publicScope && user && !synced.length && (
        <Notice text={t("서버에 저장된 덱이 없습니다. 덱 화면에서 덱을 만들어 주세요.")} />
      )}
      {(publicScope || synced.length > 1) && (
        <View style={battleStyles.deckTools}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={battleStyles.deckToolRow}>
            {DECK_SORTS.map((item) => (
              <Chip
                key={item.key}
                label={item.label}
                selected={deckView.sort === item.key}
                onPress={() => setDeckView({ sort: item.key })}
              />
            ))}
          </ScrollView>
          {filterCharacterIds.length > 1 && (
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={battleStyles.deckToolRow}>
              <Chip
                label="모든 캐릭터"
                selected={filterCharacter == null}
                onPress={() => setDeckView({ character: null })}
              />
              {filterCharacterIds.map((id) => (
                <Chip
                  key={id}
                  label={characterName(id)}
                  selected={filterCharacter === id}
                  onPress={() => setDeckView({ character: id })}
                />
              ))}
            </ScrollView>
          )}
        </View>
      )}
      {publicScope && publicDecks == null && <ActivityIndicator color={colors.accent} style={{ marginVertical: space.md }} />}
      {publicScope && publicFailed && <Text style={styles.muted}>{t("공개 덱을 불러오지 못했습니다.")}</Text>}
      {publicScope && publicDecks?.length === 0 && !publicFailed && (
        <Text style={styles.muted}>{t("찾은 덱이 없습니다.")}</Text>
      )}
      {shownDecks.map((deck) => (
        <DeckRow
          key={deck.id}
          deck={deck}
          selected={selected === deck.id}
          character={characterOf(deck.character_id)}
          characterName={characterName(deck.character_id)}
          onPress={() => onPress(deck.id)}
        />
      ))}
      {!publicScope && unsynced > 0 && <Text style={styles.muted}>{t(`동기화되지 않은 덱 ${unsynced}개는 대전에 쓸 수 없습니다.`)}</Text>}
    </>
  );

  const deckSlot = (
    label: string,
    selected: number | null | undefined,
    onPick: (id: number) => void,
    accent?: string,
  ) => {
    const deck = deckById(selected);
    return (
      <PlayerSlot
        label={label}
        accent={accent}
        character={characterOf(deck?.character_id)}
        title={deck ? deck.name : t("덱 선택")}
        subtitle={deck ? characterName(deck.character_id) : t("눌러서 덱을 고릅니다.")}
        onPress={() => setPicker({ title: "덱 선택", selected, onPick })}
      />
    );
  };
  // 앱 카탈로그에 아직 없는 캐릭터면 서버가 준 이름을 쓴다.
  const aiCharacterName = (ai: AiDeck) =>
    characterOf(ai.character_id) ? characterName(ai.character_id) : ai.character;

  const aiTab = (
    <>
      {!user && <Notice text={t("로그인하고 덱을 동기화하면 내 덱으로 대전할 수 있습니다.")} />}
      {user && !synced.length && <Notice text={t("서버에 저장된 덱이 없습니다. 덱 화면에서 덱을 만들어 주세요.")} />}
      <View style={battleStyles.versus}>
        {deckSlot("나", mine, setMine)}
        <Versus />
        <PlayerSlot
          label="AI"
          accent={AI_ACCENT}
          character={characterOf(aiDeck?.character_id)}
          title={aiDeck ? aiDeck.name : t("AI 선택")}
          subtitle={aiDeck ? `${aiCharacterName(aiDeck)} · ${aiDeck.style_label}` : t("아래에서 상대를 고릅니다.")}
        />
      </View>
      <Text style={[styles.title, { marginBottom: space.sm }]}>{t("AI 상대")}</Text>
      {aiFailed ? (
        <View style={[styles.panel, { gap: space.sm }]}>
          <Text style={styles.muted}>{t("AI 목록을 불러오지 못했습니다.")}</Text>
          <Button label="다시 시도" icon="refresh" size="sm" onPress={loadAiDecks} />
        </View>
      ) : aiDecks === null ? (
        <ActivityIndicator color={colors.accent} style={{ marginVertical: space.md }} />
      ) : !aiDecks.length ? (
        <Notice text={t("등록된 AI 덱이 없습니다.")} />
      ) : (
        aiDecks.map((ai) => (
          <AiDeckRow
            key={ai.id}
            ai={ai}
            selected={aiDeck?.id === ai.id}
            character={characterOf(ai.character_id)}
            characterName={aiCharacterName(ai)}
            onPress={() => setAiDeck(ai)}
          />
        ))
      )}
      <View style={[styles.panel, { marginTop: space.sm }]}>
        <TimerChoices label={t("레디 제한 시간")} value={aiReadyTimer} onChange={setAiReadyTimer} />
        <TimerChoices label={t("효과 선택 제한 시간")} value={aiEffectTimer} onChange={setAiEffectTimer} />
      </View>
      {error ? <Notice text={error} /> : null}
      <Button
        label={busy ? "만드는 중…" : "대전 시작"}
        icon="flash"
        variant="primary"
        block
        loading={busy}
        disabled={!mine || !aiDeck}
        onPress={startAi}
      />
    </>
  );

  const practiceTab = (
    <>
      {!user && <Notice text={t("훈련장은 로그인한 뒤 이용할 수 있습니다.")} />}
      {user && !synced.length && <Notice text={t("서버에 저장된 덱이 없습니다. 덱 화면에서 덱을 만들어 주세요.")} />}
      <View style={battleStyles.versus}>
        {deckSlot("내 덱", mine, setMine)}
        <Versus />
        {deckSlot("상대 덱", practiceOpponent, setPracticeOpponent, AI_ACCENT)}
      </View>
      <View style={[styles.panel, { gap: 4 }]}>
        <Text style={[styles.text, { fontWeight: "700" }]}>{t("훈련장")}</Text>
        <Text style={styles.muted}>
          {t("양쪽 카드를 모두 직접 조작합니다. 카드의 영역을 정하고, 양쪽 배틀 존에 기술을 1장씩 놓으면 자동 판정을 시작할 수 있습니다.")}
        </Text>
        <Text style={styles.muted}>{t("상대 덱은 내 덱이나 공개 덱에서 고를 수 있습니다.")}</Text>
      </View>
      {error ? <Notice text={error} /> : null}
      <Button
        label={busy ? "만드는 중…" : "훈련장 열기"}
        icon="construct-outline"
        variant="primary"
        block
        loading={busy}
        disabled={!canStartPractice(!!user, mine, practiceOpponent)}
        onPress={startPractice}
      />
    </>
  );

  const tutorialGroups = groupTutorials(tutorials ?? []);
  const upcomingTutorial = nextTutorial(tutorials ?? [], tutorialsStarted);
  const tutorialCard =
    tutorialsFailed || (tutorials && !upcomingTutorial) ? null : (
      <View style={[styles.panel, { marginBottom: space.md, gap: space.sm }]}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <Icon name="school-outline" size={22} color={colors.accent} />
          <View style={{ flex: 1 }}>
            <Text style={[styles.text, { fontWeight: "700" }]}>{t("튜토리얼")}</Text>
            <Text style={styles.muted} numberOfLines={1}>
              {upcomingTutorial
                ? (tutorialsStarted[upcomingTutorial.id] ? t("다시 하기") : t("다음 단원")) + " · " + upcomingTutorial.title
                : t("불러오는 중…")}
            </Text>
          </View>
          {upcomingTutorial && (
            <Button
              label="시작"
              size="sm"
              variant="primary"
              disabled={busy}
              onPress={() => void openTutorial(upcomingTutorial)}
            />
          )}
        </View>
        {tutorials && tutorials.length > 1 && (
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ expanded: tutorialsOpen }}
            onPress={() => setTutorialsOpen((open) => !open)}
            style={{ flexDirection: "row", alignItems: "center", gap: 4 }}
          >
            <Icon name={tutorialsOpen ? "chevron-up" : "chevron-down"} size={16} color={colors.muted} />
            <Text style={styles.muted}>{tutorialsOpen ? t("단원 목록 접기") : t("모든 단원 보기")}</Text>
          </Pressable>
        )}
        {tutorialsOpen &&
          tutorialGroups.map((group) => (
            <View key={group.level} style={{ gap: 2 }}>
              <Text style={[styles.muted, { fontWeight: "700", marginTop: 4 }]}>
                {t(TUTORIAL_LEVEL_LABELS[group.level] ?? group.level)}
              </Text>
              {group.lessons.map((lesson, index) => (
                <Pressable
                  key={lesson.id}
                  accessibilityRole="button"
                  accessibilityLabel={lesson.title}
                  disabled={busy}
                  onPress={() => void openTutorial(lesson)}
                  style={({ pressed }) => [battleStyles.lesson, pressed && { backgroundColor: colors.surface2 }]}
                >
                  <Text style={battleStyles.lessonNo}>{tutorialsStarted[lesson.id] ? "✓" : index + 1}</Text>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.text} numberOfLines={1}>
                      {lesson.title}
                    </Text>
                    {!!lesson.summary && (
                      <Text style={styles.muted} numberOfLines={2}>
                        {lesson.summary}
                      </Text>
                    )}
                  </View>
                  <Icon name="play-outline" size={16} color={colors.accent} />
                </Pressable>
              ))}
            </View>
          ))}
      </View>
    );

  const roomLobby = (current: RoomView) => {
    const me = mySeat(current);
    return (
      <>
        <View style={styles.panel}>
          <Text style={styles.muted}>{t("방 코드")}</Text>
          <Text selectable style={[styles.title, { fontSize: 30, letterSpacing: 4 }]}>
            {current.code}
          </Text>
          <Text style={[styles.muted, { marginBottom: 10 }]}>
            {t(roomOptionsText(current.options))}
            {current.options.format ? ` · ${t(matchFormatLabel(current.options.format))}` : ""}
          </Text>
          {current.public != null && (
            <View style={[styles.row, { alignItems: "center", marginBottom: 10 }]}>
              <Badge label={current.public ? "공개 방" : "비공개 방"} tone={current.public ? "success" : "neutral"} />
              {current.seat === "host" && current.status === "waiting" && (
                <Button
                  label={current.public ? "비공개로 바꾸기" : "공개로 바꾸기"}
                  size="sm"
                  onPress={() => void lobby.act((target) => setRoomPublic(target, !current.public))}
                />
              )}
            </View>
          )}
          {current.seat === "host" && current.public && !current.seats.guest.present && (
            <Text style={[styles.muted, { marginBottom: 10 }]}>{t("공개 방 목록과 퀵 매치로 상대가 들어올 수 있습니다.")}</Text>
          )}
          {current.invite_url ? (
            <Button
              label="초대 보내기"
              onPress={() =>
                Share.share({ message: `${t("루멘콘덴서 대전 방 코드")}: ${current.code}\n${current.invite_url}` })
              }
            />
          ) : null}
        </View>
        <View style={battleStyles.versus}>
          <SeatCard
            seat={current.seats.host}
            label="방장 (P1)"
            character={characterNamed(current.seats.host.deck?.character)}
          />
          <Versus />
          <SeatCard
            seat={current.seats.guest}
            label="참가자 (P2)"
            character={characterNamed(current.seats.guest.deck?.character)}
          />
        </View>
        <View style={{ flexDirection: "row", marginBottom: space.md }}>
          {deckSlot("내 덱", me.deck?.id, (id) => {
            setMine(id);
            void lobby.act((target) => chooseRoomDeck(target, id));
          })}
        </View>
        {lobby.error || current.error ? <Notice text={lobby.error || current.error} /> : null}
        <View style={styles.row}>
          <Button label={current.seat === "host" ? "방 닫기" : "나가기"} danger onPress={() => void lobby.leave()} />
          <Button
            label={me.ready ? "준비 취소" : "준비 완료"}
            icon={me.ready ? "close-circle-outline" : "checkmark-circle-outline"}
            variant={me.ready ? "secondary" : "primary"}
            style={{ flex: 1 }}
            disabled={!me.deck}
            onPress={() => void lobby.act((target) => setRoomReady(target, !me.ready))}
          />
        </View>
        <Text style={[styles.muted, { marginTop: 8 }]}>{t("두 플레이어가 모두 덱을 고르고 준비하면 대전이 시작됩니다.")}</Text>
      </>
    );
  };

  const roomTab =
    joined?.kind === "room" && room ? (
      roomLobby(room)
    ) : (
      <>
        {lobby.closed && <Notice text={t("방이 닫혔습니다.")} />}
        <View style={{ flexDirection: "row" }}>{deckSlot("내 덱", mine, setMine)}</View>
        <Text style={[styles.muted, { marginVertical: space.sm }]}>
          {t("덱은 방에 들어간 뒤에 골라도 됩니다. 상대에게는 내 덱의 캐릭터만 보입니다.")}
        </Text>
        <View style={styles.panel}>
          <Text style={styles.title}>{t("방 만들기")}</Text>
          <Choices
            values={[
              { key: "automatic", label: t("자동 판정") },
              { key: "manual", label: t("수동(샌드박스)") },
            ]}
            value={mode}
            onChange={(v) => setMode(v as BattleMode)}
          />
          {mode === "automatic" ? (
            <>
              <TimerChoices label={t("레디 제한 시간")} value={readyTimer} onChange={setReadyTimer} />
              <TimerChoices label={t("효과 선택 제한 시간")} value={effectTimer} onChange={setEffectTimer} />
            </>
          ) : (
            <Text style={[styles.muted, { marginBottom: 10 }]}>
              {t("수동 대전은 규칙을 판정하지 않습니다. 카드 이동과 HP·FP를 직접 조작합니다.")}
            </Text>
          )}
          <Text style={[styles.text, { fontWeight: "700", marginBottom: 6 }]}>{t("공개 범위")}</Text>
          <Choices
            values={[
              { key: "private", label: t("비공개 방") },
              { key: "public", label: t("공개 방") },
            ]}
            value={isPublic ? "public" : "private"}
            onChange={(v) => setIsPublic(v === "public")}
          />
          <Text style={[styles.muted, { marginBottom: 10 }]}>
            {isPublic
              ? t("공개 방은 공개 방 목록과 퀵 매치로 누구나 들어올 수 있습니다.")
              : t("비공개 방은 초대 링크나 코드로만 들어올 수 있습니다.")}
          </Text>
          <Button
            label="방 만들기"
            icon="add-circle-outline"
            variant="primary"
            block
            disabled={busy || !!joined}
            onPress={() =>
              void run(() =>
                lobby.enter("room", () =>
                  createRoom({
                    deck_id: mine ?? undefined,
                    mode,
                    ready_timeout_seconds: readyTimer,
                    effect_timeout_seconds: effectTimer,
                    public: isPublic,
                  }),
                ),
              )
            }
          />
        </View>
        <View style={styles.panel}>
          <Text style={styles.title}>{t("코드로 참가")}</Text>
          <Input
            style={{ fontSize: 22, letterSpacing: 6, textAlign: "center" }}
            value={code}
            onChangeText={(text) => setCode(normalizeRoomCode(text))}
            autoCapitalize="characters"
            autoCorrect={false}
            placeholder={t("방 코드 6자리")}
          />
          <Button
            label="참가"
            disabled={busy || !!joined || code.length < 4}
            onPress={() => void run(() => lobby.enter("room", () => joinRoom(code, mine ?? undefined)))}
          />
        </View>
        {lobby.error ? <Notice text={lobby.error} /> : null}
        <View style={styles.panel}>
          <View style={[styles.row, { alignItems: "center", justifyContent: "space-between", marginBottom: 8 }]}>
            <Text style={styles.title}>{t("공개 방 목록")}</Text>
            <Button
              label="새로고침"
              icon="refresh"
              size="sm"
              disabled={publicRoomsLoading}
              onPress={() => void loadPublicRooms()}
            />
          </View>
          {publicRoomsFailed && !publicRooms ? (
            <Text style={styles.muted}>{t("공개 방 목록을 불러오지 못했습니다.")}</Text>
          ) : publicRooms == null ? (
            <ActivityIndicator color={colors.accent} style={{ marginVertical: space.sm }} />
          ) : publicRooms.length === 0 ? (
            <Text style={styles.muted}>{t("기다리는 공개 방이 없습니다. 공개 방을 만들거나 퀵 매치를 해 보세요.")}</Text>
          ) : (
            publicRooms.map((row) => {
              const ago = createdAgo(row.created_at, publicRoomsAt);
              return (
                <View key={row.code} style={battleStyles.publicRoom}>
                  <CharacterAvatar character={characterNamed(row.character)} size={36} />
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
                      {row.character || t("덱 미정")} · {row.host_name || t("플레이어")}
                    </Text>
                    <Text style={styles.muted} numberOfLines={2}>
                      {t(publicRoomRules(row))}
                      {row.host_ready ? ` · ${t("방장 준비 완료")}` : ""}
                      {ago ? ` · ${t(ago.key).replace("{n}", String(ago.n))}` : ""}
                    </Text>
                  </View>
                  <Button
                    label={row.mine ? "내 방" : "들어가기"}
                    variant="primary"
                    size="sm"
                    disabled={busy || row.mine}
                    onPress={() => void run(() => lobby.enter("room", () => joinRoom(row.code, mine ?? undefined)))}
                  />
                </View>
              );
            })
          )}
        </View>
      </>
    );

  const quickTab = quickWaiting ? (
    <View style={[styles.panel, { alignItems: "center" }]}>
      <ActivityIndicator color={colors.accent} style={{ marginBottom: 10 }} />
      <Text style={styles.text}>
        {t("상대를 찾는 중…")} {Math.max(0, Math.floor((Date.now() - waitingSince) / 1000))}
        {t("초")}
      </Text>
      <Text style={[styles.muted, { marginBottom: room?.quick_waiting != null ? 4 : 10 }]}>
        {room?.seats.host.deck?.character} {t("덱")} ·{" "}
        {room?.options.formats?.length
          ? t(matchFormatsLabel(room.options.formats))
          : t(matchFormatLabel(room?.options.format))}{" "}
        ·{" "}
        {t("자동 판정 · 레디 10초 · 효과 선택 30초")}
      </Text>
      {room?.quick_waiting != null && (
        <Text style={[styles.muted, { marginBottom: 10 }]}>
          {t("지금 매칭 중인 플레이어")} {room.quick_waiting}
          {t("명")}
        </Text>
      )}
      <Button label="매칭 취소" danger onPress={() => void lobby.leave()} />
      {lobby.error ? <Notice text={lobby.error} /> : null}
    </View>
  ) : (
    <>
      <View style={{ flexDirection: "row" }}>{deckSlot("내 덱", mine, setMine)}</View>
      <View style={[styles.panel, { marginTop: space.md }]}>
        <Text style={[styles.text, { fontWeight: "700", marginBottom: 8 }]}>{t("진행 방식(여러 개 선택 가능)")}</Text>
        <View style={battleStyles.formats}>
          {MATCH_FORMATS.map((item) => {
            const active = quickFormats.includes(item.key);
            const waitingHere = quickCounts?.formats?.[item.key];
            return (
              <Pressable
                key={item.key}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: active }}
                onPress={() => {
                  const next = toggleFormat(quickFormats, item.key);
                  setQuickFormats(next);
                  void rememberQuickFormat(next);
                }}
                style={[battleStyles.format, active && battleStyles.formatActive]}
              >
                <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
                  <Icon
                    name={active ? "checkbox" : "square-outline"}
                    size={16}
                    color={active ? colors.accent : colors.muted}
                  />
                  <Text style={[styles.text, { fontWeight: "700" }, active && { color: colors.accent }]}>{t(item.label)}</Text>
                </View>
                <Text style={styles.muted}>{t(item.hint)}</Text>
                {waitingHere ? (
                  <Text style={[styles.muted, { color: colors.accent }]}>
                    {waitingHere}
                    {t("명 대기")}
                  </Text>
                ) : null}
              </Pressable>
            );
          })}
        </View>
        {/* 화면이 작은 기기에서도 시작 버튼이 바로 보이도록 설명은 대기 인원만 남긴다. */}
        {quickCounts != null && (
          <Text style={[styles.muted, { marginTop: 8 }]}>
            {t("지금 매칭 중인 플레이어")} {quickCounts.waiting}
            {t("명")}
          </Text>
        )}
      </View>
      {lobby.error ? <Notice text={lobby.error} /> : null}
      <Button
        label={busy ? "찾는 중…" : "퀵 매치 시작"}
        icon="search"
        variant="primary"
        block
        disabled={busy || !mine || !!joined}
        onPress={() =>
          void run(async () => {
            setWaitingSince(Date.now());
            await lobby.enter("quick", () => quickMatch(mine!, quickFormats));
          })
        }
      />
    </>
  );

  return (
    <ScrollView style={styles.screen} contentContainerStyle={{ width: "100%", maxWidth: 760, alignSelf: "center", paddingBottom: 40 }}>
      {activeGames.map((game) => (
        <View key={`${game.view_token}-${game.seat}`} style={battleStyles.resume}>
          <CharacterAvatar character={characterOf(game.opponent.character.id)} size={32} />
          <View style={{ flex: 1 }}>
            <Text style={styles.muted}>
              {game.status === "preparing"
                ? t("덱 준비 중")
                : game.turn
                  ? t("진행 중인 대전 · {n}턴").replace("{n}", String(game.turn))
                  : t("진행 중인 대전")}
            </Text>
            <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
              {`vs ${game.opponent.name}${game.kind === "ai" ? " (AI)" : ""}`}
            </Text>
          </View>
          <Button
            label="이어하기"
            variant="primary"
            size="sm"
            onPress={() => router.push({ pathname: "/play", params: { url: game.url } })}
          />
        </View>
      ))}
      {resume && !activeGames.length && (
        <View style={battleStyles.resume}>
          <Icon name="play-circle" size={28} color={colors.accent} />
          <View style={{ flex: 1 }}>
            <Text style={styles.muted}>{t("진행 중이던 대전")}</Text>
            <Text style={[styles.text, { fontWeight: "700" }]} numberOfLines={1}>
              {resume.label}
            </Text>
          </View>
          <Button
            label="이어하기"
            variant="primary"
            size="sm"
            onPress={() => router.push({ pathname: "/play", params: { url: resume.url } })}
          />
        </View>
      )}

      {tutorialCard}

      <Segmented
        values={[
          { key: "ai", label: "AI와 대전", icon: "hardware-chip-outline" },
          { key: "room", label: "방", icon: "people-outline" },
          { key: "quick", label: "퀵 매치", icon: "flash-outline" },
          { key: "practice", label: "훈련장", icon: "construct-outline" },
        ]}
        value={tab}
        onChange={(v) => {
          // 방이나 퀵 매치에 참가 중이면 다른 사람 대전 탭으로는 옮기지 않는다(먼저 나가기).
          if (joined && v !== joined.kind && v !== "ai" && v !== "practice") return;
          setTab(v as Tab);
          setError("");
        }}
      />

      {tab === "ai" && aiTab}
      {tab === "room" && roomTab}
      {tab === "quick" && quickTab}
      {tab === "practice" && practiceTab}

      <RecordList characterOf={characterOf} />

      <BottomSheet
        visible={!!picker}
        title={picker?.title || ""}
        onClose={() => setPicker(null)}
      >
        {() =>
          picker
            ? myDecks(picker.selected, (id) => {
                picker.onPick(id);
                setPicker(null);
              })
            : null
        }
      </BottomSheet>
    </ScrollView>
  );
}

const battleStyles = StyleSheet.create({
  publicRoom: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingVertical: space.sm,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.line,
  },
  deckScope: {
    marginBottom: space.sm,
  },
  deckTools: {
    gap: space.xs,
    marginBottom: space.sm,
  },
  deckToolRow: {
    gap: space.xs,
    paddingRight: space.sm,
  },
  formats: {
    flexDirection: "row",
    gap: space.sm,
  },
  format: {
    flex: 1,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    padding: space.sm,
    gap: 2,
  },
  formatActive: {
    borderColor: colors.accent,
  },
  versus: {
    flexDirection: "row",
    alignItems: "stretch",
    gap: space.sm,
    marginBottom: space.md,
  },
  deckRow: {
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
  deckRowSelected: { borderColor: colors.accent, backgroundColor: colors.accentSoft },
  aiRowSelected: { borderColor: AI_ACCENT, backgroundColor: "rgba(95, 200, 192, 0.12)" },
  deckName: { color: colors.text, fontSize: 15, fontWeight: "700" },
  seat: {
    flex: 1,
    alignItems: "center",
    gap: 6,
    padding: space.md,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.panel,
  },
  seatLabel: { color: colors.muted, fontSize: 12, fontWeight: "700" },
  recordRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingVertical: space.xs,
  },
  recordResult: { width: 44, fontSize: 13, fontWeight: "800", textAlign: "center" },
  lesson: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingVertical: space.xs,
    paddingHorizontal: space.xs,
    borderRadius: radius.sm,
  },
  lessonNo: { width: 22, color: colors.accent, fontWeight: "800", textAlign: "center" },
  resume: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    marginBottom: space.md,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.accent,
    backgroundColor: colors.accentSoft,
  },
});
