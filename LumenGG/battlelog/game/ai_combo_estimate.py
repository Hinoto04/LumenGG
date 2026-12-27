"""손패만 보고 콤보 데미지를 어림한다. 엔진을 돌리지 않아 한 번에 1밀리초가 안 걸린다.

레디·겟은 "이 카드로 콤보를 열면 지금 패로 얼마나 이어지나"를 후보마다 물어야 해서 엔진으로 끝까지 이어 보면
한 결정에 1~4초가 걸린다. 여기서는 콤보의 기본 규칙만 쓴다: 첫 카드는 아무 속도, 그다음부터 정확히 1속도씩 느려지고,
이어질수록 데미지가 100씩 더 깎인다. 카드에 적힌 콤보 규칙(다른 속도, 보정 무시, N콤보 이상 등)을 반영한다. 국면(``state``)을 주면 상태·카운터에
따라 달라지는 규칙과 판정, 콤보에 쓸 수 없는 카드, 콤보로 쓸 때 효과로 주는 데미지까지 엔진의 조건 판정으로 센다. 국면을 모르던 때에는 타오의
「양극 유성연섬권」(효과로 1,200)을 인쇄된 100으로만 보아, 신경망이 이 카드와 시동기를 함께 쥐는 값을 몰랐다(2026-12-27).

효과로 카드를 가져오는 것은 모른다. 시동 카드마다 치우치는 만큼은 ``STARTER_CORRECTION``으로 더한다.
2026-12-22 AI 대전의 콤보 175번에서 콤보 계획기와 견주면 평균 693 대 732, 평균 오차 226이다. 카드별 평균 수치표는 603이었다.
"""

AWARE = True          # 국면에 따라 달라지는 것까지 셀 것인가. 예전 방식과 견줄 때만 끈다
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


def _definition(card, definitions):
    return ((definitions or {}).get(str(card.get('code') or '')) or {}).get('effect_definition') or {}


def _context(card, side, **more):
    return {'controller': side, 'player': side, 'event_controller': side, 'source_card': card, 'source_card_instance_id': card.get('instance_id'), **more}


def opens_combo(card, result, state=None, side=None, definitions=None):
    """``result``('hit'·'counter')면 콤보 판정인가. ``state``를 주면 지금 국면에서 콤보로 바뀌는 판정까지 본다(양 상태의 광륜격 등)."""
    if str(card.get(result) or '').strip() == '콤보':
        return True
    if state is None:
        return False
    from .effects import condition_matches

    for ability in _definition(card, definitions).get('abilities') or []:
        if (ability.get('trigger') or {}).get('event') not in ('use', 'before_judgment', None):
            continue
        turns = any(
            isinstance(e, dict) and e.get('op') == 'modify_judgment' and e.get('field') == result and str(e.get('value')) == '콤보' for e in ability.get('effects') or []
        )
        if turns and condition_matches(ability.get('condition'), state, _context(card, side)):
            return True
    return False


# 자신의 기술로 데미지를 줄 때마다 그 속도의 홀짝에 따라 카운터가 쌓이는 특성(타오 「팔괘엔진」): (짝수, 홀수)의 카운터
PARITY_TRAITS = {'UNC-PS-001': ('yang', 'yin')}


def _parity(card, player, definitions):
    """이 카드로 데미지를 주면 얻는 카운터. 없으면 ``None``."""
    zones = [zone for zone in (player.get('zones') or {}).values() if isinstance(zone, list)]
    names = next((PARITY_TRAITS[item['code']] for zone in zones for item in zone if isinstance(item, dict) and item.get('code') in PARITY_TRAITS), None)
    whose = ((definitions or {}).get(str(card.get('code') or '')) or {}).get('character_id')
    if names is None or whose is None or whose != (player.get('character') or {}).get('id'):
        return None
    return names[_int(card.get('frame')) % 2]


