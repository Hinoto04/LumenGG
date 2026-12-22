"""콤보 루트 연구(훈련장): 판정 기록에서 콤보 루트 초안을 뽑고, 다듬은 루트를 저장·공유한다.

초안(``extract_combo_drafts``)
- 훈련장 판정은 엔진 설정 ``combo_research``로 캐치·콤보가 시작될 때 그 플레이어 상태를 남긴다
  (``engine_state['research_snapshots']``, 이벤트 id별).
- 한 번의 콤보(``combo_started`` ~ ``combo_ended``)가 초안 하나다. 루트는 콤보 시작 때 배틀 존에 있던
  카드(시동기, 캐치한 카드)와 콤보로 쓴 카드를 순서대로 담는다. 캐치 뒤 콤보로 들어간 경우 캐치도 루트다.
- 단계마다 쓴 속도(효과로 고른 속도면 ``speed_chosen``), 발동한 효과, 효과에서 고른 선택지를 붙인다.
  루트 카드가 아닌 카드(루멘 존·특성 등)의 효과는 ``effect`` 단계로 끼운다.
- 데미지(``damage``)는 시동기까지 더한 합계다: 그 판정에서 상대가 받은 데미지 전부. 시동기 단계에는 판정 데미지를 적는다.
- 조건: 콤보를 연 판정 때(시동기·판정 효과가 처리되기 전)의 HP·FP·카운터·토큰·상태, 시동기,
  루트 카드와 효과를 낸 카드가 그때 있던 영역. 판정 때 상태가 없으면 콤보 시작 때 상태를 쓴다.
- 카드 조건은 카드 이름(``match: 'name'``) 또는 카드 조건(``match: 'rule'``: 속도 범위·판정 위치·
  종류·키워드, ``game/combo_book.py``와 같은 말)으로 본다. 초안은 이름이고 규칙은 그 카드 값으로 채워 둔다.
- 효과가 카드를 고르게 한 선택(프렐류드로 사이드에 보낼 카드 등)은, 고른 카드가 루트에 쓰이지 않으면
  ``free``(AI가 그때 고른다)로 둔다. 루트에 쓰인 카드를 고른 선택(캐치할 카드 등)은 고정이다.

저장(``ComboResearchRoute``): 이름·비고·루트·조건(사람이 범위를 고친 것)·공개 여부.
"""

from __future__ import annotations

import copy

COMBO_ZONES = ('hand', 'list', 'side', 'lumen', 'break', 'battle', 'ultimate')
# 조건으로 보지 않는 영역(늘 있는 캐릭터·특성 카드)
FIXED_ZONES = ('character', 'passive')
COUNT_LIMIT = 19
FP_LIMIT = 20
# FP는 비용 등으로 음수가 될 수 있다.
FP_FLOOR = -10
SPEED_LIMIT = 20
POSITIONS = ('상단', '중단', '하단')
CARD_TYPES = ('공격', '수비', '특수')
MAX_KEYWORDS = 12
STATE_REQUIRE = ('on', 'off', 'any')
ROUTE_KINDS = ('starter', 'catch', 'combo', 'effect')
VISIBILITY_CHOICES = ('public', 'private')
MAX_ROUTE_STEPS = 40
MAX_CONDITION_ITEMS = 60
NAME_LIMIT = 80
NOTE_LIMIT = 2000


def _other(side):
    return 'p2' if side == 'p1' else 'p1'


def _card_index(document):
    """지금 상태의 모든 카드: instance_id → {code, name, frame, type}."""
    index = {}
    for player in (((document or {}).get('state') or {}).get('players') or {}).values():
        for cards in ((player or {}).get('zones') or {}).values():
            for card in cards or []:
                if isinstance(card, dict) and card.get('instance_id'):
                    index[str(card['instance_id'])] = {
                        'code': str(card.get('code') or ''),
                        'name': str(card.get('name') or ''),
                        'frame': card.get('frame'),
                        'type': str(card.get('type') or ''),
                        'pos': str(card.get('pos') or ''),
                        'keywords': _keywords(card.get('keyword')),
                    }
    return index


def _keywords(raw):
    return [word.strip() for word in str(raw or '').split('/') if word.strip()][:MAX_KEYWORDS]


