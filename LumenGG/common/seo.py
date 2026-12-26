"""검색엔진에 알려 줄 정본 주소와 색인에서 뺄 화면을 한곳에서 정한다.

같은 내용이 새 UI·``/v2/``·``/legacy/``·이름 주소로 함께 열리므로, 모든 화면이
번호로 된 새 UI 주소 하나를 정본으로 가리킨다. 주소 자체는 옮기지 않는다.
"""

from django.conf import settings
from django.urls import NoReverseMatch, reverse

CANONICAL_ROUTES = {
    'card:indexV2': 'card:index',
    'card:legacyIndex': 'card:index',
    'card:detailV2': 'card:detail',
    'card:legacyDetail': 'card:detail',
    'card:characterV2': 'card:character',
    'card:legacyCharacter': 'card:character',
    'deck:indexV2': 'deck:index',
    'deck:legacyIndex': 'deck:index',
    'deck:detailV2': 'deck:detail',
    'deck:legacyDetail': 'deck:detail',
    'qna:indexV2': 'qna:index',
    'qna:legacyIndex': 'qna:index',
    'qna:detailV2': 'qna:detail',
    'qna:legacyDetail': 'qna:detail',
    'collection:indexV2': 'collection:index',
    'collection:legacyIndex': 'collection:index',
    'common:userpageV2': 'common:userpage',
    'common:legacyUserpage': 'common:userpage',
}

AUTH_VIEWS = frozenset({
    'common:login', 'common:loginV2', 'common:legacyLogin',
    'common:signup', 'common:signupV2', 'common:legacySignup',
})

# 로그인·내려받기·원본 데이터처럼 검색 결과로 나올 까닭이 없는 화면.
NOINDEX_VIEWS = AUTH_VIEWS | frozenset({
    'common:mypage', 'common:mypageV2', 'common:legacyMypage',
    'card:comment', 'card:commentList', 'card:charDetail',
    'deck:export', 'deck:capture', 'deck:captureV2', 'deck:legacyCapture',
    'stat:detailData', 'stat:lcdcsdata',
    'password_reset', 'password_resetV2', 'password_resetLegacy',
    'password_reset_done', 'password_reset_doneV2', 'password_reset_doneLegacy',
    'password_reset_confirm', 'password_reset_confirmV2', 'password_reset_confirmLegacy',
    'password_reset_complete', 'password_reset_completeV2', 'password_reset_completeLegacy',
})


def view_name(request):
    match = getattr(request, 'resolver_match', None)
    return match.view_name if match else ''


def set_canonical(request, route, *args):
    """주소에 번호가 없는 화면(카드 이름 주소 등)이 정본 주소를 직접 정한다."""
    request.canonical_path = reverse(route, args=args)


def _list_page(request):
    """목록의 2쪽부터는 그 쪽이 정본이다. 검색 조건이 붙으면 첫 목록으로 모은다."""
    filled = {key for key, values in request.GET.lists() if any(values)}
    page = request.GET.get('page', '')
    if filled == {'page'} and page.isascii() and page.isdigit() and int(page) > 1:
        return f'?page={int(page)}'
    return ''


def canonical_url(request):
    """이 화면의 정본 주소. 정본을 둘 까닭이 없으면 빈 문자열."""
    name = view_name(request)
    if not name or name in NOINDEX_VIEWS:
        return ''
    path = getattr(request, 'canonical_path', '')
    if not path:
        path = request.path
        if name in CANONICAL_ROUTES:
            try:
                path = reverse(CANONICAL_ROUTES[name], kwargs=request.resolver_match.kwargs)
            except NoReverseMatch:
                pass
    return f'{settings.CANONICAL_ORIGIN}{path}{_list_page(request)}'


def login_next(request):
    """로그인한 뒤 돌아올 주소. 로그인 화면에서는 받은 값을 그대로 넘겨 겹겹이 쌓이지 않게 한다."""
    if view_name(request) in AUTH_VIEWS:
        return request.GET.get('next', '')
    return request.get_full_path()


class NoIndexMiddleware:
    """``NOINDEX_VIEWS``의 응답에 색인 제외 머리말을 붙인다. 파일·JSON 응답에도 통한다."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if view_name(request) in NOINDEX_VIEWS:
            response['X-Robots-Tag'] = 'noindex'
        return response
