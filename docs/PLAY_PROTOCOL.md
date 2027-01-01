# 게임 클라이언트 프로토콜 (v1)

새 게임 클라이언트(`play/`)가 자동 판정 세션과 주고받는 데이터 계약이다.
서버가 판정하고 클라이언트는 고르기만 한다. 클라이언트는 룰을 몰라도 된다.

| 위치 | 역할 |
|---|---|
| `play/src/protocol.ts` | TypeScript 타입 |
| `LumenGG/battlelog/play_protocol.py` | 버전 상수, `validate_play_envelope()` 구조 검사 |
| `LumenGG/battlelog/test_play_protocol.py` | 계약 테스트, 픽스처 추출 |
| `scripts/export-play-fixtures.ps1` | 픽스처를 `play/fixtures/`로 추출 |
| `scripts/serve-play-dev.ps1` | 실제 룰셋·AI로 대전하는 격리된 로컬 서버 |

필드를 바꿀 때는 위 세 파일과 이 문서를 함께 고친다. 이미 배포된 클라이언트와 호환되도록
**필드 추가만** 하고, 의미가 바뀌면 `PLAY_PROTOCOL_VERSION`을 올린다.

## 전송

기존 시뮬레이터 WebSocket을 그대로 쓴다.

```
ws/battlelog/simulator/<view_token>/?seat=p1&seat_token=...&language=ko
```

1. 접속하면 서버가 `{type: "state", state: <envelope>}`를 보낸다(이벤트 제외).
2. `{type: "log_subscribe", since_seq: N}`을 보내면 N 이후 이벤트가 `log_events`로 오고,
   이후 변경 때마다 새 이벤트가 이어서 온다.
3. 세션이 바뀌면 모든 접속자에게 `state_dirty {version}`가 온다. 내 버전보다 크면 `state`를 다시 요청한다.
4. 행동은 `{type: "command", request_id, payload: {command_id, action_id, expected_version, selections}}`로 보낸다.
   성공하면 `command_ack`, 실패하면 `error`와 `code`가 온다.
   - `stale_state`: 버전이 지났다. 함께 온 `state`로 갱신한다.
   - `illegal_action`: 이미 무효가 된 행동이다. 상태를 다시 받는다.
   - `automatic_fallback`: 엔진 오류로 세션이 수동 모드로 바뀌었다. 게임 클라이언트는 종료 화면을 보여 준다.

5. `ai_client`가 온 대전에서 계산할 준비를 마치면 `{type: "ai_host", version}`을 보낸다. 서버가 `{type: "ai_job", id, data}`를 보내면
   `{type: "ai_answer", id, decision, ms}`로 답한다. 보내지 않아도 된다(서버가 계산한다). 서버가 `{type: "ai_slow"}`를 보내면 이 기기가 느리다는 뜻이다.
   적어 두었다가 다음 대전의 `ai_host`에 `slow: true`를 담으면, 서버가 비어 있을 때 서버가 계산한다.

HTTP로는 `GET simulator/<view_token>/state/`, `POST simulator/<view_token>/command/`가 같은 본문을 쓴다.

## Envelope

`serialize_simulator_session()`의 자동 모드 응답이다. 주요 필드:

| 필드 | 설명 |
|---|---|
| `protocol_version` | 현재 `1`. 자동 모드에서만 들어 있다 |
| `version` | 낙관적 동시성 버전. 명령의 `expected_version`으로 보낸다 |
| `role` | `p1` / `p2` / `viewer` |
| `can_submit_commands` | 이 접속이 명령을 보낼 수 있는지 |
| `state` | 역할별로 가린 보드 상태 |
| `legal_actions` | 지금 이 역할이 할 수 있는 행동. 관전자와 AI 좌석은 항상 빈 목록 |
| `pending_decision` | 효과 선택 요청. 상대의 선택이면 `owner`와 `prompt`만 온다 |
| `clocks` | 진행 중인 타이머 `{id, kind, owner, deadline, remaining_ms, seen, paused}` (kind: ready·decision·action·rewind) |
| `engine_status` | `{status, step, winner, reason}` |
| `events` | HTTP 응답에만 포함. WebSocket은 `log_events`로 받는다 |
| `viewer_players` | 플레이어명 `{side: {name, controller, level}}`. 관전자에게는 양쪽을, 자리에 앉은 플레이어에게는 상대만 준다. 화면은 사람을 플레이어명으로, AI를 "AI(난이도)"로 적는다. 자동 난이도를 고른 본인에게는 `level`이 `auto`이고 관전자에게는 실제 난이도다. 자동이 세 난이도 사이에 맞춘 AI는 가까운 난이도(쉬움·보통)로 보인다. 훈련장·튜토리얼 자리는 `null` (`play_watch.viewer_players`, `opponent_player`) |
| `player_profiles` | 자리별 꾸미기 `{name, icon, panel: {key, name, accent, background}, sleeve: {key, name, background, border, ink}, board: {key, name, image, background}, frame: {key, name, image, background}}`. 모두에게 보낸다. 비로그인·AI 자리는 `null`, `background`가 비어 있으면 기본 모양이다. 대전을 만들 때의 값으로 고정되고, 슬리브만 그 자리의 지금 캐릭터에 맞춰 바뀐다(캐릭터별 슬리브). `board`·`frame`은 예전 리플레이에 없다. 방 대기실의 `seats.*.profile`도 같은 모양이다 (`docs/PROFILE.md`) |
| `ai_client` | "어려움" AI의 레디를 이 화면이 계산할 때 받을 파일 `{version, runtime, engine, model, ruleset, setup}`. 맡기지 않는 대전과 관전자는 `null` (`docs/CLIENT_AI.md`) |

### 카드

`state.players[side].zones[zone]`의 각 카드는 `hidden`으로 갈린다.

- `hidden: false`: `instance_id`와 `card_id`가 있다. 이름·수치·효과문은 공개 룰셋 값으로 채워져 있지만 **이미지는 없다**.
- `hidden: true`: `instance_id`, `card_id`, `code` 같은 식별 정보가 **없다**. 위치로만 가리킨다.

### 카드 카탈로그

이미지와 효과문 렌더 결과는 `card_id`로 따로 받는다(기존 시뮬레이터와 같은 엔드포인트).

```
GET simulator/<view_token>/card-metadata/?ids=109,110   (최대 200개)
→ {"cards": {"109": {card_id, code, name, type, frame, damage, pos, text, text_label,
                     detail_text, detail_text_label, img, img_sm, img_lg, ...}}}
```

| 필드 | 용도 |
|---|---|
| `img_sm` | 작은 썸네일(리스트·더미) |
| `img` | 보드·손패 |
| `img_lg` | 원본 크기, 확대 보기 |
| `text_label`, `detail_text_label` | `[[state:charge]]` 같은 마크업을 표시 문자열(「차지」)로 렌더한 효과문 |

다국어용 의미 마크업(`[[card:CODE]]`, `[[state:charge]]`, `[[token-card:...]]` 등)은 서버가 보내기 전에 모두 표시 문자열로 렌더한다(`simulator_services._render_payload_markup`).

- 카드 `text`·`detail_text`는 원문을 그대로 두고 `*_label`을 더한다. 이미 배포된 앱과 호환하기 위해 필드는 추가만 한다.
- 덱 준비 카탈로그에도 같은 방식으로 `*_label`을 더한다.
- 선택 프롬프트·선택지·행동 라벨·능력 라벨 등 나머지 표시 문자열은 그 자리에서 렌더한다.
- `legal_actions[].payload`는 엔진에 그대로 돌려보내야 하므로 건드리지 않는다.
- 번역이 없는 토큰은 종류를 떼고 이름만 남긴다(`[[foo:bar_baz]]` → `bar baz`).
- 클라이언트도 같은 규칙의 안전망(`play/src/markup.ts`)을 거쳐, 대괄호 표기가 화면에 그대로 나오지 않게 한다.

화면에서는 상태 카드의 값(게임 중 바뀐 수치)을 우선하고, 비어 있는 값만 카탈로그로 채운다(`play/src/catalog.ts`).
캐릭터 이미지(`img` 전신, `icon_img` 아이콘)와 `color`는 `state.players[side].character`에 이미 들어 있다.

## 행동의 `ui` 힌트

`legal_actions`의 각 행동에는 `ui`가 붙는다. `action_id` 계산에는 포함되지 않는다.

```json
{
  "action_id": "030cc54b...",
  "type": "ready_card",
  "label": "p1-strike",
  "payload": {"card_instance_id": "p1-strike"},
  "ui": {
    "kind": "card",
    "cards": [{"owner": "p1", "zone": "hand", "index": 0, "instance_id": "p1-strike"}]
  }
}
```

| `ui.kind` | 화면에서의 의미 | 행동 종류 |
|---|---|---|
| `card` | 해당 카드를 빛나게 하고 누르면 실행 | `ready_card`, `select_get_card`, `select_ultimate`, `play_catch_card`, `play_combo_*`, `select_combo_first`, `select_combo_followup` |
| `primary` | 오른쪽 아래 진행 버튼 하나 | `pass_phase`, `end_combo`, `decline_catch`, `declare_no_response`, `confirm_opening_review`(게임 시작 효과 전 서로의 시작 패 확인. 이 동안 양쪽 손패가 공개된다) |
| `secondary` | 진행 버튼 옆의 작은 버튼 | `cancel_combo_first` (모르는 새 행동도 여기로 온다) |
| `decision` | 선택 창 열기 | `submit_decision` |
| `system` | 메뉴·시스템 대화상자 | `pause_clock`, `resume_clock`, `request_rewind`, `answer_rewind`, `concede` |

분류표는 `battlelog/game/engine.py`의 `ACTION_UI_KINDS`다. 엔진에 새 행동을 추가하면
`test_every_dispatched_action_type_has_an_ui_kind`가 분류표 누락을 잡는다.

한 카드에 행동이 여러 개 묶일 수 있다. 예를 들어 같은 카드의 속도 선택지가 다른 캐치는
행동마다 `label`과 `choice_speed`가 다르다. 이때 클라이언트는 카드를 누르면 작은 선택 메뉴를 띄운다.

### `CardRef`

`{owner, zone, index}`는 **같은 응답**의 `state.players[owner].zones[zone][index]`를 가리킨다.
`instance_id`는 그 카드가 이 역할에게 보일 때만 들어 있다.

### 선택지

`submit_decision` 행동의 `options`와 `pending_decision.options`의 각 선택지에는
`ui: {card?: CardRef}`가 붙는다. `card`가 있으면 보드 위 그 카드를 눌러 고르게 하고,
없으면(효과 분기, 숫자 선택 등) 선택 창에 버튼으로 보여 준다.
제출은 `selections: {selected: [option.id, ...]}`이며 개수는 `minimum`~`maximum` 사이여야 한다.

임의 효과를 고른 선택(`optional_effect`의 `accept`, `effect_order`의 `effect_mode: optional` 선택지)은 `mute_turn: true`를 함께 보내면
발동하지 않고, 그 카드의 그 효과는 이번 턴에 다시 유발되어도 묻지 않는다. 순서 선택이면 남은 효과로 이어 간다.

귀섬 연속 캐치: 루멘 존의 귀섬으로 내는 `play_catch_card`에 `selections: {catch_chain: {count, auto}}`를 붙이면 서버가 `count`장까지
이어서 캐치한다. `auto`는 서버가 대신 답할 편의성 항목(예: `providence_auto`)이다. 직접 골라야 할 선택이 생기면 답을 기다렸다가
남은 장수를 이어 간다. 시작할 때 `catch_chain_started {card_code, count}` 이벤트를 보낸다.

유발 효과를 고르는 선택(`effect_order`, `optional_effect`의 `accept`)에는 `effect_mode`(`optional`·`mandatory`)와
어떤 타이밍에 유발된 효과인지가 함께 온다: `trigger_event`(유발 이벤트, 예: `hit`, `turn_start`),
`trigger_timing`(카드 텍스트의 타이밍), 카드 이동이면 `trigger_zone`(옮겨 간 존), 페이즈 시작·종료면 `trigger_phase`.
클라이언트는 이것으로 선택 창 위에 "유발 타이밍 · 히트 시"처럼 적는다.

## 이벤트

이벤트는 `seq` 순으로 재생한다. 애니메이션에 주로 쓰는 이벤트:

| type | payload |
|---|---|
| `phase_started` | `phase`, `turn` |
| `card_moved` | `card_instance_id`, `from_player`, `from_zone`, `to_player`, `to_zone`, `reason`, `card_label`. 패로 들어가면 `revealed: true`와, 효과 때문이고 그 카드가 공개돼 있으면 `source_card {card_id, code, name}` |
| `card_visibility_changed` | `card_instance_id`, `face_up`, `was_face_up`. 앞면이 되면 `card`, `zone`과, 원인 카드가 공개돼 있으면 `source_card` |
| `battle_revealed`, `battle_judged` | 양쪽 배틀 카드, 판정 결과 |
| `hp_changed`, `fp_changed` | `before`, `after`, `amount`, `source`, `source_card_instance_id`(원인 카드를 알 때만) |
| `damage_dealt` | `target`, `amount`, `source` |
| `card_broken` | `card_instance_id`, `reason` |
| `game_finished` | 승자, 사유 |

