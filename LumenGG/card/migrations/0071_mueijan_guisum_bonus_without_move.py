from django.db import migrations
from django.utils import timezone


# 「극검 -무영참-」(RFS-AT-001) ① Q-AUTO-034 답변: 사이드 덱에 귀섬이 없어도 발동하고,
# 귀섬을 0장 옮겨도 "그 후, 이번 턴 캐치하는 귀섬의 데미지+100"은 적용된다.
# 기존 정의는 1장 이상 옮긴 경우에만 보너스를 예약했다.
CODE = 'RFS-AT-001'
ABILITY_ID = 'rfs-at-001-n1'
MOVED_KEY = 'rfs_at_001_hit_guisum_moved'


def _gate(schedule):
    return {
        'op': 'conditional',
        'condition': {
            'op': 'gte',
            'left': {'op': 'selection_count', 'selection_key': MOVED_KEY},
            'right': 1,
        },
        'then': [schedule],
        'else': [],
    }


def _is_bonus(effect):
    return (
        isinstance(effect, dict) and effect.get('op') == 'schedule'
        and (effect.get('when') or {}).get('where_event_card') == {'code': 'RFS-AT-002'}
    )


def _apply(apps, ungate):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            for effect in ability.get('effects') or []:
                if effect.get('op') != 'request_choice':
                    continue
                steps = effect.get('then') or []
                for index, step in enumerate(steps):
                    if ungate:
                        if (
                            isinstance(step, dict) and step.get('op') == 'conditional'
                            and step.get('condition') == _gate({})['condition']
                            and len(step.get('then') or []) == 1
                            and _is_bonus(step['then'][0])
                            and not step.get('else')
                        ):
                            steps[index] = step['then'][0]
                            changed = True
                    elif _is_bonus(step):
                        steps[index] = _gate(step)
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
    dependencies = [('card', '0070_promised_victory_optional_list_combo')]
    operations = [migrations.RunPython(forwards, backwards)]
