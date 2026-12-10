from django.db import migrations
from django.utils import timezone


# 「도펠슈베르터 츠바이」(CB03-AT-029) ② "콤보 시, 리스트에서 핀프 기술 1장을 획득하고 이 기술을 브레이크한다".
# 기존 정의는 자기 브레이크 뒤 콤보 처리를 중단해, 이 기술의 데미지(리볼버 런처 추가 데미지 포함)가 들어가지
# 않고 함께 제시한 다음 콤보 기술도 패로 돌아갔다. 다른 "콤보 시 자기 브레이크" 기술처럼 처리를 계속한다.
CODE = 'CB03-AT-029'
ABILITY_ID = 'cb03-at-029-n2'
SOURCE = {'path': 'context.source_card_instance_id'}


def _self_breaks(effects):
    for effect in effects or []:
        if not isinstance(effect, dict):
            continue
        if effect.get('op') == 'break_card' and effect.get('card_instance_id') == SOURCE:
            yield effect
        for key in ('then', 'else'):
            yield from _self_breaks(effect.get(key))


def _apply(apps, enabled):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            for effect in _self_breaks(ability.get('effects')):
                if bool(effect.get('continue_resolution')) == enabled:
                    continue
                if enabled:
                    effect['continue_resolution'] = True
                else:
                    effect.pop('continue_resolution', None)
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
    dependencies = [('card', '0062_garage_style_catch_lock_after_next_catch')]
    operations = [migrations.RunPython(forwards, backwards)]
