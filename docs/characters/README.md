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
  pools/<캐릭터>.md    카드 풀(card_pool.py로 만든 표, 릴리스가 바뀌면 다시 만든다)
  decks/<캐릭터>_<덱>_<이름>.txt  시험한 덱 변형(deck_ab.py 입력). 결과는 캐릭터 문서의 덱 플랜 표에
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
6. 니아는 2026-12-10부터 전문가 연구를 시도한다. 승률이 20%대에 머물면 자체 연구를 멈추고 사용자가 니아 유저들의 글을 받아 와서 진행한다.
7. CMYK·키메라는 2026-12-10에 자체 연구를 멈췄다(판단·승률이 불량). 사용자가 그 캐릭터 유저들의 글을 받아 오면 그것을 바탕으로 다시 시작한다.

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

## 성장 단계

전문가는 아래 단계로 키운다. 앞 단계가 탄탄해야 다음 단계 측정을 믿을 수 있다.

1. **플레이**: 주어진 덱을 AI가 잘 두게 한다(프로필 규칙, 공통 코드 후보). 지금 델피·비올라·이제벨·울프가 여기 있다.
2. **덱 플랜**: 이 캐릭터가 이기는 방식(승리 플랜), 핵심 카드와 바꿀 수 있는 칸(플렉스), 카드 풀에서 쓰지 않는 카드의 평가를
   캐릭터 문서 「덱 플랜」에 정리한다. 근거는 `card_pool.py` 표, 결정 기록(어떤 카드가 레디·캐치·콤보에 쓰이고 이기는 판에 나오나),
   대전 비교다.
3. **덱 구축**: 플랜에서 나온 카드 교체를 `deck_ab.py`로 하나씩 잰다. 통과한 변형을 모아 새 덱을 만들고,
   그 덱에 맞는 프로필까지 함께 다듬어 운영 AI 덱 후보로 낸다(운영 덱 등록은 사용자 확인 후).

덱 비교는 "그 덱을 AI가 두었을 때"의 결과다. 프로필이 새 카드를 못 쓰면 좋은 카드도 손해로 나온다.
그래서 카드를 넣을 때는 그 카드를 쓰는 규칙을 `--variant-profile`로 같이 시험하고, 1단계 공통 코드 후보가 덱 평가를
왜곡하는지(예: 자기 체력 지불 카드는 수치표가 과대평가) 함께 적는다.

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
- 대전 비교는 CPU를 다 쓰므로 이 PC에서 한 번에 하나만 돈다. `profile_ab.py`·`deck_ab.py`는 다른 세션의 대전이 끝날 때까지
  알아서 기다린다(잠금 `.temp/ai-research/ab/.running.lock`). 여러 전문가 세션이 동시에 일해도 된다.
- 대기열 모니터: `.venv\Scripts\python.exe scripts\ai_research\queue_monitor.py` 후 <http://127.0.0.1:8890/>.
  지금 도는 대전의 진행률·남은 시간, 대기 순서·예상 시작 시각(캐릭터 표시), 최근 끝난 대전, CPU·메모리를 3초마다 보여 준다.
  잠금·번호표·로그를 읽기만 하므로 켜고 꺼도 대전에 영향이 없다. `--once`는 상태 JSON을 한 번 출력한다.
