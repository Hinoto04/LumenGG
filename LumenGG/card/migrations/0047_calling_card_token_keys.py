from django.db import migrations
from django.utils import timezone


# 스타터 밖에서 나온 예고장(홍련의 루비에트·광증의 매드니스·서풍의 제피르)에
# 예고장 표시(token_key)가 없어 「예고」·럭키 데이즈·키싱 유♥가 사이드 덱에서
# 고를 수 없었다. 스타터 예고장과 같이 calling_card로 표시한다(Q&A 484).
CODES = ('AWL-SP-002', 'CB01-AT-015', 'LMI-AT-024')
TOKEN_KEY = 'calling_card'


def _update(apps, forwards):
    Card = apps.get_model('card', 'Card')
    for card in Card.objects.filter(code__in=CODES):
        definition = card.effect_definition
        if not isinstance(definition, dict):
            continue
        if forwards and definition.get('token_key') is None:
            definition['token_key'] = TOKEN_KEY
        elif not forwards and definition.get('token_key') == TOKEN_KEY:
            definition.pop('token_key')
        else:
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
    dependencies = [('card', '0046_gwihwa_recovery_fp_order')]
    operations = [migrations.RunPython(forwards, backwards)]
