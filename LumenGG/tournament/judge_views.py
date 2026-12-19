"""온라인 대회 운영자(저지) 화면: 매치 하나의 시뮬레이터 게임에 개입한다(battlelog/tournament_judge.py)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from battlelog.game.engine import EngineError
from battlelog.realtime import broadcast_simulator_session
from battlelog.tournament_ai import kick_tournament_ai
from battlelog.tournament_judge import JudgeError, judge_view, perform_judge_action
from battlelog.tournament_online import can_reveal_cards, ensure_online_session, judge_watch_url, neighbour_matches

from .models import Tournament, TournamentMatch

JUDGE_FIELDS = ('turns', 'result', 'card', 'zone', 'to_side', 'face', 'side', 'hp', 'fp', 'key', 'count', 'value', 'remove', 'code', 'seconds')


def _operator(user, tournament):
    return user.is_authenticated and (user == tournament.organizer or user.is_staff)


def _judge_match(req, id, match_id, *, reveal=False):
    """운영자가 다룰 매치와 그 세션. 세션이 없거나 만료됐으면 만든다. 쓸 수 없으면 (매치, None, 돌려보낼 응답).

    ``reveal``: 양쪽 카드가 보이는 화면(저지 화면)이면 대회 생성자만 들어온다.
    """
    tournament = get_object_or_404(Tournament.objects.select_related('organizer'), id=id)
    if not _operator(req.user, tournament) or not tournament.is_online:
        raise PermissionDenied()
    if reveal and not can_reveal_cards(req.user, tournament):
        raise PermissionDenied('양쪽 카드가 보이는 저지 화면은 대회 생성자만 쓸 수 있습니다.')
    match = get_object_or_404(
        TournamentMatch.objects.select_related('round', 'player1', 'player2', 'simulator_session'),
        id=match_id, round__tournament=tournament,
    )
    back = redirect('tournament:detail', id=tournament.id)
    if match.is_bye:
        messages.error(req, 'BYE 매치는 대전이 없습니다.')
        return tournament, match, None, back
    try:
        session = ensure_online_session(match)
    except ValueError as exc:
        messages.error(req, f'대전 세션을 만들 수 없습니다: {exc}')
        return tournament, match, None, back
    if session is None:
        messages.info(req, '이 매치에는 대전 세션이 없습니다.')
        return tournament, match, None, back
    return tournament, match, session, None


@login_required(login_url='common:login', redirect_field_name='next')
def watch(req, id, match_id):
    """운영자 관전으로 들어간다(대전 화면의 이전·다음 테이블 링크). reveal=0이면 카드 비공개."""
    tournament, _, session, failed = _judge_match(req, id, match_id)
    if failed:
        return failed
    # 카드 공개 관전은 대회 생성자만. 다른 운영자는 카드 비공개로 들어간다.
    reveal = req.GET.get('reveal', '1') != '0' and can_reveal_cards(req.user, tournament)
    return redirect(judge_watch_url(session, reveal=reveal))


@login_required(login_url='common:login', redirect_field_name='next')
def judge(req, id, match_id):
    tournament, match, session, failed = _judge_match(req, id, match_id, reveal=True)
    if failed:
        return failed

    if req.method == 'POST':
        action = req.POST.get('action', '')
        data = {key: req.POST.get(key, '') for key in JUDGE_FIELDS}
        try:
            session = perform_judge_action(session, req.user, action, data)
        except (JudgeError, EngineError) as exc:
            messages.error(req, str(exc))
        else:
            broadcast_simulator_session(session)
            kick_tournament_ai(session)
            summary = ((session.document or {}).get('judge_log') or [{}])[-1].get('summary') or '조치했습니다.'
            messages.success(req, summary)
        return redirect('tournament:judge', id=tournament.id, match_id=match.id)

    session.refresh_from_db()
    previous, following = neighbour_matches(match)
    return render(req, 'tournament/judge_v2.html', {
        'tournament': tournament,
        'match': match,
        'session': session,
        'view': judge_view(session),
        'watch_url': judge_watch_url(session, reveal=True),
        'watch_hidden_url': judge_watch_url(session, reveal=False),
        'previous_match': previous,
        'next_match': following,
    })
