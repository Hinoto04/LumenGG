"""Automatic simulator matches for the app.

The app picks decks natively (JWT, so private decks of the signed-in user work)
and then opens the game client page in a WebView. The WebView needs no login:
seat tokens in the returned URLs authorize the seats.

사람끼리 대전은 웹 로비와 같은 방 · 퀵 매치(battlelog/play_rooms.py)를 쓴다. 각 플레이어는 자기 덱만 고르고,
덱 권한은 JWT 계정으로 확인한다. 자리 토큰은 본문 `token`으로만 주고받는다.
"""
from functools import wraps

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from battlelog import play_rooms, play_views
from battlelog.play_views import ai_deck_rows, create_play_session
from common.language import normalize_language


@api_view(['GET'])
@permission_classes([AllowAny])
def ai_decks(request):
    """웹 로비와 같은 AI 상대 목록(운영진이 관리자 화면에서 등록). 대전은 sessions에 `ai_deck`으로 만든다."""
    language = normalize_language(request.query_params.get('language') or 'ko')
    rows = ai_deck_rows(language)
    for row in rows:
        if row['character_img']:
            row['character_img'] = request.build_absolute_uri(row['character_img'])
    return Response({'ai_decks': rows})


@api_view(['POST'])
@permission_classes([AllowAny])
def sessions(request):
    payload, status = create_play_session(request.user, request.data)
    if payload.get('ok'):
        payload['urls'] = {role: request.build_absolute_uri(url) for role, url in payload['urls'].items()}
    return Response(payload, status=status)


def _room_endpoint(handler):
    """RoomError를 {ok: false, error} 400 응답으로 바꾼다."""

    @api_view(['POST'])
    @permission_classes([AllowAny])
    @wraps(handler)
    def wrapped(request, *args, **kwargs):
        body = request.data if isinstance(request.data, dict) else {}
        try:
            return handler(request, body, *args, **kwargs)
        except play_rooms.RoomError as exc:
            return Response({'ok': False, 'error': str(exc)}, status=400)

    return wrapped


def _room_response(request, room, token, status=200):
    view = play_rooms.room_view(room, token)
    if view.get('play_url'):
        view['play_url'] = request.build_absolute_uri(view['play_url'])
    # 방 초대 링크(사이트 로비). 앱이 없는 상대도 브라우저로 참가할 수 있다.
    if view['kind'] == 'room':
        view['invite_url'] = request.build_absolute_uri(f'/battlelog/simulator/?room={room.code}')
    return Response({'ok': True, 'token': token, 'room': view}, status=status)


def _token(body):
    return str(body.get('token') or '')


@_room_endpoint
def room_create(request, body):
    room = play_rooms.create_room(request.user, body)
    return _room_response(request, room, room.host_token, status=201)


@_room_endpoint
def room_state(request, body, code):
    return _room_response(request, play_rooms.poll_room(code, _token(body)), _token(body))


@_room_endpoint
def room_join(request, body, code):
    room, token = play_rooms.join_room(request.user, code, body)
    return _room_response(request, room, token)


@_room_endpoint
def room_deck(request, body, code):
    room = play_rooms.set_deck(request.user, code, _token(body), body.get('deck_id'))
    return _room_response(request, room, _token(body))


@_room_endpoint
def room_ready(request, body, code):
    room = play_rooms.set_ready(code, _token(body), bool(body.get('ready')))
    return _room_response(request, room, _token(body))


@_room_endpoint
def room_leave(request, body, code):
    return _room_response(request, play_rooms.leave_room(code, _token(body)), _token(body))


@_room_endpoint
def room_visibility(request, body, code):
    """방장이 대기 중인 방을 공개·비공개로 바꾼다(본문 ``public``)."""
    room = play_rooms.set_public(code, _token(body), body.get('public'))
    return _room_response(request, room, _token(body))


@api_view(['GET'])
@permission_classes([AllowAny])
def public_rooms(request):
    """공개 방 목록(웹 로비와 같다). 들어가기는 rooms/<code>/join."""
    return Response({'ok': True, 'rooms': play_rooms.public_rooms(request.user)})


@_room_endpoint
def quick(request, body):
    # 공개 방 배정은 그것을 아는 앱(본문 rooms: true)만 쓴다. 예전 앱은 응답 kind가 늘 quick이라고 여긴다.
    room, token = play_rooms.quick_match(request.user, body, rooms=body.get('rooms') is True)
    return _room_response(request, room, token, status=201)