- PyPy·CPython 자동 선택: `.temp\pypy\venv`가 있으면 첫 대전 비교가 잠금을 쥔 채로 두 쪽을 한 번 재고(예열 2판 뒤 4판)
  빠른 쪽을 `.temp\ai-research\python_choice.json`에 남겨 계속 쓴다. 판 결과는 두 쪽이 같다(PyPy는 설정 `LumenGG.ai_research_settings`).
  엔진 복사 구현(`battlelog/game/fastcopy.py`)이 바뀌거나 그 파일을 지우면 다시 잰다. 로그 첫 줄에 어느 Python인지 남는다.
  재지 않고 고르려면 `$env:AI_RESEARCH_PYTHON='cpython'`(또는 `'pypy'`).
  새 PC에 설치할 때: pypy.org에서 Windows용 PyPy 3.12를 `.temp\pypy\`에 풀고 `pypy3.exe -m venv .temp\pypy\venv` 후
  `.temp\pypy\venv\Scripts\python.exe -m pip install Django==5.1.4 djangorestframework==3.16.1 djangorestframework-simplejwt==5.5.1 channels==4.3.2 asgiref==3.11.1 bleach==6.2.0 Markdown==3.10.2 martor==1.8.1 django-summernote==0.8.20.0 requests==2.32.3 filelock==3.20.3 openpyxl==3.1.5 pypdf==6.16.1 tzdata`
  (daphne·Pillow·mysqlclient는 PyPy에서 설치되지 않고 대전에는 필요 없다).
- 같은 판 번호를 계속 쓰면 그 판들에 맞춘 규칙이 될 수 있다. 최종 확인은 `--first-game`을 바꿔 새 판으로 한 번 더 잰다.

#### AI 옵션 비교를 iMac에서 돌리기

`scripts/ai_research/mac_games.py`는 지금 작업 트리를 iMac의 `~/lumen-ab`에 복사해 대전을 돌린다. PC의 CPU를 쓰지 않는다.
커밋하지 않은 코드도 그대로 시험할 수 있고, 리그(`~/Github`)와 폴더가 따로라 서로 건드리지 않는다. `SECRET_KEYS.py`는 보내지 않는다.

```powershell
.venv\Scripts\python.exe scripts\ai_research\mac_games.py run option_ab.py old,plan,netplan 482
.venv\Scripts\python.exe scripts\ai_research\mac_games.py status
.venv\Scripts\python.exe scripts\ai_research\mac_games.py stop
```

#### iMac과 판 나눠 두기(공유 폴더)

공유 폴더(`F:\LumenShare`, 설정 `.temp\ai-research\remote.json`)에 원격 작업자가 살아 있으면 대전 한 건을 **나눠 갖기**로 둔다
(`scripts/ai_research/dist_driver.py`). 판을 4판 묶음으로 공유 폴더(`dist/<id>/`)에 놓고 PC와 iMac이 손이 비는 대로 집어 가서
빠른 쪽이 자연히 더 많이 둔다. 묶음이 떨어졌는데 iMac이 아직 두는 판이 있으면 PC가 그 판도 같이 두고 먼저 나온 결과를 쓴다
(같은 판은 결과가 같다). 그래서 어느 쪽도 오래 쉬지 않고, iMac이 느리거나 끊겨도 PC가 마저 끝낸다(대기열이 멈추지 않는다).
로그는 지금과 같은 형식에 `분산 결과: pc n판, imac m판`이 붙는다. 대전 명령(`audit_simulator_ai`)이 나누므로
이미 대기열에 있던 프로세스도 함께 나눠 둔다.
iMac은 git이 필요 없다. PC가 엔진 코드(`LumenGG`의 .py·.json·.toml, `SECRET_KEYS.py` 제외)와 작업자 스크립트를 공유 폴더에 넣는다.

1. PC: `F:\LumenShare` 오른쪽 클릭 → 속성 → 공유 → 고급 공유 → 「선택한 폴더 공유」, 권한에서 내 계정에 「변경」.
   네트워크가 「개인」이어야 한다. PC 이름은 설정 → 시스템 → 정보.
2. iMac: Finder에서 ⌘K → `smb://<PC 이름>/LumenShare` → PC 계정으로 로그인(Microsoft 계정이면 이메일과 그 비밀번호).
   `/Volumes/LumenShare`로 보인다. 시스템 설정 → 일반 → 로그인 항목에 넣으면 재시동 뒤에도 붙는다.
3. iMac(터미널) — PyPy 설치(M1은 `macos_arm64`):
   ```bash
   mkdir -p ~/lumen-worker && cd ~/lumen-worker
   curl -L --output pypy3.12-v8.1.1-macos_arm64.tar.gz https://downloads.python.org/pypy/pypy3.12-v8.1.1-macos_arm64.tar.gz
   shasum -a 256 pypy3.12-v8.1.1-macos_arm64.tar.gz      # pypy.org/checksums.html 값과 같아야 한다
   tar xzf pypy3.12-v8.1.1-macos_arm64.tar.gz
   xattr -r -d com.apple.quarantine pypy3.12-v8.1.1-macos_arm64   # "확인되지 않은 개발자" 차단 해제
   ./pypy3.12-v8.1.1-macos_arm64/bin/pypy3 -m venv pypy-venv
   ./pypy-venv/bin/python -m pip install Django==5.1.4 djangorestframework==3.16.1 djangorestframework-simplejwt==5.5.1 \
     channels==4.3.2 asgiref==3.11.1 bleach==6.2.0 Markdown==3.10.2 martor==1.8.1 django-summernote==0.8.20.0 \
     requests==2.32.3 filelock==3.20.3 openpyxl==3.1.5 pypdf==6.16.1 tzdata
   ```
