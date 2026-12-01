from django.db import migrations
from django.utils import timezone


# 프로페테스 적중 시 "이번 턴 상대는 무작위 패 1장을 공개하고 먼저 레디해야 한다"를
# 공개한 카드만 레디하게 하는 처리로 적용해, 상대가 그 카드(예: 호러블 킨드레드)만
# 레디할 수 있었다. 서드아이와 같이 상대가 먼저 레디하는 처리로 바꾼다(Q&A 228).
CODE = 'CB01-AT-034'
ABILITY_ID = 'cb01-at-034-n1'
FORCE_CARD = {
    'op': 'force_ready', 'player': {'opponent': True},
    'selection_key': 'prophetes_forced_ready',
}
FORCE_FIRST = {'op': 'force_ready_first', 'player': {'opponent': True}}


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    before, after = (FORCE_CARD, FORCE_FIRST) if forwards else (FORCE_FIRST, FORCE_CARD)
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            for effect in ability.get('effects') or []:
                if effect.get('op') != 'guess_hand_parity':
                    continue
                on_correct = effect.get('on_correct') or []
                if before in on_correct:
                    on_correct[on_correct.index(before)] = dict(after)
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
    dependencies = [('card', '0053_starlight_child_forced_light_lumen')]
    operations = [migrations.RunPython(forwards, backwards)]
