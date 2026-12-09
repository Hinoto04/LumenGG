"""사람끼리 대전 대기실: 방(코드로 참가)과 퀵 매치.

화면은 대전 클라이언트 로비(play/src/Lobby.tsx)이고, 각 플레이어는 자기 덱만 고른다.
- 방: 방장이 방을 만들고 코드·링크를 보낸다. 참가자가 들어와 각자 덱을 고르고 둘 다 준비하면 대전을 만든다.
- 퀵 매치: 덱과 진행 방식(단판·3판 2선승·무한)을 정하고 기다리면, 같은 때 같은 방식으로 기다리는
  다른 플레이어와 짝을 지어 바로 대전을 만든다. 기다리는 퀵 매치 상대가 없으면 공개 방의 빈자리에 들어간다
  (``rooms=True``인 웹 로비 요청만). 그것도 없으면 새 퀵 매치 대기실을 만들어 기다린다.
- 공개 방: 방장이 공개로 만든 방은 로비의 공개 방 목록에 보이고 누구나 들어올 수 있다. 비공개 방(기본)은
  초대 링크·코드로만 들어온다.

자리마다 토큰을 주고 브라우저가 보관한다(로그인하지 않아도 된다). 덱 권한은 그 덱을 고른 플레이어의
계정으로 확인한다. 대전이 만들어지면 요청한 플레이어에게만 자기 좌석 주소를 준다.
"""

import secrets
from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from deck.models import Deck

from .models import LumenSimulatorSession, SimulatorRoom
from .play_match import MATCH_FORMATS, accepted_formats, common_format, normalize_match_formats
from .play_start import opens_in_game_client, play_url, start_session
from .simulator_services import can_view_deck_for_simulator

ROOM_LIFETIME = timedelta(hours=2)
QUICK_LIFETIME = timedelta(minutes=15)
# 퀵 매치 대기자는 화면이 이만큼 소식이 없으면 떠난 것으로 본다(짝을 짓지 않는다).
QUICK_STALE = timedelta(seconds=20)
# 공개 방도 방장 화면이 이만큼 소식이 없으면 목록·퀵 매치에서 뺀다(대기실은 1.5초마다 갱신한다).
PUBLIC_STALE = timedelta(seconds=20)
PUBLIC_LIST_LIMIT = 50
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
TIMER_DEFAULTS = {'ready_timeout_seconds': 10, 'effect_timeout_seconds': 30}


class RoomError(ValueError):
    """사용자에게 보여 줄 오류(한국어)."""


def _new_code():
    return ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def _new_token():
    return secrets.token_urlsafe(24)


def _display_name(user, fallback):
    if user is not None and getattr(user, 'is_authenticated', False):
        return (getattr(user, 'nickname', '') or user.get_username() or fallback)[:40]
    return fallback


def _user_or_none(user):
    return user if user is not None and getattr(user, 'is_authenticated', False) else None


def _load_deck(user, deck_id):
    try:
        deck = Deck.objects.select_related('character').get(id=int(deck_id), deleted=False)
    except (Deck.DoesNotExist, TypeError, ValueError):
        raise RoomError('덱을 찾을 수 없습니다.') from None
    if not can_view_deck_for_simulator(user or AnonymousUser(), deck):
        raise RoomError('이 덱을 쓸 권한이 없습니다.')
    return deck


def _options(body):
    mode = body.get('mode') or LumenSimulatorSession.MODE_AUTOMATIC
    if mode not in (LumenSimulatorSession.MODE_AUTOMATIC, LumenSimulatorSession.MODE_MANUAL):
        raise RoomError('대전 방식이 올바르지 않습니다.')
    options = {'mode': mode}
    for key, default in TIMER_DEFAULTS.items():
        value = body.get(key, default)
        options[key] = 0 if value in (None, '', 'none') else value
    return options


def _seat(room, token):
    if token and token == room.host_token:
        return 'host'
    if token and room.guest_token and token == room.guest_token:
        return 'guest'
    return None


def _deck_summary(deck, *, mine):
    """상대 덱은 캐릭터만 알려 준다(덱 구성은 대전에서 드러난다)."""
    if not deck:
        return None
    summary = {'character': deck.character.name if deck.character_id else ''}
    if mine:
        summary.update({'id': deck.id, 'name': deck.name})
    return summary