4. iMac — 작업자 실행(M1 8GB는 작업자 5개). 창을 열어 두면 된다. 작업자 스크립트가 바뀌면 쉬는 동안 스스로 다시 시작한다.
   ```bash
   ~/lumen-worker/pypy-venv/bin/python /Volumes/LumenShare/remote_worker.py --name imac --workers 5
   ```
   잠자기에 들어가면 멈추므로 `caffeinate -i`를 앞에 붙이면 좋다.
5. PC — 확인: `.venv\Scripts\python.exe scripts\ai_research\remote_share.py status`(작업자 연결),
   `... remote_share.py check --deck 37`(같은 판을 PC와 iMac이 두어 결과가 판마다 같은지, 22판 약 2~3분).
   다르면 분업을 쓰지 말고 알린다. 대기열 모니터의 「원격 작업자」 칸에서도 상태·속도를 본다.

- 끄기: `remote.json`의 `"enabled": false` 또는 iMac 작업자 종료(Ctrl+C). 판 나누기는 다음 대전부터 반영된다.
- 공유 폴더 상태: `remote_share.py status`. 끝난 나눠 갖기 폴더(`dist/_done_*`)는 10분 뒤 다음 대전이 치운다.

### 카드 풀: `scripts/ai_research/card_pool.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\card_pool.py 델피 --out docs\characters\pools\델피.md
```

- 캐릭터 전용 카드와 공용 카드를 수치·효과와 함께 표로 만든다. 연구 덱(묶음의 덱)마다 넣은 장수, 자동 모드 미지원 여부를 표시한다.
- 개발 DB(`.temp/play-dev/play.sqlite`)를 읽기만 한다. 다른 DB에 붙으면 멈춘다.
- 다른 캐릭터 카드를 허용하는 레귤레이션 규칙은 반영하지 않는다(최종 판단은 `deck_ab.py --check`).

### 덱 변형 비교: `scripts/ai_research/deck_ab.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\deck_ab.py --deck 33 --variant docs\characters\decks\델피_33_훅.txt --check
.venv\Scripts\python.exe scripts\ai_research\deck_ab.py --deck 33 --variant docs\characters\decks\델피_33_훅.txt --profile docs\characters\profiles\delphi_33.toml
```

변형 파일은 한 줄에 하나, `#` 뒤는 주석이다. 넣을 때 손패·사이드를 안 적으면 리스트로 들어간다.

```
- UNC-AT-022 1            # 플래시 잽(사이드)을 뺀다
+ AWL-AT-055 1 사이드      # 스매시 훅을 사이드에 넣는다
```

- `--check`는 덱 검증만 한다: 레귤레이션, 자동 모드 지원 카드, 기술 20장·시작 패 5장·시작 리스트 9장 같은 장수·배치 규칙.
  덱에 레귤레이션이 없어도 장수·배치 규칙은 검사한다.
- 원래 덱과 바꾼 덱을 같은 상대·같은 시드로 지금 코드에서 새로 만들어 두고 판별로 짝지어 z를 낸다. 바꾼 덱은 DB에 쓰지 않는다.
- 카드가 바뀌면 섞은 순서가 달라져 짝의 잡음이 프로필 비교보다 크다. 판을 넉넉히(조합당 40판 이상) 둔다.
- `--variant-profile`로 바꾼 덱에만 다른 프로필을 줄 수 있다(넣은 카드를 쓰는 규칙).

### 사람 대전 결정: `scripts/ai_research/human_decisions.py`

```powershell
.venv\Scripts\python.exe scripts\ai_research\human_decisions.py               # 전체 리포트
.venv\Scripts\python.exe scripts\ai_research\human_decisions.py --character 델피
```

- 사람이 둔 대전(운영 서버의 리플레이를 `scripts/replay_archive.py`가 매일 05시에 `.data/replays`로 받아 둔 사본,
  개인정보 없음)에서 사람의 결정을 뽑아 AI 결정 기록과 비교한다. 결과는 `.temp/ai-research/human/report*.md`.
- 리포트: ① AI 덱별 사람 상대 전적 ② 플레이어 Elo ③ 캐릭터별 레디·겟 카드 비율(사람 대 AI)
  ④ 능력 ID별 효과 선택 비교(사람 전체·Elo 상위·이긴 판 대 AI, 가장 많이 고른 것이 다르면 ★).
