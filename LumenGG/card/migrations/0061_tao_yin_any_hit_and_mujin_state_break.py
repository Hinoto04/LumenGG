import copy

from django.db import migrations
from django.utils import timezone


# 1) 「팔괘엔진」(UNC-PS-001) 음 상태: "히트 시, 자신은 1FP를 얻는다"는 타오 기술에 한정하지 않는다.
#    기존 정의는 히트한 기술이 <타오> 기술일 때만 1FP를 주어 중립 기술 히트에는 적용되지 않았다.
# 2) 「음양순환극 무진」(CB01-AT-025): "음 혹은 양 카운터 중 어느 쪽이든 0개일 때, 이 기술을
#    브레이크한다"는 상태 조건이다. 운영 정의는 카운터가 0으로 "바뀔 때"만 확인해, 적용할 때 이미
#    0개인 카운터가 있으면 브레이크되지 않고 계속 적용되었다. 현재 초안(e5b5941: 유발 타이밍마다
#    적용 선택, 모든 유발 효과 해결 후 state_check로 브레이크 확인)으로 바꾼다.
TAO_PASSIVE = 'UNC-PS-001'
YIN_HIT = 'unc-ps-001-yin-hit'
TAO_ONLY = {
    'op': 'card_matches',
    'card': {'path': 'context.event_card'},
    'where': {'character_key': 'tao'},
}
MUJIN = 'CB01-AT-025'
MUJIN_ABILITIES = [{'id': 'cb01-at-025-n1-activate',
  'label': '무진 적용(체력 3000 이하, 적용하면 그때부터 적용)',
  'kind': 'effect',
  'mode': 'optional',
  'timing': 'function',
  'visibility': 'public',
  'draft': False,
  'draft_compiled': True,
  'active_zones': ['ultimate'],
  'trigger': {'event': 'hp_changed',
              'events': ['game_start', 'phase_start', 'hp_changed'],
              'with_other_triggers': True},
  'recheck_condition': True,
  'condition': {'op': 'all',
                'conditions': [{'op': 'lte', 'left': 'context.controller_hp', 'right': 3000},
                               {'op': 'not',
                                'condition': {'op': 'has_state',
                                              'player': {'controller': True},
                                              'state': 'mujin_active'}},
                               {'op': 'any',
                                'conditions': [{'op': 'not_equals',
                                                'left': 'context.event_type',
                                                'right': 'hp_changed'},
                                               {'op': 'equals',
                                                'left': 'context.player',
                                                'right': {'controller': True}}]}]},
  'effects': [{'op': 'gain_state',
               'player': {'controller': True},
               'state': 'mujin_active',
               'label': '무진 적용'}]},
 {'id': 'cb01-at-025-n1-break',
  'label': '무진 적용 중 음·양 카운터 중 하나가 0개면 이 카드 브레이크',
  'kind': 'effect',
  'mode': 'mandatory',
  'timing': 'result',
  'visibility': 'public',
  'draft': False,
  'draft_compiled': True,
  'active_zones': ['ultimate'],
  'trigger': {'event': 'state_check'},
  'recheck_condition': True,
  'condition': {'op': 'all',
                'conditions': [{'op': 'lte', 'left': 'context.controller_hp', 'right': 3000},
                               {'op': 'has_state',
                                'player': {'controller': True},
                                'state': 'mujin_active'},
                               {'op': 'any',
                                'conditions': [{'op': 'not',
                                                'condition': {'op': 'counter_at_least',
                                                              'player': {'controller': True},
                                                              'counter': 'yin',
                                                              'value': 1}},
                                               {'op': 'not',
                                                'condition': {'op': 'counter_at_least',
                                                              'player': {'controller': True},
                                                              'counter': 'yang',
                                                              'value': 1}}]}]},
  'effects': [{'op': 'break_card'}]}]


def _save(card, definition):
    card.effect_definition = definition
    card.effect_revision = int(card.effect_revision or 0) + 1
    card.effect_updated_at = timezone.now()
    card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def _update_yin_hit(Card, forwards):
    for card in Card.objects.filter(code=TAO_PASSIVE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != YIN_HIT:
                continue
            conditions = (ability.get('condition') or {}).get('conditions')
            if not isinstance(conditions, list):
                continue
            if forwards and TAO_ONLY in conditions:
                conditions.remove(TAO_ONLY)
                changed = True
            elif not forwards and TAO_ONLY not in conditions:
                conditions.append(copy.deepcopy(TAO_ONLY))
                changed = True
        if changed:
            _save(card, definition)


def _replace_mujin(Card):
    for card in Card.objects.filter(code=MUJIN):
        definition = card.effect_definition
        if not isinstance(definition, dict) or not definition.get('abilities'):
            continue
        source_refs = definition.get('source_refs') or {}
        abilities = []
        for ability in MUJIN_ABILITIES:
            ability = copy.deepcopy(ability)
            ability['source_refs'] = copy.deepcopy(source_refs)
            abilities.append(ability)
        if definition.get('abilities') == abilities:
            continue
        definition['abilities'] = abilities
        _save(card, definition)


def forwards(apps, schema_editor):
    Card = apps.get_model('card', 'Card')
    _update_yin_hit(Card, True)
    _replace_mujin(Card)


def backwards(apps, schema_editor):
    # 무진의 예전 정의는 되돌리지 않는다(브레이크되지 않는 버그였다).
    _update_yin_hit(apps.get_model('card', 'Card'), False)


class Migration(migrations.Migration):
    dependencies = [('card', '0060_winter_fangs_opponent_picks')]
    operations = [migrations.RunPython(forwards, backwards)]
