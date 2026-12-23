"""마이페이지(프로필): 덱·대회·업적·꾸미기·계정 탭.

탭마다 필요한 것만 조회한다. 다른 사람의 프로필에서는 꾸미기·계정 탭이 없고, 공개된 덱과 볼 수 있는 대회만 보인다.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, IntegerField, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from card.models import Character
from deck.models import CardInDeck, Deck, DeckLike
from tournament.history import attach_result, hosted_tournaments, joined_tournaments

from .achievements import ACHIEVEMENTS, achievement_rows, evaluate, unlocked_panels
from .cosmetics import (
    DEFAULT_SLEEVE,
    PANELS,
    panel_for,
    sleeve_choices,
    sleeve_exists,
    user_data,
)
from .language import get_language, translated_character_field, ui_text
from .models import UserAchievement, UserData

DECKS_PER_PAGE = 12
TOURNAMENTS_PER_PAGE = 10

DECK_SORTS = {
    'recent': ('최신순', ('-created', '-id')),
    'oldest': ('오래된순', ('created', 'id')),
    'name': ('이름순', ('name', '-id')),
    'likes': ('추천순', ('-likecount', '-created', '-id')),
}

PUBLIC_TABS = (('decks', '덱'), ('tournaments', '대회'), ('achievements', '업적'))
OWNER_TABS = PUBLIC_TABS + (('customize', '꾸미기'), ('account', '계정'))


def _visible_decks(target, own):
    decks = Deck.objects.filter(author=target, deleted=False)
    return decks if own else decks.filter(visibility=Deck.VISIBILITY_PUBLIC)


def _deck_tab(req, target, own):
    visible = _visible_decks(target, own)
    keyword = req.GET.get('q', '').strip()[:100]
    character = req.GET.get('character', '')
    visibility = req.GET.get('visibility', '') if own else ''
    sort = req.GET.get('sort', '')
    sort = sort if sort in DECK_SORTS else 'recent'

    decks = visible
    if keyword:
        decks = decks.filter(Q(name__icontains=keyword) | Q(keyword__icontains=keyword) | Q(tags__icontains=keyword))
    if character.isdigit() and len(character) < 10:
        decks = decks.filter(character_id=int(character))
    else:
        character = ''
    if visibility in dict(Deck.VISIBILITY_CHOICES):
        decks = decks.filter(visibility=visibility)
    else:
        visibility = ''

    likes = DeckLike.objects.filter(deck=OuterRef('pk'), like=True).order_by().values('deck').annotate(n=Count('id')).values('n')
    ultimate_cards = CardInDeck.objects.select_related('card').filter(card__ultimate=True).order_by('card__name')
    decks = (
        decks.select_related('author', 'character', 'trait_card')
        .annotate(likecount=Coalesce(Subquery(likes, output_field=IntegerField()), 0))
        .prefetch_related(Prefetch('cids', queryset=ultimate_cards, to_attr='ultimate_cards'))
        .order_by(*DECK_SORTS[sort][1])
    )
    # 고를 캐릭터는 이 사람이 덱을 만든 캐릭터만, 덱이 많은 순서로 보여 준다.
    counts = dict(visible.order_by().values_list('character_id').annotate(n=Count('id')))
    characters = sorted(Character.objects.filter(pk__in=counts), key=lambda item: (-counts[item.pk], item.pk))
    for item in characters:
        item.deck_count = counts[item.pk]
    paginator = Paginator(decks, DECKS_PER_PAGE)
    page = paginator.get_page(req.GET.get('page'))
    return {
        'decks': page,
        'page_numbers': paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1),
        'deck_characters': characters,
        'deck_total': sum(counts.values()),
        'filters': {'q': keyword, 'character': character, 'visibility': visibility, 'sort': sort},
        'filtered': bool(keyword or character or visibility),
        'sort_choices': [(key, label) for key, (label, _) in DECK_SORTS.items()],
        'visibility_choices': Deck.VISIBILITY_CHOICES if own else (),
    }


def _tournament_tab(req, target, own):
    joined = Paginator(joined_tournaments(target, req.user), TOURNAMENTS_PER_PAGE)
    hosted = Paginator(hosted_tournaments(target, req.user), TOURNAMENTS_PER_PAGE)
    joined_page = joined.get_page(req.GET.get('joined'))
    hosted_page = hosted.get_page(req.GET.get('hosted'))
    for row in joined_page:
        attach_result(row, req.user)
    return {
        'joined': joined_page,
        'joined_numbers': joined.get_elided_page_range(joined_page.number, on_each_side=2, on_ends=1),
        'hosted': hosted_page,
        'hosted_numbers': hosted.get_elided_page_range(hosted_page.number, on_each_side=2, on_ends=1),
    }


def _achievement_tab(req, target, own):
    rows = achievement_rows(target, progress=own)
    return {
        'achievements': rows,
        'achievement_total': len(rows),
    }


def _customize_tab(req, target, own):
    language = get_language(req)
    unlocked = unlocked_panels(target)
    data = user_data(target)
    sleeve = data.sleeve if data and sleeve_exists(data.sleeve) else DEFAULT_SLEEVE
    return {
        'panels': [
            {'panel': panel, 'unlocked': panel.key in unlocked, 'achievement': ACHIEVEMENTS.get(panel.achievement)}
            for panel in PANELS.values()
        ],
        'sleeves': sleeve_choices(lambda character: translated_character_field(character, language, 'name')),
        'selected_sleeve': sleeve,
        'characters': Character.objects.order_by('id'),
    }


def _account_tab(req, target, own):
    return {}


TAB_BUILDERS = {
    'decks': _deck_tab,
    'tournaments': _tournament_tab,
    'achievements': _achievement_tab,
    'customize': _customize_tab,
    'account': _account_tab,
}


def profileV2(req, id=0):
    if id == 0 and req.user.is_authenticated:
        id = req.user.id
    target = User.objects.select_related('data__character').filter(id=id).first()
    if target is None:
        raise Http404()
    own = req.user == target
    if own:
        language = get_language(req)
        fresh = [ui_text(item.name, language) for item in evaluate(target)]
        if fresh:
            # 처음 열면 예전 기록까지 한꺼번에 세어 여러 개가 나올 수 있으므로 한 줄로 알린다.
            messages.success(req, f'{ui_text("업적 달성", language)}: {", ".join(fresh)}')

    tabs = OWNER_TABS if own else PUBLIC_TABS
    tab = req.GET.get('tab', '')
    tab = tab if tab in dict(tabs) else 'decks'
    data = user_data(target)
    context = {
        'target': target,
        'target_data': data,
        'own': own,
        'panel': panel_for(data.panel if data else ''),
        'tabs': tabs,
        'tab': tab,
        'profile_url': reverse('common:userpage', args=[target.id]),
        'earned_count': UserAchievement.objects.filter(user=target, key__in=ACHIEVEMENTS).count(),
        **TAB_BUILDERS[tab](req, target, own),
    }
    return render(req, 'common/userpage_v2.html', context)


def nameToProfileV2(req, name):
    target = User.objects.filter(username=name).first()
    if target is None:
        raise Http404()
    return profileV2(req, target.id)


@login_required(login_url='common:login')
@require_POST
def customize(req):
    """꾸미기 저장. 열지 못한 패널이나 없는 슬리브를 보내면 아무것도 바꾸지 않는다."""
    panel = req.POST.get('panel', '')
    sleeve = req.POST.get('sleeve', '')
    character_id = req.POST.get('character', '')
    language = get_language(req)
    back = f'{reverse("common:mypage")}?tab=customize'

    character = None
    if character_id:
        character = Character.objects.filter(pk=int(character_id)).first() if character_id.isdigit() and len(character_id) < 10 else None
        if character is None:
            messages.error(req, ui_text('고를 수 없는 캐릭터입니다.', language))
            return redirect(back)
    if panel not in unlocked_panels(req.user):
        messages.error(req, ui_text('아직 열리지 않은 패널입니다.', language))
        return redirect(back)
    if not sleeve_exists(sleeve):
        messages.error(req, ui_text('고를 수 없는 슬리브입니다.', language))
        return redirect(back)
    UserData.objects.update_or_create(
        user=req.user, defaults={'panel': panel, 'sleeve': sleeve, 'character': character},
    )
    messages.success(req, ui_text('꾸미기를 저장했습니다. 다음 대전부터 적용됩니다.', language))
    return redirect(back)
