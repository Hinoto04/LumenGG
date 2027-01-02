"""온라인 대회: 대회 매치를 자동 판정 시뮬레이터(play/)로 진행하고 결과를 대회에 반영한다.

- 라운드가 시작되면 BYE가 아닌 매치마다 자동 모드 세션을 하나 만든다(``ensure_online_sessions_for_round``).
  만들지 못한 매치는 플레이어가 입장할 때 다시 만든다(``ensure_online_session``).
- 덱은 참가 신청 때 제출한 덱(첫 번째 슬롯)을 쓴다. 제출 덱은 라운드 시작 때 잠기므로 바뀌지 않는다.
  대회 대전에서는 다음 게임에서 덱을 바꿀 수 없다.
- 라운드 세트 수가 매치 방식이 된다(1세트 단판, N세트 N판 과반 선승. ``play_match.tournament_match_settings``).
- 매치가 끝나면 승자·세트 점수를 대회 매치 결과로 저장한다(``sync_tournament_result``).
  승수가 같으면 스위스는 무승부, 토너먼트는 운영자가 결과를 입력할 때까지 기다린다.
- 좌석 링크는 그 자리 플레이어 본인에게만 준다. 다른 사람은 관전 링크로 들어간다.
- 운영자는 운영자 관전 링크(``judge_watch_url``)로 들어간다. 카드 공개를 켜면 양쪽 플레이어가 보는 카드를
  모두 보고, 끄면 일반 관전 화면과 같다. 화면에서 같은 라운드의 이전·다음 테이블로 바로 옮겨 간다.
- 카드 공개 관전과 저지 화면(양쪽 카드가 보인다)은 대회 생성자만 쓴다(``can_reveal_cards``). 스태프 운영자도
  카드 비공개로만 관전한다. 공개·비공개 링크는 토큰이 달라 주소의 자리만 바꿔서는 카드를 볼 수 없다.
"""

import copy
import logging
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)

# 라운드 시간이 끝난 뒤에도 마무리할 수 있게 세션을 이만큼 더 살려 둔다.
SESSION_GRACE = timedelta(minutes=60)

# 운영자 관전 좌석. 'judge'는 양쪽 카드를 모두 보고, 'judge-hidden'은 일반 관전과 같은 화면을 본다.
JUDGE_SEAT = 'judge'
JUDGE_HIDDEN_SEAT = 'judge-hidden'
JUDGE_SEATS = (JUDGE_SEAT, JUDGE_HIDDEN_SEAT)


class OnlineMatchError(ValueError):
    """온라인 매치를 시작할 수 없을 때. 메시지는 화면에 그대로 보인다."""


def participant_deck(participant):
    """온라인 대전에 쓸 참가자의 덱: 첫 번째 제출 덱, 없으면 참가 덱."""
    submission = participant.deck_submissions.select_related('deck', 'deck__character').order_by('slot').first()
    deck = submission.deck if submission else participant.deck
    if deck is None or deck.deleted:
        raise OnlineMatchError(f'{participant.name}: 온라인 대전에 쓸 제출 덱이 없습니다.')
    return deck


def online_deck_issues(tournament):
    """라운드를 시작하기 전에 확인할 문제 목록(제출 덱 없음, 자동 모드 미지원 카드)."""
    from deck.game_validation import unreleased_card_message, unreleased_cards

    from .automatic_services import automatic_mode_release

    release = automatic_mode_release()
    if not release:
        return ['검증된 카드 규칙 릴리스가 없어 온라인 대전을 시작할 수 없습니다.']
    issues = []
    for participant in tournament.participants.filter(dropped=False).select_related('user__data', 'deck'):
        try:
            deck = participant_deck(participant)
        except OnlineMatchError as exc:
            issues.append(str(exc))
            continue
        missing = unreleased_cards(deck, release.snapshot)
        if missing:
            issues.append(f'{participant.name}: {unreleased_card_message(missing)}')
    return issues


