/**
 * 루멘 시뮬레이터 게임 클라이언트 프로토콜 v1.
 *
 * 서버 쪽 기준: LumenGG/battlelog/play_protocol.py (validate_play_envelope)
 * 설명 문서:   docs/PLAY_PROTOCOL.md
 *
 * 필드를 바꿀 때는 세 곳(이 파일, play_protocol.py, 문서)을 함께 고친다.
 * 서버는 필드 추가만 하므로, 여기 없는 필드는 무시해도 된다.
 */

export const PLAY_PROTOCOL_VERSION = 1;

export type Side = "p1" | "p2";
export type Role = Side | "viewer";

export type ZoneName =
  | "character"
  | "passive"
  | "battle"
  | "list"
  | "hand"
  | "side"
  | "break"
  | "lumen"
  | "ultimate";

export const ZONE_NAMES: readonly ZoneName[] = [
  "character",
  "passive",
  "battle",
  "list",
  "hand",
  "side",
  "break",
  "lumen",
  "ultimate",
];

export type Phase = "lumen" | "ready" | "battle" | "get" | "recovery" | (string & {});

// ---------------------------------------------------------------------------
// 보드 상태

/** 보이는 카드. 카드 상세(효과 텍스트 등)는 card_id로 카탈로그에서 찾는다. */
export interface VisibleCard {
  hidden: false;
  instance_id: string;
  kind: "card" | "character" | "token" | (string & {});
  owner: Side;
  zone: ZoneName;
  face_up: boolean;
  card_id?: number | null;
  code?: string | null;
  name?: string;
  type?: string | null;
  /** 화면 언어로 옮긴 분류·판정(서버가 ko 외 언어에서 채운다). type/pos 원문은 규칙 판별에 쓴다. */
  type_label?: string | null;
  frame?: number | null;
  damage?: number | null;
  pos?: string | null;
  pos_label?: string | null;
  special?: string | null;
  text?: string | null;
  img?: string | null;
  img_sm?: string | null;
  /** 장착 대상 카드의 instance_id */
  attached_to?: string;
  set_order?: number;
  /**
   * 무한히 쌓이는 토큰(거미)이면 그 개수를 보여 주는 플레이어 상태 키(예: spider_token).
   * 루멘 존 카드 대신 플레이어 상태의 개수로 보여 준다(Q-AUTO-012).
   */
  state_counter_token?: string;
  /** 효과로 바뀐 값. 필드(frame·damage·pos·special·hit·guard·counter·g_top/g_mid/g_bot) → 인쇄값과 지금 값 */
  stat_changes?: Record<string, StatChangeValue>;
  [extra: string]: unknown;
}

/**
 * 효과로 바뀐 값 하나. base는 인쇄값, current는 지금 값.
 * fixed·fp_reference·note는 재생기(anim/playback.ts)가 중간 상태에서만 쓰는 표시용 값이다.
 */
export interface StatChangeValue {
  base: string | number | null;
  current: string | number | null;
  /** 속도가 고정되어 증감이 더해지지 않는다 */
  fixed?: boolean;
  /** 배틀 판정 때 FP로 줄어든 속도를 보여 주는 중. 콤보 타임이 열리면 이 값(FP 전 판정 속도)으로 되돌린다 */
  fp_reference?: number;
  /** 꼬리표에 덧붙이는 짧은 설명(FP 등) */
  note?: string;
}

/** 무한히 쌓여 플레이어 상태의 개수로만 보여 주는 토큰인가 */
export function isStateCounterToken(card: BoardCard): boolean {
  return !card.hidden && typeof card.state_counter_token === "string" && card.state_counter_token !== "";
}

/** 이 역할에게 보이지 않는 카드. instance_id가 없으므로 위치(owner/zone/index)로만 가리킨다. */
export interface HiddenCard {
  hidden: true;
  kind: string;
  owner: Side;
  zone: ZoneName;
  face_up: false;
  name: string;
  [extra: string]: unknown;
}

