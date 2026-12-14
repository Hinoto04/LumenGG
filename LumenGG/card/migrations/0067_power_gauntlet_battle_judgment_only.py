import copy

from django.db import migrations
from django.utils import timezone


# 「R ARM: 파워 건틀릿」(RFS-AT-014) ① "판정 전, <핀프 손>판정 기술 데미지+100".
# 기존 정의는 배틀 동안 자신의 핀프 손 카드 전체에 +100을 걸어 같은 배틀의 캐치
# 카드까지 보너스를 받았다. 판정 전은 배틀 판정에만 있으므로 자신의 배틀 기술 한
# 장에만 건다.
CODE = 'RFS-AT-014'
ABILITY_ID = 'rfs-at-014-n1'

LEGACY_EFFECTS = [{
    'op': 'modify_stat', 'player': {'controller': True},
    'stat': 'damage', 'amount': 100, 'duration': 'battle',
    'scope': 'player_cards',
    'where': {'character_key': 'pinp', 'body': '손'},
}]
BATTLE_EFFECTS = [{
    'op': 'modify_stat', 'player': {'controller': True},
    'stat': 'damage', 'amount': 100, 'duration': 'battle',
    'target_card': 'event_card',
}]
BATTLE_CONDITION = {'op': 'all', 'conditions': [
    {
        'op': 'equals', 'left': 'context.event_controller',
        'right': {'controller': True},
    },
    {
        'op': 'card_matches', 'card': {'path': 'context.event_card'},
        'where': {'character_key': 'pinp', 'body': '손'},
    },
]}


def _replace(apps, matches, update):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') == ABILITY_ID and matches(ability):
                update(ability)
                changed = True
        if changed:
            card.effect_definition = definition
            card.effect_revision = int(card.effect_revision or 0) + 1
            card.effect_updated_at = timezone.now()
            card.save(update_fields=['effect_definition', 'effect_revision', 'effect_updated_at'])


def forwards(apps, schema_editor):
    def matches(ability):
        return ability.get('effects') == LEGACY_EFFECTS and not ability.get('condition')

    def update(ability):
        ability['condition'] = copy.deepcopy(BATTLE_CONDITION)
        ability['effects'] = copy.deepcopy(BATTLE_EFFECTS)

    _replace(apps, matches, update)


def backwards(apps, schema_editor):
    def matches(ability):
        return (
            ability.get('effects') == BATTLE_EFFECTS
            and ability.get('condition') == BATTLE_CONDITION
        )

    def update(ability):
        ability.pop('condition', None)
        ability['effects'] = copy.deepcopy(LEGACY_EFFECTS)

    _replace(apps, matches, update)


class Migration(migrations.Migration):
    dependencies = [('card', '0066_twilight_guisum_used_together')]
    operations = [migrations.RunPython(forwards, backwards)]