def _session_alive(session):
    from .simulator_services import simulator_session_is_expired

    return session is not None and not simulator_session_is_expired(session)


def _create_session(match):
    from .models import LumenSimulatorSession
    from .play_match import tournament_match_settings
    from .simulator_services import create_simulator_session

    round_obj = match.round
    tournament = round_obj.tournament
    seats = {'p1': match.player1, 'p2': match.player2}
    # AI 참가자(tournament/ai_entries.py)의 좌석은 그 AI 덱의 설정으로 AI가 둔다.
    controllers = {
        side: LumenSimulatorSession.CONTROLLER_AI if participant.ai_deck_id else LumenSimulatorSession.CONTROLLER_HUMAN
        for side, participant in seats.items()
    }
    session = create_simulator_session(
        match.player1.name,
        match.player2.name,
        participant_deck(match.player1),
        participant_deck(match.player2),
        mode=LumenSimulatorSession.MODE_AUTOMATIC,
        player1_controller=controllers['p1'],
        player2_controller=controllers['p2'],
        regulation_version=tournament.regulation_version,
        # 대회 설정의 제한 시간(기본: 레디 10초 - 플로어룰 5.1, 효과 발동 60초). 0은 제한 없음.
        ready_timeout_seconds=tournament.online_ready_timeout_seconds,
        effect_timeout_seconds=tournament.online_effect_timeout_seconds,
        seat_users={side: None if participant.ai_deck_id else participant.user_id for side, participant in seats.items()},
    )
    document = copy.deepcopy(session.document)
    ai_decks = {side: participant.ai_deck.payload() for side, participant in seats.items() if participant.ai_deck_id}
    if ai_decks:
        document['ai_decks'] = ai_decks
    document['match'] = tournament_match_settings(round_obj.set_count)
    document['tournament'] = {
        'id': tournament.id,
        'name': tournament.name,
        'match_id': match.id,
        'round': round_obj.number,
        'table': match.table_label,
    }
    session.document = document
    session.expires_at = max(session.expires_at, round_obj.ends_at + SESSION_GRACE)
    session.save(update_fields=['document', 'expires_at', 'updated_at'])
    return session


def ensure_online_session(match):
    """매치의 살아 있는 세션. 없거나 만료됐으면 새로 만든다. 결과가 나온 매치는 있는 세션만 돌려준다."""
    from tournament.models import Tournament, TournamentMatch, TournamentRound

    if match.is_bye:
        raise OnlineMatchError('BYE 매치는 대전이 없습니다.')
    with transaction.atomic():
        locked = (
            TournamentMatch.objects.select_for_update()
            .select_related('round', 'round__tournament', 'round__tournament__regulation_version',
                            'player1', 'player1__user', 'player1__ai_deck', 'player2', 'player2__user', 'player2__ai_deck',
                            'simulator_session')
            .get(pk=match.pk)
        )
        session = locked.simulator_session
        if _session_alive(session) or locked.status != TournamentMatch.STATUS_PENDING:
            if session is not None and locked.status == TournamentMatch.STATUS_PENDING:
                _kick_ai_after_commit(session)
            return session
        if locked.round.status != TournamentRound.STATUS_RUNNING or locked.round.tournament.status != Tournament.STATUS_RUNNING:
            return session
        locked.simulator_session = _create_session(locked)
        locked.save(update_fields=['simulator_session'])
        _kick_ai_after_commit(locked.simulator_session)
        return locked.simulator_session


def _kick_ai_after_commit(session):
    """AI끼리의 매치는 사람이 들어오지 않아도 서버가 진행한다(`tournament_ai`). 이미 돌고 있으면 아무것도 하지 않는다."""
    from .tournament_ai import kick_ai_only_match

    if session.player1_controller == session.player2_controller == 'ai':
        session_id = session.pk
        transaction.on_commit(lambda: kick_ai_only_match(session_id))


