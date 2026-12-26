import { BASE_URL, request } from "./api";
import { battleTab, type BattleTab } from "./battle-room";
import type { JoinedRoom, MatchFormat, PublicRoom, QuickStatus, RoomResponse } from "./battle-room";
import { preference, setPreference } from "./storage";
import { deckListView, type DeckListView } from "./deck-list-view";
import type { TutorialLesson } from "./battle-training";

/**
 * 자동 판정 대전(시뮬레이터). 덱은 앱에서 고르고, 대전 화면은 사이트의 게임 클라이언트
 * (/battlelog/play/)를 WebView로 연다. 좌석 토큰이 주소에 들어 있어 WebView에 로그인이 필요 없다.
 */

/** practice: 훈련장(내 덱과 상대 덱을 한 사람이 모두 조작, battlelog/play_practice.py). 로그인이 필요하다. */
export type Opponent = "ai" | "human" | "practice";

export type BattleMode = "automatic" | "manual";

/** AI 난이도. auto는 내 최근 AI 대전 전적으로 서버가 강도를 맞춘다(battlelog/game/ai_difficulty.py). */
export type AiDifficulty = "auto" | "easy" | "normal" | "hard";

export const AI_DIFFICULTIES: { key: AiDifficulty; label: string }[] = [
  { key: "auto", label: "자동" },
  { key: "easy", label: "쉬움" },
  { key: "normal", label: "보통" },
  { key: "hard", label: "어려움" },
];

export interface BattleRequest {
  p1_deck: number;
  /** 사람끼리 대전(예전 방식)에서 상대 덱. AI 대전은 ai_deck을 보낸다. */
  p2_deck?: number;
  /** 운영진이 등록한 AI 상대(SimulatorAIDeck) id. 그 AI의 덱과 성향으로 대전한다. */
  ai_deck?: number | "random";
  opponent: Opponent;
  /** manual은 사람끼리만. 규칙 판정 없이 직접 조작하는 샌드박스. 훈련장은 보내지 않는다. */
  mode?: BattleMode;
  ready_timeout_seconds?: number;
  effect_timeout_seconds?: number;
  /** AI 대전만 */
  ai_difficulty?: AiDifficulty;
}

export interface BattleSession {
  view_token: string;
  seats: { p1: string; p2?: string };
  urls: { p1: string; p2?: string; viewer: string };
}

export async function createBattle(body: BattleRequest): Promise<BattleSession> {
  return request("/simulator/sessions", { method: "POST", body: JSON.stringify(body) });
}

/** 훈련장: p1 자리에서 양쪽을 조작하므로 p1 주소만 온다. */
export function createPractice(p1Deck: number, p2Deck: number): Promise<BattleSession> {
  return createBattle({ p1_deck: p1Deck, p2_deck: p2Deck, opponent: "practice" });
}

export async function fetchTutorials(language: string): Promise<TutorialLesson[]> {
  const params = new URLSearchParams({ language });
  const data = await request(`/simulator/tutorials?${params}`, {}, false);
  return (data?.tutorials ?? []) as TutorialLesson[];
}

/** 튜토리얼 대전을 만든다. 덱이 필요 없어 로그인하지 않아도 된다. */
export async function startTutorial(lesson: string): Promise<BattleSession> {
  return request("/simulator/tutorial", { method: "POST", body: JSON.stringify({ lesson }) }, false);
}

/** 이 기기에서 시작한 튜토리얼 단원(완료 여부는 대전 화면 안에만 남으므로 시작 기록으로 표시한다). */
const TUTORIAL_KEY = "battle.tutorialsStarted";
export const startedTutorials = () => preference<Record<string, number>>(TUTORIAL_KEY, {});
export async function rememberTutorial(lesson: string) {
  const current = await startedTutorials().catch(() => ({}) as Record<string, number>);
  await setPreference(TUTORIAL_KEY, { ...current, [lesson]: Date.now() });
}

/** 웹 로비와 같은 AI 상대 목록(서버 battlelog/play_views.py ai_deck_rows) */
export interface AiDeck {
  id: number;
  name: string;
  description: string;
  style: string;
  style_label: string;
  /** 서버 언어로 옮긴 캐릭터 이름. 카탈로그에 없는 캐릭터일 때 쓴다. */
  character: string;
  character_id: number;
  character_img: string;
  deck_id: number;
  deck_name: string;
}

/** AI 덱 id 대신 보내면 서버가 등록된 AI 덱에서 무작위로 상대를 뽑는다(battlelog/play_start.py RANDOM_AI_DECK). */
export const RANDOM_AI = "random" as const;

export async function fetchAiDecks(language: string): Promise<AiDeck[]> {
  const params = new URLSearchParams({ language });
  const data = await request(`/simulator/ai-decks?${params}`, {}, false);
  return (data?.ai_decks ?? []) as AiDeck[];
}

