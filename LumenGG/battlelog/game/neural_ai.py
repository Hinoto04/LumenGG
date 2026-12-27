"""신경망 AI(LumenConAI 자가대전 학습 모델)로 한 수를 고른다.

AI 덱 설정(TOML)에 ``[neural]``이 있고 켜져 있으면 그 덱은 TOML 규칙 대신 신경망이 둔다.

    [neural]
    enabled = true      # 끄면 TOML 규칙 AI로 돌아간다
    model = "gen21"     # neural/models/ 아래 폴더 이름. 생략하면 DEFAULT_MODEL
    search = true       # 엔진으로 몇 수 앞을 보는 탐색(레디 롤아웃·콤보·캐치·겟·효과). 끄면 정책만 쓴다(빠름)

난이도 "보통"과 "어려움"(``ai_difficulty.HARD_NEURAL``)은 여기에 ``look``(레디 수읽기 세기)을 더한다. "보통"은 ``spread``로 레디를 더 고르게 섞는다. 자동 난이도의 중간 단계는
``ease``의 확률로 "보통"처럼, 나머지는 "어려움"처럼 둔다. 모델 폴더에 승률 평가 신경망(critic)과 사람 모방 정책(rival)이 있어야 한다. 레디마다 사람 모방 정책을 상대 자리에 앉히고 이번 대전에서 본 그 사람의 버릇을 더해 낼 카드를 예측한
뒤, 내 카드를 하나씩 엔진으로 맞붙여 보고, 그 예측이 맞을 때와 상대가 나를 읽었을 때를 함께 셈해 섞어 낸다(``LOOK_WORST``). 겟도 가져올
카드를 다음 턴에 냈을 때의 기대 승률로 고르고, 패 한도로 버릴 카드와 배틀 중의 효과도 둬 보고 고른다(``LOOK_GET``, ``LOOK_EFFECT``).
자가대국으로 배운 정책은 레디에 쓰지 않는다.

- 추론 코드는 ``neural/``(LumenConAI ``scripts/vendor_lumengg.py``가 만든 복사본)에 있고 NumPy만 쓴다.
- 신경망이 고르지 못하거나 오류가 나면 ``None``을 돌려주고, 부르는 쪽이 TOML 규칙 AI로 고른다.
- 설정 ``LUMEN_AI_NEURAL``(기본 켬)을 끄면 덱 설정과 관계없이 쓰지 않는다.
- 환경 변수 ``LUMEN_AI_NEURAL_STRICT=1``(대전 비교 ``profile_ab.py``가 켠다)이면 실패를 숨기지 않고 오류를 낸다.
  조용히 규칙 AI로 두면 비교 결과가 기준과 같아져 측정이 무의미해지기 때문이다.
"""