export type BoardCard = VisibleCard | HiddenCard;

export interface PassiveEntry {
  label?: string;
  display_label?: string;
  /** 토글은 불, 카운터·선택은 숫자나 문자열 */
  value?: boolean | number | string;
  count?: number;
  visibility?: "public" | "private";
  owner?: Side;
  derived?: boolean;
  [extra: string]: unknown;
}

export interface PlayerState {
  name: string;
  hp: number;
  fp: number;
  initial_hp?: number;
  character?: {
    id?: number;
    name?: string;
    img?: string | null;
    icon_img?: string | null;
    color?: string | null;
    hand_limit?: number | null;
    [extra: string]: unknown;
  };
  passive_state: Record<string, PassiveEntry>;
  zones: Record<ZoneName, BoardCard[]>;
  [extra: string]: unknown;
}

export interface EngineStatus {
  status: "running" | "finished" | (string & {});
  step: string | null;
  winner: Side | null;
  reason: string;
}

export interface GameState {
  turn: number;
  phase: Phase;
  priority_player?: Side;
  players: Record<Side, PlayerState>;
  engine: Partial<EngineStatus>;
  [extra: string]: unknown;
}

// ---------------------------------------------------------------------------
// 카드 카탈로그  GET simulator/<view_token>/card-metadata/?ids=1,2 → { cards: { "<card_id>": CardMeta } }

export interface CardMeta {
  card_id: number;
  code: string | null;
  name: string;
  type: string;
  frame: number | null;
  damage: number | null;
  pos: string | null;
  special?: string | null;
  g_top?: string | null;
  g_mid?: string | null;
  g_bot?: string | null;
  ultimate?: boolean;
  character_id?: number | null;
  text: string;
  /** 마크업을 표시 문자열로 렌더한 효과문 */
  text_label?: string;
  detail_text?: string;
  detail_text_label?: string;
  /** 보드용(중간 크기) */
  img: string | null;
  /** 작은 썸네일 */
  img_sm: string | null;
  /** 원본 크기. 확대 보기용 */
  img_lg?: string | null;
  [extra: string]: unknown;
}

// ---------------------------------------------------------------------------
// 행동

/**
 * 보드 위 카드 위치. index는 같은 응답의 state.players[owner].zones[zone][index].
 * instance_id는 이 역할에게 보이는 카드일 때만 들어 있다.
 */
export interface CardRef {
  owner: Side;
  zone: ZoneName;
  index: number;
  instance_id?: string;
}

/**
 * card      보드 카드에 묶인 행동. 카드를 눌러 실행한다.
 * primary   진행 버튼 하나(페이즈 종료, 콤보 종료 등).
 * secondary primary 옆의 작은 버튼.
 * decision  pending_decision 선택 창을 연다.
 * system    메뉴나 시스템 대화상자(타이머, 되감기, 기권).
 */
export type ActionUiKind = "card" | "primary" | "secondary" | "decision" | "system";

export interface DecisionOption {
  id: string;
  label?: string;
  owner?: Side;
  zone?: ZoneName;
  /** 보드 위 카드를 고르는 선택지면 card가 있다. to_zone은 고른 카드가 옮겨 갈 존(끌어 놓기용 힌트) */
  ui: { card?: CardRef; to_zone?: ZoneName };
  [extra: string]: unknown;
}

export interface LegalAction {
  /** submit 시 그대로 돌려보낸다. 상태가 바뀌면 무효가 된다. */
  action_id: string;
  type: string;
  label: string;
  payload: Record<string, unknown>;
  ui: { kind: ActionUiKind; cards: CardRef[] };
  /** submit_decision 행동에만 있다. */
  options?: DecisionOption[];
  minimum?: number;
  maximum?: number;
  choice_speed?: number;
  /** 튜토리얼: 보여 주기만 하는 다른 속도의 사용. 값은 이번 단계에서 골라야 할 속도(누르면 알려 준다). */
  tutorial_speed?: number;
  /** 훈련장: 이 행동을 낼 자리. 한 화면이 양쪽 행동을 함께 받으며 명령에 act_as로 적어 보낸다. */
  seat?: Side;
  [extra: string]: unknown;
}

