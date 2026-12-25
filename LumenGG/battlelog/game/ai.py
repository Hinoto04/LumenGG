"""Deterministic policies that consume only the public engine contract."""

import hashlib
import math
import random
from dataclasses import dataclass

from .ai_decisions import common_defaults_enabled, decide
from .ai_hand import HandValue, hand_cards, is_defense_card
from .ai_matrix import SCORE_PER_VALUE, choose_ready, own_recent_weights, vary_own_pattern
from .ai_preview import (
    _number, battle_outlook, certain_loss, fp_values, hand_holes, hole_key, minimum_answer_cards, next_ready_threats,
    own_card,
)
from .ai_profile import (
    counter_settings, hand_settings, profile_bonus, profile_weights, ready_settings, safety_settings,
)
from .engine import _is_attack, _is_defense


DEFAULT_POLICY_VERSION = 'linear-selfplay-v1.4.0'
DEFAULT_POLICY_WEIGHTS = {
    'bias': 0.0,
    'pass_phase': 0.025854,
    'ready_card': 1.253191,
    'declare_no_response': 0.2,
    'select_get_card': 1.574042,
    'select_ultimate': 2.140599,
    'submit_decision': 0.790517,
    'play_combo_card': 1.599315,
    'play_combo_pair': 1.619503,
    'play_combo_sequence': 1.629503,
    'select_combo_first': 1.619503,
    'select_combo_followup': 1.629503,
    'cancel_combo_first': -0.5,
    'end_combo': -0.385528,
    'play_catch_card': 1.765078,
    'decline_catch': -0.135896,
    'resume_clock': 5.0,
    'answer_rewind': 0.0,
    'request_rewind': -50.0,
    'pause_clock': -50.0,
    'concede': -1000.0,
    'card_damage': 0.212984,
    'card_speed': 1.106311,
    'card_attack': 1.09275,
    'card_defense': 0.210831,
    'zero_damage_attack': -12.0,
    'low_hp_defense': 1.005251,
    'hp_advantage_attack': 0.318104,
}

# Heuristic features that self-play training does not tune. Policies stored
# before a feature existed fall back to these values; deck profiles may
# override them through ``[weights]``.
HEURISTIC_WEIGHTS = {
    # Expected result of a Ready card against the opponent's known cards,
    # weighted by how likely the opponent readies each one
    # (ai_preview.battle_outlook, about -2..+2), times coverage.
    'battle_preview': 6.0,
    # How much a full prediction replaces the stat proxies (speed, damage,
    # attack/defense): proxies are scaled by 1 - preview_trust * coverage.
    'preview_trust': 0.7,
    # A catch with a card whose hit judgment is a Combo opens Combo Time
    # (8.7.2): worth far more than the catch damage when the hand holds
    # follow-up attacks (``catch_combo`` feature).
    'catch_combo': 6.0,
    # A Ready attack whose hit (1) or only counter (0.5) judgment is a Combo,
    # when another attack in hand can follow (``combo_starter`` feature).
    # Starters are slow (speed 8~13), so ``card_speed`` alone ranks them last:
    # in human games (2026-12) the AI fetched them as often as people did but
    # readied them far less (Root's Charging Smash 2.9% vs 8.8%), and opened
    # combos 0.36 times a game against people's 1.05.
    'combo_starter': 3.0,
}
# Stat features that only stand in for "this card wins the battle".
PROXY_FEATURES = (
    'card_damage', 'card_speed', 'card_attack', 'card_defense',
    'zero_damage_attack', 'low_hp_defense', 'hp_advantage_attack',
)

AUTONOMOUS_ACTION_EXCLUSIONS = {'request_rewind', 'pause_clock', 'concede'}

# Actions that put a specific card on the table. Only these are sampled; the
# progress/system buttons (pass, resume clock, decline ...) stay argmax so the
# AI never randomly skips a phase or stalls the clock.
CARD_ACTION_TYPES = {
    'ready_card', 'select_get_card', 'select_ultimate', 'play_catch_card',
    'play_combo_card', 'play_combo_pair', 'play_combo_sequence',
    'select_combo_first', 'select_combo_followup',
}
# Shortlist: at most SHORTLIST_SIZE card actions whose score is within
# SHORTLIST_MARGIN of the best card. One of them is drawn with softmax
# weights exp((score - best) / SAMPLING_TEMPERATURE).
SHORTLIST_SIZE = 3
SHORTLIST_MARGIN = 2.5
SAMPLING_TEMPERATURE = 0.75


@dataclass(frozen=True)
class AIDecision:
    action: dict
    selections: dict
    score: float
    # How a Ready card was chosen (matrix game details), for logs/tests.
    details: dict | None = None
    # 견준 선택지와 확률(ai_thought). 리플레이에서 보여 준다.
    thought: dict | None = None


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _cards(action):
    values = []
    if isinstance(action.get('card'), dict):
        values.append(action['card'])
    values.extend(item for item in action.get('cards') or [] if isinstance(item, dict))
    return values


