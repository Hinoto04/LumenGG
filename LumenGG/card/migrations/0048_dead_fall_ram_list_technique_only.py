import copy

from django.db import migrations
from django.utils import timezone


# 데드 폴 램 ②가 리스트의 거미 토큰(상대 이제벨이 놓은 것)까지 브레이크 대상으로 삼았고,
# 브레이크하지 않아도 체력 400을 회복했다. 리스트의 "기술"만 고르고,
# 브레이크했을 때만 회복하도록 바꾼다.
CODE = 'CB02-AT-044'
ABILITY_ID = 'cb02-at-044-n2'
NEW_EFFECTS = [{
    'op': 'request_choice', 'player': {'controller': True},
    'prompt': '브레이크할 리스트의 기술을 선택하세요.',
    'selector': {
        'kind': 'card', 'player': {'controller': True},
        'zones': ['list'], 'min': 1, 'max': 1,
        'where': {'is_technique': True},
        'as_operation': 'break_card',
    },
    'default': [], 'selection_key': 'cb02_at_044_target',
    'then': [
        {'op': 'break_card', 'selection_key': 'cb02_at_044_target'},
        {'op': 'change_hp', 'player': {'controller': True}, 'amount': 400},
    ],
}]
AVAILABILITY = {
    'kind': 'card', 'player': {'controller': True},
    'zones': ['list'], 'min': 1, 'where': {'is_technique': True},
}
OLD_EFFECTS = [
    {
        'op': 'request_choice', 'player': {'controller': True},
        'prompt': '효과 대상 기술을 선택하세요.',
        'selector': {
            'kind': 'card', 'player': {'controller': True},
            'zones': ['list'], 'min': 1, 'max': 1,
            'as_operation': 'break_card',
        },
        'default': [], 'selection_key': 'draft_selected_2',
        'then': [{'op': 'break_card', 'selection_key': 'draft_selected_2'}],
    },
    {'op': 'change_hp', 'player': {'controller': True}, 'amount': 400},
]


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    old, new = (OLD_EFFECTS, NEW_EFFECTS) if forwards else (NEW_EFFECTS, OLD_EFFECTS)
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID or ability.get('effects') != old:
                continue
            ability['effects'] = copy.deepcopy(new)
            if forwards:
                ability['availability_selector'] = copy.deepcopy(AVAILABILITY)
            else:
                ability.pop('availability_selector', None)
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
    dependencies = [('card', '0047_calling_card_token_keys')]
    operations = [migrations.RunPython(forwards, backwards)]