/** 전적 한 줄(서버 battlelog/play_records.py record_row). replay_url은 WebView로 여는 절대 주소다. */
export interface BattleRecord {
  token: string;
  side: "p1" | "p2";
  result: "win" | "loss" | "draw" | "abandoned" | "playing";
  reason: string;
  turns: number;
  kind: "ai" | "pvp";
  me: { name: string; character: { id?: number; name?: string; icon_img?: string } };
  opponent: { name: string; character: { id?: number; name?: string; icon_img?: string }; controller: string };
  started_at: string | null;
  replay: boolean;
  replay_url: string;
  /** 최근 전적: 저장·공개했는지 */
  saved?: boolean;
  public?: boolean;
  /** 내가 플레이한 게임의 상대 프로필 경로(예전 서버 응답에는 없고, AI·비로그인 상대면 빈 문자열) */
  opponent_profile_url?: string;
  /** 저장·공개 목록: 붙인 제목 */
  title?: string;
}

export interface RecordSummary {
  win: number;
  loss: number;
  draw: number;
}

export interface BattleRecords {
  records: BattleRecord[];
  summary: RecordSummary | null;
  /** 상대 종류별 합계(예전 서버 응답에는 없다) */
  summary_by_kind?: { pvp: RecordSummary; ai: RecordSummary };
  login_required?: boolean;
}

/** 계정의 진행 중인 대전(서버 battlelog/play_active.py). 웹(PC·휴대폰)에서 시작한 대전도 이어받는다. */
export interface ActiveGame {
  view_token: string;
  seat: "p1" | "p2";
  /** WebView로 여는 절대 주소(자리 토큰 포함) */
  url: string;
  status: "playing" | "preparing";
  kind: "ai" | "pvp";
  opponent: { name: string; character: { id?: number; name?: string; icon_img?: string }; controller: string };
  turn: number;
  phase: string;
}

export async function fetchActiveGames(): Promise<{ games: ActiveGame[]; login_required?: boolean }> {
  return request("/simulator/active");
}

/** 로그인한 계정의 최근 전적. 로그인하지 않았으면 login_required. */
export async function fetchRecords(): Promise<BattleRecords> {
  return request("/simulator/records");
}

/** 로그인한 계정이 저장한 리플레이. 보관 기간이 지나도 남는다. */
export async function fetchSavedReplays(): Promise<BattleRecord[]> {
  const data = await request("/simulator/replays/saved");
  return data?.saved ?? [];
}

export interface PublicReplays {
  replays: BattleRecord[];
  next_offset: number | null;
}

/** 다른 플레이어가 공개한 리플레이. 로그인하지 않아도 본다. */
export async function fetchPublicReplays(query: string, kind: string, offset = 0): Promise<PublicReplays> {
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  if (kind) params.set("kind", kind);
  if (offset) params.set("offset", String(offset));
  return request(`/simulator/replays/public?${params}`);
}

/** 랜덤 관전: 진행 중인 게임 하나의 관전자 주소(WebView로 연다). 비공개 카드는 가려진다. */
export async function watchRandomGame(): Promise<string> {
  return (await request("/simulator/watch/random")).url;
}

/** 콤보 루트 목록 화면(play/src/ComboPage.tsx) */
export const comboLibraryUrl = () => `${SITE_ORIGIN}/battlelog/play/?combos=1`;

// ---------------------------------------------------------------------------
// 사람끼리 대전: 방(코드로 참가)과 퀵 매치. 각자 자기 덱만 고른다. 자리 토큰은 본문 `token`으로만 보낸다.

const roomPath = (code: string, action: string) => `/simulator/rooms/${encodeURIComponent(code)}/${action}`;

function post(path: string, body: Record<string, unknown>): Promise<RoomResponse> {
  return request(path, { method: "POST", body: JSON.stringify(body) });
}

export interface RoomCreateRequest {
  deck_id?: number;
  mode: BattleMode;
  ready_timeout_seconds: number;
  effect_timeout_seconds: number;
  /** 공개 방: 공개 방 목록과 퀵 매치로 누구나 들어온다. 생략하면 비공개(초대 링크·코드로만). */
  public?: boolean;
}

export const createRoom = (body: RoomCreateRequest) => post("/simulator/rooms", { ...body });
export const joinRoom = (code: string, deckId?: number) => post(roomPath(code, "join"), { deck_id: deckId });
export const roomState = (room: JoinedRoom) => post(roomPath(room.code, "state"), { token: room.token });
export const chooseRoomDeck = (room: JoinedRoom, deckId: number) =>
  post(roomPath(room.code, "deck"), { token: room.token, deck_id: deckId });
export const setRoomReady = (room: JoinedRoom, ready: boolean) =>
  post(roomPath(room.code, "ready"), { token: room.token, ready });
