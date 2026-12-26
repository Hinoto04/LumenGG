"""자동 판정 대전의 전적과 리플레이(docs/PLAY_PROTOCOL.md "전적과 리플레이").

기록 대상: 덱 준비를 거친 자동 판정 대전(AI·방·퀵 매치)에서 로그인한 계정이 앉은 게임.
튜토리얼·시나리오·수동 대전은 남기지 않는다.

- 장면: 화면에 새 이벤트가 생길 때마다(``broadcast_simulator_session``) 사람 자리마다 그 자리에서 본
  envelope를 한 장씩 남긴다. 상대 손패처럼 그 자리에서 보이지 않던 것은 리플레이에서도 보이지 않는다.
  envelope에는 그 장면까지 새로 생긴 이벤트가 들어 있어, 클라이언트가 실제 대전처럼 연출을 재생한다.
- AI 판단: AI가 둔 장면에는 그 수를 고를 때의 선택지와 확률을 함께 남긴다(``play_thoughts``).
- 끝: 게임이 끝나면 장면을 xz(lzma)로 압축해 기록 한 줄(``replay``)로 합친다. 끝나지 않고 세션이
  사라진 게임은 정리 명령(``cleanup_battle_sessions``)이 "중단"으로 닫는다. 장면마다 캐릭터·카드 정보가
  거의 그대로 되풀이되므로 사전이 큰 xz가 zlib보다 훨씬 작다(4턴 37장면: zlib 520KB, xz 22KB).
- 보관: 리플레이 본문은 ``REPLAY_LIFETIME`` 뒤 지우고, 전적 줄은 남긴다. 누군가 저장한(``SavedReplay``)
  리플레이는 지우지 않는다.
- 열람: 리플레이 주소의 토큰을 아는 사람(그 게임의 플레이어가 공유한 사람 포함). 전적 목록은 본인 것만.
  그 게임의 플레이어가 저장하며 공개한 리플레이는 "공개 리플레이" 목록에서 누구나 찾아 볼 수 있다.
"""

import json
import logging
import lzma
import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import ai_habits, play_thoughts, sudden_death
from .game.ai_difficulty import FITTED

logger = logging.getLogger(__name__)

REPLAY_LIFETIME = timedelta(days=30)
# 세션이 사라졌거나 이만큼 움직임이 없는 진행 중 기록은 "중단"으로 닫는다.
ABANDON_AFTER = timedelta(hours=3)
# 한 게임에 남길 장면 수 상한(비정상적으로 긴 게임이 기록을 키우지 않게)
FRAME_LIMIT = 2000
RECORD_LIST_LIMIT = 50
# 계정 하나가 저장해 둘 수 있는 리플레이 수
SAVED_LIMIT = 100
SAVED_TITLE_MAX = 80
PUBLIC_LIST_LIMIT = 30


class ReplayError(ValueError):
    """저장·공개 요청을 받아들일 수 없을 때. 메시지는 화면에 그대로 보인다."""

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
    if (document.get('practice') or {}).get('enabled'):
        return False
    if (document.get('preparation') or {}).get('status') != 'playing' and not sudden_death.is_setup(document):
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
        # 서든 데스 준비로 넘어간 장면도 하던 게임의 판을 보여 준다(준비 화면은 재생하지 않는다).
        envelope['preparation']['status'] = 'playing'
    return envelope


def _character(player):
    character = (player or {}).get('character') or {}
    return {key: character.get(key) for key in ('id', 'name', 'icon_img', 'color') if character.get(key) is not None}


def used_decks(document):
    """덱 준비를 마치고 실제로 쓴 자리별 덱. 준비 정보가 없으면 ``None``."""
    players = (document.get('preparation') or {}).get('players') or {}
    decks = {}
    for side in ('p1', 'p2'):
        registered = (players.get(side) or {}).get('registered') or {}
        active = (players.get(side) or {}).get('active') or {}
        cards = {}
        for row in active.get('cards') or []:
            key = str(row.get('card_id'))
            cards[key] = cards.get(key, 0) + int(row.get('count') or 0)
        if cards:
            decks[side] = {
                'id': registered.get('deck_id'), 'name': str(registered.get('name') or '')[:255],
                'trait': active.get('trait_card_id'), 'cards': cards,
            }
    return decks or None


