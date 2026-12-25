"""Ready selection as a two-player zero-sum matrix game.

Rows are the AI's Ready candidates, columns the cards the opponent may ready
(visible, remembered or deduced — see ``ai_preview.rival_option_view``). A
cell is the predicted result for the AI: ``ai_preview.battle_value`` from
base stats, or an engine simulation when an evaluator is supplied
(``ai_engine_eval``). The AI then plays the equilibrium mixed strategy,
blended with the policy ranking by how much of the opponent's hand is known.
Mixing keeps the whole deck in use and makes the AI hard to read.
"""

import hashlib
import math
import random

from .ai_preview import battle_value, fp_values, is_ready_candidate, own_card, rival_option_view

# Profile/score bonuses are in policy score units; one battle result is
# about ``SCORE_PER_VALUE`` of those (``HEURISTIC_WEIGHTS['battle_preview']``).
SCORE_PER_VALUE = 6.0
POLICY_TEMPERATURE = 0.75
ITERATIONS = 400
# 상대 반복 읽기: 최근 레디일수록 무겁게(한 배틀 전마다 RECENT_DECAY배), 가중 합 w에 대해
# 최선 대응을 w / (w + RECENT_PRIOR)만큼 섞는다(같은 카드 3연속이면 약 0.47).
RECENT_DECAY = 0.5
RECENT_PRIOR = 2.0
BEST_RESPONSE_TEMPERATURE = 0.5
# 자기 패턴 숨기기: 자기가 최근 낸 카드일수록 무겁게(한 배틀 전마다 OWN_DECAY배). 비슷한 FP 상황에서 낸 카드는 더 오래 기억된다고
# 보고 한 배틀 전마다 SITUATION_DECAY배, 그때와 지금의 FP 우위가 SITUATION_WIDTH만큼 다를 때마다 e배 가볍게 센다.
# 실제 대전(2026-12)에서 AI는 비슷한 상황에서 30~46%로 같은 카드를 또 내서 읽힌다는 의견을 받았다.
OWN_DECAY = 0.5
SITUATION_DECAY = 0.85
SITUATION_WIDTH = 1.5


def recent_column_weights(observation, options):
    """상대가 최근 배틀에 낸 카드로 본 열(상대 후보)별 가중치. 지금 낼 수 있는 카드만 센다."""
    recent = ((observation.get('memory') or {}).get('rival_recent_readies') or [])
    codes = [str(card.get('code') or '') for card in options]
    weights = [0.0] * len(options)
    for age, code in enumerate(reversed(recent)):
        if code in codes:
            # 같은 코드의 카드가 여럿이면 나눠 준다.
            same = [index for index, other in enumerate(codes) if other == code]
            for index in same:
                weights[index] += RECENT_DECAY ** age / len(same)
    return weights


def own_recent_weights(observation, codes, role=None):
    """자기가 최근 배틀에 낸 카드로 본 후보별 가중치(직전 1, 그 전 OWN_DECAY …).

    ``role``을 주면 지금과 비슷한 FP 상황에서 냈던 카드에도 1까지 더 얹는다. 사람은 "이럴 때는 늘 이 카드"를 기억하고 노린다.
    """
    memory = observation.get('memory') or {}
    weights = [0.0] * len(codes)

    def add(code, weight):
        for index, other in enumerate(codes):
            if other and other == code:
                weights[index] += weight

    for age, code in enumerate(reversed(memory.get('own_recent_readies') or [])):
        add(code, OWN_DECAY ** age)
    if role:
        my_fp, their_fp = fp_values(observation, role)
        for age, entry in enumerate(reversed(memory.get('battle_history') or [])):
            then = float(entry.get('me_fp') or 0) - float(entry.get('rival_fp') or 0)
            add(entry.get('me'), SITUATION_DECAY ** age * math.exp(-abs(then - (my_fp - their_fp)) / SITUATION_WIDTH))
    return weights


def vary_own_pattern(probabilities, weights, strength):
    """최근 자기가 낸 카드의 확률을 exp(-strength×w)배로 낮춰 다시 정규화한다.

    균형 전략은 상대가 최적으로 대응한다고 보지만, 사람은 같은 상황에서 AI가 늘 내는 카드를 기억하고 노린다
    (사람 상대 리플레이에서 AI의 직전 카드 반복 27%, 사람 15%). 확률이 0인 후보는 살리지 않는다.
    """
    if strength <= 0 or not any(weights):
        return probabilities
    varied = [p * math.exp(-strength * w) for p, w in zip(probabilities, weights)]
    total = sum(varied)
    if total <= 0:
        return probabilities
    return [value / total for value in varied]


