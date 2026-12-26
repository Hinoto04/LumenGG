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
| 캐릭터 도전(`_feat`) | `over_max` 등 | 히든 업적이다. 캐릭터마다 하나씩, 그 캐릭터로만 이룬다. 칭호는 업적의 이름과 같다 |
| 캐릭터 숙련 | `win-<캐릭터 id>` | 그 캐릭터로 5승(상대를 가리지 않음) → 단색 슬리브 `color-<id>` |
| 캐릭터 달인 | `mission-<캐릭터 id>` | 그 캐릭터로 **로그인한 다른 플레이어** 상대 50승 → 일러스트 슬리브 `art-<id>`와 칭호 |
| 캐릭터 사냥꾼 | `hunt-<캐릭터 id>_<승 수>` | 그 캐릭터를 쓰는 상대를 5·10·25·50번 이기기 → 칭호, 50승에 수배서 패널 `hunt-<id>` |
| 비전서 | `tutor-<캐릭터 id>` | 그 캐릭터의 튜토리얼을 만든 사람에게 운영진이 준다 → 칭호, 패널·슬리브 `tome-<id>`. 받은 사람에게만 보인다 |

- 아직 이루지 못한 것만 다시 센다(`evaluate`). 예전 덱·대전·대회도 포함된다. 한 번 이루면 거두지 않는다.
- 대전은 전적(`SimulatorGameRecord`)이 "끝남"인 것만 센다. 한 계정이 양쪽에 앉은 대전은 빼고, 플레이어 상대는 로그인한 상대만 센다.
- 연승은 플레이어 상대만 본다. 사이에 낀 AI 대전은 연승을 끊지 않는다. 개근은 한국 날짜로 이어진 날이다.
- 기사회생·완벽한 승리·한 방·피날레는 전적의 `highlights`를 쓴다. 게임이 끝날 때 리플레이 장면에서 뽑는다(`battlelog/play_highlights.py`).
- 캐릭터 도전은 전적의 `highlights`에 자리별로 남은 `feats`를 쓴다. 상대를 가리지 않고(AI 포함) 끝까지 마친 게임만 센다. 아래 "캐릭터 도전" 참고.
- `limited` 업적은 이미 끝난 행사처럼 새로 이룰 수 없는 것이다. 이룬 사람에게만 보인다. `new_lcdcs_1`은 NEW LCDCS 1회(대회 번호 31)에서 경기를 치른 참가자에게 준다.
- `manual` 업적(기여·기념 `contrib` 묶음)은 세지 않고 운영진이 관리자 화면에서 직접 준다(`bug_hunter`, `translator`, `rule_contributor`, `staff_judge`).
- 플레이 도전은 어려움 AI와 로그인한 다른 플레이어를 상대한 대전만 센다. 아래 "플레이 도전" 참고.
- 우승은 사람이 4명 이상 참가한 대회만 센다(`CHAMPION_MINIMUM_PLAYERS`).

**달성 비율**(`achievement_ratios`)은 쓸 수 있는 모든 계정 가운데 그 단계를 이룬 사람의 비율이다. 단계 업적은 보는 사람이 지금까지 이룬 단계(없으면 첫 단계)의 것을 보여 준다.
달성은 본인이 접속할 때 세므로, 업적을 새로 넣은 뒤에는 `manage.py evaluate_achievements --apply`를 한 번 돌려 접속하지 않은 사람의 몫까지 채운다.

**분류 목차**: 업적이 많아 화면이 길어지므로 묶음(`GROUPS`)을 하나씩 골라 본다. 웹은 `static/common/achievements.js`가 고른 묶음만 남기고(스크립트가 없으면 그 묶음으로 넘어가는 목차),
넓은 화면에서는 옆에, 980px 이하에서는 위에 붙는다. 고른 묶음은 주소 끝(`#achievements-win`)에 남는다. 앱도 같은 목차를 위에 붙인다(`profile-swatches.ts`).
묶음마다 이룬 단계 수(`earned`)와 전체 수(`total`)를 보이는데, 이룬 것만 보이는 묶음(`EARNED_ONLY_GROUPS`: 히든·기여·기념·비전서)은 전체 수를 알리지 않는다.

**각주**: 여러 업적에 똑같이 붙는 조건(`RATED`, `SINCE`, `NO_QUIT`)은 설명에 쓰지 않고 `notes=`로 단다. 업적 화면은 설명 끝에 번호를, 묶음 아래에 글을 한 번만 적는다(`number_notes`).
앱 API는 번호와 글을 설명과 묶음의 안내에 붙여 보내므로 앱을 고치지 않아도 보인다. 달성 알림과 대표 업적에는 각주가 붙지 않는다.

