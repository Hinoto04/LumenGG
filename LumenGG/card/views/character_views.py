from django.shortcuts import render, redirect
from django.http import HttpResponse, Http404, JsonResponse
from django.db.models import Q
from ..models import Card, Character, CharacterComment
from collection.models import CollectionCard
from django.forms.models import model_to_dict
from django.utils import timezone
from django.core import serializers
from ..forms import CharacterCommentForm
from common.language import (
    get_language,
    translated_card_field,
    translated_character_datas,
    translated_character_field,
)
from common.cosmetics import readable_color
from common.nicknames import name_expression
from ..character_insights import build_character_insights

import json, math

# 캐릭터 일러스트(이미지) 색감과 라이트·다크 테마 대비를 함께 고려해 고른 그래프 대표색.
# 목록에 없는 새 캐릭터는 common.cosmetics.readable_color로 DB color를 다듬어 쓴다.
CHARACTER_GRAPH_COLORS = {
    2: '#4fc788',   # 니아: 민트·에메랄드 헤어와 오라
    3: '#dc3a2e',   # 루트: 스칼렛 헤어와 불꽃(CRS-CS-001)
    4: '#22aec2',   # 델피: 터쿼이즈·청록 헤어와 의상
    5: '#e39424',   # 키스: 금발과 따뜻한 앰버·골드 포인트
    6: '#7e99cc',   # 울프: 은백·스틸 블루 갑옷과 냉기
    7: '#a663e0',   # 비올라: 선명한 라벤더·바이올렛 헤어와 마법
    8: '#e578af',   # 타오: 벚꽃 로즈 핑크 헤어와 의상
    9: '#cba534',   # 리타: 금발과 황금 왕좌·장식(라이트 배경 대비 보정)
    10: '#7e57bd',  # 레브: 어두운 인디고·플럼 망토와 밤빛
    11: '#e86026',  # 린: 타오르는 주황·버밀리온 화염
    12: '#9a9080',  # 요한: 웜 토프·스톤 그레이 코트
    13: '#c2384c',  # 이제벨: 딥 버건디·와인 크림슨 드레스
    14: '#65b0e0',  # 이오몽: 맑은 하늘색 리본과 의상 포인트
    15: '#b84930',  # 키메라: 붉은 엠버·청동빛 용의 화염
    16: '#477eb8',  # 무영: 차분한 미드나잇 스틸 블루 검객 의상
    17: '#768f34',  # 핀프: 올리브·모스 그린 메카 장갑
    19: '#d4448e',  # CMYK: 선명한 마젠타 핑크(DFR-CH-002 마젠)
    20: '#5e84e6',  # 미녕이: 밤하늘 페리윙클 블루 리본과 드레스
    24: '#76a1cc',  # 부쿠키: 서리·빙하빛 아이스 블루(라이트 배경 대비 보정)
}

COMMENT_SCORES = ('power', 'combo', 'reversal', 'safety', 'tempo')
GRAPH_PRIOR_WEIGHT = 10.0
GRAPH_EVAL_SCALE = 0.5
GRAPH_MAX_DELTA = 1.0


def character_graph_color(character_id, database_color=''):
    """캐릭터 그래프 대표색을 반환한다. 미등록 캐릭터는 DB 색의 명도·채도를 다듬는다."""
    return CHARACTER_GRAPH_COLORS.get(int(character_id)) or readable_color(database_color)