export interface PendingDecision {
  owner: Side;
  prompt: string;
  /** 상대의 선택일 때는 owner와 prompt만 온다. */
  id?: string;
  kind?: string;
  options?: DecisionOption[];
  minimum?: number;
  maximum?: number;
  default?: string[];
  optional?: boolean;
  /** 대상이 없거나 막혀서 고를 수 없는 선택지(흐리게, 이유와 함께 보여 준다) */
  unavailable_options?: { id: string; label: string; reason: string }[];
  /** 설정 · 편의성을 켰을 때 화면이 대신 고를 답(발동 여부 선택, 선택자 본인에게만 온다) */
  convenience?: "accept" | "decline";
  /** 그 힌트가 속한 편의성 세부 항목(pandora_box·x05_parts·mujin_skip·providence_auto) */
  convenience_rule?: string;
  /** 편의성을 켰을 때 화면이 대신 고를 선택지 id 목록(X-05 자동 장착, 섭리의 궤를 먼저 발동) */
  convenience_select?: string[];
  /** 편의성을 켰을 때 순서 선택에서 없는 것처럼 숨길 선택지 id(음양순환극 무진 자동 스킵) */
  convenience_hide?: string[];
  [extra: string]: unknown;
}

export interface Clock {
  /** both: 두 플레이어가 각자 행동해야 하는 창(시작 패 확인·페이즈 종료) */
  owner?: Side | "both" | null;
  /** ready · decision · rewind · action(레디가 아닌 행동) */
  kind?: string;
  /** 서버 시각 ISO. 일시정지 중에는 null */
  deadline?: string | null;
  duration_seconds?: number;
  paused?: boolean;
  /** 일시정지 중일 때 남은 초 */
  remaining_seconds?: number | null;
  /** 서버가 보낼 때의 남은 밀리초 */
  remaining_ms?: number;
  /** 받은 순간 + remaining_ms (클라이언트가 채운다) */
  local_deadline?: number;
  /** 차례인 플레이어 화면이 표시했다고 알렸는지. false면 아직 시간이 흐르지 않는다. */
  seen?: boolean;
  id?: string;
  pause_reason?: string;
  paused_by?: Side | null;
  [extra: string]: unknown;
}

// ---------------------------------------------------------------------------
// 이벤트

export interface GameEvent<P = Record<string, unknown>> {
  id: string;
  /** 1부터 증가하는 전역 순번. 재접속 시 이어받기 기준. */
  seq: number;
  type: string;
  actor: Side | "system" | (string & {});
  payload: P;
  visibility?: "public" | "private";
  created_at: string;
}

export interface CardMovedPayload {
  card_instance_id: string;
  from_player: Side;
  from_zone: ZoneName;
  to_player: Side;
  to_zone: ZoneName;
  reason?: string;
  card_id?: number | null;
  card_code?: string | null;
  card_label?: string;
  /** 패로 들어간 카드를 공개했다 */
  revealed?: boolean;
  /** 패로 가져오게 한 효과의 카드(공개된 카드일 때만) */
  source_card?: { card_id?: number | null; code?: string | null; name?: string };
}

/** 다른 플레이어의 비공개 이벤트. 정체는 가리고 애니메이션에 필요한 존 정보만 남는다. */
export interface PrivateEventPayload {
  redacted: true;
  event_type?: "card_moved" | "card_readied";
  from_player?: Side;
  from_zone?: ZoneName;
  to_player?: Side;
  to_zone?: ZoneName;
}

export interface HpChangedPayload {
  before: number;
  after: number;
  amount: number;
  source?: string;
}

export type FpChangedPayload = HpChangedPayload;

export interface DamageDealtPayload {
  target: Side;
  amount: number;
  source?: string;
}

