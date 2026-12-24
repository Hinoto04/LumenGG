# 마이페이지: 덱·대회·업적·꾸미기

`/common/profile/`(본인), `/common/profile/<id>`(다른 사람). 화면은 `common/profile_views.py`, 꾸미기 선택지와 저장은 `common/customization.py`(앱과 함께 쓴다), 템플릿은 `templates/common/userpage_v2.html`과 `_profile_*.html`이다.

| 탭 | 내용 | 다른 사람에게 |
|---|---|---|
| 덱 | 12개씩 페이지. 이름·태그 검색, 캐릭터·공개 범위 필터, 최신·오래된·이름·추천순 | 공개 덱만 |
| 대회 | 참가 기록과 주최 기록(`tournament/history.py`) | 공개 대회만. 일부 공개 대회는 주최자·참가자·운영진에게만 |
| 업적 | 단계별 달성 여부와 진행도, 보상, 달성한 유저의 비율. 열지 못한 꾸미기는 여기서만 보인다 | 진행도 없이. 히든 업적은 이름만 |
| 꾸미기 | 선호 캐릭터, 칭호, 대표 업적, 프로필 패널, 초상 테두리, 대전판, 카드 슬리브, 캐릭터별 슬리브. **열린 것만** 보인다 | 없음 |
| 계정 | 닉네임 변경, 계정 삭제 | 없음 |

## 닉네임

로그인에 쓰는 아이디(`User.username`)와 화면에 보이는 닉네임을 따로 둔다. 규칙과 저장은 `common/nicknames.py`, 값은 `UserData.nickname`이다.

- 정하지 않으면 NULL이고 아이디를 보여 준다. 화면·API에 이름을 낼 때는 언제나 `user.nickname`을 쓴다(`username`을 쓰면 아이디가 드러난다).
  목록에서는 `select_related('author__data')`처럼 함께 읽어 사람마다 조회하지 않게 한다. 이름으로 찾을 때는 `name_q('author', 'icontains', 값)`이다.
- 다른 사람의 닉네임, 그리고 아이디와 겹칠 수 없다(대소문자 무시). 새 아이디도 다른 사람의 닉네임과 같을 수 없다.
- 20자까지, 아이디에 쓸 수 있는 글자(`한글·영문·숫자 _ . - @ +`)와 가운데 공백만 쓴다.
- 가입할 때(웹·앱) 정할 수 있고 마이페이지의 계정 탭에서 바꾼다. 앱은 `POST /api/mobile/v1/auth/nickname`.
- 앱 API에서 다른 사람의 이름은 `author.username` 자리에 닉네임을 넣는다(배포된 앱이 그 자리를 읽는다). 본인 정보(`/sync`의 `user`)에는 `username`(아이디)과 `nickname`이 함께 있다.
- 전적·리플레이와 만들어 둔 대전에는 그때의 이름이 남는다. 대회 표시 이름(`display_name`)과 운영진이 적은 오프라인 기록(`CSDeck.user`)도 그대로다.

## 대회 기록

기록은 두 곳에서 모은다.

- `Tournament`(주최), `TournamentParticipant`(참가): 사이트에서 운영한 대회.
- `statistic.CSDeck`: 운영진이 직접 넣은 오프라인 대회 덱. `user_model`이 비어 있으면 `user`에 적힌 이름이 아이디와 **똑같을 때만** 그 계정의 기록으로 보여 준다.
  닉네임으로 적힌 줄은 자동으로 잇지 않는다. 관리자 화면(CSDeck)에서 `user_model`을 지정하면 나타난다.

순위는 단정할 수 있을 때만 적는다. 스위스는 최종 순위, 토너먼트는 우승·준우승이고 나머지는 "출전"과 전적만 보인다.

## 업적

정의는 `common/achievements.py`, 달성 기록은 `UserAchievement(user, key, seen_at)`이다.

업적(`Achievement`)은 **단계**(`Tier`) 하나 이상으로 되어 있고, 기록과 보상은 단계의 key로 잇는다. 한 단계를 이루면 다음 단계가 이어진다.
단계의 보상은 칭호·패널·대전판·테두리 가운데 몇 개든 되고 없어도 된다.

| 종류 | key | 보상 |
|---|---|---|
| 단계가 하나인 업적(`_single`) | `first_deck` | 대개 패널과 칭호 |
| 단계 업적(`_staged`) | `win_streak_3`, `win_streak_5`… (`<업적>_<목표>`) | 단계마다 다름 |
| 히든 업적(`hidden=True`) | `comeback` 등 | 이룬 사람에게만 보인다. 이루지 못한 사람이 남의 프로필에서 보면 조건을 가린다 |
| 캐릭터 숙련 | `win-<캐릭터 id>` | 그 캐릭터로 5승(상대를 가리지 않음) → 단색 슬리브 `color-<id>` |
| 캐릭터 달인 | `mission-<캐릭터 id>` | 그 캐릭터로 **로그인한 다른 플레이어** 상대 50승 → 일러스트 슬리브 `art-<id>`와 칭호 |

