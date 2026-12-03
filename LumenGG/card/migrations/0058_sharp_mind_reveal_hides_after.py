from django.db import migrations
from django.utils import timezone


# 「샤프 마인드」 ①「...그 경우 서로의 패를 보여주고 자신의 FP가 불리할 경우 1FP를
# 얻는다」의 공개는 그 자리에서 보여 주는 것이다. 기존 정의는 패를 앞면으로 바꾼 뒤
# 되돌리지 않아 서로의 패가 다음 턴 이후까지 계속 공개되었다. 원래 뒷면이던 패를
# 기억해 두었다가 처리 후 다시 뒷면으로 돌린다(세이크리드 서클과 같은 방식).
CODE = 'PMP-AT-049'
ABILITY_ID = 'pmp-at-049-n1'
HIDDEN_KEYS = (
    ('controller', 'pmp_at_049_own_hidden_hand'),
    ('opponent', 'pmp_at_049_opponent_hidden_hand'),
)
CAPTURES = [
    {
        'op': 'capture_selection',
        'selector': {
            'kind': 'card', 'player': {side: True},
            'zones': ['hand'], 'where': {'face_up': False},
        },
        'selection_key': key,
    }
    for side, key in HIDDEN_KEYS
]
HIDES = [{'op': 'hide', 'selection_key': key} for _side, key in HIDDEN_KEYS]


def _reveal_branches(value):
    if isinstance(value, dict):
        branch = value.get('then')
        if isinstance(branch, list) and sum(
            isinstance(node, dict) and node.get('op') == 'reveal'
            for node in branch
        ) == 2:
            yield value
        for child in value.values():
            yield from _reveal_branches(child)
    elif isinstance(value, list):
        for child in value:
            yield from _reveal_branches(child)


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
            for node in _reveal_branches(ability.get('effects')):
                branch = node['then']
                has_hide = any(item in branch for item in HIDES)
                if forwards and not has_hide:
                    node['then'] = [*CAPTURES, *branch, *HIDES]
                    changed = True
                elif not forwards and has_hide:
                    node['then'] = [
                        item for item in branch
                        if item not in CAPTURES and item not in HIDES
                    ]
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
    dependencies = [('card', '0057_over_limit_own_use_only')]
    operations = [migrations.RunPython(forwards, backwards)]
