from django.db import migrations
from django.utils import timezone


# 별빛의 아이 ②는 강제 효과다. 체력 2500 이하의 루멘 페이즈마다 배치할 빛의 루멘을
# 묻던 선택을 없애고 사이드 덱의 빛의 루멘을 바로 루멘 존에 배치한다.
CODE = 'DFR-AT-027'
ABILITY_ID = 'dfr-at-027-n2'
SELECTION_KEY = 'dfr_at_027_place_light_lumen'
SELECTOR = {
    'kind': 'card', 'player': {'controller': True},
    'zones': ['side'], 'min': 1, 'max': 1,
    'where': {'code': 'LMI-AT-001'},
    'as_operation': 'move_card', 'to_zone': 'lumen',
}
FORCED = [{'op': 'move_card', 'selector': SELECTOR, 'to_zone': 'lumen'}]
CHOICE = [{
    'op': 'request_choice', 'player': {'controller': True},
    'prompt': '루멘 존에 배치할 빛의 루멘을 선택하세요.',
    'selector': SELECTOR, 'default': [], 'selection_key': SELECTION_KEY,
    'then': [{'op': 'move_card', 'selection_key': SELECTION_KEY, 'to_zone': 'lumen'}],
}]


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    before, after = (CHOICE, FORCED) if forwards else (FORCED, CHOICE)
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and ability.get('effects') == before:
                ability['effects'] = [dict(item) for item in after]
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
    dependencies = [('card', '0052_grand_legions_choose_effects')]
    operations = [migrations.RunPython(forwards, backwards)]
