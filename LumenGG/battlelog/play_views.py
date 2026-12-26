"""Game client (play/) page and its JSON endpoints.

The client itself is a static bundle built from play/ into static/play/
(``npm run build:django`` in play/). See docs/PLAY_PROTOCOL.md.
"""

import json

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_GET, require_POST

from common.language import (
    LANGUAGE_SESSION_KEY,
    SUPPORTED_LANGUAGE_CODES,
    get_language,
    translated_character_field,
    ui_text,
)
from deck.models import Deck

from .models import LumenSimulatorSession
from .game.ai_profile import STYLE_CHOICES, ProfileError
from .play_start import active_ai_decks, opens_in_game_client, session_links, start_session
from .simulator_services import role_for_token, simulator_queryset
from .views import deck_rows, deck_search_rows, public_deck_rows


def _json_body(request):
    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def _bundle_version():
    """번들 파일의 수정 시각. 주소에 붙여 배포 뒤 브라우저가 예전 번들을 계속 쓰지 않게 한다."""
    import os

    from django.contrib.staticfiles import finders

    path = finders.find('play/play.js')
    try:
        return str(int(os.path.getmtime(path))) if path else ''
    except OSError:
        return ''


@ensure_csrf_cookie
@require_GET
def play(req):
    """Single page: lobby without a query, a game with ?game=&seat=&token=.

    ``?lang=ko|en|ja`` (the app WebView passes its own language) is kept in the
    session only, so the page and its API calls answer in that language. It does
    not change a signed-in user's saved site language.
    """
    language = str(req.GET.get('lang') or '').strip().lower()[:2]
    if language in SUPPORTED_LANGUAGE_CODES:
        req.session[LANGUAGE_SESSION_KEY] = language
    context = {'bundle_version': _bundle_version()}
    # ?combos는 앱이 WebView로 여는 콤보 루트 목록이라 머리글 없이 연다.
    if not req.GET.get('game') and not req.GET.get('replay') and not {'fixtures', 'combos'} & set(req.GET):
        # 대전 전 화면(로비)은 다른 DB 화면처럼 사이트 머리글(navbar) 아래에 둔다.
        # 대전과 리플레이는 대전판이 화면 전체를 써야 하므로 머리글 없는 페이지로 연다.
        return render(req, 'battlelog/play_lobby.html', context)
    return render(req, 'battlelog/play.html', context)


@require_GET
def play_ai_file(req, kind, name, digest):
    """AI를 계산할 브라우저가 받는 파일(``ai_client_files``). 주소에 내용 해시가 있어 오래 캐시한다."""
    from . import ai_client_files
    from .models import RulesetRelease

    try:
        if kind == 'engine':
            current, data = ai_client_files.engine_file()
        elif kind == 'model':
            current, data = ai_client_files.model_file(name)
        elif kind == 'ruleset':
            current, data = ai_client_files.ruleset_file(int(name))
        else:
            raise KeyError(kind)
    except (KeyError, ValueError, RulesetRelease.DoesNotExist):
        raise Http404
    if digest != current:
        raise Http404          # 배포 전에 연 화면이다. 새 상태를 받으면 새 주소를 쓴다.
    response = HttpResponse(data, content_type='application/octet-stream')
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response


@require_GET
def play_decks(req):
    """Deck picker: ?q= searches like the start page, ?mine=1 lists the user's decks,
    ?public=1[&character=<id>&sort=<recent|bookmark|oldest|name|character>] lists public decks."""
    if req.GET.get('public'):
        character = str(req.GET.get('character') or '')
        return JsonResponse(public_deck_rows(
            req, int(character) if character.isdigit() else None, str(req.GET.get('sort') or 'recent'),
        ))
    if req.GET.get('mine'):
        if not req.user.is_authenticated:
            return JsonResponse({'decks': [], 'login_required': True})
        decks = (
            Deck.objects.filter(author=req.user, deleted=False)
            .select_related('author__data', 'character')
            .order_by('-created', '-id')[:60]
        )
        return JsonResponse({'decks': deck_rows(req, decks)})
    return JsonResponse({'decks': deck_search_rows(req, req.GET.get('q', ''))})


