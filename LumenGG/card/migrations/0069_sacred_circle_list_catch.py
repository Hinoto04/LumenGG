from django.db import migrations
from django.utils import timezone


# 「세이크리드 서클」(DFR-AT-026) ② "사용 후, 이번 턴 리스트에서 팔라딘 혹은 성녀 효과가 있는 기술을
# 1장 사용할 수 있다". 기존 정의는 콤보에만 허가해, 서클 사용 후 FP 캐치에서 리스트의
# 블레이드 오브 상투스를 쓸 수 없었다. 캐치에도 허가한다(콤보와 1회 공유).
CODE = 'DFR-AT-026'
ABILITY_ID = 'dfr-at-026-n2'
LEGACY = ['combo']
WITH_CATCH = ['combo', 'catch']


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
            for effect in ability.get('effects') or []:
                if effect.get('op') == 'grant_flexible_use' and effect.get('contexts') == old:
                    effect['contexts'] = list(new)
                    changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, LEGACY, WITH_CATCH)


def backwards(apps, schema_editor):
    _replace(apps, WITH_CATCH, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0068_slap_and_crash_attached_host')]
    operations = [migrations.RunPython(forwards, backwards)]
