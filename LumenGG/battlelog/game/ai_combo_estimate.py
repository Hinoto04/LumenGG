"""손패만 보고 콤보 데미지를 어림한다. 엔진을 돌리지 않아 한 번에 1밀리초가 안 걸린다.

레디·겟은 "이 카드로 콤보를 열면 지금 패로 얼마나 이어지나"를 후보마다 물어야 해서 엔진으로 끝까지 이어 보면
한 결정에 1~4초가 걸린다. 여기서는 콤보의 기본 규칙만 쓴다: 첫 카드는 아무 속도, 그다음부터 정확히 1속도씩 느려지고,
이어질수록 데미지가 100씩 더 깎인다. 카드에 조건 없이 적힌 콤보 규칙(다른 속도, 보정 무시, N콤보 이상 등)은 반영한다.

효과로 카드를 가져오거나 추가 데미지를 주는 것은 모른다. 시동 카드마다 치우치는 만큼은 ``STARTER_CORRECTION``으로 더한다.
2026-12-22 AI 대전의 콤보 175번에서 콤보 계획기와 견주면 평균 693 대 732, 평균 오차 226이다. 카드별 평균 수치표는 603이었다.
"""

MAX_COMBO = 6
PENALTY_STEP = 100
# 신경망 정책이 이미 평균으로 알고 있을 이음 데미지. 지금 패가 이보다 잘 이어지면 가산, 못 이으면 감산한다.
TYPICAL_COMBO = 500.0
# (콤보 계획기 − 어림)의 평균을 표본 수로 줄인 값(합 / (n + 5), n ≥ 5인 시동 카드만).
STARTER_CORRECTION = {
    'ST4-005': 178.0,      # 시프 기믹(n=49): 효과로 카드를 가져온다
    'LMI-AT-004': 233.0,   # 블레이드 오브 상투스(n=13)
    'CB02-AT-033': -81.0,  # 광륜격(n=22)
    'ST3-001': -63.0,      # 숏 클러치(n=19)
    'CB04-AT-022': -40.0,  # 지옹(n=15)
    'AWL-AT-038': -31.0,   # 제트 라이징(n=8)
    'CRS-AT-018': -73.0,   # 오더: 기가스(n=6)
}


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def opens_combo(card, result):
    """``result``('hit'·'counter')면 콤보 판정인가."""
    return str(card.get(result) or '').strip() == '콤보'


class _Link:
    """이어 쓸 카드 한 장에서 어림에 필요한 값."""

    __slots__ = (
        'speed', 'speeds', 'damage', 'min_combo', 'ends', 'no_penalty', 'any_speed', 'after', 'words',
    )

    def __init__(self, card, definition):
        rules = [
            rule for rule in ((definition or {}).get('effect_definition') or {}).get('combo_rules') or []
            if not rule.get('condition')
        ]

        def first(key):
            return next((rule[key] for rule in rules if rule.get(key) is not None), None)

        self.speed = _int(card.get('frame'))
        self.speeds = {self.speed, *(_int(value) for value in first('speed_options') or [])}
        bonus = 0 if first('damage_bonus_speed') else _int(first('damage_bonus'))
        self.damage = _int(card.get('damage')) + bonus
        self.min_combo = _int(first('min_combo'))
        self.ends = bool(first('end_after_use'))
        self.no_penalty = bool(first('ignore_damage_penalty'))
        self.any_speed = bool(first('any_speed'))
        self.after = tuple((first('after_where') or {}).get('keyword_any') or ('',)) if first('ignore_speed') else ()
        self.words = str(card.get('keyword') or '')


