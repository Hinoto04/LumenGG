from django.db import migrations
from django.utils import timezone


# 「엔드리스 발라레」(DFR-AT-020) ②에는 배틀 존에 남은 기술을 리스트로 보낸다는 문구가 없다.
# 그 단계를 빼면 레디를 다시 진행할 때의 공통 정리가 적용되어, 레디한 기술은 패로 돌아가고
# 콤보·캐치에 쓴 기술은 리스트로 간다(Q-AUTO-039).
CODE = 'DFR-AT-020'
ABILITY_ID = 'dfr-at-020-n2'
CLEAR_BATTLE = {
    'op': 'move_card',
    'selector': {
        'kind': 'card', 'player': 'any', 'zones': ['battle'],
        'all': True, 'where': {'is_technique': True},
    },
    'to_zone': 'list',
}
OPPONENT_SELECTION = 'dfr_at_020_opponent_recovery'


def _apply(apps, change):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            effects = list(ability.get('effects') or [])
            updated = change(effects)
            if updated != effects:
                ability['effects'] = updated
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def without_clear(effects):
    return [effect for effect in effects if effect != CLEAR_BATTLE]


def with_clear(effects):
    if CLEAR_BATTLE in effects:
        return effects
    result = []
    for effect in effects:
        if effect.get('selection_key') == OPPONENT_SELECTION:
            result.append(CLEAR_BATTLE)
        result.append(effect)
    return result


def forwards(apps, schema_editor):
    _apply(apps, without_clear)


def backwards(apps, schema_editor):
    _apply(apps, with_clear)


class Migration(migrations.Migration):
    dependencies = [('card', '0077_nabi_repeats_five_more_times')]
    operations = [migrations.RunPython(forwards, backwards)]
