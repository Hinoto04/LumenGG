"""AI 난이도: 사람 상대 승률을 50% 근처로 맞추기 위한 강도 조절.

강도(strength)는 0~1이고 규칙 AI에만 쓴다. 1이 규칙 AI의 원래 실력(기본 샘플링·레디 행렬)이고, 낮을수록 점수가 낮은 후보도 고르고
(온도·후보 폭이 커진다) 0.7 미만이면 레디 행렬 대신 점수 후보에서 뽑는다. 실수를 일부러 넣지 않고, 점수상
그럴듯한 후보 안에서 덜 정확하게 고르게 해서 사람처럼 보이게 한다.

- 쉬움: 규칙 AI, 강도 0.4 (자동이 고르면 0.3~1.0)
- 보통: 평균적인 사람과 반반. 어려움과 같은 AI가 레디를 훨씬 고르게 섞어 낸다(``NORMAL_NEURAL``). 비슷하게 좋은 카드를 두루 내므로 가장 덜 읽히고,
  그만큼 약하다.
- 어려움: 낼 수 있는 가장 센 구성. 신경망과 수읽기가 두고 콤보·캐치는 콤보 계획기가 길을 찾는다(``POWER``). 신경망을 쓰지
  못하는 덱·서버에서는 규칙 AI가 강도 1.0 + 상대(사람)가 최근 거듭 낸 카드 읽기(``ready.repetition``)로 둔다.
  거듭 낸 카드 읽기는 AI끼리는 오히려 손해였지만(ai_profile.DEFAULT_REPETITION), 사람은 같은 카드를 거듭 낸다
  (사람끼리 직전 카드 반복 15%).
- 자동: 그 플레이어가 최근 AI를 상대한 승률로 정한다(``auto_difficulty``). 반반이면 보통, 잘 이기면 어려움, 자주 지면 규칙 AI의 강도를
  승률에 맞춰 낮춘다. 전적이 없으면 보통.
"""

AUTO = 'auto'
EASY = 'easy'
NORMAL = 'normal'
HARD = 'hard'
LEVELS = (EASY, NORMAL, HARD)
CHOICES = (AUTO, *LEVELS)
LABELS = {AUTO: '자동', EASY: '쉬움', NORMAL: '보통', HARD: '어려움'}
LEVEL_STRENGTH = {EASY: 0.4, NORMAL: 1.0, HARD: 1.0}
MIN_STRENGTH = 0.3
HARD_REPETITION = 1.0

# 자동: 최근 AUTO_WINDOW판의 플레이어 승률을 (승 + 2) / (판 + 4)로 평활해 쓴다.
AUTO_WINDOW = 20
AUTO_PRIOR_GAMES = 4
AUTO_HARD_AT = 0.55      # 이 이상이면 어려움
AUTO_NORMAL_AT = 0.50    # 이 이상이면 보통. 아래로는 규칙 AI(쉬움)가 두고, 승률 0.1마다 강도를 0.3씩 낮춘다
AUTO_SLOPE = 3.0

# 강도 1의 값(ai.SAMPLING_TEMPERATURE, SHORTLIST_MARGIN, SHORTLIST_SIZE와 같다).
BASE_TEMPERATURE = 0.75
BASE_MARGIN = 2.5
BASE_TOP_K = 3
MATRIX_MIN_STRENGTH = 0.7


def _clamp(value, low, high):
    return max(low, min(high, value))


def fixed_difficulty(level):
    level = level if level in LEVELS else NORMAL
    return {'requested': level, 'level': level, 'strength': LEVEL_STRENGTH[level]}


def auto_difficulty(games, player_wins):
    """최근 AI 상대 전적(판 수, 플레이어 승 수)으로 정한 난이도."""
    games = max(0, int(games or 0))
    player_wins = _clamp(int(player_wins or 0), 0, games)
    rate = (player_wins + AUTO_PRIOR_GAMES / 2) / (games + AUTO_PRIOR_GAMES)
    basis = {'games': games, 'player_wins': player_wins, 'player_rate': round(rate, 3)}
    if rate >= AUTO_HARD_AT:
        return {'requested': AUTO, 'level': HARD, 'strength': 1.0, 'basis': basis}
    if rate >= AUTO_NORMAL_AT:
        return {'requested': AUTO, 'level': NORMAL, 'strength': 1.0, 'basis': basis}
    strength = round(_clamp(1.0 - (AUTO_NORMAL_AT - rate) * AUTO_SLOPE, MIN_STRENGTH, 1.0), 3)
    return {'requested': AUTO, 'level': EASY, 'strength': strength, 'basis': basis}


def resolve_difficulty(requested, record=None):
    """``requested``(auto/easy/normal/hard)와 ``record``=(판, 플레이어 승)로 세션에 고정할 난이도."""
    requested = requested if requested in CHOICES else AUTO
    if requested != AUTO:
        return fixed_difficulty(requested)
    if record is None:
        return {'requested': AUTO, 'level': NORMAL, 'strength': 1.0}
    return auto_difficulty(*record)


