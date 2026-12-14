import copy

from django.db import migrations
from django.utils import timezone


# 「슬랩&크래시」(CB03-AT-032) ② "세트된 기술 중 [드럼] 효과가 있다면 이 기술의 속도가 2 빨라진다".
# 기존 정의는 속도(frame)에 +2를 더해 오히려 2 느려졌다. 빨라지는 것은 -2다.
CODE = 'CB03-AT-032'
ABILITY_ID = 'cb03-at-032-n2'


def _effects(amount):
    return [{
        'op': 'modify_stat', 'player': {'controller': True},
        'stat': 'frame', 'amount': amount, 'duration': 'battle',
    }]


LEGACY = _effects(2)
SPEED_UP = _effects(-2)


def _replace(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and ability.get('effects') == old:
                ability['effects'] = copy.deepcopy(new)
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, LEGACY, SPEED_UP)


def backwards(apps, schema_editor):
    _replace(apps, SPEED_UP, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0064_nightmare_jete_asks_break_before_catch')]
    operations = [migrations.RunPython(forwards, backwards)]