TUTORIAL_CREATE_LIMIT = 20          # 같은 주소에서
TUTORIAL_CREATE_WINDOW = 10 * 60    # 이 시간(초) 동안 만들 수 있는 튜토리얼 수


def _client_address(req):
    forwarded = str(req.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
    return forwarded or str(req.META.get('REMOTE_ADDR') or '')


def _tutorial_rate_limited(req):
    from django.core.cache import cache

    key = f'battlelog:tutorial-new:{_client_address(req)}'
    if cache.add(key, 1, TUTORIAL_CREATE_WINDOW):
        return False
    try:
        return cache.incr(key) > TUTORIAL_CREATE_LIMIT
    except ValueError:  # 그 사이 만료됨
        cache.add(key, 1, TUTORIAL_CREATE_WINDOW)
        return False


@require_GET
def play_tutorials(req):
    """튜토리얼 단원 목록과 지금 시작할 수 있는지(docs/TUTORIAL.md)."""
    return JsonResponse({'tutorials': tutorial_rows(get_language(req))})


def tutorial_rows(language):
    """튜토리얼 단원 목록. 웹 로비와 앱 API(mobile_api/simulator.py)가 함께 쓴다."""
    from .automatic_services import automatic_mode_release
    from .tutorial import LESSONS, lesson_available

    release = automatic_mode_release()
    rows = []
    for lesson in LESSONS.values():
        available, _reason = lesson_available(lesson, release)
        title = lesson.get('title') or {}
        summary = lesson.get('summary') or {}
        rows.append({
            'id': lesson['id'],
            'title': title.get(language) or title.get('ko') or lesson['id'],
            'summary': summary.get(language) or summary.get('ko') or '',
            'steps': len(lesson.get('steps') or []),
            'level': lesson.get('level') or 'basic',
            'available': available,
        })
    return rows


def create_tutorial_play_session(lesson_id):
    """(payload, status). 로그인 없이도 만들 수 있다(덱을 쓰지 않는다)."""
    from .tutorial import TutorialUnavailable, create_tutorial_session

    try:
        session = create_tutorial_session(lesson_id)
    except TutorialUnavailable as exc:
        return {'ok': False, 'error': str(exc)}, 503
    return {'ok': True, 'mode': session.mode, 'lesson': lesson_id, **session_links(session)}, 201


@require_POST
def play_tutorial_new(req):
    if _tutorial_rate_limited(req):
        return JsonResponse({'ok': False, 'error': '잠시 후 다시 시도해주세요.'}, status=429)
    body = _json_body(req)
    payload, status = create_tutorial_play_session(str(body.get('lesson') or 'basic-1'))
    return JsonResponse(payload, status=status)


@require_GET
def play_ai_decks(req):
    """Registered AI opponents for the lobby (operators curate them in admin)."""
    return JsonResponse({'ai_decks': ai_deck_rows(get_language(req))})


def ai_deck_rows(language):
    """AI opponent rows shared by the web lobby and the mobile API (same list, same order)."""
    styles = dict(STYLE_CHOICES)
    rows = []
    for ai_deck in active_ai_decks():
        try:
            style = ai_deck.profile()['style']
        except ProfileError:
            continue  # 설정 오류가 있는 AI는 로비에 내놓지 않는다.
        character = ai_deck.deck.character
        rows.append({
            'id': ai_deck.id,
            'name': ai_deck.name,
            'description': ai_deck.description,
            'style': style,
            'style_label': ui_text(styles.get(style, style), language),
            'character': translated_character_field(character, language, 'name'),
            'character_id': character.id,
            'character_img': character.icon_img or character.img or '',
            'deck_id': ai_deck.deck_id,
            'deck_name': ai_deck.deck.name,
        })
    return rows


def _ai_difficulty(body):
    from .game.ai_difficulty import AUTO, CHOICES

    value = str(body.get('ai_difficulty') or AUTO)
    if value not in CHOICES:
        raise ValueError('AI 난이도가 올바르지 않습니다.')
    return value


def create_play_session(user, body):
    """Validate a JSON request and create a session (automatic by default). Returns (payload, status)."""
    opponent = body.get('opponent', 'ai')
    if opponent == 'practice':
        return create_practice_session(user, body)
    if opponent not in ('ai', 'human'):
        return {'ok': False, 'error': '상대 종류가 올바르지 않습니다.'}, 400
    mode = body.get('mode', LumenSimulatorSession.MODE_AUTOMATIC)
    if mode not in (LumenSimulatorSession.MODE_AUTOMATIC, LumenSimulatorSession.MODE_MANUAL):
        return {'ok': False, 'error': '대전 방식이 올바르지 않습니다.'}, 400
    if mode == LumenSimulatorSession.MODE_MANUAL and opponent != 'human':
        return {'ok': False, 'error': '수동 대전은 사람끼리만 할 수 있습니다.'}, 400
    try:
        session = start_session(
            user,
            player1_deck_id=body.get('p1_deck'),
            player2_deck_id=body.get('p2_deck'),
            mode=mode,
            opponent=opponent,
            player1_name=str(body.get('player1_name') or '')[:40],
            player2_name=str(body.get('player2_name') or '')[:40],
            ready_timeout_seconds=body.get('ready_timeout_seconds', 0),
            effect_timeout_seconds=body.get('effect_timeout_seconds', 0),
            regulation_version_id=body.get('regulation_version_id') or None,
            ai_deck_id=body.get('ai_deck') if opponent == 'ai' else None,
            ai_difficulty=_ai_difficulty(body) if opponent == 'ai' else None,
        )
    except PermissionError as exc:
        return {'ok': False, 'error': ' '.join(exc.args[0])}, 403
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}, 400
    links = session_links(session)
    if not opens_in_game_client(session):
        # Character-specific passive panels exist only on the legacy page.
        links['legacy'] = True
        links['urls'] = {role: _legacy_url(session, role) for role in links['urls']}
    return {'ok': True, 'mode': session.mode, **links}, 201


