import copy

from django.db import migrations
from django.utils import timezone


# 그랜드 레기온즈: "버린 기술에 있는 효과와 같은 상태의 효과를 각각 1번씩 적용할 수 있다."
# 버린 상태 효과를 모두 자동 적용하던 4개 분기를, 적용할 효과를 여러 개 고르는
# 선택 하나로 바꾼다(트리니티처럼 여러 상태를 가진 기술을 버려도 원하는 것만 적용).
CODE = 'PMP-AT-043'
ABILITY_ID = 'pmp-at-043-n1'
LABELS = (
    ('saintess', '성녀: 사용 후 리스트 기술 2장 획득'),
    ('guardian', '가디언: 이 기술 데미지 +200'),
    ('paladin', '팔라딘: 히트 판정을 <콤보>로 변경'),
    ('assassin', '어쌔신: 히트/카운터/콤보 시 리커버리 페이즈 2FP'),
)


def _choice(conditionals):
    return {
        'op': 'choose_effect', 'player': {'controller': True},
        'prompt': '적용할 효과를 모두 선택하세요.',
        'optional': True, 'multiple': True,
        'options': [
            {
                'id': state, 'label': label,
                'condition': copy.deepcopy(item['condition']),
                'effects': copy.deepcopy(item['then']),
            }
            for (state, label), item in zip(LABELS, conditionals)
        ],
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
                if effect.get('op') != 'request_choice':
                    continue
                then = effect.get('then') or []
                ops = [item.get('op') for item in then]
                if forwards and ops == ['discard'] + ['conditional'] * 4:
                    effect['then'] = [then[0], _choice(then[1:])]
                    changed = True
                elif not forwards and ops == ['discard', 'choose_effect']:
                    effect['then'] = [then[0], *[
                        {
                            'op': 'conditional',
                            'condition': copy.deepcopy(option['condition']),
                            'then': copy.deepcopy(option['effects']),
                            'else': [],
                        }
                        for option in then[1].get('options') or []
                    ]]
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
    dependencies = [('card', '0051_prophetes_hide_reveal_at_turn_end')]
    operations = [migrations.RunPython(forwards, backwards)]
