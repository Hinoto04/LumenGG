"""플레이어 브라우저가 AI를 계산할 때 받는 파일: 엔진·AI 소스 묶음, 신경망 모델, 규칙.

서버에 배포된 파일을 그대로 묶고 내용 해시를 주소에 넣는다. 그래서 따로 빌드할 것이 없고, 배포하면 새 주소가 되어
브라우저가 새 파일을 받는다. 설명은 ``docs/CLIENT_AI.md``.
"""

import hashlib
import io
import json
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path

GAME_DIR = Path(__file__).with_name('game')
PACKAGE = 'battlelog/game'
# AI 한 수 계산에 필요한 파일만 넣는다. 빠진 것이 있으면 battlelog.test_ai_client가 알려 준다.
GAME_FILES = (
    '__init__.py', 'ai.py', 'ai_combo.py', 'ai_combo_estimate.py', 'ai_combo_routes.json', 'ai_decisions.py',
    'ai_difficulty.py', 'ai_effect_defaults.toml', 'ai_engine_eval.py', 'ai_hand.py', 'ai_job.py', 'ai_judge.py',
    'ai_matrix.py', 'ai_outcome_table.json', 'ai_outcomes.py', 'ai_player.py', 'ai_positions.py', 'ai_preview.py',
    'ai_profile.py', 'ai_profile_template.toml', 'ai_thought.py', 'ai_value.py', 'ai_value_net.json', 'card_identity.py', 'effects.py', 'engine.py',
    'fastcopy.py', 'handlers.py', 'neural_ai.py', 'spec.py',
)


def _zip(entries):
    """``[(묶음 안 경로, 내용)]`` → (해시, zip). 시각을 고정해 내용이 같으면 해시도 같다."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in entries:
            # npz는 이미 압축된 파일이다.
            method = zipfile.ZIP_STORED if name.endswith('.npz') else zipfile.ZIP_DEFLATED
            archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, method)
    data = buffer.getvalue()
    return hashlib.sha256(data).hexdigest()[:16], data


@lru_cache(maxsize=1)
def engine_file():
    """엔진·AI 소스 묶음. 브라우저는 이 폴더를 파이썬 경로에 넣고 ``battlelog.game.ai_job``을 부른다."""
    neural = sorted((GAME_DIR / 'neural').rglob('*.py'))
    return _zip([
        ('battlelog/__init__.py', b''),
        *((f'{PACKAGE}/{name}', (GAME_DIR / name).read_bytes()) for name in GAME_FILES),
        *((f'{PACKAGE}/{path.relative_to(GAME_DIR).as_posix()}', path.read_bytes()) for path in neural),
    ])


@lru_cache(maxsize=4)
def model_file(name):
    """신경망 모델 하나. 신경망을 쓰는 대전에서만 받는다."""
    from .game.neural_ai import available_models

    if name not in available_models():
        raise KeyError(name)
    folder = GAME_DIR / 'neural' / 'models' / name
    return _zip([(f'{PACKAGE}/neural/models/{name}/{path.name}', path.read_bytes()) for path in sorted(folder.iterdir()) if path.is_file()])


@lru_cache(maxsize=2)
def ruleset_file(release_id):
    """대전에 고정된 규칙 릴리스. 발행한 릴리스는 바뀌지 않는다."""
    from .automatic_services import _cached_ruleset

    data = zlib.compress(json.dumps(_cached_ruleset(release_id), ensure_ascii=False, separators=(',', ':')).encode())
    return hashlib.sha256(data).hexdigest()[:16], data
