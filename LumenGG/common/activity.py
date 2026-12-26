"""업적 집계에 쓰는 가벼운 사용자 활동 기록(``UserData.activity``).

기존 모델에 남지 않는 행동(덱 캡처·내보내기·가져오기, 언어 전환, 룰북·Q&A 열람, 앱 캐릭터 추천 뽑기)만
작은 JSON 칸에 담는다. 목표에 닿은 뒤에는 불필요한 DB 쓰기를 하지 않는다.
"""

from django.db import transaction

VALID_LANGUAGES = frozenset({'ko', 'en', 'ja'})
VALID_RULE_SLUGS = frozenset({'guide', 'comprehensive', 'tournament', 'qna'})
# 업적 목표를 넉넉히 넘는 상한. 이 이상은 쓰기 없이 지나간다.
COUNTER_CAPS = {'deck_share': 100, 'random_picks': 100}


def _authenticated(user):
    return bool(user is not None and getattr(user, 'is_authenticated', False) and getattr(user, 'pk', None))


def _update_activity(user, mutate):
    if not _authenticated(user):
        return False
    from .models import UserData

    with transaction.atomic():
        data, _ = UserData.objects.select_for_update().get_or_create(user=user)
        current = dict(data.activity or {})
        updated = mutate(current)
        if not updated:
            return False
        data.activity = current
        data.save(update_fields=['activity'])
        return True


def _add_item(user, field, value, allowed):
    if value not in allowed:
        return False

    def mutate(activity):
        items = set(activity.get(field) or ())
        if value in items:
            return False
        items.add(value)
        activity[field] = sorted(items)
        return True

    return _update_activity(user, mutate)


def _increment(user, field):
    cap = COUNTER_CAPS[field]

    def mutate(activity):
        current = int(activity.get(field) or 0)
        if current >= cap:
            return False
        activity[field] = current + 1
        return True

    return _update_activity(user, mutate)


def record_deck_share(user):
    return _increment(user, 'deck_share')


def record_random_pick(user):
    return _increment(user, 'random_picks')


def record_language(user, language):
    return _add_item(user, 'languages', str(language or '').strip().lower()[:2], VALID_LANGUAGES)


def record_rule_read(user, slug):
    return _add_item(user, 'rules_read', str(slug or '').strip().lower(), VALID_RULE_SLUGS)