확인한 상대 패 창(`takenCards.ts`, `components/TakenWindows.tsx`): 시작 패(`setup_completed`), 상대 패로 들어간 카드(`card_moved`), 효과로 공개된
손패(`card_visibility_changed`의 `zone: "hand"`, `card_inspected`의 `mutual`, `card_guess_resolved`)를 페이즈와 원인(시작 패·겟 페이즈·`source_card`)마다
한 창에 모아 앞면으로 보여 준다. 관전자는 양쪽을 본다. ×로 닫거나 다음 턴에 확인한 페이즈와 같은 페이즈가 시작되면 닫힌다. 한 줄로 늘어놓고
(스크롤 바 없음, 휠·밀기) 새로 확인한 카드가 있으면 맨 앞의 그 창으로 당긴다. 창 숨기기·보이기(눈 버튼·Tab)에 함께 묶이고, 그 버튼이 없는
좁은 화면은 "접기"로 접는다. 숨긴 동안 새로 확인하면 다시 보인다. 이벤트로만 만들므로 새로고침·리플레이에서도 같다.

### 비공개 이벤트

다른 플레이어의 비공개 이벤트는 `type: "private_event"`로 바뀌고 payload가 가려진다.
존별 장수는 이미 공개 정보이므로, 아래 이벤트는 애니메이션용으로 존 정보만 남긴다.
카드 정체(`card_instance_id`, `card_id`, `card_code`, `card_label`)와 `reason`은 절대 남지 않는다.

```json
{"type": "private_event", "actor": "p1",
 "payload": {"redacted": true, "event_type": "card_moved",
             "from_player": "p1", "from_zone": "hand", "to_player": "p1", "to_zone": "battle"}}
```

| 원래 type | 남는 필드 |
|---|---|
| `card_moved` | `from_player`, `from_zone`, `to_player`, `to_zone` |
| `card_readied` | 없음(`event_type`만) |
| 그 외 | `{redacted: true}`만. 종류 자체가 비밀일 수 있다(예: 수동 모드 선언) |

허용 목록은 `simulator_services.PRIVATE_EVENT_PUBLIC_FIELDS`다.

## 사이트와 앱에서의 제공

자동 판정 대전과 수동 대전 모두 이 클라이언트로 한다. 구 시뮬레이터 화면은 아래 "예전 화면이 계속 열리는 경우"에만 쓴다.

| 경로 | 설명 |
|---|---|
| `GET /battlelog/play/` | 클라이언트 페이지(`templates/battlelog/play.html`). `csrftoken` 쿠키를 심는다 |
| `GET /battlelog/play/api/decks/?q=` | 덱 검색(시작 화면 검색과 같은 규칙). `?mine=1`은 로그인한 사용자의 덱 |
| `GET /battlelog/play/api/ai-decks/` | 로비에 내놓을 AI 상대 목록 `{ai_decks: [{id, name, description, style, style_label, character, character_id, character_img, deck_id, deck_name}]}`. 관리자 화면 AI 덱에서 등록한다(`docs/AI_DECK_PROFILE.md`) |
| `POST /battlelog/play/api/new/` | `{p1_deck, p2_deck, opponent: ai\|human, mode: automatic\|manual, ready_timeout_seconds, effect_timeout_seconds}` → `{view_token, mode, seats, urls, legacy?}`. AI 대전은 `p2_deck` 대신 `ai_deck`(AI 덱 ID)을 보내고, 그 덱의 AI 설정이 세션에 고정된다. `ai_deck: "random"`이면 서버가 등록된 AI 덱에서 뽑는다(캐릭터를 먼저 고르게 뽑고, 내 덱과 규정이 맞지 않는 AI는 건너뛴다. `play_start.random_ai_deck`). 예전 앱처럼 `p2_deck`만 보내도 되며, 그 덱이 등록된 AI 덱이면 설정을 함께 쓴다 |
| `POST /battlelog/simulator/<view>/preparation/check/` | 덱 준비 후보를 저장하지 않고 검사(`validate(stage='setup')`) |
| `POST /battlelog/simulator/<view>/player-settings/` | 계정별 설정 읽기·저장(`seat`, `seat_token`, 저장할 때 `update: {auto_activate}`). `{ok, available, settings}` — 로그인 계정, 없으면 자리 계정, 둘 다 없으면 `available: false` |
| `POST /battlelog/simulator/<view>/preparation/decks/` | 다음 게임 덱 바꾸기용 내 덱 목록(`seat`, `seat_token`). 로그인하지 않았으면 그 자리 계정의 덱 |
| `POST /api/mobile/v1/simulator/sessions` | 앱용(JWT). 본문은 위와 같고 `urls`가 절대 주소다 |
| `GET /api/mobile/v1/simulator/ai-decks?language=` | 앱용. 웹 로비와 같은 AI 상대 목록(`play_views.ai_deck_rows`), `character_img`는 절대 주소다 |

- 대전 생성은 `battlelog/play_start.py`의 `start_session()` 하나로 모았다. 구 시작 화면, 새 로비, 앱이 같은 권한·특성 검사를 거친다.
- 대전을 만들거나 구 좌석·관전 주소(`/battlelog/simulator/<view>/...`)를 열면 `/battlelog/play/?game=…`으로 넘어간다(수동 대전의 예외는 아래).
- 엔진 오류로 수동 모드가 된 세션은 구 화면이 열린다. 오류 안내와 제보는 `static/v2/lumen-simulator-failure.js`가 맡는다.
  새 클라이언트의 중단 화면에는 "수동 모드로 이어하기" 링크가 나온다.
- 판정 문제 제보는 대전 메뉴에서 보낸다(`simulatorReportIssue`, `kind=user`). 브라우저 오류는 `kind=client_error`로 자동 보고된다.

### 수동 대전(샌드박스)

규칙 판정 없이 두 사람이 직접 조작하는 모드다. 로비·앱에서 "사람과 대전 → 수동(샌드박스)"으로 만든다(`mode: "manual"`, AI 상대는 불가).
새 형식 덱이면 자동 판정과 같은 덱 준비 화면을 먼저 거친다.

- 행동은 WebSocket `{type: "action", payload: {action, payload}}`로 보내고 서버(`perform_simulator_action`)가 그대로 적용한다.
  응답은 `action_ack`이며, 결과는 `state_dirty` → `state`로 돌아온다. 낙관적 동시성 버전은 없다.
- envelope에는 엔진 필드가 없으므로 `normalizeEnvelope`가 빈 값으로 채운다. 수동 이벤트(`move_card`, `hp`, `set_phase` …)는
  재생기에서 자동 엔진 이벤트 모양으로 바꿔(`adaptManual`) 같은 연출을 쓴다.

| 화면 | 서버 행동 |
|---|---|
| 내 카드 확대 보기 → 존 버튼, 상대 배틀·루멘 | `move_card {card_instance_id, to_zone, to_player}` |
| 확대 보기 → 공개하기 / 비공개로(공개 존 제외) | `set_visibility {card_instance_id, face_up}` |
| 초상 누르기 → HP ±, 직접 입력 / FP ±1, 초기화 | `hp`, `fp {target, amount}`, `fp_reset {target}` |
| 초상 누르기 → 패시브(토글·카운터·선택, 상태류는 표시만) | `passive {target, key, value, label}` |
| 완료 / 완료 취소 | `set_done {target, done}` |
| 10초 | `timer` (누를 때마다 시작·정지) |
| 도구 → 페이즈, 다음 페이즈, 다음 턴 | `set_phase {phase}`, `phase_advance`, `next_turn` |
| 도구 → 차례 넘기기 | `request_action {target}` |
| 도구 → 배틀존 일괄 이동, 손패 섞기·공개 | `bulk_move`, `shuffle_hand`, `set_hand_visibility` |
| 도구 → 신호, 빠른 기록·직접 기록, 카드 생성 | `signal`, `log_note`, `import_card {card_name}` |
| 도구 → 마지막 행동 되돌리기 | `undo` |

되돌리기는 서버 이벤트 수를 줄인다. 클라이언트는 상태의 `event_count`가 받은 마지막 `seq`보다 작아지면 기록을 잘라 내고
`log_subscribe`를 다시 보내 서버의 구독 위치를 맞춘다(그대로 두면 이후 이벤트가 전달되지 않는다).

**캐릭터 전용 패시브** (`play/src/components/CharacterPassive.tsx`, 예전 `static/battlelog/passive_ui/*_simulator.js`를 옮김)

| 캐릭터 | 패시브 | 전용 행동(자기 캐릭터만) |
|---|---|---|
| 니아 | - | 루멘 정리: 공격/수비 → 리스트 (`nia_lumen_cards_to_list`) |
| CMYK | `new_single_created` | 뉴 싱글 10장 생성 (`cmyk_new_single`) |
| 요한 | 예지 카운터 0~10(기본 2), 디제스터 원 | 예지 공개 (`yohan_foresight_reveal`), 홀·짝·공·수 선언 (`yohan_declare_reveal {declaration}`) |
| 타오 | 양·음 0~4, 조화, 조화 효과(+100DMG·+1FP) | - (양·음 4/4면 조화 켜짐, 한쪽이 3 미만이면 조화와 효과를 끔) |

패널 종류는 서버가 주는 `passive_ui.html`의 표식(`data-nia-panel` 등)으로 고른다.
카드 전용 조작도 확대 보기에 있다. 공개된 블랙아웃은 "암전"(`blackout_random_get`)으로 상대 리스트에서 무작위로 1장 가져온다.
CMYK는 레디 페이즈에 배틀존의 다른 기술에 세트한다(`attach_card`). 세트된 카드에는 "세트" 표시가 붙는다.

**예전 화면이 계속 열리는 경우** (`battlelog/play_start.py`의 `opens_in_game_client`)

- 새 클라이언트가 모르는 전용 패시브 화면을 쓰는 캐릭터가 있는 대전. 지원하는 표식은 `GAME_CLIENT_PASSIVE_MARKERS`이다.
  새 로비는 이때 예전 화면 주소를 돌려준다(`legacy: true`). 새 전용 패시브를 추가하면 이 목록과 `CharacterPassive.tsx`를 함께 고친다.
- 카드 편집 권한이 있는 운영진: 수동 보드에서 자동 테스트 시나리오를 만드는 도구가 예전 화면에만 있다.
- 주소에 `?legacy=1`을 붙인 경우. 새 화면의 메뉴에 "예전 화면으로 보기" 링크가 있다.

구 시뮬레이터 JS는 위 경우와 자동 엔진 오류로 수동 모드가 된 대전을 위해 남아 있다.

### 빌드와 배포

```powershell
cd play; npm run build:django   # → LumenGG/static/play/play.js, play.css
```

계산기 에셋처럼 빌드 결과물을 커밋한다. 파일 이름에 해시가 없으므로 캐시 무효화는 `collectstatic`의 정적 파일 저장소가 맡는다.
`play/` 소스를 바꾸면 커밋 전에 다시 빌드한다.

### 덱 준비

새 형식(특성 지정) 덱으로 만든 대전은 시작 전에 `preparation.status = editing` 상태다. 이때 envelope에는
`legal_actions`, `engine_status`, `clocks`가 없으므로 클라이언트가 빈 값으로 채우고(`normalizeEnvelope`) 준비 화면을 보여 준다.

- 등록 덱과 교체 덱 범위에서 기술·특성·얼티밋을 바꾸고, 카드별 시작 위치(리스트·손패·사이드)를 정한다.
- 화면은 덱 상세(`deck/detail_v2.html`)처럼 리스트·손패(왼쪽), 사이드(오른쪽 세로 줄), 얼티밋, 교체 덱(아래 가로 줄) 영역에
  카드를 한 장씩 펼친다. 처음 배치는 덱에 저장된 손패·사이드 장수다(`snapshot_deck`).
  카드 한 장을 다른 영역으로 끌어 놓아 옮긴다(`moveCopy`): 교체 덱에서 오면 덱에 넣고, 교체 덱으로 가면 뺀다.
  얼티밋은 얼티밋 자리와 교체 덱 사이만 오간다. 특수 기술은 사이드 덱과 교체 덱 사이만 오간다(룰북 p20). 예전 덱에서 리스트·손패에 있던 특수 기술은 그 두 곳으로만 옮길 수 있다. 터치는 잠깐 눌렀다가 끌고, 화면 끝에 가면 저절로 스크롤한다. 누르면 크게 본다.
