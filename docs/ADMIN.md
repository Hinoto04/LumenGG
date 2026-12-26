# 관리자 화면

주소는 `/admin/`이다. Django 관리자를 그대로 쓰고 모양·메뉴·입력 규칙을 바꾸고 통계 화면을 더했다. 새로 설치하는 패키지는 없다.

## 구조

- `common/admin_config.py`, `common/admin_site.py` — 관리자 사이트. 하는 일별 메뉴(`NAV`), 통계 메뉴(`STATS_NAV`), 첫 화면의 요약
- `common/admin_base.py` — 모든 ModelAdmin·인라인의 바탕(`LumenModelAdmin`, `LumenTabularInline`, `LumenStackedInline`)
- `common/admin_labels.py` — 관리자 화면에만 쓰는 한국어 칸 이름. 모델의 `verbose_name`은 공개 양식의 이름까지 바꾸므로 여기에 적는다.
- `templates/admin/`, `static/admin-theme/` — 화면. `theme.css`는 Django 기본 CSS 뒤에 실린다.
- `statistic/play_stats.py`(승률), `statistic/card_usage.py`(채용률), `statistic/admin_views.py`(화면)

새 모델을 등록할 때는 `LumenModelAdmin`을 쓰고 `NAV`에 넣는다. 넣지 않으면 "기타"에 나온다.

## None 입력

- DB가 비워 둘 수 있는 칸(`null=True`)은 `blank=True`도 함께 적는다. `null=True`만 적으면 관리자 화면이 필수로 막는다.
  `common.test_admin_site`가 모든 모델을 검사한다.
- 비워 둘 수 있는 칸 옆에는 "비우기" 단추가 붙고, 값이 없으면 `None`이라고 보인다.
- JSON 칸을 비우고 저장하면 그 칸의 기본값이 들어간다(NULL을 허용하는 칸은 None). `{}`와 `[]`는 값으로 받는다.

## 통계

| 화면 | 내용 | 권한 |
|---|---|---|
| 대전 현황 | 판 수·회원 수·많이 고른 캐릭터(사람 상대와 AI 상대를 나눔)·끝난 까닭 | `battlelog.view_simulatorgamerecord` |
| AI 승률 | 난이도별 승률과 추이, AI마다·상대 캐릭터마다의 난이도별 승률 | 같음 |
| 플레이어 | 회원별 승률(사람 상대·AI 상대), 한 사람의 상세 | 같음 |
| 캐릭터 상성 | 상성표, 캐릭터별 성적과 상세 | 같음 |
| 카드 채용률 | 기간·캐릭터·카드별 채용률, 앞 기간과의 차이, 추이 | `deck.view_deck` |

- 대전 통계는 전적(`SimulatorGameRecord`)에서 센다. 로그인한 회원이 앉은 자동 판정 대전만 있고, 연습·튜토리얼·수동 대전과 계산기로 한 대전은 없다.
- 승률은 승 ÷ (승 + 패)다. 중단한 판은 세지 않는다. 표본이 작은 승률은 흐리게 보이고, 막대의 가는 선이 95% 구간이다.
- AI 승률은 지금 로비에 있는 AI(`SimulatorAIDeck.is_active`)의 판만 센다. 전적에는 AI의 이름만 남으므로 이름으로 잇는다. 이름을 바꾸면 그 전의
  판은 예전 AI가 된다. "예전 AI 포함"을 켜면 모두 보인다.
- 난이도별 표의 "목표"는 운영자가 정한 AI의 승률이다(쉬움 40% 미만, 보통·자동 맞춤 40~60%, 어려움 제한 없음. `game/ai_difficulty.py`의 `TARGET_RATES`).
  "벗어남"은 95% 구간이 목표를 통째로 벗어났을 때만 붙으므로 판이 적으면 뜨지 않는다. "자동 맞춤"은 자동이 세 난이도 사이의 세기로 둔 판이다. 보통의 승률과
  섞이지 않게 전적의 `ai_level`에 `fit`으로 남기고, 그때 AI의 세기를 `ai_rating`에 남긴다.
- 채용률의 덱은 세 가지다: 그 기간에 만든 덱, 그 기간의 대전에 쓴 덱, 대회 덱. 대전에 쓴 덱은 넣은 덱의 승률도 보인다.

### 지난 판의 덱과 난이도 채우기

전적의 `decks`·`ai_level`은 이 기능을 배포한 뒤의 판부터 저절로 남는다. 그 전의 판은 리플레이에서 되살린다. 리플레이는 30일이면 지워지므로
배포한 뒤 바로 돌린다.

```powershell
python manage.py backfill_game_decks                      # 세기만 한다
python manage.py backfill_game_decks --apply
python manage.py backfill_game_decks --apply --sessions 백업1.jsonl.xz 백업2.jsonl.xz
```

자동 난이도로 한 지난 판은 리플레이에 실제 단계가 없다. 세션 백업 파일(`docs/SESSION_ARCHIVE.md`)을 `--sessions`로 주면 거기서 찾는다.
찾지 못한 판은 "기록 없음"으로 보인다.
