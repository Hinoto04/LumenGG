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