- 고칠 때마다 `preparation/check/`로 검사만 받아 오류를 보여 주고, 교체 횟수는 클라이언트도 같은 규칙으로 센다(`play/src/prep/model.ts`).
- "준비 완료"는 기존 `preparation/` 엔드포인트(`preparation_action: ready`)로 보낸다. AI 좌석은 처음부터 준비 완료다.
- 대전이 끝나면 종료 화면의 "다음 게임"(`next_game`)으로 같은 상대와 다시 준비한다.
- **준비 제한 시간**: 방·퀵 매치의 자동 판정 대전은 게임마다 90초다(`preparation_timer.py`, 문서의 `preparation_seconds`).
  레디 제한이 없는 방, 수동 대전, AI 대전, 훈련장, 대회에는 없다. `preparation.clock {duration_seconds, remaining_ms, grace_seconds}`로 보내고 제한이 없으면 필드가 없다.
  화면이 열리는 시간 5초를 더해 두므로 화면에는 90초까지만 보인다. 준비 완료·철회로는 마감이 바뀌지 않는다.
  0초가 되면 화면이 고치던 구성을 `ready`(시작할 수 없는 배치면 `save`)로 보내고, 서버는 3초 뒤 상태를 읽을 때 마지막 저장 구성으로 시작한다.
  손패·리스트 장수가 맞지 않으면 채우고, 구성이 규정에 맞지 않으면 등록 덱을 쓴다.
  덱 바꾸기는 마감까지 30초를 보장하되 게임마다 한 사람당 한 번뿐이다. 무한·방식 없는 방의 다음 게임은 준비하지 않은 사람이 접속해 있을 때만 시작한다.
- 다음 게임 준비(게임 2부터)에서는 "덱 바꾸기"로 덱을 바꿀 수 있다(`preparation_action: select_deck`, `deck_id`).
  서버는 요청한 플레이어 계정으로 덱 권한을 보고, 이 대전의 규정으로 스냅숏을 만들어 등록 검증과 자동 모드 지원 카드를 확인한다
  (`preparation_services._next_game_registration`). 준비 완료 상태에서는 바꿀 수 없고, 바꾸면 상대(사람)의 준비 완료도 풀린다.
  앱 WebView처럼 로그인 없이 좌석 토큰으로 들어온 플레이어는, 대전을 시작할 때 세션 문서에 남긴 자리 계정
  (`document.seat_users = {p1, p2}`, envelope에는 싣지 않는다)으로 덱 권한을 보고 내 덱 목록(`preparation/decks/`)을 받는다.
- **서든 데스 준비**(`battlelog/sudden_death.py`, 룰 5.2, Q&A 46): 양쪽 HP가 동시에 0이 되면 엔진이 멈추고 같은 게임의 준비 화면을 다시 연다.
  `preparation.status`가 `editing`으로 돌아가고 `preparation.sudden_death {hand: {p1, p2}, list: {p1, p2}}`(맞춰야 할 시작 패·리스트 장수, 나머지가 사이드)가 온다. 게임 번호·기록·이벤트 순번은 그대로 이어진다.
  시작 패는 체력 1000에서의 패 상한(대부분 9장), 사이드는 보통 준비와 같은 장수(20장 덱이면 6장)라 리스트가 패가 늘어난 만큼 줄고(대부분 5장), 둘 수 있는 기술이 모자라면 있는 만큼이다. 교체 덱과의 교체는 보통 준비와 같은 한도로 되고 덱 바꾸기는 안 된다.
  준비 제한 시간은 보통 준비와 같다(있는 대전만 90초). AI 좌석은 바로 준비 완료다. 양쪽이 마치면 서로의 시작 패를 확인하고 게임 시작 효과부터 다시 처리한다(HP 1000, FP 0, 3턴, 우선권 유지).
  이 동안 envelope의 `state`는 하던 게임의 판이고, 클라이언트는 남은 연출을 재생한 뒤 준비 화면으로 간다(`entersSuddenDeath`).
  덱 준비가 없는 대전(훈련장·시나리오)과 AI 수읽기는 준비 화면 없이 엔진이 패를 나눠 시작한다.
- 진행 방식(`match`, `battlelog/play_match.py`): 퀵 매치로 만든 대전은 envelope에 `match`가 온다.
  `{format: single|bo3|endless, game_number, wins: {p1, p2}, wins_needed, over, winner}`. 승수는 끝난 게임만 세고 무승부는 넣지 않는다.
  단판은 한 판, 3판 2선승은 누가 2승하면 `over`이고 서버가 `next_game`을 거절한다. 종료 화면은 전적을 보여 주고,
  매치가 끝났으면 "매치 승리/패배"를 크게 보이며 "다음 게임" 버튼을 감춘다. 방·AI 대전·예전 세션은 `match`가 null이고 예전처럼 제한이 없다.

### 앱

홈의 "대전" → "AI와 대전"에서 서버에 저장된(동기화된) 내 덱과 웹 로비와 같은 AI 상대(`/simulator/ai-decks`)를 고른다.
대전은 `ai_deck`을 보내 만든다. 예전 앱 버전은 `p2_deck`(같은 덱·내 덱·공개 덱)을 보내며 서버는 그대로 받는다.
`/simulator/sessions`로 만든 뒤 `app/play.tsx`의 WebView로 좌석 주소를 연다. WebView에는 로그인 정보를 넘기지 않는다.

- WebView 안에서는 대전(`/battlelog/play/?game=`)과 수동 모드 시뮬레이터만 연다. 로비 주소('나가기', '새 대전')는 앱 화면으로 돌아가고,
  그 밖의 주소는 바깥 브라우저로 연다(`mobile/src/battle-nav.ts`).
- 친구와 대전하면 상대 좌석 주소를 공유 시트로 보낸다. 마지막 좌석은 하루 동안 "이어하기"로 다시 열 수 있다.
- WebView 주소에는 앱 언어를 `?lang=ko|en|ja`로 붙인다(아래 "다국어").

### 다국어

대전 화면은 한국어·영어·일본어로 보인다. 언어는 페이지를 열 때 한 번 정한다.

1. 주소의 `?lang=` — `play` 뷰가 세션에만 담는다(로그인 사용자의 사이트 언어 설정은 바꾸지 않는다). 이어지는 API·WebSocket 요청이 같은 언어로 답한다.
2. `<html lang>` — 서버가 사이트 언어(`get_language`)로 채운다.
3. 한국어

- **클라이언트 문구**: `play/src/i18n.ts`의 `t("한국어 원문", { 자리표시자 })`. 사전은 `play/src/i18n/en.ts`, `ja.ts`이고 키가 한국어 원문이다.
  새 `t()` 문구를 넣으면 두 사전에 함께 넣는다. 사전에 없으면 한국어로 보인다. 장 수·초는 `cardCount()`, `seconds()`를 쓴다.
- **카드 이름·효과문**: 상태의 카드 값은 한국어 원문이다. 한국어가 아니면 `card-metadata`(요청 언어로 옮긴 값)의 이름·효과문·분류(`type_label`, `pos_label`)를 쓴다(`catalog.ts`).
  `type`, `pos` 원문은 규칙 판별(카드 색 등)에만 쓴다.
- **엔진 문구**: 엔진은 행동 이름(`레디 · 하이 잽`), 선택 문구, 선택지를 한국어로 만든다. 한국어가 아닌 요청은 보내기 직전 `battlelog/play_i18n.py`가 옮긴다.
  - 고정 문구는 정확히 일치하는 표(`ENGINE_TEXT`)로만 옮긴다. `ui_text`의 용어 치환은 문장을 깨뜨리므로(`발동하지 않음` → `Foot동하지 않Yin`) 쓰지 않는다.
  - 카드 이름은 카드 번역으로 바꾸고, `(5속도)`는 `(speed 5)` / `(速度5)`로 바꾼다.
  - 카드 효과문 조각인 선택 문구를 통째로 옮기지 못하면 반쯤 한국어인 문장 대신 출처 카드 이름을 넣은 일반 문구(`Activate 「Charge」's effect?`)를 보인다.
  - 기록의 카드 이름, 선택 결과, 효과 설명(`effect_label`)도 같이 옮긴다. 효과 설명을 옮기지 못하면 "효과 발동"으로 보인다.
  - `legal_actions[].payload`와 선택지 `id`는 엔진에 그대로 돌려보내므로 바꾸지 않는다.
- AI 상대 이름·설명, 덱 이름처럼 사람이 적은 내용은 옮기지 않는다.

## 로컬 대전 서버

실제 효과 정의와 AI로 대전하면서 클라이언트를 개발하는 환경이다. 설정된 DB(운영 DB일 수 있다)에는 쓰지 않는다.

```powershell
.\scripts\serve-play-dev.ps1          # 게임 서버 127.0.0.1:8874
cd play; npm run dev                  # 클라이언트 127.0.0.1:5175 (/battlelog, /ws, /play-dev 프록시)
```

1. `manage.py export_play_bundle`이 설정된 DB에서 활성 자동 룰셋 릴리스, 활성 AI 정책, 전체 카드·캐릭터(번역 포함),
   두 캐릭터의 자동 모드용 공개 덱 몇 개를 **읽기만** 해서 `.temp/play-dev/bundle.json`으로 내보낸다.
   이미 있으면 건너뛰고, `-Refresh`를 주면 다시 내보낸다. `-P1`, `-P2`로 캐릭터를 바꾼다.
2. `scripts/serve_play_dev.py`가 테스트 설정으로 `.temp/play-dev/play.sqlite`에 마이그레이션하고 묶음을 넣은 뒤
   Daphne를 띄운다. 연결된 DB가 그 SQLite 파일이 아니면 시작하지 않는다. `-Reset`은 SQLite를 새로 만든다.
3. Vite(5175)를 거친 POST가 CSRF 출처 검사를 통과하도록 `CSRF_TRUSTED_ORIGINS`에 Vite 주소를 넣는다(개발 서버에서만).

로비는 실제 사이트와 같은 API(`/battlelog/play/api/`)를 쓴다. 개발 서버에만 있는 `GET /play-dev/login/`은
개발 덱의 주인으로 로그인시켜 "내 덱"에 덱이 보이게 한다. 덱은 실제 공개 덱을 새 형식(특성 지정)으로 복사하므로
대전 전에 덱 준비 단계를 거친다. 캐릭터마다 교체 덱과 교체 한도(기술 2·특성 1·얼티밋 1)가 있는 "(교체 시험)" 덱도 하나씩 만든다.

클라이언트 주소:

| 주소 | 화면 |
|---|---|
| `/` | 새 대전 만들기(로비) |
| `/?game=<view_token>&seat=p1&token=<seat_token>` | 대전. 좌석을 빼면 관전 |
| `/?fixtures#step=3&role=p1` | 픽스처 보기 |
| 위 주소 + `&device=phone` | 기기 크기 미리보기(`phone`, `phone-land`, `tablet`, `laptop`) |

### 클라이언트 연결 동작 (`play/src/net/live.ts`)

- 접속하면 `log_subscribe`로 이벤트를 받기 시작한다. 끊기면 0.5초부터 최대 10초 간격으로 다시 붙고,
  다시 붙으면 서버가 보내는 `state`로 그대로 이어 간다.
- 명령을 보내면 그 `expected_version`보다 새 상태가 올 때까지 조작을 막는다(같은 행동을 두 번 보내지 않도록).
  15초 안에 오지 않으면 상태를 다시 요청한다.
- `stale_state`·`illegal_action`은 안내만 띄우고 최신 상태로 갱신한다. `automatic_fallback`이나
  `mode`가 `automatic`이 아닌 상태는 대전 중단 화면을 띄운다.
- 보이는 카드의 `card_id` 중 카탈로그에 없는 것만 `card-metadata`로 받는다.

### 사람 대 사람, 타이머, 재접속

- **초대**: 로비에서 "사람과 대전"을 고르면 상대 좌석 주소와 관전 주소를 보여 준다. 대전 중에는 P1의 메뉴에서
  상대 좌석 주소(envelope의 `player2_url`을 새 클라이언트 주소로 바꾼 것)와 관전 주소를 복사할 수 있다.
  관전은 `?game=<view_token>`만으로 열린다.