import logging
import os
import random
import threading
from dataclasses import replace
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
# 레디 수읽기(``look``): 내 카드를 모두, 상대의 유력한 카드 여섯 장까지 붙여 본다. 결정을 바꿀 만한 칸부터 재고, 시간이 모자라 못 잰 칸은 어림으로 메운다
# (``ready_lookahead.ready_table``, docs/CLIENT_AI.md 「시간이 모자랄 때」). 그리고 한 번에 쓸 시간(초).
LOOK_RIVALS = 6
LOOK_SECONDS = 4.0
# 레디를 고를 때 상대가 내 방식을 읽고 받아치는 경우를 셈하는 비중(0 = 예측만 믿고 가장 나은 카드에 몰기, 1 = 누가 읽어도 손해가 가장 적게 섞기)과
# 상대의 버릇을 처음에 믿는 정도(맞아 온 만큼 스스로 커진다).
# 사람은 AI의 방식에 맞춰 둔다. 예측만 믿던 규칙(2026-12-24)은 배포 뒤 이득의 절반을 잃었다. 0.5로 둔 라이브 20판(레디 176번)을 채점하니
# 0.35가 턴당 47 나았고, 읽혔을 때는 0.7%p만 더 잃었다. 근거는 docs/AI_DECK_PROFILE.md 「어려움 구성」.
LOOK_WORST = 0.35
# 버릇을 처음에 믿는 정도는 0.7이었다. 심리 읽기를 배포한 뒤의 라이브 레디 504번에서 버릇은 카드를 더 잘 맞히지만(손실 -0.02), 그 카드에만 몰아서 섞게 만들어 실제 카드에 대한
# 승률은 레디마다 0.2%p 깎았다. 0.3이면 그 가운데 0.12~0.14%p를 되찾고, 그 전에 모은 1만 번에서는 0.7과 같다(2026-12-27).
LOOK_HABIT = 0.3
# 읽히지 않게 섞기: 최근에 냈거나 비슷한 FP 상황에서 냈던 카드의 확률을 낮추는 세기와, 승률이 이만큼 안에서 비슷한 카드끼리 더 섞는 정도.
# 뚜렷이 나은 카드가 하나뿐이면 그대로 되풀이한다. 라이브 20판에서 거의 한 장만 내는 턴이 19% → 7%, 직전 카드를 또 낼 확률이 19% → 11%로 준다
# (아무렇게나 섞을 때가 14%쯤이다).
LOOK_VARY = 0.5
LOOK_SPREAD = 0.02
# 심리 읽기(``neural['mind']``, "어려움"만): 사람은 AI가 자주 냈거나 흔히들 낼 카드를 떠올리고, 그 카드에 덜 맞는 카드를 더 낸다. 그만큼을 상대 카드 예측에
# 넣는다(``play_ai/rival_mind``). 섞을 때는 ``LOOK_WORST`` 대신, 상대가 내 확률을 알아챈 만큼 세기 ``LOOK_PULL``로 조금씩 옮겨 오고(실제 레디로 잰 세기는
# 1~4다) ``LOOK_FEAR``만큼은 가장 아픈 카드로 받아친다고 본다. 근거는 docs/AI_DECK_PROFILE.md 「심리 읽기」.
LOOK_PULL = 1.0
LOOK_FEAR = 0.1
# 겟과 패 한도 버리기(다음 턴까지), 배틀 중의 효과 선택(배틀 끝까지)을 둬 보고 고르는 세기: 정책 점수에 승률 차를 이만큼 곱해 더한다.
# 자가대국으로 배운 겟은 "아무거나"와 같았고, 버리기는 그보다 나빴다.
LOOK_GET = 200.0
LOOK_EFFECT = 200.0
# 겟에서 "가져온 카드를 바로 냈을 때"의 값 대신 "그 카드가 든 손패 전체"의 값(평가 신경망)을 보는 비중. 1,600판을 맞붙여 51.0% ±1.4로
# 조금 나은 쪽이다(그중 1,000판은 효과 표 ``effect_usual``과 함께 켰다).
LOOK_WHOLE = 0.9
# 한 번 쓰면 사라지는 카드(세이프티 디스턴스, 구사일생, 특수 얼티밋 …)를 아낀다: 지금의 이득이 그 카드로 앞으로 벌 수 있는 값보다 클 때만 쓴다
# (``play_ai/reserve``). 평가 신경망은 들고 있는 값을 0으로 봐서 첫 기회에 써 버렸다. 근거는 docs/AI_DECK_PROFILE.md 「아껴 쓰기」.
LOOK_RESERVE = True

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


def _with_bonus(base):
    """정책 점수에 ``bonus(행동)``을 더할 수 있는 에이전트(복사본 코드는 고치지 않는다). 가산은 스레드마다 따로 둔다."""
    class BonusAgent(base):
        local = threading.local()

        def _score_candidates(self, obs, side, candidates, **kwargs):
            logits, value, rival = super()._score_candidates(obs, side, candidates, **kwargs)
            bonus = getattr(self.local, 'bonus', None)
            if bonus is not None:
                logits = logits + [bonus(candidate.action) for candidate in candidates]
            trace = getattr(self.local, 'trace', None)
            if trace is not None and 'candidates' not in trace:      # 이번 국면의 후보(처음 한 번)
                trace.update(candidates=list(candidates), logits=logits)
            return logits, value, rival

        def _look_ready(self, *args, **kwargs):
            return self._traced('ready', super()._look_ready(*args, **kwargs))

        def _look_hand(self, *args, **kwargs):
            return self._traced('hand', super()._look_hand(*args, **kwargs))

        def _traced(self, key, found):
            trace = getattr(self.local, 'trace', None)
            if trace is not None and found is not None:
                trace[key] = found[0]
            return found

        def _rule_weights(self):
            return getattr(self.local, 'weights', None)

        def _look_seconds(self):
            return getattr(self.local, 'look_seconds', self.look_seconds)

        @property
        def look_spread(self):
            """비슷한 카드끼리 섞는 정도. 난이도마다 달라서 판단마다 받는다(모델은 난이도끼리 함께 쓴다)."""
            spread = getattr(self.local, 'spread', None)
            return self.own_spread if spread is None else spread

        @look_spread.setter
        def look_spread(self, value):
            self.own_spread = value

        @property
        def look_mind(self):
            """상대의 심리를 읽을지. 난이도마다 달라서 판단마다 받는다."""
            return bool(getattr(self.local, 'mind', False))

        @look_mind.setter
        def look_mind(self, value):
            pass

        @property
        def look_pull(self):
            return LOOK_PULL if self.look_mind else 0.0

        @look_pull.setter
        def look_pull(self, value):
            pass

        @property
        def look_known(self):
            """이번 상대의 버릇(``battlelog.ai_habits``). 대전마다 달라서 판단마다 받는다."""
            return getattr(self.local, 'habits', None)

        @look_known.setter
        def look_known(self, value):
            pass

    return BonusAgent