def ensure_online_sessions_for_round(round_obj):
    """라운드의 매치마다 세션을 만든다. 만들지 못한 매치의 사유 목록을 돌려준다."""
    errors = []
    for match in round_obj.matches.filter(player2__isnull=False).select_related('player1', 'player2'):
        try:
            ensure_online_session(match)
        except ValueError as exc:
            errors.append(f'{match.table_label}: {exc}')
    return errors


def seat_for_user(match, user):
    if not user or not user.is_authenticated or match.is_bye:
        return None
    if match.player1.user_id == user.id:
        return 'p1'
    if match.player2.user_id == user.id:
        return 'p2'
    return None


def is_operator(user, tournament):
    return bool(user and user.is_authenticated and (user.id == tournament.organizer_id or user.is_staff))


def can_reveal_cards(user, tournament):
    """관전 중 비공개 카드(손패·덱 등)를 볼 수 있는 사람: 대회 생성자뿐이다."""
    return bool(user and user.is_authenticated and user.id == tournament.organizer_id)


def entry_url(match, user):
    """플레이어는 자기 좌석, 운영자는 운영자 관전, 그 밖의 사람은 관전 화면 주소. 세션이 없으면 None."""
    from .play_start import play_url

    seat = seat_for_user(match, user)
    session = ensure_online_session(match) if seat else match.simulator_session
    if session is None:
        return None
    if seat == 'p1':
        return play_url(session.view_token, 'p1', session.player1_token)
    if seat == 'p2':
        return play_url(session.view_token, 'p2', session.player2_token)
    tournament = match.round.tournament
    if is_operator(user, tournament):
        return judge_watch_url(session, reveal=can_reveal_cards(user, tournament))
    return play_url(session.view_token)


def judge_token(session, reveal=True):
    """운영자 관전 토큰. 세션마다 다르고 서버 비밀키 없이는 만들 수 없다(관전 토큰으로 추측할 수 없다).

    카드 공개 토큰과 비공개 토큰은 서로 다르다. 비공개 링크의 자리만 'judge'로 바꿔서는 카드를 볼 수 없다.
    """
    salt = 'battlelog.tournament_online.judge.reveal' if reveal else 'battlelog.tournament_online.judge.hidden'
    return salted_hmac(salt, session.view_token).hexdigest()


def judge_watch_mode(session, seat='', token=''):
    """운영자 관전 접속이면 'reveal'(카드 공개) 또는 'hidden', 아니면 None."""
    if seat not in JUDGE_SEATS or not token or not (session.document or {}).get('tournament'):
        return None
    reveal = seat == JUDGE_SEAT
    if not secrets.compare_digest(str(token), judge_token(session, reveal)):
        return None
    return 'reveal' if reveal else 'hidden'


def judge_watch_url(session, reveal=True):
    from .play_start import play_url

    return play_url(session.view_token, JUDGE_SEAT if reveal else JUDGE_HIDDEN_SEAT, judge_token(session, reveal))


def neighbour_matches(match):
    """같은 라운드의 바로 앞·뒤 테이블 매치(BYE 제외). 없으면 None."""
    from tournament.models import TournamentMatch

    matches = list(
        TournamentMatch.objects.filter(round_id=match.round_id, player2__isnull=False).order_by('table_no', 'id')
    )
    ids = [item.id for item in matches]
    if match.id not in ids:
        return None, None
    index = ids.index(match.id)
    previous = matches[index - 1] if index > 0 else None
    following = matches[index + 1] if index + 1 < len(matches) else None
    return previous, following


