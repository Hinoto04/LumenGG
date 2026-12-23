# 마이페이지: 덱·대회·업적·꾸미기

`/common/profile/`(본인), `/common/profile/<id>`(다른 사람). 화면은 `common/profile_views.py`, 템플릿은 `templates/common/userpage_v2.html`과 `_profile_*.html`이다.

| 탭 | 내용 | 다른 사람에게 |
|---|---|---|
| 덱 | 12개씩 페이지. 이름·태그 검색, 캐릭터·공개 범위 필터, 최신·오래된·이름·추천순 | 공개 덱만 |
| 대회 | 참가 기록과 주최 기록(`tournament/history.py`) | 공개 대회만. 일부 공개 대회는 주최자·참가자·운영진에게만 |
| 업적 | 달성 여부와 진행도 | 달성 여부만 |
| 꾸미기 | 선호 캐릭터, 프로필 패널, 카드 슬리브 | 없음 |
| 계정 | 계정 삭제 | 없음 |

## 대회 기록

기록은 두 곳에서 모은다.

- `Tournament`(주최), `TournamentParticipant`(참가): 사이트에서 운영한 대회.
- `statistic.CSDeck`: 운영진이 직접 넣은 오프라인 대회 덱. `user_model`이 비어 있으면 `user`에 적힌 이름이 아이디와 **똑같을 때만** 그 계정의 기록으로 보여 준다.
  닉네임으로 적힌 줄은 자동으로 잇지 않는다. 관리자 화면(CSDeck)에서 `user_model`을 지정하면 나타난다.

순위는 단정할 수 있을 때만 적는다. 스위스는 최종 순위, 토너먼트는 우승·준우승이고 나머지는 "출전"과 전적만 보인다.

## 업적

정의는 `common/achievements.py`의 `ACHIEVEMENTS`, 달성 기록은 `UserAchievement(user, key)`이다.

- 본인이 마이페이지를 열 때 아직 이루지 못한 것만 센다. 예전 덱·대전·대회도 포함된다. 한 번 이루면 거두지 않는다.
- 대전은 전적(`SimulatorGameRecord`)이 "끝남"인 것만 센다. 한 계정이 양쪽에 앉은 대전은 빼고, 대인전 승리는 상대도 로그인한 대전만 센다.
- 우승은 사람이 4명 이상 참가한 대회만 센다(`CHAMPION_MINIMUM_PLAYERS`).

**업적 추가**: `ACHIEVEMENTS`에 한 줄을 넣고, 새 통계가 필요하면 `PlayerStats`에 속성을 더한다. 열릴 패널은 `cosmetics.PANELS`에서 `achievement`로 잇는다
(업적 하나에 패널 하나. 테스트가 확인한다). 이름·설명 번역은 `common/language.py`에 넣는다. key는 DB에 남으므로 바꾸지 않는다.

## 패널과 슬리브

모양은 `common/cosmetics.py`에 CSS 배경 값으로만 적는다. 마이페이지와 대전 클라이언트가 같은 값을 받아 칠하므로 **클라이언트를 다시 빌드하지 않고** 더할 수 있다.
계정에는 key만 저장한다(`UserData.panel`, `UserData.sleeve`).

| 슬리브 | 설명 |
|---|---|
| `default` | 원래 뒷면(빗금과 L). 화면이 그린다 |
| `lumen` | `static/common/sleeves/lumen.webp` |
| `color-<캐릭터 id>` | 캐릭터 테마색 단색. 색은 `CHARACTER_COLORS`, 목록에 없는 새 캐릭터는 DB `color`를 다듬어 쓴다 |

단색 뒷면은 어두운 배틀 필드와 섞이지 않게 천 짜임 무늬, 위쪽 빛, 밝은 테두리를 넣고 너무 어두운 색은 밝힌다(`readable_color`).

## 시뮬레이터

대전을 만들 때 자리 계정의 key를 문서에 남긴다(`document.player_cards`). 그래서 **대전 도중에 바꿔도 다음 대전부터** 적용되고, 상태를 보낼 때마다 계정을 조회하지 않는다.
화면에는 `player_profiles`로 보낸다(`docs/PLAY_PROTOCOL.md`). 패널은 초상·덱 준비 화면의 상대 칸·방 대기실에, 슬리브는 그 사람의 뒷면 카드에 쓴다.
비로그인 플레이어와 AI는 기본 모양이다.
