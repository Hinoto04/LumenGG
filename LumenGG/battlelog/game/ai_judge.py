"""판정 예측(``ai_preview.preview_battle``)에 카드 효과 중 판정을 바꾸는 흔한 꼴을 반영한다.

AI 대 AI 감사에서 기본 수치 예측과 엔진 판정이 다른(데미지가 바뀐) 배틀이 약 5%였고, 몇 장에
몰렸다(캐츠 머핀즈, 라이! 촙!, 패니 슬라이드, 커팅, 배드맨 퍼니시, 백스텝 …). 원인은 세 가지 꼴이다.

* 판정 전 효과: 조건(상대 카드의 위치·손발·속도)이 맞으면 내 FP를 얻거나 이 기술 속도가 빨라진다
  (캐츠 머핀즈 "상대가 7속도 이하 손 판정 공격이면 2FP", 패니 슬라이드 "상대가 상단이면 2 빨라짐").
* 판정 제한 ``defense_rules``: 회피·상쇄가 특정 조건에서만 된다(라이! 촙! "발 판정만 상쇄",
  속도·데미지 상한 등). 엔진 ``_defense_judgment_allowed``와 같은 순서로 본다.
* 판정 금지 ``prevent``: 지속 효과가 이 카드의 회피·상쇄·방어를 막는다(백스텝 "6속도 초과는 회피 불가").

``compile_judge``가 카드 정의를 위 세 가지로 줄이고, ``annotate_judge``가 관측의 카드에 ``judge``로 붙인다.
조건을 관측만으로 판단할 수 없으면 판정 전 효과는 적용하지 않고, 판정 제한은 허용으로 본다(낙관).
"""

from .effects import card_matches, condition_matches
from .engine import _fp_value

JUDGMENTS = ('dodge', 'clash', 'guard')
_cache = {}


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _controller(effect):
    player = effect.get('player') or {}
    return not player or bool(player.get('controller'))


def compile_judge(definition):
    """``{'before': [...], 'rules': [...], 'prevent': [...]}`` 또는 판정에 관계없는 카드면 ``None``."""
    definition = definition if isinstance(definition, dict) else {}
    rules = [rule for rule in definition.get('defense_rules') or [] if isinstance(rule, dict)]
    before, prevent = [], []
    for ability in definition.get('abilities') or []:
        if not isinstance(ability, dict):
            continue
        effects = [effect for effect in ability.get('effects') or [] if isinstance(effect, dict)]
        if ability.get('timing') == 'before_judgment' and ability.get('mode') in (None, 'mandatory'):
            fp = frame = 0.0
            for effect in effects:
                amount = effect.get('amount')
                if not isinstance(amount, (int, float)) or not _controller(effect):
                    continue
                if effect.get('op') == 'change_fp':
                    fp += amount
                elif (
                    effect.get('op') == 'modify_stat' and effect.get('stat') == 'frame'
                    and effect.get('target_card') in (None, 'event_card', 'source_card')
                ):
                    frame += amount
            if fp or frame:
                before.append({'condition': ability.get('condition'), 'fp': fp, 'frame': frame})
        if ability.get('mode') == 'continuous' and ability.get('timing') == 'function':
            for effect in effects:
                if effect.get('op') == 'prevent' and effect.get('kind') in JUDGMENTS and _controller(effect):
                    prevent.append({
                        'kind': effect['kind'],
                        'condition': effect.get('condition') or ability.get('condition'),
                    })
    if not (before or rules or prevent):
        return None
    return {'before': before, 'rules': rules, 'prevent': prevent}


def judge_profiles(ruleset):
    """``{code: {'judge': ..., 'body': ...}}`` (규칙마다 한 번 계산)."""
    cards = (ruleset or {}).get('cards') or {}
    key = (id(cards), (ruleset or {}).get('version'), len(cards))
    cached = _cache.get(key)
    if cached is None:
        cached = {}
        for code, card in cards.items():
            card = card or {}
            judge = compile_judge(card.get('effect_definition'))
            if judge or card.get('body'):
                cached[str(code)] = {'judge': judge, 'body': card.get('body')}
        _cache.clear()
        _cache[key] = cached
    return cached