def action_features(observation, role, action, *, outlook=None):
    """Return compact numeric features without reading hidden engine state.

    ``outlook``: ``(expected_value, coverage)`` of a Ready card from
    ``ai_preview.battle_outlook``; ``score_action`` supplies it.
    """
    state = observation.get('state') or {}
    players = state.get('players') or {}
    own = players.get(role) or {}
    opponent_role = 'p2' if role == 'p1' else 'p1'
    rival = players.get(opponent_role) or {}
    own_hp = _number(own.get('hp'))
    rival_hp = _number(rival.get('hp'))
    cards = _cards(action)
    damage = max((_number(card.get('damage')) for card in cards), default=0.0)
    frames = [_number(card.get('frame'), 20.0) for card in cards if card.get('frame') is not None]
    speed = max(0.0, 12.0 - min(frames, default=12.0))
    card_types = {str(card.get('type') or '') for card in cards}
    value, coverage = outlook or (0.0, 0.0)
    features = {
        'bias': 1.0,
        str(action.get('type') or ''): 1.0,
        'card_damage': damage / 100.0,
        'card_speed': speed,
        'card_attack': 1.0 if any('공격' in value for value in card_types) else 0.0,
        'card_defense': 1.0 if any('수비' in value for value in card_types) else 0.0,
        'zero_damage_attack': (
            1.0
            if any('공격' in value for value in card_types) and damage <= 0
            else 0.0
        ),
        'low_hp_defense': (
            1.0 if own_hp > 0 and own_hp <= 1500 and any('수비' in value for value in card_types) else 0.0
        ),
        'hp_advantage_attack': (
            max(-1.0, min(1.0, (own_hp - rival_hp) / 5000.0))
            if any('공격' in value for value in card_types) else 0.0
        ),
        'battle_preview': value * coverage,
    }
    if action.get('type') == 'play_catch_card':
        features['catch_combo'] = _catch_combo(observation, role, action)
    elif action.get('type') == 'ready_card':
        features['combo_starter'] = _combo_starter(observation, role, action)
    return features


def _has_followup(observation, role, card):
    hand = ((((observation.get('state') or {}).get('players') or {}).get(role) or {}).get('zones') or {}).get('hand') or []
    return any(
        isinstance(other, dict) and other.get('instance_id') != card.get('instance_id')
        and '공격' in str(other.get('type') or '')
        for other in hand
    )


def _combo_starter(observation, role, action):
    """1 when the Ready attack's hit judgment is a Combo, 0.5 when only its
    counter judgment is, and another attack in hand can follow; else 0."""
    listed = action.get('card') if isinstance(action.get('card'), dict) else None
    if not listed:
        return 0.0
    card = own_card(observation, role, listed.get('instance_id')) or listed
    if '공격' not in str(card.get('type') or ''):
        return 0.0
    if str(card.get('hit') or '') == '콤보':
        value = 1.0
    elif str(card.get('counter') or '') == '콤보':
        value = 0.5
    else:
        return 0.0
    return value if _has_followup(observation, role, card) else 0.0


def _catch_combo(observation, role, action):
    """1 when the catch card's hit judgment is a Combo and another attack in
    hand can follow it, else 0."""
    listed = action.get('card') if isinstance(action.get('card'), dict) else None
    if not listed:
        return 0.0
    card = own_card(observation, role, listed.get('instance_id')) or listed
    if str(card.get('hit') or '') != '콤보':
        return 0.0
    hand = ((((observation.get('state') or {}).get('players') or {}).get(role) or {}).get('zones') or {}).get('hand') or []
    followups = [
        other for other in hand
        if isinstance(other, dict) and other.get('instance_id') != card.get('instance_id')
        and '공격' in str(other.get('type') or '')
    ]
    return 1.0 if followups else 0.0


def score_action(observation, role, action, weights=None, profile=None):
    """Linear policy score plus the optional per-deck profile bonus.

    The profile's style, deck weights and matching situations adjust
    ``weights`` for this action before scoring.
    """
    weights = profile_weights(
        {**HEURISTIC_WEIGHTS, **(weights or DEFAULT_POLICY_WEIGHTS)},
        profile, observation, role, action,
    )
    outlook = _ready_outlook(observation, role, action, weights)
    features = action_features(observation, role, action, outlook=outlook)
    coverage = outlook[1] if outlook else 0.0
    if coverage:
        damping = 1.0 - max(0.0, min(1.0, _number(weights.get('preview_trust')))) * coverage
        for name in PROXY_FEATURES:
            features[name] *= damping
    return sum(
        _number(weights.get(name)) * value
        for name, value in features.items()
    ) + profile_bonus(observation, role, action, profile)


def _ready_outlook(observation, role, action, weights):
    """Predicted battle for a Ready card, or ``None`` for other actions."""
    if action.get('type') != 'ready_card' or not isinstance(action.get('card'), dict):
        return None
    card = own_card(observation, role, action['card'].get('instance_id')) or action['card']
    rival_role = 'p2' if role == 'p1' else 'p1'

    def rival_likelihood(rival_card):
        # 상대도 같은 점수식으로 카드를 고른다고 보고, 그 점수로 낼 확률을 매긴다.
        features = action_features(observation, rival_role, {'type': 'ready_card', 'card': rival_card})
        return sum(_number(weights.get(name)) * value for name, value in features.items())

    return battle_outlook(observation, role, card, rival_likelihood=rival_likelihood)


def _stable_tiebreak(seed, role, action):
    raw = f'{seed}:{role}:{action.get("action_id")}:{action.get("type")}'
    return hashlib.sha256(raw.encode()).hexdigest()


def _engine_default_selections(observation, action):
    if action.get('type') != 'submit_decision':
        return {}
    options = [
        str(option.get('id'))
        for option in action.get('options') or []
        if isinstance(option, dict) and option.get('id') is not None
    ]
    minimum = max(0, int(action.get('minimum') or 0))
    maximum = max(minimum, int(action.get('maximum') or minimum))
    pending = observation.get('pending_decision') or {}
    defaults = [str(value) for value in pending.get('default') or [] if str(value) in options]
    if len(defaults) >= minimum:
        return {'selected': defaults[:maximum]}
    preferred = [value for value in options if value != 'decline']
    if len(preferred) < minimum:
        preferred = options
    return {'selected': preferred[:minimum]}


