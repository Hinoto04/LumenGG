"""가치망(국면 → 이 좌석이 이길 확률) 추론. 서버에는 PyTorch·numpy가 없으므로 순수 파이썬으로 계산한다.

모델 파일은 ``scripts/value_net/train.py``가 학습 뒤 함께 쓰는 ``value_net.json``이다. 특징 만들기는
학습 스크립트의 ``featurize``와 같아야 한다(구역 순서, 정규화 상수). 모델 파일에 학습 쪽에서 계산한
확인용 국면과 확률(``checks``)이 들어 있어 ``ValueNet.verify``로 둘이 같은지 확인한다.
"""

import json
import logging
import math
from functools import lru_cache
from pathlib import Path

ZONES = [
    ('me', 'hand'), ('me', 'list'), ('me', 'lumen'), ('me', 'break'), ('me', 'ultimate'),
    ('rival', 'hand_known'), ('rival', 'list'), ('rival', 'lumen'), ('rival', 'break'), ('rival', 'recent'),
]
MODEL_FORMAT = 1
# 운영 AI가 쓰는 모델(학습 결과를 소수 다섯째 자리로 줄인 것)과 겟 판단 가산 배율.
# 배율은 AI 대 AI 2,892판 비교에서 60이 가장 좋았다(선공 승률 0.496 → 0.524, z=2.4; 120은 효과 없음).
DEFAULT_MODEL_PATH = Path(__file__).with_name('ai_value_net.json')
DEFAULT_GET_SCALE = 60.0
# 캐치 비교(캐치 뒤 국면 대 거절)는 기본으로 끈다. AI 대 AI 1,916판(scripts/ai_research/catch_ab.py)에서
# 거절 문턱 0.02는 손해(z −2.37), 0.05는 차이 없음(z −0.15)이었다. 사람 캐치 기회 726건과의 일치율도
# 늘 캐치하는 것(72.5%)보다 낫지 않았다. 사람이 캐치를 거르는 주된 이유는 FP 우위보다 콤보 부품 보존으로 보인다.
DEFAULT_CATCH_SCALE = 0.0

logger = logging.getLogger(__name__)


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _scalars(row):
    me, rival = row['me'], row['rival']

    def hp(player):
        return _number(player.get('hp')) / (_number(player.get('initial_hp')) or 5000.0)

    me_fp, rival_fp = _number(me.get('fp')), _number(rival.get('fp'))
    return [
        hp(me), hp(rival), hp(me) - hp(rival),
        me_fp / 10, rival_fp / 10, (me_fp - rival_fp) / 10,
        _number(row.get('turn')) / 20,
        len(me.get('hand') or []) / 8, _number(rival.get('hand_size')) / 8,
        len(me.get('list') or []) / 8, len(rival.get('list') or []) / 8,
        _number(me.get('lumen_size')) / 8, _number(rival.get('lumen_size')) / 8,
        _number(me.get('side_size')) / 5, _number(rival.get('side_size')) / 5,
        1.0 if row.get('side') == 'p1' else 0.0,
    ]


