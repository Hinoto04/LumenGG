"""AI 한 수: 난이도·신경망·콤보 계획·규칙 AI를 정해진 순서로 묶는다.

운영(``ai_compute``)과 대전 비교(``ai_audit``)가 같은 함수를 써서 둘의 판단이 어긋나지 않게 한다.

1. 콤보·캐치 차례면 콤보 계획기(``ai_combo``)가 엔진으로 끝까지 이어 보고 고른다(``combo_plan``).
2. 덱 설정이나 난이도가 신경망을 켰으면 신경망이 고른다.
3. 아니면(또는 신경망이 고르지 못하면) TOML 규칙 AI(``ai.choose_action``)가 고른다.
"""

BUSY_COMBO_SECONDS = 0.6


def decide_action(
    engine, observation, role, *, weights, seed, profile=None, difficulty=None,
    ready_mode='table', engine_cells=False, ready_value_net=None, value_net=None,
    busy=False,
):
    """``busy``(서버 대기열이 길다)면 엔진을 많이 쓰는 계산을 줄인다: 콤보 계획 시간을 짧게, 콤보 기대 데미지는 생략."""
    from .ai import choose_action
    from .ai_combo import choose_combo_action
    from .ai_combo_estimate import policy_bonus
    from .ai_difficulty import apply_profile, decision_knobs, power_options
    from .ai_outcomes import build_ready_evaluator
    from .neural_ai import choose_neural_action, neural_setting

    power = power_options(difficulty, observation, role)

    def usual():
        # 덱 설정에 [neural]이 있으면(끈 것 포함) 난이도보다 우선한다.
        own = (profile or {}).get('neural')
        neural = neural_setting(profile if own else {'neural': power['neural']})
        if neural:
            decision = choose_neural_action(engine, observation, role, neural, seed=seed, profile=profile,
                                            bonus=policy_bonus(engine, role, power['neural_combo']), weights=weights, busy=busy)
            if decision is not None:
                return decision
        evaluator = build_ready_evaluator(
            engine, observation, role, mode=ready_mode, weights=weights, profile=profile, engine_cells=engine_cells,
            value_net=ready_value_net, combo_potential=power['combo_potential'] and not busy,
        )
        # 난이도(세션에 고정, ai_difficulty): 강도가 1보다 낮으면 덜 정확하게 고르고, 어려움은 상대 반복을 읽는다.
        knobs, ready_overrides = decision_knobs(difficulty)
        return choose_action(
            observation, role, weights=weights, seed=seed, profile=apply_profile(profile, ready_overrides),
            ready_evaluator=evaluator, value_net=value_net, **knobs,
        )

    if power['combo_plan']:
        decision = choose_combo_action(engine, observation, role, usual, **({'seconds': BUSY_COMBO_SECONDS} if busy else {}))
        if decision is not None:
            return decision
    return usual()
