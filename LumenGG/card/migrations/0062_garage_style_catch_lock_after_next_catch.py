import copy

from django.db import migrations
from django.utils import timezone


# 「개러지 스타일」(DFR-AT-017) ① "이번 턴 동안 캐치 시, 턴 종료 시까지 더 이상 캐치할 수 없다".
# 기존 정의는 캐치한 기술(록 암바 등)의 사용 후에 발동하면 캐치를 즉시 잠가, 그 뒤 다운 스탠스로
# 캐치할 수 있게 된 스트레이트 킥 등으로 다시 캐치할 수 없었다. 적용 후의 캐치가 일어날 때 잠그도록
# 언제나 예약(schedule)만 한다.
CODE = 'DFR-AT-017'
ABILITY_ID = 'dfr-at-017-n1'
CATCH_LOCK = {
    'op': 'prevent', 'kind': 'catch',
    'player': {'controller': True}, 'duration': 'turn',
}
SCHEDULED = {
    'op': 'schedule',
    'when': {'event': 'catch', 'controller': 'self'},
    'effect': CATCH_LOCK,
    'duration': 'turn', 'preserve_source': True,
}
CONDITIONAL = {
    'op': 'conditional',
    'condition': {'op': 'equals', 'left': 'context.catch', 'right': True},
    'then': [CATCH_LOCK],
    'else': [SCHEDULED],
}


def _save(card, definition):
    card.effect_definition = definition
    card.effect_revision = int(card.effect_revision or 0) + 1
    card.effect_updated_at = timezone.now()
    card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def _replace(apps, old, new):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            effects = ability.get('effects')
            if not isinstance(effects, list):
                continue
            for index, effect in enumerate(effects):
                if effect == old:
                    effects[index] = copy.deepcopy(new)
                    changed = True
        if changed:
            _save(card, definition)


def forwards(apps, schema_editor):
    _replace(apps, CONDITIONAL, SCHEDULED)


def backwards(apps, schema_editor):
    _replace(apps, SCHEDULED, CONDITIONAL)


class Migration(migrations.Migration):
    dependencies = [('card', '0061_tao_yin_any_hit_and_mujin_state_break')]
    operations = [migrations.RunPython(forwards, backwards)]
