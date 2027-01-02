"""웹 대회 화면과 앱 API(mobile_api/tournament_ops.py)가 함께 쓰는 대회 조작.

화면 메시지(messages)나 리디렉션 없이 결과만 돌려준다. 각 화면이 결과를 자기 방식으로 보여 준다.
"""
from django.db import transaction
from django.utils import timezone

from .models import TournamentDeckSubmission, TournamentMatch, TournamentRound
from .services import complete_round_if_ready, copy_deck_for_tournament_submission, release_replaced_copy, set_match_result


def save_entry(form, tournament, user, *, publish_notice=False):
    """검증을 마친 ``TournamentJoinForm``으로 참가 정보를 저장한다. 고른 덱은 대회용 복사본을 만들어 제출한다.

    이미 제출한 복사본을 그대로 고르면 새로 복사하지 않는다.
    ``publish_notice``는 대회가 끝나면 비공개 덱도 공개될 수 있다고 알린 화면에서 냈는지다.
    (참가자, 새로 만든 복사본 수, 그중 타인의 덱 수)를 돌려준다.
    """
    from deck.validation import snapshot_deck

    submitted_decks = form.submitted_decks()
    with transaction.atomic():
        entry = form.save(commit=False)
        entry.tournament = tournament
        entry.user = user
        previous = {}
        if entry.pk:
            previous = {
                submission.deck_id: submission
                for submission in entry.deck_submissions.select_related('deck', 'source_deck', 'participant__tournament')
                if submission.is_copy and submission.deck.author_id == user.id
            }
        copied_count = external_count = 0
        prepared = []
        for deck in submitted_decks:
            if deck.pk in previous:
                prepared.append((deck, previous[deck.pk].source_deck, publish_notice or previous[deck.pk].publish_notice))
                continue
            prepared.append((copy_deck_for_tournament_submission(deck, user, tournament), deck, publish_notice))
            copied_count += 1
            external_count += deck.author_id != user.id
        entry.deck = prepared[0][0] if prepared else None
        entry.dropped = False
        entry.save()
        TournamentDeckSubmission.objects.filter(participant=entry).delete()
        TournamentDeckSubmission.objects.bulk_create([
            TournamentDeckSubmission(
                participant=entry, deck=deck, source_deck=source, slot=index, publish_notice=notice,
                snapshot=snapshot_deck(deck, tournament.regulation_version),
            )
            for index, (deck, source, notice) in enumerate(prepared, start=1)
        ])
        kept = {row[0].pk for row in prepared}
        for deck_id, submission in previous.items():
            if deck_id not in kept:
                release_replaced_copy(submission.deck, tournament)
    return entry, copied_count, external_count


def report_match(match, user, winner_value, player1_score, player2_score, *, can_report):
    """매치 결과를 저장한다(운영자의 수정 포함). ``can_report(match)``로 잠근 뒤 권한을 다시 확인한다.

    오류는 ValueError(입력·진행 상태) 또는 PermissionError로 알린다. 저장한 매치를 돌려준다.
    """
    from battlelog.models import BattleSession

    with transaction.atomic():
        # 계산기 쓰기와 같은 순서(세션 → 라운드 → 매치)로 잠근다.
        BattleSession.objects.select_for_update().filter(tournament_match=match).first()
        round_obj = TournamentRound.objects.select_for_update().get(pk=match.round_id)
        match = TournamentMatch.objects.select_for_update().select_related(
            'round', 'round__tournament', 'player1__user', 'player2__user',
        ).get(pk=match.pk)
        if not can_report(match):
            raise PermissionError('결과를 입력할 권한이 없습니다.')
        if match.is_bye:
            raise ValueError('BYE 매치는 결과를 입력할 수 없습니다.')
        if round_obj.status != TournamentRound.STATUS_RUNNING:
            raise ValueError('이미 종료된 라운드는 결과를 수정할 수 없습니다.')
        set_match_result(match, winner_value, player1_score, player2_score)
        match.status = TournamentMatch.STATUS_REPORTED
        match.reported_at = timezone.now()
        match.save(update_fields=['player1_score', 'player2_score', 'is_draw', 'winner', 'status', 'reported_at'])
        complete_round_if_ready(round_obj)
    return match


def sudden_death_round(tournament, round_obj, user):
    """라운드 시간이 지난 진행 중 라운드의 미종료 테이블을 서든 데스로 바꾼다.

    ``{'converted': [테이블], 'already': 수, 'skipped': [사유]}``를 돌려준다.
    시작할 수 없는 상태면 ValueError.
    """
    if round_obj.status != TournamentRound.STATUS_RUNNING:
        raise ValueError('진행 중인 라운드만 서든 데스로 전환할 수 있습니다.')
    if round_obj.ends_at > timezone.now():
        raise ValueError('라운드 시간이 종료된 뒤에 사용할 수 있습니다.')
    if tournament.is_online:
        return _online_sudden_death(round_obj, user)

    from battlelog.realtime import broadcast_battle_session
    from battlelog.services import get_or_create_tournament_session, set_sudden_death

    matches = (
        TournamentMatch.objects.select_related(
            'player1', 'player1__deck', 'player1__deck__character',
            'player2', 'player2__deck', 'player2__deck__character',
        )
        .prefetch_related('player1__deck_submissions__deck__character', 'player2__deck_submissions__deck__character')
        .filter(round=round_obj, status=TournamentMatch.STATUS_PENDING, player2__isnull=False)
        .order_by('table_no')
    )
    result = {'converted': [], 'already': 0, 'skipped': []}
    for match in matches:
        session = get_or_create_tournament_session(match, user)
        if session.sudden_death:
            result['already'] += 1
            continue
        session = set_sudden_death(session, True, user)
        broadcast_battle_session(session)
        result['converted'].append(match.table_label)
    return result


def _online_sudden_death(round_obj, user):
    """온라인 대회: 결과가 나지 않은 테이블의 진행 중인 게임을 모두 서든 데스로 바꾼다."""
    from battlelog.game.engine import EngineError
    from battlelog.realtime import broadcast_simulator_session
    from battlelog.tournament_ai import kick_tournament_ai
    from battlelog.tournament_judge import JudgeError, perform_judge_action

    matches = (
        TournamentMatch.objects.select_related('simulator_session')
        .filter(round=round_obj, status=TournamentMatch.STATUS_PENDING, player2__isnull=False, simulator_session__isnull=False)
        .order_by('table_no')
    )
    result = {'converted': [], 'already': 0, 'skipped': []}
    for match in matches:
        try:
            session = perform_judge_action(match.simulator_session, user, 'sudden_death', {})
        except (JudgeError, EngineError) as exc:
            result['skipped'].append(f'{match.table_label}: {exc}')
            continue
        broadcast_simulator_session(session)
        kick_tournament_ai(session)
        result['converted'].append(match.table_label)
    return result