def read_repetition(matrix, mixed, weights, strength=1.0):
    """균형 전략 ``mixed``에 상대의 최근 반복에 대한 최선 대응을 섞는다.

    균형은 상대가 최적으로 섞는다고 보지만, 실제 상대(사람이든 AI든)는 같은 카드를 거듭 내곤 한다.
    같은 가드를 내다 같은 공격에 세 번 연속 맞는 일이 많았다(AI 대 AI 감사).
    """
    total = sum(weights) * max(0.0, strength)
    if total <= 0:
        return mixed, 0.0
    predicted = [weight / sum(weights) for weight in weights]
    values = [sum(q * cell for q, cell in zip(predicted, row)) for row in matrix]
    best = _softmax(values, BEST_RESPONSE_TEMPERATURE)
    share = total / (total + RECENT_PRIOR)
    return [(1.0 - share) * m + share * b for m, b in zip(mixed, best)], share


def solve_zero_sum(matrix, iterations=ITERATIONS):
    """Row player's equilibrium strategy by fictitious play (rows maximize)."""
    rows, cols = len(matrix), len(matrix[0])
    row_counts = [0] * rows
    row_payoff = [0.0] * rows
    col_payoff = [0.0] * cols
    i = max(range(rows), key=lambda r: min(matrix[r]))
    for _ in range(iterations):
        row_counts[i] += 1
        for j in range(cols):
            col_payoff[j] += matrix[i][j]
        j = min(range(cols), key=lambda c: (col_payoff[c], c))
        for r in range(rows):
            row_payoff[r] += matrix[r][j]
        i = max(range(rows), key=lambda r: (row_payoff[r], -r))
    total = float(sum(row_counts))
    return [count / total for count in row_counts]


def _softmax(scores, temperature):
    if not scores:
        return []
    if temperature <= 0:
        best = max(scores)
        hits = [1.0 if score == best else 0.0 for score in scores]
        return [hit / sum(hits) for hit in hits]
    top = max(scores)
    raw = [math.exp((score - top) / temperature) for score in scores]
    total = sum(raw)
    return [value / total for value in raw]


def ready_matrix(observation, role, ready_actions, *, evaluator=None, row_bonus=None):
    """``(matrix, options, coverage)`` or ``None`` when nothing is known."""
    options, coverage = rival_option_view(observation, role)
    if not options or not coverage:
        return None
    my_fp, their_fp = fp_values(observation, role)
    matrix = []
    for action in ready_actions:
        card = own_card(observation, role, (action.get('card') or {}).get('instance_id')) or action.get('card') or {}
        bonus = (row_bonus or {}).get(action.get('action_id'), 0.0)
        row = []
        for other in options:
            value = evaluator(action, other) if evaluator else None
            if value is None:
                value = (
                    battle_value(card, other, my_fp=my_fp, their_fp=their_fp)
                    if is_ready_candidate(card) else -2.0
                )
            row.append(value + bonus)
        matrix.append(row)
    refine = getattr(evaluator, 'refine', None)
    if refine is not None:
        # 수치표 평가: 상대가 굳이 낼 이유가 없는 카드(다른 카드보다 항상 나쁜 열)는 빼고,
        # 남은 칸 중 효과가 판정을 자주 바꾸는 카드만 엔진으로 다시 계산한다.
        protect = getattr(evaluator, 'protect_column', None)
        margin = getattr(evaluator, 'prune_margin', 0.0)
        keep = list(range(len(options))) if margin is None else dominated_free_columns(
            matrix, protected={j for j, other in enumerate(options) if protect and protect(other)},
            margin=margin,
        )
        evaluator.pruned = [options[j].get('code') for j in range(len(options)) if j not in keep]
        matrix = [[row[j] for j in keep] for row in matrix]
        options = [options[j] for j in keep]
        for i, action in enumerate(ready_actions):
            bonus = (row_bonus or {}).get(action.get('action_id'), 0.0)
            for j, other in enumerate(options):
                value = refine(action, other)
                if value is not None:
                    matrix[i][j] = value + bonus
    if not _rival_readied(observation, role):
        # 예지(요한 서드아이) 등으로 공개된 패를 레디하면 배틀 존에서도 무슨 카드인지 알려진다.
        # 상대가 아직 레디하지 않았으면(선레디 강제 포함) 보고 고를 수 있으므로 그 행은 최악의 응수로 본다.
        for i, action in enumerate(ready_actions):
            card = own_card(observation, role, (action.get('card') or {}).get('instance_id')) or {}
            if card.get('face_up') and matrix[i]:
                matrix[i] = [min(matrix[i])] * len(matrix[i])
    return matrix, options, coverage