def decision_knobs(difficulty):
    """``choose_action`` 인자와 프로필 덮어쓰기. 난이도가 없으면 지금 AI 그대로(빈 값)."""
    if not isinstance(difficulty, dict) or not difficulty.get('level'):
        return {}, {}
    try:
        strength = _clamp(float(difficulty.get('strength', 1.0)), MIN_STRENGTH, 1.0)
    except (TypeError, ValueError):
        strength = 1.0
    weak = 1.0 - strength
    kwargs = {}
    if weak > 0:
        kwargs = {
            'temperature': round(BASE_TEMPERATURE + weak * 2.0, 3),
            'margin': round(BASE_MARGIN + weak * 4.0, 3),
            'top_k': BASE_TOP_K + round(weak * 3),
        }
        if strength < MATRIX_MIN_STRENGTH:
            kwargs['ready_strategy'] = 'policy'
    ready = {'repetition': HARD_REPETITION} if difficulty.get('level') == HARD else {}
    return kwargs, ready


# 신경망 + 레디·겟 수읽기(look이 0보다 크면 켜진다. 고르는 방식은 neural_ai의 LOOK_ 상수. look 값은 LOOK_WORST가 0일 때만 세기로 쓰인다).
# 수읽기 없는 구성으로 되돌리려면 {'enabled': True, 'model': 'gen21', 'search': False}.
# mind: 상대가 내 카드를 예상하고 받아치는 심리까지 읽는다(``neural_ai.LOOK_PULL``).
HARD_NEURAL = {'enabled': True, 'model': 'look3', 'search': False, 'look': 120, 'mind': True}
# 보통: 사람과 반반쯤 되게 레디를 더 고르게 섞는다(``neural_ai.LOOK_SPREAD`` 대신 쓰는 값). 승률이 몇 %p 다른 카드끼리도 섞고, 크게 나쁜 카드는 내지 않는다.
# 2026-12-24까지 보통이던 규칙 AI는 사람에게 26%(856판)만 이겼다. 크게 하면 약해진다. 근거는 docs/AI_DECK_PROFILE.md 「보통 구성」.
NORMAL_SPREAD = 0.15
NORMAL_NEURAL = {**HARD_NEURAL, 'spread': NORMAL_SPREAD, 'mind': False}

# 단계별 추가 판단(``ai_player``). 난이도가 없는 대전(예전 세션, AI 도구)은 콤보 계획만 켠 규칙 AI가 둔다.
# 어려움의 근거는 docs/AI_DECK_PROFILE.md 「어려움 구성」. 덱 설정에 적은 신경망은 난이도에 신경망이 없을 때만 쓴다(``neural_choice``).
# ``[neural] enabled = false``를 적으면 그 덱은 어려움에서도 규칙 AI가 둔다. ``combo_potential``은 효과를 재지 못해 어디서도 켜지 않는다.
POWER = {
    EASY: {'combo_plan': False, 'combo_potential': False, 'neural': None, 'neural_combo': None},
    None: {'combo_plan': True, 'combo_potential': False, 'neural': None, 'neural_combo': None},
    NORMAL: {'combo_plan': True, 'combo_potential': False, 'neural': NORMAL_NEURAL, 'neural_combo': None},
    HARD: {'combo_plan': True, 'combo_potential': False, 'neural': HARD_NEURAL, 'neural_combo': None},
}


def power_options(difficulty, observation=None, role=None):
    """콤보 계획·콤보 기대 데미지·신경망을 쓸지. ``difficulty['options']``로 덮어쓸 수 있다(대전 비교용)."""
    difficulty = difficulty if isinstance(difficulty, dict) else {}
    return {**POWER.get(difficulty.get('level'), POWER[None]), **(difficulty.get('options') or {})}


def neural_choice(power, profile):
    """이번 대전에서 쓸 신경망 설정(없으면 ``None``). 난이도가 정한 것이 먼저고, 난이도에 없으면 덱 설정의 ``[neural]``을 쓴다.

    덱이 끈 것(``enabled = false``)은 언제나 따른다. 예전에는 덱 설정이 늘 먼저라, 옛 신경망(gen21)을 적어 둔 덱 7개가
    "어려움"에서도 수읽기 없이 그 신경망으로 두었다(2026-12-23 라이브에서 발견).
    """
    from .neural_ai import neural_setting

    own = (profile or {}).get('neural')
    if own and not own.get('enabled'):
        return None
    return neural_setting({'neural': power.get('neural') or own})


def apply_profile(profile, ready_overrides):
    """프로필의 ``ready`` 설정에 난이도 값을 덮어쓴 사본."""
    if not ready_overrides:
        return profile
    if not profile:
        from .ai_profile import normalize_profile

        profile = normalize_profile({})
    profile = dict(profile)
    profile['ready'] = {**(profile.get('ready') or {}), **ready_overrides}
    return profile


def public_view(difficulty):
    """화면에 보여 줄 난이도(자동이면 고른 단계도)."""
    if not isinstance(difficulty, dict) or not difficulty.get('level'):
        return None
    return {
        'requested': difficulty.get('requested', difficulty['level']),
        'level': difficulty['level'],
        'label': LABELS.get(difficulty['level'], difficulty['level']),
        'requested_label': LABELS.get(difficulty.get('requested', difficulty['level'])),
    }