def room_view(room, token):
    """요청한 플레이어 시점의 방 상태."""
    seat = _seat(room, token)
    expired = room.status == SimulatorRoom.STATUS_WAITING and room.expires_at <= timezone.now()

    def seat_view(name):
        present = name == 'host' or bool(room.guest_token)
        return {
            'present': present,
            'name': getattr(room, f'{name}_name') if present else '',
            'deck': _deck_summary(getattr(room, f'{name}_deck'), mine=seat == name),
            'ready': bool(getattr(room, f'{name}_ready')) if present else False,
            'me': seat == name,
        }

    payload = {
        'code': room.code,
        'kind': room.kind,
        'status': SimulatorRoom.STATUS_CLOSED if expired else room.status,
        'options': room.options,
        'public': bool(room.is_public),
        'seat': seat,
        'seats': {'host': seat_view('host'), 'guest': seat_view('guest')},
        'error': room.error,
    }
    if room.kind == SimulatorRoom.KIND_QUICK and room.status == SimulatorRoom.STATUS_WAITING:
        # 퀵 매치 대기 화면: 지금 내가 고른 방식 중 하나로 매칭을 기다리는 플레이어 수(나 포함)
        payload['quick_waiting'] = quick_waiting_count(accepted_formats(room.options))
    if room.status == SimulatorRoom.STATUS_STARTED and room.session_id and seat:
        session = room.session
        role = 'p1' if seat == 'host' else 'p2'
        token_value = session.player1_token if role == 'p1' else session.player2_token
        if opens_in_game_client(session):
            payload['play_url'] = play_url(session.view_token, role, token_value)
        else:
            # 전용 패시브가 아직 예전 화면에만 있는 수동 대전
            payload['play_url'] = reverse('battlelog:simulatorSeat', kwargs={
                'view_token': session.view_token, 'seat': role, 'seat_token': token_value,
            })
        payload['view_token'] = session.view_token
        payload['seat_role'] = role
        payload['seat_token'] = token_value
    return payload


def _touch(room, seat):
    now = timezone.now()
    field = f'{seat}_seen_at'
    setattr(room, field, now)
    SimulatorRoom.objects.filter(pk=room.pk).update(**{field: now})


def create_room(user, body):
    options = _options(body)
    user = _user_or_none(user)
    deck = _load_deck(user, body['deck_id']) if body.get('deck_id') else None
    for _ in range(8):
        try:
            room = SimulatorRoom.objects.create(
                code=_new_code(), kind=SimulatorRoom.KIND_ROOM, options=options,
                host_token=_new_token(), host_user=user,
                host_name=_display_name(user, str(body.get('name') or '플레이어 1')[:40]),
                host_deck=deck, expires_at=timezone.now() + ROOM_LIFETIME,
                is_public=_truthy(body.get('public')),
            )
            return room
        except IntegrityError:
            continue
    raise RoomError('방을 만들지 못했습니다. 다시 시도해 주세요.')


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on', 'public')
    return bool(value)


def get_room(code):
    room = (
        SimulatorRoom.objects.select_related('host_deck__character', 'guest_deck__character', 'session')
        .filter(code=str(code or '').upper()).first()
    )
    if not room:
        raise RoomError('방을 찾을 수 없습니다. 코드를 확인해 주세요.')
    return room


def join_room(user, code, body):
    user = _user_or_none(user)
    with transaction.atomic():
        room = SimulatorRoom.objects.select_for_update().get(pk=get_room(code).pk)
        if room.kind != SimulatorRoom.KIND_ROOM:
            raise RoomError('퀵 매치에는 코드로 들어갈 수 없습니다.')
        if room.status != SimulatorRoom.STATUS_WAITING or room.expires_at <= timezone.now():
            raise RoomError('이미 시작했거나 닫힌 방입니다.')
        if room.guest_token:
            raise RoomError('이미 상대가 들어온 방입니다.')
        room.guest_token = _new_token()
        room.guest_user = user
        room.guest_name = _display_name(user, str(body.get('name') or '플레이어 2')[:40])
        room.guest_seen_at = timezone.now()
        if body.get('deck_id'):
            room.guest_deck = _load_deck(user, body['deck_id'])
        room.save()
    return room, room.guest_token


