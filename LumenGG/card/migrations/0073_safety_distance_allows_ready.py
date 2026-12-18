from django.db import migrations
from django.utils import timezone


# 「세이프티 디스턴스」(CB03-AT-034) ① "이번 턴 상대는 추가로 카드를 사용할 수 없다."는 레디에는
# 적용하지 않는다(운영진 재정, Q-AUTO-036). 엔드리스 발라레로 레디 페이즈를 다시 진행하면
# 상대는 레디할 수 있어야 한다. 카드 사용 금지에 except_use_contexts ['ready']를 더한다.
CODE = 'CB03-AT-034'
ABILITY_ID = 'cb03-at-034-n1'
LEGACY = {
    'op': 'prevent', 'kind': 'use_card',
    'player': {'opponent': True}, 'duration': 'turn',
}
READY_EXEMPT = {**LEGACY, 'except_use_contexts': ['ready']}


def _walk(effects, old, new):
    changed = False
    for index, effect in enumerate(effects or []):
        if not isinstance(effect, dict):
            continue
        if effect == old:
            effects[index] = dict(new)
            changed = True
            continue
        for key in ('then', 'else', 'effects'):
            if isinstance(effect.get(key), list) and _walk(effect[key], old, new):
                changed = True
    return changed


def _replace(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and _walk(ability.get('effects'), old, new):
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, LEGACY, READY_EXEMPT)


def backwards(apps, schema_editor):
    _replace(apps, READY_EXEMPT, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0072_providence_opponent_combo_break')]
    operations = [migrations.RunPython(forwards, backwards)]