def _card_traits(card):
    """카드 조건으로 고를 수 있는 그 카드의 값(속도·판정 위치·종류·키워드)."""
    try:
        speed = int(card.get('frame')) if card.get('frame') is not None else None
    except (TypeError, ValueError):
        speed = None
    positions = [pos for pos in POSITIONS if pos in str(card.get('pos') or '')]
    card_type = card.get('type') if card.get('type') in CARD_TYPES else ''
    return {'speed': speed, 'positions': positions, 'type': card_type, 'keywords': list(card.get('keywords') or [])}


def _default_rule(traits):
    return {
        'speed_min': traits['speed'], 'speed_max': traits['speed'],
        'positions': list(traits['positions']), 'types': [traits['type']] if traits['type'] else [], 'keywords': [],
    }


def describe_rule(rule):
    """``combo_book``의 카드 조건 글(예: ``"9~11속도 중단 공격 #그랩"``)."""
    from .game.combo_book import CardCondition

    return CardCondition(
        speed_min=rule.get('speed_min'), speed_max=rule.get('speed_max'),
        positions=tuple(rule.get('positions') or ()), card_types=tuple(rule.get('types') or ()),
        keywords=tuple(rule.get('keywords') or ()),
    ).describe()


def _remember(index, payload):
    instance_id = str(payload.get('card_instance_id') or '')
    if instance_id and instance_id not in index and payload.get('card_code'):
        index[instance_id] = {
            'code': str(payload.get('card_code') or ''),
            'name': str(payload.get('card_label') or ''),
            'frame': None,
            'type': str(payload.get('card_type') or ''),
        }


def _step(kind, instance_id, index):
    card = index.get(instance_id) or {}
    return {
        'kind': kind,
        'instance_id': instance_id,
        'code': card.get('code') or '',
        'name': card.get('name') or instance_id,
        'speed': None,
        'speed_chosen': False,
        'damage': None,
        'effects': [],
        'choices': [],
    }


def _counter_items(passive_state, counter_max=None):
    counters, states = [], []
    for key, value in sorted((passive_state or {}).items()):
        if not isinstance(value, dict):
            continue
        label = str(value.get('display_label') or value.get('label') or key)
        if 'count' in value or isinstance(value.get('value'), (int, float)) and not isinstance(value.get('value'), bool):
            amount = value.get('count', value.get('value'))
            try:
                amount = max(0, int(amount or 0))
            except (TypeError, ValueError):
                amount = 0
            # 효과가 정한 최대치가 있으면 막대를 거기까지만(없으면 0~19·무한)
            limit = (counter_max or {}).get(key)
            limit = min(COUNT_LIMIT, max(int(limit), amount)) if isinstance(limit, int) and limit > 0 else None
            counters.append({
                'key': key, 'label': label, 'kind': 'token' if value.get('token_key') else 'counter',
                'value': amount, 'min': amount, 'max': amount, 'limit': limit,
            })
        if isinstance(value.get('value'), bool) and 'count' not in value:
            active = bool(value['value'])
            states.append({'key': key, 'label': label, 'value': active, 'require': 'on' if active else 'any'})
    return counters, states


def _conditions(snapshots, starter, route, effect_cards, index):
    """``snapshots``: 이른 것부터(판정 → 캐치 → 콤보). 상태는 가장 이른 것, 카드 영역은 처음 보인 것."""
    snapshots = [item for item in snapshots if item]
    snapshot = snapshots[0] if snapshots else {}
    hp = snapshot.get('hp')
    fp = snapshot.get('fp')
    initial_hp = snapshot.get('initial_hp') or hp or 0
    cards, seen = [], set()
    for role, instance_id in [('route', step['instance_id']) for step in route if step['kind'] in ('catch', 'combo')] + [
        ('effect', instance_id) for instance_id in effect_cards
    ]:
        if not instance_id or instance_id in seen or (starter and instance_id == starter['instance_id']):
            continue
        seen.add(instance_id)
        zone = next((item['zones'][instance_id] for item in snapshots if instance_id in (item.get('zones') or {})), '')
        if zone in FIXED_ZONES or not zone:
            continue
        card = index.get(instance_id) or {}
        traits = _card_traits(card)
        cards.append({
            'code': card.get('code') or '', 'name': card.get('name') or instance_id,
            'role': role, 'zone': zone, 'zones': [zone],
            'match': 'name', 'traits': traits, 'rule': _default_rule(traits),
        })
    counters, states = _counter_items(snapshot.get('passive_state'), snapshot.get('counter_max'))
    return {
        'hp': _range(hp, 0, int(initial_hp or 0)),
        'fp': _range(fp, FP_FLOOR, FP_LIMIT),
        'starter': {'code': starter['code'], 'name': starter['name']} if starter else None,
        'cards': cards,
        'counters': counters,
        'states': states,
    }


