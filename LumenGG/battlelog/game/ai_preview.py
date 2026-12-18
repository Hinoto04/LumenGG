"""Base-stat battle preview for the AI, using only role-filtered observations.

This mirrors the core of ``AutomaticGameEngine._resolve_battle_judgment``
(speed after FP, position keywords, guard/dodge/clash) plus the common
judgment-changing effects of annotated cards (``ai_judge``); other card
effects, continuous rules and rule blocks are ignored. It is a heuristic for
choosing cards, never a judgment: the engine still decides every battle.
"""

import math

from .ai_judge import before_judgment, judgment_allowed
from .engine import _guard_result, _is_attack, _is_defense, _is_special, _special_result

DAMAGING = {'hit', 'counter'}
# FP 1점의 가치(배틀 1회 승패를 1로 볼 때). FP는 다음 배틀 속도와 캐치 기회로 이어진다.
FP_VALUE_SCALE = 6.0


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _speed(card, fp):
    return max(1.0, _number(card.get('frame'), 99.0) - _number(fp))


def preview_battle(mine, theirs, *, my_fp=0, their_fp=0):
    """Return ``(my_result, their_result)`` for two readied cards.

    Cards annotated by ``ai_judge.annotate_judge`` also apply their common
    judgment-changing effects: before-judgment speed/FP gains, judgment
    restrictions (``defense_rules``) and judgment prevention.
    """
    mine, theirs, my_fp, their_fp = _before_judgment(mine, theirs, my_fp, their_fp)
    if _is_defense(mine) and _is_defense(theirs):
        return 'none', 'none'
    if _is_attack(mine) and _is_defense(theirs):
        return _attack_vs_defense(mine, theirs)
    if _is_defense(mine) and _is_attack(theirs):
        theirs_result, mine_result = _attack_vs_defense(theirs, mine)
        return mine_result, theirs_result
    if not (_is_attack(mine) and _is_attack(theirs)):
        return 'none', 'none'
    r1 = _special_result(mine, theirs.get('pos'), theirs.get('frame'))
    r2 = _special_result(theirs, mine.get('pos'), mine.get('frame'))
    if not r1 and judgment_allowed(mine, theirs, 'clash', grant_only=True):
        r1 = 'clash'
    if not r2 and judgment_allowed(theirs, mine, 'clash', grant_only=True):
        r2 = 'clash'
    if r1 and not judgment_allowed(mine, theirs, r1):
        r1 = ''
    if r2 and not judgment_allowed(theirs, mine, r2):
        r2 = ''
    if r1 == 'dodge' and r2 == 'dodge':
        return 'dodge', 'dodge'
    if r1 == 'dodge':
        return 'counter', 'countered'
    if r2 == 'dodge':
        return 'countered', 'counter'
    final = (_speed(mine, my_fp), _speed(theirs, their_fp))
    if final[0] == final[1]:
        return 'hit', 'hit'
    # 공격 상쇄는 FP까지 반영한 판정 속도가 상대보다 느릴 때만 일어난다(7.5.4).
    if (final[0] > final[1] and r1 == 'clash') or (final[1] > final[0] and r2 == 'clash'):
        return 'clash', 'clash'
    if final[0] < final[1]:
        return 'counter', 'countered'
    return 'countered', 'counter'


def _before_judgment(mine, theirs, my_fp, their_fp):
    """판정 전 효과(``ai_judge``): 두 카드 모두 공개 직후의 상대 카드를 보고 동시에 적용한다."""
    if not ((mine or {}).get('judge') or (theirs or {}).get('judge')):
        return mine, theirs, my_fp, their_fp
    my_frame, my_gain = before_judgment(mine, theirs)
    their_frame, their_gain = before_judgment(theirs, mine)
    if my_frame and mine.get('frame') is not None:
        mine = {**mine, 'frame': max(1.0, _number(mine.get('frame')) + my_frame)}
    if their_frame and theirs.get('frame') is not None:
        theirs = {**theirs, 'frame': max(1.0, _number(theirs.get('frame')) + their_frame)}
    return mine, theirs, _number(my_fp) + my_gain, _number(their_fp) + their_gain