class _Link:
    """이어 쓸 카드 한 장에서 어림에 필요한 값."""

    __slots__ = ('card', 'rules', 'speed', 'damage', 'ends', 'extra', 'usable', 'short', 'gives', 'known', 'state', 'side')

    def __init__(self, card, definitions, state=None, side=None):
        effect = _definition(card, definitions)
        self.card, self.state, self.side, self.known = card, state, side, {}
        self.rules = [rule for rule in effect.get('combo_rules') or [] if state is not None or not rule.get('condition')]
        self.speed, self.damage = _int(card.get('frame')), _int(card.get('damage'))
        self.ends, self.extra, self.usable, self.short, self.gives = False, 0, True, None, None
        if state is not None:
            self._look_into(effect, definitions)

    def _look_into(self, effect, definitions):
        from .effects import condition_matches, resolve_value

        state, player = self.state, self.state['players'][self.side]
        here = _context(self.card, self.side, use_context='combo', combo_number=2)
        self.card = {**((definitions or {}).get(str(self.card.get('code') or '')) or {}), **self.card}          # 앞 카드를 가리는 규칙은 카드 텍스트도 본다
        self.gives = _parity(self.card, player, definitions)
        needs = effect.get('play_condition')
        if needs and not condition_matches(needs, state, here):
            self.usable = False
            if needs.get('op') == 'counter_at_least':          # 모자란 카운터가 콤보 도중에 차면 쓸 수 있다
                held = ((player.get('passive_state') or {}).get(needs.get('counter')) or {}).get('count')
                self.usable, self.short = True, (needs.get('counter'), _int(needs.get('value')) - _int(held))
        for ability in effect.get('abilities') or []:
            trigger = ability.get('trigger') or {}
            events, effects = {trigger.get('event'), *(trigger.get('events') or [])}, [e for e in ability.get('effects') or [] if isinstance(e, dict)]
            if 'combo' in events and ability.get('mode') == 'mandatory' and any(e.get('op') == 'deal_damage' for e in effects) \
                    and condition_matches(ability.get('condition'), state, here):
                for e in effects:
                    amount, times = (resolve_value(e.get(key, 1), state, here) for key in ('amount', 'repeat')) if e.get('op') == 'deal_damage' else (0, 0)
                    if e.get('player') == {'opponent': True} and isinstance(amount, (int, float)) and isinstance(times, int):
                        self.extra += amount * times
            if 'after_use' in events and any(o.get('op') == 'end_combo' for e in effects for o in [e, *(e.get('then') or [])] if isinstance(o, dict)):
                self.ends = True

    def at(self, number):
        """``number``번째 콤보 카드로 낼 때의 규칙: (낼 수 있는 속도들, 데미지, 가장 이른 콤보, 끝냄, 보정 무시, 어떤 속도든, 속도에 상관없이 이을 수 있는 앞 카드들)."""
        if self.state is None:
            number = 0
        if number not in self.known:
            rules = self.rules
            if self.state is not None:
                from .effects import condition_matches

                here = _context(self.card, self.side, use_context='combo', combo_number=number)
                rules = [rule for rule in rules if not rule.get('condition') or condition_matches(rule['condition'], self.state, here)]
            first = lambda key: next((rule[key] for rule in rules if rule.get(key) is not None), None)
            if self.state is None:
                jumps = [{'keyword_any': (first('after_where') or {}).get('keyword_any') or ('',)}] if first('ignore_speed') else []
            else:
                jumps = [rule.get('after_where') or {} for rule in rules if rule.get('ignore_speed')]
            speeds = first('speed_options') or [] if self.state is None else [value for rule in rules for value in rule.get('speed_options') or []]
            self.known[number] = (
                {self.speed, *(_int(value) for value in speeds)}, self.damage + (0 if first('damage_bonus_speed') else _int(first('damage_bonus'))), _int(first('min_combo')),
                self.ends or bool(first('end_after_use')), bool(first('ignore_damage_penalty')), bool(first('any_speed')), jumps,
            )
        return self.known[number]


def _after(previous, jumps, aware):
    """앞 카드 ``previous`` 뒤에 속도에 상관없이 이을 수 있나."""
    if not aware:
        words = str(previous.get('keyword') or '')
        return any(word in words for where in jumps for word in where['keyword_any'])
    from .effects import card_matches

    return any(card_matches(previous, where) for where in jumps)


