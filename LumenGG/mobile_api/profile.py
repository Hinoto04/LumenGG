"""앱의 마이페이지: 업적, 꾸미기, 대회 기록, 해금 알림. 규칙은 웹 마이페이지와 같은 코드(common)를 쓴다.

패널·슬리브의 모양은 CSS 배경 값이다. 앱은 작은 WebView로 그대로 칠한다(mobile/src/profile-swatches.ts).
"""
from django.urls import reverse
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from card.models import Character
from common import customization, unlocks
from common.achievements import achievement_groups, evaluate
from common.cosmetics import NEUTRAL_CHARACTER_ID
from common.language import normalize_language, translated_character_field, ui_text
from tournament.history import attach_result, hosted_tournaments, joined_tournaments

# 앱 화면에 보일 최근 대회 수. 전체는 웹 마이페이지에서 본다.
TOURNAMENT_LIMIT = 30
SAVED_FIELDS = ('panel', 'frame', 'board', 'sleeve', 'title', 'featured', 'character_id', 'character_sleeves')


def _language(request):
    return normalize_language(request.query_params.get('language') or 'ko')


def _result_text(row, language):
    if row['rank']:
        return {'en': f'#{row["rank"]}', 'ja': f'{row["rank"]}位'}.get(language, f'{row["rank"]}위')
    return ui_text(row['result'], language)


SUPERSCRIPTS = str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹')


def _footnoted(group):
    """각주를 앱이 이미 그리는 글(설명과 묶음의 안내)에 붙인다. 배포된 앱도 그대로 보여 준다."""
    def mark(number):
        return str(number).translate(SUPERSCRIPTS)

    return {
        **group,
        'note': ' '.join([group['note'], *(f"{mark(item['number'])} {item['text']}" for item in group['footnotes'])]),
        'rows': [
            {**row, 'description': row['description'] + ''.join(f' {mark(number)}' for number in row['notes'])} for row in group['rows']
        ],
    }


def _joined(row, user, language):
    attach_result(row, user)
    entry = row['entry']
    return {
        # 통계 기록(statistic)은 앱에 상세 화면이 없어 주소로 연다.
        'tournament_id': entry.tournament_id if row['kind'] == 'tournament' else None,
        'url': '' if row['kind'] == 'tournament' else reverse('stat:detail', args=[entry.cs_id]),
        'name': row['name'],
        'date': row['date'].isoformat(),
        'result': _result_text(row, language),
        'record': row['record'],
        'decks': [
            {'name': deck.name, 'character': translated_character_field(deck.character, language, 'name')}
            for deck in row['decks']
        ],
    }


def _view(user, language):
    evaluate(user)
    selected = customization.selection(user)
    character = selected['character']
    joined = joined_tournaments(user, user)
    hosted = hosted_tournaments(user, user)
    return {
        'username': user.get_username(),
        'nickname': user.nickname,
        'selected': {
            'panel': selected['panel'], 'sleeve': selected['sleeve'], 'character_id': character.pk if character else None,
        },
        # 1.9.0까지의 앱은 panels·sleeves로 고르는 화면을 만든다. 그 뒤의 앱은 form의 칸을 순서대로 그린다.
        **{key: value for key, value in customization.options(user, language).items() if key in ('panels', 'sleeves')},
        'form': customization.form(user, language),
        'characters': [
            {
                'id': item.pk,
                'name': translated_character_field(item, language, 'name'),
                'icon': item.icon_img or item.sd_img or '',
            }
            for item in Character.objects.exclude(pk=NEUTRAL_CHARACTER_ID).prefetch_related('translations').order_by('id')
        ],
        'achievement_groups': [
            {**group, 'rows': [
                {**row, 'earned_at': timezone.localtime(row['earned_at']).date().isoformat() if row['earned_at'] else None}
                for row in group['rows']
            ]}
            for group in map(_footnoted, achievement_groups(user, language, progress=True, viewer=user))
        ],
        'tournaments': {
            'joined_count': len(joined),
            'joined': [_joined(row, user, language) for row in joined[:TOURNAMENT_LIMIT]],
            'hosted_count': hosted.count(),
            'hosted': [
                {
                    'tournament_id': item.pk, 'name': item.name, 'date': item.event_date.date().isoformat(),
                    'status': ui_text(item.get_status_display(), language), 'participants': item.entry_count,
                }
                for item in hosted[:TOURNAMENT_LIMIT]
            ],
        },
    }


@api_view(['GET', 'POST'])
def profile(request):
    """GET 마이페이지, POST ``{panel, sleeve, character_id, ...}`` 저장(보낸 것만). 둘 다 저장된 뒤의 전체 상태를 돌려준다."""
    language = _language(request)
    if request.method == 'POST':
        body = request.data if isinstance(request.data, dict) else {}
        if not any(key in body for key in SAVED_FIELDS):
            raise ValidationError(['Nothing to save.'])
        try:
            customization.save(request.user, **{key: body[key] for key in SAVED_FIELDS if key in body})
        except customization.CustomizationError as exc:
            raise ValidationError([ui_text(str(exc), language)])
        request.user.refresh_from_db()
    return Response(_view(request.user, language))


@api_view(['GET', 'POST'])
def unlock_notices(request):
    """GET 아직 알리지 않은 해금, POST ``{seen: [key]}`` 본 것으로 적기."""
    if request.method == 'POST':
        body = request.data if isinstance(request.data, dict) else {}
        return Response({'marked': unlocks.mark_seen(request.user, body.get('seen'))})
    language = _language(request)
    return Response({'unlocks': unlocks.pending(request.user, language), 'labels': unlocks.labels(language)})


@api_view(['POST'])
def activity(request):
    """POST ``{kind: 'random_pick' | 'rule_read' | 'language', value?: str}`` 가벼운 활동 기록."""
    from common.activity import record_deck_share, record_language, record_random_pick, record_rule_read

    body = request.data if isinstance(request.data, dict) else {}
    kind = str(body.get('kind') or '')
    value = str(body.get('value') or '')
    handlers = {
        'random_pick': lambda: record_random_pick(request.user),
        'deck_share': lambda: record_deck_share(request.user),
        'rule_read': lambda: record_rule_read(request.user, value),
        'language': lambda: record_language(request.user, value),
    }
    handler = handlers.get(kind)
    if handler is None:
        raise ValidationError(['Unknown activity kind.'])
    return Response({'recorded': handler()})
