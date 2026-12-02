from django.db import migrations
from django.utils import timezone


# 슈팅스타 ①「[[state:saintess]]: 방어 및 상쇄 시, 패의 이 기술을 공개할 수 있다」는
# 패에서 반응하는 효과라 상대가 방어·상쇄했을 때도 이벤트를 받는다. 이 카드 주인이
# 방어·상쇄했을 때만 발동하도록 이벤트 주체 조건을 더한다(상대 다운 가드에 방어당한
# 강철의 신앙으로 슈팅스타를 캐치하던 문제).
CODE = 'CB02-AT-035'
ABILITY_ID = 'cb02-at-035-n1'
OWN_EVENT = {
    'op': 'equals', 'left': 'context.event_controller',
    'right': {'controller': True},
}


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            condition = ability.get('condition')
            if not isinstance(condition, dict) or condition.get('op') != 'all':
                continue
            conditions = list(condition.get('conditions') or [])
            if forwards and OWN_EVENT not in conditions:
                condition['conditions'] = [dict(OWN_EVENT), *conditions]
                changed = True
            elif not forwards and OWN_EVENT in conditions:
                condition['conditions'] = [item for item in conditions if item != OWN_EVENT]
                changed = True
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
    dependencies = [('card', '0055_hidden_bond_spenders_and_saintess_catch_return')]
    operations = [migrations.RunPython(forwards, backwards)]