export const leaveRoom = (room: JoinedRoom) => post(roomPath(room.code, "leave"), { token: room.token });
/** 방장: 대기 중인 방을 공개·비공개로 바꾼다. */
export const setRoomPublic = (room: JoinedRoom, value: boolean) =>
  post(roomPath(room.code, "visibility"), { token: room.token, public: value });

/** 들어갈 수 있는 공개 방(대기 중 · 빈자리 · 방장 접속 중). 로그인하면 내 방에 mine이 붙는다. */
export async function fetchPublicRooms(): Promise<PublicRoom[]> {
  const data = await request("/simulator/rooms/public");
  return data.rooms ?? [];
}
/**
 * formats: 받아들일 방식(하나 이상). 고른 방식이 하나라도 겹치는 상대와 짝을 짓는다.
 * 방식을 보내지 않는 예전 앱은 서버가 무한(endless)으로 짝을 짓는다.
 */
export const quickMatch = (deckId: number, formats: MatchFormat[]) =>
  // rooms: 기다리는 상대가 없으면 공개 방의 빈자리에 들어간다(응답 room.kind가 "room"이 된다).
  post("/simulator/quick", { deck_id: deckId, formats, rooms: true });

export async function quickStatus(): Promise<QuickStatus> {
  // 로그인했으면 관전할 수 있는 게임 수에서 내 게임을 뺀다.
  return request("/simulator/quick/status");
}

const QUICK_FORMAT_KEY = "battle.quickFormat";

/** 예전 버전은 방식 하나를, 지금은 목록을 저장한다(battle-room.ts savedFormats로 읽는다). */
export const savedQuickFormat = () => preference<unknown>(QUICK_FORMAT_KEY, null);
export const rememberQuickFormat = (formats: MatchFormat[]) => setPreference(QUICK_FORMAT_KEY, formats);

// 덱 고르기 목록의 필터·정렬(src/deck-list-view.ts)
const DECK_LIST_KEY = "battle.deckList";
export const savedDeckListView = async () => deckListView(await preference<unknown>(DECK_LIST_KEY, null));
export const rememberDeckListView = (view: DeckListView) => setPreference(DECK_LIST_KEY, view);

// 마지막으로 보던 대전 메뉴. 다음에 대전 화면을 열면 이 메뉴부터 보여 준다(웹 로비와 같다).
const TAB_KEY = "battle.tab";
export const savedBattleTab = async () => battleTab(await preference<unknown>(TAB_KEY, null));
export const rememberBattleTab = (tab: BattleTab) => setPreference(TAB_KEY, tab);

const ROOM_KEY = "battle.room";

export async function joinedRoom(): Promise<JoinedRoom | null> {
  const saved = await preference<JoinedRoom | null>(ROOM_KEY, null);
  return saved?.code && saved?.token ? saved : null;
}

export function rememberRoom(room: JoinedRoom | null) {
  return setPreference(ROOM_KEY, room);
}

/** 공개 덱 검색(상대 덱 고르기용) */
export interface PublicDeck {
  id: number;
  name: string;
  character_id: number;
  author?: { username: string };
}

export async function searchPublicDecks(query: string): Promise<PublicDeck[]> {
  const params = new URLSearchParams({ scope: "public", q: query.trim() });
  const data = await request(`/decks?${params}`, {}, false);
  return (data?.decks ?? []) as PublicDeck[];
}

/** 덱 고르기의 '공개 덱': 서버가 캐릭터로 거르고 정렬한 첫 쪽(30개). 북마크순은 로그인했을 때만 북마크를 앞에 둔다. */
export async function fetchPublicDecks(view: DeckListView, signedIn: boolean): Promise<PublicDeck[]> {
  const params = new URLSearchParams({ scope: "public", sort: view.sort });
  if (view.character != null) params.set("character_id", String(view.character));
  const data = await request(`/decks?${params}`, {}, signedIn);
  return (data?.decks ?? []) as PublicDeck[];
}

/** 게임 화면 WebView 안에서의 이동 처리(battle-nav.ts) */
export const SITE_ORIGIN = BASE_URL.replace(/^(https?:\/\/[^/]+).*$/, "$1");

// ---------------------------------------------------------------------------
// 이어하기: 마지막 좌석 주소를 기억한다(사이트 세션은 하루 안팎으로 만료).

const LAST_KEY = "battle.last";
const KEEP_MS = 24 * 3600 * 1000;

export interface LastBattle {
  url: string;
  savedAt: number;
  label: string;
}

export async function lastBattle(): Promise<LastBattle | null> {
  const saved = await preference<LastBattle | null>(LAST_KEY, null);
  return saved && Date.now() - saved.savedAt < KEEP_MS ? saved : null;
}

export function rememberBattle(url: string, label: string) {
  return setPreference(LAST_KEY, { url, label, savedAt: Date.now() } satisfies LastBattle);
}
