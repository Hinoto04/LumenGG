from django.db import migrations
from django.utils import timezone


# 무영 특성 「밤까치」 ②「겟 페이즈 시, 리스트에서 기술을 패로 가져오는 대신 사이드 덱의
# [귀섬]을 루멘 존에 배치할 수 있다」는 겟 페이즈 시작이 아니라 자신의 Get 차례가 왔을 때
# 고른다. 상대가 우선권 플레이어면 상대의 Get이 완전히 끝난 뒤에 유발된다.
CODE = 'RFS-PS-001'
ABILITY_ID = 'rfs-ps-001-n2'
OLD_TRIGGER = {'event': 'phase_start'}
NEW_TRIGGER = {'event': 'get_turn_start'}


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    before, after = (OLD_TRIGGER, NEW_TRIGGER) if forwards else (NEW_TRIGGER, OLD_TRIGGER)
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and ability.get('trigger') == before:
                ability['trigger'] = dict(after)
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
    dependencies = [('card', '0058_sharp_mind_reveal_hides_after')]
    operations = [migrations.RunPython(forwards, backwards)]
