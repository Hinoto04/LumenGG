# 캐릭터 연구 노트

캐릭터마다 "전문가"가 쌓아 두는 연구 자료입니다. 자동 대전 AI의 덱 프로필을 만들고 고칠 때 이 자료를 근거로 씁니다.
세션은 끝나면 기억이 사라지므로, 전문가의 실체는 이 폴더의 문서·프로필·측정 기록입니다.
전문가 에이전트(`.claude/agents/character-expert.md`)는 이 자료를 읽고 갱신하는 방법만 정의합니다.

- 게임 규칙의 뼈대와 AI가 놓치는 공통 판단: [`docs/AI_GAME_PRIMER.md`](../AI_GAME_PRIMER.md)
- 프로필(TOML) 문법과 AI가 수를 고르는 순서: [`docs/AI_DECK_PROFILE.md`](../AI_DECK_PROFILE.md)
- 새 캐릭터 문서 양식: [`_TEMPLATE.md`](_TEMPLATE.md)

## 폴더 구성

```
docs/characters/
  README.md            이 문서(방법·도구·원칙)
  _TEMPLATE.md         캐릭터 문서 양식
  <캐릭터>.md          캐릭터 연구 문서(예: 델피.md)
  profiles/<캐릭터>_<덱>.toml   운영에 등록한 프로필 원본(대전 비교를 통과한 것)
```

## 원칙

1. **대전 비교를 통과한 것만 프로필에 넣는다.** 사람 눈에 좋은 전략이 AI에게는 손해일 수 있다.
   울프의 「하울링 보존 → 위압」은 직접 둔 판의 결정타였지만 AI 대 AI에서는 z −2.56이었다.
   규칙을 하나씩(또는 묶음을 나눠) 재고, 손해였던 규칙도 문서의 「버린 규칙」에 남긴다.
2. **근거를 적는다.** 카드 동작은 공식 Q&A 번호, 직접 둔 판은 기록 파일, 효과는 측정 결과(z, 판 수)를 적는다.
3. **룰이 애매하면 단정하지 않는다.** `AUTOMATIC_EFFECT_RULE_QUESTIONS_KO.txt`에 질문으로 남기고 문서에는 「확인 필요」로 적는다.
4. **프로필로 안 되는 것은 공통 코드 후보로 넘긴다.** 예: 위압 중 상대가 수비만 낸다는 제약, 자기 체력 지불.
   문서의 「공통 코드 후보」에 적고, 고치는 것은 따로 한다(모든 캐릭터에 영향).
5. **운영 DB·커밋은 사용자 확인 후.** AI 덱 등록·프로필 변경, `migrate`·데이터 수정, 커밋·푸시는 먼저 묻는다.
6. 니아는 연구하지 않는다(나중에 새 캐릭터로 따로 설계).

## 연구 순서

1. **읽기**: 카드 텍스트(개발 DB 또는 묶음의 룰셋), 이 캐릭터의 공식 Q&A, 기존 문서·프로필.
2. **기본 AI 관찰**: `decision_log.py`로 이 캐릭터 덱의 AI 대 AI 결정 기록을 모아, 효과 선택·콤보·겟·캐치에서 이상한 결정을 찾는다.
   (비올라·이제벨은 직접 두지 않고 이것만으로 핵심 규칙을 찾았다.)
   - 「N장까지」 선택에서 늘 0장, 늘 거절하는 효과, 늘 쓰는 비용 효과가 첫 후보다.
   - 콤보 시작 횟수가 적으면 시동기 선호·콤보 루트(플레이스타일)를 의심한다. 비올라는 효과 규칙보다 이쪽이 컸다.
3. **직접 두기**(필요할 때): `play.py`로 특징적인 국면 몇 턴만 두어도 된다. 하네스가 기존 AI 추천을 함께 보여 주므로
   추천과 갈리는 수를 모은다. 레디 수읽기(가위바위보)는 사람이 둬도 반반이라 기대하지 않는다.
   Claude가 확실히 잘하는 것은 카드 텍스트를 읽어야 보이는 판단(효과 선택, 캐치 카드, 상태 활용, 마무리)이다.
4. **규칙 후보 → 프로필**: `[prefer]`, `[[situation]]`, `[[combo]]`, `[[effect]]`, 겟 설정으로 옮긴다.
5. **대전 비교**: `profile_ab.py`로 규칙(묶음)마다 잰다. 같은 캐릭터의 덱이 둘이면 둘 다 잰다.
6. **기록**: 캐릭터 문서를 갱신하고, 통과한 프로필을 `profiles/`에 둔다.

## 도구

Python은 루트 `.venv`. 모든 명령은 저장소 루트에서 실행한다. 출력이 깨지면 `$env:PYTHONIOENCODING='utf-8'`.

