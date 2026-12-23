/**
 * 사람끼리 대전(방 · 퀵 매치)의 응답 모양과 화면 표시 규칙. 네이티브 모듈 없이 테스트한다.
 * 서버: battlelog/play_rooms.py, 앱 API: /api/mobile/v1/simulator/rooms·quick
 */

export type RoomKind = "room" | "quick";

/** 대전 화면의 메뉴: AI와 대전 · 방 · 퀵 매치 · 훈련장 */
export type BattleTab = "ai" | RoomKind | "practice";

/** 저장해 둔 메뉴를 읽는다. 모르는 값이면 AI와 대전. */
export function battleTab(value: unknown): BattleTab {
  return value === "room" || value === "quick" || value === "practice" ? value : "ai";
}

export interface RoomSeat {
  present: boolean;
  name: string;
  /** 내 덱이면 id·name이 있고, 상대 덱은 캐릭터만 보인다 */
  deck: { character: string; id?: number; name?: string } | null;
  ready: boolean;
  me: boolean;
}

/** 퀵 매치 진행 방식(서버 battlelog/play_match.py). 같은 방식을 고른 플레이어끼리만 짝을 짓는다. */
export type MatchFormat = "single" | "bo3" | "endless";

export const MATCH_FORMATS: { key: MatchFormat; label: string; hint: string }[] = [
  { key: "single", label: "단판", hint: "한 판으로 끝납니다" },
  { key: "bo3", label: "매치", hint: "3판 2선승" },
  { key: "endless", label: "무한", hint: "원할 때까지 이어 합니다" },
];

export function isMatchFormat(value: unknown): value is MatchFormat {
  return MATCH_FORMATS.some((item) => item.key === value);
}

export function matchFormatLabel(format: MatchFormat | undefined): string {
  if (format === "bo3") return "매치(3판 2선승)";
  return format === "single" ? "단판" : "무한";
}

/** 퀵 매치에서 받아들일 방식 여러 개: "단판 / 무한", 셋 다면 "모든 방식" */
export function matchFormatsLabel(formats: MatchFormat[]): string {
  if (formats.length >= MATCH_FORMATS.length) return "모든 방식";
  return MATCH_FORMATS.filter((item) => formats.includes(item.key))
    .map((item) => matchFormatLabel(item.key))
    .join(" / ");
}

/** 방식 하나를 켜고 끈다. 마지막 하나는 끌 수 없다. 순서는 MATCH_FORMATS를 따른다. */
export function toggleFormat(formats: MatchFormat[], format: MatchFormat): MatchFormat[] {
  const on = formats.includes(format);
  if (on && formats.length === 1) return formats;
  return MATCH_FORMATS.map((item) => item.key).filter((key) => (key === format ? !on : formats.includes(key)));
}

/** 저장해 둔 값(예전 버전은 방식 하나)을 방식 목록으로 */
export function savedFormats(value: unknown): MatchFormat[] | null {
  if (isMatchFormat(value)) return [value];
  if (!Array.isArray(value)) return null;
  const formats = MATCH_FORMATS.map((item) => item.key).filter((key) => value.includes(key));
  return formats.length ? formats : null;
}

/** 퀵 매치 대기 인원. formats는 진행 방식별 인원 */
export interface QuickStatus {
  waiting: number;
  formats?: Partial<Record<MatchFormat, number>>;
  /** 랜덤 관전으로 볼 수 있는 진행 중인 게임 수(예전 서버는 보내지 않는다) */
  live?: number;
}

export interface RoomOptions {
  /** 퀵 매치 진행 방식(짝이 지어지면 정해진다) */
  format?: MatchFormat;
  /** 퀵 매치에서 받아들이는 방식들 */
  formats?: MatchFormat[];
  mode?: string;
  ready_timeout_seconds?: number;
  effect_timeout_seconds?: number;
}

