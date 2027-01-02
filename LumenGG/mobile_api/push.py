"""대회 진행 상황을 앱 알림으로 보낸다(docs/TOURNAMENT_ALERTS.md).

대회·라운드·매치가 저장되면(mobile_api/signals.py) 커밋 뒤에 대회 번호만 줄에 넣고, 스레드 하나가 잠깐 모았다가
참가자와 주최자의 기기로 보낸다. 요청은 전송을 기다리지 않고, 전송 실패는 대회 진행에 영향을 주지 않는다.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections, transaction

from . import fcm
from .models import PushDevice

logger = logging.getLogger(__name__)

# 한 조작으로 매치·라운드·대회가 잇달아 저장되므로 모아서 한 번만 보낸다.
COALESCE_SECONDS = 1
SENDERS = 8

_guard = threading.Lock()
_pending = {}
_running = False


def schedule(tournament_id, *, urgent=False, user_ids=None):
    """커밋 뒤에 알림을 보낸다. ``user_ids``를 주면 그 사람들에게만. urgent면 잠든 휴대폰도 깨운다."""
    if fcm.configured():
        transaction.on_commit(lambda: _enqueue(tournament_id, urgent, user_ids))


def _enqueue(tournament_id, urgent, user_ids):
    global _running
    if not getattr(settings, 'PUSH_BACKGROUND', True):
        push_tournament(tournament_id, urgent=urgent, user_ids=user_ids)
        return
    with _guard:
        before = _pending.get(tournament_id)
        if before:
            urgent = urgent or before[0]
            user_ids = None if user_ids is None or before[1] is None else set(before[1]) | set(user_ids)
        _pending[tournament_id] = (urgent, user_ids)
        if _running:
            return
        _running = True
    threading.Thread(target=_worker, daemon=True, name='tournament-push').start()


def _worker():
    global _running
    while True:
        time.sleep(COALESCE_SECONDS)
        with _guard:
            batch = dict(_pending)
            _pending.clear()
            if not batch:
                _running = False
                return
        for tournament_id, (urgent, user_ids) in batch.items():
            try:
                close_old_connections()
                push_tournament(tournament_id, urgent=urgent, user_ids=user_ids)
            except Exception:  # noqa: BLE001 - 알림 고장이 다른 대회의 알림을 막지 않게 한다
                logger.exception('Failed to push tournament %s', tournament_id)
            finally:
                close_old_connections()


def push_tournament(tournament_id, *, urgent=False, user_ids=None):
    """참가자·주최자의 기기로 지금 상황을 보낸다. 보낸 기기 수를 돌려준다."""
    from tournament.live_status import LiveStatus
    from tournament.models import Tournament

    tournament = Tournament.objects.filter(pk=tournament_id).first()
    if tournament is None or tournament.status == Tournament.STATUS_REGISTRATION:
        return 0
    people = set(tournament.participants.filter(dropped=False, ai_deck__isnull=True).values_list('user_id', flat=True))
    people.add(tournament.organizer_id)
    if user_ids is not None:
        people &= set(user_ids)
    devices = list(PushDevice.objects.filter(user_id__in=people, user__is_active=True))
    if not devices:
        return 0
    status = LiveStatus(tournament)
    payloads = {}
    for device in devices:
        key = (device.user_id, device.language)
        if key not in payloads:
            payloads[key] = status.payload(*key)
    jobs = [(device, payloads[device.user_id, device.language]) for device in devices]
    jobs = [job for job in jobs if job[1]]
    if not jobs:
        return 0

    def deliver(job):
        device, payload = job
        try:
            return fcm.send(device.token, payload, urgent=urgent, collapse_key=f'tournament-{tournament_id}')
        except Exception:  # noqa: BLE001 - 한 기기의 실패가 나머지를 막지 않게 한다
            logger.exception('FCM request failed')
            return True

    with ThreadPoolExecutor(min(SENDERS, len(jobs))) as pool:
        results = list(pool.map(deliver, jobs))
    gone = [device.pk for (device, _payload), alive in zip(jobs, results) if not alive]
    if gone:
        PushDevice.objects.filter(pk__in=gone).delete()
    return len(jobs) - len(gone)


def notify_game_change(session):
    """온라인 대회 대전에서 게임이 시작되거나 다음 게임 준비로 넘어가면 두 플레이어의 알림을 고친다."""
    if not fcm.configured():
        return
    from django.core.cache import cache

    from battlelog.play_match import match_view

    document = session.document or {}
    info = document.get('tournament') or {}
    if not info.get('id'):
        return
    view = match_view(document) or {}
    preparation = document.get('preparation') or {}
    number = view.get('game_number') or preparation.get('game_number') or 1
    preparing = preparation.get('status') != 'playing'
    state = f"{number}:{int(preparing)}:{int(bool(view.get('over')))}"
    key = f'tournament-push-game:{session.pk}'
    if cache.get(key) == state:
        return
    cache.set(key, state, timeout=6 * 3600)
    users = {value for value in (document.get('seat_users') or {}).values() if value}
    if users:
        schedule(info['id'], urgent=preparing and number > 1, user_ids=users)
