"""AI 난이도: 사람 상대 승률을 50% 근처로 맞추기 위한 강도 조절.

강도(strength)는 0~1이고 규칙 AI에만 쓴다. 1이 규칙 AI의 원래 실력(기본 샘플링·레디 행렬)이고, 낮을수록 점수가 낮은 후보도 고르고
(온도·후보 폭이 커진다) 0.7 미만이면 레디 행렬 대신 점수 후보에서 뽑는다. 실수를 일부러 넣지 않고, 점수상
그럴듯한 후보 안에서 덜 정확하게 고르게 해서 사람처럼 보이게 한다.

- 쉬움: 규칙 AI, 강도 0.4 (자동이 고르면 0.3~1.0). 사람에게 40% 아래로 이기는 것이 목표다.
- 보통: 평균적인 사람과 반반(40~60%). 어려움과 같은 AI가 레디를 훨씬 고르게 섞어 낸다(``NORMAL_NEURAL``). 비슷하게 좋은 카드를 두루 내므로 가장 덜 읽히고,
  그만큼 약하다.
- 어려움: 낼 수 있는 가장 센 구성. 사람보다 얼마든지 세도 된다. 신경망과 수읽기가 두고 콤보·캐치는 콤보 계획기가 길을 찾는다(``POWER``). 신경망을 쓰지
  못하는 덱·서버에서는 규칙 AI가 강도 1.0 + 상대(사람)가 최근 거듭 낸 카드 읽기(``ready.repetition``)로 둔다.
  거듭 낸 카드 읽기는 AI끼리는 오히려 손해였지만(ai_profile.DEFAULT_REPETITION), 사람은 같은 카드를 거듭 낸다
  (사람끼리 직전 카드 반복 15%).
- 자동: 그 플레이어의 실력을 어림해 같은 세기의 AI를 준다(``auto_difficulty``). 판마다 다시 정한다. 전적이 없으면 보통.
"""

import math
from datetime import datetime, timezone

AUTO = 'auto'
EASY = 'easy'
NORMAL = 'normal'
HARD = 'hard'
LEVELS = (EASY, NORMAL, HARD)
CHOICES = (AUTO, *LEVELS)
FITTED = 'fit'            # 자동이 세 단계 사이에 맞춘 AI. 전적과 통계에서만 쓴다(``play_records.ai_difficulty_fields``)
LABELS = {AUTO: '자동', EASY: '쉬움', NORMAL: '보통', HARD: '어려움', FITTED: '자동 맞춤'}
# AI가 사람에게 이기는 승률의 목표(2026-12-26 운영자가 정함). 어려움은 셀수록 좋아 목표가 없다. 관리자 통계 "AI 승률"이 견줘 보인다.
TARGET_RATES = {EASY: (0.0, 0.4), NORMAL: (0.4, 0.6), FITTED: (0.4, 0.6)}
LEVEL_STRENGTH = {EASY: 0.4, NORMAL: 1.0, HARD: 1.0}
MIN_STRENGTH = 0.3
HARD_REPETITION = 1.0

# AI의 세기와 플레이어의 실력은 같은 눈금(로짓)이다. 0이 평균적인 플레이어이고, 둘이 같으면 반반, 1 차이면 73%, 2 차이면 88%로 이긴다.
# 라이브 741판(62명)에서 사람마다의 실력과 AI 버전마다의 세기를 함께 추정했다(2026-12-26, ``scripts/fit_ai_levels.py``). 센 AI로 바꾸면 이 값도 고친다. 지난 판의 세기는
# 기록(``SimulatorGameRecord.ai_rating``)에 남아 있으므로, 약하던 때의 AI를 이긴 전적이 지금 실력으로 잘못 읽히지 않는다.
WEAKEST_RATING = -1.9    # 규칙 AI, 강도 MIN_STRENGTH(어림)
RULES_RATING = -0.85     # 규칙 AI, 강도 1 (625판)
NORMAL_RATING = -0.15    # 12판
HARD_RATING = 2.2        # 21판에 19승 2패. 오차가 크다(0.9~3.4)
# 세기를 남기기 전의 "어려움". 심리 읽기를 넣은 2026-12-26 02:07(KST) 뒤로 크게 세졌다.
OLD_HARD_RATING = -0.2   # 70판
MIND_SINCE = datetime(2026, 12, 25, 17, 7, 9, tzinfo=timezone.utc)

# 자동: 최근 AUTO_WINDOW판으로 실력을 어림한다. 한 판 지날 때마다 그 판의 무게가 AUTO_DECAY배가 되고, 판이 적으면 평균 가까이에 둔다(AUTO_WIDTH가 크면
# 덜 끌어당긴다). 실제 581판의 승패를 앞선 전적으로 맞히는 정도와, 단계의 세기를 잘못 적어 두었을 때도 반반을 지키는지(모의실험)를 함께 보고 골랐다.
AUTO_WINDOW = 20
AUTO_DECAY = 0.9
AUTO_WIDTH = 1.5
AUTO_SNAP = 0.1          # 어려움의 몫이 이보다 작으면 보통, 1에서 이만큼 안이면 어려움

# 강도 1의 값(ai.SAMPLING_TEMPERATURE, SHORTLIST_MARGIN, SHORTLIST_SIZE와 같다).
BASE_TEMPERATURE = 0.75
BASE_MARGIN = 2.5
BASE_TOP_K = 3
MATRIX_MIN_STRENGTH = 0.7


