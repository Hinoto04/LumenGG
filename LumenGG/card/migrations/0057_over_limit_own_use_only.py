from django.db import migrations
from django.utils import timezone


# 「오버 리밋」 ①「라이! 및 레피!명이 들어간 기술의 사용 후, 패나 리스트에서 기술
# 1장을 루멘 존으로 보낸다」는 특성이라 양쪽 플레이어의 사용 후 이벤트를 받는다.
# 니아 미러전에서 상대가 라이! 레피! 기술을 썼을 때 내 기술까지 루멘 존으로 보내던
# 문제를 막도록 이벤트 주체 조건을 더한다.
CODE = 'ST1-PS1'
ABILITY_ID = 'st1-ps1-n1'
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
            if not isinstance(condition, dict):
                continue
            if forwards:
                if condition.get('op') == 'all' and OWN_EVENT in (condition.get('conditions') or []):
                    continue
                ability['condition'] = {
                    'op': 'all', 'conditions': [dict(OWN_EVENT), condition],
                }
                changed = True
            else:
                conditions = condition.get('conditions') or []
                if (
                    condition.get('op') == 'all' and len(conditions) == 2
                    and conditions[0] == OWN_EVENT
                ):
                    ability['condition'] = conditions[1]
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
    dependencies = [('card', '0056_shooting_star_own_guard_only')]
    operations = [migrations.RunPython(forwards, backwards)]
