"""자동 판정 대전의 전적과 리플레이(docs/PLAY_PROTOCOL.md "전적과 리플레이").

기록 대상: 덱 준비를 거친 자동 판정 대전(AI·방·퀵 매치)에서 로그인한 계정이 앉은 게임.
튜토리얼·시나리오·수동 대전은 남기지 않는다.

- 장면: 화면에 새 이벤트가 생길 때마다(``broadcast_simulator_session``) 사람 자리마다 그 자리에서 본
  envelope를 한 장씩 남긴다. 상대 손패처럼 그 자리에서 보이지 않던 것은 리플레이에서도 보이지 않는다.
  envelope에는 그 장면까지 새로 생긴 이벤트가 들어 있어, 클라이언트가 실제 대전처럼 연출을 재생한다.
- 끝: 게임이 끝나면 장면을 xz(lzma)로 압축해 기록 한 줄(``replay``)로 합친다. 끝나지 않고 세션이
  사라진 게임은 정리 명령(``cleanup_battle_sessions``)이 "중단"으로 닫는다. 장면마다 캐릭터·카드 정보가
  거의 그대로 되풀이되므로 사전이 큰 xz가 zlib보다 훨씬 작다(4턴 37장면: zlib 520KB, xz 22KB).
- 보관: 리플레이 본문은 ``REPLAY_LIFETIME`` 뒤 지우고, 전적 줄은 남긴다.
- 열람: 리플레이 주소의 토큰을 아는 사람(그 게임의 플레이어가 공유한 사람 포함). 전적 목록은 본인 것만.
"""

import json
import logging
import lzma
import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)

REPLAY_LIFETIME = timedelta(days=30)
# 세션이 사라졌거나 이만큼 움직임이 없는 진행 중 기록은 "중단"으로 닫는다.
ABANDON_AFTER = timedelta(hours=3)
# 한 게임에 남길 장면 수 상한(비정상적으로 긴 게임이 기록을 키우지 않게)
FRAME_LIMIT = 2000
RECORD_LIST_LIMIT = 50

# 다시 볼 때 필요 없거나 그때만 의미 있는 envelope 필드
_DROPPED_FIELDS = (
    'player1_url', 'player2_url', 'view_url', 'presence', 'automation_failure',
    'ai_policy_version', 'timer_settings', 'scenario',
)


def _human_seats(session):
    return [
        side for side, controller in (('p1', session.player1_controller), ('p2', session.player2_controller))
        if controller == 'human'
    ]


def _recordable(session):
    from .models import LumenSimulatorSession

    if session.mode != LumenSimulatorSession.MODE_AUTOMATIC:
        return False
    document = session.document or {}
    if document.get('tutorial') or (document.get('scenario') or {}).get('enabled'):
        return False
    if (document.get('preparation') or {}).get('status') != 'playing':
        return False
    seat_users = document.get('seat_users') or {}
    return any(seat_users.get(side) for side in _human_seats(session))


def _event_count(document):
    from .simulator_services import _archived_event_count

    return _archived_event_count(document) + len(document.get('events') or [])


def _seat_token(session, side):
    return session.player1_token if side == 'p1' else session.player2_token


def _frame_envelope(session, side, new_events):
    from .simulator_services import serialize_simulator_session

    envelope = serialize_simulator_session(
        session, side, _seat_token(session, side), include_events=True, event_limit=max(new_events, 0),
    )
    for key in _DROPPED_FIELDS:
        envelope.pop(key, None)
    envelope['legal_actions'] = []
    envelope['clocks'] = []
    envelope['can_submit_commands'] = False
    envelope['can_control'] = False
    envelope['is_expired'] = False
    envelope.pop('event_limit', None)
    # 덱 준비 화면 정보(카드 목록 등)는 크고 대전 중에는 쓰지 않는다. 단계 구분에 쓰는 값만 남긴다.
    preparation = envelope.get('preparation')
    if isinstance(preparation, dict):
        envelope['preparation'] = {key: preparation.get(key) for key in ('version', 'game_number', 'status')}
    return envelope


def _character(player):
    character = (player or {}).get('character') or {}
    return {key: character.get(key) for key in ('id', 'name', 'icon_img', 'color') if character.get(key) is not None}