### 직접 두기: `scripts/ai_research/play.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\play.py --as delphi new 33:25 --game 0
.venv\Scripts\python.exe scripts\ai_research\play.py --as delphi show
.venv\Scripts\python.exe scripts\ai_research\play.py --as delphi move 3 --why "상대 패에 상쇄기가 없어 중단"
.venv\Scripts\python.exe scripts\ai_research\play.py --as delphi move 록 암바
.venv\Scripts\python.exe scripts\ai_research\play.py --as delphi battle
```

- p1 = Claude, p2 = 기존 AI(기본 프로필). `33:25`는 묶음의 조합(p1 덱 id : p2 덱 id).
- `--as`는 작업 폴더 이름이다. 세션마다 다르게 준다(`.temp/ai-research/<이름>/`). 기록은 그 안의 `games/*.jsonl`.

### 결정 기록: `scripts/ai_research/decision_log.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\decision_log.py --deck 35 --games 4
.venv\Scripts\python.exe scripts\ai_research\decision_log.py --deck 35 --profile docs\characters\profiles\viola_35.toml --games 4
.venv\Scripts\python.exe scripts\ai_research\decision_log.py --summary .temp\ai-research\log\35_default_g0-4.jsonl
```

- p1 덱이 `--deck`인 22개 조합 × `--games`판을 두고, p1의 모든 결정을 `.temp/ai-research/log/*.jsonl`에 남긴 뒤 요약한다.
  88판에 약 2분.
- 요약: 레디·캐치·겟 카드별 횟수, 콤보 시작 횟수, 효과 선택(결정 종류 | 능력 ID | 최소~최대 장수 | 문구 → 고른 것).
  능력 ID와 결정 종류는 프로필 `[[effect]]`의 `ability`·`decision`에 그대로 쓴다.
- 프로필을 주면 규칙이 실제로 발동하는지 확인할 수 있다(대전 비교 전에 한 번 본다).

### 대전 비교: `scripts/ai_research/profile_ab.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\profile_ab.py --deck 33 --profile docs\characters\profiles\delphi_33.toml
.venv\Scripts\python.exe scripts\ai_research\profile_ab.py --deck 33 --profile new.toml --base-profile docs\characters\profiles\delphi_33.toml
```

- p1 덱이 `--deck`인 조합(22개) × `--games`판(기본 40)을 기준·새 프로필로 각각 두고 판별로 짝지어 z를 낸다.
  880판 한 번에 10~15분(PC, 작업자 10개). |z| ≥ 2면 우연으로 보기 어렵다.
- 대전 비교는 CPU를 다 쓴다. **여러 세션이 동시에 돌리지 않는다.** 다른 세션이 돌리는 중이면 기다리거나 `--workers`를 줄인다.
- 같은 판 번호를 계속 쓰면 그 판들에 맞춘 규칙이 될 수 있다. 최종 확인은 `--first-game`을 바꿔 새 판으로 한 번 더 잰다.

### 묶음

기본 묶음은 `.temp/value-net/bundle_v3.json`(커밋하지 않음, 약 60MB)이다. 개발 DB(`.temp/play-dev/play.sqlite`)의
덱 22개로 만든 모든 조합(선후 포함 482개)과 릴리스 2026.12.01-CB04 룰셋이 들어 있다.
룰셋이나 덱이 바뀌면 `export_ai_bundle`로 다시 만든다(개발 DB만 쓴다).

## 덱 id

묶음의 덱 id는 개발 DB id다. 운영 덱 번호(`lumen.hinoto.kr/deck/<번호>`)와 대응은 다음과 같다.

| 캐릭터 | 개발 id ← 운영 덱 | 운영 AI 덱 |
|---|---|---|
| 루트 | 36 ← 1642, 28 ← 1687 | |
| 레브 | 43 ← 1808 | |
| 핀프 | 34 ← 1597 | |
| 이제벨 | 45 ← 1682 | 8 「EZEBEL - 외줄타기」 |
| 린 | 37 ← 1643 | |
| 델피 | 33 ← 1832, 25 ← 1521 | 5 「DELPHI - 스트킥」(1832), 4 「DELPHI - 델드밀」(1521) |
| 키스 | 26 ← 1527, 27 ← 1562 | |
| 비올라 | 38 ← 1681, 35 ← 1641 | 7 「VIOLA - 페인주테」(1681), 6 「VIOLA - 프렐주테」(1641) |
| 무영 | 32 ← 1829 | |
| 요한 | 41 ← 1745 | |
| 타오 | 30 ← 1749, 19 ← 1578 | |
| 울프 | 39 ← 1699 | |
| 리타 | 42 ← 1786, 29 ← 1742 | |
| 이오몽 | 44 ← 1824 | |
| 미녕이 | 31 ← 1784 | |
| 부쿠키 | 40 ← 1737 | |

## 진행 현황

| 캐릭터 | 문서 | 운영 프로필 | 비고 |
|---|---|---|---|
| 델피 | [델피.md](델피.md) | 덱 25·33 | 개러지 보존·록 암바 캐치(z +1.92, +1.45). 숏클러치 반복은 공통 코드로 수정(`e3fee14`) |
| 비올라 | [비올라.md](비올라.md) | 덱 35·38 | 콤보 시동기 선호(z +1.15, +2.95) |
| 이제벨 | [이제벨.md](이제벨.md) | 덱 45 | 여제의 영역 선호 −1(z +1.62). 새 판으로 재확인 필요 |
| 울프 | [울프.md](울프.md) | 없음 | 하울링 보존은 손해(z −2.56). 나머지 규칙 중립 |

공통 코드 후보(여러 캐릭터 문서에 걸친 것):

- 자기 체력 지불을 레디 수치표가 세지 않는다(이제벨).
- 위압 중 상대가 수비만 낸다는 제약을 레디 예측이 모른다(울프).
- 상대 체력이 가드 자해 200 이하면 상대의 가드가 곧 패배라는 마무리 판단이 없다(울프).
- 「N장까지 패로 가져오기」에서 기본 AI는 0장을 고른다(비올라).
- 같은 능력의 여러 선택을 프로필에서 구분할 조건이 없다(비올라 프렐류드).