export interface PhaseStartedPayload {
  phase: Phase;
  turn: number;
  restarted?: boolean;
}

// ---------------------------------------------------------------------------
// 응답 전체

// ---------------------------------------------------------------------------
// 덱 준비 (preparation_view). status가 editing인 동안은 보드 대신 준비 화면을 보여 준다.

export interface PrepCardRow {
  card_id: number;
  count: number;
  hand?: number;
  side?: number;
}

export interface PrepActive {
  character_id: number;
  trait_card_id: number | null;
  cards: PrepCardRow[];
}

export interface PrepCatalogCard {
  id: number;
  name: string;
  code: string;
  type?: string | null;
  type_label?: string | null;
  ultimate?: boolean;
  character_id?: number | null;
  frame?: number | null;
  damage?: number | null;
  pos?: string | null;
  pos_label?: string | null;
  text?: string | null;
  img?: string | null;
  img_mid?: string | null;
  img_sm?: string | null;
  [extra: string]: unknown;
}

export interface RegulationRules {
  reserve_limit: number;
  technique_swap_limit: number;
  trait_swap_limit: number;
  ultimate_swap_limit: number;
  [extra: string]: unknown;
}

export interface PrepRegistered {
  deck_id?: number;
  name?: string;
  character_id: number;
  character?: { id?: number; name?: string; [extra: string]: unknown };
  trait_card_id: number | null;
  cards: PrepCardRow[];
  reserve_cards: { card_id: number; count: number }[];
  catalog: Record<string, PrepCatalogCard>;
  regulation_rules: RegulationRules | null;
}

export interface PrepPlayer {
  ready: boolean;
  /** 덱의 캐릭터(상대 것도 온다). 덱 구성은 내 좌석에만 온다. */
  character?: { id?: number; name?: string; img?: string; icon_img?: string; color?: string };
  /** 내 좌석에만 온다 */
  registered?: PrepRegistered;
  active?: PrepActive;
}

export interface PreparationClock {
  duration_seconds: number;
  remaining_ms: number;
  /** 0초가 된 뒤 서버가 게임을 시작하기까지 기다리는 시간 */
  grace_seconds: number;
  /** 받은 순간 + remaining_ms (클라이언트가 채운다) */
  local_deadline?: number;
}

export interface PreparationView {
  version: number;
  game_number: number;
  status: "editing" | "playing";
  /** 준비 제한 시간(방·퀵 매치). 없으면 제한이 없다. */
  clock?: PreparationClock | null;
  /** 서든 데스 준비(하던 게임을 새로 시작한다). hand·list: 자리마다 맞춰야 할 시작 패·리스트 장수(나머지가 사이드) */
  sudden_death?: { hand: Partial<Record<Side, number>>; list?: Partial<Record<Side, number>> } | null;
  players: Record<Side, PrepPlayer>;
}

export interface TournamentLink {
  id: number;
  name: string;
  round: number | null;
  table: string;
  url: string;
  /** 대회 테이블 보드 주소(예전 서버에는 없다) */
  board_url?: string;
  /** 운영자 관전 접속에만: 카드 공개 전환, 저지 화면, 같은 라운드 이전·다음 테이블 */
  judge?: JudgeNavigation | null;
}

export interface JudgeTableLink {
  table: string;
  url: string;
}

export interface JudgeNavigation {
  reveal: boolean;
  toggle_url: string;
  judge_url: string;
  previous: JudgeTableLink | null;
  next: JudgeTableLink | null;
}

/** 같은 상대와 이어 하는 게임의 진행 방식과 전적(퀵 매치). 방식이 없는 대전은 null. */
export interface MatchView {
  /** single 단판 · bo3 3판 2선승 · endless 무한 · bestof 대회 N판 과반 선승(games) */
  format: "single" | "bo3" | "endless" | "bestof";
  /** bestof: 최대 판 수(대회 라운드 세트 수) */
  games?: number;
  game_number: number;
  /** 끝난 게임의 승수(무승부는 넣지 않는다) */
  wins: Record<Side, number>;
  wins_needed: number | null;
  /** 더 이어 할 게임이 없다(단판이 끝났거나 누가 2승) */
  over: boolean;
  winner: Side | null;
}