class ValueNet:
    """``ValueNet(payload).probability(position_record)`` → 0~1."""

    def __init__(self, payload):
        if payload.get('format') != MODEL_FORMAT:
            raise ValueError(f'가치망 모델 형식이 다릅니다: {payload.get("format")}')
        vocab = payload['vocab']
        self.cards = {code: i for i, code in enumerate(vocab['cards'])}
        self.chars = {name: i for i, name in enumerate(vocab['chars'])}
        self.counters = {name: i for i, name in enumerate(vocab['counters'])}
        self.layers = [(layer['weight'], layer['bias']) for layer in payload['layers']]
        self.checks = payload.get('checks') or []
        n_cards = len(self.cards)
        self.char_offset = len(ZONES) * n_cards
        self.counter_offset = self.char_offset + 2 * len(self.chars)
        self.scalar_offset = self.counter_offset + 2 * len(self.counters)
        # 첫 층은 입력이 대부분 0이므로 입력 열 단위로 꺼내 둔다(열 i → 은닉 노드별 가중치).
        first_weight = self.layers[0][0]
        self.columns = [list(column) for column in zip(*first_weight)]

    def knows(self, row):
        """두 캐릭터를 모두 학습했는지. 모르는 캐릭터(니아, 새 캐릭터)의 국면은 판단에 쓰지 않는다."""
        return all((row[who].get('char') or '') in self.chars for who in ('me', 'rival'))

    def features(self, row):
        """희소 특징 ``{열 번호: 값}``."""
        n_cards = len(self.cards)
        sparse = {}
        for zone_index, (who, zone) in enumerate(ZONES):
            for code in row[who].get(zone) or []:
                position = self.cards.get(code)
                if position is not None:
                    key = zone_index * n_cards + position
                    sparse[key] = sparse.get(key, 0.0) + 1.0
        for side_index, who in enumerate(('me', 'rival')):
            position = self.chars.get(row[who].get('char') or '?')
            if position is not None:
                sparse[self.char_offset + side_index * len(self.chars) + position] = 1.0
            for name, value in (row[who].get('counters') or {}).items():
                position = self.counters.get(name)
                if position is not None:
                    sparse[self.counter_offset + side_index * len(self.counters) + position] = _number(value) / 5.0
        for index, value in enumerate(_scalars(row)):
            if value:
                sparse[self.scalar_offset + index] = value
        return sparse

    def logit(self, row):
        weight, bias = self.layers[0]
        hidden = list(bias)
        for column, value in self.features(row).items():
            for node, w in enumerate(self.columns[column]):
                hidden[node] += w * value
        values = [max(0.0, h) for h in hidden]
        for layer_index, (weight, bias) in enumerate(self.layers[1:], start=1):
            values = [sum(w * v for w, v in zip(row_weights, values)) + b for row_weights, b in zip(weight, bias)]
            if layer_index < len(self.layers) - 1:
                values = [max(0.0, v) for v in values]
        return values[0]

    def probability(self, row):
        z = self.logit(row)
        if z >= 0:
            return 1.0 / (1.0 + math.exp(-z))
        e = math.exp(z)
        return e / (1.0 + e)

    def verify(self, tolerance=1e-4):
        """학습 쪽(PyTorch)이 계산한 확인용 확률과 같은지. 다른 항목 수를 돌려준다."""
        return sum(
            1 for check in self.checks
            if abs(self.probability(check['position']) - check['probability']) > tolerance
        )


@lru_cache(maxsize=4)
def load_value_net(path):
    return ValueNet(json.loads(Path(path).read_text(encoding='utf-8')))


def get_bonus_setting():
    """설정에서 겟 판단 가산을 읽는다. 끄면 ``None``, 켜면 ``{'path', 'scale'}``(작업 프로세스에 넘길 평범한 값).

    - ``LUMEN_AI_VALUE_NET``: 모델 파일 경로(기본: 함께 배포하는 ``ai_value_net.json``). 빈 값이면 끈다.
    - ``LUMEN_AI_VALUE_GET_SCALE``: 가산 배율(기본 60). 0이면 끈다.
    - ``LUMEN_AI_VALUE_CATCH_SCALE``: 캐치 비교 배율(기본 0 = 끔, ``ai._value_catch_plan``). 켜면 캐치 뒤 국면이
      거절(FP 우위 유지)보다 나쁘다고 볼 때 캐치를 거절한다.
    """
    from django.conf import settings

    path = getattr(settings, 'LUMEN_AI_VALUE_NET', DEFAULT_MODEL_PATH)
    scale = float(getattr(settings, 'LUMEN_AI_VALUE_GET_SCALE', DEFAULT_GET_SCALE) or 0)
    catch_scale = float(getattr(settings, 'LUMEN_AI_VALUE_CATCH_SCALE', DEFAULT_CATCH_SCALE) or 0)
    if not path or not (scale or catch_scale):
        return None
    setting = {'path': str(path), 'scale': scale}
    if catch_scale:
        setting['catch_scale'] = catch_scale
    return setting


def load_get_bonus(setting):
    """``get_bonus_setting()`` → ``choose_action``의 ``value_net`` 인자. 모델을 못 읽으면 기록만 하고 끈다."""
    if not setting:
        return None
    try:
        net = load_value_net(setting['path'])
    except Exception:  # noqa: BLE001 - 모델 문제로 대전이 멈추면 안 된다
        logger.exception('가치망 모델을 읽지 못해 겟 판단 가산을 끕니다: %s', setting.get('path'))
        return None
    return {'net': net, 'scale': setting['scale'], 'catch_scale': setting.get('catch_scale', 0.0)}