**업적 추가**: `ACHIEVEMENTS`에 한 줄을 넣고, 새 통계가 필요하면 `PlayerStats`에 속성을 더한다. 그림 보상은 `cosmetics.PANELS`·`PICTURES`에서 `achievement`에 **단계의 key**를 적어 잇는다.
이름·설명·칭호의 번역은 `common/language.py`에 넣는다. key는 DB에 남으므로 바꾸지 않는다. 단계의 목표를 바꾸면 key도 바뀌어 새 단계가 된다.

**관리자 화면의 업적 목록**(`/admin/achievements/`, `common/admin_achievements.py`): 히든·비전서까지 모든 업적의 조건, 보상, 이룬 사람 수와 비율을 본다.
이름·조건·보상으로 찾고, 이룬 사람 수를 누르면 그 단계를 이룬 회원이 나온다. 그림이 없어 아직 나오지 않는 보상은 "그림 준비 중"으로 보인다.

### 플레이 도전

어려움 AI(실제로 둔 단계가 `hard`)와 로그인한 다른 플레이어를 상대한 대전만 센다(`PlayerStats._rated`). "자동 맞춤"(`fit`)과, 난이도를 남기기 전(2026-12-23 19:13 전)의 AI 대전은 세지 않는다.

| 업적 | key | 세는 것 | 언제부터 |
|---|---|---|---|
| 인간 시대의 끝이 도래했다 | `human_era` | 어려움 AI 상대 10·25·50승 | `COUNT_SINCE` |
| 캐릭터 사냥꾼 | `hunt-<id>` | 그 캐릭터 상대 5·10·25·50승 | `COUNT_SINCE` |
| 챔피언 킬러 | `champion_killer` | 이긴 상대 가운데 "챔피언" 업적을 이룬 사람 5명(같은 사람은 한 번) | `COUNT_SINCE` |
| 속전속결 | `blitz` | 5턴 이내 승리. 항복·미응답으로 끝난 판은 뺀다(`QUIT_REASONS`) | `COUNT_SINCE` |
| 거기 누구 없나요?(히든) | `anyone_there` | 퀵 매치 한 번에 상대 없이 이어서 기다린 10·30·60분 | `COUNT_SINCE` |
| 텟-카이 | `iron_wall` | `blocked` 합 5천·1만·3만 | 지난 게임 포함 |
| 누적 데미지량 | `total_damage` | `dealt` 합 10만·50만·200만·1000만 | 지난 게임 포함 |
| 누적 회복량 | `total_heal` | `healed` 합 5천·2만·10만·50만(최대 체력을 넘긴 몫은 빼고) | 지난 게임 포함 |
| 마인드 컨트롤(히든) | `mind_control` | 요한으로 추측을 한 번 이상 하고 모두 맞힌 채 승리 | 지난 게임 포함 |
| 풀 프레임 캐치(히든) | `full_frame_catch` | 정확히 13FP일 때 카드에 적힌 속도가 13인 기술로 캐치 | 지난 게임 포함 |
| 씬 스틸러(히든) | `scene_stealer` | 씬 녹턴·쉐프레파라시옹이 연 콤보 타임에서 콤보를 낸 횟수 1·5·20·50 | 지난 게임 포함 |

- 게임마다 세는 값은 전적의 `highlights`에 남는다(`battlelog/play_highlights.py`, `play_feats.py`의 `MARKS`). 배포한 뒤 `backfill_game_highlights --again --apply`,
  `evaluate_achievements --apply`를 차례로 한 번씩 돌려야 지난 게임이 들어간다. **리플레이가 있는 게임만** 채울 수 있다(전적은 2026-12-03부터 있고 리플레이는 30일 뒤 지워진다).
- 퀵 매치를 기다린 시간은 대기실(`SimulatorRoom`)의 `waiting_since`(없으면 `created_at`)부터 `host_seen_at`까지다. 화면의 소식이 3분 넘게 끊기면 그동안은 뺀다.
- `COUNT_SINCE`를 바꾸면 각주의 날짜(`SINCE`와 `language.py`의 번역)도 함께 바꾼다.
- 보상 그림 17장은 `docs/gemini/PROFILE_ACHIEVEMENTS.md`를 제미나이에 넣어 만든다. 받은 그림을 `.temp/gemini-art/`에 넣고
  `scripts\build_profile_art.py --preview .temp\art.png`(대전판·테두리·패널)와 `scripts\build_hunt_art.py --preview .temp\hunt.png`(수배서, 캐릭터마다 한 장)를 돌린다.

