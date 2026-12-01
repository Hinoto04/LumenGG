import copy

from django.db import migrations
from django.utils import timezone


# 음양각성 ②「팔괘엔진의 조화 효과를 모두 적용한다」가 팔괘엔진에서 이미 고른 조화 효과를
# 한 번 더 적용해, 데미지 효과를 고르면 타오 기술 데미지가 +200, FP 효과를 고르면
# 루멘 페이즈에 2FP가 되었다. 팔괘엔진에서 고르지 않은 조화 효과만 더한다.
CODE = 'DFR-AT-023'
HARMONY = {'op': 'has_state', 'player': {'controller': True}, 'state': 'harmony'}
NOT_DAMAGE = {'op': 'not', 'condition': {
    'op': 'has_state', 'player': {'controller': True}, 'state': 'harmony_damage',
}}
NOT_FP = {'op': 'not', 'condition': {
    'op': 'has_state', 'player': {'controller': True}, 'state': 'harmony_fp',
}}
FP_ONE = {'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}
FP_GUARDED = {'op': 'conditional', 'condition': NOT_FP, 'then': [FP_ONE], 'else': []}


def _forward_ability(ability):
    ability_id = ability.get('id')
    if ability_id == 'dfr-at-023-n1':
        effects = ability.get('effects') or []
        then = (effects[1].get('then') if len(effects) == 2 else None) or []
        if then and then[0] == FP_ONE:
            then[0] = copy.deepcopy(FP_GUARDED)
            return True
    elif ability_id == 'dfr-at-023-n2-harmony-damage':
        if ability.get('condition') == HARMONY:
            ability['condition'] = {'op': 'all', 'conditions': [
                copy.deepcopy(HARMONY), copy.deepcopy(NOT_DAMAGE),
            ]}
            return True
    elif ability_id == 'dfr-at-023-n2-harmony-fp':
        conditions = (ability.get('condition') or {}).get('conditions')
        if isinstance(conditions, list) and NOT_FP not in conditions:
            conditions.append(copy.deepcopy(NOT_FP))
            return True
    return False


def _backward_ability(ability):
    ability_id = ability.get('id')
    if ability_id == 'dfr-at-023-n1':
        effects = ability.get('effects') or []
        then = (effects[1].get('then') if len(effects) == 2 else None) or []
        if then and then[0] == FP_GUARDED:
            then[0] = copy.deepcopy(FP_ONE)
            return True
    elif ability_id == 'dfr-at-023-n2-harmony-damage':
        if ability.get('condition') == {'op': 'all', 'conditions': [HARMONY, NOT_DAMAGE]}:
            ability['condition'] = copy.deepcopy(HARMONY)
            return True
    elif ability_id == 'dfr-at-023-n2-harmony-fp':
        conditions = (ability.get('condition') or {}).get('conditions')
        if isinstance(conditions, list) and NOT_FP in conditions:
            conditions.remove(NOT_FP)
            return True
    return False


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    change = _forward_ability if forwards else _backward_ability
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            changed = change(ability) or changed
        if not changed:
            continue
        card.effect_definition = definition
        card.effect_revision = int(card.effect_revision or 0) + 1
        card.effect_updated_at = timezone.now()
        card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _update(apps, True)


def backwards(apps, schema_editor):
    _update(apps, False)


class Migration(migrations.Migration):
    dependencies = [('card', '0048_dead_fall_ram_list_technique_only')]
    operations = [migrations.RunPython(forwards, backwards)]