def _decision_selections(observation, action, *, role=None, profile=None):
    """Answer an effect decision: deck/default ``[[effect]]`` rules first,
    then the engine's default (see ``ai_decisions``)."""
    fallback = _engine_default_selections(observation, action)
    if action.get('type') != 'submit_decision':
        return fallback
    fallback = (
        _hand_limit_discard(observation, role, action, profile)
        or _defense_cost_payment(observation, role, action, profile)
        or (
            _hand_guess_selections(observation, role, action)
            if common_defaults_enabled(profile, 'guess') else None
        )
        or (
            _common_default_selections(observation, role, action, profile)
            if common_defaults_enabled(profile) else None
        )
        or fallback
    )
    return decide(observation, role, action, profile, fallback=fallback)


def _guess_matches(card, category):
    """Whether a card fits a hand-guess category (``effects.resolve_hand_parity_guess``)."""
    card_type = str(card.get('type') or '')
    is_attack, is_defense = '공격' in card_type, '수비' in card_type
    try:
        speed = int(card.get('frame'))
    except (TypeError, ValueError):
        speed = None
    if category == 'attack':
        return is_attack
    if category == 'defense':
        return is_defense
    if speed is None:
        return False
    odd = speed % 2 == 1
    return {
        'odd': odd, 'even': not odd,
        'odd_attack': is_attack and odd, 'even_attack': is_attack and not odd,
    }.get(category, False)


def _hand_guess_selections(observation, role, action):
    """Hand guesses (요한 서드아이, 프로페테스, 판도라 박스 등): pick the likeliest answer.

    AI는 상대 패의 구성(공격·수비, 홀수·짝수 비율)을 안다고 본다(``memory.rival_hand``의
    장수만 쓰고, 어느 뒷면 카드가 어느 카드인지는 쓰지 않는다). 공개된 카드는 그대로 맞히고,
    뒷면 카드는 남은 패 구성에서 가장 많은 종류를 선언한다.
    """
    if role is None:
        return None
    decision = observation.get('pending_decision') or {}
    kind = decision.get('kind')
    if kind not in ('hand_guess_card', 'hand_guess_parity'):
        return None
    ids = [str(option.get('id')) for option in action.get('options') or [] if isinstance(option, dict)]
    if not ids:
        return None
    players = ((observation.get('state') or {}).get('players') or {})
    rival = next((side for side in players if side != role), None)
    shown = {
        str(card.get('instance_id')): card
        for card in ((players.get(rival) or {}).get('zones') or {}).get('hand') or []
        if isinstance(card, dict) and card.get('instance_id') is not None
        and not card.get('hidden') and card.get('type')
    }
    memory = observation.get('memory') or {}
    pool = [card for card in (memory.get('rival_hand') or memory.get('rival_ready_pool') or []) if isinstance(card, dict)]

    def hidden_chance(category):
        return sum(_guess_matches(card, category) for card in pool) / len(pool) if pool else 0.5

    def best(card, categories):
        if card is not None:
            return max(((1.0 if _guess_matches(card, item) else 0.0, item) for item in categories),
                       key=lambda pair: pair[0])
        return max(((hidden_chance(item), item) for item in categories), key=lambda pair: pair[0])

    if kind == 'hand_guess_card':
        categories = list(decision.get('guess_categories') or ['odd', 'even'])
        scored = [(best(shown.get(option_id), categories)[0], option_id in shown, option_id) for option_id in ids]
        top = max(scored, key=lambda item: (item[0], item[1]))
        return {'selected': [top[2]]}
    card = shown.get(str(decision.get('guess_card_instance_id')))
    return {'selected': [best(card, ids)[1]]}


# 구역에 있는 카드를 얼마나 쓸 수 있나(패 > 리스트 > 루멘 존 > 사이드 > 브레이크). 니아 연구(.temp/nia-wip).
ZONE_USE = {'hand': 3.0, 'list': 2.0, 'lumen': 1.0, 'side': 0.5, 'break': 0.0}


def _printed_card_value(card):
    """Rough worth of one card from its printed numbers (about 0.5~3), opponent-independent."""
    card = card or {}
    if _is_attack(card):
        value = 0.8 + _number(card.get('damage')) / 1000.0
        if any('콤보' in str(card.get(key) or '') for key in ('hit', 'counter')):
            value += 0.6
        return value + max(0.0, 9.0 - _number(card.get('frame'), 9.0)) * 0.08
    if _is_defense(card):
        covered = sum(
            1 for key in ('g_top', 'g_mid', 'g_bot')
            if any(word in str(card.get(key) or '') for word in ('방어', '회피', '상쇄'))
        )
        return 1.2 + 0.25 * covered
    return 0.5


def _send_away_selections(observation, action, decision, ids, own, minimum, maximum):
    """「루멘 존으로 보낼」·「브레이크할」 카드: 잃는 쓰임새가 가장 작은 카드부터 고른다.

    엔진 기본은 첫 선택지(대개 패의 카드)라, 니아가 오버 리밋 유지 비용·사용 후 보내기로 패의 가드·핵심
    공격을 보냈다(니아.md, 기본 0.26 → 보낼 카드 지정 프로필 0.50). 같은 카드면 리스트 쪽, 싼 카드부터 보낸다.
    몇 장을 고를지는 엔진 기본(``fallback``)과 같게 둔다.
    """
    destinations = []
    for option in action.get('options') or []:
        if not isinstance(option, dict) or str(option.get('id')) == 'decline':
            continue
        destinations.append((option.get('ui') or {}).get('to_zone'))
    if not destinations or any(target not in ('lumen', 'break') for target in destinations):
        return None
    if not all(option_id in own for option_id in ids):
        return None
    default = [str(item) for item in decision.get('default') or [] if str(item) in ids]
    count = max(minimum, min(maximum, len(default)))
    if count <= 0:
        return None
    targets = {
        str(option.get('id')): (option.get('ui') or {}).get('to_zone')
        for option in action.get('options') or [] if isinstance(option, dict)
    }

    def loss(option_id):
        zone, card = own[option_id]
        drop = ZONE_USE.get(zone, 0.0) - ZONE_USE.get(targets.get(option_id), 0.0)
        return _printed_card_value(card) * max(drop, 0.0)

    ordered = sorted(ids, key=lambda option_id: (loss(option_id), ids.index(option_id)))
    return {'selected': ordered[:count]}


