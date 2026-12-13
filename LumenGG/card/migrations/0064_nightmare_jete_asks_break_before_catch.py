import copy

from django.db import migrations
from django.utils import timezone


# 「나이트메어 주테」(UNC-AT-037) ① "그 경우, 이 기술을 브레이크한다면 캐치한 기술은 은연을 소모하지 않는다".
# 기존 정의는 캐치 기술마다 「원본 브레이크」 변형을 제시해 캐치 기술을 고른 뒤 브레이크했으므로, 그 브레이크로
# 리스트에 보충된 기술은 고를 수 없었다. 캐치 기술을 고르기 전에 브레이크 여부를 묻도록 바꾼다.
CODE = 'UNC-AT-037'
ABILITY_ID = 'unc-at-037-n1'
WHERE = {'is_technique': True, 'consumes_counter': 'hidden_bond'}
LEGACY = [{
    'op': 'grant_catch', 'player': {'controller': True},
    'allow_zones': ['list'], 'where': WHERE,
    'counter_exemption_on_source_break': {'counter': 'hidden_bond'},
}]


def _grant(exempt):
    grant = {
        'op': 'grant_catch', 'player': {'controller': True},
        'allow_zones': ['list'], 'where': copy.deepcopy(WHERE),
    }
    if exempt:
        grant['counter_exemption'] = {'counter': 'hidden_bond'}
    return grant


ASK_BREAK = [{
    'op': 'choose_effect', 'player': {'controller': True},
    'prompt': '나이트메어 주테를 브레이크할까요? 브레이크하면 캐치한 기술은 은연을 소모하지 않습니다.',
    'default': 'keep',
    'options': [
        {
            'id': 'break',
            'label': '브레이크한다 (캐치한 기술은 은연을 소모하지 않음)',
            'effects': [
                {
                    'op': 'break_card',
                    'card_instance_id': {'path': 'context.source_card_instance_id'},
                    'result_key': 'unc_at_037_broken',
                },
                {
                    'op': 'conditional',
                    'condition': {
                        'op': 'gte',
                        'left': {'op': 'selection_count', 'selection_key': 'unc_at_037_broken'},
                        'right': 1,
                    },
                    'then': [_grant(True)],
                    'else': [_grant(False)],
                },
            ],
        },
        {
            'id': 'keep', 'label': '브레이크하지 않는다',
            'effects': [_grant(False)],
        },
    ],
}]


def _replace(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and ability.get('effects') == old:
                ability['effects'] = copy.deepcopy(new)
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, LEGACY, ASK_BREAK)


def backwards(apps, schema_editor):
    _replace(apps, ASK_BREAK, LEGACY)


class Migration(migrations.Migration):
    dependencies = [('card', '0063_doppelschwerter_zwei_combo_continues_after_self_break')]
    operations = [migrations.RunPython(forwards, backwards)]