def create_practice_session(user, body):
    """훈련장(play_practice): 내 덱(p1_deck)과 상대 덱(p2_deck)으로 한 사람이 양쪽을 조작하는 세션."""
    from .play_practice import start_practice_session

    if not getattr(user, 'is_authenticated', False):
        return {'ok': False, 'error': '훈련장은 로그인한 뒤 이용할 수 있습니다.'}, 403
    try:
        session = start_practice_session(
            user, player1_deck_id=body.get('p1_deck'), player2_deck_id=body.get('p2_deck'),
        )
    except PermissionError as exc:
        return {'ok': False, 'error': ' '.join(exc.args[0])}, 403
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}, 400
    links = session_links(session)
    # 한 사람이 p1 자리에서 양쪽을 조작한다. p2 자리 주소는 주지 않는다.
    links['seats'].pop('p2', None)
    links['urls'].pop('p2', None)
    return {'ok': True, 'mode': session.mode, 'practice': True, **links}, 201


def _legacy_url(session, role):
    from django.urls import reverse
    if role == 'viewer':
        return reverse('battlelog:simulatorView', kwargs={'view_token': session.view_token})
    token = session.player1_token if role == 'p1' else session.player2_token
    return reverse('battlelog:simulatorSeat', kwargs={
        'view_token': session.view_token, 'seat': role, 'seat_token': token,
    })


@require_POST
def play_new(req):
    payload, status = create_play_session(req.user, _json_body(req))
    return JsonResponse(payload, status=status)


@require_POST
def play_preparation_check(req, view_token):
    """Validate a deck preparation candidate without saving it.

    Only the seat's own registered deck is checked, so this reveals nothing
    the player does not already know.
    """
    from deck.validation import validate

    session = get_object_or_404(simulator_queryset(), view_token=view_token)
    body = _json_body(req)
    side = role_for_token(session, body.get('seat', ''), body.get('seat_token', ''))
    if side not in ('p1', 'p2'):
        raise PermissionDenied()
    preparation = (session.document or {}).get('preparation')
    if not preparation or preparation.get('status') != 'editing':
        return JsonResponse({'ok': False, 'error': '준비 중인 대전이 아닙니다.'}, status=409)
    player = preparation['players'][side]
    ruleset = session.ruleset_release.snapshot if session.ruleset_release_id else None
    try:
        report = validate(
            player['registered'], stage='setup',
            active=body.get('active', player['active']), ruleset=ruleset,
            sudden_death=bool(preparation.get('sudden_death')),
        )
    except (TypeError, ValueError, KeyError) as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
    return JsonResponse({'ok': True, 'report': report})




