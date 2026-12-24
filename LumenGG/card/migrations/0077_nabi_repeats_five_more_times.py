from django.db import migrations
from django.utils import timezone


# 「N.A.B.I」(DFR-AT-033) ① "이 효과는 5번까지 반복할 수 있다"는 처음 한 번을 뺀 반복의 수다.
# 모두 6번 추측할 수 있어야 하는데 정의가 처음을 포함해 5번으로 되어 있었다(Q-AUTO-038).
CODE = 'DFR-AT-033'
ABILITY_ID = 'dfr-at-033-n1'


def _apply(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            for effect in ability.get('effects') or [] if ability.get('id') == ABILITY_ID else []:
                if effect.get('op') == 'guess_hand_parity' and effect.get('max_attempts') == old:
                    effect['max_attempts'] = new
                    changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _apply(apps, 5, 6)


def backwards(apps, schema_editor):
    _apply(apps, 6, 5)


class Migration(migrations.Migration):
    dependencies = [('card', '0076_tempo_de_deux_two_combo_reuse')]
    operations = [migrations.RunPython(forwards, backwards)]