def _seat_or_error(room, token):
    seat = _seat(room, token)
    if not seat:
        raise RoomError('이 방의 참가자가 아닙니다.')
    return seat


def set_deck(user, code, token, deck_id):
    user = _user_or_none(user)
    with transaction.atomic():
        room = SimulatorRoom.objects.select_for_update().get(pk=get_room(code).pk)
        seat = _seat_or_error(room, token)
        if room.status != SimulatorRoom.STATUS_WAITING:
            raise RoomError('대전이 이미 시작되었습니다.')
        # 덱 권한은 지금 덱을 고르는 플레이어 계정으로 확인한다.
        setattr(room, f'{seat}_deck', _load_deck(user, deck_id))
        setattr(room, f'{seat}_user', user or getattr(room, f'{seat}_user'))
        setattr(room, f'{seat}_ready', False)
        room.save()
    return room


def set_ready(code, token, ready):
    with transaction.atomic():
        room = SimulatorRoom.objects.select_for_update().get(pk=get_room(code).pk)
        seat = _seat_or_error(room, token)
        if room.status != SimulatorRoom.STATUS_WAITING:
            return room
        if ready and not getattr(room, f'{seat}_deck'):
            raise RoomError('먼저 덱을 고르세요.')
        setattr(room, f'{seat}_ready', bool(ready))
        room.save()
        if room.host_ready and room.guest_ready and room.host_deck_id and room.guest_deck_id:
            _start(room)
    return room


def leave_room(code, token):
    with transaction.atomic():
        room = SimulatorRoom.objects.select_for_update().get(pk=get_room(code).pk)
        seat = _seat_or_error(room, token)
        if room.status != SimulatorRoom.STATUS_WAITING:
            return room
        if seat == 'host':
            room.status = SimulatorRoom.STATUS_CLOSED
        else:
            room.guest_token = None
            room.guest_user = None
            room.guest_name = ''
            room.guest_deck = None
            room.guest_ready = False
            room.guest_seen_at = None
            room.host_ready = False
        room.save()
    return room


def set_public(code, token, public):
    """방장이 대기 중인 방의 공개 여부를 바꾼다."""
    with transaction.atomic():
        room = SimulatorRoom.objects.select_for_update().get(pk=get_room(code).pk)
        if _seat_or_error(room, token) != 'host':
            raise RoomError('방장만 공개 여부를 바꿀 수 있습니다.')
        if room.kind != SimulatorRoom.KIND_ROOM:
            raise RoomError('퀵 매치 대기실은 공개 여부를 바꿀 수 없습니다.')
        if room.status == SimulatorRoom.STATUS_WAITING:
            room.is_public = _truthy(public)
            room.save(update_fields=['is_public', 'updated_at'])
    return room


def _public_waiting(now=None):
    """들어갈 수 있는 공개 방: 대기 중이고, 참가자 자리가 비었고, 만료되지 않았고, 방장 화면이 살아 있다.

    튜토리얼·시나리오·AI 대전은 방(SimulatorRoom)을 거치지 않고 세션을 바로 만들므로 여기에 오지 않는다.
    대전과 이어진 방(session)도 혹시 몰라 뺀다.
    """
    now = now or timezone.now()
    return SimulatorRoom.objects.filter(
        kind=SimulatorRoom.KIND_ROOM, is_public=True, status=SimulatorRoom.STATUS_WAITING,
        guest_token__isnull=True, session__isnull=True, expires_at__gt=now,
        host_seen_at__gte=now - PUBLIC_STALE,
    )


