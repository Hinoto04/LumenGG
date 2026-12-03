from django.db import migrations
from django.utils import timezone


# 「윈터 팽스」 ①「상대 회피 시, 상대는 2FP를 얻고 루멘 존의 <부쿠키> 기술을 1장 골라
# 리스트로 보낸다」에서 리스트로 보낼 기술은 상대가 고른다(Q-AUTO-010, 2026-12-04 수정).
# 기존 정의는 윈터 팽스 사용자가 골랐다. 후보는 그대로 사용자 루멘 존의 부쿠키 기술이다.
CODE = 'CB04-AT-002'
ABILITY_ID = 'cb04-at-002-n1'
SELECTION_KEY = 'cb04_at_002_dodge_list'
USER = {'controller': True}
OPPONENT = {'opponent': True}


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    before, after = (USER, OPPONENT) if forwards else (OPPONENT, USER)
    for card in Card.objects.filter(code=CODE):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        changed = False
        for ability in definition.get('abilities') or []:
            if ability.get('id') != ABILITY_ID:
                continue
            for effect in ability.get('effects') or []:
                if (
                    isinstance(effect, dict)
                    and effect.get('op') == 'request_choice'
                    and effect.get('selection_key') == SELECTION_KEY
                    and effect.get('player') == before
                ):
                    effect['player'] = dict(after)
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
    dependencies = [('card', '0059_bamkkachi_own_get_turn')]
    operations = [migrations.RunPython(forwards, backwards)]