- **타이머**: 사람과 대전할 때 기본은 레디 10초, 효과 선택 30초다(로비에서 10~120초 또는 제한 없음). AI 대전도 같은 기본값을 쓴다.
  `clocks`로 누구의 어떤 타이머인지와 남은 초를 보여 주고, 10초 이하면 붉게 깜빡인다.
  - **효과 처리 제한(`kind: action`)**: 레디가 아닌 모든 행동 창(상대 시작 패 확인·루멘/회복 페이즈 종료·획득·콤보·캐치)에
    효과 처리 제한 시간이 걸린다. 결정(`kind: decision`)도 같은 시간을 쓴다. 행동을 하나 할 때마다 새로 센다
    (동시에 유발된 효과를 하나씩 고르면 고를 때마다 다시 30초).
    콤보를 확정하기 전에 첫 카드를 놓거나(`select_combo_first`) 되돌리는(`cancel_combo_first`) 것은 되풀이할 수 있어 새로 세지 않고
    남은 시간을 이어 쓴다(`COMBO_STAGING_TYPES`). 즉 콤보 하나를 확정할 때까지가 한 번의 제한 시간이다. 카드 여러 장을 옮기는 결정은 확정 한 번이 한 행동이다.
    두 플레이어가 각자 해야 하는 창은 `owner: "both"`. 시간이 지나면 그 창을 끝내는 기본 행동을 대신 한다
    (시작 패 확인 완료·페이즈 종료·획득 안 함(필수면 첫 카드)·콤보 종료·캐치 종료), 이벤트는 `action_timeout`.
  - **표시 뒤부터 센다**: 새 타이머는 `seen: false`로 시작하고 마감은 `시작 + 제한 + CLOCK_ACK_WAIT_SECONDS(15초)`다.
    차례인 플레이어 화면이 연출 재생을 마치고 타이머를 표시하면 `{type: "clock_seen", clock_id}`를 보내고,
    서버는 마감을 `그때 + 제한`(원래 마감보다 늦추지 않음)으로 다시 잡는다. 표시 전에는 모두에게 제한 시간 그대로 멈춰 보인다.
    상대가 레디한 소식이 늦게 와도 받는 쪽은 레디 표시를 본 뒤부터 10초를 온전히 쓴다.
  - 서버는 `remaining_ms`(보낼 때 남은 밀리초)를 함께 보내고, 클라이언트는 받은 순간 + `remaining_ms`로 마감을 잡아 기기 시계 차이를 피한다.
  - 내 행동을 보낸 뒤 응답을 기다리거나(`busy`), 결과 이벤트를 재생하거나, 더 새 서버 상태가 화면에 오르기를 기다리는 동안(`behind`)에는 보이는 타이머가 지난 차례의 것이다. 이때는 타이머를 멈춰 흐리게 보이고, 표시 확인(`clock_seen`)도 보내지 않는다. 새 상태가 오르면 그 타이머가 이어서 보인다.
  서버는 시간 초과를 읽기·명령 때 정산하므로, 클라이언트가 마감 0.4초 뒤 `state`를 요청해 정산을 일으킨다.
  시계 차이로 아직이면 2초 뒤 다시 묻는다.
- **정산 알림**: 좌석의 `state` 요청에서 타이머 정산이나 AI 진행으로 버전이 오르면 consumer가 그룹 전체에
  `state_dirty`를 보낸다. 그래서 상대와 관전자도 바로 따라온다(`PlayClockBroadcastTests`).
- **시스템 행동**(`ui.kind = system`)은 메뉴에 모은다.
  - `pause_clock`: 상대 타이머만 멈출 수 있고 `selections.reason`이 필요하다. 사유는 버튼으로 고른다.
  - `resume_clock`: 일시정지 중에는 보드 가운데 안내에 "재개" 버튼이 나온다. 양쪽 모두 누를 수 있다.
  - `request_rewind` / `answer_rewind`: 상대가 요청하면 수락·거절 창을 띄운다. 현재 서버 설정(`AUTOMATIC_REWIND_ENABLED`)은 꺼져 있다.
  - `concede`: 메뉴 맨 위 "나가기" 옆의 "항복" 버튼. 한 번 더 확인한 뒤 보낸다. 진행 중인 게임의 플레이어에게는 선택·시작 패 확인·일시정지·되감기 요청 중에도 늘 온다(엔진 `player_actions`; AI·제한 시간·검수가 쓰는 `legal_actions`에는 예전처럼 그때 없다). 진행 중인 게임에서 "나가기"를 누르면 "항복하고 나가기 / 그냥 나가기 / 취소"를 묻는다. 그냥 나가도 게임은 이어진다.
- **접속 표시**: 서버의 `presence {p1, p2, viewer}`로 사람 상대의 접속 여부("상대 접속 중", "상대 연결 끊김")와 관전 인원을 보여 준다.
- **재접속**: 끊기면 백오프로 다시 붙는 것에 더해, 탭으로 돌아올 때(`visibilitychange`)와 네트워크가
  돌아올 때(`online`)는 기다리지 않고 바로 붙거나 상태를 다시 받는다.
- **이어하기**: 진행 중인 좌석을 브라우저에 저장해 두고, 로비에서 "이어하기"로 다시 연다. 대전이 끝나면 지운다.

### 화면 조작

- **카드 누르기**: PC는 카드를 선택해 카드 위에 사용 버튼(`SelectionPopover`)을, 화면 왼쪽에 카드 정보(`CardSidePanel`)를 띄운다.
  좁은 화면(세로 또는 760px 이하)은 정보와 버튼이 든 모달(`CardInspector`)을 연다. 빈 곳이나 Esc로 선택을 푼다.
- **손패 → 배틀 존은 내 필드 전체**: 손패의 카드가 갈 수 있는 곳이 내 배틀 존 하나뿐이면(레디·콤보·캐치) 내 필드(`.field-me`, 리스트·더미 포함)
  어디에 놓아도 배틀 존으로 친다(`DropTarget.area`). 끄는 동안 내 필드 전체를 밝히고 테두리를 두르며, 이름은 배틀 존에 쓴다. 작은 화면에서 배틀 존을 정확히 맞히기 어렵기 때문이다.
- **빠른 확정** (메뉴 → 설정, `localStorage` `lumen-play-quick-confirm`): 켜면 카드 옮기기 선택에서 옮겨야 할 장 수(최대)를 다 옮기는 순간
  확정 버튼 없이 바로 보낸다. 끄면(기본) 확정 전까지 되돌릴 수 있다.
- **자동 발동 기술 설정** (메뉴, 자동 판정 좌석만, `play/src/autoActivate.ts`): 펼치면 카드 이름을 한 줄에 하나씩 적는 칸이 나온다.
  임의 효과 하나만 발동 선택(`optional_effect`: 발동 / 발동하지 않음)에 떴을 때 그 카드 이름(화면 언어, 공백·대소문자 무시)이나
  카드 번호가 목록에 있으면 선택 창 없이 "발동"(`accept`)을 보낸다. 예: 린의 "나찰염희"처럼 발동하는 편이 늘 유리한 임의 효과.
  강제 효과는 원래 혼자면 스스로 발동하고, 여러 효과가 함께 떠 해결 순서를 고르는 선택(`effect_order`)은 그대로 묻는다.
  계정별로 서버에 저장한다(`SimulatorPlayerSettings.settings.auto_activate`, `battlelog/play_settings.py`). 로그인했거나
  자리 계정(`seat_users`, 앱 WebView)이 있어야 쓸 수 있고, 없으면 "로그인하면 사용할 수 있습니다"만 보인다.
- **콤보 끌어 놓기**: 1콤보 카드를 배틀 존에 놓으면(`select_combo_first`) 서버는 2콤보 카드를 받을 때까지 그 카드를 손패에 둔다.
  화면은 그동안 그 카드를 배틀 존에 노란 테두리로 놓아 두고(`stageCombo`), 손패로 끌거나 누르면 `cancel_combo_first`로 다시 고른다.
  2콤보 카드를 배틀 존에 놓으면 `select_combo_followup`으로 두 장을 함께 제시한다. 엔진은 제시된 1·2콤보 카드를 모두 배틀 존에 놓은 뒤
  각각의 효과를 처리하고(`_present_combo_cards`), 쓰지 못한 채 콤보가 끝난 카드는 원래 존으로 되돌린다.
  보드의 카드 행동은 instance id로 찾는다(`cardActions`): 화면에서만 옮겨 둔 카드 때문에 같은 존의 위치가 서버와 달라질 수 있다.
- 놓은 카드는 항상 원래 자리로 되돌아가는 애니메이션을 한다(상태가 바뀌면 새 자리로 옮겨 간다). 놓아도 상태가 그대로면(거절 등) 놓은 자리에 남던 문제를 막는다.
- **기록** (`components/LogPanel.tsx`, `play/src/logEntries.ts`): 위쪽 "기록" 버튼으로 연다. PC는 오른쪽 사이드 패널(켜고 끄기), 좁은 화면은 아래에서 올라오는 모달.
  이벤트를 항목(제목·설명·관련 카드·수치 변화)으로 바꿔 최신이 위로 오게 보여 준다. 페이즈 시작은 구분선으로 보여 준다.
  카드가 관련된 항목은 카드 그림을 붙이고(누르면 카드 정보), 내 일은 옅은 초록, 상대 일은 옅은 빨강 배경, 판정 같은 공통 항목은 무색이다.
  HP·FP는 같은 모양(제목 HP/FP, 설명 이전 → 이후, 오른쪽에 ±수치)으로 +수치 초록, -수치 빨강으로 표시한다. 데미지(`damage_dealt`)는 체력 변화와 겹쳐 따로 남기지 않는다.
  긴 텍스트는 단어(어절) 단위로 줄바꿈한다(`word-break: keep-all`). 내부 진행 이벤트(command, priority_calculated 등)와
  레디의 카드 이동(card_readied와 중복)은 숨긴다. instance id만 있는 이벤트는 지금 보드에서 그 카드를 찾아 그림을 붙인다.
- **나가기**: 사이트의 시뮬레이터 시작 화면(`/battlelog/simulator/`)으로 돌아간다. 앱(WebView, `window.ReactNativeWebView`)에서는 예전처럼
  대전 클라이언트 로비 주소(`/battlelog/play/`)로 보내 이미 배포된 앱도 대전 화면을 닫는다. 새 앱은 `/battlelog/simulator/` 시작 화면도 닫기로 처리한다.
- **제한 시간**: 레디·효과 선택 제한은 없음·10·15·30·45·60·90·120초 중에서 고른다(`AUTOMATIC_TIMER_CHOICES`).
  시계에는 `grace_seconds`(2초, `CLOCK_GRACE_SECONDS`)가 붙어, 표시가 0초가 된 뒤에도 그만큼은 행동을 받고 그다음에 시간 초과를 정산한다.
  레디 시계는 6초(`READY_CLOCK_GRACE_SECONDS`)를 기다린다. 화면의 마감은 서버보다 받는 지연만큼 늦게 잡히고 레디는 다시 보내는 지연만큼 늦게 도착하므로,
  화면에서 0초가 되기 전에 낸 레디는 느린 연결에서도 받는다. 이전에 저장된 레디 시계도 정산 때 이 여유를 쓴다.
  웹소켓 명령은 받은 시각(`received_at`)으로 마감을 판정하므로, 같은 세션의 다른 처리를 기다리느라 늦게 처리되어도 시간 초과로 바뀌지 않는다.
- **상대 시작 패 확인** (`components/OpeningReview.tsx`): 자동 판정의 `opening_review` 단계에서는 서버가 두 플레이어에게 서로의 손패를 공개한다
  (`_filtered_state`의 `reveal_hands`, 관전자는 제외). 화면은 상대 시작 패를 가운데 패널에 크게 펼치고 "상대 시작 패 확인 완료"(`confirm_opening_review`)
  버튼을 함께 둔다. 단계가 끝나면 상대 손패는 다시 뒷면이 된다.
- **기록 · 요한 추측**: 손패 추측(`card_guess_resolved`)은 "추측 · 선언 → 적중/빗나감" 항목으로 확인한 카드 그림과 함께 남기고, 이어서 적용된 효과
  (카운터 `counter_changed`, FP·HP, 공개 `card_visibility_changed`, 속도 고정, 판정 변경, 먼저 레디 강제 등)가 바로 뒤 항목으로 남는다. `card_inspected`는 추측 항목과 겹쳐 숨긴다.
- **예지로 공개된 카드**: 손패에서 공개된(앞면) 카드를 배틀 존으로 옮기면(레디) 엔진은 `publicly_known` 표식을 붙인다. 규칙상 앞면(`face_up`)은 그대로 뒷면이지만
  화면에는 상대에게도 그 카드를 보여 주고 "공개됨" 표시를 단다. 다른 존으로 옮기거나 다시 비공개(`hide`)가 되면 표식을 지운다.
- **효과로 바뀐 수치·판정**(`stat_changes`, 필드 추가만): 자동 모드 응답은 보이는 카드(배틀·손패·사이드·얼티밋 존)마다 인쇄값과 지금 값이 다른
  필드를 `{"frame": {"base": 5, "current": 3}, "pos": {"base": "하단", "current": "상단"}}`처럼 붙인다(`play_card_changes.py`). 속도·대미지는
  수정자를 반영한 `card_stat`(FP 감소 제외), 위치·특수·히트/가드/카운터 시·방어 판정(`g_top/g_mid/g_bot`)은 카드에 덮어쓰인 값과 비교한다.
  화면은 카드 이미지 왼쪽 위 위치 판정 마름모 위에 지금 위치의 마름모 그림(`play/public/judgment/attack_{top,mid,bot}.png`)과 지금 속도를,
  아래 가운데 인쇄된 대미지 자리에 지금 대미지를 덮어 쓰고(속도는 SB 어그로 Bold 700, 대미지는 Medium 500), 바뀐 값은 "인쇄값→지금 값" 꼬리표로 남긴다.
  판정도 인쇄된 자리에 덮어 쓴다: 히트·가드·카운터 수치는 왼쪽 원 안(+3처럼, SB 어그로), 수비 기술의 상·중·하단 방어 판정은 각 원 옆 문구 자리,
  특수 판정과 공격 기술의 방어 판정("상단 회피" 등)은 효과문 위 가운데 줄(빛의계승자체 Bold). 바뀌기 전 값은 판 위에 작게 그어 남긴다.
  좌표는 카드 이미지(784×1064) 기준 %로 `StatChanges.tsx`에 있다. 두 글꼴은 jsDelivr에서 쓰일 때만 받고, 빛의계승자체 웹폰트는 한자 글리프가
  비어 있어 `unicode-range`로 한자를 빼 다음 글꼴로 넘긴다. 값이 바뀔 때마다 튀어나오는 연출과 카드 테두리 반짝임을 준다(`StatChanges.tsx`).
  카드 정보의 수치 줄도 "인쇄값→지금 값"으로 적는다.
  배틀 중 수정자는 대개 그 배틀 동안만 있어(`duration: battle`) 한 명령 안에서 생겼다 사라지므로 최종 상태에는 남지 않는다. 그래서 재생기
  (`anim/playback.ts`)가 `modifier_added`(frame·damage, `where.instance_id` 또는 대상 플레이어의 배틀 카드)·`speed_fixed`·`judgment_modified`
  이벤트로 중간 상태의 카드에 `stat_changes`를 붙여 판정 전에 보여 주고(이벤트마다 0.9초 머문다), 카드가 다른 존으로 옮겨지면 뗀다.