def ai_difficulty_fields(document):
    """이 게임의 AI 난이도를 기록의 칸으로."""
    difficulty = document.get('ai_difficulty')
    difficulty = difficulty if isinstance(difficulty, dict) else {}
    level = str(difficulty.get('level') or '')[:8]
    rating = difficulty.get('rating')
    return {
        'ai_level': FITTED if difficulty.get('fitted') else level, 'ai_requested': str(difficulty.get('requested') or level)[:8],
        'ai_rating': float(rating) if isinstance(rating, (int, float)) else None,
    }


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
        decks=used_decks(document),
        **ai_difficulty_fields(document),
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
        thoughts = _taken_thoughts(session)
        fresh = event_count - record.last_event_count
        if (fresh > 0 or record.frame_count == 0) and record.frame_count < FRAME_LIMIT:
            data = {side: _frame_envelope(session, side, fresh if record.frame_count else 0) for side in record.seats}
            if thoughts:
                data[play_thoughts.FRAME_KEY] = play_thoughts.frame_data(session, thoughts)
            SimulatorReplayFrame.objects.create(record=record, index=record.frame_count, data=data)
            record.frame_count += 1
            record.last_event_count = event_count
            record.save(update_fields=['frame_count', 'last_event_count', 'updated_at'])
        elif thoughts and record.frame_count:
            # 사람의 명령이 겹쳐 AI가 둔 장면이 이미 남았다. 그 장면에 붙인다.
            last = SimulatorReplayFrame.objects.filter(record=record).order_by('-index').first()
            if last is not None:
                earlier = (last.data.get(play_thoughts.FRAME_KEY) or {}).get('thoughts') or []
                last.data[play_thoughts.FRAME_KEY] = play_thoughts.frame_data(session, [*earlier, *thoughts])
                last.save(update_fields=['data'])
        if finished:
            _close(record, SimulatorGameRecord.STATUS_FINISHED, document.get('state'))
    if finished:
        ai_habits.learn(session, document.get('state') or {})


def _taken_thoughts(session):
    """방금 둔 AI 판단(``advance_ai_session``이 세션 객체에 붙여 둔 것). 한 번만 쓴다. 대회 매치는 덱을 감추려고 남기지 않는다."""
    thoughts = getattr(session, 'ai_thoughts', None) or []
    session.ai_thoughts = []
    return [] if (session.document or {}).get('tournament') else thoughts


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
        if frames:
            from .play_highlights import game_highlights

            record.highlights = game_highlights(frames, record.winner)
    elif frames:
        last = next((frames[-1][side] for side in ('p1', 'p2') if frames[-1].get(side)), {})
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
    expired = SimulatorGameRecord.objects.filter(
        finished_at__lte=now - REPLAY_LIFETIME, replay__isnull=False,
    ).exclude(saves__isnull=False)
    # 저장한 리플레이는 남긴다. 저장 해제한 뒤 다음 정리 때 지운다.
    return SimulatorGameRecord.objects.filter(id__in=list(expired.values_list('id', flat=True))).update(replay=None)


def cleanup(now=None):
    return close_abandoned(now) + expire_replays(now)


# ---------------------------------------------------------------------------
# 읽기


def replay_available(record, now=None):
    from .models import SimulatorGameRecord

    if record.status == SimulatorGameRecord.STATUS_PLAYING or not record.replay:
        return False
    now = now or timezone.now()
    if not record.finished_at or record.finished_at > now - REPLAY_LIFETIME:
        return True
    return _is_kept(record)


def _is_kept(record):
    """누군가 저장해 둔 리플레이인가. 목록은 ``save_count``를 미리 붙여 쿼리를 줄인다."""
    count = getattr(record, 'save_count', None)
    if count is not None:
        return count > 0
    return record.saves.exists()


def record_side(record, user):
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    if record.player1_user_id == user.id:
        return 'p1'
    if record.player2_user_id == user.id:
        return 'p2'
    return None


def opponent_profile_url(record, user):
    """그 게임에서 ``user``가 상대한 플레이어의 프로필 주소.

    ``user``가 플레이하지 않은 게임이거나 상대가 AI·비로그인·탈퇴한 계정이면 빈 문자열이다.
    """
    from django.urls import reverse

    side = record_side(record, user)
    opponent_id = {'p1': record.player2_user_id, 'p2': record.player1_user_id}.get(side)
    if not opponent_id or opponent_id == user.id:
        return ''
    return reverse('common:userpage', args=[opponent_id])


def _result(record, side):
    if record.status == record.STATUS_ABANDONED:
        return 'abandoned'
    if record.status == record.STATUS_PLAYING:
        return 'playing'
    if not record.winner:
        return 'draw'
    return 'win' if record.winner == side else 'loss'