export interface RoomView {
  code: string;
  kind: RoomKind;
  /** 공개 방인가(공개 방 목록·퀵 매치로 누구나 들어온다). 예전 서버는 보내지 않는다. */
  public?: boolean;
  status: "waiting" | "started" | "closed";
  options: RoomOptions;
  seat: "host" | "guest" | null;
  seats: { host: RoomSeat; guest: RoomSeat };
  error: string;
  /** 대전이 시작되면 내 좌석 주소(절대 주소) */
  play_url?: string;
  /** 퀵 매치 대기 중: 같은 방식으로 기다리는 플레이어 수(나 포함) */
  quick_waiting?: number;
  /** 방 초대 링크(사이트 로비) */
  invite_url?: string;
}

export interface RoomResponse {
  ok: boolean;
  token: string;
  room: RoomView;
}

/** 이 기기가 참가 중인 방. 화면을 떠났다 와도 이어진다. */
export interface JoinedRoom {
  code: string;
  token: string;
  kind: RoomKind;
}

/** 방 코드 입력 정리: 대문자, 영문·숫자만, 최대 8자 */
export function normalizeRoomCode(text: string): string {
  return text.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
}

export function mySeat(room: RoomView): RoomSeat {
  return room.seat === "guest" ? room.seats.guest : room.seats.host;
}

function seconds(value: number | undefined): string {
  return value ? `${value}초` : "제한 없음";
}

/** 방 규칙 한 줄 요약 */
export function roomOptionsText(options: RoomOptions): string {
  if (options.mode === "manual") return "수동(샌드박스)";
  return `자동 판정 · 레디 ${seconds(options.ready_timeout_seconds)} · 효과 선택 ${seconds(options.effect_timeout_seconds)}`;
}

/** 자리 카드의 덱 표시. 상대에게는 캐릭터만 보인다. */
export function seatDeckText(seat: RoomSeat): string {
  if (!seat.present) return "상대를 기다리는 중…";
  if (!seat.deck) return "덱을 고르는 중";
  return seat.me && seat.deck.name ? `${seat.deck.character} · ${seat.deck.name}` : `${seat.deck.character} 덱`;
}

/** 공개 방 목록의 한 줄(서버 play_rooms.public_rooms). 토큰·덱 구성은 오지 않는다. */
export interface PublicRoom {
  code: string;
  host_name: string;
  character: string;
  host_ready: boolean;
  mode: string;
  ready_timeout_seconds?: number | null;
  effect_timeout_seconds?: number | null;
  format?: MatchFormat | null;
  created_at: string;
  /** 내 계정이 만든 방(들어가기를 막는다) */
  mine: boolean;
}

/** 공개 방 한 줄의 규칙 요약: "자동 판정 · 레디 10초 · 효과 선택 30초 · 단판" */
export function publicRoomRules(row: PublicRoom): string {
  const text = roomOptionsText({
    mode: row.mode,
    ready_timeout_seconds: row.ready_timeout_seconds ?? undefined,
    effect_timeout_seconds: row.effect_timeout_seconds ?? undefined,
  });
  return row.format ? `${text} · ${matchFormatLabel(row.format)}` : text;
}

/**
 * 방을 만든 지 얼마나 됐는지. 번역 키와 숫자를 돌려준다(화면에서 t(key).replace("{n}", n)).
 * 시각을 읽지 못하면 null.
 */
export function createdAgo(value: string, now: number): { key: string; n: number } | null {
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return null;
  const minutes = Math.max(0, Math.floor((now - time) / 60000));
  if (minutes < 1) return { key: "방금", n: 0 };
  if (minutes < 60) return { key: "{n}분 전", n: minutes };
  return { key: "{n}시간 전", n: Math.floor(minutes / 60) };
}

/** 응답을 받은 뒤 할 일: 계속 기다림 / 대전 열기 / 방이 닫힘 */
export function roomOutcome(room: RoomView): { kind: "wait" } | { kind: "play"; url: string } | { kind: "closed" } {
  if (room.status === "closed") return { kind: "closed" };
  if (room.status === "started" && room.play_url) return { kind: "play", url: room.play_url };
  return { kind: "wait" };
}