- ★ 줄이 프로필 `[[effect]]` 규칙 후보다. 국면이 달라 차이가 곧 정답은 아니므로 `profile_ab.py`로 재고 넣는다.
- AI 쪽은 `decision_log.py` 기록을 쓴다(운영 AI 덱은 운영 프로필 기록). 캐릭터 기록이 없으면 먼저 만든다.

### 묶음

기본 묶음은 `.temp/value-net/bundle_v3.json`(커밋하지 않음, 약 60MB)이다. 개발 DB(`.temp/play-dev/play.sqlite`)의
덱 22개로 만든 모든 조합(선후 포함 482개)과 릴리스 2026.12.01-CB04 룰셋이 들어 있다.
룰셋이나 덱이 바뀌면 `export_ai_bundle`로 다시 만든다(개발 DB만 쓴다).

## 덱 id

묶음의 덱 id는 개발 DB id다. 운영 덱 번호(`lumen.hinoto.kr/deck/<번호>`)와 대응은 다음과 같다.
운영 AI 덱은 2026-12-11에 캐릭터마다 하나(성능이 좋은 쪽)만 로비에 남겼다. 이름은 캐릭터 이름(영문)만, 설명에는 프로필 갱신 날짜만 적는다(키메라·CMYK는 등록 안 함).