def _plain_name(name, character):
    """대전에서 붙인 이름 끝의 캐릭터(「닉네임(이제벨)」)를 뗀다. 목록은 캐릭터 얼굴을 함께 보여 준다."""
    suffix = f"({character.get('name')})"
    plain = name[:-len(suffix)].rstrip() if character.get('name') and name.endswith(suffix) else name
    return plain or name


def record_row(record, side, now=None, *, has_replay=None):
    other = 'p2' if side == 'p1' else 'p1'
    names = {'p1': record.player1_name, 'p2': record.player2_name}
    characters = {'p1': record.player1_character or {}, 'p2': record.player2_character or {}}
    names = {key: _plain_name(name or '', characters[key]) for key, name in names.items()}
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
        'replay': _row_replay(record, now, has_replay),
        'replay_url': f'/battlelog/play/?replay={record.token}&seat={side}',
    }


def _row_replay(record, now, has_replay):
    if has_replay is None:
        return replay_available(record, now)
    if not has_replay or record.status == record.STATUS_PLAYING:
        return False
    now = now or timezone.now()
    return not record.finished_at or record.finished_at > now - REPLAY_LIFETIME or _is_kept(record)


def _saved_model():
    from .models import SavedReplay

    return SavedReplay


def user_records(user, limit=RECORD_LIST_LIMIT):
    """계정의 최근 전적과 합계. 합계는 끝난 게임만 세고, 상대 종류(pvp·ai)별 합계는 ``summary_by_kind``."""
    from .models import SimulatorGameRecord

    from django.db.models import Count

    base = SimulatorGameRecord.objects.filter(Q(player1_user=user) | Q(player2_user=user))
    now = timezone.now()
    saved = dict(
        _saved_model().objects.filter(user=user, record__in=base).values_list('record_id', 'is_public'),
    )
    rows = []
    # replay 본문은 크므로 있는지만 본다.
    records = list(
        base.annotate(save_count=Count('saves'))
        .defer('replay').order_by('-started_at', '-id')[:limit],
    )
    has_replay = set(
        SimulatorGameRecord.objects.filter(id__in=[record.id for record in records], replay__isnull=False)
        .values_list('id', flat=True),
    )
    for record in records:
        row = record_row(record, record_side(record, user), now, has_replay=record.id in has_replay)
        row['saved'] = record.id in saved
        row['public'] = bool(saved.get(record.id))
        row['opponent_profile_url'] = opponent_profile_url(record, user)
        rows.append(row)
    summary = {'win': 0, 'loss': 0, 'draw': 0}
    by_kind = {'pvp': dict(summary), 'ai': dict(summary)}
    for winner, p1_user, p2_user, *controllers in base.filter(status=SimulatorGameRecord.STATUS_FINISHED).values_list(
        'winner', 'player1_user_id', 'player2_user_id', 'player1_controller', 'player2_controller',
    ):
        side = 'p1' if p1_user == user.id else 'p2' if p2_user == user.id else None
        if side is None:
            continue
        result = 'draw' if not winner else 'win' if winner == side else 'loss'
        summary[result] += 1
        by_kind['ai' if 'ai' in controllers else 'pvp'][result] += 1
    return {'records': rows, 'summary': summary, 'summary_by_kind': by_kind}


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
    kept = [frame for frame in load_replay(record) if isinstance(frame, dict) and frame.get(seat)]
    saved = None
    if user is not None and getattr(user, 'is_authenticated', False):
        saved = _saved_model().objects.filter(user=user, record=record).first()
    return {
        'ok': True,
        'record': record_row(record, seat),
        'seat': seat,
        'seats': seats,
        'frames': [frame[seat] for frame in kept],
        # AI가 고를 때의 선택지와 확률(장면 번호마다). AI가 없거나 예전 리플레이면 null
        'ai': play_thoughts.payload(kept),
        # 로그인했으면 저장할 수 있고, 그 게임의 플레이어면 공개할 수 있다.
        'can_save': user is not None and getattr(user, 'is_authenticated', False),
        'can_publish': mine is not None,
        'saved': _saved_info(saved) if saved else None,
    }


# ---------------------------------------------------------------------------
# 저장한 리플레이 · 공개 리플레이


def _saved_info(saved):
    return {
        'title': saved.title,
        'public': saved.is_public,
        'seat': saved.seat,
        'saved_at': saved.created_at.isoformat() if saved.created_at else None,
    }


