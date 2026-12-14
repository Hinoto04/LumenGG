import copy

from django.db import migrations
from django.utils import timezone


# 「어스름」(RFS-AT-011) ② "루멘 존의 [귀섬] 2장을 속도를 무시하고 2, 3콤보로 취급하여 사용할 수 있다".
# 기존 정의는 귀섬 한 장만 패의 기술 뒤에 3콤보로 끼워 넣는 것도 허용했다.
# use_together: 귀섬은 2·3콤보 두 칸을 함께 채울 때만 이 효과로 쓸 수 있다(제보 #61).
CODE = 'RFS-AT-011'
ABILITY_ID = 'rfs-at-011-n2'


def _effects(use_together):
    effect = {
        'op': 'modify_combo',
        'player': {'controller': True},
        'allow_zones': ['lumen'],
        'where': {'code': 'RFS-AT-002'},
        'min_combo': 2, 'max_combo': 3,
        'ignore_speed': True, 'damage_bonus': 500,
        'duration': 'battle',
    }
    if use_together:
        effect['use_together'] = True
    return [effect]


LEGACY = _effects(False)
TOGETHER = _effects(True)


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
    _replace(apps, LEGACY, TOGETHER)


def backwards(apps, schema_editor):
    _replace(apps, TOGETHER, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0065_slap_and_crash_drum_speeds_up')]
    operations = [migrations.RunPython(forwards, backwards)]