def _create_record(session, game_number, document):
    from .models import RulesetRelease, SimulatorGameRecord

    seat_users = document.get('seat_users') or {}
    players = (document.get('state') or {}).get('players') or {}
    return SimulatorGameRecord.objects.create(
        token=secrets.token_urlsafe(24),
        session=session,
        game_number=game_number,
        player1_user_id=seat_users.get('p1') if session.player1_controller == 'human' else None,
        player2_user_id=seat_users.get('p2') if session.player2_controller == 'human' else None,
        player1_name=(players.get('p1') or {}).get('name') or session.player1_name,
        player2_name=(players.get('p2') or {}).get('name') or session.player2_name,
        player1_controller=session.player1_controller,
        player2_controller=session.player2_controller,
        player1_character=_character(players.get('p1')),
        player2_character=_character(players.get('p2')),
        match_format=str((document.get('match') or {}).get('format') or ''),
        # 릴리스 행은 스냅숏이 커서 버전만 읽는다.
        ruleset_version=(
            RulesetRelease.objects.filter(id=session.ruleset_release_id).values_list('version', flat=True).first() or ''
        ) if session.ruleset_release_id else '',
        seats=_human_seats(session),
    )


def capture(session):
    """새 이벤트가 생겼으면 장면을 남긴다. 게임이 끝났으면 기록을 닫는다. 실패해도 대전에는 영향이 없다."""
    try:
        _capture(session)
    except Exception:
        logger.exception('Failed to record replay frame for simulator session %s', getattr(session, 'id', None))


def _capture(session):
    from .models import SimulatorGameRecord, SimulatorReplayFrame
    from .play_match import game_finished

    if not _recordable(session):
        return
    document = session.document or {}
    game_number = int((document.get('preparation') or {}).get('game_number') or 1)
    event_count = _event_count(document)
    with transaction.atomic():
        record = (
            SimulatorGameRecord.objects.select_for_update()
            .filter(session=session, game_number=game_number).first()
        )
        if record is None:
            try:
                with transaction.atomic():
                    record = _create_record(session, game_number, document)
            except IntegrityError:
                record = SimulatorGameRecord.objects.select_for_update().get(session=session, game_number=game_number)
        if record.status != SimulatorGameRecord.STATUS_PLAYING:
            return
        finished = game_finished(document.get('state'))
        fresh = event_count - record.last_event_count
        if (fresh > 0 or record.frame_count == 0) and record.frame_count < FRAME_LIMIT:
            data = {side: _frame_envelope(session, side, fresh if record.frame_count else 0) for side in record.seats}
            SimulatorReplayFrame.objects.create(record=record, index=record.frame_count, data=data)
            record.frame_count += 1
            record.last_event_count = event_count
            record.save(update_fields=['frame_count', 'last_event_count', 'updated_at'])
        if finished:
            _close(record, SimulatorGameRecord.STATUS_FINISHED, document.get('state'))


def _close(record, status, state=None):
    from .play_match import game_winner

    state = state or {}
    engine = state.get('engine') or {}
    frames = list(record.frames.order_by('index').values_list('data', flat=True))
    record.replay = lzma.compress(
        json.dumps({'frames': frames}, ensure_ascii=False, separators=(',', ':')).encode(),
    ) if frames else None
    record.status = status
    if state:
        record.winner = game_winner(state) or ''
        record.reason = str(engine.get('reason') or '')[:60]
        record.turns = int(state.get('turn') or 0)
    elif frames:
        last = next(iter(frames[-1].values()), {}) if frames[-1] else {}
        record.turns = int(((last.get('state') or {}).get('turn')) or 0)
    record.finished_at = timezone.now()
    record.save()
    record.frames.all().delete()


def close_abandoned(now=None):
    """세션이 사라졌거나 오래 멈춘 진행 중 기록을 "중단"으로 닫는다. 닫은 수를 돌려준다."""
    from .models import SimulatorGameRecord

    now = now or timezone.now()
    stale = SimulatorGameRecord.objects.filter(status=SimulatorGameRecord.STATUS_PLAYING).filter(
        Q(session__isnull=True) | Q(updated_at__lte=now - ABANDON_AFTER),
    )
    closed = 0
    for record_id in list(stale.values_list('id', flat=True)):
        with transaction.atomic():
            record = SimulatorGameRecord.objects.select_for_update().filter(
                id=record_id, status=SimulatorGameRecord.STATUS_PLAYING,
            ).first()
            if record is None:
                continue
            _close(record, SimulatorGameRecord.STATUS_ABANDONED)
            closed += 1
    return closed