### 비시뮬레이터 업적·기여 보상

덱 빌딩·생태계, 대회·오프라인 입상 기록(`CSDeck`), 카드/캐릭터 평가, 리플레이 보관함, 콤보 루트 연구실, 오프라인 계산기, 프로필·계정 연차·활동(`UserData.activity`), 기여·기념(`contrib`) 묶음이 추가되었다(컬렉션과 미공개 루멘 파티는 제외).

- 활동 기록(`common/activity.py`, 마이그레이션 `0037_userdata_activity`): 덱 캡처·내보내기·가져오기(`deck_share`), 언어 전환(`languages`), 룰북·Q&A 열람(`rules_read`), 앱 캐릭터 추천 뽑기(`random_picks`, `POST /api/mobile/v1/activity`)만 `UserData.activity` JSON에 기록한다.
- 추가 보상 그림 프롬프트 17장은 `docs/gemini/PROFILE_COMMUNITY.md`에 있다. 패널 6장(`grand_library`, `lantern_courtyard`, `hall_of_fame`, `archive_vault`, `old_clocktower`, `babel_scroll`), 대전판 4장(`architect_desk`, `royal_marble`, `combo_atelier`, `autumn_path`), 테두리 7장(`quill`, `silver_crown`, `monocle`, `hourglass`, `compass`, `scarab_lens`, `scales`)까지 17장 모두 적용되어 있다.

### 비전서(튜토리얼 제작자 보상)

**주는 법**: 관리자 화면의 User achievements → 추가에서 받는 사람(아이디·닉네임으로 찾기)과 만든 튜토리얼의 캐릭터를 고르고 저장한다.
받은 사람은 다음에 접속할 때 달성 알림을 본다. 여러 명이 함께 만들었으면 한 명씩 준다. 잘못 줬으면 그 줄을 지운다.

- 칭호는 캐릭터마다 다르다(`achievements.TUTOR_TITLES`). 목록에 없는 새 캐릭터는 "{이름} 교관"이다.
- 패널과 슬리브는 그림(`static/common/panels/tome-<id>.webp`, `sleeves/tome-<id>.webp`)이 있는 캐릭터 것만 살아난다.
  그림을 넣기 전에 준 사람도, 그림이 들어가고 서버를 다시 시작하면 바로 쓸 수 있다.

**그림 만들기**: 그림 두 장으로 모든 캐릭터 것을 만든다.

1. `docs/gemini/PROFILE_TOME.md`를 제미나이에 그대로 넣는다.
2. 받은 그림을 `.temp/gemini-art/`에 `tome_cover.png`(표지), `tome_pages.png`(펼친 책)로 넣는다.
3. `.venv\Scripts\python.exe scripts\build_tome_art.py --preview .temp\tome.png`로 만들고 미리보기를 확인한다.
   회색인 곳만 캐릭터 색으로 물들고 카드의 캐릭터 마크(`scripts/assets/marks/<id>.png`)가 찍힌다. 문양이 원판에서 벗어나면 `--cover-emblem 가로 세로 지름`, `--panel-emblem`으로 맞춘다.
4. `LumenGG/static/common/sleeves`, `panels`의 `tome-*.webp`를 커밋한다.

새 캐릭터는 `cosmetics.CHARACTER_COLORS`와 `achievements.TUTOR_TITLES`에 더하고, `scripts\build_character_marks.py --only <id>`로 마크를 만든 뒤 3번을 다시 돌린다.
마크는 기술 카드의 효과 글 뒤에 깔린 것을 여러 장 겹쳐 뽑으므로 새 디자인 카드가 몇 장은 있어야 한다.

### 캐릭터 도전

이름·목표는 `achievements.ACHIEVEMENTS`의 `_feat`, 게임마다 무엇을 세는지는 `battlelog/play_feats.py`의 `FEATS`(캐릭터 id → key, 세는 것)에 있다.
게임이 끝날 때 그 자리에서 본 리플레이 장면의 이벤트를 하나씩 따라가며 세므로 엔진 상태를 건드리지 않는다.
모두 히든 업적이라 이루기 전에는 이름도 진행도도 보이지 않고, 이루면 "히든 업적" 묶음에 나온다.

