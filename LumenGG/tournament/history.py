"""마이페이지·업적에 쓰는 플레이어별 대회 기록.

기록은 두 곳에 있다.

- ``Tournament``: 사이트에서 운영한 대회. 주최(``organizer``)와 참가(``TournamentParticipant``)를 안다.
- ``statistic.CSDeck``: 운영진이 직접 넣은 오프라인 대회 입상 덱. 계정 연결(``user_model``)이 비어 있고 이름만
  적힌 줄도 있어, 이름이 아이디와 똑같으면 그 계정의 기록으로 보여 준다.

일부 공개 대회는 대회 목록과 같은 규칙으로 가린다(주최자·참가자·운영진에게만 보인다).
"""

from datetime import date

from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from statistic.models import CSDeck

from .models import Tournament, TournamentDeckSubmission, TournamentParticipant, TournamentRound
from .services import build_standings, get_elimination_winner
from .views import _apply_visible_tournament_filter, _can_view_submitted_deck

RESULT_WIN = '우승'
RESULT_RUNNER_UP = '준우승'
RESULT_DROPPED = '기권'
RESULT_JOINED = '출전'


def hosted_tournaments(target, viewer):
    """``target``이 주최한 대회 가운데 ``viewer``가 볼 수 있는 것(최근 순)."""
    queryset = Tournament.objects.filter(
        pk__in=_apply_visible_tournament_filter(Tournament.objects.filter(organizer=target), viewer).values('pk'),
    )
    return queryset.annotate(
        entry_count=Count('participants', filter=Q(participants__dropped=False), distinct=True),
    ).order_by('-event_date', '-created_at')


def _site_entries(target, viewer):
    visible = _apply_visible_tournament_filter(Tournament.objects.filter(participants__user=target), viewer)
    return (
        TournamentParticipant.objects.filter(user=target, ai_deck__isnull=True, tournament__in=visible.values('pk'))
        .select_related('tournament', 'user__data')
        .prefetch_related(Prefetch(
            'deck_submissions',
            queryset=TournamentDeckSubmission.objects.select_related('deck__character', 'deck__author'),
        ))
    )


def _statistic_entries(target):
    return CSDeck.objects.filter(
        Q(user_model=target) | Q(user_model__isnull=True, user=target.username),
    ).select_related('cs', 'deck__character')


def joined_tournaments(target, viewer):
    """참가 기록을 최근 순으로 모은 목록. 순위는 화면에 보일 줄만 ``attach_result``로 계산한다."""
    rows = [
        {'kind': 'tournament', 'date': timezone.localtime(entry.tournament.event_date).date(), 'name': entry.tournament.name, 'entry': entry}
        for entry in _site_entries(target, viewer)
    ]
    rows += [
        {'kind': 'statistic', 'date': entry.cs.datetime or date.min, 'name': entry.cs.name, 'entry': entry}
        for entry in _statistic_entries(target)
    ]
    rows.sort(key=lambda row: (row['date'], row['entry'].pk), reverse=True)
    return rows


def _final_loser(tournament):
    """끝난 싱글 엘리미네이션 결승의 패자."""
    if tournament.elimination_mode != Tournament.ELIMINATION_SINGLE:
        return None
    last = tournament.rounds.filter(stage=TournamentRound.STAGE_ELIMINATION).order_by('-number').first()
    if last is None:
        return None
    finals = [match for match in last.matches.all() if not match.is_third_place]
    if len(finals) != 1 or not finals[0].winner_id or not finals[0].player2_id:
        return None
    match = finals[0]
    return match.player2_id if match.winner_id == match.player1_id else match.player1_id


def participant_result(participant):
    """``{'result', 'rank', 'record'}``. 순위로 말할 결과면 ``rank``(1부터), 아니면 ``result`` 문구만 있다.

    ``record``는 ``{'wins', 'draws', 'losses'}``이고 치른 경기가 없으면 None이다. 부전승은 승으로 센다(승점과 같다).
    """
    tournament = participant.tournament
    if participant.dropped:
        return {'result': RESULT_DROPPED, 'rank': 0, 'record': None}
    standings = build_standings(tournament)
    rank, row = next(
        ((rank, row) for rank, row in enumerate(standings, start=1) if row['participant'].id == participant.id),
        (0, None),
    )
    if row is None:
        return {'result': '', 'rank': 0, 'record': None}
    played = row['wins'] + row['draws'] + row['losses'] + row['byes']
    record = {'wins': row['wins'] + row['byes'], 'draws': row['draws'], 'losses': row['losses']} if played else None

    def outcome(result, place=0):
        return {'result': result, 'rank': place, 'record': record}

    if tournament.status != Tournament.STATUS_FINISHED:
        return outcome(tournament.get_status_display())
    winner = get_elimination_winner(tournament)
    if winner is not None:
        if winner.id == participant.id:
            return outcome(RESULT_WIN)
        return outcome(RESULT_RUNNER_UP if _final_loser(tournament) == participant.id else RESULT_JOINED)
    if tournament.format == Tournament.FORMAT_SWISS and played:
        return outcome(RESULT_WIN) if rank == 1 else outcome('', rank)
    # 토너먼트를 끝까지 치르지 않고 닫은 대회는 순위를 단정하지 않는다.
    return outcome(RESULT_JOINED)


def attach_result(row, viewer):
    """화면에 보일 줄에 순위·전적·덱을 채운다."""
    entry = row['entry']
    if row['kind'] == 'statistic':
        place = entry.place_num or 0
        row.update(
            result=RESULT_WIN if place == 1 else '' if place > 1 else RESULT_JOINED,
            rank=place if place > 1 else 0, record=None, decks=[entry.deck],
        )
        return row
    tournament = entry.tournament
    # 제출 덱은 대회가 끝난 뒤에만 다른 사람에게 보인다(대회 상세 화면과 같다).
    own = viewer.is_authenticated and viewer.pk == entry.user_id
    decks = [
        submission.deck for submission in entry.deck_submissions.all()
        if own or (tournament.status == Tournament.STATUS_FINISHED and _can_view_submitted_deck(viewer, tournament, submission.deck))
    ]
    row.update(participant_result(entry), decks=decks)
    return row


def won_tournament_count(user, minimum_players):
    """우승 횟수. 사이트 대회는 사람 참가자가 ``minimum_players``명 이상인 것만 센다."""
    count = CSDeck.objects.filter(user_model=user, place_num=1).count()
    entries = (
        TournamentParticipant.objects.filter(
            user=user, dropped=False, ai_deck__isnull=True, tournament__status=Tournament.STATUS_FINISHED,
        ).select_related('tournament', 'user__data')
    )
    for entry in entries:
        humans = entry.tournament.participants.filter(dropped=False, ai_deck__isnull=True).count()
        if humans >= minimum_players and participant_result(entry)['result'] == RESULT_WIN:
            count += 1
    return count