- **패시브 카운터 겸 상태**(타오 음/양): 개수를 늘 보여 주고, 상태가 켜진 쪽(`value: true`)은 분홍색으로 강조한다.
- 상대 손패 영역은 상대 필드 위에 놓는다(카드 아래쪽 텍스트가 필드에 가려 우클릭·누르기가 안 되던 문제).
- **카드 우클릭**: 카드 정보만 보여 준다. PC는 사용 버튼 없이 왼쪽 정보 패널(`CardSidePanel`, 상태 `peek`)을, 좁은 화면은 카드 정보 모달을 연다.
  보드·더미 패널·선택 창·더미 목록의 공개 카드 어디서나 되며, Esc·닫기·다른 카드 선택으로 닫힌다.
- **끌어 놓기** (`play/src/dragMoves.ts`, `components/DragMask.tsx`): 카드를 출발 영역(A) 밖으로 끌면 A들과 도착 영역(B)만 남기고
  어둡게 덮고 B에 영역 이름을 적는다. B에 놓으면 항상 그 영역으로 옮기는 행동을 실행한다(같은 B로 가는 행동이 여럿이면 카드를 선택해 고른다).
  - 자동 판정의 B: 레디·캐치·콤보 → 내 배틀 존, 겟(리스트·얼티밋) → 내 손패, 효과 선택 → 서버가 준 `option.ui.to_zone`.
    엔진은 선택 요청의 이어지는 처리에서 도착 존을 찾아 힌트로 붙인다(`_decision_destination`: 버리기 → 리스트, 브레이크 → 브레이크 존,
    `move_card`의 `to_zone`, 사이드 보충 `break_replenish` → 리스트, 레디 강제 `force_ready` → 배틀 존,
    비용 선택 `play_cost`·`defense_cost`·`combo_speed_cost`·`battle_reveal_play_cost`의 비용 동작). 버리기는 카드마다 정한다(특수 기술 → 브레이크 존, 그 밖 → 리스트). 힌트가 없는 선택은 누르기로만 고른다.
  - B가 하나면 같은 B로 갈 수 있는 카드가 있는 다른 영역도 A로 함께 열어 둔다(예: 겟의 리스트와 얼티밋 존).
  - B가 여럿이면(수동 모드: 내 모든 존과 상대 배틀·루멘) 각 B를 14px씩 키워 놓기 쉽게 하고, 놓는 범위도 같이 넓힌다.
    작은 영역(더미)에는 짧은 이름을 작게 쓴다.
  - 놓을 자리는 `data-drop-owner`·`data-drop-zone` 표식이 있는 요소(배틀 존, 리스트, 손패, 더미)다.
  - **카드 옮기기 선택**: 모든 선택지가 카드이고 도착 존을 아는 효과 선택(예: 손패 제한 버리기 → 리스트, 효과로 카드 이동)은
    선택 창 없이 보드에서 끌어 옮긴다(`movesOnBoard`). 출발 영역에 빨간 테두리와 "N From"(N: 옮겨야 할 장 수, 범위면 `최소~최대`),
    도착 영역에 파란 테두리와 "M To"(M: 지금까지 옮긴 장 수)를 오른쪽 위에 붙인다(`components/DecisionFrames.tsx`).
    옮긴 카드는 서버에 보내지 않고 화면에서만 도착 존으로 옮겨(`stageDecision`) 노란 테두리로 표시한다. 다시 원래 영역으로 끌거나
    눌러서 되돌릴 수 있고, 위쪽 안내의 "모두 되돌리기"로 한꺼번에 되돌린다. 고를 수를 채우면 안내나 오른쪽 아래의 "확정"으로 보낸다.
    카드가 아닌 선택지(예: 사이드 보충의 "보충하지 않음")는 위쪽 안내의 버튼으로 바로 보낸다.
    "목록으로 보기"로 예전 선택 창을 열 수도 있다.
  - **더미 펼치기** (`components/ZoneDock.tsx`): 장 수만 보이는 더미(루멘·브레이크·얼티밋·사이드)가 출발이나 도착이면
    그 더미의 카드를 펼친 패널을 띄운다. 더미가 여럿이면 더미마다 같은 크기의 패널을 따로 놓고, From/To 테두리와 이름표가 겹치지 않게 띄운다.
    PC는 왼쪽 빈 곳에 위아래로, 모바일은 상대 필드 아래쪽(가운데 줄 바로 위)에 좌우로 나눈다.
    패널도 그 영역의 놓을 자리이고 더미 버튼에 놓아도 된다(같은 영역 요소가 여럿이면 놓기 판정은 모두 쓰고 테두리는 가장 큰 요소에 그린다:
    `zoneRects`/`zoneRect`). 패널 안의 후보 카드는 바로 끌어 꺼낼 수 있다. 카드 옮기기 선택 중에는 계속, 그 밖에는 카드를 끄는 동안
    도착 더미가 2개 이하일 때만 펼친다(수동 모드처럼 도착이 많으면 펼치지 않는다). "가리기"로 접으면 왼쪽 가장자리의 "펼치기" 탭만 남고,
    새 선택이 오면 다시 펼친다.
- **고를 수 없는 선택지**: 효과 분기(`choose_effect`)에서 대상이 없거나 다른 효과에 막혀(`selector_available` 미충족) 고를 수 없는
  선택지는 `pending_decision.unavailable_options`(`id`, `label`, `reason`)로 따로 온다. 선택 창 아래 "고를 수 없음"에 흐리게
  이유와 함께 보여 준다(예: "「프로토콜: 익시드」 효과로 브레이크할 수 없습니다."). 제출 검증과 AI는 `options`만 보므로 고를 수는 없다.
- **효과 선택**: 후보를 한 줄(넘치면 줄바꿈)에 놓고, 카드 오른쪽 위에 출처 존을 표시한다(예: "내 손패", "상대 리스트"). "보드에서 고르기"로 창을 접으면
  보드의 후보 카드(더미 안의 후보는 더미)가 빛나고, 보드나 더미 목록에서 눌러 고른 뒤 오른쪽 아래 버튼으로 확정한다.
- **리스트**: 6장까지 1줄, 12장까지 2줄, 그 이상 3줄 격자로 놓고 줄이 늘면 카드를 줄인다.
- **패시브**: 초상에 모든 카운터(상한이 있으면 n/상한)와 상태(꺼짐은 흐리게)를 보여 준다(`play/src/passives.ts`).
  수동 모드는 캐릭터 설정·전용 패널의 기본값으로 아직 바뀌지 않은 값도 채우고, 자동 판정은 엔진의 `passive_state`만 쓴다.
  계산기 키(`silver_counter` 등)는 엔진 키(`hidden_bond` 등)의 다른 이름이다(`engine.PASSIVE_STATE_KEY_ALIASES`, 화면은 `passives.ts`의 `PASSIVE_KEY_ALIASES`). 계산기 카운터는 개수를 `value`에 두므로 엔진이 읽을 때 `count`로 옮기고(훈련장 배치에서 늘린 은연이 자동 판정의 은연이 된다), 화면의 컨트롤은 예전 키가 없으면 엔진 키 값을 읽어 한 줄로 보여 준다.
- **쌓이는 토큰**(Q-AUTO-012): 거미처럼 무한히 쌓이는 토큰은 엔진에서는 루멘 존의 카드지만, 관찰 상태가
  그 카드에 `state_counter_token`(예: `spider_token`)을 붙이고 `passive_state`에 파생 카운터(`count`, `derived`)를 넣는다.
  엔진 관찰(`engine.observe`)과 대전 화면 응답(`serialize_simulator_session`)이 같은 함수(`engine.project_player_state_tokens`)를 쓴다.
  화면은 초상에 개수로 보여 주고, 루멘 더미 장 수에서 빼며, 펼친 목록에서는 한 장(×N)으로 묶는다(고를 수 있을 때만 펼침).
  효과가 "사이드 덱에서" 고르는 토큰의 생성 대기분(`token_supply`)은 관찰 상태에 나오지 않고, 고르면 `card_moved`에
  `token_created: true`가 붙는다.
- **겟 페이즈**: 종합 규칙 4.5.3에 따라 손패가 패 매수 상한 미만이면 "획득하지 않음"이 없다(엔진 `legal_actions`).
  가져올 카드가 없으면(4.5.5) 넘길 수 있다.

### 내 행동 즉시 반영 (`play/src/net/optimistic.ts`)

행동을 보내는 순간 결과를 예측해 화면에 먼저 반영한다. 끌어 놓은 카드는 원래 자리로 돌아가지 않고 바로 도착 영역에 놓인다.

- 예측하는 것: 카드 이동(레디 → 배틀 존 뒷면, 캐치·콤보 → 배틀 존, 겟 → 손패, 효과 선택 → `ui.to_zone`),
  선택 창 닫기, 수동 모드의 `move_card`·`set_visibility`·`hp`·`fp`·`fp_reset`·`passive`·`set_phase`.
  규칙 판정이 필요한 결과(데미지, 효과)는 예측하지 않고 서버 결과를 기다린다.
- 예측은 서버가 그 요청을 받았다고 알릴 때(`command_ack`·`action_ack`)까지 유지한다. 그 뒤에 오는 서버 상태가
  진짜 결과로 대신한다. 서버 상태를 화면에 올릴 때마다 아직 확인되지 않은 예측을 다시 얹는다(`withPending`).
  그래서 수동 모드에서 행동을 빠르게 여러 번 해도 앞의 응답이 뒤의 예측을 지우지 않는다.
- 거절(`error`)되거나 15초 안에 응답이 없으면 그 예측을 버리고 마지막 서버 상태로 되돌린다.
- 예측 상태에서는 행동 목록을 비워 같은 행동을 두 번 보내지 않게 한다.
- 놓은 위치는 포인터 이벤트의 화면 좌표로 읽는다. motion의 `info.point`는 화면 갱신이 늦을 때 실제로 놓은 곳과 어긋날 수 있다.

### 이벤트 재생 (`play/src/anim/playback.ts`)

서버는 행동 하나와 이어지는 AI 행동까지 끝난 **최종 상태**만 보낸다. 클라이언트는 화면에 보이는 상태에
새 이벤트를 하나씩 적용한 중간 상태를 차례로 그리고, 마지막에 서버 상태로 맞춘다.
중간 상태는 화면용이라 조금 틀려도 마지막 맞춤에서 바로잡힌다. 재생 중에는 행동을 비워 조작을 막는다.

- 기준은 보이는 envelope의 `event_count`(반영된 마지막 이벤트 `seq`)다. 그보다 큰 `seq`만 재생한다.
- 상태가 이벤트보다 먼저 오면 이벤트를 최대 1.5초 기다린다.
- 밀린 이벤트가 40개를 넘으면 4배속, 160개를 넘으면(오래 끊겼다 재접속한 경우 등) 바로 최종 상태로 간다.
- 첫 접속, 시점 전환, 수동 모드 전환은 연출 없이 바로 보여 준다.

| 이벤트 | 화면 |
|---|---|
| `phase_started` | 페이즈 배너(턴이 바뀌면 턴 번호 포함) |
| `card_moved`, 비공개 `card_moved` | 카드를 출발 존에서 도착 존으로 옮긴다. 비공개면 뒷면 카드를 옮긴다 |
| `battle_revealed` | 상대 배틀 카드를 뒤집어 공개한다 |
| `battle_judged` | FP로 줄어든 판정 속도를 카드에 표시한 뒤 두 배틀 카드의 돌진 연출(`anim/clash.ts`): 히트·잡기는 맞은 수비 카드, 카운터는 끊긴 공격 카드를 흑백으로 바꾸며 돌진, 상쇄는 가운데서 부딪혀 튕김, 가드당함은 부딪혀 튕겨 나옴, 회피는 지나치고 비킴, 같은 속도는 서로 맞음. 돌진(`rush`)과 부딪히는 순간 판정 소리. 흑백은 다음 페이즈까지 |
| `combo_started` | 판정 때 FP로 줄여 보인 속도를 FP 전 속도로 되돌린다 |
| `combo_card_used` | 콤보로 잇는 기술의 대미지(콤보 보정 포함)를 카드에 표시 |
| `hp_changed`, `fp_changed` | 원인 카드 자리에 숫자를 크게 띄워 초상의 HP·FP로 날려 보내고, 도착하면 값을 세어 바꾸며 HP 게이지를 닳게 한다. 원인 카드를 모르면 초상 위 숫자. 피격 시 흔들림 |
| `effect_resolved` | 발동한 카드를 보드 위 자리에서 크게 띄워 빛나게 하고 효과문을 곁들인다(내 효과는 왼쪽, 상대 효과는 오른쪽, 세로 화면은 가운데). 따라잡는 중(4배속)이거나 카드를 알 수 없으면 효과문 띠만 보여 준다 |
| `combo_started`, `catch_started` | "콤보!", "캐치!" 배너 |