export interface ViewerPlayer {
  /** 이름을 알 수 없으면 빈 문자열 */
  name: string;
  controller: "human" | "ai";
  /** auto는 자동 난이도를 고른 플레이어 본인에게만 온다(관전자는 실제 난이도) */
  level: "auto" | "easy" | "normal" | "hard" | null;
}

/** 프로필 패널. 배경이 비어 있으면 기본 패널(원래 모양)이다. */
export interface ProfilePanel {
  key: string;
  name: string;
  accent: string;
  background: string;
}

/** 카드 뒷면. 배경이 비어 있으면 기본 뒷면이다. ink가 비어 있으면 무늬 글자를 그리지 않는다. */
export interface CardSleeve {
  key: string;
  name: string;
  background: string;
  border: string;
  ink: string;
}

/** 그림 한 장으로 된 꾸미기(대전판·초상 테두리). 기본이면 image와 background가 비어 있다. */
export interface ProfilePicture {
  key: string;
  name: string;
  image: string;
  /** CSS background 값 */
  background: string;
}

/** 플레이어가 마이페이지에서 꾸민 프로필(대전을 만들 때의 값으로 고정) */
export interface PlayerProfile {
  name: string;
  /** 선호 캐릭터 얼굴. 정하지 않았으면 빈 문자열 */
  icon: string;
  panel: ProfilePanel;
  sleeve: CardSleeve;
  /** 자기 쪽 필드의 바닥. 예전 리플레이에는 없다. */
  board?: ProfilePicture;
  /** 얼굴 둘레의 테두리. 그림 가운데 구멍의 지름은 너비의 72%다. 예전 리플레이에는 없다. */
  frame?: ProfilePicture;
}

export interface PlayEnvelope {
  protocol_version: typeof PLAY_PROTOCOL_VERSION;
  id: number;
  /** 낙관적 동시성 버전. 명령의 expected_version으로 보낸다. */
  version: number;
  /** 엔진 오류로 수동 모드가 되면 manual */
  mode: "automatic" | "manual";
  role: Role;
  can_submit_commands: boolean;
  is_expired: boolean;
  controllers: Record<Side, "human" | "ai">;
  /** 플레이어명과 AI 난이도: 관전자에게는 양쪽, 앉은 플레이어에게는 상대만. 훈련장·튜토리얼·예전 리플레이에는 없다. */
  viewer_players?: Partial<Record<Side, ViewerPlayer>> | null;
  /** 자리별 프로필 패널·카드 슬리브. 비로그인·AI 자리는 null. 예전 서버·리플레이에는 없다. */
  player_profiles?: Record<Side, PlayerProfile | null>;
  state: GameState;
  legal_actions: LegalAction[];
  pending_decision: PendingDecision | null;
  clocks: Clock | null;
  timer_settings: { ready_timeout_seconds: number; effect_timeout_seconds: number };
  engine_status: EngineStatus;
  event_count: number;
  events?: GameEvent[];
  phase_labels?: Record<string, string>;
  zone_labels?: Record<string, string>;
  ruleset_version?: string | null;
  /** 새 형식 덱으로 만든 대전에만 있다 */
  preparation?: PreparationView | null;
  match?: MatchView | null;
  /** 온라인 대회 매치: 끝나면 결과가 대회에 자동으로 들어간다 */
  tournament?: TournamentLink | null;
  /** 수동 모드: 이 접속이 보드를 조작할 수 있는지 */
  can_control?: boolean;
  /** 똑같은 토큰 중 몇 장을 고르는 선택: 화면은 묻지 않고 이 id들을 바로 제출한다. */
  auto_select?: string[];
  /** 자동 엔진 오류로 수동 모드가 된 대전 */
  automation_failure?: { report_id?: string; message?: string } | null;
  /** 튜토리얼 세션의 안내(p1에게만 내용). docs/TUTORIAL.md */
  tutorial?: TutorialView | null;
  /** 훈련장(한 사람이 양쪽을 조작). 훈련장 자리에만 있다. */
  practice?: PracticeView | null;
  /** AI 상대의 레디를 이 화면이 계산할 때 받을 파일. 맡기지 않는 대전이면 null. docs/CLIENT_AI.md */
  ai_client?: AiOffer | null;
  [extra: string]: unknown;
}