@require_POST
def play_preparation_decks(req, view_token):
    """다음 게임에서 바꿀 내 덱 목록. 로그인하지 않은 앱 WebView는 그 자리에 앉은 계정의 덱을 준다.

    좌석 토큰이 있어야 하며 그 자리 플레이어의 덱만 보여 준다.
    """
    from .simulator_services import seat_user

    session = get_object_or_404(simulator_queryset(), view_token=view_token)
    body = _json_body(req)
    side = role_for_token(session, body.get('seat', ''), body.get('seat_token', ''))
    if side not in ('p1', 'p2'):
        raise PermissionDenied()
    user = req.user if req.user.is_authenticated else seat_user(session, side)
    if not user:
        return JsonResponse({'decks': [], 'login_required': True})
    decks = (
        Deck.objects.filter(author=user, deleted=False)
        .select_related('author__data', 'character')
        .order_by('-created', '-id')[:60]
    )
    return JsonResponse({'decks': deck_rows(req, decks)})


@require_POST
def play_player_settings(req, view_token):
    """대전 메뉴의 계정별 설정 읽기·저장. 본문 ``seat``, ``seat_token``, 저장할 때 ``update``.

    로그인했으면 그 계정, 아니면(앱 WebView) 이 자리에 앉은 계정의 설정이다. 둘 다 없으면 쓸 수 없다.
    """
    from .play_settings import load_settings, save_settings
    from .simulator_services import seat_user

    session = get_object_or_404(simulator_queryset(), view_token=view_token)
    body = _json_body(req)
    side = role_for_token(session, body.get('seat', ''), body.get('seat_token', ''))
    if side not in ('p1', 'p2'):
        raise PermissionDenied()
    user = req.user if req.user.is_authenticated else seat_user(session, side)
    if not user:
        return JsonResponse({'ok': True, 'available': False, 'settings': None})
    if 'update' in body:
        try:
            settings = save_settings(user, body['update'])
        except ValueError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
    else:
        settings = load_settings(user)
    return JsonResponse({'ok': True, 'available': True, 'settings': settings})

# ---------------------------------------------------------------------------
# 방 · 퀵 매치 (play_rooms.py). 자리 토큰은 주소에 싣지 않고 POST 본문으로만 주고받는다.

def _room_endpoint(handler):
    """RoomError를 {ok: false, error} 400 응답으로 바꾼다."""
    from functools import wraps

    from .play_rooms import RoomError

    @wraps(handler)
    def wrapped(req, *args, **kwargs):
        try:
            return handler(req, _json_body(req), *args, **kwargs)
        except RoomError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)

    return require_POST(wrapped)


def _room_json(room, token, status=200):
    from .play_rooms import room_view

    return JsonResponse({'ok': True, 'token': token, 'room': room_view(room, token)}, status=status)


@_room_endpoint
def play_room_create(req, body):
    from .play_rooms import create_room

    room = create_room(req.user, body)
    return _room_json(room, room.host_token, status=201)


@_room_endpoint
def play_room_state(req, body, code):
    from .play_rooms import poll_room

    token = str(body.get('token') or '')
    return _room_json(poll_room(code, token), token)


@_room_endpoint
def play_room_join(req, body, code):
    from .play_rooms import join_room

    room, token = join_room(req.user, code, body)
    return _room_json(room, token)


@_room_endpoint
def play_room_deck(req, body, code):
    from .play_rooms import set_deck

    token = str(body.get('token') or '')
    return _room_json(set_deck(req.user, code, token, body.get('deck_id')), token)


@_room_endpoint
def play_room_ready(req, body, code):
    from .play_rooms import set_ready

    token = str(body.get('token') or '')
    return _room_json(set_ready(code, token, bool(body.get('ready'))), token)


@_room_endpoint
def play_room_leave(req, body, code):
    from .play_rooms import leave_room

    token = str(body.get('token') or '')
    return _room_json(leave_room(code, token), token)