대전 화면 위에는 보드를 가리지 않도록 메뉴 버튼 하나만 둔다(데스크톱은 오른쪽 위, 모바일은 왼쪽 위).
버튼을 누르면 열리는 메뉴 시트에 다음을 모았다.

- 연결 상태와 상대 접속 여부. 연결이 끊겼거나 상대가 나가면 버튼에 점이 뜬다.
- 기록 보기, 항복, 나가기
- 연출 속도, 효과음
- 게임 메뉴(빠른 확정, 자동 발동 기술 설정, 링크 복사, 타이머 일시정지, 되감기, 문제 제보)

버튼은 선택 창과 시작 패 확인 창 위에 있어서 언제든 열 수 있다.

연출 속도(×1, ×2)는 메뉴에서 바꾸고 브라우저에 저장된다. 카드 이동이 보이지 않으면 게임을 따라갈 수 없어서 연출은 끌 수 없다(예전에 저장한 "끔"은 ×1로 읽는다). 같은 이유로 재생 중 건너뛰기도 두지 않는다.
픽스처 보기에서도 바로 다음 단계로 넘어갈 때 그 사이 이벤트를 같은 방식으로 재생한다.

## 튜토리얼

설계·각본은 `docs/TUTORIAL.md`. 튜토리얼 세션(p1 사람, p2 각본 상대)의 envelope에는 `tutorial`이 붙는다(p1에게만 내용, 그 외 역할은 `null`).
튜토리얼이 아닌 세션에는 이 키가 없다.

```json
"tutorial": {
  "lesson": "basic-1", "title": "한 턴의 흐름",
  "status": "running",            // running | completed | failed | ended(기권)
  "step": 1, "steps": 5, "step_id": "t1-get",
  "messages": [
    {"text": "…", "focus": {"kind": "hud", "hud": "p2.hp"}},
    {"text": "…", "focus": {"kind": "action"}}
  ]
}
```

- `legal_actions`는 이미 그 단계가 허용한 행동만 담는다(그만두기·일시 정지는 언제나). 다른 `action_id`는 서버가 거절한다.
- `messages`는 차례로 보여 주고 "다음"은 클라이언트에서만 넘긴다. 새로고침하면 그 단계의 첫 메시지부터 다시 보여 준다.
- `focus.kind`: `action`(허용 행동의 카드·버튼), `card`(`card`는 `CardRef`), `zone`(`zone`: `p1.hand` 등), `hud`(`hud`: `p1.hp`, `p2.hp`, `phase` 등), 없으면 `null`.
- `failed`이면 각본과 다른 판정이 나온 것이다. 수동 모드로 넘어가지 않으며 그만두기만 할 수 있다.

| 주소 | 설명 |
|---|---|
| `GET /battlelog/play/api/tutorials/` | `{tutorials: [{id, title, steps, available}]}` |
| `POST /battlelog/play/api/tutorial/` 본문 `{lesson}` | 로그인 불필요. `{ok, view_token, seats: {p1}, urls: {p1, viewer}}`(201). 준비 안 됨 503, 주소당 10분 20회 초과 429 |

튜토리얼이 필요 없는 사용자는 로비의 튜토리얼 카드에서 "숨기기"를 눌러 한 줄로 접어 둔다. 기기에 기억하고(`localStorage`
`lumen-play-tutorial-hidden`), "다시 보이기"로 되돌린다.

## 전적과 리플레이

서버 `battlelog/play_records.py`, 모델 `SimulatorGameRecord`·`SimulatorReplayFrame`·`SavedReplay`.

- 기록 대상: 덱 준비를 거친 자동 판정 대전(AI·방·퀵 매치)에서 로그인한 계정이 앉은 게임(`seat_users`).
  튜토리얼·시나리오·수동 대전, 계정 없이 시작한 대전은 남기지 않는다. 같은 상대와 이어 하는 매치는 게임마다 한 줄이다.
- 장면: `broadcast_simulator_session`이 화면에 알린 뒤 `play_records.capture`가 새 이벤트가 있으면 사람 자리마다
  그 자리의 envelope를 한 장씩 남긴다. 행동 목록·시계·주소는 빼고 덱 준비 정보는 단계 값만 남긴다.
  envelope의 `events`에는 지난 장면 뒤에 생긴 이벤트만 들어 있다. 실패해도 대전에는 영향이 없다(로그만 남김).
- 쓴 덱과 AI 난이도: 게임을 시작할 때 `decks`(자리별 카드 장수)와 `ai_level`·`ai_requested`에 남긴다. 관리자 통계가 쓰고, 전적·리플레이
  응답에는 넣지 않는다(상대 덱이 드러난다). 지난 게임은 `backfill_game_decks`로 채운다(`docs/ADMIN.md`).
- 시점: 그 자리에서 보이던 그대로다. 상대 손패처럼 비공개였던 카드는 리플레이에서도 가려져 있다.
  사람끼리 대전은 두 자리를 다 남기므로 리플레이에서 "상대 시점"으로 바꿀 수 있다.
- AI 판단: AI가 둔 장면에는 그 수를 고를 때의 선택지와 확률을 함께 남긴다(`play_thoughts.py`, 만드는 곳은 `game/ai_thought.py`).
  AI가 고르면서 이미 계산한 값이라 대전 중에도 리플레이를 볼 때도 다시 계산하지 않는다. 브라우저가 계산한 판단은 `ai_answer`의
  `decision.thought`로 오고, 서버는 정해진 칸과 크기만 남긴다. AI의 패가 드러나므로 끝난 게임의 리플레이에서만 주고, 대회 매치는 남기지 않는다.
- 끝: 게임이 끝나면 장면을 xz로 압축해 `replay`에 합치고 장면 행을 지운다(4턴 37장면 약 22KB).
  끝나지 않고 세션이 사라졌거나 3시간 움직임이 없으면 정리 명령(`archive_simulator_sessions`, `cleanup_battle_sessions`)이 "중단"으로 닫는다.
- 보관: 리플레이 본문은 30일 뒤 비우고 전적 줄은 남긴다. 누군가 저장한 리플레이는 비우지 않는다.
  저장을 모두 풀면 다음 정리 때 비운다.
- 저장: 로그인한 계정은 볼 수 있는 리플레이를 100개까지 저장한다(제목, 시점). 주소를 받은 다른 플레이어의 리플레이도 저장할 수 있다.
- 공개: 그 게임의 플레이어만 저장하면서 공개할 수 있다. 공개한 리플레이는 "공개 리플레이" 목록에서 누구나 찾아 본다.
  운영진은 관리자 화면(저장한 리플레이)에서 공개를 끄거나 지운다.

| 주소 | 설명 |
|---|---|
| `GET /battlelog/play/api/records/` | 로그인 계정의 최근 50게임 `{records: [...], summary: {win, loss, draw}, summary_by_kind: {pvp, ai}}`(상대 종류별 합계). 비로그인은 `{login_required: true}` |
| `GET /api/mobile/v1/simulator/records` | 앱(JWT). 같은 형태이고 `replay_url`이 절대 주소다 |
| `GET /battlelog/play/api/replays/<token>/?seat=p1` | `{record, seat, seats, frames: [envelope…]}`. 토큰을 아는 사람은 볼 수 있다. 없거나 보관 기간이 지나면 404 |
| `GET /battlelog/play/api/replays/<token>/card-metadata/?ids=` | 세션이 지워진 뒤에도 쓰는 카드 카탈로그 |
| `POST /battlelog/play/api/replays/<token>/save/` | 본문 `{seat, title, public}`. 저장하거나 제목·공개 여부를 바꾼다. `{saved: {title, public, seat, saved_at}}`. 비로그인 401, 플레이어가 아닌데 공개하거나 저장 한도를 넘으면 400 |
| `POST /battlelog/play/api/replays/<token>/unsave/` | 저장 해제 `{removed}` |
| `GET /battlelog/play/api/replays/saved/` | 내가 저장한 리플레이 `{saved: [...], limit}` |
| `GET /battlelog/play/api/replays/public/?q=&kind=&offset=` | 공개 리플레이 30개씩 `{replays: [...], next_offset}`. 제목·플레이어 이름·캐릭터 이름으로 찾고 `kind=ai`(AI와 대전)·`pvp`(사람끼리)로 거른다 |

전적 한 줄: `token, side, result(win·loss·draw·abandoned·playing), reason, turns, game_number, match_format, kind(ai·pvp),
me{name, character}, opponent{name, character, controller}, started_at, finished_at, replay(볼 수 있는지), replay_url`.
내 전적 줄에는 `saved`·`public`, 저장·공개 목록 줄에는 `title, public, saved_at`(저장 목록은 `mine`: 내가 플레이한 게임인지)이 더 붙는다.
내 전적·저장 목록 줄의 `opponent_profile_url`은 내가 상대한 플레이어의 프로필 경로(`/common/profile/<id>`)이고, 플레이하지 않은 게임이거나 상대가
AI·비로그인·탈퇴한 계정이면 빈 문자열이다. 화면은 값이 있는 줄에 프로필 버튼을 둔다. 공개 목록에는 싣지 않는다.
리플레이 응답의 `ai`는 AI 판단 `{thoughts: {"장면 번호(0부터)": [판단…]}, cards: {코드: {card_id, name}}}`이다(없으면 null).
판단은 그 결과가 보이는 장면에 붙는다. 칸: `kind(ready·get·discard·catch·combo·decision·other)`, `how`(`mix` 적힌 확률대로 뽑음 ·
`best` 가장 높은 것을 고름 · `plan` 콤보 계획), `options: [{type, codes, label, p, win, picked, out}]`(`p` 확률, `win` 둬 봤을 때의 예상 승률,
`out` 위험해서 미리 뺌), `rival: [{code, p}]`(상대 카드 예측), `damage`·`route`(콤보 계획), `side, turn, by(client·server), ms, cols, cells`.
리플레이 응답에는 `can_save`(로그인), `can_publish`(그 게임의 플레이어), `saved`(내 저장 정보 또는 null)가 더 붙는다.

화면

- 로비 오른쪽 열의 전적·리플레이 카드(`components/Records.tsx`): 탭 "최근"(고른 상대 종류의 승패와 승률(무승부 제외), 최근 5게임, 더 보기로 50게임) ·
  "저장"(★, 🌐는 공개) · "공개"(검색, 더 보기). 로그인하지 않았으면 공개 리플레이만 보인다.
  한 줄은 양쪽 캐릭터 얼굴 사이에 "vs 상대"를 적는다(왼쪽이 나). 이름 끝에 붙는 캐릭터("닉네임(이제벨)")는 서버가 떼고 준다.
  필터: 상대(전체·플레이어·AI)는 모든 탭, 결과(승리·패배)는 최근·저장 탭. 앱 전적 목록에도 상대 필터가 있다.
  리플레이가 남은 줄을 누르면 `?replay=<token>&seat=<내 자리>`로 연다. 앱은 대전 화면 아래 같은 목록을 두고 WebView로 연다
  (`battle-nav`가 `?replay=`를 WebView 안에 둔다).
- 리플레이(`components/Replay.tsx`): 오른쪽 위(휴대폰은 위 가운데) 재생 막대. 처음·이전·재생/멈춤·다음, 장면 막대, 장면 번호.
  다음 장면으로 한 칸 갈 때는 그 사이 이벤트를 실제 대전처럼 재생하고, 건너뛸 때는 바로 그 장면을 보여 준다.
  키보드 ←/→, Home/End, 스페이스(재생). 보드는 누를 수 없고, 제한 시간·"상대 차례" 표시는 숨긴다. 마지막 장면에서 승패를 보여 준다.
  AI 판단이 남은 리플레이에는 "AI 판단" 버튼이 있다(`components/ReplayThought.tsx`). 펴면 지금 장면에서 AI가 견준 선택지의 확률과 예상 승률,
  상대 카드 예측을 보여 주고, 이전·다음 판단으로 옮길 수 있다. 펴 두었는지는 기기가 기억한다(`lumen-play-replay-ai`, 처음에는 접혀 있다).
  ☆(저장한 리플레이는 ★)로 제목을 붙여 저장하고, 플레이어면 "공개 리플레이 목록에 올리기"를 고른다. 🔗(공유)는 "처음부터"
  또는 "타이밍 지정"으로 주소를 복사한다. 타이밍 지정은 지금 보는 장면 번호를 `&at=<1부터>`로 붙이고, 받은 사람은 그 장면에서 시작한다
  (장면 수를 넘으면 마지막 장면).