- 아직 이루지 못한 것만 다시 센다(`evaluate`). 예전 덱·대전·대회도 포함된다. 한 번 이루면 거두지 않는다.
- 대전은 전적(`SimulatorGameRecord`)이 "끝남"인 것만 센다. 한 계정이 양쪽에 앉은 대전은 빼고, 플레이어 상대는 로그인한 상대만 센다.
- 연승은 플레이어 상대만 본다. 사이에 낀 AI 대전은 연승을 끊지 않는다. 개근은 한국 날짜로 이어진 날이다.
- 기사회생·완벽한 승리·한 방·피날레는 전적의 `highlights`를 쓴다. 게임이 끝날 때 리플레이 장면에서 뽑는다(`battlelog/play_highlights.py`).
- `limited` 업적은 이미 끝난 행사처럼 새로 이룰 수 없는 것이다. 이룬 사람에게만 보인다. `new_lcdcs_1`은 NEW LCDCS 1회(대회 번호 31)에서 경기를 치른 참가자에게 준다.
- 우승은 사람이 4명 이상 참가한 대회만 센다(`CHAMPION_MINIMUM_PLAYERS`).

**달성 비율**(`achievement_ratios`)은 쓸 수 있는 모든 계정 가운데 그 단계를 이룬 사람의 비율이다. 단계 업적은 보는 사람이 지금까지 이룬 단계(없으면 첫 단계)의 것을 보여 준다.
달성은 본인이 접속할 때 세므로, 업적을 새로 넣은 뒤에는 `manage.py evaluate_achievements --apply`를 한 번 돌려 접속하지 않은 사람의 몫까지 채운다.

**업적 추가**: `ACHIEVEMENTS`에 한 줄을 넣고, 새 통계가 필요하면 `PlayerStats`에 속성을 더한다. 그림 보상은 `cosmetics.PANELS`·`PICTURES`에서 `achievement`에 **단계의 key**를 적어 잇는다.
이름·설명·칭호의 번역은 `common/language.py`에 넣는다. key는 DB에 남으므로 바꾸지 않는다. 단계의 목표를 바꾸면 key도 바뀌어 새 단계가 된다.

## 칭호와 대표 업적

- 칭호: 단계의 `title`. 이루면 고를 수 있고 `UserData.title`에 그 단계의 key를 저장한다. 프로필의 이름 위에 보인다.
- 대표 업적: 한 단계라도 이룬 업적 하나. `UserData.featured`에 업적의 key를 저장하므로 단계가 오르면 함께 바뀐다.

## 달성 알림

`common/unlocks.py`. 아직 알리지 않은 업적 단계(`seen_at`이 빈 줄)와 그때 열린 것을 화면에 한 번 띄운다. 물을 때마다 업적을 다시 세므로 접속하지 않은 사이에 열린 것도 다음 접속에서 나온다.

| 화면 | 언제 묻는가 |
|---|---|
| 사이트(`base_v2.html`) | 화면을 열 때(15초에 한 번까지). `static/common/unlocks.js` |
| 대전(`play.html`) | 내가 앉은 게임이 끝난 뒤. 클라이언트 `play/src/unlocks.ts`가 같은 스크립트를 부른다. 앱 WebView는 로그인이 없어 자리 토큰으로 계정을 찾는다 |
| 앱 | 로그인·실행·복귀, 화면 이동(1분에 한 번까지), 대전에서 나올 때. `mobile/src/unlock-notice.tsx` |

웹은 4초 보이거나 닫으면, 앱은 닫으면 "봤음"을 보낸다. 어느 기기에서든 한 번 보면 다시 나오지 않는다.
주소는 `POST /common/unlocks/`(`{seen: [key]}`면 봤음), 앱은 `GET·POST /api/mobile/v1/unlocks`이다.

## 앱

`mobile/app/profile.tsx`(설정·유틸리티의 "마이페이지"): 꾸미기, 업적, 대회 기록, 계정(닉네임). API는 `GET·POST /api/mobile/v1/profile`(`mobile_api/profile.py`).
꾸미기의 모양은 CSS라 React Native로 그릴 수 없어 작은 WebView(`mobile/src/profile-swatches.ts`)에 그린다. 앱은 서버가 보낸 `form`의 칸을 순서대로 그리고
`{칸 이름: 고른 것}`을 돌려보낸다. 업적 묶음의 제목과 설명도 서버가 보내므로 새 업적·꾸미기가 생겨도 앱을 고치지 않아도 된다.
1.9.0까지의 앱은 `panels`·`sleeves`와 보상 하나(`reward`, 패널이나 슬리브로 보이게 바꾼 값)만 읽는다. 이 필드도 계속 보낸다.

## 꾸미기