def _range(value, low, high):
    """기록값과 막대 끝(``floor``~``limit``). 처음 조건은 막대 전체(최소~최대)다."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = max(low, 0)
    floor, limit = min(low, number), max(high, number)
    return {'value': number, 'min': floor, 'max': limit, 'limit': limit, 'floor': floor}


class _Battle:
    def __init__(self):
        self.readied = {}
        self.speeds = {}
        self.catch_snapshot = {}
        self.judged_snapshot = {}
        self.catch_steps = {'p1': [], 'p2': []}
        self.pending_effects = {'p1': [], 'p2': []}
        # 콤보가 시작되기 전에 상대에게 준 데미지: 판정(시동기)과 전부(효과 포함)
        self.hit_damage = {'p1': 0, 'p2': 0}
        self.dealt_damage = {'p1': 0, 'p2': 0}


def extract_combo_drafts(document, *, character_names=None):
    """판정 기록에서 끝난 콤보마다 루트 초안을 만든다(최근 것이 뒤)."""
    document = document or {}
    events = document.get('events') or []
    engine = ((document.get('state') or {}).get('engine') or {})
    snapshots = engine.get('research_snapshots') or {}
    index = _card_index(document)
    players = ((document.get('state') or {}).get('players') or {})
    drafts = []
    battle = _Battle()
    combo = None
    last_step = {}
    for event in events:
        kind = event.get('type')
        actor = event.get('actor')
        payload = event.get('payload') or {}
        _remember(index, payload)
        if kind == 'battle_revealed':
            battle = _Battle()
            for side in ('p1', 'p2'):
                card = payload.get(side) or {}
                _remember(index, card)
                if card.get('card_instance_id'):
                    battle.readied[side] = str(card['card_instance_id'])
        elif kind == 'battle_judged':
            for side, speed in (payload.get('speed') or {}).items():
                battle.speeds[side] = speed
            for side in ('p1', 'p2'):
                battle.judged_snapshot[side] = snapshots.get(f"{event.get('id')}:{side}")
            for side in ('p1', 'p2'):
                _remember(index, (payload.get('cards') or {}).get(side) or {})
        elif kind == 'catch_started' and actor in ('p1', 'p2'):
            battle.catch_snapshot.setdefault(actor, snapshots.get(event.get('id')))
        elif kind == 'card_moved' and payload.get('to_zone') == 'battle' and payload.get('reason') == 'catch':
            side = payload.get('to_player') or actor
            if side in ('p1', 'p2'):
                step = _step('catch', str(payload.get('card_instance_id') or ''), index)
                battle.catch_steps[side].append(step)
                last_step[side] = step
        elif kind == 'combo_started' and actor in ('p1', 'p2'):
            snapshot = snapshots.get(event.get('id'))
            combo = _start_combo(actor, snapshot, battle, index)
            last_step[actor] = combo['route'][-1] if combo['route'] else None
        elif combo is not None and actor == combo['side']:
            _record_combo_event(combo, kind, payload, index, last_step)
            if kind == 'combo_ended':
                draft = _finish_combo(combo, battle, index, players, character_names)
                if draft:
                    drafts.append(draft)
                combo = None
        elif kind == 'damage_dealt' and payload.get('target') in ('p1', 'p2'):
            side, amount = _other(payload['target']), _amount(payload)
            battle.dealt_damage[side] += amount
            if payload.get('source') == 'battle':
                battle.hit_damage[side] += amount
        elif kind == 'effect_resolved' and actor in ('p1', 'p2'):
            # 콤보 전(판정·캐치)의 효과와 선택: 콤보가 열리면 그 단계에 붙인다.
            battle.pending_effects[actor].append(('effect', _effect(payload)))
        elif kind == 'decision_resolved' and actor in ('p1', 'p2'):
            choice = _choice(payload)
            if choice:
                battle.pending_effects[actor].append(('choice', choice))
        elif kind == 'speed_fixed' and actor in ('p1', 'p2'):
            for step in battle.catch_steps.get(actor) or []:
                if step['instance_id'] == str(payload.get('card_instance_id') or ''):
                    step['speed'] = payload.get('speed')
                    step['speed_chosen'] = True
    for number, draft in enumerate(drafts, start=1):
        draft['number'] = number
    return drafts


def _amount(payload):
    try:
        return int(payload.get('amount') or 0)
    except (TypeError, ValueError):
        return 0


def _effect(payload):
    return {
        'instance_id': str(payload.get('card_instance_id') or ''),
        'code': str(payload.get('card_code') or ''),
        'name': str(payload.get('card_label') or ''),
        'ability_id': str(payload.get('ability_id') or ''),
        'label': str(payload.get('effect_label') or ''),
    }


def _choice(payload):
    options = [option for option in payload.get('selected_options') or [] if isinstance(option, dict)]
    selected = [
        str(option.get('label') or option.get('id') or '') for option in options
    ] or [str(value) for value in payload.get('selected') or []]
    # 발동 여부(optional_effect)는 효과가 발동했다는 것으로 충분하다.
    if not selected or payload.get('kind') in ('combo_first', 'combo_followup', 'optional_effect'):
        return None
    card_ids = [str(option['card_instance_id']) for option in options if option.get('card_instance_id')]
    return {
        'prompt': str(payload.get('prompt') or '')[:300], 'selected': selected[:10],
        # 카드를 고른 선택인지, 고른 카드(콤보를 마칠 때 루트와 견줘 ``free``를 정하고 지운다)
        'cards': bool(card_ids or any(option.get('card_code') for option in options)),
        'card_ids': card_ids, 'free': False,
    }


def _start_combo(side, snapshot, battle, index):
    battle_ids = list((snapshot or {}).get('battle') or [])
    starter_id = battle.readied.get(side)
    if starter_id and starter_id not in battle_ids:
        battle_ids.insert(0, starter_id)
    catch_by_id = {step['instance_id']: step for step in battle.catch_steps.get(side) or []}
    route = []
    for instance_id in battle_ids:
        if instance_id == starter_id:
            step = _step('starter', instance_id, index)
            step['speed'] = battle.speeds.get(side)
            step['damage'] = battle.hit_damage[side]
        else:
            step = catch_by_id.get(instance_id) or _step('catch', instance_id, index)
        route.append(step)
    # 배틀 존에 남지 않은 캐치 카드(캐치 뒤 다른 영역으로 간 카드)도 순서대로 넣는다.
    for step in battle.catch_steps.get(side) or []:
        if step not in route:
            route.append(step)
    combo = {
        'side': side,
        'snapshots': [battle.judged_snapshot.get(side), battle.catch_snapshot.get(side), snapshot],
        'route': route, 'starter': route[0] if route and route[0]['kind'] == 'starter' else None,
        'effect_cards': [], 'pending_speed': {}, 'damage': battle.dealt_damage[side],
    }
    last, waiting = None, []
    for kind, item in battle.pending_effects.get(side) or []:
        if kind == 'effect':
            last = _attach_effect(combo, item)
            last['choices'] += waiting
            waiting = []
        elif last is not None:
            last['choices'].append(item)
        else:
            waiting.append(item)
    if waiting and route:
        route[0]['choices'] += waiting
    return combo


def _attach_effect(combo, effect):
    """효과를 그 카드의 단계에 붙인다(루트 카드가 아니면 효과 단계를 끼운다). 붙인 단계를 돌려준다."""
    # 같은 카드를 다시 썼으면 가장 최근 사용 단계에 붙인다.
    step = next(
        (s for s in reversed(combo['route']) if s['instance_id'] == effect['instance_id'] and s['kind'] != 'effect'),
        None,
    )
    if step is not None:
        step['effects'].append({'label': effect['label'], 'ability_id': effect['ability_id']})
    else:
        step = {
            'kind': 'effect', 'instance_id': effect['instance_id'], 'code': effect['code'], 'name': effect['name'],
            'speed': None, 'speed_chosen': False, 'damage': None,
            'effects': [{'label': effect['label'], 'ability_id': effect['ability_id']}], 'choices': [],
        }
        combo['route'].append(step)
    if effect['instance_id'] and effect['instance_id'] not in combo['effect_cards']:
        combo['effect_cards'].append(effect['instance_id'])
    return step


def _record_combo_event(combo, kind, payload, index, last_step):
    side = combo['side']
    instance_id = str(payload.get('card_instance_id') or '')
    if kind == 'combo_first_selected' and instance_id:
        speed = payload.get('combo_speed')
        if speed is not None:
            combo['pending_speed'][instance_id] = (speed, False)
    elif kind == 'speed_fixed' and instance_id:
        combo['pending_speed'][instance_id] = (payload.get('speed'), True)
    elif kind == 'combo_card_used' and instance_id:
        # 사용할 때마다 새 단계다: 배틀 존의 카드를 다시 쓰는 효과(템포 드 두 등)는 같은 카드가 두 번 들어간다.
        step = _step('combo', instance_id, index)
        combo['route'].append(step)
        speed, chosen = combo['pending_speed'].pop(instance_id, (None, False))
        if speed is None:
            speed = (index.get(instance_id) or {}).get('frame')
        step['speed'] = speed
        step['speed_chosen'] = bool(chosen)
        step['damage'] = payload.get('damage')
        last_step[side] = step
    elif kind == 'effect_resolved':
        last_step[side] = _attach_effect(combo, _effect(payload))
    elif kind == 'decision_resolved' and last_step.get(side):
        choice = _choice(payload)
        if choice:
            last_step[side]['choices'].append(choice)
    elif kind == 'damage_dealt' and payload.get('target') == _other(side):
        combo['damage'] += _amount(payload)


def _finish_combo(combo, battle, index, players, character_names):
    if not any(step['kind'] == 'combo' for step in combo['route']):
        return None
    side = combo['side']
    player = players.get(side) or {}
    character = player.get('character') or {}
    name = str(character.get('name') or '')
    if character_names and character.get('id') is not None:
        name = character_names.get(int(character['id']), name)
    used = {step['instance_id'] for step in combo['route'] if step['kind'] != 'effect' and step['instance_id']}
    for step in combo['route']:
        for choice in step['choices']:
            # 고른 카드가 루트에 안 쓰이면 콤보와 상관없는 대상: AI가 그때 고르게 둔다.
            card_ids = choice.pop('card_ids', [])
            choice['free'] = bool(choice.get('cards')) and not any(card_id in used for card_id in card_ids)
    route = [{key: value for key, value in step.items() if key != 'instance_id'} for step in combo['route']]
    conditions = _conditions(combo['snapshots'], combo['starter'], combo['route'], combo['effect_cards'], index)
    return {
        'side': side,
        'character': {'id': character.get('id'), 'name': name},
        'route': route,
        'damage': combo['damage'],
        'conditions': conditions,
        'title': ' → '.join(step['name'] for step in route if step['kind'] != 'effect')[:NAME_LIMIT],
    }


# ---------------------------------------------------------------------------
# 저장할 때 검사


class ComboRouteError(ValueError):
    pass


def _int(value, *, low=0, high=None, allow_none=False):
    if value is None and allow_none:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ComboRouteError('숫자가 올바르지 않습니다.') from None
    if number < low or (high is not None and number > high):
        raise ComboRouteError('숫자 범위가 올바르지 않습니다.')
    return number


def _clean_range(raw, high, floor=0):
    raw = raw if isinstance(raw, dict) else {}
    low = _int(raw.get('min', floor), low=floor, high=high)
    top = _int(raw.get('max', high), low=floor, high=high)
    if top < low:
        raise ComboRouteError('최소가 최대보다 큽니다.')
    value = _int(raw.get('value', low), low=floor, high=max(high, 0))
    return {'value': value, 'min': low, 'max': top, 'limit': high, 'floor': floor}


def _text(value, limit):
    return str(value or '').strip()[:limit]


def clean_route(route):
    if not isinstance(route, list) or not route or len(route) > MAX_ROUTE_STEPS:
        raise ComboRouteError('콤보 루트가 비었거나 너무 깁니다.')
    cleaned = []
    for step in route:
        if not isinstance(step, dict) or step.get('kind') not in ROUTE_KINDS:
            raise ComboRouteError('콤보 루트 단계가 올바르지 않습니다.')
        speed = step.get('speed')
        cleaned.append({
            'kind': step['kind'],
            'code': _text(step.get('code'), 40),
            'name': _text(step.get('name'), 80),
            'speed': _int(speed, high=99) if speed is not None else None,
            'speed_chosen': bool(step.get('speed_chosen')),
            'damage': _int(step.get('damage'), high=99999) if step.get('damage') is not None else None,
            'effects': [
                {'label': _text(effect.get('label'), 300), 'ability_id': _text(effect.get('ability_id'), 80)}
                for effect in (step.get('effects') or [])[:12] if isinstance(effect, dict)
            ],
            'choices': [
                {
                    'prompt': _text(choice.get('prompt'), 300),
                    'selected': [_text(item, 80) for item in (choice.get('selected') or [])[:10]],
                    'cards': bool(choice.get('cards')),
                    'free': bool(choice.get('cards')) and bool(choice.get('free')),
                }
                for choice in (step.get('choices') or [])[:12] if isinstance(choice, dict)
            ],
        })
    if not any(step['kind'] == 'combo' for step in cleaned):
        raise ComboRouteError('콤보로 쓴 카드가 없습니다.')
    return cleaned


def clean_conditions(conditions):
    conditions = conditions if isinstance(conditions, dict) else {}
    hp = conditions.get('hp') if isinstance(conditions.get('hp'), dict) else {}
    hp_limit = _int(hp.get('limit', 5000), high=99999)
    fp = conditions.get('fp') if isinstance(conditions.get('fp'), dict) else {}
    # 기록값이 기본 막대 밖이면 막대가 늘어나 있다(초안 ``_range``).
    fp_limit = max(FP_LIMIT, _int(fp.get('limit', FP_LIMIT), low=-99, high=99))
    fp_floor = min(FP_FLOOR, _int(fp.get('floor', FP_FLOOR), low=-99, high=99))
    starter = conditions.get('starter') if isinstance(conditions.get('starter'), dict) else None
    cards = []
    for card in (conditions.get('cards') or [])[:MAX_CONDITION_ITEMS]:
        if not isinstance(card, dict):
            continue
        zones = [zone for zone in COMBO_ZONES if zone in (card.get('zones') or [])]
        enabled = card.get('enabled', True) is not False
        if enabled and not zones:
            raise ComboRouteError(f"카드 조건 「{_text(card.get('name'), 80)}」에 영역이 하나도 없습니다.")
        traits = _clean_traits(card.get('traits'))
        match = 'rule' if card.get('match') == 'rule' else 'name'
        rule = _clean_rule(card.get('rule')) if isinstance(card.get('rule'), dict) else _default_rule(traits)
        cards.append({
            'enabled': enabled,
            'code': _text(card.get('code'), 40), 'name': _text(card.get('name'), 80),
            'role': 'effect' if card.get('role') == 'effect' else 'route',
            'zone': card.get('zone') if card.get('zone') in COMBO_ZONES else (zones or [''])[0], 'zones': zones,
            'match': match, 'traits': traits, 'rule': rule, 'rule_text': describe_rule(rule),
        })
    counters = []
    for counter in (conditions.get('counters') or [])[:MAX_CONDITION_ITEMS]:
        if not isinstance(counter, dict):
            continue
        limit = _int(counter.get('limit'), low=1, high=COUNT_LIMIT, allow_none=True)
        low = _int(counter.get('min', 0), high=limit or COUNT_LIMIT)
        top = _int(counter.get('max'), high=limit or COUNT_LIMIT, allow_none=True)
        if limit is not None and top is None:
            top = limit  # 최대치가 있는 카운터는 무한이 없다
        if top is not None and top < low:
            raise ComboRouteError(f"「{_text(counter.get('label'), 60)}」 최소가 최대보다 큽니다.")
        counters.append({
            'key': _text(counter.get('key'), 60), 'label': _text(counter.get('label'), 60),
            'kind': 'token' if counter.get('kind') == 'token' else 'counter',
            'value': _int(counter.get('value', 0), high=999), 'min': low, 'max': top, 'limit': limit,
            'enabled': counter.get('enabled', True) is not False,
        })
    states = []
    for state in (conditions.get('states') or [])[:MAX_CONDITION_ITEMS]:
        if not isinstance(state, dict):
            continue
        require = state.get('require') if state.get('require') in STATE_REQUIRE else 'any'
        states.append({
            'key': _text(state.get('key'), 60), 'label': _text(state.get('label'), 60),
            'value': bool(state.get('value')), 'require': require,
        })
    return {
        'hp': _clean_range(hp, hp_limit),
        'fp': _clean_range(fp, fp_limit, fp_floor),
        'starter': {'code': _text(starter.get('code'), 40), 'name': _text(starter.get('name'), 80)} if starter else None,
        'cards': cards,
        'counters': counters,
        'states': states,
    }


def _clean_traits(raw):
    raw = raw if isinstance(raw, dict) else {}
    speed = raw.get('speed')
    return {
        'speed': _int(speed, high=99) if speed is not None else None,
        'positions': [pos for pos in POSITIONS if pos in (raw.get('positions') or [])],
        'type': raw.get('type') if raw.get('type') in CARD_TYPES else '',
        'keywords': [_text(word, 40) for word in (raw.get('keywords') or [])[:MAX_KEYWORDS] if _text(word, 40)],
    }


def _clean_rule(raw):
    low = _int(raw.get('speed_min'), high=SPEED_LIMIT, allow_none=True)
    top = _int(raw.get('speed_max'), high=SPEED_LIMIT, allow_none=True)
    if low is not None and top is not None and top < low:
        raise ComboRouteError('카드 조건의 최소 속도가 최대보다 큽니다.')
    return {
        'speed_min': low, 'speed_max': top,
        'positions': [pos for pos in POSITIONS if pos in (raw.get('positions') or [])],
        'types': [kind for kind in CARD_TYPES if kind in (raw.get('types') or [])],
        'keywords': [_text(word, 40) for word in (raw.get('keywords') or [])[:MAX_KEYWORDS] if _text(word, 40)],
    }


def merge_route_flags(stored, incoming):
    """저장한 루트를 고칠 때는 단계는 그대로 두고 선택의 ``free``(AI가 고름)만 바꾼다."""
    route = copy.deepcopy(stored or [])
    incoming = incoming if isinstance(incoming, list) else []
    for step, new_step in zip(route, incoming):
        if not isinstance(new_step, dict):
            continue
        for choice, new_choice in zip(step.get('choices') or [], new_step.get('choices') or []):
            if isinstance(new_choice, dict) and choice.get('cards'):
                choice['free'] = bool(new_choice.get('free'))
    return route


def clean_submission(body):
    """저장 요청 본문을 검사해 모델 필드로 바꾼다."""
    name = _text(body.get('name'), NAME_LIMIT)
    if not name:
        raise ComboRouteError('콤보 이름을 적어 주세요.')
    character = body.get('character') if isinstance(body.get('character'), dict) else {}
    try:
        character_id = int(character.get('id'))
    except (TypeError, ValueError):
        raise ComboRouteError('캐릭터가 올바르지 않습니다.') from None
    visibility = body.get('visibility') if body.get('visibility') in VISIBILITY_CHOICES else 'public'
    return {
        'name': name,
        'note': _text(body.get('note'), NOTE_LIMIT),
        'character_id': character_id,
        'character_name': _text(character.get('name'), 40),
        'route': clean_route(body.get('route')),
        'conditions': clean_conditions(body.get('conditions')),
        'damage': _int(body.get('damage') or 0, high=99999),
        'is_public': visibility == 'public',
    }


def route_damages(routes):
    """루트 id → (시동기를 포함한 데미지, 어림값인지).

    예전에 저장한 루트는 콤보 데미지만 있고 시동기 단계에 데미지가 없다. 그때의 판정 데미지는 알 수 없으므로
    시동기 카드에 적힌 데미지를 더하고 어림값으로 표시한다.
    """
    from card.models import Card

    missing = {}
    for route in routes:
        starter = next((step for step in route.route or [] if step.get('kind') == 'starter'), None)
        if starter and starter.get('damage') is None:
            missing[route.id] = starter.get('code')
    printed = dict(Card.objects.filter(code__in=set(missing.values())).values_list('code', 'damage')) if missing else {}
    return {
        route.id: (route.damage + (printed.get(missing.get(route.id)) or 0), route.id in missing) for route in routes
    }


def route_row(route, user=None, damages=None):
    damage, estimated = (damages or route_damages([route]))[route.id]
    owner = bool(user and getattr(user, 'is_authenticated', False) and route.author_id == user.id)
    return {
        'id': route.id,
        'name': route.name,
        'note': route.note,
        'character': {'id': route.character_id, 'name': route.character_name},
        'route': copy.deepcopy(route.route),
        'conditions': copy.deepcopy(route.conditions),
        'damage': damage,
        'damage_estimated': estimated,
        'visibility': 'public' if route.is_public else 'private',
        'author': getattr(route.author, 'username', '') if route.author_id else '',
        'release_version': route.release_version,
        'created_at': route.created_at.isoformat() if route.created_at else None,
        'updated_at': route.updated_at.isoformat() if route.updated_at else None,
        'can_edit': owner or bool(user and getattr(user, 'is_staff', False)),
    }