@api_view(['GET'])
@permission_classes([AllowAny])
def quick_status(request):
    """퀵 매치 메뉴: 지금 매칭을 기다리는 플레이어 수(전체·진행 방식별). 숫자만 준다."""
    # 여러 방식을 받아들이는 사람은 방식별 인원에 각각 들어가므로 전체 인원은 따로 센다.
    from battlelog.play_watch import live_count

    return Response({
        'ok': True, 'waiting': play_rooms.quick_waiting_count(), 'formats': play_rooms.quick_waiting_counts(),
        # 랜덤 관전으로 볼 수 있는 진행 중인 게임 수(내가 앉은 게임은 뺀다)
        'live': live_count(request.user),
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def watch_random(request):
    """랜덤 관전(웹 play_watch_random과 같다). 주소는 WebView로 여는 관전자 절대 주소다."""
    from battlelog.play_watch import random_live_game

    game = random_live_game(request.user, exclude=str(request.query_params.get('exclude') or ''))
    if game is None:
        return Response({'ok': False, 'error': '지금 진행 중인 게임이 없습니다.'}, status=404)
    game['url'] = request.build_absolute_uri(game['url'])
    return Response({'ok': True, **game})


@api_view(['GET'])
@permission_classes([AllowAny])
def active(request):
    """앱: JWT 계정의 진행 중인 대전. 웹(PC·휴대폰)에서 시작한 대전도 WebView로 이어받는다(battlelog/play_active.py)."""
    from battlelog.play_active import active_games

    if not request.user.is_authenticated:
        return Response({'games': [], 'login_required': True})
    games = active_games(request.user)
    for game in games:
        game['url'] = request.build_absolute_uri(game['url'])
    return Response({'games': games})


@api_view(['GET'])
@permission_classes([AllowAny])
def records(request):
    """앱의 전적 목록(JWT 계정). 리플레이 주소는 WebView로 여는 절대 주소다(battlelog/play_records.py)."""
    from battlelog.play_records import user_records

    if not request.user.is_authenticated:
        return Response({'records': [], 'summary': None, 'login_required': True})
    data = user_records(request.user)
    for row in data['records']:
        row['replay_url'] = request.build_absolute_uri(row['replay_url'])
    return Response(data)


def _absolute_replays(request, rows):
    for row in rows:
        row['replay_url'] = request.build_absolute_uri(row['replay_url'])
    return rows


@api_view(['GET'])
@permission_classes([AllowAny])
def saved_replays(request):
    """JWT 계정이 저장한 리플레이."""
    from battlelog.play_records import user_saved

    if not request.user.is_authenticated:
        return Response({'saved': [], 'login_required': True})
    data = user_saved(request.user)
    _absolute_replays(request, data['saved'])
    return Response(data)


@api_view(['GET'])
@permission_classes([AllowAny])
def public_replays(request):
    """공개 리플레이(``q``, ``kind=ai|pvp``, ``offset``). 로그인하지 않아도 본다."""
    from battlelog import play_records

    params = request.query_params
    offset = str(params.get('offset') or '')
    data = play_records.public_replays(
        str(params.get('q') or ''), int(offset) if offset.isdecimal() else 0, kind=str(params.get('kind') or ''),
    )
    _absolute_replays(request, data['replays'])
    return Response(data)


@api_view(['GET'])
@permission_classes([AllowAny])
def replay_account(request, token):
    """리플레이 화면(WebView)의 저장 단추에 쓸 이 계정의 상태. WebView에는 로그인이 없어 앱이 대신 묻는다."""
    from battlelog.play_records import _saved_info, record_side
    from battlelog.models import SavedReplay

    record = play_views._replay_record(token)
    if not request.user.is_authenticated:
        return Response({'can_save': False, 'can_publish': False, 'saved': None})
    saved = SavedReplay.objects.filter(user=request.user, record=record).first()
    return Response({
        'can_save': True, 'can_publish': record_side(record, request.user) is not None,
        'saved': _saved_info(saved) if saved else None,
    })


def _as_play_view(view, *methods):
    """웹 대전 화면의 JSON 뷰를 JWT 계정으로 부른다. 권한과 검사는 웹 뷰가 그대로 맡는다.

    DRF가 인증한 사용자는 원래 요청(``_request.user``)에도 들어간다. 본문은 웹 뷰가 읽으므로 ``request.data``를
    먼저 읽지 않는다.
    """

    @api_view(list(methods))
    @permission_classes([AllowAny])
    def wrapped(request, *args, **kwargs):
        return view(request._request, *args, **kwargs)

    return wrapped


# 콤보 루트 연구와 리플레이 저장. 대전 화면이 앱 WebView에서 열렸을 때 앱이 대신 부른다(mobile/src/play-bridge.ts).
combo_routes = _as_play_view(play_views.play_combo_routes, 'GET', 'POST')
combo_route = _as_play_view(play_views.play_combo_route, 'GET', 'POST')
replay_save = _as_play_view(play_views.play_replay_save, 'POST')
replay_unsave = _as_play_view(play_views.play_replay_unsave, 'POST')


@api_view(['GET'])
@permission_classes([AllowAny])
def tutorials(request):
    """웹 로비와 같은 튜토리얼 단원 목록(battlelog/play_views.py play_tutorials). 로그인하지 않아도 된다."""
    from battlelog.play_views import tutorial_rows

    return Response({'tutorials': tutorial_rows(normalize_language(request.query_params.get('language') or 'ko'))})


@api_view(['POST'])
@permission_classes([AllowAny])
def tutorial(request):
    """튜토리얼 단원 대전을 새로 만든다. 덱을 쓰지 않으므로 로그인이 필요 없다. 웹과 같은 횟수 제한을 쓴다."""
    from battlelog.play_views import _tutorial_rate_limited, create_tutorial_play_session

    if _tutorial_rate_limited(request._request):
        return Response({'ok': False, 'error': '잠시 후 다시 시도해주세요.'}, status=429)
    body = request.data if isinstance(request.data, dict) else {}
    payload, status = create_tutorial_play_session(str(body.get('lesson') or 'basic-1'))
    if payload.get('ok'):
        payload['urls'] = {role: request.build_absolute_uri(url) for role, url in payload['urls'].items()}
    return Response(payload, status=status)