@_room_endpoint
def play_room_away(req, body, code):
    """대기 화면이 닫힐 때(pagehide) 보내는 알림."""
    from .play_rooms import mark_away

    mark_away(code, str(body.get('token') or ''))
    return JsonResponse({'ok': True})


@_room_endpoint
def play_room_visibility(req, body, code):
    """방장이 대기 중인 방을 공개·비공개로 바꾼다(본문 ``public``)."""
    from .play_rooms import set_public

    token = str(body.get('token') or '')
    return _room_json(set_public(code, token, body.get('public')), token)


@require_GET
def play_public_rooms(req):
    """로비의 공개 방 목록: 들어갈 수 있는(대기 중 · 빈자리 · 방장 접속 중) 공개 방만 준다."""
    from .play_rooms import public_rooms

    return JsonResponse({'ok': True, 'rooms': public_rooms(req.user)})


def play_quick_status(req):
    """퀵 매치 메뉴: 지금 매칭을 기다리는 플레이어 수(전체·진행 방식별). 개인 정보 없이 숫자만 준다."""
    from .play_rooms import quick_waiting_count, quick_waiting_counts

    # 여러 방식을 받아들이는 사람은 방식별 인원에 각각 들어가므로 전체 인원은 따로 센다.
    from .play_watch import live_count

    return JsonResponse({
        'ok': True, 'waiting': quick_waiting_count(), 'formats': quick_waiting_counts(),
        # 랜덤 관전으로 볼 수 있는 진행 중인 게임 수
        'live': live_count(req.user),
    })


@require_GET
def play_watch_random(req):
    """랜덤 관전: 진행 중인 게임 하나의 관전자 주소. 비공개 카드는 관전자 시점에서 가려진다."""
    from .play_watch import random_live_game

    exclude = req.GET.get('exclude', '')
    game = random_live_game(req.user, exclude=exclude)
    if game is None:
        message = '다른 진행 중인 게임이 없습니다.' if exclude else '지금 진행 중인 게임이 없습니다.'
        return JsonResponse({'ok': False, 'error': message}, status=404)
    return JsonResponse({'ok': True, **game})


@_room_endpoint
def play_quick(req, body):
    from .play_rooms import quick_match

    # 웹 로비는 기다리는 상대가 없으면 공개 방의 빈자리에도 들어간다. ``rooms: false``로 끌 수 있다.
    room, token = quick_match(req.user, body, rooms=body.get('rooms', True) is not False)
    return _room_json(room, token, status=201)


# ---------------------------------------------------------------------------
# 전적 · 리플레이 (play_records.py)

@require_GET
def play_active_games(req):
    """로그인한 계정의 진행 중인 대전(다른 기기에서 이어받기). 자리 주소를 준다."""
    from .play_active import active_games

    if not req.user.is_authenticated:
        return JsonResponse({'games': [], 'login_required': True})
    return JsonResponse({'games': active_games(req.user)})


@require_GET
def play_records(req):
    """로그인한 계정의 최근 전적과 합계."""
    from .play_records import user_records

    if not req.user.is_authenticated:
        return JsonResponse({'records': [], 'summary': None, 'login_required': True})
    return JsonResponse(user_records(req.user))


def _replay_record(token):
    from .models import SimulatorGameRecord

    return get_object_or_404(SimulatorGameRecord, token=str(token or ''))


@require_GET
@gzip_page
def play_replay(req, token):
    """리플레이 장면. ``?seat=p1|p2``로 시점을 고른다(그 자리에 사람이 앉았던 경우만).

    장면마다 전체 상태가 들어 있어 긴 게임은 10MB를 넘는다. 압축하면 수십 분의 1로 줄어
    휴대폰(앱 WebView)에서도 받을 수 있다.
    """
    from .play_records import replay_available, replay_payload

    record = _replay_record(token)
    if not replay_available(record):
        return JsonResponse({'ok': False, 'error': '리플레이를 볼 수 없습니다. 보관 기간이 지났거나 기록되지 않은 게임입니다.'}, status=404)
    user = req.user if req.user.is_authenticated else None
    return JsonResponse(replay_payload(record, str(req.GET.get('seat') or ''), user))


@require_GET
def play_saved_replays(req):
    """로그인한 계정이 저장한 리플레이."""
    from .play_records import user_saved

    if not req.user.is_authenticated:
        return JsonResponse({'saved': [], 'login_required': True})
    return JsonResponse(user_saved(req.user))


