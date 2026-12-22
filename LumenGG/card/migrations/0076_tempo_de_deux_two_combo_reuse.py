from django.db import migrations
from django.utils import timezone


# 「템포 드 두」(CB02-AT-026) ① "배틀 존의 이 기술을 다른 비올라 기술 뒤에 이을 수 있다"는
# 콤보 순서를 제한하지 않는다. 히트 후 비올라 기술로 캐치해 콤보 타임에 들어가면 캐치한
# 기술이 1콤보이므로 2콤보로 쓸 수 있어야 하는데, 정의가 최소 3콤보로 되어 있었다.
CODE = 'CB02-AT-026'
USAGE_KEY = 'cb02-at-026-battle-reuse'


def _apply(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for rule in definition.get('combo_rules') or []:
            if (
                isinstance(rule, dict) and rule.get('usage_key') == USAGE_KEY
                and rule.get('min_combo') == old
            ):
                rule['min_combo'] = new
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _apply(apps, 3, 2)


def backwards(apps, schema_editor):
    _apply(apps, 2, 3)


class Migration(migrations.Migration):
    dependencies = [('card', '0075_divertissement_reuses_used_combo')]
    operations = [migrations.RunPython(forwards, backwards)]