/** 훈련장 상태. arrange = 수동 배치, battle = 자동 판정 중 */
export interface PracticeView {
  enabled: boolean;
  stage: "arrange" | "battle";
  /** 양쪽 배틀 존에 기술이 1장씩 있어 판정을 시작할 수 있다 */
  can_start: boolean;
  start_issues: string[];
  /** 판정 직전 배치로 되돌릴 수 있다 */
  has_arrangement: boolean;
  /** 게임 바깥: 그 캐릭터가 쓸 수 있는 카드를 같은 카드끼리 묶은 목록(count장 남음). 예전 훈련장은 null */
  outside?: Record<Side, OutsideCard[]> | null;
  /** 배치에서 배틀 존의 기술에 세트할 수 있는 카드의 instance_id(CMYK 기술) */
  settable?: string[];
}

/** 게임 바깥의 카드 묶음. instance_id는 다음에 꺼낼 카드. zones는 토큰을 놓을 수 있는 영역(카드에는 없다) */
export type OutsideCard = VisibleCard & { count: number; zones?: ZoneName[] };

/** 튜토리얼 안내가 가리키는 곳 */
export type TutorialFocus =
  | { kind: "action" }
  | { kind: "card"; card: CardRef }
  | { kind: "zone"; zone: string }
  | { kind: "hud"; hud: string }
  /** 카드를 크게 띄우고 한 부분(속도·위치·데미지·FP·효과·수비 판정 등)을 비춘다 */
  | { kind: "anatomy"; card: CardRef; part: AnatomyPart; design?: CardDesign };

export type AnatomyPart = "name" | "speed" | "pos" | "body" | "damage" | "fp" | "special" | "text" | "guard";
/** 카드 인쇄 디자인: current = 신규(속도 마름모·손발 아이콘), classic = 예전(스타터 덱 등) */
export type CardDesign = "current" | "classic";

export interface TutorialMessage {
  text: string;
  focus: TutorialFocus | null;
}

export interface TutorialView {
  lesson: string;
  title: string;
  /** ended = 기권 */
  status: "running" | "completed" | "failed" | "ended";
  /** 0부터. 완료하면 steps와 같다. */
  step: number;
  steps: number;
  step_id: string;
  messages: TutorialMessage[];
  /** 다음 단원(마지막 단원이면 없음) */
  next?: { lesson: string; title: string } | null;
}

/** 클라이언트 → 서버 명령 본문. WebSocket에서는 seat/seat_token을 생략하면 연결 값이 쓰인다. */
export interface PlayCommand {
  /** 재전송해도 한 번만 실행되도록 클라이언트가 만드는 고유 값(UUID). */
  command_id: string;
  action_id: string;
  expected_version: number;
  /** submit_decision은 selected, pause_clock은 reason, 귀섬 연속 캐치(play_catch_card)는 catch_chain.
   * mute_turn: 고른 임의 효과(selected)를 발동하지 않고, 이번 턴에는 다시 묻지 않는다 */
  selections?: { selected?: string[]; reason?: string; mute_turn?: boolean; catch_chain?: { count: number; auto: string[] } };
  seat?: Side;
  seat_token?: string;
  /** 훈련장: 이 자리의 행동으로 낸다(LegalAction.seat) */
  act_as?: Side;
}