def _attack_vs_defense(attack, defense):
    result = _guard_result(defense, attack.get('pos'))
    if result in {'dodge', 'clash'} and not judgment_allowed(defense, attack, result):
        result = 'hit'
    if result == 'guard' and (attack.get('unguardable') or not judgment_allowed(defense, attack, 'guard')):
        # "상대는 이 기술을 방어할 수 없다": 방어는 막히고 회피·상쇄는 그대로다(엔진의 규칙 차단과 같다).
        result = 'hit'
    if result == 'dodge':
        return 'opponent_dodge', 'dodge'
    if result == 'guard':
        return 'guarded', 'guard'
    if result == 'clash':
        return 'clash', 'clash'
    return 'hit', 'failed_defense'


def is_loss(mine, theirs, *, my_fp=0, their_fp=0):
    """I take damage and deal none, or we trade hits and only they get a Combo judgment."""
    mine_result, theirs_result = preview_battle(mine, theirs, my_fp=my_fp, their_fp=their_fp)
    if theirs_result not in DAMAGING:
        return False
    if mine_result not in DAMAGING:
        return True
    # 동시 히트라도 상대만 콤보 판정이면 상대는 콤보로 크게 넣고 나는 1장만 맞힌다.
    return _starts_combo(theirs, theirs_result) and not _starts_combo(mine, mine_result)


def answers(mine, theirs, *, my_fp=0, their_fp=0):
    """``mine`` is a usable answer to ``theirs``: it does not lose to it."""
    return not is_loss(mine, theirs, my_fp=my_fp, their_fp=their_fp)


def is_ready_candidate(card):
    """Cards a player could plausibly ready (ignores costs and effects)."""
    return (
        isinstance(card, dict)
        and not card.get('hidden')
        and not _is_special(card)
        and (_is_attack(card) or _is_defense(card))
    )


def _players(observation, role):
    players = ((observation.get('state') or {}).get('players') or {})
    rival_role = 'p2' if role == 'p1' else 'p1'
    return players.get(role) or {}, players.get(rival_role) or {}


def _zone(player, zone):
    return list(((player.get('zones') or {}).get(zone)) or [])


def _remembered(observation):
    memory = observation.get('memory') or {}
    return [
        {**card, 'hidden': False, 'remembered': True}
        for card in memory.get('rival_hand') or [] if isinstance(card, dict)
    ]


def rival_hand_view(observation, role):
    """``(known_cards, unknown_count)`` of the opponent's hand.

    Known cards are the visible ones plus those the AI remembers (``memory``
    from ``engine.observe(include_memory=True)``).
    """
    _own, rival = _players(observation, role)
    hand = [card for card in _zone(rival, 'hand') if isinstance(card, dict)]
    visible = [card for card in hand if not card.get('hidden')]
    hidden = len(hand) - len(visible)
    remembered = _remembered(observation)[:hidden]
    return visible + remembered, hidden - len(remembered)


def rival_ready_options(observation, role):
    """Cards the opponent may ready, or ``None`` when any of them is unknown.

    A face-down card already in the opponent's battle zone, or any hand card
    that is neither visible nor remembered, makes the set unknown.
    """
    _own, rival = _players(observation, role)
    battle = [card for card in _zone(rival, 'battle') if isinstance(card, dict)]
    if battle:
        options, coverage = rival_option_view(observation, role)
        return options if coverage >= 1 else None
    known, unknown = rival_hand_view(observation, role)
    if unknown:
        return None
    return [card for card in known if is_ready_candidate(card)]