def _agent(model, search, look=0.0):
    key = (model, bool(search), float(look or 0))
    with _lock:
        if key in _agents:
            return _agents[key]
        if key in _failed:
            return None
        try:
            from .neural.export.light_agent import LightweightLumenAgent

            options = SEARCH_OPTIONS if search else {
                **POLICY_OPTIONS, 'ready_look': float(look or 0), 'look_rivals': LOOK_RIVALS, 'look_seconds': LOOK_SECONDS,
                'look_worst': LOOK_WORST, 'look_habit': LOOK_HABIT, 'look_get': LOOK_GET if look else 0.0,
                'look_effect': LOOK_EFFECT if look else 0.0, 'look_outside': True, 'look_vary': LOOK_VARY, 'look_spread': LOOK_SPREAD,
                'look_fear': LOOK_FEAR, 'look_whole': LOOK_WHOLE, 'look_reserve': LOOK_RESERVE,
            }
            agent = _with_bonus(LightweightLumenAgent)(MODELS_DIR / model, name=f'neural:{model}', **options)
        except Exception:
            if _strict():
                raise
            # NumPy가 없거나 모델 파일이 없으면 이 작업 프로세스에서는 다시 시도하지 않는다.
            logger.exception('신경망 AI 모델을 불러오지 못했습니다: %s', model)
            _failed.add(key)
            return None
        _agents[key] = agent
        return agent


def load_agent(neural):
    """설정(``[neural]``)의 에이전트. 처음 부를 때 모델을 읽는다(1초 안팎). 읽지 못하면 ``None``."""
    return _agent(str(neural.get('model') or DEFAULT_MODEL), neural.get('search', True), neural.get('look'))


def combo_judge(engine, role, neural, *, weights=None):
    """콤보·캐치 계획마다 끝낸 뒤의 승률을 재는 함수(``ai_combo.ComboPlanner.plan``의 ``judge``). 수읽기를 하지 않는 구성이면 ``None``."""
    agent = load_agent(neural) if neural and neural.get('look') else None
    if agent is None or getattr(agent, 'critic', None) is None:
        return None

    def judge(plans):
        agent.local.weights = weights
        try:
            return agent.judge_plans(engine, role, plans)
        except Exception:
            if _strict():
                raise
            logger.exception('콤보의 끝을 신경망으로 견주다 오류가 났습니다(role=%s)', role)
            return [None] * len(plans)

    return judge


def combo_stock(engine, role, neural):
    """콤보 계획이 쌓아 둔 것(이제벨의 거미)을 공짜로 쓰지 않게 하는 값(``ai_combo.ComboPlanner``의 ``stock``). 수읽기를 하지 않는 구성이면 ``None``."""
    if not LOOK_RESERVE or not (neural and neural.get('look')) or load_agent(neural) is None:
        return None
    from .neural.play_ai.reserve import stock

    return stock(engine.state, role)


def _thought(agent, trace, observation, legal, decision):
    """방금 고른 수의 선택지와 확률(``ai_thought``). ``trace``는 고르면서 남긴 점수라 다시 계산하지 않는다."""
    from . import ai_thought
    from .neural.export.light_agent import READY_SAMPLE_MIN_PROB, READY_SAMPLE_TEMPERATURE

    candidates = trace.get('candidates') or []
    if len(candidates) < 2:
        return None
    look = (decision.details or {}).get('look') or {}
    ready = decision.details.get('mode') == 'light_neural_ready'
    scores, wins = trace['logits'], None
    if ready:
        looked = trace.get('ready')
        odds = ai_thought.softmax([float(score) for score in (scores if looked is None else looked)])
        odds = ai_thought.drawn_odds(odds, READY_SAMPLE_TEMPERATURE if looked is None else 1.0, READY_SAMPLE_MIN_PROB)
    else:
        if trace.get('hand') is not None:
            scores = scores + agent.look_get * trace['hand']
        elif isinstance(look.get('win'), list):
            wins = look['win']
            scores = scores + [agent.look_effect * (win - max(wins)) for win in wins]
        odds = ai_thought.softmax([float(score) for score in scores])
    if isinstance(look.get('win'), dict):
        wins = [look['win'].get((c.card_codes or ('',))[0]) for c in candidates]
    elif look.get('keep'):
        wins = [look['keep'].get(str(((c.selections or {}).get('selected') or [''])[0])) for c in candidates]
    kept = {action.get('action_id') for action in observation.get('legal_actions') or []}
    return ai_thought.build(
        observation, decision, [(c.action, c.selections) for c in candidates], odds, how='mix' if ready else 'best', wins=wins,
        removed=[action for action in legal if action.get('action_id') not in kept], rival=look.get('rival'),
    )