def _walk_cards(value, visit):
    if isinstance(value, dict):
        if value.get('code') and ('type' in value or 'frame' in value):
            visit(value)
        for item in value.values():
            if isinstance(item, (dict, list)):
                _walk_cards(item, visit)
    elif isinstance(value, list):
        for item in value:
            _walk_cards(item, visit)


def annotate_judge(observation, ruleset):
    """관측의 카드(내 손패·리스트, 상대 기억·공개 카드)에 ``judge``와 손발 ``body``를 붙인다(제자리)."""
    profiles = judge_profiles(ruleset)

    def visit(card):
        entry = profiles.get(str(card.get('code')))
        if not entry:
            return
        if entry['judge'] and 'judge' not in card:
            card['judge'] = entry['judge']
        if entry['body'] and not card.get('body'):
            card['body'] = entry['body']

    _walk_cards(observation.get('state'), visit)
    _walk_cards(observation.get('memory'), visit)
    return observation


def _check(condition, card, other, *, default):
    """관측만으로 조건을 본다. 판단할 수 없으면 ``default``."""
    if condition in (None, True):
        return True
    context = {
        'source_card': card, 'opponent_card': other,
        'controller_speed': _number(card.get('frame'), 99.0),
        'opponent_speed': _number(other.get('frame'), 99.0),
    }
    try:
        return bool(condition_matches(condition, None, context))
    except Exception:  # 손패 수·상태 등 관측에 없는 값을 묻는 조건
        return default


def before_judgment(card, other):
    """``(이 카드 속도 변화, 내 FP 변화)``: 판정 전 효과 중 조건이 맞는 것의 합."""
    judge = (card or {}).get('judge') or {}
    frame = fp = 0.0
    for item in judge.get('before') or []:
        if _check(item.get('condition'), card, other, default=False):
            frame += item.get('frame') or 0.0
            fp += item.get('fp') or 0.0
    return frame, fp


def judgment_allowed(card, other, judgment, *, grant_only=False):
    """``card``(수비 또는 특수 판정 공격)의 ``judgment``가 ``other``(상대 공격)에게 되는가.

    엔진 ``_defense_judgment_allowed``·``_rule_blocked``와 같다. 비용은 따로 본다(``defense_cost_blocked``).
    """
    judge = (card or {}).get('judge') or {}
    for item in judge.get('prevent') or []:
        if item['kind'] == judgment and _check(item.get('condition'), card, other, default=False):
            return False
    rules = [
        rule for rule in judge.get('rules') or []
        if rule.get('judgment', 'dodge') == judgment
        and rule.get('position') in (None, other.get('pos'))
        and (not grant_only or rule.get('grant') is True)
    ]
    if not rules:
        return not grant_only
    speed = _number(other.get('frame'), 99.0)
    damage = _number(other.get('damage'))
    for rule in rules:
        if not _check(rule.get('condition'), card, other, default=True):
            continue
        if rule.get('min_speed') is not None and speed < _number(rule['min_speed']):
            continue
        if rule.get('max_speed') is not None and speed > _number(rule['max_speed']):
            continue
        if rule.get('min_damage') is not None and damage < _number(rule['min_damage']):
            continue
        if rule.get('max_damage') is not None and damage > _number(rule['max_damage']):
            continue
        if rule.get('min_hit') is not None and _fp_value(other.get('hit')) < _number(rule['min_hit']):
            continue
        if rule.get('hit_values') and other.get('hit') not in rule['hit_values']:
            continue
        if rule.get('where'):
            try:
                if not card_matches(other, rule['where']):
                    continue
            except Exception:
                pass
        return True
    return False
