"""계정의 진행 중인 자동 판정 대전(다른 기기에서 이어받기, docs/PLAY_PROTOCOL.md "다른 기기에서 이어하기").

자리 토큰은 대전을 시작한 기기(브라우저 localStorage, 앱 WebView)에만 남는다. 로그인한 계정이 앉은 자리
(``document.seat_users``)는 서버가 알므로, 같은 계정으로 로그인한 다른 기기(PC 웹, 휴대폰 웹, 앱)에 그 자리의
주소를 돌려줘 이어서 둘 수 있게 한다. 한 자리에 여러 기기가 함께 접속해도 되므로 먼저 연 기기를 끊지는 않는다.
"""

from django.db.models import Q
from django.utils import timezone

from .play_match import game_finished
from .play_start import play_url

ACTIVE_LIMIT = 5


def _character(player):
    character = (player or {}).get('character') or {}
    return {key: character.get(key) for key in ('id', 'name', 'icon_img') if character.get(key) is not None}


def _seat_row(session, side, document):
    from .models import LumenSimulatorSession

    other = 'p2' if side == 'p1' else 'p1'
    state = document.get('state') or {}
    players = state.get('players') or {}
    preparation = document.get('preparation') or {}
    controllers = {'p1': session.player1_controller, 'p2': session.player2_controller}
    names = {'p1': session.player1_name, 'p2': session.player2_name}
    token = session.player1_token if side == 'p1' else session.player2_token
    return {
        'view_token': session.view_token,
        'seat': side,
        'seat_token': token,
        'url': play_url(session.view_token, side, token),
        'status': 'playing' if preparation.get('status', 'playing') == 'playing' else 'preparing',
        'kind': 'ai' if LumenSimulatorSession.CONTROLLER_AI in controllers.values() else 'pvp',
        'me': {'name': (players.get(side) or {}).get('name') or names[side], 'character': _character(players.get(side))},
        'opponent': {
            'name': (players.get(other) or {}).get('name') or names[other],
            'character': _character(players.get(other)),
            'controller': controllers[other],
        },
        'turn': int(state.get('turn') or 0),
        'phase': str(state.get('phase') or ''),
        'game_number': int(preparation.get('game_number') or 1),
        'updated_at': session.updated_at.isoformat() if session.updated_at else None,
    }


def active_games(user, limit=ACTIVE_LIMIT):
    """계정이 사람 자리에 앉은, 끝나지 않고 만료되지 않은 자동 대전. 최근에 움직인 순."""
    from .models import LumenSimulatorSession

    if user is None or not getattr(user, 'is_authenticated', False):
        return []
    now = timezone.now()
    sessions = (
        LumenSimulatorSession.objects.filter(mode=LumenSimulatorSession.MODE_AUTOMATIC)
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .filter(Q(document__seat_users__p1=user.id) | Q(document__seat_users__p2=user.id))
        .order_by('-updated_at', '-id')[:limit * 2]
    )
    rows = []
    for session in sessions:
        document = session.document or {}
        if document.get('tutorial') or (document.get('scenario') or {}).get('enabled') or (document.get('practice') or {}).get('enabled'):
            continue
        if game_finished(document.get('state')) and (document.get('preparation') or {}).get('status', 'playing') == 'playing':
            continue
        seat_users = document.get('seat_users') or {}
        for side, controller in (('p1', session.player1_controller), ('p2', session.player2_controller)):
            if controller == LumenSimulatorSession.CONTROLLER_HUMAN and seat_users.get(side) == user.id:
                rows.append(_seat_row(session, side, document))
        if len(rows) >= limit:
            break
    return rows[:limit]