def judge_navigation(session, mode):
    """운영자 관전 화면에 붙이는 도구: 카드 공개 전환, 저지 화면, 이전·다음 테이블."""
    from django.urls import reverse
    from tournament.models import TournamentMatch

    match = TournamentMatch.objects.select_related('round').filter(simulator_session_id=session.pk).first()
    if match is None:
        return None
    reveal = mode == 'reveal'
    previous, following = neighbour_matches(match)
    watch_url = reverse('tournament:judgeWatch', kwargs={'id': match.round.tournament_id, 'match_id': match.id})

    def link(other):
        # 운영자 로그인을 확인하고 세션이 없으면 만든 뒤 그 테이블의 운영자 관전으로 보낸다(tournament:judgeWatch).
        if other is None:
            return None
        url = reverse('tournament:judgeWatch', kwargs={'id': match.round.tournament_id, 'match_id': other.id})
        return {'table': other.table_label, 'url': f'{url}?reveal={1 if reveal else 0}'}

    return {
        'reveal': reveal,
        # 카드 공개로 바꾸는 링크도 로그인을 확인하는 화면을 거친다(대회 생성자만 공개로 들어간다).
        'toggle_url': f'{watch_url}?reveal={0 if reveal else 1}',
        'judge_url': reverse('tournament:judge', kwargs={'id': match.round.tournament_id, 'match_id': match.id}),
        'previous': link(previous),
        'next': link(following),
    }


# 대전 기록(session.document)은 수 MB까지 커지므로 대회 화면은 아래 요약만 읽는다.
SUMMARY_TTL = 60 * 60 * 24 * 90


def sessions_without_document():
    """대회 화면의 prefetch용. ``document``는 읽지 않고, 요약이 캐시에 없을 때만 따로 불러온다."""
    from .models import LumenSimulatorSession

    return LumenSimulatorSession.objects.defer('document')


def _summary_key(session):
    # document를 저장하는 곳은 모두 updated_at을 함께 바꾼다.
    return f'simulator-summary:1:{session.pk}:{session.version}:{session.updated_at.timestamp()}'


def _session_summaries(session):
    """(대회 화면 요약, 테이블 보드 요약). document를 이미 읽은 세션은 바로 계산한다."""
    if 'document' not in session.get_deferred_fields():
        return _document_summaries(session)
    from django.core.cache import caches

    key = _summary_key(session)
    try:
        cached = caches['battle'].get(key)
    except Exception:
        logger.exception('Failed to read the battle summary of session %s', session.pk)
        cached = None
    if cached is not None:
        return cached
    # 읽는 사이에 대전이 진행되면 key보다 새 기록일 수 있으므로 기록과 key를 한 번에 다시 읽는다.
    fresh = type(session).objects.filter(pk=session.pk).first() or session
    return _store_summaries(fresh)


def _store_summaries(session):
    from django.core.cache import caches

    summaries = _document_summaries(session)
    try:
        caches['battle'].set(_summary_key(session), summaries, SUMMARY_TTL)
    except Exception:
        logger.exception('Failed to store the battle summary of session %s', session.pk)
    return summaries


def store_battle_summary(session):
    """대전이 바뀔 때마다 새 요약을 넣어 둬, 대회 화면이 기록을 다시 읽지 않게 한다. 실패해도 대전에는 영향이 없다."""
    if not (session.document or {}).get('tournament'):
        return
    try:
        _store_summaries(session)
    except Exception:
        logger.exception('Failed to summarize the battle of session %s', session.pk)


def _match_session(match):
    """매치의 대전 세션. 미리 읽어 두지 않았으면 document 없이 읽는다."""
    if match.simulator_session_id and not type(match).simulator_session.is_cached(match):
        match.simulator_session = sessions_without_document().filter(pk=match.simulator_session_id).first()
    return match.simulator_session


def online_summary(match):
    """대회 화면에 보여 줄 진행 상황."""
    session = _match_session(match)
    if session is None:
        return None
    return {**_session_summaries(session)[0], 'expired': not _session_alive(session)}


