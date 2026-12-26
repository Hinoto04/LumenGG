"""사람끼리 대전 대기실: 방(코드로 참가)과 퀵 매치.

화면은 대전 클라이언트 로비(play/src/Lobby.tsx)이고, 각 플레이어는 자기 덱만 고른다.
- 방: 방장이 방을 만들고 코드·링크를 보낸다. 참가자가 들어와 각자 덱을 고르고 둘 다 준비하면 대전을 만든다.
- 퀵 매치: 덱과 진행 방식(단판·3판 2선승·무한)을 정하고 줄을 서면, 방식이 겹치는 다른 플레이어와
  오래 기다린 순서로 짝을 지어 바로 대전을 만든다. 줄에 설 때뿐 아니라 대기 화면이 갱신될 때마다 다시 찾는다. 기다리는 퀵 매치 상대가 없으면 공개 방의 빈자리에 들어간다
  (``rooms=True``인 웹 로비 요청만). 그것도 없으면 새 퀵 매치 대기실을 만들어 기다린다.
- 공개 방: 방장이 공개로 만든 방은 로비의 공개 방 목록에 보이고 누구나 들어올 수 있다. 비공개 방(기본)은
  초대 링크·코드로만 들어온다.

자리마다 토큰을 주고 브라우저가 보관한다(로그인하지 않아도 된다). 덱 권한은 그 덱을 고른 플레이어의
계정으로 확인한다. 대전이 만들어지면 요청한 플레이어에게만 자기 좌석 주소를 준다.
"""

import logging
import secrets
from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from deck.models import Deck

from .models import LumenSimulatorSession, SimulatorRoom
from .play_match import MATCH_FORMATS, accepted_formats, common_format, normalize_match_formats
from .preparation_timer import enable_preparation_timer
from .play_start import opens_in_game_client, play_url, start_session
from .simulator_services import can_view_deck_for_simulator

logger = logging.getLogger(__name__)

ROOM_LIFETIME = timedelta(hours=2)
# 대기 화면이 살아 있는 동안은 갱신마다 늘어난다.
QUICK_LIFETIME = timedelta(minutes=15)
# 대기 화면의 소식이 이보다 오래 끊겼으면 그동안은 기다린 시간으로 세지 않는다. 다른 탭에 가려진 화면은 1분에 한 번만 소식을 보낸다.
QUICK_WAIT_GAP = timedelta(minutes=3)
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
        return (user.nickname or fallback)[:40]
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


def _seat_profile(user):
    from common.cosmetics import player_card, player_card_view

    return player_card_view(player_card(user))


