from django.db import migrations
from django.utils import timezone


# 「슬랩&크래시」(CB03-AT-032) ③ "패 또는 리스트에서 CMYK 기술 하나를 배틀 존의 CMYK 기술에 세트할 수 있다".
# 세트 대상 선택이 다른 기술에 세트된 카드를 빼서, 잼 데이로 세트되어 아직 콤보에 쓰지 않은
# 기술은 고를 수 없었다. 배틀 존의 CMYK 기술이면 세트 여부와 무관하게 고를 수 있게 한다.
CODE = 'CB03-AT-032'
ABILITY_ID = 'cb03-at-032-n3'
HOST_KEY = 'slap_crash_set_host'


def _host_selectors(ability):
    for effect in ability.get('effects') or []:
        if effect.get('op') == 'request_choice' and effect.get('selection_key') == HOST_KEY:
            selector = effect.get('selector')
            if isinstance(selector, dict) and selector.get('zones') == ['battle']:
                yield selector


def _replace(apps, include):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            for selector in _host_selectors(ability):
                if include and selector.get('include_attached') is not True:
                    selector['include_attached'] = True
                    changed = True
                elif not include and 'include_attached' in selector:
                    selector.pop('include_attached')
                    changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    _replace(apps, True)


def backwards(apps, schema_editor):
    _replace(apps, False)


class Migration(migrations.Migration):
    dependencies = [('card', '0067_power_gauntlet_battle_judgment_only')]
    operations = [migrations.RunPython(forwards, backwards)]