모양은 `common/cosmetics.py`에 CSS 배경 값으로만 적는다. 마이페이지와 대전 클라이언트가 같은 값을 받아 칠하므로 **클라이언트를 다시 빌드하지 않고** 더할 수 있다.
계정에는 key만 저장한다(`UserData.panel`, `board`, `frame`, `sleeve`, `character_sleeves`).
칸과 저장 규칙은 `common/customization.py`의 `form`·`save` 한 곳에 있다. 웹과 앱이 같은 것을 쓴다.

- 프로필 패널 이미지는 `static/common/panels/*.webp`에 둔다(`scripts/build_profile_panels.py`로 생성·최적화).
- 한정 대회 패널(`new_lcdcs_1`)은 대문 배경(`new_lcdcs_1_bg.webp`) 위에 대회 로고와 회차(`NO. 01 EDITION`) 배지를 합친 투명 마크(`new_lcdcs_1_mark.webp`)를 겹쳐 배너와 견본 어디서도 잘리지 않게 표시한다. 로고 원본 마스크는 `scripts/assets/lcdcs_logo_mask.png`에 있다.

| 슬리브 | 설명 |
|---|---|
| `default` | 원래 뒷면(빗금과 L). 화면이 그린다. 누구나 쓴다 |
| `lumen` | `static/common/sleeves/lumen.webp`. 누구나 쓴다 |
| `color-<캐릭터 id>` | 캐릭터 색 단색 천 짜임. 캐릭터 숙련(5승)으로 열린다. 색은 `CHARACTER_COLORS`, 목록에 없는 새 캐릭터는 DB `color`를 다듬어 쓴다 |
| `art-<캐릭터 id>` | 카드 일러스트(`static/common/sleeves/char-<id>.webp`, `scripts/build_character_sleeves.py`로 생성). 캐릭터 달인(플레이어 상대 50승)으로 열린다. 새 캐릭터는 그림을 만든 뒤 `ART_SLEEVE_CHARACTERS`에 더한다 |

단색 뒷면은 어두운 배틀 필드와 섞이지 않게 천 짜임 무늬, 위쪽 빛, 밝은 테두리를 넣고 너무 어두운 색은 밝힌다(`readable_color`).

캐릭터별 슬리브(`character_sleeves`, `{"2": "art-2"}`)는 대전의 지금 캐릭터에 맞춰 고른다. 3판 2선승의 다음 게임에서 덱을 바꾸면 슬리브도 바뀐다.

### 대전판과 초상 테두리

목록은 `cosmetics.PICTURES`다. **그림 파일이 있는 것만 살아난다.** 그림이 없으면 업적의 보상에도 꾸미기에도 나오지 않고,
그림을 넣고 서버를 다시 시작하면 이미 조건을 이룬 사람도 바로 쓸 수 있다. 지금은 15장이 모두 들어 있고, 새로 더하거나 바꿀 때 아래를 따른다.

1. `docs/gemini/PROFILE_BOARDS.md`(대전판 7장), `docs/gemini/PROFILE_FRAMES.md`(테두리 8장)를 제미나이에 그대로 넣는다.
2. 받은 그림을 `.temp/gemini-art/`에 `board_<key>.png`, `frame_<key>.png`로 넣는다.
3. `.venv\Scripts\python.exe scripts\build_profile_art.py --preview .temp\art.png`로 바꾸고 미리보기를 확인한다.
4. `LumenGG/static/common/boards`, `frames`의 결과를 커밋한다.

대전판은 자기 쪽 필드의 바닥에 어둡게 깔리고 상대에게도 보인다. 메뉴의 "대전판·패시브 배경"을 끄면 둘 다 사라진다.
제미나이 그림은 밝기가 크게 달라 스크립트가 비슷하게 맞춘다(`BOARD_BRIGHT`).
테두리는 가운데 구멍의 지름이 그림 너비의 64%라고 보고 얼굴에 겹친다. 스크립트가 이 비율을 맞추고,
장식이 멀리 뻗은 그림(수정·별자리·왕관 등)은 잘리지 않게 조금 작게 넣어 얼굴 가장자리를 덮는다.

## 시뮬레이터

대전을 만들 때 자리 계정의 key를 문서에 남긴다(`document.player_cards`). 그래서 **대전 도중에 바꿔도 다음 대전부터** 적용되고, 상태를 보낼 때마다 계정을 조회하지 않는다.
열려 있지 않은 슬리브가 저장돼 있으면 기본 슬리브로 둔다. 화면에는 `player_profiles`로 보낸다(`docs/PLAY_PROTOCOL.md`). 패널은 초상·덱 준비 화면의 상대 칸·방 대기실에, 대전판은 그 사람 쪽 필드에, 테두리는 초상의 얼굴에, 슬리브는 그 사람의 뒷면 카드에 쓴다.
비로그인 플레이어와 AI는 기본 모양이다.
