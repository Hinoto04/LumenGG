from django.db import migrations
from django.utils import timezone


# 「디베르티스망」(CRS-AT-037) ② "이 기술 외 콤보에 사용한 〈발〉 혹은 〈손〉판정 기술"은
# 이번 콤보에서 이미 쓴 기술을 다시 잇는 허가다. 기존 정의는 재사용 허용이 없어
# 1콤보(시동) 기술만 이을 수 있었고, 2콤보 이후에 쓴 기술(포르티시모 등)은 고를 수 없어
# 콤보 타임이 바로 끝났다. modify_combo에 재사용 허용과 1회 사용 키를 더한다.
CODE = 'CRS-AT-037'
ABILITY_ID = 'crs-at-037-n2'
REUSE = {
    'allow_reuse': True,
    'usage_key': 'crs-at-037-reuse',
    'usage_key_source_scoped': True,
    'usage_scope': 'battle',
    'max_uses': 1,
}


def _target(effect):
    return (
        isinstance(effect, dict) and effect.get('op') == 'modify_combo'
        and effect.get('end_after_use') and effect.get('return_to_hand_after_use')
    )


def _apply(apps, forward):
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
                if not _target(effect):
                    continue
                for key, value in REUSE.items():
                    if forward and effect.get(key) != value:
                        effect[key] = value
                        changed = True
                    elif not forward and key in effect:
                        effect.pop(key)
                        changed = True
                if forward and changed:
                    # 초안과 같은 키 순서(duration 마지막)를 유지한다.
                    effect['duration'] = effect.pop('duration', 'battle')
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
    dependencies = [('card', '0074_muyeongcham_every_guisum_bonus')]
    operations = [migrations.RunPython(forwards, backwards)]
