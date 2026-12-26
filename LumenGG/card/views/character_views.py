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
from common.nicknames import name_expression

import json, math

def index(req, template_name='character/index.html'):
    id = req.GET.get('id', '2')
    chars = list(Character.objects.filter(Q(pack__released__lte=timezone.now())).prefetch_related('translations').order_by('pack__released'))
    charnum = len(chars)+1
    charnum2 = math.ceil(len(chars)/2)+2
    form = CharacterCommentForm()
    
    context = {
        'chars': chars,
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


def character_detail(char, language, user):
    """캐릭터 화면 자료. 웹과 앱 API(mobile_api/encyclopedia.py)가 함께 쓴다."""
    id = char.id
    data = translated_character_datas(char, language)
    for i in data['identity']:
        cards = Card.objects.prefetch_related('translations').only('id', 'name', 'img_mid').filter(id=i['card'])
        i['card'] = [
            {
                'id': card.id,
                'name': translated_card_field(card, language, 'name'),
                'img_mid': card.img_mid,
            }
            for card in cards
        ]
    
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
            
    char_data = model_to_dict(char)
    char_data['name'] = translated_character_field(char, language, 'name')
    char_data['description'] = translated_character_field(char, language, 'description')
    char_data['group'] = translated_character_field(char, language, 'group')
    char_data['datas'] = data

    return {
        'char': char_data,
        "passive": passive,
        "skin": [char.img] + [i.image for i in skinImgs],
        "token": [i.image for i in tokenImgs],
        "selfComment": selfComment,
        "comments": comments,
    }

COMMENT_SCORES = ('power', 'combo', 'reversal', 'safety', 'tempo')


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