def _own_cards_by_id(observation, role):
    players = ((observation.get('state') or {}).get('players') or {})
    own = players.get(role) or {}
    cards = {}
    for zone, zone_cards in (own.get('zones') or {}).items():
        for card in zone_cards or []:
            if isinstance(card, dict) and card.get('instance_id') is not None:
                cards[str(card['instance_id'])] = (zone, card)
    return cards


def _common_default_selections(observation, role, action, profile):
    """Engine defaults that experts found wrong for every deck (docs/characters/*.md 9절).

    * 브레이크 보충: 엔진 기본은 거절이다. 사이드 기술을 리스트에 더하는 것은 손해가 없으므로
      지금 상대에게 가장 잘 맞서는 카드(``HandValue.matchup``)를 받는다.
    * 「버릴 패」 선택: 엔진 기본은 첫 선택지다. 패 가치를 가장 덜 잃는 카드를 버린다.
    * 「획득」·「패로 가져올」 선택: 엔진 기본은 첫 선택지(최소 0이면 0장)다. 상대에게 가장
      잘 맞서는 카드부터 최대 장수까지 가져온다.

    Deck profile ``[[effect]]`` rules still decide first (``ai_decisions.decide``).
    """
    if role is None:
        return None
    decision = observation.get('pending_decision') or {}
    kind = decision.get('kind')
    if kind not in ('break_replenish', 'effect_choice'):
        return None
    ids = [
        str(option.get('id')) for option in action.get('options') or []
        if isinstance(option, dict) and option.get('id') not in (None, 'decline')
    ]
    if not ids:
        return None
    minimum = max(0, int(action.get('minimum') or 0))
    maximum = max(minimum, int(action.get('maximum') or minimum))
    own = _own_cards_by_id(observation, role)
    settings = hand_settings(profile)
    hand = HandValue(observation, role, keep=settings.get('keep') or 1, min_defense=settings.get('min_defense') or 0)

    def by_matchup(option_ids):
        return sorted(
            option_ids,
            key=lambda option_id: (
                -hand.matchup(own[option_id][1]) if option_id in own else 0.0,
                ids.index(option_id),
            ),
        )

    if kind == 'break_replenish':
        if not common_defaults_enabled(profile, 'replenish'):
            return None
        # 사이드 덱에서 쓰는 카드(드리프트 컨버전 등)는 리스트로 옮기면 그 효과를 잃는다.
        side_active = set((observation.get('effect_combo_codes') or {}).get('side_active') or ())
        candidates = [
            option_id for option_id in ids
            if option_id in own and own[option_id][1].get('code') not in side_active
        ]
        if not candidates:
            return None
        return {'selected': by_matchup(candidates)[:1]}

    prompt = str(decision.get('prompt') or '')
    if common_defaults_enabled(profile, 'send'):
        sent = _send_away_selections(observation, action, decision, ids, own, minimum, maximum)
        if sent is not None:
            return sent
    if '버릴' in prompt and minimum >= 1 and common_defaults_enabled(profile, 'discard'):
        cards = [own[option_id][1] for option_id in ids if own.get(option_id, (None,))[0] == 'hand']
        if len(cards) != len(ids) or len(cards) < minimum or not hand.known:
            return None
        return {'selected': [str(card.get('instance_id')) for card in hand.best_discard(cards, minimum)]}
    if ('획득' in prompt or '패로 가져올' in prompt) and maximum >= 1 and common_defaults_enabled(profile, 'gain'):
        if not all(option_id in own for option_id in ids):
            return None
        ordered = by_matchup(ids) if hand.known else ids
        return {'selected': ordered[:maximum]}
    return None


def _defense_cost_payment(observation, role, action, profile):
    """Pay an optional defense cost (e.g. Charging Barrier: discard a hand card of the same position).

    The engine's default declines the cost, which turns the defense into a
    failed defense: the attack hits. Paying one card is almost always cheaper,
    so pay with the card whose loss costs the hand least (``ai_hand``).
    """
    if (observation.get('pending_decision') or {}).get('kind') != 'defense_cost':
        return None
    ids = [
        str(option.get('id')) for option in action.get('options') or []
        if isinstance(option, dict) and option.get('id') not in (None, 'decline')
    ]
    count = max(1, int(action.get('minimum') or 0))
    if len(ids) < count:
        return None
    cards = [card for card in hand_cards(observation, role) if str(card.get('instance_id')) in ids]
    if len(cards) >= count:
        settings = hand_settings(profile)
        hand = HandValue(observation, role, keep=settings.get('keep') or 1, min_defense=settings.get('min_defense') or 0)
        if hand.known:
            return {'selected': [str(card.get('instance_id')) for card in hand.best_discard(cards, count)]}
    return {'selected': ids[:count]}


def _hand_limit_discard(observation, role, action, profile):
    """Throw back the cards whose loss costs the hand least (``ai_hand``)."""
    if (observation.get('pending_decision') or {}).get('kind') != 'hand_limit_discard' or role is None:
        return None
    settings = hand_settings(profile)
    if not settings.get('enabled'):
        return None
    hand = HandValue(observation, role, keep=settings.get('keep') or 1, min_defense=settings.get('min_defense') or 0)
    if not hand.known:
        return None
    ids = {str(option.get('id')) for option in action.get('options') or [] if isinstance(option, dict)}
    cards = [card for card in hand_cards(observation, role) if str(card.get('instance_id')) in ids]
    count = max(0, int(action.get('minimum') or 0))
    if count <= 0 or len(cards) < count:
        return None
    penalty = discard_hole_penalty(observation, role, profile)
    return {'selected': [str(card.get('instance_id')) for card in hand.best_discard(cards, count, penalty=penalty)]}