def saved_row(saved, now=None):
    record = saved.record
    seat = saved.seat if saved.seat in (record.seats or []) else ((record.seats or ['p1'])[0])
    row = record_row(record, seat, now)
    row['title'] = saved.title
    row['public'] = saved.is_public
    row['saved_at'] = saved.created_at.isoformat() if saved.created_at else None
    row['mine'] = record_side(record, saved.user) is not None
    row['opponent_profile_url'] = opponent_profile_url(record, saved.user)
    return row


def save_replay(user, record, *, seat='', title='', public=False):
    """리플레이를 계정에 저장한다(이미 저장했으면 제목·공개 여부만 바꾼다)."""
    SavedReplay = _saved_model()
    if not replay_available(record):
        raise ReplayError('리플레이를 볼 수 없어 저장할 수 없습니다.')
    side = record_side(record, user)
    if public and side is None:
        raise ReplayError('리플레이 공개는 그 게임의 플레이어만 할 수 있습니다.')
    seats = [item for item in (record.seats or []) if item in ('p1', 'p2')]
    if seat not in seats:
        seat = side if side in seats else (seats[0] if seats else 'p1')
    title = ' '.join(str(title or '').split())[:SAVED_TITLE_MAX]
    with transaction.atomic():
        saved = SavedReplay.objects.select_for_update().filter(user=user, record=record).first()
        if saved is None:
            if SavedReplay.objects.filter(user=user).count() >= SAVED_LIMIT:
                raise ReplayError(f'리플레이는 {SAVED_LIMIT}개까지 저장할 수 있습니다. 필요 없는 리플레이를 지워 주세요.')
            try:
                with transaction.atomic():
                    saved = SavedReplay.objects.create(
                        user=user, record=record, seat=seat, title=title, is_public=bool(public),
                    )
            except IntegrityError:
                saved = SavedReplay.objects.select_for_update().get(user=user, record=record)
        saved.seat = seat
        saved.title = title
        saved.is_public = bool(public)
        saved.save(update_fields=['seat', 'title', 'is_public', 'updated_at'])
    return saved


def unsave_replay(user, record):
    return _saved_model().objects.filter(user=user, record=record).delete()[0] > 0


def user_saved(user):
    now = timezone.now()
    saves = _saved_model().objects.filter(user=user).select_related('record', 'user').defer('record__replay')
    return {'saved': [saved_row(saved, now) for saved in saves.order_by('-created_at', '-id')[:SAVED_LIMIT]], 'limit': SAVED_LIMIT}


def public_replays(query='', offset=0, limit=PUBLIC_LIST_LIMIT, kind=''):
    """공개 리플레이 목록. 제목·플레이어 이름·캐릭터 이름으로 찾는다. 같은 게임은 한 번만 보인다."""
    saves = (
        _saved_model().objects.filter(is_public=True, record__replay__isnull=False)
        .select_related('record', 'user').defer('record__replay')
    )
    query = ' '.join(str(query or '').split())[:60]
    if query:
        saves = saves.filter(
            Q(title__icontains=query) | Q(record__player1_name__icontains=query)
            | Q(record__player2_name__icontains=query)
            | Q(record__player1_character__name__icontains=query)
            | Q(record__player2_character__name__icontains=query)
        )
    # kind: ai(AI와 대전) · pvp(사람끼리). 그 밖의 값은 거르지 않는다.
    ai_game = Q(record__player1_controller='ai') | Q(record__player2_controller='ai')
    if kind == 'ai':
        saves = saves.filter(ai_game)
    elif kind == 'pvp':
        saves = saves.exclude(ai_game)
    offset = max(int(offset or 0), 0)
    rows, seen = [], set()
    now = timezone.now()
    page = list(saves.order_by('-created_at', '-id')[offset:offset + limit + 1])
    for saved in page[:limit]:
        if saved.record_id in seen:
            continue
        seen.add(saved.record_id)
        row = saved_row(saved, now)
        # 저장한 사람을 기준으로 한 값은 공개 목록에 싣지 않는다.
        row.pop('mine', None)
        row.pop('opponent_profile_url', None)
        rows.append(row)
    return {'replays': rows, 'next_offset': offset + limit if len(page) > limit else None}


def replay_card_ids(frames):
    ids = set()
    for envelope in frames:
        for player in ((envelope.get('state') or {}).get('players') or {}).values():
            for cards in (player.get('zones') or {}).values():
                for card in cards or []:
                    if not card.get('hidden') and card.get('card_id') is not None:
                        ids.add(str(card['card_id']))
    return sorted(ids)
