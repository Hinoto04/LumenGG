"""랜덤 관전: 지금 진행 중인 자동 판정 대전 하나를 골라 관전자 주소를 준다.

관전자 주소(``?game=<view_token>``)는 자리 토큰이 없으므로 ``view_side_for_token``이 'viewer' 시점으로
카드·이벤트를 거른다. 손패·덱 등 비공개 카드는 어느 쪽 것도 보이지 않는다.

후보는 전적(``SimulatorGameRecord``)이 "진행 중"인 게임, 즉 로그인한 플레이어가 앉아 덱 준비를 마친
AI·방·퀵 매치 대전이다. 훈련장·튜토리얼·시나리오는 전적이 남지 않으므로 처음부터 빠진다.
"""

import random
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .play_active import _character
from .play_match import game_finished
from .play_start import play_url

# 이 시간 안에 움직임이 있던 게임만 "진행 중"으로 본다(자리를 비운 채 멈춘 게임은 뺀다).
LIVE_WINDOW = timedelta(minutes=10)
CANDIDATE_LIMIT = 60


def _live_session_ids(user=None, now=None):
    """진행 중인 게임의 세션 번호. 최근에 움직인 순.

    세션 문서는 한 줄에 1MB가 넘으므로 여기서는 읽지 않는다. 문서까지 함께 고르면 조건에 맞지 않는 오래된
    기록의 문서도 모두 읽어, 로비를 연 사람마다 5초에 한 번씩 1초 넘게 걸렸다.
    """
    from .models import LumenSimulatorSession, SimulatorGameRecord

    now = now or timezone.now()
    records = (
        SimulatorGameRecord.objects.filter(status=SimulatorGameRecord.STATUS_PLAYING, session__isnull=False)
        .filter(session__mode=LumenSimulatorSession.MODE_AUTOMATIC, session__updated_at__gte=now - LIVE_WINDOW)
        .filter(Q(session__expires_at__isnull=True) | Q(session__expires_at__gt=now))
        .order_by('-session__updated_at')
    )
    if user is not None and getattr(user, 'is_authenticated', False):
        # 내가 앉은 게임은 관전 대상이 아니다(이어하기는 진행 중인 대전 목록이 맡는다).
        records = records.exclude(player1_user=user).exclude(player2_user=user)
    return list(dict.fromkeys(records.values_list('session_id', flat=True)[:CANDIDATE_LIMIT]))


def _candidates(user=None, now=None):
    from .models import LumenSimulatorSession

    ids = _live_session_ids(user, now)
    sessions = LumenSimulatorSession.objects.in_bulk(ids)
    rows = []
    for session_id in ids:
        session = sessions.get(session_id)
        if session is None:
            continue
        document = session.document or {}
        if (document.get('practice') or {}).get('enabled') or document.get('tutorial'):
            continue
        if (document.get('preparation') or {}).get('status', 'playing') != 'playing':
            continue
        if game_finished(document.get('state')):
            continue
        rows.append(session)
    return rows


def live_count(user=None):
    """로비에 보일 진행 중인 게임 수. 자주 불리므로 문서를 읽지 않고 센다.

    끝난 게임은 전적이 닫히고 훈련장·튜토리얼은 전적이 없어, 기록만 세어도 고를 수 있는 게임 수와 같다.
    """
    return len(_live_session_ids(user))


def _player(session, document, side):
    players = (document.get('state') or {}).get('players') or {}
    names = {'p1': session.player1_name, 'p2': session.player2_name}
    controllers = {'p1': session.player1_controller, 'p2': session.player2_controller}
    player = players.get(side) or {}
    return {
        'name': player.get('name') or names[side],
        'character': _character(player),
        'controller': controllers[side],
    }


# 이름 없이 만든 대전(앞 둘)과 로그인하지 않고 들어온 방(뒤 둘)의 자리 이름
DEFAULT_NAMES = {'플레이어1', '플레이어2', '플레이어 1', '플레이어 2'}


def viewer_players(session, document=None, sides=('p1', 'p2')):
    """관전 화면에 보일 자리별 이름 ``{side: {name, controller, level}}``.

    세션에 저장된 이름은 뒤에 캐릭터가 붙어 있어(``이름(캐릭터)``) 떼어 낸다. AI 대전처럼 이름 없이 만든 대전은
    그 자리에 앉은 계정의 이름을 쓰고, 그것도 없으면 빈 문자열이다(화면이 P1·P2로 적는다).
    AI 자리의 ``level``은 세션에 고정된 난이도(easy/normal/hard)이고, 난이도가 없는 대전은 None이다.
    """
    from .models import LumenSimulatorSession
    from .play_rooms import _display_name
    from .simulator_services import seat_user

    document = session.document or {} if document is None else document
    result = {}
    for side, stored, controller in (
        ('p1', session.player1_name, session.player1_controller),
        ('p2', session.player2_name, session.player2_controller),
    ):
        if side not in sides:
            continue
        name = str(stored or '')
        if name.endswith(')') and '(' in name:
            name = name[:name.rfind('(')].strip()
        ai = controller == LumenSimulatorSession.CONTROLLER_AI
        if not ai and (not name or name in DEFAULT_NAMES):
            name = _display_name(seat_user(session, side), '')
        level = (document.get('ai_difficulty') or {}).get('level') if ai else None
        result[side] = {'name': name, 'controller': controller, 'level': level}
    return result


def opponent_player(session, document, seat):
    """대전 중인 플레이어에게 줄 상대 자리의 이름 ``{상대: {name, controller, level}}``.

    훈련장은 한 사람이 양쪽을 움직이고 튜토리얼은 각본이라 주지 않는다. 자동 난이도로 시작한 플레이어에게는
    서버가 맞춘 강도 대신 고른 그대로 ``auto``를 준다.
    """
    if (document.get('practice') or {}).get('enabled') or document.get('tutorial'):
        return None
    other = 'p2' if seat == 'p1' else 'p1'
    player = viewer_players(session, document, (other,))[other]
    if player['level'] and (document.get('ai_difficulty') or {}).get('requested') == 'auto':
        player['level'] = 'auto'
    return {other: player}


def watch_row(session):
    document = session.document or {}
    state = document.get('state') or {}
    return {
        'view_token': session.view_token,
        'url': play_url(session.view_token),
        'p1': _player(session, document, 'p1'),
        'p2': _player(session, document, 'p2'),
        'turn': int(state.get('turn') or 0),
        'game_number': int((document.get('preparation') or {}).get('game_number') or 1),
    }


def random_live_game(user=None, exclude=''):
    """진행 중인 게임 하나. 사람끼리의 대전을 먼저 고른다. ``exclude``(지금 보던 게임)는 고르지 않는다."""
    from .models import LumenSimulatorSession

    sessions = _candidates(user)
    if exclude:
        sessions = [session for session in sessions if session.view_token != exclude]
    if not sessions:
        return None
    human = LumenSimulatorSession.CONTROLLER_HUMAN
    pvp = [s for s in sessions if s.player1_controller == human and s.player2_controller == human]
    return watch_row(random.choice(pvp or sessions))