def _rival_readied(observation, role):
    rival_role = 'p2' if role == 'p1' else 'p1'
    rival = (((observation.get('state') or {}).get('players') or {}).get(rival_role) or {})
    return bool(((rival.get('zones') or {}).get('battle')) or [])


def dominated_free_columns(matrix, *, protected=(), tolerance=1e-9, margin=0.0):
    """Column indexes left after removing columns the opponent never prefers.

    The opponent minimizes. Column ``j`` goes when another column ``k`` is at
    most as good for the AI in every row and better in one (or identical with
    a lower index). Removing such columns keeps the game's value, and it is
    what a player does when they ignore cards the opponent would lose with.
    """
    columns = list(range(len(matrix[0]))) if matrix else []
    keep = []
    for j in columns:
        if j in protected:
            keep.append(j)
            continue
        dominated = False
        for k in columns:
            if k == j:
                continue
            if margin > 0:
                # 추정치가 조금 틀려도 버티도록, 모든 행에서 margin 넘게 나쁠 때만 뺀다.
                if all(row[k] < row[j] - margin for row in matrix):
                    dominated = True
                    break
                continue
            le = all(row[k] <= row[j] + tolerance for row in matrix)
            if not le:
                continue
            strict = any(row[k] < row[j] - tolerance for row in matrix)
            if strict or k < j:
                dominated = True
                break
        if not dominated:
            keep.append(j)
    return keep or columns


def choose_ready(
    observation, role, ranked, *, seed, temperature, evaluator=None, row_bonus=None, repetition=1.0, variety=0.0,
    odds=None,
):
    """Pick a Ready action from ``ranked`` (score, action) pairs, or ``None``.

    Returns ``(score, action, details)``.
    """
    ready = [(score, action) for score, action in ranked if action.get('type') == 'ready_card']
    if len(ready) < 2:
        return None
    actions = [action for _score, action in ready]
    built = ready_matrix(observation, role, actions, evaluator=evaluator, row_bonus=row_bonus)
    if built is None:
        return None
    matrix, options, coverage = built
    equilibrium = solve_zero_sum(matrix)
    policy = _softmax([score for score, _action in ready], POLICY_TEMPERATURE)
    mixed = [coverage * e + (1.0 - coverage) * p for e, p in zip(equilibrium, policy)]
    mixed, repetition = read_repetition(matrix, mixed, recent_column_weights(observation, options), repetition)
    own_weights = own_recent_weights(observation, [str((a.get('card') or {}).get('code') or '') for a in actions], role)
    mixed = vary_own_pattern(mixed, own_weights, variety)
    if odds is not None:
        total = sum(mixed) or 1.0
        odds.update({action.get('action_id'): p / total for action, p in zip(actions, mixed)})
    if temperature is not None and temperature <= 0:
        index = max(range(len(mixed)), key=lambda i: (mixed[i], ready[i][0]))
    else:
        key = ':'.join([str(seed), role, 'ready-matrix', *sorted(str(a.get('action_id')) for a in actions)])
        rng = random.Random(hashlib.sha256(key.encode()).hexdigest())
        index = rng.choices(range(len(ready)), weights=[p + 1e-12 for p in mixed], k=1)[0]
    score, action = ready[index]
    details = {
        'coverage': coverage,
        'options': [card.get('code') for card in options],
        'probabilities': {a['card'].get('code'): round(p, 3) for a, p in zip(actions, mixed)},
        'matrix': matrix,
        'repetition': round(repetition, 3),
        'variety': round(variety, 3) if any(own_weights) else 0.0,
        'engine_evaluated': evaluator is not None and not hasattr(evaluator, 'refine'),
    }
    if hasattr(evaluator, 'refine'):
        details['table_evaluated'] = True
        details['engine_cells'] = getattr(evaluator, 'refined', 0)
        details['pruned'] = getattr(evaluator, 'pruned', [])
    return score, action, details
