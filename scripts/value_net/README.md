# 가치망(국면 → 이길 확률) 학습

AI 대 AI 자가 대전의 국면을 모아 "이 국면에서 내가 이길 확률"을 맞히는 작은 신경망을 학습한다.
학습된 망은 나중에 AI의 레디 평가·탐색에서 사람이 맞춘 가중치 대신 쓴다.

## 1. 학습 환경 만들기 (이 PC, 한 번만)

서버용 `.venv`와 섞지 않도록 `.venv-train`을 따로 만든다. PowerShell에서 저장소 폴더(`F:\Github\LumenGG`)로 이동한 뒤:

```powershell
C:\Python\python.exe -m venv .venv-train
.venv-train\Scripts\python.exe -m pip install --upgrade pip
.venv-train\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu128
.venv-train\Scripts\python.exe -m pip install -r scripts\value_net\requirements.txt
```

확인 (`True`가 나오면 그래픽카드를 쓴다):

```powershell
.venv-train\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

## 2. 국면 모으기

이 PC의 개발 DB로 묶음을 만들고(`export_ai_bundle`), 묶음으로 대전하며 국면을 파일에 이어 붙인다.
기계마다 `--first-game`을 겹치지 않게 주면 iMac·노트북에서도 같이 모을 수 있다.

```powershell
cd LumenGG
..\.venv\Scripts\python.exe manage.py audit_simulator_ai --bundle ..\.temp\value-net\bundle_all.json --games 20 --workers 10 --positions ..\.temp\value-net\positions_pc.jsonl.gz --settings=LumenGG.test_settings
```

## 3. 학습

```powershell
.venv-train\Scripts\python.exe scripts\value_net\train.py .temp\value-net\positions_pc.jsonl.gz --out .temp\value-net\model
```

회차마다 학습·검증 손실과 검증 정확도(승패를 맞힌 비율)가 나온다. 처음에 나오는 "비교 기준(체력 차이만)"보다
검증 정확도가 높아야 망이 체력 말고도 무언가(카드 구성, FP, 패)를 배운 것이다.

학습 손실만 내려가고 검증 손실이 올라가면 과적합(학습한 판을 외움)이다. 그래서 기본값은 작은 망
(`--hidden 64`, `--dropout 0.5`, `--weight-decay 1e-3`)이고, 검증 손실이 5회차 동안 나아지지 않으면 멈춘다
(`--patience`). 가장 낮은 검증 손실의 가중치만 저장된다. 데이터(판 수)가 늘면 `--hidden`을 키워 본다.

첫 결과(이 PC 1,080판, 국면 38,731개): 체력 차이만 0.713 → 가치망 0.769, 검증 손실 0.481(7회차).

두 번째 결과(새 덱 22개, 선후 바꿈, 이 PC + iMac 국면 183,147개): 체력 차이만 0.707 → 가치망 0.737.
데이터를 늘려도 정확도는 조금씩만 오른다.

## 4. 운영 AI에 쓰기

학습이 끝나면 `--out` 폴더에 `value_net.json`이 생긴다. 서버(PyTorch 없음)는 이 파일을 순수 파이썬으로 계산하고,
파일 안의 확인용 국면(`checks`)으로 학습 쪽과 결과가 같은지 확인한다(`ValueNet.verify()`가 0이어야 한다).
모델 파일만 다시 만들 때는 `--export-only`를 준다.

운영 AI는 **겟 판단**에만 쓴다. 겟 후보마다 "그 카드를 손패로 가져온 뒤 국면의 승률 − 지금 승률"에
배율 60을 곱해 점수에 더한다. AI 대 AI 2,892판 비교에서 선공 승률이 0.496 → 0.524로 올랐다(z=2.4).
배율 120은 효과가 없었고, 레디 판단(결과표 칸)에 더하는 방식도 효과가 없었다.

- 모델: `LumenGG/battlelog/game/ai_value_net.json`(소수 다섯째 자리로 줄여 커밋).
- 설정: `LUMEN_AI_VALUE_NET`(경로, 빈 값이면 끔), `LUMEN_AI_VALUE_GET_SCALE`(기본 60, 0이면 끔).
- 내 캐릭터나 상대 캐릭터가 학습에 없으면(니아, 새 캐릭터) 쓰지 않는다. 학습에 없던 새 카드는 계산에서 빠진다.

### 다시 학습해서 바꾸기

새 캐릭터·카드가 많이 나왔거나 덱 환경이 바뀌면 국면을 다시 모아 학습한다.

1. 2·3번대로 모으고 학습한다. 비교 기준보다 검증 정확도가 높은지 본다.
2. 소수 다섯째 자리로 줄여 `ai_value_net.json`을 바꾼다.

   ```powershell
   .venv\Scripts\python.exe -c "import json; p=json.load(open('.temp/value-net/model/value_net.json',encoding='utf-8')); p['layers']=[{'weight':[[round(w,5) for w in r] for r in l['weight']],'bias':[round(b,5) for b in l['bias']]} for l in p['layers']]; open('LumenGG/battlelog/game/ai_value_net.json','w',encoding='utf-8').write(json.dumps(p,ensure_ascii=False,separators=(',',':')))"
   ```

3. 같은 묶음·같은 판 번호로 기존 모델과 새 모델을 대전시켜 승률이 떨어지지 않았는지 본다. 묶음의
   `ready_eval`에 `{"p1": {"value_net": {"path": "<모델 경로>", "get_scale": 60}}}`를 넣으면 선공 좌석에만 쓴다.
4. `.\test.ps1 -TestLabel battlelog.test_ai_value`로 모델 확인 테스트를 통과시킨 뒤 커밋한다.