def expire_replays(now=None):
    """보관 기간이 지난 리플레이 본문을 지운다(전적 줄은 남긴다)."""
    from .models import SimulatorGameRecord

    now = now or timezone.now()
    return SimulatorGameRecord.objects.filter(
        finished_at__lte=now - REPLAY_LIFETIME, replay__isnull=False,
    ).update(replay=None)


def cleanup(now=None):
    return close_abandoned(now) + expire_replays(now)


# ---------------------------------------------------------------------------
# 읽기


def replay_available(record, now=None):
    from .models import SimulatorGameRecord

    if record.status == SimulatorGameRecord.STATUS_PLAYING or not record.replay:
        return False
    now = now or timezone.now()
    return not record.finished_at or record.finished_at > now - REPLAY_LIFETIME


def record_side(record, user):
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    if record.player1_user_id == user.id:
        return 'p1'
    if record.player2_user_id == user.id:
        return 'p2'
    return None


def _result(record, side):
    if record.status == record.STATUS_ABANDONED:
        return 'abandoned'
    if record.status == record.STATUS_PLAYING:
        return 'playing'
    if not record.winner:
        return 'draw'
    return 'win' if record.winner == side else 'loss'


def record_row(record, side, now=None):
    other = 'p2' if side == 'p1' else 'p1'
    names = {'p1': record.player1_name, 'p2': record.player2_name}
    characters = {'p1': record.player1_character or {}, 'p2': record.player2_character or {}}
    controllers = {'p1': record.player1_controller, 'p2': record.player2_controller}
    return {
        'token': record.token,
        'side': side,
        'result': _result(record, side),
        'reason': record.reason,
        'turns': record.turns,
        'game_number': record.game_number,
        'match_format': record.match_format,
        'kind': 'ai' if 'ai' in controllers.values() else 'pvp',
        'me': {'name': names[side], 'character': characters[side]},
        'opponent': {'name': names[other], 'character': characters[other], 'controller': controllers[other]},
        'started_at': record.started_at.isoformat() if record.started_at else None,
        'finished_at': record.finished_at.isoformat() if record.finished_at else None,
        'replay': replay_available(record, now),
        'replay_url': f'/battlelog/play/?replay={record.token}&seat={side}',
    }


def user_records(user, limit=RECORD_LIST_LIMIT):
    """계정의 최근 전적과 합계. 합계는 끝난 게임만 센다."""
    from .models import SimulatorGameRecord

    base = SimulatorGameRecord.objects.filter(Q(player1_user=user) | Q(player2_user=user))
    now = timezone.now()
    rows = [
        record_row(record, record_side(record, user), now)
        for record in base.defer('replay').order_by('-started_at', '-id')[:limit]
    ]
    summary = {'win': 0, 'loss': 0, 'draw': 0}
    for winner, p1_user, p2_user in base.filter(status=SimulatorGameRecord.STATUS_FINISHED).values_list(
        'winner', 'player1_user_id', 'player2_user_id',
    ):
        side = 'p1' if p1_user == user.id else 'p2' if p2_user == user.id else None
        if side is None:
            continue
        summary['draw' if not winner else 'win' if winner == side else 'loss'] += 1
    return {'records': rows, 'summary': summary}


def load_replay(record):
    """압축을 푼 장면 목록. 없으면 빈 목록."""
    if not record.replay:
        return []
    try:
        return json.loads(lzma.decompress(bytes(record.replay)).decode()).get('frames') or []
    except (lzma.LZMAError, ValueError):
        logger.exception('Broken replay data for record %s', record.id)
        return []


def replay_payload(record, seat, user=None):
    """리플레이 화면 응답: 기록 요약과 고른 자리의 장면 envelope 목록."""
    seats = [side for side in (record.seats or []) if side in ('p1', 'p2')]
    mine = record_side(record, user)
    if seat not in seats:
        seat = mine if mine in seats else (seats[0] if seats else 'p1')
    frames = [frame.get(seat) for frame in load_replay(record) if isinstance(frame, dict) and frame.get(seat)]
    return {
        'ok': True,
        'record': record_row(record, seat),
        'seat': seat,
        'seats': seats,
        'frames': frames,
    }


def replay_card_ids(frames):
    ids = set()
    for envelope in frames:
        for player in ((envelope.get('state') or {}).get('players') or {}).values():
            for cards in (player.get('zones') or {}).values():
                for card in cards or []:
                    if not card.get('hidden') and card.get('card_id') is not None:
                        ids.add(str(card['card_id']))
    return sorted(ids)
