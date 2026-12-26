"""마이페이지(프로필): 덱·대회·업적·꾸미기·계정 탭.

탭마다 필요한 것만 조회한다. 다른 사람의 프로필에서는 꾸미기·계정 탭이 없고, 공개된 덱과 볼 수 있는 대회만 보인다.
"""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, IntegerField, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from card.models import Character
from deck.models import CardInDeck, Deck, DeckLike
from tournament.history import attach_result, hosted_tournaments, joined_tournaments

from . import customization, unlocks as unlock_notices
from .achievements import achievement_groups, evaluate, featured_row, title_choices
from .cosmetics import FRAMES, panel_for, user_data
from .language import get_language, ui_text
from .models import UserAchievement
from .nicknames import NicknameError, name_q, set_nickname
from .seo import set_canonical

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
        decks.select_related('author__data', 'character', 'trait_card')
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
    groups = achievement_groups(target, get_language(req), progress=own, viewer=req.user)
    rows = [row for group in groups for row in group['rows']]
    return {
        'achievement_groups': groups,
        # 단계마다 하나로 센다. 프로필 위쪽의 업적 수와 같다.
        'achievement_total': sum(row['stage_count'] for row in rows),
        'achievement_earned': sum(row['stage'] for row in rows),
    }


def _customize_tab(req, target, own):
    return {
        'fields': customization.form(target, get_language(req)),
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
    set_canonical(req, 'common:userpage', target.id)
    own = req.user == target
    if own:
        # 이번에 이룬 것도 이 화면에 바로 반영한다. 알림은 모든 화면이 함께 쓰는 해금 알림(common.unlocks)이 띄운다.
        evaluate(target)

    tabs = OWNER_TABS if own else PUBLIC_TABS
    tab = req.GET.get('tab', '')
    tab = tab if tab in dict(tabs) else 'decks'
    data = user_data(target)
    language = get_language(req)
    chosen = customization.selection(target)
    context = {
        'target': target,
        'target_data': data,
        'own': own,
        'panel': panel_for(data.panel if data else ''),
        'frame': FRAMES.get(chosen['frame']),
        'title': next((item['name'] for item in title_choices([chosen['title']], language)), '') if chosen['title'] else '',
        'featured': featured_row(target, chosen['featured'], language, viewer=req.user),
        'tabs': tabs,
        'tab': tab,
        'profile_url': reverse('common:userpage', args=[target.id]),
        'earned_count': UserAchievement.objects.filter(user=target).count(),
        **TAB_BUILDERS[tab](req, target, own),
    }
    return render(req, 'common/userpage_v2.html', context)


def nameToProfileV2(req, name):
    target = User.objects.filter(name_q(None, 'exact', name)).first()
    if target is None:
        raise Http404()
    return profileV2(req, target.id)


@login_required(login_url='common:login')
@require_POST
def nickname(req):
    """계정 탭의 닉네임 변경. 비우면 아이디로 돌아간다."""
    language = get_language(req)
    try:
        set_nickname(req.user, req.POST.get('nickname', ''))
    except NicknameError as exc:
        messages.error(req, ui_text(str(exc), language))
    else:
        messages.success(req, ui_text('닉네임을 바꿨습니다.', language))
    return redirect(reverse('common:mypage') + '?tab=account')


def _customize_values(post):
    """꾸미기 폼에서 보낸 칸만 고른다. 캐릭터별 슬리브는 ``sleeve-<캐릭터 id>`` 칸으로 온다."""
    values = {name: post[name] for name in ('panel', 'frame', 'board', 'sleeve', 'title', 'featured') if name in post}
    if 'character' in post:
        values['character_id'] = post['character']
    sleeves = {name.removeprefix('sleeve-'): value for name, value in post.items() if name.startswith('sleeve-')}
    if sleeves:
        values['character_sleeves'] = sleeves
    return values


@login_required(login_url='common:login')
@require_POST
def customize(req):
    """꾸미기 저장. 열지 못한 패널이나 없는 슬리브를 보내면 아무것도 바꾸지 않는다."""
    language = get_language(req)
    try:
        customization.save(req.user, **_customize_values(req.POST))
    except customization.CustomizationError as exc:
        messages.error(req, ui_text(str(exc), language))
    else:
        messages.success(req, ui_text('꾸미기를 저장했습니다. 다음 대전부터 적용됩니다.', language))
    return redirect(f'{reverse("common:mypage")}?tab=customize')


@require_POST
def unlocks(req):
    """해금 알림(``common.unlocks``). 본문 ``seen``이 있으면 그 업적을 본 것으로 적고, 없으면 알릴 것을 돌려준다.

    앱의 대전 화면(WebView)은 로그인이 없으므로 ``game``·``seat``·``seat_token``으로 그 자리 계정을 찾는다.
    """
    try:
        body = json.loads(req.body or b'{}')
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    user = req.user if req.user.is_authenticated else _seat_account(body)
    if user is None:
        return JsonResponse({'ok': True, 'unlocks': []})
    if 'seen' in body:
        return JsonResponse({'ok': True, 'marked': unlock_notices.mark_seen(user, body['seen'])})
    language = get_language(req)
    return JsonResponse({
        'ok': True, 'unlocks': unlock_notices.pending(user, language), 'labels': unlock_notices.labels(language),
    })


def _seat_account(body):
    from battlelog.simulator_services import role_for_token, seat_user, simulator_queryset

    session = simulator_queryset().filter(view_token=str(body.get('game') or '')).first()
    if session is None:
        return None
    side = role_for_token(session, str(body.get('seat') or ''), str(body.get('seat_token') or ''))
    return seat_user(session, side) if side in ('p1', 'p2') else None