@require_GET
def play_public_replays(req):
    """플레이어가 공개한 리플레이. ``?q=``로 제목·플레이어·캐릭터 이름을 찾고 ``?kind=ai|pvp``로 거르며 ``?offset=``으로 더 본다."""
    from .play_records import public_replays

    try:
        offset = int(req.GET.get('offset') or 0)
    except ValueError:
        offset = 0
    return JsonResponse(public_replays(str(req.GET.get('q') or ''), offset, kind=str(req.GET.get('kind') or '')))


@require_POST
def play_replay_save(req, token):
    """리플레이 저장(또는 제목·공개 여부 변경). 본문 {seat, title, public}."""
    from .play_records import ReplayError, save_replay, _saved_info

    if not req.user.is_authenticated:
        return JsonResponse({'ok': False, 'error': '로그인해야 리플레이를 저장할 수 있습니다.'}, status=401)
    record = _replay_record(token)
    body = _json_body(req)
    try:
        saved = save_replay(
            req.user, record, seat=str(body.get('seat') or ''), title=str(body.get('title') or ''),
            public=bool(body.get('public')),
        )
    except ReplayError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
    return JsonResponse({'ok': True, 'saved': _saved_info(saved)})


@require_POST
def play_replay_unsave(req, token):
    from .play_records import unsave_replay

    if not req.user.is_authenticated:
        return JsonResponse({'ok': False, 'error': '로그인이 필요합니다.'}, status=401)
    return JsonResponse({'ok': True, 'removed': unsave_replay(req.user, _replay_record(token))})


@require_GET
def play_replay_card_metadata(req, token):
    """리플레이 카드 이미지·효과문. 세션이 지워진 뒤에도 볼 수 있도록 기록 토큰으로 받는다."""
    from .simulator_services import serialize_simulator_card_metadata
    from .views import _simulator_card_ids

    _replay_record(token)
    return JsonResponse({
        'cards': serialize_simulator_card_metadata(_simulator_card_ids(req), language=get_language(req)),
    })


# ---------------------------------------------------------------------------
# 콤보 루트 연구(훈련장, combo_research.py)


@require_POST
def play_combo_drafts(req, view_token):
    """훈련장 판정에서 끝난 콤보의 루트 초안. 본문 {seat, seat_token}."""
    from .combo_research import extract_combo_drafts
    from .play_practice import is_practice_session

    session = get_object_or_404(simulator_queryset(), view_token=view_token)
    body = _json_body(req)
    if role_for_token(session, body.get('seat', ''), body.get('seat_token', '')) not in ('p1', 'p2'):
        raise PermissionDenied()
    if not is_practice_session(session):
        return JsonResponse({'ok': False, 'error': '훈련장에서만 콤보 루트를 연구할 수 있습니다.'}, status=409)
    from .simulator_services import passive_display_label

    language = get_language(req)
    drafts = extract_combo_drafts(session.document)
    for draft in drafts:
        # 카운터·상태 이름을 대전 화면과 같은 말로 바꾼다(엔진 상태에는 키만 있을 수 있다).
        for item in draft['conditions']['counters'] + draft['conditions']['states']:
            entry = {'label': item['label'], **({'count': item['value']} if item in draft['conditions']['counters'] else {})}
            if item['label'] == item['key'] or not item['label']:
                item['label'] = passive_display_label(item['key'], entry, language)
    version = session.ruleset_release.version if session.ruleset_release_id else ''
    return JsonResponse({'ok': True, 'drafts': drafts, 'release_version': version})


def _combo_route_queryset(user):
    from django.db.models import Q

    from .models import ComboResearchRoute

    visible = Q(is_public=True)
    if user.is_authenticated:
        visible |= Q(author=user)
    return ComboResearchRoute.objects.filter(visible).select_related('author__data')


