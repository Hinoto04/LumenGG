from django.db import migrations
from django.utils import timezone


# 프로페테스(얼티밋) 발동이 요한 기술의 "사용"으로 처리되지 않아
# 레이디 카산드라(요한 기술의 사용 시 선언 변경)를 쓸 수 없었다.
# 자신을 브레이크한 뒤 선언 전에 사용 이벤트를 발생시킨다.
CODE = 'CB01-AT-034'
ABILITY_ID = 'cb01-at-034-n1'
USE_EVENT = {'op': 'emit_event', 'event': 'use', 'source_only': False}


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
            effects = ability.get('effects') or []
            ops = [effect.get('op') for effect in effects]
            if forwards and ops == ['break_card', 'guess_hand_parity']:
                effects.insert(1, dict(USE_EVENT))
                changed = True
            elif not forwards and USE_EVENT in effects:
                effects.remove(USE_EVENT)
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
    dependencies = [('card', '0049_yin_yang_awakening_no_double_harmony')]
    operations = [migrations.RunPython(forwards, backwards)]