def public_rooms(user=None):
    """로비의 공개 방 목록(오래 기다린 방부터). 토큰·덱 구성은 싣지 않는다."""
    user = _user_or_none(user)
    rows = (
        _public_waiting().select_related('host_deck__character')
        .order_by('created_at')[:PUBLIC_LIST_LIMIT]
    )
    result = []
    for room in rows:
        options = room.options or {}
        result.append({
            'code': room.code,
            'host_name': room.host_name,
            'character': room.host_deck.character.name if room.host_deck_id and room.host_deck.character_id else '',
            'host_ready': bool(room.host_ready),
            'mode': options.get('mode') or LumenSimulatorSession.MODE_AUTOMATIC,
            'ready_timeout_seconds': options.get('ready_timeout_seconds'),
            'effect_timeout_seconds': options.get('effect_timeout_seconds'),
            'format': options.get('format') or None,
            'created_at': room.created_at.isoformat(),
            'mine': bool(user and room.host_user_id == user.pk),
        })
    return result


def _claim_public_room(user, deck, name, match_formats, now):
    """퀵 매치: 기다리는 공개 방(자동 판정)의 빈 참가자 자리에 들어간다. 없으면 None.

    두 사람이 같은 방을 잡지 않도록 후보를 잠그고(select_for_update), 자리를 채울 때도
    ``guest_token IS NULL`` 조건부 UPDATE로 한 번 더 확인한다(잠금이 없는 DB에서도 한 명만 성공한다).
    """
    # 대기실은 몇 개뿐이라 진행 방식·대전 방식은 옵션을 읽어 직접 거른다(DB마다 JSON 조회가 달라서).
    candidates = _public_waiting(now)
    if user is not None:
        candidates = candidates.exclude(host_user=user)
    for room in candidates.select_for_update().order_by('created_at'):
        options = room.options or {}
        if (options.get('mode') or LumenSimulatorSession.MODE_AUTOMATIC) != LumenSimulatorSession.MODE_AUTOMATIC:
            continue  # 퀵 매치는 자동 판정만
        room_formats = accepted_formats(options)
        chosen = common_format(match_formats, room_formats) if room_formats else match_formats[0]
        if not chosen:
            continue
        token = _new_token()
        claimed = SimulatorRoom.objects.filter(
            pk=room.pk, status=SimulatorRoom.STATUS_WAITING, guest_token__isnull=True,
        ).update(
            guest_token=token, guest_user=user, guest_name=name, guest_deck=deck,
            guest_ready=True, guest_seen_at=now, updated_at=now,
            options={**options, 'format': chosen},
        )
        if not claimed:
            continue
        room.refresh_from_db()
        if room.host_ready and room.host_deck_id:
            _start(room)
        return room, token
    return None


def poll_room(code, token):
    room = get_room(code)
    seat = _seat(room, token)
    if seat:
        _touch(room, seat)
    return room


def _start(room):
    """두 자리가 준비되면 대전을 만든다(방장 p1, 참가자 p2). 잠근 방 안에서 부른다."""
    options = room.options or {}
    try:
        session = start_session(
            room.host_user or AnonymousUser(),
            player1_deck_id=room.host_deck_id,
            player2_deck_id=room.guest_deck_id,
            mode=options.get('mode') or LumenSimulatorSession.MODE_AUTOMATIC,
            opponent='human',
            player1_name=room.host_name,
            player2_name=room.guest_name,
            ready_timeout_seconds=options.get('ready_timeout_seconds', TIMER_DEFAULTS['ready_timeout_seconds']),
            effect_timeout_seconds=options.get('effect_timeout_seconds', TIMER_DEFAULTS['effect_timeout_seconds']),
            player2_user=room.guest_user or AnonymousUser(),
            match_format=options.get('format'),
        )
    except (PermissionError, ValueError) as exc:
        message = ' '.join(exc.args[0]) if isinstance(exc, PermissionError) else str(exc)
        room.error = message[:200]
        room.host_ready = False
        room.guest_ready = False
        room.save()
        return
    room.session = session
    room.status = SimulatorRoom.STATUS_STARTED
    room.error = ''
    room.save()


def _quick_waiting(now=None):
    """지금 퀵 매치를 기다리는(화면이 살아 있는) 대기실. 짝을 지을 후보와 같은 기준이다."""
    now = now or timezone.now()
    return SimulatorRoom.objects.filter(
        kind=SimulatorRoom.KIND_QUICK, status=SimulatorRoom.STATUS_WAITING,
        guest_token__isnull=True, expires_at__gt=now,
        host_seen_at__gte=now - QUICK_STALE,
    )