def discard_hole_penalty(observation, role, profile=None):
    """패 버리기용: 버린 뒤 손패의 구멍 크기(``hole_key``)를 돌려주는 함수. 볼 위협이 없으면 ``None``."""
    if not safety_settings(profile).get('close_holes', True):
        return None
    threats = next_ready_threats(observation, role)
    if not threats:
        return None
    hand = hand_cards(observation, role)

    def penalty(dropped):
        rest = [card for card in hand if all(card is not item for item in dropped)]
        return hole_key(hand_holes(observation, role, rest, threats))

    return penalty


def _get_plan(observation, role, candidates, profile):
    """Hand-value bonus for each get action and, with a full hand, the pass.

    ``pass`` is the pass action when the hand is full (passing is legal) and
    no get gains ``hand.swap_margin`` hand value; ``gains`` lists each get's
    gain for logs.
    """
    plan = {'bonus': {}, 'pass': None, 'gains': {}}
    settings = hand_settings(profile)
    gets = [action for action in candidates if action.get('type') == 'select_get_card']
    if not settings.get('enabled') or not gets:
        return plan
    hand = HandValue(observation, role, keep=settings.get('keep') or 1, min_defense=settings.get('min_defense') or 0)
    pass_action = next((action for action in candidates if action.get('type') == 'pass_phase'), None)
    full = pass_action is not None
    if not hand.known:
        # 상대 카드를 하나도 모르면 교체가 나은지 판단할 수 없다: 가득 찬 패는 그대로 둔다.
        plan['pass'] = pass_action
        return plan
    cards = hand_cards(observation, role)
    bonus = _number(settings.get('bonus'))
    for action in gets:
        card = _full_card(observation, role, action)
        if not card:
            continue
        gain = hand.get_gain(cards, card, full=full)
        plan['gains'][(card.get('code') or card.get('instance_id'))] = round(gain, 3)
        plan['bonus'][action.get('action_id')] = bonus * gain
    if full and max(plan['gains'].values(), default=0.0) < _number(settings.get('swap_margin')):
        plan['pass'] = pass_action
    return plan


def _value_get_bonus(observation, role, candidates, value_net):
    """가치망이 본 "이 카드를 겟한 뒤 국면의 승률 변화" × ``scale`` (겟 행동별 점수 가산).

    ``value_net``: ``{'net': ai_value.ValueNet, 'scale': 점수 단위 배율}``. 겟한 카드는 리스트에서
    손패로 옮긴 국면으로 본다(패 한도 버리기는 다음 결정이라 보지 않는다).
    """
    gets = [action for action in candidates if action.get('type') == 'select_get_card']
    if not value_net or not gets or not value_net.get('scale'):
        return {}
    from .ai_positions import position_record

    net, scale = value_net['net'], float(value_net['scale'])
    position = position_record(observation, role)
    if not net.knows(position):
        return {}
    now = net.probability(position)
    bonuses = {}
    for action in gets:
        code = str((_full_card(observation, role, action) or action.get('card') or {}).get('code') or '')
        if not code:
            continue
        me = dict(position['me'])
        listed = list(me.get('list') or [])
        if code in listed:
            listed.remove(code)
        me['list'] = listed
        me['hand'] = list(me.get('hand') or []) + [code]
        bonuses[action.get('action_id')] = scale * (net.probability({**position, 'me': me}) - now)
    return bonuses


def _value_catch_plan(observation, role, candidates, value_net):
    """가치망으로 "캐치한 뒤"와 "거절한 뒤(지금 그대로)" 국면을 비교한다.

    캐치는 확정 데미지를 주는 대신 양쪽 FP를 0으로 만든다(쓴 카드의 히트 FP만 다시 얻는다). 그래서 FP 우위가
    큰데 캐치 데미지가 작으면, 우위를 다음 배틀로 들고 가는 편(거절)이 나을 수 있다. 사람 대전 기록에서 사람은
    캐치 기회의 약 4분의 1을 거절했고 운영 AI는 한 번도 거절하지 않았다.

    ``value_net['catch_scale']``이 0이거나 없으면 아무것도 하지 않는다(기본 꺼짐). 돌려주는 것:
    ``bonus``(캐치 행동별 점수 가산 = scale × 승률 변화), ``decline``(거절이 낫다고 볼 때 거절 행동, 아니면 None),
    ``deltas``(기록용 승률 변화).

    - 캐치 뒤 국면: 상대 체력 − 카드 데미지, 내 FP = 카드 히트 FP(숫자일 때), 상대 FP 0, 카드는 리스트로.
    - 상대 체력을 0 이하로 만드는 캐치, 콤보로 이어지는 캐치(히트 「콤보」+ 패에 이을 공격)는 거절하지 않는다.
      콤보 데미지는 이 비교에 들어 있지 않기 때문이다.
    """
    plan = {'bonus': {}, 'decline': None, 'deltas': {}}
    if not value_net or not _number(value_net.get('catch_scale')):
        return plan
    catches = [action for action in candidates if action.get('type') == 'play_catch_card']
    decline = next((action for action in candidates if action.get('type') == 'decline_catch'), None)
    if not catches:
        return plan
    from .ai_positions import position_record

    net, scale = value_net['net'], _number(value_net['catch_scale'])
    position = position_record(observation, role)
    if not net.knows(position):
        return plan
    now = net.probability(position)
    rival_hp = _number(position['rival'].get('hp'))
    keep_catch = False
    for action in catches:
        card = _full_card(observation, role, action) or action.get('card') or {}
        damage = _number(card.get('damage'))
        if damage >= rival_hp > 0 or _catch_combo(observation, role, action):
            keep_catch = True
        me = dict(position['me'])
        rival = dict(position['rival'])
        code = str(card.get('code') or '')
        hand = list(me.get('hand') or [])
        if code in hand:
            hand.remove(code)
        me['hand'] = hand
        me['list'] = list(me.get('list') or []) + ([code] if code else [])
        hit = str(card.get('hit') or '')
        me['fp'] = _number(hit) if hit.lstrip('+-').isdigit() else 0.0
        rival['fp'] = 0.0
        rival['hp'] = max(0.0, rival_hp - damage)
        delta = net.probability({**position, 'me': me, 'rival': rival}) - now
        plan['deltas'][action.get('action_id')] = round(delta, 4)
        plan['bonus'][action.get('action_id')] = scale * delta
    margin = _number(value_net.get('catch_margin'))
    if decline is not None and not keep_catch and max(plan['deltas'].values()) < -margin:
        plan['decline'] = decline
    return plan


