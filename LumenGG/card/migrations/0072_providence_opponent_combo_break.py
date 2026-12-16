from django.db import migrations
from django.utils import timezone


# 「섭리의 궤」(CB02-AT-002) ① "자신의 기술이 브레이크 될 때마다 리스트에서 1장을 획득할 수 있다.
# 이 효과는 콤보 타임 중에는 적용하지 않는다." 기존 정의는 상대의 콤보 타임(예: 상대 카운터 <콤보>
# 뒤 자신의 기술이 사용 후 브레이크)에도 적용하지 않았다. 자신의 콤보 타임만 제외한다(Q-AUTO-035).
CODE = 'CB02-AT-002'
ABILITY_ID = 'cb02-at-002-n1'
LEGACY = [
    {'op': 'equals', 'left': {'path': 'engine.combo'}, 'right': None},
    {'op': 'not_equals', 'left': {'path': 'engine.combo_time'}, 'right': True},
]
OWN_COMBO_TIME = [
    {'op': 'not', 'condition': {'op': 'in_own_combo_time', 'player': {'controller': True}}},
]


def _replace(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            condition = ability.get('condition') or {}
            conditions = condition.get('conditions')
            if condition.get('op') != 'all' or not isinstance(conditions, list):
                continue
            size = len(old)
            for index in range(len(conditions) - size + 1):
                if conditions[index:index + size] == old:
                    conditions[index:index + size] = [dict(item) for item in new]
                    changed = True
                    break
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, LEGACY, OWN_COMBO_TIME)


def backwards(apps, schema_editor):
    _replace(apps, OWN_COMBO_TIME, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0071_mueijan_guisum_bonus_without_move')]
    operations = [migrations.RunPython(forwards, backwards)]