def quick_waiting_count(match_formats=None):
    """퀵 매치 메뉴에 보여 줄, 지금 매칭을 기다리는 플레이어 수(나를 포함할 수 있다).

    ``match_formats``(방식 하나나 목록)를 주면 그중 하나라도 받아들이는 사람만 센다(짝을 지을 수 있는 사람).
    """
    if isinstance(match_formats, str):
        match_formats = [match_formats]
    rows = [accepted_formats(options) for options in _quick_waiting().values_list('options', flat=True)]
    if match_formats:
        return sum(1 for formats in rows if set(formats) & set(match_formats))
    return len(rows)


def quick_waiting_counts():
    """진행 방식별 대기 인원. 여러 방식을 받아들이는 사람은 각 방식에 한 번씩 센다.

    대기실은 몇 개뿐이라 옵션을 읽어 직접 센다(DB마다 JSON 조회가 달라서).
    """
    counts = {fmt: 0 for fmt in MATCH_FORMATS}
    for options in _quick_waiting().values_list('options', flat=True):
        for fmt in accepted_formats(options):
            counts[fmt] += 1
    return counts


def quick_match(user, body, *, rooms=False):
    """덱을 정해 퀵 매치를 기다린다. 기다리는 다른 플레이어가 있으면 바로 짝을 짓는다.

    ``rooms``(웹 로비)면 짝이 없을 때 기다리는 공개 방의 빈자리에 들어간다. 이때 돌려주는 방은
    ``kind = "room"``이고, 방장이 준비하면 대전이 시작된다(참가자는 고른 덱으로 이미 준비 상태).
    예전 앱은 이 동작을 모르므로 ``rooms``를 켜지 않는다.

    돌려주는 값: (방, 내 토큰). 짝이 지어졌으면 방은 이미 시작 상태다.
    """
    user = _user_or_none(user)
    deck = _load_deck(user, body.get('deck_id'))
    try:
        # formats: 받아들일 방식 목록(여러 개 가능). 예전 클라이언트는 format 하나, 그것도 없으면 무한.
        match_formats = normalize_match_formats(body.get('formats'), body.get('format'))
    except ValueError as exc:
        raise RoomError(str(exc)) from None
    name = _display_name(user, str(body.get('name') or '플레이어')[:40])
    now = timezone.now()
    with transaction.atomic():
        waiting = _quick_waiting(now).select_for_update().order_by('created_at')
        if user is not None:
            # 같은 계정끼리는 짝을 짓지 않는다(같은 사람이 두 창에서 기다리는 경우).
            waiting = waiting.exclude(host_user=user)
        # 고른 진행 방식(단판·매치·무한)이 하나라도 겹치는, 가장 오래 기다린 사람과 짝을 짓는다.
        partner = next((row for row in waiting if common_format(match_formats, accepted_formats(row.options))), None)
        if partner:
            partner.options = {**(partner.options or {}), 'format': common_format(match_formats, accepted_formats(partner.options))}
            partner.guest_token = _new_token()
            partner.guest_user = user
            partner.guest_name = name
            partner.guest_deck = deck
            partner.guest_ready = True
            partner.guest_seen_at = now
            partner.save()
            _start(partner)
            return partner, partner.guest_token
        if rooms:
            claimed = _claim_public_room(user, deck, name, match_formats, now)
            if claimed:
                return claimed
    for _ in range(8):
        try:
            room = SimulatorRoom.objects.create(
                code=_new_code(), kind=SimulatorRoom.KIND_QUICK,
                options={
                    'mode': LumenSimulatorSession.MODE_AUTOMATIC, **TIMER_DEFAULTS, 'formats': match_formats,
                    # 방식을 하나만 골랐으면 대기 중에도 정해져 있다. 여럿이면 짝이 지어질 때 정한다.
                    **({'format': match_formats[0]} if len(match_formats) == 1 else {}),
                },
                host_token=_new_token(), host_user=user, host_name=name,
                host_deck=deck, host_ready=True,
                expires_at=now + QUICK_LIFETIME,
            )
            return room, room.host_token
        except IntegrityError:
            continue
    raise RoomError('매칭을 시작하지 못했습니다. 다시 시도해 주세요.')