def estimate_followups(starter, hand, definitions, *, max_combo=MAX_COMBO):
    """``starter``로 연 콤보에 ``hand``로 이을 수 있는 데미지의 최댓값(시동 카드 데미지는 뺀 값)."""
    links = [
        _Link(card, definitions.get(str(card.get('code') or '')))
        for card in hand
        if card.get('frame') is not None and _int(card.get('damage'), -1) >= 0 and '수비' not in str(card.get('type') or '')
    ]
    best = 0

    def extend(left, words, speed, number, total):
        nonlocal best
        best = max(best, total)
        if number >= max_combo:
            return
        for index, link in enumerate(left):
            if link.min_combo > number + 1:
                continue
            if number == 1:
                speeds = link.speeds
            elif speed + 1 in link.speeds or link.any_speed:
                speeds = (speed + 1,)
            elif any(word in words for word in link.after):
                speeds = (link.speed,)
            else:
                continue
            penalty = 0 if link.no_penalty else PENALTY_STEP * number
            gained = total + max(0, link.damage - penalty)
            if link.ends:
                best = max(best, gained)
                continue
            rest = left[:index] + left[index + 1:]
            for value in speeds:
                extend(rest, link.words, value, number + 1, gained)

    extend(links, str(starter.get('keyword') or ''), 0, 1, 0)
    if not best:
        return 0.0
    return max(0.0, best + STARTER_CORRECTION.get(str(starter.get('code') or ''), 0.0))


class HandCombo:
    """한 결정 동안 쓰는 어림. ``ai_outcomes``의 ``potential``로도 쓴다(``__call__``)."""

    def __init__(self, engine, role):
        self.definitions = engine.ruleset.get('cards') or {}
        zones = (((engine.state or {}).get('players') or {}).get(role) or {}).get('zones') or {}
        self.hand = [card for card in zones.get('hand') or [] if isinstance(card, dict)]
        self.cards = {
            str(card.get('instance_id')): card for cards in zones.values() for card in cards or [] if isinstance(card, dict)
        }
        self.cache = {}

    def followups(self, card, extra=None):
        key = (card.get('instance_id'), extra.get('instance_id') if extra else None)
        if key not in self.cache:
            hand = [item for item in self.hand if item.get('instance_id') != card.get('instance_id')]
            self.cache[key] = estimate_followups(card, hand + [extra] if extra else hand, self.definitions)
        return self.cache[key]

    def __call__(self, card, rival_card=None, result='hit'):
        """콤보가 열렸을 때의 데미지(시동 카드 데미지 포함)."""
        return _int(card.get('damage')) + self.followups(card)

    def ready_bonus(self, card):
        """레디 가산(1000데미지 단위). 콤보 판정이 없는 카드는 0, 히트·카운터 중 하나에만 있으면 절반."""
        share = (opens_combo(card, 'hit') + opens_combo(card, 'counter')) / 2.0
        return share * (self.followups(card) - TYPICAL_COMBO) / 1000.0 if share else 0.0

    def best(self, extra=None):
        """손패(와 새 카드)로 노릴 수 있는 가장 큰 이음 데미지."""
        openers = [card for card in [*self.hand, *([extra] if extra else [])] if opens_combo(card, 'hit') or opens_combo(card, 'counter')]
        return max((self.followups(card, None if card is extra else extra) for card in openers), default=0.0)

    def get_bonus(self, card):
        """겟 가산(1000데미지 단위): 이 카드로 노릴 수 있는 콤보가 얼마나 커지는가."""
        return max(0.0, self.best(card) - self.best()) / 1000.0


def policy_bonus(engine, role, options):
    """신경망 정책 점수에 더할 값을 돌려주는 함수(후보 행동 → 가산). 쓸 것이 없으면 ``None``.

    ``options``: ``{'ready': 세기, 'get': 세기}``. 신경망은 패의 이음을 평균으로만 알기 때문에 레디·겟 점수만 손본다.
    """
    ready, get = (float((options or {}).get(key) or 0) for key in ('ready', 'get'))
    if not ready and not get:
        return None
    combo = HandCombo(engine, role)

    def bonus(action):
        kind = action.get('type')
        if kind not in ('ready_card', 'select_get_card'):
            return 0.0
        ident = (action.get('payload') or {}).get('card_instance_id') or (action.get('card') or {}).get('instance_id')
        card = combo.cards.get(str(ident))
        if card is None:
            return 0.0
        if kind == 'ready_card':
            return ready * combo.ready_bonus(card) if ready else 0.0
        return get * combo.get_bonus(card) if get else 0.0

    return bonus