def _clamp(value, low, high):
    return max(low, min(high, value))


def rules_rating(strength):
    """규칙 AI의 강도 → 세기."""
    return WEAKEST_RATING + (RULES_RATING - WEAKEST_RATING) * (strength - MIN_STRENGTH) / (1.0 - MIN_STRENGTH)


def fixed_difficulty(level):
    level = level if level in LEVELS else NORMAL
    strength = LEVEL_STRENGTH[level]
    rating = {NORMAL: NORMAL_RATING, HARD: HARD_RATING}.get(level)
    return {'requested': level, 'level': level, 'strength': strength, 'rating': round(rules_rating(strength) if rating is None else rating, 2)}


def past_rating(level, started_at):
    """``ai_rating``를 남기기 전에 둔 판에서 AI의 세기. ``level``이 비어 있으면 규칙 AI뿐이던 때다."""
    if level == HARD:
        return HARD_RATING if started_at >= MIND_SINCE else OLD_HARD_RATING
    return fixed_difficulty(level)['rating'] if level in LEVELS else RULES_RATING


def player_skill(games):
    """AI를 상대한 판들로 어림한 실력. ``games``는 오래된 것부터 (AI의 세기, 플레이어가 이겼는지)."""
    games = [(float(rating), bool(won)) for rating, won in games][-AUTO_WINDOW:]
    skill = 0.0
    for _ in range(30):
        slope, curve = -skill / AUTO_WIDTH ** 2, 1 / AUTO_WIDTH ** 2
        for age, (rating, won) in enumerate(reversed(games)):
            weight, odds = AUTO_DECAY ** age, 1 / (1 + math.exp(rating - skill))
            slope += weight * (won - odds)
            curve += weight * odds * (1 - odds)
        skill += _clamp(slope / curve, -1.0, 1.0)
    return skill


def rated_difficulty(rating):
    """세기가 ``rating``인 AI. 규칙 AI(강도로 조절) → 보통 → 보통과 어려움을 섞은 AI → 어려움 순으로 세다."""
    share = (rating - NORMAL_RATING) / (HARD_RATING - NORMAL_RATING)
    if share >= 1.0 - AUTO_SNAP:
        return {**fixed_difficulty(HARD), 'requested': AUTO}
    if share > AUTO_SNAP:
        share = round(share, 2)
        # 레디마다 이 몫만큼 어려움으로, 나머지는 보통으로 낸다(``neural_ai.choose_neural_action``).
        return {
            **fixed_difficulty(NORMAL), 'requested': AUTO, 'fitted': True, 'rating': round(NORMAL_RATING + share * (HARD_RATING - NORMAL_RATING), 2),
            'options': {'neural': {**HARD_NEURAL, 'ease': round(1.0 - share, 2)}},
        }
    if rating >= (RULES_RATING + NORMAL_RATING) / 2:
        return {**fixed_difficulty(NORMAL), 'requested': AUTO}
    strength = round(_clamp(1.0 - (1.0 - MIN_STRENGTH) * (RULES_RATING - rating) / (RULES_RATING - WEAKEST_RATING), MIN_STRENGTH, 1.0), 3)
    return {'requested': AUTO, 'level': EASY, 'fitted': strength != LEVEL_STRENGTH[EASY], 'strength': strength, 'rating': round(rules_rating(strength), 2)}


def auto_difficulty(games):
    """최근 AI를 상대한 판들(``player_skill``)로 정한 난이도. 실력과 같은 세기의 AI를 준다."""
    games = list(games)[-AUTO_WINDOW:]
    if not games:
        return {**fixed_difficulty(NORMAL), 'requested': AUTO}
    skill = player_skill(games)
    return {**rated_difficulty(skill), 'basis': {'games': len(games), 'player_wins': sum(bool(won) for _rating, won in games), 'skill': round(skill, 2)}}


def resolve_difficulty(requested, games=None):
    """``requested``(auto/easy/normal/hard)와 AI를 상대한 판들(오래된 것부터 (AI의 세기, 이겼는지))로 정한 이번 게임의 난이도."""
    requested = requested if requested in CHOICES else AUTO
    return auto_difficulty(games or []) if requested == AUTO else fixed_difficulty(requested)


def next_difficulty(difficulty, games, won):
    """같은 세션에서 이어 두는 다음 게임의 난이도. 자동이면 다시 정하고, 고른 단계가 있으면 그대로다.

    ``games``는 그 플레이어의 전적이고, 로그인하지 않았으면 ``None``이다. 그때는 이 세션에서 둔 판만 본다(``played``에 쌓는다).
    """
    if not isinstance(difficulty, dict) or difficulty.get('requested') != AUTO:
        return difficulty
    if games is not None:
        return resolve_difficulty(AUTO, games)
    played = [*(difficulty.get('played') or []), [difficulty.get('rating', NORMAL_RATING), bool(won)]][-AUTO_WINDOW:]
    return {**resolve_difficulty(AUTO, played), 'played': played}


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
# 자동이 고르는 중간 단계는 HARD_NEURAL에 ``ease``(레디를 보통처럼 낼 확률)를 더한 것이다(``rated_difficulty``).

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
