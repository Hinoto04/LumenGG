from django.db import migrations
from django.utils import timezone


# 프로페테스(얼티밋) 적중 시 "이번 턴" 공개한 상대 패가 다음 턴에도 공개된 채로 남았다.
# 강제 레디 뒤에 턴 종료 시 그 카드를 다시 숨기는 예약을 둔다.
CODE = 'CB01-AT-034'
ABILITY_ID = 'cb01-at-034-n1'
HIDE_AT_TURN_END = {
    'op': 'schedule', 'when': {'event': 'turn_end'}, 'duration': 'turn',
    'effect': {'op': 'hide', 'selection_key': 'prophetes_forced_ready'},
}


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
            for effect in ability.get('effects') or []:
                if effect.get('op') != 'guess_hand_parity':
                    continue
                on_correct = effect.get('on_correct') or []
                ops = [item.get('op') for item in on_correct]
                if forwards and ops and ops[-1] == 'force_ready':
                    on_correct.append(dict(HIDE_AT_TURN_END))
                    changed = True
                elif not forwards and HIDE_AT_TURN_END in on_correct:
                    on_correct.remove(HIDE_AT_TURN_END)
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
    dependencies = [('card', '0050_prophetes_counts_as_use')]
    operations = [migrations.RunPython(forwards, backwards)]