def simulator_battle_summary(match):
    """테이블 보드에 보여 줄 온라인 대전의 양쪽 HP·FP.

    계산기 대전의 ``battle_summary_for_match``와 같은 키를 써서 보드 화면·실시간 갱신을 그대로 쓴다.
    게임 사이 덱 준비 중이면 아직 HP가 없다(``p1_ready``·``p2_ready``가 False).
    """
    session = _match_session(match)
    return None if session is None else dict(_session_summaries(session)[1])


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _document_summaries(session):
    from .play_match import match_view

    document = session.document or {}
    view = match_view(document) or {}
    preparation = document.get('preparation') or {}
    preparing = preparation.get('status') != 'playing'
    players = ((document.get('state') or {}).get('players') or {})
    wins = view.get('wins') or {'p1': 0, 'p2': 0}
    online = {
        'game_number': view.get('game_number') or preparation.get('game_number') or 1,
        'wins': wins,
        'over': bool(view.get('over')),
        'preparing': preparing,
    }
    summary = {
        'online': True,
        'session_id': session.id,
        'preparing': preparing,
        'over': bool(view.get('over')),
        'set_number': view.get('game_number') or preparation.get('game_number') or 1,
        'p1_set_score': wins.get('p1', 0),
        'p2_set_score': wins.get('p2', 0),
        'p1_confirmed': False,
        'p2_confirmed': False,
        'sudden_death': False,
        'sudden_death_turns_remaining': 0,
    }
    for side in ('p1', 'p2'):
        player = players.get(side) or {}
        character = player.get('character') or {}
        initial_hp = _int_or_none(player.get('initial_hp'))
        ready = bool(not preparing and character and initial_hp)
        summary.update({
            f'{side}_ready': ready,
            f'{side}_hp': _int_or_none(player.get('hp')) if ready else None,
            f'{side}_initial_hp': initial_hp if ready else None,
            f'{side}_fp': _int_or_none(player.get('fp')) if ready else None,
            f'{side}_character_img': (character.get('img') or character.get('icon_img') or '') if ready else '',
        })
    return online, summary


def notify_tournament_board(session):
    """대회 대전의 보드 화면에 바뀐 HP를 알린다. 명령마다 몰리지 않도록 1초에 한 번만 보낸다.

    1초 안에 생긴 나머지 변화는 보드 화면이 알림을 받은 뒤 한 번 더 상태를 물어 받아 간다.
    """
    info = (session.document or {}).get('tournament') or {}
    tournament_id = info.get('id')
    if not tournament_id:
        return
    try:
        from mobile_api.push import notify_game_change

        notify_game_change(session)
    except Exception:
        logger.exception('Failed to push the game change of tournament %s', tournament_id)
    from django.core.cache import cache

    try:
        if not cache.add(f'tournament-board-notify:{tournament_id}', 1, timeout=1):
            return
    except Exception:
        logger.exception('Failed to throttle tournament board notification %s', tournament_id)
    _notify_tournament(tournament_id)


def tournament_view(document, session=None, judge_mode=None):
    """대전 화면에 보여 줄 대회 정보(대회로 돌아가는 링크). 대회 대전이 아니면 None.

    운영자 관전 접속이면 ``judge``에 운영자 도구 링크를 더한다(필드 추가).
    """
    from django.urls import reverse

    info = (document or {}).get('tournament')
    if not info or not info.get('id'):
        return None
    view = {
        'id': info['id'],
        'name': info.get('name') or '',
        'round': info.get('round'),
        'table': info.get('table') or '',
        'url': reverse('tournament:detail', kwargs={'id': info['id']}),
        'board_url': reverse('tournament:tableBoard', kwargs={'id': info['id']}),
    }
    if judge_mode and session is not None:
        view['judge'] = judge_navigation(session, judge_mode)
    return view


def sync_tournament_result(session):
    """매치가 끝났으면 대회 매치 결과를 저장한다. 실패해도 대전에는 영향이 없다."""
    if not (session.document or {}).get('tournament'):
        return False
    try:
        return _sync(session)
    except Exception:
        logger.exception('Failed to sync tournament result for simulator session %s', getattr(session, 'id', None))
        return False


