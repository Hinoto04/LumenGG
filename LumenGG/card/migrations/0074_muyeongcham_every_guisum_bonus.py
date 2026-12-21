from django.db import migrations
from django.utils import timezone


# 「극검 -무영참-」(RFS-AT-001) ① "그 후, 이번 턴 캐치하는 [귀섬]의 데미지+100"은 이번 턴
# 캐치하는 모든 귀섬에 적용한다. 기존 예약은 첫 귀섬 캐치에서 소모돼 두 번째 귀섬부터
# +100을 받지 못했다. 예약에 repeat를 더해 턴 끝까지 남긴다.
CODE = 'RFS-AT-001'
ABILITY_ID = 'rfs-at-001-n1'
WHEN = {
    'event': 'catch', 'controller': 'self',
    'where_event_card': {'code': 'RFS-AT-002'},
}


def _walk(effects, repeat):
    changed = False
    for effect in effects or []:
        if not isinstance(effect, dict):
            continue
        if effect.get('op') == 'schedule' and effect.get('when') == WHEN:
            if repeat and effect.get('repeat') is not True:
                effect['repeat'] = True
                changed = True
            elif not repeat and 'repeat' in effect:
                effect.pop('repeat')
                changed = True
        for key in ('then', 'else', 'effects'):
            if isinstance(effect.get(key), list) and _walk(effect[key], repeat):
                changed = True
    return changed


def _apply(apps, repeat):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and _walk(ability.get('effects'), repeat):
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _apply(apps, True)


def backwards(apps, schema_editor):
    _apply(apps, False)


class Migration(migrations.Migration):
    dependencies = [('card', '0073_safety_distance_allows_ready')]
    operations = [migrations.RunPython(forwards, backwards)]