def room_view(room, token):
    """요청한 플레이어 시점의 방 상태."""
    seat = _seat(room, token)
    expired = room.status == SimulatorRoom.STATUS_WAITING and room.expires_at <= timezone.now()

    def seat_view(name):
        present = name == 'host' or bool(room.guest_token)
        return {
            'present': present,
            'name': getattr(room, f'{name}_name') if present else '',
            'profile': _seat_profile(getattr(room, f'{name}_user')) if present else None,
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
    changes = {field: now}
    if (
        room.kind == SimulatorRoom.KIND_QUICK and room.status == SimulatorRoom.STATUS_WAITING
        and room.expires_at > now
    ):
        changes['expires_at'] = now + QUICK_LIFETIME  # 화면을 켜고 기다리는 동안은 만료되지 않는다
    gap = now - room.host_seen_at
    if room.kind == SimulatorRoom.KIND_QUICK and seat == 'host' and ('expires_at' not in changes or gap > QUICK_WAIT_GAP):
        # 끊겼던 동안이나 이미 닫힌 줄을 보고 있는 동안은 기다린 시간이 아니다.
        changes['waiting_since'] = (room.waiting_since or room.created_at) + gap
    for name, value in changes.items():
        setattr(room, name, value)
    SimulatorRoom.objects.filter(pk=room.pk).update(**changes)


def longest_quick_wait(user, since):
    """``since`` 뒤에 줄을 선 퀵 매치에서 상대 없이 이어서 기다린 가장 긴 시간."""
    rows = SimulatorRoom.objects.filter(
        kind=SimulatorRoom.KIND_QUICK, host_user=user, created_at__gte=since,
    ).values_list('created_at', 'waiting_since', 'host_seen_at')
    return max((seen - (start or created) for created, start, seen in rows), default=timedelta(0))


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
        SimulatorRoom.objects.select_related(
            'host_deck__character', 'guest_deck__character', 'session',
            'host_user__data__character', 'guest_user__data__character',
        ).filter(code=str(code or '').upper()).first()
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
            # 취소하는 사이 짝이 지어졌으면 그 대전을 돌려준다(화면이 대전으로 옮긴다).
            return _moved_room(room, token)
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


def _claim_public_room(entry, *, ready_only=False):
    """퀵 매치 대기자(``entry``)를 기다리는 공개 방(자동 판정)의 빈 참가자 자리로 옮긴다. 없으면 None.

    대기자의 토큰이 그대로 그 방의 참가자 토큰이 된다(대기 화면은 다음 갱신에서 옮긴 방을 받는다).
    ``ready_only``면 방장이 이미 준비해 바로 시작할 수 있는 방만 본다.

    두 사람이 같은 방을 잡지 않도록 ``guest_token IS NULL`` 조건부 UPDATE로 자리를 채운다. 후보를 훑으며
    잠그면 다른 대기자의 행까지 잠겨 교착될 수 있으므로, 내 행만 잠그고 후보는 잠그지 않고 읽는다.
    """
    with transaction.atomic():
        entry = _quick_waiting().select_for_update().filter(pk=entry.pk).first()
        if entry is None:
            return None
        now = timezone.now()
        # 대기실은 몇 개뿐이라 진행 방식·대전 방식은 옵션을 읽어 직접 거른다(DB마다 JSON 조회가 달라서).
        candidates = _public_waiting(now)
        if ready_only:
            candidates = candidates.filter(host_ready=True, host_deck__isnull=False)
        formats = accepted_formats(entry.options)
        for room in candidates.order_by('created_at', 'pk'):
            if entry.host_user_id and room.host_user_id == entry.host_user_id:
                continue
            options = room.options or {}
            if (options.get('mode') or LumenSimulatorSession.MODE_AUTOMATIC) != LumenSimulatorSession.MODE_AUTOMATIC:
                continue  # 퀵 매치는 자동 판정만
            room_formats = accepted_formats(options)
            chosen = common_format(formats, room_formats) if room_formats else formats[0]
            if not chosen:
                continue
            claimed = SimulatorRoom.objects.filter(
                pk=room.pk, status=SimulatorRoom.STATUS_WAITING, guest_token__isnull=True,
            ).update(
                guest_token=entry.host_token, guest_user=entry.host_user_id, guest_name=entry.host_name,
                guest_deck=entry.host_deck_id, guest_ready=True, guest_seen_at=now, updated_at=now,
                options={**options, 'format': chosen},
            )
            if not claimed:
                continue
            entry.status = SimulatorRoom.STATUS_CLOSED
            entry.save(update_fields=['status', 'updated_at'])
            room.refresh_from_db()
            if room.host_ready and room.host_deck_id:
                _start(room)
            return room
    return None


def _moved_room(room, token):
    """퀵 매치 대기자가 다른 방으로 옮겨졌으면(먼저 기다린 사람의 대기실·공개 방) 그 방을, 아니면 그대로."""
    if room.kind != SimulatorRoom.KIND_QUICK or room.status != SimulatorRoom.STATUS_CLOSED or token != room.host_token:
        return room
    moved = (
        SimulatorRoom.objects.select_related('host_deck__character', 'guest_deck__character', 'session')
        .filter(guest_token=token).first()
    )
    return moved or room


def poll_room(code, token):
    room = get_room(code)
    seat = _seat(room, token)
    if seat:
        _touch(room, seat)
        if room.kind == SimulatorRoom.KIND_QUICK and room.status == SimulatorRoom.STATUS_WAITING:
            # 들어올 때 짝을 못 찾았어도(동시에 들어왔거나 잠깐 소식이 끊겼거나) 기다리는 동안 계속 찾는다.
            _run_matchmaking()
            room = get_room(code)
        room = _moved_room(room, token)
    return room


def mark_away(code, token):
    """대기 화면이 닫히거나 새로고침될 때: 다시 소식이 올 때까지 짝짓기·공개 방 목록에서 뺀다(순서는 그대로)."""
    room = get_room(code)
    seat = _seat_or_error(room, token)
    SimulatorRoom.objects.filter(pk=room.pk, status=SimulatorRoom.STATUS_WAITING).update(
        **{f'{seat}_seen_at': timezone.now() - max(QUICK_STALE, PUBLIC_STALE) * 2},
    )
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
    room.session = enable_preparation_timer(session)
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


def _deck_problem(user, deck):
    """이 덱으로 대전을 만들 수 없는 까닭(없으면 빈 문자열). 한 사람의 덱 때문에 상대까지 막히지 않게 미리 본다."""
    from deck.traits import trait_choices

    if deck is None or deck.deleted:
        return '덱을 찾을 수 없습니다.'
    if not can_view_deck_for_simulator(user or AnonymousUser(), deck):
        return '이 덱을 쓸 권한이 없습니다.'
    if not deck.trait_card_id and trait_choices(deck.character_id).count() > 1:
        return '덱 작성 화면에서 사용할 특성을 선택해주세요.'
    return ''


def _compatible(first, second):
    # 같은 계정끼리는 짝을 짓지 않는다(같은 사람이 두 창에서 기다리는 경우).
    if first.host_user_id and first.host_user_id == second.host_user_id:
        return False
    return bool(common_format(accepted_formats(first.options), accepted_formats(second.options)))


def _next_pair(entries):
    """오래 기다린 순서의 대기자 목록에서, 짝이 있는 가장 오래 기다린 사람과 그다음 오래 기다린 상대."""
    for index, first in enumerate(entries):
        for second in entries[index + 1:]:
            if _compatible(first, second):
                return first, second
    return None


def _close_with_error(room, message):
    room.status = SimulatorRoom.STATUS_CLOSED
    room.error = message[:200]
    room.save(update_fields=['status', 'error', 'updated_at'])


def _pair(first, second):
    """두 대기자를 짝지어 대전을 만든다. 먼저 기다린 사람의 대기실에 다른 쪽이 참가자로 들어간다.

    두 행만 pk 순서로 잠그고 다시 확인하므로, 여러 요청이 같은 짝을 보아도 한 번만 만들어진다.
    """
    with transaction.atomic():
        locked = {
            row.pk: row
            for row in _quick_waiting().select_for_update().filter(pk__in=[first.pk, second.pk]).order_by('pk')
        }
        first, second = locked.get(first.pk), locked.get(second.pk)
        if first is None or second is None or not _compatible(first, second):
            return
        problems = [(row, _deck_problem(row.host_user, row.host_deck)) for row in (first, second)]
        for row, problem in problems:
            if problem:
                _close_with_error(row, problem)
        if any(problem for _, problem in problems):
            return
        first.options = {
            **(first.options or {}),
            'format': common_format(accepted_formats(first.options), accepted_formats(second.options)),
        }
        first.guest_token = second.host_token
        first.guest_user = second.host_user
        first.guest_name = second.host_name
        first.guest_deck = second.host_deck
        first.guest_ready = True
        first.guest_seen_at = second.host_seen_at
        first.save()
        second.status = SimulatorRoom.STATUS_CLOSED
        second.save(update_fields=['status', 'updated_at'])
        _start(first)
        if first.status != SimulatorRoom.STATUS_STARTED:
            # 대전을 만들지 못했다: 둘 다 끝없이 기다리지 않게 닫고 까닭을 알린다.
            _close_with_error(first, first.error or '대전을 만들지 못했습니다. 다시 시도해 주세요.')


def _run_matchmaking():
    """지금 기다리는 사람들을 오래 기다린 순서로 짝짓는다. 들어올 때와 대기 화면이 갱신될 때마다 부른다.

    누가 부르든 줄 전체를 보므로, 먼저 기다린 사람이 먼저 잡힌다. 실패해도 대기는 이어진다(다음 갱신에서 다시).
    """
    try:
        for _ in range(PUBLIC_LIST_LIMIT):
            entries = list(_quick_waiting().order_by('created_at', 'pk'))
            pair = _next_pair(entries)
            if not pair:
                break
            _pair(*pair)
        else:
            return
        # 짝이 없는 사람은, 방장이 이미 준비한 공개 방이 있으면 바로 시작한다(공개 방을 아는 클라이언트만).
        entries = [entry for entry in entries if (entry.options or {}).get('rooms')]
        if entries and _public_waiting().filter(host_ready=True, host_deck__isnull=False).exists():
            for entry in entries:
                _claim_public_room(entry, ready_only=True)
    except Exception:
        logger.exception('Quick match pairing failed')


def quick_match(user, body, *, rooms=False):
    """덱을 정해 퀵 매치 줄에 선다. 기다리는 다른 플레이어가 있으면 바로 짝을 짓는다.

    먼저 내 대기실을 만들어 줄에 선 뒤 짝을 찾는다. 두 사람이 동시에 들어와도 나중에 줄에 선 쪽이 먼저 선
    쪽을 보게 되고, 그래도 놓치면 대기 화면의 갱신(``poll_room``)이 다시 찾는다.

    ``rooms``(웹 로비)면 짝이 없을 때 기다리는 공개 방의 빈자리에 들어간다. 이때 돌려주는 방은
    ``kind = "room"``이고, 방장이 준비하면 대전이 시작된다(참가자는 고른 덱으로 이미 준비 상태).
    예전 앱은 이 동작을 모르므로 ``rooms``를 켜지 않는다.

    돌려주는 값: (방, 내 토큰). 짝이 지어졌으면 방은 이미 시작 상태다.
    """
    user = _user_or_none(user)
    deck = _load_deck(user, body.get('deck_id'))
    problem = _deck_problem(user, deck)
    if problem:
        raise RoomError(problem)
    try:
        # formats: 받아들일 방식 목록(여러 개 가능). 예전 클라이언트는 format 하나, 그것도 없으면 무한.
        match_formats = normalize_match_formats(body.get('formats'), body.get('format'))
    except ValueError as exc:
        raise RoomError(str(exc)) from None
    name = _display_name(user, str(body.get('name') or '플레이어')[:40])
    if user is not None:
        # 한 계정은 한 자리만: 다른 창·기기에서 기다리던 줄은 닫는다(대기 인원에 두 번 세지 않게).
        SimulatorRoom.objects.filter(
            kind=SimulatorRoom.KIND_QUICK, status=SimulatorRoom.STATUS_WAITING,
            guest_token__isnull=True, host_user=user,
        ).update(status=SimulatorRoom.STATUS_CLOSED, updated_at=timezone.now())
    entry = _create_entry(user, name, deck, match_formats, rooms)
    _run_matchmaking()
    if rooms:
        _claim_public_room(entry)
    return _moved_room(get_room(entry.code), entry.host_token), entry.host_token


def _create_entry(user, name, deck, match_formats, rooms):
    for _ in range(8):
        try:
            return SimulatorRoom.objects.create(
                code=_new_code(), kind=SimulatorRoom.KIND_QUICK,
                options={
                    'mode': LumenSimulatorSession.MODE_AUTOMATIC, **TIMER_DEFAULTS, 'formats': match_formats,
                    # 방식을 하나만 골랐으면 대기 중에도 정해져 있다. 여럿이면 짝이 지어질 때 정한다.
                    **({'format': match_formats[0]} if len(match_formats) == 1 else {}),
                    **({'rooms': True} if rooms else {}),
                },
                host_token=_new_token(), host_user=user, host_name=name,
                host_deck=deck, host_ready=True,
                expires_at=timezone.now() + QUICK_LIFETIME,
            )
        except IntegrityError:
            continue
    raise RoomError('매칭을 시작하지 못했습니다. 다시 시도해 주세요.')
