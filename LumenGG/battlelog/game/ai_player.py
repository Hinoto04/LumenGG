"""AI 한 수: 난이도·신경망·콤보 계획·규칙 AI를 정해진 순서로 묶는다.

운영(``ai_compute``)과 대전 비교(``ai_audit``)가 같은 함수를 써서 둘의 판단이 어긋나지 않게 한다.

1. 콤보·캐치 차례면 콤보 계획기(``ai_combo``)가 엔진으로 끝까지 이어 보고 고른다(``combo_plan``). 수읽기를 하는 신경망이 있으면
   비슷하게 좋은 끝들 가운데 승률이 가장 높은 것을 고른다(``neural_ai.combo_judge``).
2. 덱 설정이나 난이도가 신경망을 켰으면 신경망이 고른다.
3. 아니면(또는 신경망이 고르지 못하면) TOML 규칙 AI(``ai.choose_action``)가 고른다.
"""

from collections import Counter
from dataclasses import replace

BUSY_COMBO_SECONDS = 0.6
# 레디 페이즈를 다시 하게 하는 효과(요한 「오더: 아이기스」 등)가 있어 한 턴에 여러 번 레디할 수 있다. 같은 카드는 한 턴에 이만큼만 낸다.
SAME_TURN_READIES = 2


def without_worn_readies(engine, observation, role):
    """이번 턴에 이미 ``SAME_TURN_READIES``번 낸 카드를 레디 후보에서 뺀 관측. 낼 다른 카드가 없으면 그대로 돌려준다.

    오더: 아이기스는 이미 공개된 상대 패의 홀짝을 맞혀 레디를 몇 번이고 다시 할 수 있다. 수읽기는 "다시 레디"를 좋게 보므로, 그대로 두면
    같은 턴에 같은 카드를 끝없이 낸다(2026-12-24 AI끼리 붙인 대전 240판 중 2판이 이렇게 멈췄다).
    """
    if engine.state.get('phase') != 'ready':
        return observation
    turn, code_of = engine.state.get('turn'), lambda item: str((item.get('card') or {}).get('code') or '')
    played = Counter(
        code_of(entry) for entry in engine.engine_state.get('battle_result_history') or []
        if entry.get('turn') == turn and entry.get('player') == role
    )
    worn = {code for code, count in played.items() if count >= SAME_TURN_READIES}
    actions = observation.get('legal_actions') or []
    kept = [item for item in actions if item['type'] != 'ready_card' or code_of(item) not in worn]
    if len(kept) == len(actions) or not any(item['type'] == 'ready_card' for item in kept):
        return observation
    return {**observation, 'legal_actions': kept}


def decide_action(
    engine, observation, role, *, weights, seed, profile=None, difficulty=None,
    ready_mode='table', engine_cells=False, ready_value_net=None, value_net=None,
    busy=False, habits=None,
):
    """``busy``(서버 대기열이 길다)면 엔진을 많이 쓰는 계산을 줄인다: 콤보 계획 시간을 짧게, 콤보 기대 데미지는 생략.
    ``habits``는 상대의 버릇이다(``battlelog.ai_habits``)."""
    from .ai import choose_action
    from .ai_combo import choose_combo_action
    from .ai_combo_estimate import policy_bonus
    from .ai_difficulty import apply_profile, decision_knobs, neural_choice, power_options
    from .ai_outcomes import build_ready_evaluator
    from .ai_thought import from_odds
    from .neural_ai import choose_neural_action, combo_judge, combo_stock

    observation = without_worn_readies(engine, observation, role)
    power = power_options(difficulty, observation, role)

    def usual():
        neural = neural_choice(power, profile)
        if neural:
            decision = choose_neural_action(engine, observation, role, neural, seed=seed, profile=profile,
                                            bonus=policy_bonus(engine, role, power['neural_combo']), weights=weights, busy=busy, habits=habits)
            if decision is not None:
                return decision
        evaluator = build_ready_evaluator(
            engine, observation, role, mode=ready_mode, weights=weights, profile=profile, engine_cells=engine_cells,
            value_net=ready_value_net, combo_potential=power['combo_potential'] and not busy,
        )
        # 난이도(세션에 고정, ai_difficulty): 강도가 1보다 낮으면 덜 정확하게 고르고, 어려움은 상대 반복을 읽는다.
        knobs, ready_overrides = decision_knobs(difficulty)
        odds = {}
        decision = choose_action(
            observation, role, weights=weights, seed=seed, profile=apply_profile(profile, ready_overrides),
            ready_evaluator=evaluator, value_net=value_net, odds=odds, **knobs,
        )
        return replace(decision, thought=from_odds(observation, decision, odds)) if decision is not None and odds else decision

    if power['combo_plan']:
        neural = neural_choice(power, profile)
        decision = choose_combo_action(
            engine, observation, role, usual, judge=None if busy else combo_judge(engine, role, neural, weights=weights), stock=combo_stock(engine, role, neural),
            **({'seconds': BUSY_COMBO_SECONDS} if busy else {}),
        )
        if decision is not None:
            return decision
    return usual()
