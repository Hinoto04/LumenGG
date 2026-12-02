from django.db import migrations
from django.utils import timezone


# 나이트메어 주테 ①·그랑 크레센도 ①의 「[[token:hidden_bond]]카운터를 소모하는 기술」은
# 은연을 언급만 하는 기술(아리나 바트망처럼 은연이 있는지만 보는 기술)이 아니라
# 은연을 실제로 소모하는 기술이다.
HIDDEN_BOND_CODES = ('UNC-AT-037', 'AWL-AT-044')
OLD_WHERE = {'is_technique': True, 'text_contains': '[[token:hidden_bond]]'}
NEW_WHERE = {'is_technique': True, 'consumes_counter': 'hidden_bond'}

# 나의 영혼은 성녀를 위해 ②의 「캐치한 기술의 데미지+200, 사용한 기술을 패로
# 가져온다」에서 패로 가져오는 것은 사용을 마친 캐치 기술이다.
SAINTESS_CODE = 'LMI-AT-010'
SAINTESS_ABILITY_ID = 'lmi-at-010-n2'
OLD_RETURN = 'return_source_to_hand'
NEW_RETURN = 'return_catch_to_hand_after_use'


def _replace_where(value, before, after):
    changed = False
    if isinstance(value, dict):
        for key, item in list(value.items()):
            if key == 'where' and item == before:
                value[key] = dict(after)
                changed = True
            elif _replace_where(item, before, after):
                changed = True
    elif isinstance(value, list):
        for item in value:
            if _replace_where(item, before, after):
                changed = True
    return changed


def _save(card, definition):
    card.effect_definition = definition
    card.effect_revision = int(card.effect_revision or 0) + 1
    card.effect_updated_at = timezone.now()
    card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    before, after = (OLD_WHERE, NEW_WHERE) if forwards else (NEW_WHERE, OLD_WHERE)
    for card in Card.objects.filter(code__in=HIDDEN_BOND_CODES):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if _replace_where(ability, before, after):
                changed = True
        if changed:
            _save(card, definition)

    old_key, new_key = (OLD_RETURN, NEW_RETURN) if forwards else (NEW_RETURN, OLD_RETURN)
    for card in Card.objects.filter(code=SAINTESS_CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != SAINTESS_ABILITY_ID:
                continue
            for effect in ability.get('effects') or []:
                if effect.get('op') == 'grant_catch' and effect.get(old_key) is True:
                    effect.pop(old_key)
                    effect[new_key] = True
                    changed = True
        if changed:
            _save(card, definition)


def forwards(apps, schema_editor):
    _update(apps, True)


def backwards(apps, schema_editor):
    _update(apps, False)


class Migration(migrations.Migration):
    dependencies = [('card', '0054_prophetes_opponent_readies_first')]
    operations = [migrations.RunPython(forwards, backwards)]