def estimate_followups(starter, hand, definitions, *, max_combo=MAX_COMBO, state=None, side=None, links=None):
    """``starter``로 연 콤보에 ``hand``로 이을 수 있는 데미지의 최댓값(시동 카드 데미지는 뺀 값).

    ``state``와 ``side``(이 패를 든 자리)를 주면 지금 국면에 따라 달라지는 것까지 센다. ``links``(빈 dict로 시작)는 같은 국면에서 카드마다 읽은 규칙을 나눠 쓰는 곳이다.
    """
    aware, links = state is not None, {} if links is None else links
    usable = []
    for card in hand:
        if card.get('frame') is None or _int(card.get('damage'), -1) < 0 or '수비' in str(card.get('type') or ''):
            continue
        key = card.get('instance_id') or id(card)
        if key not in links:
            links[key] = _Link(card, definitions, state, side)
        if links[key].usable:
            usable.append(links[key])
    best = 0

    def extend(left, previous, speed, number, total, given):
        nonlocal best
        best = max(best, total)
        if number >= max_combo:
            return
        for index, link in enumerate(left):
            if link.short and given.count(link.short[0]) < link.short[1]:
                continue
            speeds, damage, earliest, ends, no_penalty, any_speed, jumps = link.at(number + 1)
            if earliest > number + 1:
                continue
            if number > 1:
                if speed + 1 in speeds or any_speed:
                    speeds = (speed + 1,)
                elif jumps and _after(previous, jumps, aware):
                    speeds = (link.speed,)
                else:
                    continue
            penalty = 0 if no_penalty else PENALTY_STEP * number
            gained = total + max(0, damage - penalty) + link.extra
            if ends:
                best = max(best, gained)
                continue
            rest = left[:index] + left[index + 1:]
            for value in speeds:
                extend(rest, link.card, value, number + 1, gained, (*given, link.gives) if link.gives else given)

    first = _parity(starter, state['players'][side], definitions) if aware else None
    extend(usable, starter, 0, 1, 0, (first,) if first else ())
    if not best:
        return 0.0
    return max(0.0, best + STARTER_CORRECTION.get(str(starter.get('code') or ''), 0.0))


class HandCombo:
    """한 결정 동안 쓰는 어림. ``ai_outcomes``의 ``potential``로도 쓴다(``__call__``)."""

    def __init__(self, engine, role):
        self.definitions = engine.ruleset.get('cards') or {}
        self.where = {'state': engine.state, 'side': role} if AWARE else {}
        zones = (((engine.state or {}).get('players') or {}).get(role) or {}).get('zones') or {}
        self.hand = [card for card in zones.get('hand') or [] if isinstance(card, dict)]
        self.cards = {
            str(card.get('instance_id')): card for cards in zones.values() for card in cards or [] if isinstance(card, dict)
        }
        self.cache, self.links = {}, {}

    def opens(self, card, result):
        return opens_combo(card, result, definitions=self.definitions, **self.where)

    def followups(self, card, extra=None):
        key = (card.get('instance_id'), extra.get('instance_id') if extra else None)
        if key not in self.cache:
            hand = [item for item in self.hand if item.get('instance_id') != card.get('instance_id')]
            self.cache[key] = estimate_followups(card, hand + [extra] if extra else hand, self.definitions, links=self.links, **self.where)
        return self.cache[key]

    def __call__(self, card, rival_card=None, result='hit'):
        """콤보가 열렸을 때의 데미지(시동 카드 데미지 포함)."""
        return _int(card.get('damage')) + self.followups(card)

    def ready_bonus(self, card):
        """레디 가산(1000데미지 단위). 콤보 판정이 없는 카드는 0, 히트·카운터 중 하나에만 있으면 절반."""
        share = (self.opens(card, 'hit') + self.opens(card, 'counter')) / 2.0
        return share * (self.followups(card) - TYPICAL_COMBO) / 1000.0 if share else 0.0

    def best(self, extra=None):
        """손패(와 새 카드)로 노릴 수 있는 가장 큰 이음 데미지."""
        openers = [card for card in [*self.hand, *([extra] if extra else [])] if self.opens(card, 'hit') or self.opens(card, 'counter')]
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
