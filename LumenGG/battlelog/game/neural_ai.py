"""신경망 AI(LumenConAI 자가대전 학습 모델)로 한 수를 고른다.

AI 덱 설정(TOML)에 ``[neural]``이 있고 켜져 있으면 그 덱은 TOML 규칙 대신 신경망이 둔다.

    [neural]
    enabled = true      # 끄면 TOML 규칙 AI로 돌아간다
    model = "gen21"     # neural/models/ 아래 폴더 이름. 생략하면 DEFAULT_MODEL
    search = true       # 엔진으로 몇 수 앞을 보는 탐색(레디 롤아웃·콤보·캐치·겟·효과). 끄면 정책만 쓴다(빠름)

- 추론 코드는 ``neural/``(LumenConAI ``scripts/vendor_lumengg.py``가 만든 복사본)에 있고 NumPy만 쓴다.
- 신경망이 고르지 못하거나 오류가 나면 ``None``을 돌려주고, 부르는 쪽이 TOML 규칙 AI로 고른다.
- 설정 ``LUMEN_AI_NEURAL``(기본 켬)을 끄면 덱 설정과 관계없이 쓰지 않는다.
- 환경 변수 ``LUMEN_AI_NEURAL_STRICT=1``(대전 비교 ``profile_ab.py``가 켠다)이면 실패를 숨기지 않고 오류를 낸다.
  조용히 규칙 AI로 두면 비교 결과가 기준과 같아져 측정이 무의미해지기 때문이다.
"""

import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

MODELS_DIR = Path(__file__).with_name('neural') / 'models'
DEFAULT_MODEL = 'gen21'
# 학습·평가 때와 같은 탐색 설정(LumenConAI eval.arena 의 champion).
SEARCH_OPTIONS = {'ready_mode': 'value_nash', 'max_rollouts': 10, 'combo_focus': 0.5}
POLICY_OPTIONS = {
    'ready_mode': 'policy', 'max_rollouts': 0, 'use_combo_search': False, 'use_catch_search': False,
    'use_lookahead_get': False, 'use_lookahead_effect': False,
    # 레디는 1순위만 내지 않고 확률대로 뽑는다(온도 0.3, 5% 미만 선택지는 뺌). 같은 국면에 늘 같은 패를 내면 사람이 읽는다.
    'ready_sample': True,
}

_agents = {}


def _strict():
    return os.environ.get('LUMEN_AI_NEURAL_STRICT') == '1'

_failed = set()
_lock = threading.Lock()


def available_models():
    if not MODELS_DIR.is_dir():
        return []
    return sorted(p.name for p in MODELS_DIR.iterdir() if (p / 'weights_fp16.npz').is_file())


def neural_setting(profile):
    """덱 설정에서 켜진 ``[neural]``을 돌려준다(없거나 꺼져 있으면 ``None``)."""
    neural = (profile or {}).get('neural') or {}
    if not neural.get('enabled'):
        return None
    try:
        from django.conf import settings

        if not getattr(settings, 'LUMEN_AI_NEURAL', True):
            return None
    except Exception:  # Django 설정 없이(연구 스크립트) 부를 때
        pass
    return neural


def _agent(model, search):
    key = (model, bool(search))
    with _lock:
        if key in _agents:
            return _agents[key]
        if key in _failed:
            return None
        try:
            from .neural.export.light_agent import LightweightLumenAgent

            options = SEARCH_OPTIONS if search else POLICY_OPTIONS
            agent = LightweightLumenAgent(MODELS_DIR / model, name=f'neural:{model}', **options)
        except Exception:
            if _strict():
                raise
            # NumPy가 없거나 모델 파일이 없으면 이 작업 프로세스에서는 다시 시도하지 않는다.
            logger.exception('신경망 AI 모델을 불러오지 못했습니다: %s', model)
            _failed.add(key)
            return None
        _agents[key] = agent
        return agent


def choose_neural_action(engine, observation, role, neural, *, seed):
    """``ai.AIDecision``을 돌려준다. 고르지 못하면 ``None``(부르는 쪽이 TOML AI로 고른다)."""
    from .ai import AIDecision

    model = str(neural.get('model') or DEFAULT_MODEL)
    agent = _agent(model, neural.get('search', True))
    if agent is None:
        return None
    try:
        decision = agent.select_action(engine, observation, role, 0, seed)
    except Exception:
        if _strict():
            raise
        logger.exception('신경망 AI가 수를 고르다 오류가 났습니다(model=%s, role=%s)', model, role)
        return None
    if decision is None:
        return None
    legal_ids = {a.get('action_id') for a in observation.get('legal_actions') or []}
    if decision.action.get('action_id') not in legal_ids:
        if _strict():
            raise RuntimeError(f'신경망 AI가 둘 수 없는 행동을 골랐습니다: {decision.action.get("type")}')
        logger.warning('신경망 AI가 둘 수 없는 행동을 골랐습니다: %s', decision.action.get('type'))
        return None
    details = dict(decision.details or {})
    details['ai'] = f'neural:{model}' + ('' if neural.get('search', True) else ':policy')
    return AIDecision(
        action=decision.action, selections=dict(decision.selections or {}), score=float(decision.score),
        details=details,
    )
