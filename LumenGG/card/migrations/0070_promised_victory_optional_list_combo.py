from django.db import migrations
from django.utils import timezone


# 「약속된 승리를 위하여」(LMI-AT-008) ② "콤보 시, 리스트에서 성녀 효과가 있는 기술 1장을
# 사용할 수 있다". 기존 정의는 받아들이면 다음 콤보 카드를 리스트 카드로 강제해, 리스트
# 카드로 이어 갈 수 없을 때 패 콤보까지 건너뛰었다. 허가로만 두어(optional_followup)
# 패의 기술로 잇거나 콤보를 끝낼 수 있게 한다.
CODE = 'LMI-AT-008'
ABILITY_ID = 'lmi-at-008-n2'


def _apply(apps, optional):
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
                if (
                    effect.get('op') != 'modify_combo'
                    or effect.get('allow_zones') != ['list']
                    or effect.get('requires_followup') is not True
                ):
                    continue
                if optional and effect.get('optional_followup') is not True:
                    effect['optional_followup'] = True
                    changed = True
                elif not optional and 'optional_followup' in effect:
                    effect.pop('optional_followup')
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
    dependencies = [('card', '0069_sacred_circle_list_catch')]
    operations = [migrations.RunPython(forwards, backwards)]