def rival_option_view(observation, role):
    """``(visible_options, coverage)`` for the opponent's next Ready.

    ``coverage`` is the share of the opponent's possible cards that is
    visible: 1 when the whole hand is known, 0 when nothing is (or when a
    face-down card is already readied, since it may be any former card).
    """
    _own, rival = _players(observation, role)
    battle = [card for card in _zone(rival, 'battle') if isinstance(card, dict)]
    if battle:
        visible = [card for card in battle if not card.get('hidden')]
        if len(visible) == len(battle):
            known = [card for card in visible if is_ready_candidate(card)]
            return (known, 1.0) if known else ([], 0.0)
        # 뒷면 레디: 무엇을 냈는지는 모르고, 레디 전 손패(후보 묶음) 중 하나라는 것만 안다.
        pool = [
            {**card, 'hidden': False, 'remembered': True}
            for card in (observation.get('memory') or {}).get('rival_ready_pool') or []
        ]
        known = [card for card in pool if is_ready_candidate(card)]
        return (known, 1.0) if known else ([], 0.0)
    known, unknown = rival_hand_view(observation, role)
    visible = [card for card in known if is_ready_candidate(card)]
    if not visible:
        return [], 0.0
    return visible, len(visible) / (len(visible) + unknown)


def _fp_gain(card, result):
    field = {'hit': 'hit', 'counter': 'counter', 'guarded': 'guard', 'clash': 'hit'}.get(result)
    if not field:
        return 0.0
    text = str(card.get(field) or '').strip()
    if text.lstrip('+-').isdigit():
        return float(text)
    return 0.0


def catch_after(my_fp, their_fp):
    """``('mine'|'theirs', max_speed)`` when the post-judgment FP opens a Catch (8.6), else ``None``."""
    if my_fp > 0 and their_fp == 0:
        return 'mine', my_fp
    if my_fp == 0 and their_fp < 0:
        return 'mine', -their_fp
    if their_fp > 0 and my_fp == 0:
        return 'theirs', their_fp
    if their_fp == 0 and my_fp < 0:
        return 'theirs', -my_fp
    return None


def _starts_combo(card, result):
    return result in DAMAGING and str(card.get(result) or '').strip() == '콤보'


# 상대가 이 판정 결과를 받으면 판정에서 진 것이다(내 공격이 카운터·히트했거나 내 가드에 막혔다).
RIVAL_LOST = {'countered', 'failed_defense', 'guarded'}
# 판정 FP로 열린 캐치가 이 속도 이상일 때 콤보 시동 캐치로 본다.
COMBO_CATCH_SPEED = 8.0


def rival_combo_threat(observation, role):
    """Why the opponent can really start a Combo out of this battle, or ``None``.

    Looks at the two face-up battle cards before the judgment:

    * ``combo_hit``: the opponent's card is predicted to hit/counter with a Combo
      judgment (not when I win the judgment);
    * ``catch_combo``: the judgment FP opens a Catch of speed 8+ for the opponent
      (a simultaneous hit opens none). When their whole hand is known it must
      also hold a Combo starter fast enough for it;
    * ``effect_combo``: their battle card, or a Lumen/passive card of theirs,
      starts a Combo or grants a Catch by its effect, and they do not lose the
      judgment. Needs ``observation['effect_combo_codes']`` (``annotate_effect_codes``).
    """
    own, rival = _players(observation, role)
    theirs = next((card for card in _zone(rival, 'battle') if isinstance(card, dict) and not card.get('hidden')), None)
    if theirs is None:
        return None
    effect_codes = observation.get('effect_combo_codes') or {}
    starters = set(effect_codes.get('start_combo') or [])
    catchers = set(effect_codes.get('grant_catch') or [])
    mine = next((card for card in _zone(own, 'battle') if isinstance(card, dict)), None)
    theirs_result = None
    if mine is not None and is_ready_candidate(mine) and is_ready_candidate(theirs):
        my_fp, their_fp = fp_values(observation, role)
        mine_result, theirs_result = preview_battle(mine, theirs, my_fp=my_fp, their_fp=their_fp)
        if _starts_combo(theirs, theirs_result):
            return 'combo_hit'
        catch = catch_after(_fp_gain(mine, mine_result), _fp_gain(theirs, theirs_result))
        if catch and catch[0] == 'theirs' and catch[1] >= COMBO_CATCH_SPEED:
            known, unknown = rival_hand_view(observation, role)
            if unknown or any(
                _is_attack(card) and _number(card.get('frame'), 99.0) <= catch[1] and _starts_combo(card, 'hit')
                for card in known
            ):
                return 'catch_combo'
    if theirs_result in RIVAL_LOST:
        return None
    if theirs.get('code') in starters | catchers:
        return 'effect_combo'
    passive = [*_zone(rival, 'lumen'), *_zone(rival, 'passive')]
    if any(isinstance(card, dict) and card.get('code') in starters for card in passive):
        return 'effect_combo'
    return None


