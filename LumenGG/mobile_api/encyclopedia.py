"""웹 카드·Q&A·캐릭터·대회 통계 화면의 온라인 정보를 앱에 준다.

카드·Q&A 본문은 오프라인 카탈로그에 있으므로 여기서는 서버에서만 알 수 있는 것(관련 규칙, 채용률, 코멘트, 통계)만 준다.
계산은 모두 웹 화면과 같은 함수를 쓴다.
"""
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from card.forms import CharacterCommentForm
from card.models import Card, Character
from card.views.character_views import COMMENT_SCORES, character_detail, save_character_comment
from card.views.views import get_card_adoption_stats
from common.language import normalize_language
from common.rule_links import contextual_rules_for_page, related_rules_for_card, related_rules_for_qna
from qna.models import QNA
from tournament.views import _normalize_tournament_tag, stats_context, tag_stats_context

# 화면별 규칙 링크와 규칙 실험실 탭(웹 템플릿의 _rule_context_bar_v2.html 호출과 같다)
RULE_PAGES = {
    'deck': '', 'regulations': '', 'tournament_list': '', 'tournament_detail': '',
    'calculator': 'fp', 'simulator': 'battle',
}


def _language(request):
    return normalize_language(request.query_params.get('language') or 'ko')


def _rules(entries):
    keys = ('book_slug', 'book_label', 'number', 'title', 'label', 'summary', 'href')
    return [{key: entry[key] for key in keys} for entry in entries]


@api_view(['GET'])
@permission_classes([AllowAny])
def card_info(request, card_id):
    language = _language(request)
    card = get_object_or_404(Card.objects.select_related('character').prefetch_related('character__translations'), pk=card_id)
    adoption = get_card_adoption_stats(card, language)
    return Response({
        'adoption': {
            'rate': round(adoption['adoption_rate'], 1), 'scope': adoption['scope_label'],
            'adopted': adoption['adopted_decks'], 'total': adoption['total_decks'],
        },
        'rules': _rules(related_rules_for_card(card, language=language, limit=5)),
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def qna_info(request, qna_id):
    rules = related_rules_for_qna(get_object_or_404(QNA, pk=qna_id), language=_language(request), limit=4)
    return Response({
        'rules': _rules(rules),
        'lab_tab': next((rule['lab_tab'] for rule in rules if rule.get('lab_tab')), ''),
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def rule_links(request, page):
    if page not in RULE_PAGES:
        raise Http404()
    return Response({
        'rules': _rules(contextual_rules_for_page(page, language=_language(request))),
        'lab_tab': RULE_PAGES[page],
    })


def _character_payload(character, language, user):
    detail = character_detail(character, language, user, include_insights=False)
    datas = detail['char']['datas'] or {}
    own = detail['selfComment']
    return {
        'id': character.id, 'name': detail['char']['name'], 'group': detail['char']['group'],
        'color': detail['char']['color'],
        # 화력·연계·변수창출·안정성·템포(0~10)
        'graph': list(datas.get('graph') or []),
        # 플레이 특징. HTML이 섞일 수 있어 앱이 글만 뽑아 보인다.
        'playing': datas.get('playing') or '',
        'key_cards': [
            {'card_id': card['id'], 'name': card['name'], 'text': item.get('text') or ''}
            for item in datas.get('identity') or [] for card in item['card']
        ],
        'passives': [{'card_id': card['id'], 'name': card['name'], 'img': card['img']} for card in detail['passive']],
        'skins': [url for url in detail['skin'] if url],
        'tokens': [url for url in detail['token'] if url],
        'my_comment': {key: own[key] for key in ('comment', *COMMENT_SCORES)} if own else None,
        'comments': [
            {'id': row['id'], 'author': row['author_name'], 'created': row['created'].isoformat(),
             **{key: row[key] for key in ('comment', *COMMENT_SCORES)}}
            for row in detail['comments']
        ],
    }


def _released_character(character_id):
    """웹 캐릭터 화면처럼 발매된 캐릭터만 보인다."""
    return get_object_or_404(
        Character.objects.prefetch_related('translations'), pk=character_id, pack__released__lte=timezone.localdate(),
    )


@api_view(['GET'])
@permission_classes([AllowAny])
def character_info(request, character_id):
    return Response(_character_payload(_released_character(character_id), _language(request), request.user))


@api_view(['POST'])
def character_comment(request, character_id):
    """캐릭터 코멘트를 쓰거나 고친다. 점수는 0~10이고 비우면 미평가."""
    character = _released_character(character_id)
    body = request.data if isinstance(request.data, dict) else {}
    form = CharacterCommentForm({'character': character.id, 'comment': str(body.get('comment') or '')[:2000],
                                 **{key: body.get(key) for key in COMMENT_SCORES}})
    if not form.is_valid():
        return Response({'detail': '코멘트를 확인해주세요.'}, status=400)
    save_character_comment(form, request.user)
    return Response(_character_payload(character, _language(request), request.user))


@api_view(['GET'])
@permission_classes([AllowAny])
def tournament_stats(request):
    """대회 통계. ``tag``가 있으면 그 태그가 붙은 대회만."""
    tag = _normalize_tournament_tag(request.query_params.get('tag', ''))
    context = tag_stats_context(request.user, tag) if tag else stats_context(request.user)
    return Response({
        'tag': tag,
        'summary': context['summary'],
        'statuses': context['status_stats'],
        'formats': context['format_stats'],
        'tags': context['tag_summaries'] if tag else context['popular_tags'],
        'characters': [
            {'character_id': row['deck__character_id'], 'name': row['deck__character__name'] or '',
             'decks': row['deck_count'], 'players': row['player_count'], 'tournaments': row['tournament_count']}
            for row in context['character_stats']
        ],
        'tournaments': [
            {'id': t.id, 'name': t.name, 'status': t.status, 'event_date': t.event_date.isoformat()}
            for t in context.get('tournaments', [])[:50]
        ],
    })