| 캐릭터 | 이름 | 세는 것 |
|---|---|---|
| 니아 | 오버 맥스 | 루멘 존에 함께 있던 니아 기술(공격·수비·특수) 10장 |
| 루트 | 올 인 차지 | 「스톰브링거」의 배틀 판정이 히트·카운터. 콤보·캐치는 세지 않는다 |
| 델피 | 티배깅 | 한 턴에 「다운 스탠스」가 생긴 횟수나 풀린 횟수 3번 |
| 키스 | 예고장 수집가 | 루멘 존에 올린 예고장의 종류 6. 유일하게 여러 게임의 것을 합친다 |
| 울프 | 처형의 밤 | 상대 체력이 정확히 2500일 때 발동하고 그 턴에 승리(카드가 2500 이하에서만 쓸 수 있다) |
| 비올라 | 끝나지 않는 공연 | 「엔드리스 발라레」로 레디를 다시 진행하며 한 턴에 이어진 배틀 5번 |
| 타오 | -발- -동- | 「패왕포효권-동-」의 배틀 판정이 히트·카운터 |
| 리타 | 성녀의 회복력 | 「빛의 루멘」이 루멘 존에 있는 동안 체력 3000 이상 |
| 레브 | 블랙아웃 | 자신이 상쇄한 상대 공격의 위치 3종류(한 게임). 상대가 상쇄한 것은 세지 않는다 |
| 린 | 용광로 | 함께 가지고 있던 불씨 30개 |
| 요한 | 러시안 룰렛 | 「N.A.B.I」를 한 번 쓰는 동안 맞힌 추측 6번(처음 1번 + 반복 5번, Q-AUTO-038) |
| 이제벨 | 스포닝 풀 | 루멘 존에 함께 있던 거미 토큰 30개. 상대 리스트에 놓은 것은 세지 않는다 |
| 이오몽 | 오목눈이 10마리 | 한 게임에서 데미지 보정을 받지 않고 콤보에 쓴 기술 10장(엔진 이벤트의 `penalty_ignored`) |
| 키메라 | 드래곤볼 수집 | 브레이크 존에 모인 캐릭터 마크 15종류(중립 제외) |
| 무영 | 귀섬 스팸 | 한 턴에 상대에게 데미지를 준 횟수 6번 |
| 핀프 | 미사일 투하 | 콤보 한 번에 데미지를 준 횟수 15번(콤보를 연 공격과 도중의 효과 포함) |
| CMYK | 앨범 매진! | 「뉴 싱글」 토큰 10장이 모두 브레이크 존에 있는 채로 승리 |
| 미녕이 | HIGH한 기분이다 | 「하이텐션」을 얻은 턴이 10턴 연속 |
| 부쿠키 | 꽁꽁꽁꽁꽁 | 상대의 「서리」가 풀리지 않고 이어진 턴 5(건 턴 포함) |

새 기록을 더하거나 세는 방법을 바꾸면 `backfill_game_highlights --again --apply`로 리플레이가 남은 지난 게임도 다시 뽑고,
`evaluate_achievements --apply`를 돌린다. 리플레이는 30일 뒤 지워지므로(저장한 것은 제외) 그보다 오래된 게임은 채울 수 없다.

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
| `tome-<캐릭터 id>` | 비전서의 책 표지(`static/common/sleeves/tome-<id>.webp`). 튜토리얼을 만든 사람에게 준다 |
| `art-<캐릭터 id>` | 카드 일러스트(`static/common/sleeves/char-<id>.webp`, `scripts/build_character_sleeves.py`로 생성). 캐릭터 달인(플레이어 상대 50승)으로 열린다. 새 캐릭터는 그림을 만든 뒤 `ART_SLEEVE_CHARACTERS`에 더한다 |

단색 뒷면은 어두운 배틀 필드와 섞이지 않게 천 짜임 무늬, 위쪽 빛, 밝은 테두리를 넣고 너무 어두운 색은 밝힌다(`readable_color`).

캐릭터별 슬리브(`character_sleeves`, `{"2": "art-2"}`)는 대전의 지금 캐릭터에 맞춰 고른다. 3판 2선승의 다음 게임에서 덱을 바꾸면 슬리브도 바뀐다.

### 대전판과 초상 테두리

목록은 `cosmetics.PICTURES`다. **그림 파일이 있는 것만 살아난다.** 그림이 없으면 업적의 보상에도 꾸미기에도 나오지 않고,
그림을 넣고 서버를 다시 시작하면 이미 조건을 이룬 사람도 바로 쓸 수 있다. 그림이 필요한 패널(`PICTURE_PANELS`)과 수배서도 같다.
지금은 플레이 도전의 17장까지 모두 들어 있다. 새로 더하거나 바꿀 때 아래를 따른다.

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