def battle_value(mine, theirs, *, my_fp=0, their_fp=0):
    """Score one predicted battle for me, about -2..+2.

    +1 when I deal damage, -1 when I take it, plus the FP swing / 6 (a guard
    against a -6 attack is worth +1) and ±0.5 when a judgment starts a Combo.
    """
    mine_result, theirs_result = preview_battle(mine, theirs, my_fp=my_fp, their_fp=their_fp)
    value = 0.0
    if mine_result in DAMAGING:
        value += 1.0
        if str(mine.get(mine_result) or '') == '콤보':
            value += 0.5
    if theirs_result in DAMAGING:
        value -= 1.0
        if str(theirs.get(theirs_result) or '') == '콤보':
            value -= 0.5
    value += (_fp_gain(mine, mine_result) - _fp_gain(theirs, theirs_result)) / FP_VALUE_SCALE
    return value


def battle_outlook(observation, role, card, *, rival_likelihood=None, temperature=2.0):
    """``(expected_value, coverage)`` of readying ``card``.

    The opponent's known options are weighted by
    ``softmax(rival_likelihood(card) / temperature)`` — how likely they are
    to ready each one — or uniformly without a likelihood. ``coverage`` is the
    known share of the opponent's hand (0 = no prediction).
    """
    options, coverage = rival_option_view(observation, role)
    if not options or not coverage or not is_ready_candidate(card):
        return 0.0, 0.0
    my_fp, their_fp = fp_values(observation, role)
    if rival_likelihood is None:
        weights = [1.0] * len(options)
    else:
        scores = [rival_likelihood(other) for other in options]
        top = max(scores)
        weights = [math.exp((score - top) / temperature) for score in scores]
    total = sum(weights)
    value = sum(
        weight * battle_value(card, other, my_fp=my_fp, their_fp=their_fp)
        for weight, other in zip(weights, options)
    ) / total
    return value, coverage


def expected_battle_value(observation, role, card, **kwargs):
    """``battle_outlook`` value scaled by coverage."""
    value, coverage = battle_outlook(observation, role, card, **kwargs)
    return value * coverage


def known_rival_threats(observation, role, *, scope='hand'):
    """Visible opponent cards to prepare answers for (as ``threat_card`` sees them)."""
    _own, rival = _players(observation, role)
    zones = ['battle', 'hand'] + (['list'] if scope == 'hand_and_list' else [])
    threats = []
    seen = set()
    for zone in zones:
        cards = rival_hand_view(observation, role)[0] if zone == 'hand' else _zone(rival, zone)
        for card in cards:
            key = card.get('instance_id') or id(card)
            if is_ready_candidate(card) and key not in seen:
                seen.add(key)
                threat = threat_card(observation, rival, card)
                if threat is not None:
                    threats.append(threat)
    return threats


def _hints(observation):
    return observation.get('effect_combo_codes') or {}


