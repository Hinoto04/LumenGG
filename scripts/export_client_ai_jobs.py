"""브라우저 AI 계산을 재기 위한 자료를 만든다(play/pyodide-lab.html). docs/CLIENT_AI.md

격리 개발 데이터(.temp/play-dev/play.sqlite, scripts/serve_play_dev.py가 만든다)의 임시 사본으로 "보통" 대 "어려움" AI
대전을 한 판 두고, "어려움"이 내린 판단을 모두 작업(job)으로 저장한다. 설정된 DB나 개발 서버 파일에는 쓰지 않는다.

    .venv/Scripts/python.exe scripts/export_client_ai_jobs.py [--p1 1] [--p2 5]

.temp/client-ai/에 jobs.json(작업과 서버의 답), engine.zip, model.zip, ruleset.bin, setup.json을 쓴다.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--p1', type=int, default=1, help='"보통" AI의 덱 id (개발 데이터)')
parser.add_argument('--p2', type=int, default=5, help='"어려움" AI의 덱 id (개발 데이터)')
parser.add_argument('--source', default=str(root / '.temp/play-dev/play.sqlite'))
parser.add_argument('--out', default=str(root / '.temp/client-ai'))
args = parser.parse_args()

source = Path(args.source)
if not source.exists():
    sys.exit(f'{source}가 없습니다. 먼저 scripts/serve-play-dev.ps1로 격리 개발 데이터를 만드세요.')
workdir = Path(tempfile.mkdtemp(prefix='lumen-client-ai-'))
database = workdir / 'play.sqlite'
for suffix in ('', '-wal', '-shm'):
    if Path(f'{source}{suffix}').exists():
        shutil.copyfile(f'{source}{suffix}', f'{database}{suffix}')

os.environ['DJANGO_SETTINGS_MODULE'] = 'LumenGG.test_settings'
os.environ['LUMENGG_TEST_SQLITE_PATH'] = str(database)
sys.path.insert(0, str(root / 'LumenGG'))
import django  # noqa: E402

django.setup()
from django.db import connection  # noqa: E402

if connection.vendor != 'sqlite' or Path(connection.settings_dict['NAME']).resolve() != database.resolve():
    sys.exit(f'임시 SQLite 사본이 아닌 DB에 연결되어 중단합니다: {connection.settings_dict["NAME"]}')

from battlelog import ai_client_files  # noqa: E402
from battlelog.ai_bundle import start_state  # noqa: E402
from battlelog.automatic_services import _cached_ruleset, active_ai_policy  # noqa: E402
from battlelog.game import ai_job  # noqa: E402
from battlelog.game.catalog import active_ruleset_release  # noqa: E402
from battlelog.game.engine import AutomaticGameEngine  # noqa: E402
from deck.models import Deck  # noqa: E402

release = active_ruleset_release()
decks = {deck.id: deck for deck in Deck.objects.select_related('character').filter(id__in=[args.p1, args.p2])}
ruleset, weights = _cached_ruleset(release.id), active_ai_policy().weights
engine = AutomaticGameEngine(start_state(decks[args.p1], decks[args.p2], release), ruleset, version=1, events=[], seed='client-ai')
LEVELS = {'p1': {'level': 'normal', 'strength': 1.0}, 'p2': {'level': 'hard', 'strength': 1.0}}
jobs = []
for step in range(1500):
    if engine.engine_state.get('status') != 'running':
        break
    decisions = []
    for role, difficulty in LEVELS.items():
        job = {
            'state': json.loads(json.dumps(engine.state)), 'version': engine.version, 'now': engine.now.isoformat(), 'engine_seed': 'client-ai',
            'role': role, 'weights': weights, 'profile': None, 'seed': f'client-ai:{step}', 'engine_eval': True, 'difficulty': difficulty,
        }
        started = time.perf_counter()
        decision = ai_job.decide_job(json.loads(json.dumps(job)), ruleset)
        if decision is None:
            continue
        decisions.append((decision.score, role == engine.state.get('priority_player'), role, decision))
        if role == 'p2':
            jobs.append({
                'data': ai_job.pack(job), 'type': decision.action['type'], 'cpy_ms': (time.perf_counter() - started) * 1000,
                'answer': [decision.action['action_id'], decision.selections],
            })
    if not decisions:
        break
    _score, _priority, role, decision = max(decisions, key=lambda item: item[:2])
    engine.submit_action(role, decision.action['action_id'], decision.selections, command_id=f'client-ai-{step}')

out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
(out / 'jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
(out / 'engine.zip').write_bytes(ai_client_files.engine_file()[1])
options = ai_job.neural_options(LEVELS['p2'])
(out / 'model.zip').write_bytes(ai_client_files.model_file(options['model'])[1])
(out / 'setup.json').write_text(json.dumps(options), encoding='utf-8')
(out / 'ruleset.bin').write_bytes(ai_client_files.ruleset_file(release.id)[1])
print(f'{out}: 판단 {len(jobs)}개 · {engine.state.get("turn")}턴 · {release.version} · {decks[args.p1].name} 대 {decks[args.p2].name}')
connection.close()
shutil.rmtree(workdir, ignore_errors=True)
