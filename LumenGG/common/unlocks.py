"""달성 알림: 이룬 업적 단계와 그때 열린 칭호·꾸미기를 화면에 한 번 알린다.

- 사이트의 모든 화면(``static/common/unlocks.js``)과 앱은 열릴 때, 대전 화면은 게임이 끝난 뒤 ``pending``을 부른다.
  그때 업적을 다시 세므로, 접속하지 않은 사이에 이룬 것(대회 종료, 덱 추천 등)도 다음 접속에서 알린다.
- 화면이 보여 준 뒤 ``mark_seen``을 부르기 전까지는 다음 화면에서도 다시 나온다. 어느 기기에서든 한 번 보면 끝이다.
"""

from django.utils import timezone

from .achievements import describe, evaluate
from .language import ui_text

SEEN_LIMIT = 100


def pending(user, language):
    """새로 이룬 업적을 기록하고, 아직 알리지 않은 것을 오래된 순서로 돌려준다."""
    from .models import UserAchievement

    evaluate(user)
    keys = list(
        UserAchievement.objects.filter(user=user, seen_at__isnull=True).order_by('earned_at', 'pk').values_list('key', flat=True),
    )
    return describe(keys, language) if keys else []


def mark_seen(user, keys):
    from .models import UserAchievement

    if not isinstance(keys, list):
        return 0
    keys = [key for key in keys[:SEEN_LIMIT] if isinstance(key, str)]
    return UserAchievement.objects.filter(user=user, key__in=keys, seen_at__isnull=True).update(seen_at=timezone.now())


def labels(language):
    return {
        'title': ui_text('업적을 달성했습니다', language),
        'customize': ui_text('꾸미러 가기', language),
        'close': ui_text('확인', language),
    }