def threat_card(observation, owner, card):
    """``card`` as a threat: ``None`` when its use condition fails, sped up by its own speed effect.

    Uses the ruleset hints (``ai_decisions.annotate_effect_codes``): a card that
    needs a counter (Pain Prison needs 「은연」 hidden_bond) is no threat
    without it; a card that can speed itself up before judgment (Pain Prison
    "8 faster" unless its owner leads in FP) is judged at that speed, since a
    guard plan must hold in the worst case.
    """
    hints = _hints(observation)
    code = card.get('code')
    counter = (hints.get('play_counter') or {}).get(code)
    if counter:
        entry = ((owner or {}).get('passive_state') or {}).get(counter) or {}
        count = entry.get('count') if isinstance(entry, dict) else entry
        if _number(count) < 1:
            return None
    boost = _number((hints.get('speed_boost') or {}).get(code))
    if boost < 0 and card.get('frame') not in (None, ''):
        card = {**card, 'frame': max(1.0, _number(card.get('frame'), 99.0) + boost)}
    return card


POSITION_FIELDS = {'상단': 'g_top', '중단': 'g_mid', '하단': 'g_bot'}


def without_judgment(defense, attack):
    """``defense`` with no judgment at ``attack``'s position (its unpaid costed judgment fails)."""
    field = POSITION_FIELDS.get(attack.get('pos'))
    return {**defense, field: None} if field else defense


def _cost_card_matches(card, where, attack):
    for key, value in (where or {}).items():
        if key == 'is_technique':
            if bool(value) != (_is_attack(card) or _is_defense(card)):
                return False
        elif key == 'pos':
            if card.get('pos') != attack.get('pos'):
                return False
        elif key == 'frame_gte':
            if _number(card.get('frame'), -1.0) < _number(attack.get('frame'), 99.0):
                return False
        # 그 밖의 조건은 알 수 없으므로 치를 수 있다고 본다.
    return True


def defense_cost_blocked(observation, defense, attack, hand):
    """``defense`` would judge ``attack`` with a costed judgment that no other ``hand`` card can pay.

    Charging Barrier clashes only by discarding a hand technique of the
    attack's position; without one the clash fails and the attack hits.
    """
    costs = (_hints(observation).get('defense_costs') or {}).get(defense.get('code'))
    if not costs or not _is_defense(defense) or not _is_attack(attack):
        return False
    judgment = _guard_result(defense, attack.get('pos'))
    payers = [card for card in hand if isinstance(card, dict) and card is not defense
              and card.get('instance_id') != defense.get('instance_id')]
    for rule in costs:
        if rule.get('judgment') == judgment:
            return not any(_cost_card_matches(card, rule.get('where'), attack) for card in payers)
    return False


def fp_values(observation, role):
    own, rival = _players(observation, role)
    return _number(own.get('fp')), _number(rival.get('fp'))


def own_card(observation, role, instance_id):
    own, _rival = _players(observation, role)
    for cards in (own.get('zones') or {}).values():
        for card in cards or []:
            if isinstance(card, dict) and card.get('instance_id') == instance_id:
                return card
    return None


def certain_loss(observation, role, card):
    """Every card the opponent can ready beats ``card`` (base stats).

    False whenever the opponent's options are not fully visible or empty.
    """
    options = rival_ready_options(observation, role)
    if not options:
        return False
    my_fp, their_fp = fp_values(observation, role)
    return all(is_loss(card, other, my_fp=my_fp, their_fp=their_fp) for other in options)


def rival_get_pending(observation, role):
    """겟 페이즈에서 상대의 겟이 아직 남았다(내가 우선권이라 먼저 고른다)."""
    state = observation.get('state') or {}
    return state.get('phase') == 'get' and state.get('priority_player') == role


def next_ready_threats(observation, role):
    """``[(card, source)]``: 다음 레디에 상대가 낼 수 있는 카드(``source``는 ``'hand'``·``'list'``).

    상대 손패는 공개·기억한 카드만 본다. 상대의 겟이 아직 남았으면 리스트 카드도 한 장 더해질 수
    있으므로 넣는다. 사용 조건이 안 되는 카드는 빼고, 효과로 빨라지는 카드는 빨라진 속도로 본다.
    """
    _own, rival = _players(observation, role)
    pools = [('hand', rival_hand_view(observation, role)[0])]
    if rival_get_pending(observation, role):
        pools.append(('list', _zone(rival, 'list')))
    threats, seen = [], set()
    for source, cards in pools:
        for card in cards:
            if not is_ready_candidate(card):
                continue
            key = card.get('instance_id') or id(card)
            if key in seen:
                continue
            seen.add(key)
            threat = threat_card(observation, rival, card)
            if threat is not None:
                threats.append((threat, source))
    return threats