def _eased(neural, seed):
    """``ease``의 확률로 이번 판단을 "보통"처럼 두게 한 설정. 같은 시드면 늘 같다(표를 나눠 만드는 프로세스와 브라우저가 어긋나지 않는다)."""
    ease = float(neural.get('ease') or 0.0)
    if random.Random(f'{seed}:ease').random() >= ease:
        return neural
    from .ai_difficulty import NORMAL_NEURAL

    return {**neural, 'spread': NORMAL_NEURAL['spread'], 'mind': NORMAL_NEURAL['mind']}


def choose_neural_action(engine, observation, role, neural, *, seed, profile=None, bonus=None, weights=None, busy=False, habits=None):
    """``ai.AIDecision``을 돌려준다. 고르지 못하면 ``None``(부르는 쪽이 TOML AI로 고른다).

    겟 페이즈에는 규칙 AI와 같은 안전 거름(``ai.close_holes``)을 먼저 거친다: 상대가 다음 레디에 반드시
    이기는 카드가 남는 겟은 후보에서 빼고 신경망이 나머지 중에서 고른다. 패 한도 버리기도 신경망이 고른
    카드가 구멍을 열면 규칙 AI의 버리기로 바꾼다. ``busy``면 수읽기(``neural['look']``)를 건너뛴다. ``bonus``(행동 → 가산)는 정책 점수에 더한다. ``profile``의 ``safety.close_holes``로 끌 수 있다.
    ``habits``는 상대의 버릇(``rival_mind.remember``)이다. 심리를 읽는 구성(``neural['mind']``)만 쓴다.
    """
    from .ai import AIDecision, close_holes

    model = str(neural.get('model') or DEFAULT_MODEL)
    agent = load_agent(neural)
    if agent is None:
        return None
    neural = _eased(neural, seed)
    legal = list(observation.get('legal_actions') or [])
    safe = close_holes(observation, role, legal, profile)
    if len(safe) < len(legal):
        observation = {**observation, 'legal_actions': safe}
    local = getattr(agent, 'local', None)
    if local is not None:
        local.bonus, local.weights, local.spread, local.mind, local.habits = bonus, weights, neural.get('spread'), neural.get('mind'), habits
        local.look_seconds = 0.0 if busy else LOOK_SECONDS
        # 정책으로 고르는 구성만 남긴다. 탐색(search)은 점수를 다른 곳에서 정한다.
        local.trace = None if neural.get('search', True) else {}
    trace = getattr(local, 'trace', None)
    try:
        decision = agent.select_action(engine, observation, role, 0, seed)
    except Exception:
        if _strict():
            raise
        logger.exception('신경망 AI가 수를 고르다 오류가 났습니다(model=%s, role=%s)', model, role)
        return None
    finally:
        if local is not None:
            local.bonus = local.spread = local.mind = local.habits = local.trace = None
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
    if len(safe) < len(legal):
        details['hole_filtered'] = len(legal) - len(safe)
    selections = _safe_discard(observation, role, decision.action, dict(decision.selections or {}), profile)
    if selections is not None:
        details['hole_discard'] = True
    chosen = AIDecision(
        action=decision.action, selections=selections if selections is not None else dict(decision.selections or {}),
        score=float(decision.score), details=details,
    )
    try:
        thought = _thought(agent, trace, observation, legal, chosen) if trace else None
    except Exception:  # 설명을 남기지 못해도 고른 수는 그대로 둔다
        if _strict():
            raise
        logger.exception('신경망 AI의 판단을 정리하지 못했습니다(model=%s, role=%s)', model, role)
        thought = None
    return replace(chosen, thought=thought)


def _safe_discard(observation, role, action, selections, profile):
    """패 한도 버리기에서 신경망이 고른 카드가 구멍(``ai.close_holes``)을 더 열면 규칙 AI의 선택을 돌려준다."""
    if (observation.get('pending_decision') or {}).get('kind') != 'hand_limit_discard':
        return None
    from .ai import _hand_limit_discard, discard_hole_penalty
    from .ai_hand import hand_cards

    penalty = discard_hole_penalty(observation, role, profile)
    rule = _hand_limit_discard(observation, role, action, profile)
    if penalty is None or not rule:
        return None
    by_id = {str(card.get('instance_id')): card for card in hand_cards(observation, role)}

    def key(chosen):
        return penalty([by_id[item] for item in chosen.get('selected') or [] if item in by_id])

    if key(rule) < key(selections):
        return rule
    return None