| 캐릭터 | 개발 id ← 운영 덱 | 운영 AI 덱 |
|---|---|---|
| 루트 | 36 ← 1642, 28 ← 1687 | 2 「ROUTE」(1687, 기존 프로필). 3 「ROUTE - CB」(1688) 숨김 |
| 레브 | 43 ← 1808 | 16 「REVE」(`rev_43.toml`) |
| 핀프 | 34 ← 1597 | 15 「PINP」(`finf_34.toml`) |
| 이제벨 | 45 ← 1682 | 8 「EZEBEL」(`jezebel_45.toml`) |
| 린 | 37 ← 1643 | 19 「RIN」(`rin_37.toml`) |
| 델피 | 33 ← 1832, 25 ← 1521 | 5 「DELPHI」(1832, `delphi_33.toml`). 4 「DELPHI - 델드밀」(1521) 숨김 |
| 키스 | 26 ← 1527, 27 ← 1562 | 9 「KISS」(1562, `kiss_27.toml`) |
| 비올라 | 38 ← 1681, 35 ← 1641 | 7 「VIOLA」(1681, `viola_38.toml`). 6 「VIOLA - 프렐주테」(1641) 숨김 |
| 무영 | 32 ← 1829 | 11 「MUYOUNG」(`muyoung_32.toml`) |
| 요한 | 41 ← 1745 | 17 「YOHANN」(`johan_41.toml`) |
| 타오 | 30 ← 1749, 19 ← 1578 | 20 「TAO」(1578, 기본 프로필) |
| 울프 | 39 ← 1699 | 10 「WOLF」(`wolf_39.toml`) |
| 리타 | 42 ← 1786, 29 ← 1742 | 12 「LITA」(1742, `rita_29.toml`) |
| 이오몽 | 44 ← 1824 | 18 「EOMONG」(`iomong_44.toml`) |
| 미녕이 | 31 ← 1784 | 13 「MINYEONGI」(`minyoung_31.toml`) |
| 부쿠키 | 40 ← 1737 | 14 「BUKUKI」(`bukuki_40.toml`) |
| 니아 | 없음(유저 리플레이 덱 #5) ← 1934 「니아 AI #5」(2026-12-11 새로 만듦) | 21 「NYA」(`nia_new.toml`) |

## 진행 현황

| 캐릭터 | 단계 | 문서 | 운영 프로필 | 비고 |
|---|---|---|---|---|
| 델피 | 1 플레이 | [델피.md](델피.md) | 덱 25·33 | 개러지 보존·록 암바 캐치(z +1.92, +1.45). 숏클러치 반복은 공통 코드로 수정(`e3fee14`) |
| 비올라 | 1 플레이 | [비올라.md](비올라.md) | 덱 35·38 | 콤보 시동기 선호(z +1.15, +2.95) |
| 이제벨 | 1 플레이 | [이제벨.md](이제벨.md) | 덱 45 | 여제의 영역 선호 −1(z +1.62). 새 판으로 재확인 필요 |
| 울프 | 1 플레이 + 덱 플랜 초안 | [울프.md](울프.md) | 없음(프로필 `wolf_39.toml` 준비) | 사냥 개시 하울링 전부 제거 채택(z +0.95/+1.86). 하울링 보존·레디 prefer·수치표 덮어쓰기는 손해 또는 중립 |
| 무영 | 1 플레이 | [무영.md](무영.md) | 없음(후보 `muyoung_32.toml`) | 귀섬 배치 「N장까지」 최대(z +4.07, 0.501 → 0.594; 새 판 z +3.69) |
| 리타 | 1 플레이 · 2 덱 플랜 초안 | [리타.md](리타.md) | 없음(후보 `rita_42.toml`·`rita_29.toml`) | 「나의 영혼은 성녀를 위해」 반복으로 패가 바닥나 무응답 실격 → 효과 선택·선호 묶음 EA(z +4.41·+3.79, 새 판 +6.78·+4.76). 실측 보정치를 레디에 넣으면 손해(z −0.85·−2.40) |
| 미녕이 | 1 플레이 · 2 덱 플랜 초안 | [미녕이.md](미녕이.md) | 없음(후보 `minyoung_31.toml`) | 캐치를 너 내가 찍었어·달빛화살로 해서 하이텐션 유지 + 겟 실측 보정 + 달빛화살 획득 순서 + 브레이크 보충(z +5.33, 0.425 → 0.540; 새 판 z +5.67). 하이텐션 레디 prefer는 효과 없음 |
| 부쿠키 | 1 플레이 · 2 덱 플랜 초안 | [부쿠키.md](부쿠키.md) | 없음(후보 `bukuki_40.toml`) | 루멘 존으로 보낼 부쿠키 기술 순서(콤보 연장을 보내고 블리자드·윈터 팽스는 패에) + 브레이크 보충. 0.452 → 0.633(z +7.82), 새 판 0.482 → 0.640(z +7.18). 루멘 콤보 루트·실측 보정·냉기 방출 선호는 손해 또는 중립 |
| 키스 | 1 플레이 · 2 덱 플랜 초안 | [키스.md](키스.md) | 없음(후보 `kiss_26.toml`·`kiss_27.toml`) | 버리기 효과의 버릴 순서·예고장 로돌라 우선·브레이크 보충(26은 실측 보정, 27은 겟 선호 추가). 새 판 z +3.73·+2.11. 27덱은 드리프트 컨버전 엔진 오류로 판이 끊김 |
| 핀프 | 1 플레이 · 2 덱 플랜 초안 | [핀프.md](핀프.md) | 없음(후보 `finf_34.toml`) | 기본 AI가 게임 시작 파츠를 0장 배치해 제로 슈트(−500)로 싸움 → 파츠 4장·라이드 온! 최대 배치, 어셈블리 애드 거절, 브레이크 보충, 버리기 파츠 효과 거절, 라스트 워드는 마무리만. 0.369 → 0.541(z +7.43), 새 판 0.385 → 0.527(z +6.11). 제로 슈트 라이드 온! 선호는 z −4.08 |
| 타오 | 1 플레이 · 2 덱 플랜 초안 | [타오.md](타오.md) | 없음(통과한 후보 없음) | 무진 적용·브레이크 보충·양극 유지·실측 보정 모두 중립~손해. 무진 적용은 카운터 선택과 무관하게 19덱 새 판 z −4.01 → 엔진·AI 부작용 의심(타오.md 9절). 19덱은 드리프트 컨버전 엔진 오류로 판이 끊김 |
| 레브 | 1 플레이 · 2 덱 플랜 초안 | [레브.md](레브.md) | 없음(후보 `rev_43.toml`) | 밤의 장막은 FP 불리할 때만 + 상쇄 카드(벤전스·레노어 노크) 레디 선호. 0.524 → 0.577(z +2.62), 새 판 0.531 → 0.584(z +2.59). 밤의 장막 거절(사람 방식)·네버모어 선호는 손해. 덱 변형 +검은 깃털 2(−점프·래피드 닷지) z +3.75, D·새 판 +1.89 |
| 요한 | 1 플레이 · 2 덱 플랜 초안 · 3 덱 변형 시작 | [요한.md](요한.md) | 없음(`johan_41.toml`은 규칙 없음) | 추측은 공통 기본(`_hand_guess_selections`)이 맡는다(0.459 → 0.577, z +4.43). 그 위에서 예전 덱 추측 규칙은 손해(z −3.18)라 뺐고, 카산드라 디제스터 원 전용(z −0.18)·아이기스 레디 선호(−1.00)는 중립. 덱 변형 하피(−스위프트 플립) 판 0~39 z +2.31, 새 판 −0.21(합계 +1.50)로 보류 |
| CMYK | 1 플레이 · 3 덱 구축(유저 덱 기준, 첫 측정) | [CMYK.md](CMYK.md) | 없음(후보 `cmyk_new.toml`, 덱 `decks/CMYK_new_기준.txt` = 유저 덱 #1) | 개발 DB에 덱이 없어 유저 리플레이 덱 5개를 `deck_new.py`로 비교, 기준 #1. **엔진 의심**: 패의 뉴 싱글 토큰(1속도, 위치 없음)을 레디할 수 있어 기본 AI가 매 턴 100 확정 데미지 루프(0.875, Q-AUTO-033). 토큰 레디를 막은 J2(잼 데이엔 토큰만 배치)에서 0.15~0.26. 잼 데이 공통 기본 「최대 배치」는 손해(J2가 새 판 z +3.41, 0.182 → 0.290). 덱 변형(가드·프렌지·커팅)은 #1을 못 이김 |
| 이오몽 | 1 플레이 · 2 덱 플랜 초안 | [이오몽.md](이오몽.md) | 없음(후보 `iomong_44.toml`) | 콤보 시동기 설풍비무 레디 선호 +6(수치표에 이오몽 카드가 없어 콤보 가치를 모름). 0.478 → 0.626(z +6.79), 새 판 0.533 → 0.576(z +2.07). 효과 선택 순서·브레이크 보충·갈 ① 거절·수치표 덮어쓰기는 중립 또는 손해 |
| 키메라 | 1 플레이 · 2 덱 플랜 초안 · 3 덱 구축(유저 덱 기준) | [키메라.md](키메라.md) | 없음(덱 후보 `decks/키메라_new_로켓.txt`, 프로필 없음 권장) | 개발 DB에 덱이 없어 유저 리플레이 덱 5개를 `deck_new.py`로 비교, 기준 #1(0.40). #1에서 라이! 레피! 로켓! → 쉐도우 컷이 판 0~79 0.378 → 0.410(z +2.15). 프로필 후보(콤보 루트·aggressive·로켓 겟 억제·야나르타쉬 선호 `chimera_new.toml`)는 모두 중립~손해. 야나르타쉬(마크 9종)는 44판 중 2판만 조건 충족. 수치표가 빌린 기술의 효과 무효를 모름(공통 코드 후보) |
| 니아 | 1 플레이(첫 연구) | [니아.md](니아.md) | 없음(후보 `nia_new.toml`, 덱 `decks/니아_replay_5.txt` = 유저 덱 #5) | 개발 DB에 덱이 없어 유저 리플레이 덱 5개를 `deck_new.py`로 비교. 기본 AI 0.23~0.27: 「루멘 존으로 보낼」 선택(오버 리밋 ①·유지 비용)에서 첫 선택지 = 패의 핵심 카드를 보냈다. 보낼·브레이크할 카드 순서 `pick` 하나로 #1 0.264 → 0.501(z +10.86), 새 판 0.269 → 0.498(z +10.60). 이 프로필로 #5가 #1보다 나음(1760판 0.553, z +3.69). 레디 선호·니야아앙·효과 선택은 중립. 「루멘 존으로 보낼」 공통 기본값 필요(니아.md 9절) |

공통 코드 후보(여러 캐릭터 문서에 걸친 것):

**2026-12-09에 공통으로 고친 것.** 덱 프로필의 `[[effect]]` 규칙이 여전히 먼저다. 예전 동작과 견줄 때는
프로필에 `[effects] common_defaults = false`를 둔다(`scripts/ai_research/common_ab.py`).

- 브레이크 보충: 기본 AI가 늘 거절했다(린·무영·비올라·울프·키스·타오·미녕이·부쿠키·핀프·이오몽). 이제 사이드 기술 중
  지금 상대에게 가장 잘 맞서는 카드(`HandValue.matchup`)를 받는다(`ai._common_default_selections`).
- 「버릴 패」 선택: 첫 선택지를 버렸다(키스·부쿠키·리타). 이제 패 가치를 가장 덜 잃는 카드를 버린다.
- 「획득」·「패로 가져올」 선택: 첫 선택지, 최소 0이면 0장이었다(비올라 프렐류드·발라레, 키스 트리키 스텝, 레브 오컴 나이프).
  이제 상대에게 가장 잘 맞서는 카드부터 최대 장수까지 가져온다.
- 「효과 순서」에서 `use = false`인 선택적 효과를 먼저 골라 발동하던 문제(델피): 그 효과는 뒤로 미루고, 모두 거절이면 아무것도 고르지 않는다
  (`ai_decisions._effect_order_respecting_use`).
- 무영 귀섬·핀프 파츠 「N장까지 배치」 최대, 핀프 어셈블리 애드 거절: `ai_effect_defaults.toml`의 `[[common_effect]]`.
- 엔진: 상태로 얻은 「콤보」 판정이 사용 후 결정 중 풀리면 콤보가 열리지 않던 문제(델피). 판정 때의 콤보 쪽을 `battle['combo_judged']`에 남긴다.
- 엔진: 자기 카드 효과로 자기 스탠딩·다운 가드를 브레이크하던 문제(Q-AUTO-032, 이오몽).
- 엔진: 드리프트 컨버전이 자기를 브레이크할 때 홍련의 루비에트 「브레이크될 때마다」 선택이 생기면
  「콤보를 잇는 효과를 처리하는 중 선택이 필요합니다」로 판이 끝났다. 이제 선택을 기다렸다가 3콤보를 잇는다
  (`engine._resume_combo_link`). 키스 상대 72판 재확인에서 엔진 오류 약 17판 → 0판.
- 첫 측정(`common_ab.py`, p1만 예전 동작 대 새 동작, 덱 22개 전체): 판 0~7 3856판 z +2.47. 루트 28·36, 울프 39가 나빠졌다.
- 루트·울프 원인(`common_ab.py --part`로 처리 하나씩 끄고 측정):
  - 효과 순서: 차지와 오버 라이트닝 차지 ①이 같이 유발되면 예전에는 둘 다 안 썼는데, 새 코드가 ①을 써서 얼티밋을 루멘 존으로
    옮겼다. 차지 규칙이 감속을 전제로 해서 그 이점을 못 쓴다. 기본 규칙 `cb01-at-009-n1 use = false`로 되돌렸다(루트 전문가 과제).
  - 브레이크 보충: 드리프트 컨버전처럼 사이드 덱에 있어야 쓰는 카드(`active_zones`에 side)를 리스트로 옮겼다. 이제 받지 않는다.
  - 엔진: 위압으로 Howling을 다 쓴 뒤 사냥 개시가 「수치 선택 범위가 올바르지 않습니다」로 판을 끝냈다(예전 동작에서도 528판 중 7판).
    고를 수가 없으면 효과 없이 넘어간다.
- 2026-12-10 추가: 상대 패 추측(`hand_guess_card`·`hand_guess_parity`) 공통 기본(`ai._hand_guess_selections`, `common_off`의 `guess`).
  사용자 결정: AI는 상대 패 구성(공격·수비, 홀짝 비율)을 안다고 보고 확률이 높은 쪽을 찍는다. 공개된 카드는 그대로 맞히고,
  뒷면 카드는 `memory.rival_hand`의 구성 비율로 고른다(어느 뒷면 카드가 어느 카드인지는 쓰지 않는다).
  엔진이 추측 선택에 `guess_categories`(선언할 수 있는 종류)와 `guess_card_instance_id`(고른 카드)를 붙인다.
- 2026-12-10 추가: Q-AUTO-033 답변대로 패의 뉴 싱글 토큰은 레디·캐치·콤보로 낼 수 없다(`engine._card_use_allowed`).
- 2026-12-10 추가: 패 0장 + 겟 건너뜀이 되는 콤보를 피한다(`ai._avoid_empty_hand`, 엔진 `_annotate_combo_hand_cost`).
  키스 슈타이너 리스트 사용(패 2장 버림 + 겟 스킵)으로 패가 0장이 되면 무응답이 겟을 계속 건너뛰게 해 실격했다(키스 26 8판).
  상대를 끝낼 수 있으면 그대로 쓴다. 키스 26 같은 판 0.637 → 0.661, 27 0.682 → 0.688.
- 2026-12-10 추가: 「루멘 존으로 보낼/브레이크할 카드」 공통 기본(`ai._send_away_selections`, `common_off`의 `send`).
  선택지가 모두 루멘 존·브레이크 존으로 가는 자기 카드일 때, 엔진 기본과 같은 장수를 「인쇄 가치 × 잃는 구역 쓰임새(패 3 > 리스트 2 > 루멘 1 > 사이드 0.5)」가
  작은 카드부터 고른다. 니아 유저 덱 #1(880판) 0.257 → 0.411(z +7.31), 그 위에 `nia_new.toml` 0.411 → 0.491(z +4.00).
  덱 22개 전체(새 판 16~19, 1928판) 0.506 → 0.508(z +0.38)로 다른 덱에는 영향이 거의 없다.
- 효과 순서에서 규칙 없는 선택적 효과까지 `default_use`로 쓰게 하자 핀프 34가 −35로 크게 나빠졌다. 그래서 효과 순서는
  규칙으로 쓰기로 한 효과(use = true)만 먼저 쓰고, 규칙 없는 효과는 엔진 기본(모두 선택적이면 아무것도 안 씀)을 따른다.
- 최종 측정(새 판 8~15, 3856판): 판 8~11 0.446 → 0.473(z +2.49), 판 12~15 0.480 → 0.499(z +1.79), 합쳐 z +3.04,
  엔진 오류 0판. 좋아진 덱: 키스 26(+18), 27(+12), 부쿠키 40(+11), 핀프 34(+11), 이오몽 41(+9), 38(+9).
  덱별로 −3보다 크게 나빠진 덱은 없다. 처음 손해 덱을 고른 판(0~7)으로 다시 재면 선택 효과가 섞이므로 새 판으로 확인한다.

남은 후보:

- 자기 체력 지불을 레디 수치표가 세지 않는다(이제벨 9.1). 수치표를 다시 만들어야 한다.
- 수치표(`ai_outcome_table.json`)에 CB01·CB02·CB04 일부 캐릭터 카드가 없다(이오몽). 연구 덱 22개로 다시 만드는 것이 근본 해결.
- 위압 중 상대가 수비만 낸다는 제약을 레디 예측이 모른다(울프).
- 상대 체력이 가드 자해 200 이하면 상대의 가드가 곧 패배라는 마무리 판단이 없다(울프).
- 판정 없는 수비(냉기 방출·네버모어·대쉬)의 가치를 레디 예측이 모른다(부쿠키·레브).
- 같은 능력의 여러 선택을 프로필에서 구분할 조건이 없다(비올라 프렐류드, 키스 트리키 스텝, 핀프 어셈블리 애드).
- `effect_amount` 기본값이 최소다(울프 사냥 개시).
- 타오 무진 적용이 늘 손해다(엔진·AI 의심, 타오.md 9절).
- 신경망 AI의 콤보 탐색(`LumenConAI/play_ai/tactical_search.py`의 `search_combo_tree`)이 최적 경로를 놓친다(2026-12-18 확인). 비올라 레브전 장면을 재현하니 엔진은 1800 데미지 경로(퀵 악센트 → 플리에 → 푸에테 → 더스트 스윕 → 에어 슬래시 킥 → 아리나)를 내놓고, 가치망도 그 끝 상태를 0.54로 1000 데미지 경로(0.50)보다 높게 본다. 그런데 빔(폭 8, 루트 13개)이 중간 단계에서 그 경로를 잘라 1400 이하 경로만 비교한다(폭 64로 늘려도 1400). 엔진·가치망이 아니라 탐색 가지치기 결함이다. 규칙(가설)으로는 첫 선택만 기울일 수 있어 근본 해결이 안 된다.

## 공통: 사용자 지적 (2026-12-17)

- 세이프티 디스턴스(CB03-AT-034, 여러 캐릭터의 루멘 카드)는 상대가 뒤에 다른 기술을 이을 가능성이 없는 기술에는 발동하지 않는다. 상대의 콤보 타임이나 강한 캐치 타임(8F 이상) 진행이 우려되는 상대 배틀 카드에 발동한다. 상대에게 7속도 캐치 시동이 있다면 상대 +7에도 발동한다. (36판 기록에서 신경망은 65번 모두 발동했다)
- 손패의 공격이 모두 카드 1장(예: 다운 가드)에 막힐 수 있으면 안 된다. 중단과 하단을 섞어 들고 있는다.

## 공통: 사용자 지적 (2026-12-18)

- 세이프티 디스턴스를 여전히 맞지 않는 상황에서 쓴다. 발동(브레이크)하는 상황은 다음 셋 중 하나다. 위 12-17 항목의 조건을 이것으로 바꾼다.
  1. 상대가 콤보 카드를 냈다.
  2. 상대가 +8 이상의 콤보 캐치를 할 수 있다.
  3. 효과로 상대가 콤보를 시작할 수 있다.