def hand_holes(observation, role, hand, threats):
    """``threats`` 중 ``hand``의 어떤 카드로도 받지 못하는 것(지금 FP 기준).

    불리 프레임(상대 FP 우위)에서는 내 공격이 상대의 빠른 공격에 지므로, 그 위치를 막는 가드·회피가
    손에 없으면 상대는 그 카드 하나로 반드시 이긴다. 내 카드도 사용 조건이 안 되면 없는 것으로 보고,
    치를 수 없는 수비 비용(차징 배리어)은 판정이 실패한 것으로 본다.
    """
    own, _rival = _players(observation, role)
    my_fp, their_fp = fp_values(observation, role)
    ready = [threat_card(observation, own, card) for card in hand if is_ready_candidate(card)]
    ready = [card for card in ready if card is not None]
    return [
        (threat, source) for threat, source in threats
        if not any(
            answers(card, threat, my_fp=my_fp, their_fp=their_fp)
            and not defense_cost_blocked(observation, card, threat, hand)
            for card in ready
        )
    ]


def hole_key(holes):
    """구멍의 크기: 상대 손패에 있는 카드가 먼저, 리스트(겟해야 쓰는) 카드가 다음."""
    return (
        sum(1 for _threat, source in holes if source == 'hand'),
        sum(1 for _threat, source in holes if source != 'hand'),
    )


def minimum_answer_cards(observation, role, candidates, *, scope='hand', max_size=3, rival_fp_lead=None):
    """Smallest sets of ``candidates`` that answer every unanswered threat.

    Threats already answered by a card in the AI's hand are skipped. Returns
    ``(threats_left, covers)`` where ``covers`` lists every minimum-size set
    of candidate instance ids (empty when nothing is needed or possible).

    ``rival_fp_lead`` judges the threats as if the opponent led by that much
    FP (my FP 0) instead of the current FP: a hand of fast attacks answers
    everything at even FP but nothing once the opponent has the frame
    advantage, when only a guard that covers the attack's position works.
    """
    threats = known_rival_threats(observation, role, scope=scope)
    if not threats:
        return [], []
    own, _rival = _players(observation, role)
    my_fp, their_fp = fp_values(observation, role)
    if rival_fp_lead is not None:
        my_fp, their_fp = 0.0, max(0.0, _number(rival_fp_lead))
    full_hand = [card for card in _zone(own, 'hand') if isinstance(card, dict)]
    hand = [card for card in full_hand if is_ready_candidate(card)]

    def answered(card, threat):
        return (
            answers(card, threat, my_fp=my_fp, their_fp=their_fp)
            and not defense_cost_blocked(observation, card, threat, full_hand)
        )

    open_threats = [threat for threat in threats if not any(answered(card, threat) for card in hand)]
    if not open_threats:
        return [], []
    answer_sets = {
        card['instance_id']: {
            index for index, threat in enumerate(open_threats)
            if answered(card, threat)
        }
        for card in candidates if card.get('instance_id')
    }
    answer_sets = {key: value for key, value in answer_sets.items() if value}
    reachable = set().union(*answer_sets.values()) if answer_sets else set()
    if not reachable:
        return open_threats, []
    keys = sorted(answer_sets)
    from itertools import combinations
    for size in range(1, max_size + 1):
        covers = [
            set(combo) for combo in combinations(keys, size)
            if set().union(*(answer_sets[key] for key in combo)) >= reachable
        ]
        if covers:
            return open_threats, covers
    # Too many threats for an exact search: greedy cover.
    chosen, covered = set(), set()
    while covered < reachable:
        best = max(keys, key=lambda key: (len(answer_sets[key] - covered), key))
        chosen.add(best)
        covered |= answer_sets[best]
    return open_threats, [chosen]