def _sync(session):
    from tournament.models import TournamentMatch, TournamentRound
    from tournament.services import complete_round_if_ready, set_match_result

    from .play_match import match_view

    document = session.document or {}
    view = match_view(document)
    if not view or not view['over']:
        return False
    if _has_double_loss(document):
        # 쌍방 패배는 대회 결과로 그대로 옮길 수 없다. 운영자가 매치 결과를 정한다.
        return False
    with transaction.atomic():
        match = (
            TournamentMatch.objects.select_for_update()
            .select_related('round', 'player1', 'player2')
            .filter(simulator_session_id=session.pk).first()
        )
        if match is None or match.status != TournamentMatch.STATUS_PENDING or match.is_bye:
            return False
        round_obj = TournamentRound.objects.select_for_update().get(pk=match.round_id)
        if round_obj.status != TournamentRound.STATUS_RUNNING:
            return False
        winner = view.get('winner')
        if not winner and round_obj.stage == TournamentRound.STAGE_ELIMINATION:
            # 토너먼트는 무승부가 없다. 운영자가 결과를 정한다.
            return False
        wins = view.get('wins') or {'p1': 0, 'p2': 0}
        if winner == 'p1':
            winner_value = str(match.player1_id)
        elif winner == 'p2':
            winner_value = str(match.player2_id)
        else:
            winner_value = 'draw'
        set_match_result(match, winner_value, wins['p1'], wins['p2'])
        match.status = TournamentMatch.STATUS_REPORTED
        match.reported_at = timezone.now()
        match.save(update_fields=['player1_score', 'player2_score', 'is_draw', 'winner', 'status', 'reported_at'])
        complete_round_if_ready(round_obj)
    _notify_tournament(match.round.tournament_id)
    return True


def _has_double_loss(document):
    from .tournament_judge import DOUBLE_LOSS_REASONS

    states = [game.get('state') for game in document.get('games') or []] + [document.get('state')]
    return any(((state or {}).get('engine') or {}).get('reason') in DOUBLE_LOSS_REASONS for state in states)


def reopen_tournament_match(session):
    """운영자 조치(되돌리기 등)로 끝났던 매치가 다시 진행 중이 되면 자동으로 넣은 결과를 비운다.

    그 매치로 라운드가 끝났더라도 다음 라운드를 아직 시작하지 않았으면 라운드를 다시 연다.
    """
    from tournament.models import Tournament, TournamentMatch, TournamentRound

    from .play_match import match_view

    view = match_view(session.document or {})
    if view and view['over']:
        return False
    with transaction.atomic():
        match = (
            TournamentMatch.objects.select_for_update().select_related('round')
            .filter(simulator_session_id=session.pk, status=TournamentMatch.STATUS_REPORTED).first()
        )
        if match is None:
            return False
        round_obj = TournamentRound.objects.select_for_update().select_related('tournament').get(pk=match.round_id)
        if round_obj.status != TournamentRound.STATUS_RUNNING:
            later = TournamentRound.objects.filter(tournament_id=round_obj.tournament_id, number__gt=round_obj.number).exists()
            if later or round_obj.tournament.status != Tournament.STATUS_RUNNING:
                return False
            round_obj.status = TournamentRound.STATUS_RUNNING
            round_obj.ended_at = None
            round_obj.save(update_fields=['status', 'ended_at'])
        match.status = TournamentMatch.STATUS_PENDING
        match.winner = None
        match.is_draw = False
        match.player1_score = match.player2_score = 0
        match.reported_at = None
        match.save(update_fields=['status', 'winner', 'is_draw', 'player1_score', 'player2_score', 'reported_at'])
    _notify_tournament(match.round.tournament_id)
    return True


def _notify_tournament(tournament_id):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    from .realtime import tournament_battle_group

    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    try:
        async_to_sync(channel_layer.group_send)(tournament_battle_group(tournament_id), {'type': 'battle.changed'})
    except Exception:
        logger.exception('Failed to notify tournament %s', tournament_id)