def choose_action(
    observation,
    role,
    *,
    weights=None,
    seed='ai',
    top_k=None,
    margin=None,
    temperature=None,
    profile=None,
    ready_strategy='matrix',
    ready_evaluator=None,
    value_net=None,
    odds=None,
):
    """Choose one legal action from a role-filtered observation.

    Non-card actions are picked greedily. When the best action plays a card,
    the AI shortlists the few strongest card actions and draws one with
    score-weighted randomness so it does not repeat the same line every game.
    ``temperature=0`` restores the fully greedy choice. ``profile`` is a
    normalized AI deck profile (``ai_profile.normalize_profile``).

    Ready cards are chosen as a matrix game against the opponent's known
    cards (``ai_matrix``) when ``ready_strategy='matrix'`` and something of
    their hand is known; ``ready_evaluator(action, rival_card)`` fills the
    cells by engine simulation (``ai_engine_eval``) instead of base stats.

    Before scoring, Ready cards that lose to every card the opponent can
    ready (base stats, all visible) are dropped when another Ready card is
    left, and List cards forming a minimum answer to the opponent's visible
    cards earn the counter bonus (``ai_preview``).

    ``odds``(빈 dict)를 주면 카드를 뽑은 확률을 ``{action_id: 확률}``로 채운다.
    """
    legal = list(observation.get('legal_actions') or [])
    if not legal:
        return None
    candidates = [
        action for action in legal
        if action.get('type') not in AUTONOMOUS_ACTION_EXCLUSIONS
    ]
    if not candidates:
        return None
    # AI never accepts a rewind of another player's action. This also keeps
    # autonomous matches from oscillating around the rewind protocol.
    rewind_decline = [
        action for action in candidates
        if action.get('type') == 'answer_rewind'
        and not bool((action.get('payload') or {}).get('accept'))
    ]
    if rewind_decline:
        candidates = rewind_decline
    candidates = _avoid_empty_hand(observation, role, candidates)
    candidates = _drop_certain_losses(observation, role, candidates, profile)
    candidates = close_holes(observation, role, candidates, profile)
    answered = _require_answer(observation, role, candidates, profile)
    candidates = answered if answered is not candidates else _require_defense(observation, role, candidates, profile)
    counter_bonus = _counter_bonus(observation, role, candidates, profile)
    get_plan = _get_plan(observation, role, candidates, profile)
    # 가치망 겟 가산: 운영은 ai_compute가 설정(LUMEN_AI_VALUE_GET_SCALE)대로 넘긴다.
    value_bonus = _value_get_bonus(observation, role, candidates, value_net)
    # 가치망 캐치 비교(LUMEN_AI_VALUE_CATCH_SCALE, 기본 꺼짐): 캐치 카드 고르기 가산과 거절 판단.
    catch_plan = _value_catch_plan(observation, role, candidates, value_net)
    if catch_plan['decline'] is not None:
        decline = catch_plan['decline']
        return AIDecision(
            action=decline, selections={},
            score=score_action(observation, role, decline, weights, profile),
            details={'catch_deltas': catch_plan['deltas']},
        )
    ranked = sorted(
        (
            (
                score_action(observation, role, action, weights, profile)
                + counter_bonus.get(action.get('action_id'), 0.0)
                + get_plan['bonus'].get(action.get('action_id'), 0.0)
                + value_bonus.get(action.get('action_id'), 0.0)
                + catch_plan['bonus'].get(action.get('action_id'), 0.0),
                action,
            )
            for action in candidates
        ),
        key=lambda item: (item[0], _stable_tiebreak(seed, role, item[1])),
        reverse=True,
    )
    score, action = ranked[0]
    if (
        get_plan['pass'] is not None and action.get('type') == 'select_get_card'
        # 상대 위협에 대처할 카드(대처·가드 가산)는 패 가치가 덜 오르더라도 넘기지 않고 가져온다.
        and not counter_bonus.get(action.get('action_id'))
    ):
        # 패가 가득 찼는데 어떤 교체도 패를 낫게 하지 못한다: 가져왔다 되돌려 놓는 대신 넘긴다.
        pass_action = get_plan['pass']
        return AIDecision(
            action=pass_action, selections={},
            score=score_action(observation, role, pass_action, weights, profile),
            details={'get_gains': get_plan['gains']},
        )
    details = None
    matrix_choice = None
    if action.get('type') == 'ready_card' and ready_strategy == 'matrix':
        row_bonus = {
            item.get('action_id'): profile_bonus(observation, role, item, profile) / SCORE_PER_VALUE
            for _score, item in ranked if item.get('type') == 'ready_card'
        } if profile else None
        matrix_choice = choose_ready(
            observation, role, ranked, seed=seed, temperature=temperature,
            evaluator=ready_evaluator, row_bonus=row_bonus,
            repetition=ready_settings(profile).get('repetition', 1.0),
            variety=ready_settings(profile).get('variety', 0.0),
            odds=odds,
        )
    if matrix_choice is not None:
        score, action, details = matrix_choice
    elif action.get('type') in CARD_ACTION_TYPES:
        score, action = _sample_card_action(
            ranked,
            seed=seed,
            role=role,
            top_k=SHORTLIST_SIZE if top_k is None else top_k,
            margin=SHORTLIST_MARGIN if margin is None else margin,
            temperature=SAMPLING_TEMPERATURE if temperature is None else temperature,
            observation=observation,
            variety=ready_settings(profile).get('variety', 0.0) if temperature != 0 else 0.0,
            odds=odds,
        )
    return AIDecision(
        action=action,
        selections=_decision_selections(observation, action, role=role, profile=profile),
        score=score,
        details=details,
    )