/** 브라우저가 AI를 계산하는 데 필요한 파일 주소. version이 같으면 다시 받지 않는다. */
export interface AiOffer {
  version: string;
  /** Pyodide 런타임 폴더(CDN) */
  runtime: string;
  engine: string;
  model: string;
  ruleset: string;
  /** 미리 읽어 둘 신경망 설정(JSON 글자, 그대로 넘긴다) */
  setup: string;
}

// ---------------------------------------------------------------------------
// WebSocket  ws/battlelog/simulator/<view_token>/?seat=&seat_token=&language=

export type ClientMessage =
  | { type: "state"; request_id?: string }
  | { type: "presence" }
  | { type: "log_subscribe"; since_seq: number }
  | { type: "log_unsubscribe" }
  | { type: "clock_seen"; clock_id: string }
  /** 이 화면이 AI의 레디를 계산할 준비를 마쳤다(ai_client.version). */
  | { type: "ai_host"; version: string; slow?: boolean }
  /** ai_job의 답. decision이 null이면 서버가 계산한다. */
  | { type: "ai_answer"; id: string; decision: { action_id: string } | null; ms?: number; workers?: number }
  | { type: "command"; request_id?: string; payload: PlayCommand }
  /** 수동 모드 행동. payload.action은 move_card, hp, set_phase 등 */
  | { type: "action"; request_id?: string; payload: { action: string; payload: Record<string, unknown> } }
  /** 훈련장: 배치에서 자동 판정 시작 */
  | { type: "practice_start"; request_id?: string; payload: { priority_player: Side } }
  /** 훈련장: 판정에서 배치로(restore면 판정 직전 배치로) */
  | { type: "practice_arrange"; request_id?: string; payload: { restore: boolean } }
  /** 훈련장 배치: 게임 바깥의 카드를 영역에 꺼낸다 */
  | { type: "practice_take"; request_id?: string; payload: { card_instance_id: string; to_zone: ZoneName } }
  /** 훈련장 배치: 영역의 카드를 게임 바깥으로 되돌린다 */
  | { type: "practice_put_back"; request_id?: string; payload: { card_instance_id: string } }
  /** 훈련장 배치: 카드를 배틀 존의 기술에 세트한다(attached: false면 세트를 푼다) */
  | { type: "practice_set"; request_id?: string; payload: { card_instance_id: string; attached: boolean } };

export type ErrorCode = "stale_state" | "illegal_action" | "automatic_fallback";

export type ServerMessage =
  /** 접속 직후와 state 요청 응답. events는 포함되지 않는다. */
  | { type: "state"; request_id?: string | null; state: PlayEnvelope }
  /** 세션이 바뀌었다는 알림. version이 내 것보다 크면 state를 다시 요청한다. */
  | { type: "state_dirty"; version: number; event_count: number }
  /** AI의 레디 판단 하나를 계산해 달라. 답은 ai_answer로 보낸다. */
  | { type: "ai_job"; id: string; data: string }
  /** 이 기기는 AI 계산이 느리다. 적어 두었다가 다음 대전의 ai_host에 slow로 알린다. */
  | { type: "ai_slow" }
  /** log_subscribe 이후 since_seq보다 뒤의 이벤트. reset이면 처음부터 다시 받는다. */
  | { type: "log_events"; events: GameEvent[]; event_count: number; reset?: boolean; [extra: string]: unknown }
  | { type: "command_ack"; request_id?: string; ok: true }
  | { type: "action_ack"; request_id?: string; ok: true }
  | { type: "practice_start_ack" | "practice_arrange_ack" | "practice_take_ack" | "practice_put_back_ack" | "practice_set_ack"; request_id?: string; ok: true }
  | {
      type: "error";
      request_id?: string | null;
      ok: false;
      error: string;
      code?: ErrorCode;
      /** stale_state일 때 최신 상태 */
      state?: PlayEnvelope;
    }
  | { type: "presence"; presence: Record<Role, number> }
  | { type: "signal"; id: string; actor: Side; signal: string; label: string };