## 다른 기기에서 이어하기

서버 `battlelog/play_active.py`. 자리 토큰은 대전을 시작한 기기에만 남으므로(웹 localStorage `lumen-play-last-game`,
앱 설정 저장소), 로그인한 계정이 앉은 자리(`document.seat_users`)를 서버가 찾아 그 자리 주소를 같은 계정의 다른 기기에 준다.
PC 웹 ↔ 휴대폰 웹 ↔ 앱 어디서 시작했든 이어받는다. 한 자리에 여러 기기가 함께 접속할 수 있어 먼저 연 기기를 끊지는 않는다.

| 주소 | 설명 |
|---|---|
| `GET /battlelog/play/api/active-games/` | 로그인 계정의 진행 중인 자동 대전(최근 움직인 순, 5개) `{games: [...]}`. 비로그인은 `{login_required: true}` |
| `GET /api/mobile/v1/simulator/active` | 앱(JWT). 같은 형태이고 `url`이 WebView로 여는 절대 주소다 |

한 줄: `view_token, seat, seat_token, url, status(playing·preparing), kind(ai·pvp), me{name, character},
opponent{name, character, controller}, turn, phase, game_number, updated_at`. 끝난 게임, 만료된 세션, 튜토리얼·시나리오·훈련장은 빠진다.

화면: 웹 로비 맨 위 "진행 중인 대전"(`components/Resume.tsx`), 앱 대전 화면 맨 위. 계정 목록이 비었으면 이 기기에 남은 자리만 보인다.

## 훈련장

서버 `battlelog/play_practice.py`, 화면 `components/Practice.tsx`. 한 사람이 양쪽 카드를 모두 조작해 자동 판정을 시험한다.
전적에 남지 않고 이어하기 목록에도 나오지 않는다.

- 만들기: `POST /battlelog/play/api/new/` `{opponent: "practice", p1_deck, p2_deck}`(로그인 필요, 두 덱 모두 볼 수 있어야 한다).
  수동 모드 세션이 만들어지고 덱 준비는 기본 배치로 건너뛴다. 양쪽 자리 계정이 모두 만든 사람이고, 응답에는 p1 자리만 있다.
- 훈련장 자리는 모든 카드를 공개로 본다(카드 공개 운영자와 같은 시점). envelope에 `practice`가 붙는다(필드 추가):
  `{enabled, stage: "arrange"|"battle", can_start, start_issues: [..], has_arrangement, outside}`. 다른 대전은 `null`이다.
- 배치(`stage: "arrange"`): 수동 모드 행동(`move_card`, `hp`, `fp` …)으로 양쪽 카드의 영역·HP·FP를 정한다. 수동 행동은 원래
  어느 자리에서든 양쪽 카드를 옮길 수 있다. 화면은 상대 카드 끌어 옮기기와 "카드 배치" 표(카드마다 영역 선택)를 연다.
- 판정 시작: WebSocket `{type: "practice_start", payload: {priority_player}}` → `practice_start_ack`. 양쪽 배틀 존에 세트 카드가
  아닌 기술이 정확히 1장씩 있어야 한다(`start_issues`). 같은 세션을 자동 모드로 바꿔 배틀 페이즈부터 판정한다
  (`initialize_automatic_scenario_document`, 되감기는 끈다). 시작 직전 배치는 `document.practice.arrangement`에 남는다.
- 판정 중(`stage: "battle"`): 한 자리의 `legal_actions`에 양쪽 행동이 함께 오고 행동마다 `seat`가 붙는다. 상대 자리가 고르는
  선택이면 `pending_decision`도 그 자리의 것이다(선택지 포함). 기권·일시 정지·되감기는 조작하는 자리의 것만 온다.
  상대 자리의 행동은 명령에 `act_as: "<seat>"`를 붙여 보낸다(훈련장이 아니면 무시된다). 단계 넘기기처럼 양쪽이 같은 행동은
  `action_id`도 같을 수 있으므로 클라이언트는 `seat`와 함께 구분한다. 화면은 상대 자리의 행동·선택 이름 앞에 "상대 ·"를 붙인다.
- 배치로: `{type: "practice_arrange", payload: {restore}}` → `practice_arrange_ack`. `restore: false`는 지금 상태 그대로,
  `true`는 판정 직전 배치로 수동 모드에 돌아간다. 이벤트 순번(seq)은 이어진다.
- 게임 바깥: 만들 때 양쪽 캐릭터가 덱에 넣을 수 있는 카드(자기 캐릭터·중립의 공격·수비·특수 기술과 얼티밋, 규칙 릴리스에 있는 것만,
  특성 제외)를 같은 이름 제한 장수만큼(얼티밋은 1장) `document.practice.outside[side]`에 만들어 둔다. 인스턴스 id는 `<side>-outside-<n>`.
  다른 캐릭터 기술을 들여오는 특성(키메라 등)의 타 캐릭터 카드는 넣지 않는다. 엔진의 영역이 아니므로 판정에는 끼지 않는다.
  envelope `practice.outside`는 `{p1: [..], p2: [..]}`로 같은 카드끼리 묶은 카드(`count`장 남음, `instance_id`는 다음에 꺼낼 카드)이고,
  이 기능 전에 만든 훈련장은 `null`이다.
  화면("카드 배치" 표)은 게임 바깥을 접어 두고, 제목을 누르면 검색 입력란(카드명·종류·카드 번호)과 함께 펼친다.
  대전판에서는 양쪽 더미 줄(루멘·브레이크·사이드) 끝에 "게임 바깥" 버튼이 붙는다(`components/OutsidePile.tsx`). 누르면 펼친 더미 패널
  (ZoneDock)에 검색 입력란과 카드가 나오고, 카드를 끌어 그 주인의 영역에 놓으면 한 장을 꺼낸다. 보드의 카드를 게임 바깥 버튼이나
  패널에 끌어 놓으면 되돌린다. 끌어 놓기에서 게임 바깥은 `dragMoves.ts`의 `OUTSIDE_ZONE`이다(엔진의 `ZoneName`에는 없다).
  정렬은 캐릭터 → 속도(빠른 순, 속도 없는 카드는 뒤) → 카드명이고, 세츠메이(중립) 카드는 항상 캐릭터 카드 아래에 둔다.
  배치 중에만 `{type: "practice_take", payload: {card_instance_id, to_zone}}`로 한 장을 그 카드 주인의 영역(캐릭터·패시브 제외)에 꺼내고,
  `{type: "practice_put_back", payload: {card_instance_id}}`로 영역의 카드(덱에 있던 카드 포함)를 게임 바깥에 되돌린다(`*_ack`).
  수동 모드 상태는 `initial_state`에 이벤트를 다시 적용한 결과이므로, 이때 지금 상태를 새 기준점으로 삼는다(그 전 수동 행동은 되돌릴 수 없다).
  판정 직전 배치로 돌아가면 게임 바깥도 그때(`practice.arrangement_outside`)로 돌아간다.
- 게임 시작 토큰: 훈련장은 "게임 시작 시" 효과를 거치지 않으므로, 그 캐릭터의 카드가 게임 시작 시 만드는 토큰(CMYK 뉴 싱글 10장,
  델피 개러지 3장)을 게임 바깥에서 꺼낸다. 규칙 릴리스의 `game_start` 효과에서 찾고 덱에 그 카드가 없어도 준다.
  `document.practice.tokens[side]`에는 `{card, limit}`만 두고, `practice.outside`에는 보드에 있는 장수를 뺀 만큼 카드 묶음으로 보낸다
  (다 꺼내면 빠진다). 소멸한 토큰은 다시 꺼낼 수 있다. 토큰 묶음에는 놓을 수 있는 영역 `zones`가 있다(루멘·리스트, 뉴 싱글은 패도).
  꺼내기·되돌리기·세트는 카드와 같은 메시지를 쓴다. 뉴 싱글은 패에서 CMYK 기술로 취급되므로 세트할 수 있다.
  CMYK의 "10장 생성"은 이미 꺼낸 만큼 빼고 만든다. 엔진이 읽지 않는 델피의 "개러지 토큰" 숫자는 훈련장에서 보내지 않는다.
- 세트(CMYK): 판정은 배틀 페이즈부터라 잼 데이의 배치·세트를 거치지 않으므로 배치에서 미리 세트한다. 배치 중에
  `{type: "practice_set", payload: {card_instance_id, attached}}` → `practice_set_ack`. `attached: true`는 카드를(어느 영역이든, 게임 바깥
  포함) 그 주인의 배틀 존으로 옮겨 세트하고, `false`는 세트만 풀어 배틀 존에 둔다. 한쪽에 3장까지이고 CMYK가 가진 CMYK 기술만 된다.
  envelope `practice.settable`이 세트할 수 있는 카드의 `instance_id` 목록이다. 기술보다 먼저 세트하거나 세트한 뒤 기술을 바꿔도 되고,
  판정을 시작할 때 배틀 존의 기술에 붙인다. 이후는 레디에서 세트한 것과 같다(배틀이 끝나면 패로 돌아온다).

## 픽스처

서버 없이 화면을 만들 수 있도록, 계약 테스트가 진행한 대전의 각 단계를 역할별 envelope로 저장한다.

```powershell
.\scripts\export-play-fixtures.ps1
```

1. `manage.py export_play_sample`이 설정된 DB에서 캐릭터 두 명과 그 카드 일부를 **읽기만** 해서
   `play/fixtures/source/sample.json`으로 내보낸다. 기본은 루트(3) 대 니아(2)이고 `-P1`, `-P2`로 바꾼다.
2. 계약 테스트가 그 카드로 인메모리 SQLite에서 대전을 진행하며 각 단계를 저장한다.
3. `manage.py export_fx_cards`가 모든 카드와 효과 목록을 **읽기만** 해서 `play/fixtures/fx-cards.json`으로 내보낸다
   (연출 고르기용, `docs/PLAY_FX_PACKS.md`). 이것만 다시 뽑으려면 `-FxCards`를 붙인다.

결과물:

- `play/fixtures/step-NN-<phase>-<step>.json`: 파일마다 `{p1, p2, viewer}` envelope
- `play/fixtures/cards.json`: `card-metadata` 응답과 같은 형태의 카드 카탈로그(실제 이미지 URL 포함)

DB 없이 만들려면 `-Synthetic`을 붙인다(이미지 없는 합성 카드). 생성물이라 커밋하지 않는다.

시나리오의 카드 효과는 비워 두어 진행이 결정적이다. 이름·수치·효과문·이미지만 실제 카드에서 온다.
루멘 → 레디 → (배틀 자동 판정) → 획득 → 회복을 반복하며, 콤보·캐치·효과 선택 장면은
효과 정의를 켠 시나리오를 따로 만들어야 나온다.

## 로비: AI 대전 · 방 · 퀵 매치

대전 전 화면(로비)은 `battlelog/play_lobby.html`(`base_v2.html` 상속)로 그려 다른 DB 화면처럼 사이트 머리글·바닥글 아래에 놓는다. 사이트 라이트 테마도 로비에는 적용된다. `?game=`(또는 `?fixtures`)가 있는 대전 화면은 `play.html`로 전체 화면을 쓴다.

사이트의 시뮬레이터 시작 화면(`/battlelog/simulator/`, GET)과 대전 클라이언트(`/battlelog/play/`)는 같은 로비를 보여 준다.
예전 시작 화면(규정 선택·양쪽 덱 지정 폼)은 `/battlelog/simulator/?legacy=1`로 열고, 예전 폼 POST는 그대로 받는다.
번들 주소에는 파일 수정 시각(`?v=`)을 붙여 배포 뒤 예전 번들이 캐시에 남지 않게 한다.

- **AI와 대전**: 내 덱과 등록된 AI 상대를 고른다(`GET /battlelog/play/api/ai-decks/`, `POST /battlelog/play/api/new/`의 `ai_deck`). 목록 맨 위의 **랜덤 캐릭터**는 무작위 AI 덱과 대전한다(`ai_deck: "random"`).
- **방** (`play/src/RoomLobby.tsx`, 서버 `battlelog/play_rooms.py`, 모델 `SimulatorRoom`): 방장이 방을 만들면 6자리 코드와
  초대 링크(`/battlelog/simulator/?room=CODE`)가 생긴다. 참가자가 코드나 링크로 들어오면 각자 자기 덱만 고르고, 둘 다 "준비 완료"하면
  대전을 만든다(방장 p1, 참가자 p2). 방장은 자동 판정·수동(샌드박스)과 제한 시간을 정한다. 상대에게는 내 덱의 캐릭터만 보인다.
  덱을 바꾸면 준비가 풀린다. 덱 권한은 그 덱을 고른 플레이어 계정으로 확인한다(`start_session(..., player2_user=)`).