def _avoid_empty_hand(observation, role, candidates):
    """패가 0장이 되고 이번 턴 겟도 건너뛰는 콤보는 상대를 끝내지 않는 한 쓰지 않는다.

    키스 슈타이너(리스트 사용: 패 2장 버림 + 겟 스킵)로 패를 비우면 다음 턴부터 레디할 카드가 없어
    무응답이 쌓이고(무응답도 겟을 건너뜀) 3번째에 실격한다(키스 26 무응답 실격 8판, 2026-12-10).
    엔진이 콤보 행동에 붙인 ``hand_after``·``skips_get``을 본다.
    """
    def fatal(action):
        return action.get('skips_get') and action.get('hand_after') == 0

    if not any(fatal(action) for action in candidates):
        return candidates
    rival = ((observation.get('state') or {}).get('players') or {}).get('p2' if role == 'p1' else 'p1') or {}
    rival_hp = _number(rival.get('hp'), 0)

    def lethal(action):
        cards = _cards(action)
        return rival_hp > 0 and sum(_number(card.get('damage')) for card in cards) >= rival_hp

    kept = [action for action in candidates if not fatal(action) or lethal(action)]
    return kept or candidates


def _full_card(observation, role, action):
    card = action.get('card') if isinstance(action.get('card'), dict) else None
    if not card:
        return None
    return own_card(observation, role, card.get('instance_id')) or card


def _drop_certain_losses(observation, role, candidates, profile):
    if not safety_settings(profile).get('avoid_certain_loss'):
        return candidates
    ready = [action for action in candidates if action.get('type') == 'ready_card']
    losing = {
        id(action) for action in ready
        if certain_loss(observation, role, _full_card(observation, role, action) or {})
    }
    if not losing or len(losing) == len(ready):
        return candidates
    return [action for action in candidates if id(action) not in losing]


GET_OPTION_TYPES = ('select_get_card', 'select_ultimate', 'pass_phase')


def get_hole_keys(observation, role, candidates):
    """겟 페이즈 행동별 겟한 뒤 손패의 구멍 크기(``ai_preview.hole_key``). 겟이 없으면 ``{}``.

    패가 가득 차 버려야 해도 가져온 카드를 뺀 손패 전체로 본다: 버릴 카드는 구멍을 열지 않게 고른다
    (``_hand_limit_discard``).
    """
    if not any(action.get('type') == 'select_get_card' for action in candidates):
        return {}
    threats = next_ready_threats(observation, role)
    if not threats:
        return {}
    hand = hand_cards(observation, role)
    keys = {}
    for action in candidates:
        kind = action.get('type')
        if kind not in GET_OPTION_TYPES:
            continue
        card = _full_card(observation, role, action) if kind == 'select_get_card' else None
        after = [*hand, card] if card else hand
        keys[action.get('action_id')] = hole_key(hand_holes(observation, role, after, threats))
    return keys


def close_holes(observation, role, candidates, profile=None):
    """겟 페이즈: 상대가 다음 레디에 반드시 이기는 카드(손패 전부가 지는 카드)가 가장 적게 남는 겟만 남긴다.

    불리 프레임에서 스탠딩 가드만 쥐고 하단 공격을 막을 카드를 두고 오는 식의 공백을 막는다. 상대 손패에
    있는 위협을 먼저, 상대가 리스트에서 가져올 수 있는 위협을 다음으로 센다. 모든 선택이 같으면 그대로 둔다.
    ``safety.close_holes = false``면 하지 않는다. 신경망 AI도 같은 거름을 거친 행동 중에서 고른다.
    """
    if not safety_settings(profile).get('close_holes', True):
        return candidates
    keys = get_hole_keys(observation, role, candidates)
    if not keys or len(set(keys.values())) <= 1:
        return candidates
    best = min(keys.values())
    return [
        action for action in candidates
        if action.get('action_id') not in keys or keys[action.get('action_id')] == best
    ]


def _require_answer(observation, role, candidates, profile):
    """겟 페이즈: 손패로 못 막는 상대 공격을 리스트 카드로 막을 수 있으면 그 카드만 고르게 한다.

    대처 가산(``counter.bonus``)만으로는 공격 카드의 패 가치 가산이나 상위 몇 장 무작위 추출에
    밀려 막을 카드를 두고 다른 카드를 가져오는 일이 많았다(AI 대 AI 감사 184판 중 128판).
    ``counter.require = false``면 예전처럼 가산만 한다.
    """
    if not counter_settings(profile).get('require', True):
        return candidates
    targets = counter_targets(observation, role, candidates, profile)
    if not targets:
        return candidates
    answers = [
        action for action in candidates
        if action.get('type') == 'select_get_card' and (action.get('card') or {}).get('instance_id') in targets
    ]
    return answers or candidates


