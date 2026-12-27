from django.db import migrations
from django.utils import timezone


# 「파키 디펜스」(ST3-010) ②는 이번 배틀에 낸 카드일 때만 적용하고, 콤보 타임 전체에서 1장만
# 데미지 보정을 무시하게 한다(Q&A 334·542·592). 전부터 리스트에 있던 카드가 상대 콤보마다
# 발동하고, 4콤보 이후로 이을 때마다 다시 보정을 무시하던 문제.
CODE = 'ST3-010'
ABILITY_ID = 'st3-010-opponent-combo'
OLD_CONDITION = {
    'op': 'equals', 'left': 'context.event_controller',
    'right': {'opponent': True},
}
NEW_CONDITION = {
    'op': 'all',
    'conditions': [
        OLD_CONDITION,
        {
            'op': 'any',
            'conditions': [
                {
                    'op': 'equals',
                    'left': f'engine.battle.{side}.instance_id',
                    'right': {'path': 'context.source_card_instance_id'},
                }
                for side in ('p1', 'p2')
            ],
        },
    ],
}
USAGE = {
    'usage_key': 'st3-010-opponent-ignore-penalty',
    'usage_key_source_scoped': True,
    'usage_scope': 'combo',
    'max_uses': 1,
}


def _apply(apps, old_condition, new_condition, change_effect):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID or ability.get('condition') != old_condition:
                continue
            ability['condition'] = new_condition
            ability['effects'] = [
                change_effect(effect) if effect.get('op') == 'modify_combo' else effect
                for effect in ability.get('effects') or []
            ]
            changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _apply(apps, OLD_CONDITION, NEW_CONDITION, lambda effect: {**effect, **USAGE})


def backwards(apps, schema_editor):
    _apply(apps, NEW_CONDITION, OLD_CONDITION, lambda effect: {
        key: value for key, value in effect.items() if key not in USAGE
    })


class Migration(migrations.Migration):
    dependencies = [('card', '0079_admin_labels')]
    operations = [migrations.RunPython(forwards, backwards)]