- **공개 방 · 비공개 방** (`SimulatorRoom.is_public`, 기본 비공개): 방 만들기에서 공개 범위를 고른다. 비공개 방은 지금처럼
  초대 링크·코드로만 들어온다. 공개 방은 방 탭 아래 **공개 방 목록**(`GET rooms/public/`)에 보이고 누구나 "들어가기"로 참가한다.
  목록에는 대기 중이고(`status = waiting`), 참가자 자리가 비었고, 만료되지 않았고, 방장 화면이 20초 안에 소식이 있었던
  (`host_seen_at`, `PUBLIC_STALE`) `kind = "room"` 방만 오래 기다린 순으로 나온다(최대 50개). 시작·종료·만료된 방, 퀵 매치 대기실,
  튜토리얼·시나리오·AI 대전(방을 거치지 않는다)은 나오지 않는다. 줄마다 방장 이름 · 캐릭터 · 대전 방식과 제한 시간 · 진행 방식(정해졌으면) ·
  만든 시각("방금", "3분 전", 마우스를 올리면 시각)을 보여 주고, 10초마다(화면이 보일 때) 또는 "새로고침"으로 다시 읽는다.
  토큰·덱 구성은 싣지 않는다. 내 계정이 만든 방은 `mine`으로 표시해 들어가기를 막는다. 방장은 대기실에서 공개·비공개를 바꿀 수 있고
  (`rooms/<code>/visibility/`), 공개 방에 상대가 들어오면 소리로 알린다.
- **퀵 매치**: 덱과 받아들일 진행 방식(단판 · 매치(3판 2선승) · 무한 중 하나 이상)을 정하고 기다리면, 고른 방식이 하나라도 겹치는
  다른 플레이어(다른 계정) 중 가장 오래 기다린 사람과 짝을 지어 바로 자동 판정 대전을 만든다(레디 10초 · 효과 선택 30초).
  어느 쪽이든 상관없는 사람은 여러 방식을 고르면 된다. 겹치는 방식이 여럿이면 단판 → 매치 → 무한 순서로 앞선 것을 쓴다
  (`play_match.common_format`). 대기 중에는 `room.options.formats`(받아들이는 방식들, 하나만 골랐으면 `format`도)가,
  짝이 지어지면 정해진 방식이 `room.options.format`과 세션 `match.format`에 남는다. 예전 본문의 `format` 하나도 받고,
  방식을 보내지 않는 예전 앱은 `endless`로 본다. 고른 방식은 기기에 기억한다. 화면이 20초 넘게 소식이 없는 대기자는 짝을 짓지 않는다.
  **줄 서기**(`play_rooms._run_matchmaking`): 들어오면 먼저 내 대기실을 만들어 줄에 서고, 그때와 대기 화면이 갱신될 때마다(1.5초)
  줄 전체를 오래 기다린 순서(`created_at`)로 짝짓는다. 동시에 들어와 서로를 못 봤거나 잠깐 소식이 끊겼던 사람도 다음 갱신에서 짝이 되고,
  순서는 그대로다. 두 행만 pk 순서로 잠그고 다시 확인한다. 나중에 선 쪽의 토큰이 먼저 선 쪽 대기실의 참가자 토큰이 되고, 나중 쪽이 예전
  코드로 `state`·`leave`를 불러도 옮긴 방을 돌려준다(`room.code`가 바뀐다). 한 계정은 한 자리만 선다(새로 서면 예전 줄은 `closed`).
  화면이 살아 있으면 만료되지 않고, 창을 닫으면 `away`로 바로 줄에서 빠진다(새로고침하면 순서 그대로 돌아온다).
  웹의 갱신은 워커 타이머(`net/ticker.ts`)라 백그라운드 탭에서도 늦어지지 않는다. 로비의 다른 탭을 보는 동안에도 줄이 유지된다. 덱을 쓸 수 없게 된 사람이나 대전을 만들지 못한 짝은
  `closed`와 `room.error`로 끝낸다. 취소하는 사이 짝이 지어졌으면 `leave`가 `started` 방을 돌려주고 화면은 대전으로 옮긴다.
  메뉴와 대기 화면에 지금 매칭을 기다리는 플레이어 수(짝짓기 후보와 같은 기준, 나 포함)를 보여 준다. 메뉴는 방식별 대기 인원도
  (여러 방식을 고른 사람은 방식마다 한 번씩 센다), 대기 화면은 내가 고른 방식 중 하나로 기다리는 인원을 보여 준다.
  짝이 지어지면 소리·탭 제목·진동과, 다른 탭을 보고 있으면 브라우저 알림(시작 버튼을 누를 때 권한을 묻는다)으로 알리고,
  "매칭 완료! 상대: 이름 · 캐릭터"를 1.6초 보여 준 뒤 대전으로 옮긴다.
  **공개 방 배정**: 웹 로비의 퀵 매치(본문 `rooms`가 `false`가 아니면)는 짝을 지을 퀵 매치 대기자가 없을 때 기다리는 공개 방의
  빈 참가자 자리에 들어간다(`play_rooms._claim_public_room`). 대상은 목록과 같은 기준에 자동 판정 방만이고, 내 계정의 방은 빼며,
  진행 방식이 정해진 방은 고른 방식과 겹쳐야 한다(정해지지 않은 방은 내가 고른 첫 방식을 `room.options.format`에 남긴다).
  참가자는 고른 덱으로 이미 준비 상태이고, 방장이 이미 준비했으면 바로 대전을 만든다. 아니면 응답 `room.kind = "room"`을 받은
  로비가 방 토큰을 저장하고 방 탭(대기실)으로 옮긴다. 줄에 선 뒤에도 방장이 이미 준비한 공개 방이 생기면 바로 시작한다. 두 요청이 같은 방을 잡지 않도록 자리는
  `guest_token IS NULL` 조건부 UPDATE로 채운다(갱신된 줄이 없으면 다음 후보로 넘어간다). 공개 방도 없으면 예전처럼 새 퀵 매치
  대기실을 만들어 기다린다(대기 화면 · "매칭 취소"). 비공개 방은 퀵 매치에 잡히지 않는다. 앱 API(`simulator/quick`)는 본문 `rooms: true`를
  보내는 앱(공개 방을 아는 버전)만 공개 방에 배정한다. 예전 앱은 응답 `kind`가 늘 `quick`이라고 여기므로 예전 동작 그대로다.
- **덱 준비**: `preparation.players[side].character`(`name`, `img`, `icon_img`, `color`)는 상대에게도 온다. 준비 화면 머리에
  상대 캐릭터를 보여 준다. 덱 구성·손패 배치는 여전히 내 좌석에만 온다.
- **상대 시작 패**: `setup_completed`의 `revealed_hand_cards`(`card_id`, `code`, `name`)로 기록 창에 "상대 시작 패"를 남긴다
  (관전자는 두 플레이어 모두). 교환을 마친 최종 손패는 서로 공개된다(룰북).

API(모두 POST, JSON). 자리 토큰은 주소에 싣지 않고 본문 `token`으로만 보낸다. 응답은 `{ok, token, room}`이고 `room`은 요청한 자리 시점이다.

| 주소 | 본문 | 설명 |
|---|---|---|
| `/battlelog/play/api/rooms/` | `deck_id?`, `mode`, `ready_timeout_seconds`, `effect_timeout_seconds`, `public?`(기본 비공개) | 방 만들기(방장 토큰). 응답 `room.public` |
| `/battlelog/play/api/rooms/public/` (GET) | 없음 | 공개 방 목록 `{ok, rooms: [{code, host_name, character, host_ready, mode, ready_timeout_seconds, effect_timeout_seconds, format, created_at, mine}]}` |
| `/battlelog/play/api/rooms/<code>/visibility/` | `token`(방장), `public` | 대기 중인 방의 공개 여부 바꾸기 |
| `/battlelog/play/api/rooms/<code>/join/` | `deck_id?` | 참가(참가자 토큰) |
| `/battlelog/play/api/rooms/<code>/state/` | `token` | 방 상태(1.5초마다 갱신, 대기 표시) |
| `/battlelog/play/api/rooms/<code>/deck/` | `token`, `deck_id` | 내 덱 고르기(준비 해제) |
| `/battlelog/play/api/rooms/<code>/ready/` | `token`, `ready` | 준비. 둘 다 준비하면 대전 생성 |
| `/battlelog/play/api/rooms/<code>/leave/` | `token` | 나가기(방장이 나가면 방이 닫힌다) |
| `/battlelog/play/api/rooms/<code>/away/` | `token` | 대기 화면이 닫힐 때 보낸다. 다시 `state`를 부를 때까지 짝짓기·공개 방 목록에서 뺀다 |
| `/battlelog/play/api/quick/` | `deck_id`, `formats?`(`single`·`bo3`·`endless` 목록 또는 쉼표 문자열), 예전 `format?` 하나, 둘 다 없으면 `endless`, `rooms?`(기본 `true`, `false`면 공개 방 배정 안 함) | 퀵 매치 대기 또는 방식이 겹치는 상대와 바로 짝짓기, 없으면 공개 방 빈자리(응답 `room.kind = "room"`). 대기 중 `room.quick_waiting`(고른 방식 중 하나로 기다리는 플레이어 수) |
| `/battlelog/play/api/quick/status/` (GET) | 없음 | 퀵 매치 메뉴: `{ok, waiting, formats, live}` 지금 매칭을 기다리는 플레이어 수(전체·방식별)와 랜덤 관전으로 볼 수 있는 진행 중인 게임 수 |
| `/battlelog/play/api/watch/random/` (GET) | 없음 | 랜덤 관전: 진행 중인 게임 하나 `{ok, view_token, url, p1, p2, turn, game_number}`(사람끼리의 대전 우선). `url`은 자리 토큰이 없는 관전자 주소라 비공개 카드는 가려진다. `?exclude=<view_token>`은 지금 보던 게임을 뺀다. 볼 게임이 없으면 404. 후보는 전적이 진행 중인 게임(로그인한 플레이어가 앉은 AI·방·퀵 매치, 10분 안에 움직임)이고, 내가 앉은 게임·훈련장·튜토리얼은 빠진다 |
| `/battlelog/play/api/combo-routes/export/` (GET) | `?ids=3,1`(적은 순서, 최대 20개), `images`·`conditions`·`effects`·`note`=`0`이면 뺀다 | 콤보 루트 연구를 글로 내보낸다 `{ok, count, html, text}`(`combo_export.py`). 공개 루트와 내 루트만 되고, 볼 수 없는 루트는 빠진다(하나도 없으면 404). HTML은 인라인 스타일뿐이고 사용자 글은 모두 이스케이프한다. 콤보 연구 화면의 "글로 내보내기"와 덱 편집기의 "콤보 루트 넣기"(`static/deck/comboInsert.js`)가 쓴다 |

대전이 만들어지면 `room.status = "started"`이고, 요청한 자리에게만 `play_url`(자기 좌석 주소)을 준다. 로비는 그 주소로 옮겨 간다.


앱(LumenDB, `mobile/app/battle.tsx`)도 같은 세 탭(AI와 대전 · 방 · 퀵 매치)을 쓴다. 앱은 JWT로 `mobile_api`의 같은 동작을 부른다
(`LumenGG/mobile_api/simulator.py`, 내부는 `play_rooms` 재사용). 본문·응답 모양은 위와 같고, 앱 응답에는 `play_url`이 절대 주소로 오며
방(`kind = "room"`)에는 사이트 초대 링크 `invite_url`이 붙는다. 앱은 참가 중인 방(코드·토큰)을 기기에 저장해 화면을 떠났다 와도 이어 가고,
대전이 시작되면 `play_url`을 WebView로 연다.
방 탭은 웹과 같이 공개 범위(비공개 · 공개) 선택, 대기실의 공개 표시와 방장 전환, 공개 방 목록(방장 · 캐릭터 · 규칙 · 만든 시각 ·
들어가기, 10초마다와 "새로고침")을 보여 준다. 퀵 매치가 공개 방에 넣어 주면(응답 `kind = "room"`) 방 탭 대기실로 옮기고,
방장은 공개 방에 상대가 들어오면 진동으로 알림을 받는다.

| 앱 주소 (`/api/mobile/v1/`) | 웹 주소 |
|---|---|
| `simulator/rooms` | `rooms/` |
| `simulator/rooms/<code>/state·join·deck·ready·leave·visibility` | `rooms/<code>/…/` |
| `simulator/rooms/public` (GET) | `rooms/public/` (JWT가 있으면 내 방에 `mine`) |
| `simulator/quick` | `quick/` (본문 `formats` 목록, 예전 `format` 하나, 생략하면 endless. `rooms: true`면 공개 방 빈자리 배정, 생략하면 안 함) |
| `simulator/quick/status` (GET) | `quick/status/` |
| `simulator/sessions` (본문 `opponent: "practice"`, `p1_deck`, `p2_deck`) | `api/new/` 훈련장 (로그인 필요, p1 주소만 준다) |
| `simulator/tutorials` (GET, `?language=`) | `api/tutorials/` |
| `simulator/tutorial` (본문 `lesson`) | `api/tutorial/` (로그인 불필요, 웹과 같은 IP별 횟수 제한) |