def play_combo_routes(req):
    """GET: 공개 루트와 내 루트(``?character=``, ``?mine=1``, ``?q=``). POST: 새 루트 저장(로그인)."""
    from .combo_research import ComboRouteError, clean_submission, route_damages, route_row
    from .models import ComboResearchRoute

    if req.method == 'POST':
        if not req.user.is_authenticated:
            return JsonResponse({'ok': False, 'error': '로그인해야 콤보 루트를 저장할 수 있습니다.'}, status=401)
        body = _json_body(req)
        try:
            fields = clean_submission(body)
        except ComboRouteError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
        route = ComboResearchRoute.objects.create(
            author=req.user, release_version=str(body.get('release_version') or '')[:64], **fields,
        )
        return JsonResponse({'ok': True, 'route': route_row(route, req.user)}, status=201)
    if req.method != 'GET':
        return JsonResponse({'ok': False, 'error': 'GET 또는 POST만 됩니다.'}, status=405)
    routes = _combo_route_queryset(req.user)
    character = str(req.GET.get('character') or '')
    if character.isdigit():
        routes = routes.filter(character_id=int(character))
    if req.GET.get('mine') == '1':
        if not req.user.is_authenticated:
            return JsonResponse({'routes': [], 'login_required': True})
        routes = routes.filter(author=req.user)
    query = str(req.GET.get('q') or '').strip()[:40]
    if query:
        from django.db.models import Q

        routes = routes.filter(Q(name__icontains=query) | Q(note__icontains=query) | Q(character_name__icontains=query))
    routes = list(routes[:100])
    damages = route_damages(routes)
    return JsonResponse({
        'routes': [route_row(route, req.user, damages) for route in routes],
        'login_required': not req.user.is_authenticated,
    })


def play_combo_export(req):
    """GET: 볼 수 있는 루트를 글로. ``?ids=3,1``(적은 순서), ``images·conditions·effects·note=0``이면 뺀다."""
    from .combo_export import MAX_EXPORT_ROUTES, OPTIONS, export_routes

    if req.method != 'GET':
        return JsonResponse({'ok': False, 'error': 'GET만 됩니다.'}, status=405)
    ids = [int(item) for item in str(req.GET.get('ids') or '')[:400].split(',') if item.isascii() and item.isdigit()]
    ids = list(dict.fromkeys(ids))[:MAX_EXPORT_ROUTES]
    found = _combo_route_queryset(req.user).in_bulk([pk for pk in ids if pk < 2 ** 31])
    routes = [found[pk] for pk in ids if pk in found]
    if not routes:
        return JsonResponse({'ok': False, 'error': '내보낼 콤보 루트가 없습니다.'}, status=404)
    options = {key: req.GET.get(key) != '0' for key in OPTIONS}
    return JsonResponse({'ok': True, 'count': len(routes), **export_routes(routes, options)})


def play_combo_route(req, route_id):
    """GET: 루트 하나. POST: 고치기(쓴 사람·운영진). 본문 ``{"delete": true}``면 지운다."""
    from .combo_research import ComboRouteError, clean_submission, merge_route_flags, route_row

    route = get_object_or_404(_combo_route_queryset(req.user), pk=route_id)
    if req.method == 'GET':
        return JsonResponse({'route': route_row(route, req.user)})
    if req.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'GET 또는 POST만 됩니다.'}, status=405)
    if not route_row(route, req.user)['can_edit']:
        raise PermissionDenied()
    body = _json_body(req)
    if body.get('delete'):
        route.delete()
        return JsonResponse({'ok': True, 'deleted': True})
    try:
        fields = clean_submission({
            'character': {'id': route.character_id, 'name': route.character_name},
            'route': merge_route_flags(route.route, body['route']) if 'route' in body else route.route,
            'damage': route.damage,
            **{key: body[key] for key in ('name', 'note', 'conditions', 'visibility') if key in body},
            **({} if 'name' in body else {'name': route.name}),
            **({} if 'note' in body else {'note': route.note}),
            **({} if 'conditions' in body else {'conditions': route.conditions}),
            **({} if 'visibility' in body else {'visibility': 'public' if route.is_public else 'private'}),
        })
    except ComboRouteError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
    for key in ('name', 'note', 'route', 'conditions', 'is_public'):
        setattr(route, key, fields[key])
    route.save(update_fields=['name', 'note', 'route', 'conditions', 'is_public', 'updated_at'])
    return JsonResponse({'ok': True, 'route': route_row(route, req.user)})