def _require_defense(observation, role, candidates, profile):
    """겟 페이즈: 손패의 수비 카드가 ``hand.min_defense``장보다 적으면 리스트의 수비 카드를 가져온다.

    같은 FP에서는 빠른 공격이 상대의 모든 카드를 "이기는" 것으로 보여 수비를 전혀 쥐지 않는 일이
    많았다(감사 184판 중 113판). 상대가 가드나 FP로 이득 프레임을 얻으면 공격은 지고 위치가 맞는
    가드만 남는다. 궁극기 획득은 막지 않는다. 막아야 할 공개 위협(``_require_answer``)이 먼저다.
    """
    settings = hand_settings(profile)
    need = int(settings.get('min_defense') or 0)
    if not settings.get('enabled') or need <= 0:
        return candidates
    if sum(1 for card in hand_cards(observation, role) if is_defense_card(card)) >= need:
        return candidates
    defenses = [
        action for action in candidates
        if action.get('type') == 'select_get_card' and is_defense_card(_full_card(observation, role, action) or {})
    ]
    if not defenses:
        return candidates
    return defenses + [action for action in candidates if action.get('type') == 'select_ultimate']


def counter_targets(observation, role, candidates, profile=None):
    """Instance ids of List cards in any minimum answer set (see ai_preview)."""
    settings = counter_settings(profile)
    if not settings.get('enabled'):
        return set()
    gets = [action for action in candidates if action.get('type') == 'select_get_card']
    if not gets:
        return set()
    cards = [card for card in (_full_card(observation, role, action) for action in gets) if card]
    _threats, covers = minimum_answer_cards(
        observation, role, cards, scope=settings.get('scope') or 'hand',
    )
    return set().union(*covers) if covers else set()


def guard_targets(observation, role, candidates, profile=None):
    """List cards in a minimum answer set to threats under the opponent's FP lead.

    Only while the opponent leads in FP (the frame advantage carries into the
    next Ready): threats are judged as if they led by at least
    ``counter.guard_fp`` FP, and the cards to fetch are those that answer what
    the hand cannot (a guard that covers their low or unguardable attacks).
    When the AI is even or ahead, fetching guards only thins its attacks.
    """
    settings = counter_settings(profile)
    if not settings.get('enabled') or not _number(settings.get('guard_bonus')):
        return set()
    my_fp, their_fp = fp_values(observation, role)
    if their_fp <= my_fp:
        return set()
    gets = [action for action in candidates if action.get('type') == 'select_get_card']
    if not gets:
        return set()
    cards = [card for card in (_full_card(observation, role, action) for action in gets) if card]
    _threats, covers = minimum_answer_cards(
        observation, role, cards, scope=settings.get('scope') or 'hand',
        rival_fp_lead=max(their_fp - my_fp, _number(settings.get('guard_fp'))),
    )
    return set().union(*covers) if covers else set()


def _counter_bonus(observation, role, candidates, profile):
    settings = counter_settings(profile)
    bonuses = {}
    for targets, bonus in (
        (counter_targets(observation, role, candidates, profile), _number(settings.get('bonus'))),
        (guard_targets(observation, role, candidates, profile), _number(settings.get('guard_bonus'))),
    ):
        for action in candidates:
            instance_id = (action.get('card') or {}).get('instance_id')
            if action.get('type') == 'select_get_card' and instance_id in targets:
                key = action.get('action_id')
                bonuses[key] = max(bonuses.get(key, 0.0), bonus)
    return bonuses


def card_shortlist(ranked, *, top_k=SHORTLIST_SIZE, margin=SHORTLIST_MARGIN):
    """Return the strongest card actions from a (score, action) ranking."""
    cards = [item for item in ranked if item[1].get('type') in CARD_ACTION_TYPES]
    if not cards:
        return []
    best = cards[0][0]
    return [item for item in cards if item[0] >= best - margin][:max(1, int(top_k))]


def shortlist_weights(shortlist, *, temperature=SAMPLING_TEMPERATURE):
    """Softmax probabilities for a shortlist, highest score first."""
    if not shortlist:
        return []
    if temperature <= 0:
        return [1.0] + [0.0] * (len(shortlist) - 1)
    best = shortlist[0][0]
    raw = [math.exp((score - best) / temperature) for score, _action in shortlist]
    total = sum(raw)
    return [value / total for value in raw]


def _sample_card_action(ranked, *, seed, role, top_k, margin, temperature, observation=None, variety=0.0, odds=None):
    shortlist = card_shortlist(ranked, top_k=top_k, margin=margin)
    if len(shortlist) <= 1:
        only = shortlist[0] if shortlist else ranked[0]
        if odds is not None:
            odds[only[1].get('action_id')] = 1.0
        return only
    probabilities = shortlist_weights(shortlist, temperature=temperature)
    if observation is not None and variety > 0 and temperature > 0:
        # 레디 후보끼리는 자기 패턴을 숨긴다(ai_matrix.vary_own_pattern). 다른 카드 행동은 그대로.
        codes = [
            str((item[1].get('card') or {}).get('code') or '') if item[1].get('type') == 'ready_card' else ''
            for item in shortlist
        ]
        probabilities = vary_own_pattern(probabilities, own_recent_weights(observation, codes, role), variety)
    if odds is not None:
        total = sum(probabilities) or 1.0
        odds.update({item[1].get('action_id'): p / total for item, p in zip(shortlist, probabilities)})
    # Seeded per decision point: replays of the same seed are reproducible,
    # while each session/version draws independently.
    key = ':'.join(
        [str(seed), role, *sorted(str(item[1].get('action_id')) for item in shortlist)]
    )
    rng = random.Random(hashlib.sha256(key.encode()).hexdigest())
    return rng.choices(shortlist, weights=probabilities, k=1)[0]