def _valid_score(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if 0 <= value <= 10:
        return float(value)
    return None


def adjust_character_graph(base_graph, comments):
    """기본 능력치에 유저 평가 평균을 소폭만 반영한 그래프 수치와 요약을 반환한다."""
    raw_base = list(base_graph or [])
    if len(raw_base) != len(COMMENT_SCORES):
        return raw_base, {
            'base': raw_base,
            'average': [],
            'counts': [],
            'deltas': [],
            'total_evaluators': 0,
            'max_delta': GRAPH_MAX_DELTA,
        }

    buckets = [[] for _ in COMMENT_SCORES]
    total_evaluators = 0
    for row in comments:
        has_score = False
        for index, key in enumerate(COMMENT_SCORES):
            score = _valid_score(row.get(key))
            if score is not None:
                buckets[index].append(score)
                has_score = True
        if has_score:
            total_evaluators += 1

    adjusted = []
    averages = []
    counts = []
    deltas = []
    for index, base_value in enumerate(raw_base):
        parsed_base = _valid_score(base_value)
        values = buckets[index]
        count = len(values)
        counts.append(count)
        if parsed_base is None or count == 0:
            adjusted.append(base_value)
            averages.append(round(sum(values) / count, 2) if count else None)
            deltas.append(0)
            continue

        avg = sum(values) / count
        confidence = count / (count + GRAPH_PRIOR_WEIGHT)
        raw_delta = (avg - parsed_base) * GRAPH_EVAL_SCALE * confidence
        clamped_delta = max(-GRAPH_MAX_DELTA, min(GRAPH_MAX_DELTA, raw_delta))
        value = max(0.0, min(10.0, round(parsed_base + clamped_delta, 1)))
        adjusted.append(int(value) if value.is_integer() else value)
        averages.append(round(avg, 2))
        actual_delta = round(value - parsed_base, 1)
        deltas.append(0 if actual_delta == 0 else actual_delta)

    return adjusted, {
        'base': raw_base,
        'average': averages,
        'counts': counts,
        'deltas': deltas,
        'total_evaluators': total_evaluators,
        'max_delta': GRAPH_MAX_DELTA,
    }

def index(req, template_name='character/index.html'):
    id = req.GET.get('id', '2')
    chars = list(
        Character.objects.filter(Q(pack__released__lte=timezone.now()))
        .select_related('pack')
        .prefetch_related('translations')
        .order_by('pack__released', 'id')
    )
    language = get_language(req)
    groups = []
    for char in chars:
        char.display_name = translated_character_field(char, language, 'name')
        char.display_group = translated_character_field(char, language, 'group')
        char.graph_color = character_graph_color(char.id, char.color)
        char.released_key = char.pack.released.isoformat() if char.pack and char.pack.released else ''
        if char.display_group and char.display_group not in groups:
            groups.append(char.display_group)
    charnum = len(chars)+1
    charnum2 = math.ceil(len(chars)/2)+2
    form = CharacterCommentForm()
    
    context = {
        'chars': chars,
        'groups': groups,
        'charnum': charnum,
        'charnum2': charnum2,
        'id': id,
        'form': form,
    }
    return render(req, template_name, context=context)

def indexV2(req):
    return index(req, 'character/index_v2.html')

def character(req):
    
    characters = Character.objects.filter(Q(id__gt=1)).order_by('pack__released')
    
    context = {
        'chars': characters,
    }
    return render(req, 'character/list.html', context=context)

def detail(req, id):
    try:
        char = Character.objects.prefetch_related('translations').get(id=id)
    except Character.DoesNotExist:
        raise Http404()
    return JsonResponse(character_detail(char, get_language(req), req.user), safe=False)


def character_detail(char, language, user, *, include_insights=True, use_cache=True):
    """캐릭터 화면 자료. 웹과 앱 API(mobile_api/encyclopedia.py)가 함께 쓴다."""
    id = char.id
    data = translated_character_datas(char, language)
    identity_card_ids = []
    for i in (data.get('identity') or []):
        cards = Card.objects.prefetch_related('translations').only('id', 'name', 'img_mid').filter(id=i['card'])
        i['card'] = [
            {
                'id': card.id,
                'name': translated_card_field(card, language, 'name'),
                'img_mid': card.img_mid,
            }
            for card in cards
        ]
        identity_card_ids.extend(card['id'] for card in i['card'])
    
    skinImgs = list(CollectionCard.objects.filter(
        character=char,
        card_id=None,
        item_type=CollectionCard.ITEM_TYPE_SKIN,
    ).order_by('pack__released'))
    tokenImgs = list(CollectionCard.objects.filter(
        character=char,
        card_id=None,
        item_type=CollectionCard.ITEM_TYPE_TOKEN,
    ).order_by('pack__released'))

    skin_ids = [collection_card.id for collection_card in skinImgs]
    token_ids = [collection_card.id for collection_card in tokenImgs]
    skinImgs += list(CollectionCard.objects.filter(
        Q(name__contains=char.name)
        & Q(card_id=None)
        & ~Q(rare="N")
        & ~Q(name__contains="토큰")
    ).exclude(id__in=skin_ids).order_by('pack__released'))
    tokenImgs += list(CollectionCard.objects.filter(
        Q(name__contains=char.name)
        & Q(card_id=None)
        & Q(name__contains="토큰")
    ).exclude(id__in=token_ids).order_by('pack__released'))
    passive = [
        {
            'id': card.id,
            'name': translated_card_field(card, language, 'name'),
            'text': translated_card_field(card, language, 'text'),
            'img': card.img,
        }
        for card in Card.objects.prefetch_related('translations').filter(type="특성", character=char)
    ]
    selfComment = None
    if user.is_authenticated:
        try:
            selfComment = model_to_dict(CharacterComment.objects.get(author=user, character=id))
        except CharacterComment.DoesNotExist:
            pass
    
    comments = list(CharacterComment.objects.annotate(
                        author_name=name_expression('author')
                    ).filter(character=id).order_by('-created').values())
    for row in comments:
        created = row.get('created')
        row['created_display'] = timezone.localtime(created).strftime('%Y-%m-%d') if created else ''

    adjusted_graph, graph_meta = adjust_character_graph(data.get('graph'), comments)
    data['graph'] = adjusted_graph
            
    char_data = model_to_dict(char)
    char_data['name'] = translated_character_field(char, language, 'name')
    char_data['description'] = translated_character_field(char, language, 'description')
    char_data['group'] = translated_character_field(char, language, 'group')
    char_data['color'] = character_graph_color(char.id, char.color)
    char_data['datas'] = data

    skin_urls = list(dict.fromkeys(url for url in [char.img] + [i.image for i in skinImgs] if url))
    token_urls = list(dict.fromkeys(url for url in [i.image for i in tokenImgs] if url))

    payload = {
        'char': char_data,
        "graphMeta": graph_meta,
        "passive": passive,
        "skin": skin_urls,
        "token": token_urls,
        "selfComment": selfComment,
        "comments": comments,
    }
    if include_insights:
        payload['insights'] = build_character_insights(
            char,
            language,
            identity_card_ids=identity_card_ids,
            use_cache=use_cache,
        )
    return payload


def save_character_comment(form, user):
    """검증한 CharacterCommentForm을 저장한다. 캐릭터마다 한 사람이 하나만 쓰고 다시 쓰면 고쳐진다."""
    scores = {}
    for key in COMMENT_SCORES:
        value = form.cleaned_data[key]
        scores[key] = None if value is None or value < 0 else min(int(value), 10)
    comment, _created = CharacterComment.objects.update_or_create(
        author=user, character=form.cleaned_data['character'],
        defaults={'comment': form.cleaned_data['comment'], **scores},
    )
    return comment


def writeComment(req):
    if req.method != 'POST':
        raise Http404()
    if not req.user.is_authenticated:
        raise PermissionError()
    form = CharacterCommentForm(req.POST)
    if not form.is_valid():
        return HttpResponse("실패")
    save_character_comment(form, req.user)
    return HttpResponse("성공")


def deleteComment(req):
    if req.method != 'POST':
        raise Http404()
    if not req.user.is_authenticated:
        return JsonResponse({'ok': False, 'error': 'auth_required'}, status=401)
    raw_id = req.POST.get('character', '')
    if not str(raw_id).isdigit():
        return JsonResponse({'ok': False, 'error': 'invalid_character'}, status=400)
    deleted_count, _ = CharacterComment.objects.filter(
        author=req.user,
        character_id=int(raw_id),
    ).delete()
    return JsonResponse({'ok': True, 'deleted': deleted_count > 0})
