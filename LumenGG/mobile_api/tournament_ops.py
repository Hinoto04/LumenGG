"""앱의 대회 둘러보기·참가 신청·운영자 도구(2026-12 추가, 1.6.0 앱부터 쓴다).

이미 배포된 앱은 tournaments.py(참가한 대회와 내 경기)만 쓰므로 그 응답은 바꾸지 않고 새 경로를 더한다.
판단은 웹 대회 화면(tournament/views.py)과 같은 규칙·함수를 쓴다.
"""
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from battlelog.tournament_online import sessions_without_document
from tournament.forms import RoundStartForm, TournamentJoinForm
from tournament.models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound
from tournament.operations import report_match, save_entry, sudden_death_round
from tournament.services import (
    add_third_place_match,
    build_standings,
    create_round,
    get_elimination_winner,
    kick_participant,
    lock_submitted_decks,
    publish_submitted_decks,
    set_submitted_deck_visibility,
    submitted_deck_groups,
    tag_submitted_decks,
    third_place_pairing,
)
from tournament.views import (
    _apply_visible_tournament_filter,
    _attach_standing_submissions,
    _can_delete_tournament,
    _can_report_match,
    _is_operator,
    _normalize_join_code,
    participants_hidden,
    visible_standings,
)
from common.language import normalize_language
from .tournaments import match_payload, my_matches

PAGE_SIZE = 20


def _error(message, status=400, **extra):
    return Response({'detail': message, **extra}, status=status)


def _language(request):
    return normalize_language(request.query_params.get('language') or 'ko')


def summary_payload(tournament, user):
    return {
        'id': tournament.id, 'name': tournament.name, 'status': tournament.status,
        'format': tournament.format, 'play_mode': tournament.play_mode,
        'event_date': tournament.event_date.isoformat(), 'venue': tournament.venue,
        'organizer': tournament.organizer.nickname, 'visibility': tournament.visibility,
        'tags': tournament.tag_list,
        'participant_count': getattr(tournament, 'participant_count', None),
        'max_players': tournament.max_players,
        'joined': bool(getattr(tournament, 'joined', False)),
        'is_operator': _is_operator(user, tournament),
    }


@api_view(['GET'])
@permission_classes([AllowAny])
def browse(request):
    """웹 대회 목록과 같은 범위(공개 대회 + 내가 운영·참가한 대회). scope=operating이면 내가 운영하는 대회만."""
    user = request.user
    queryset = Tournament.objects.select_related('organizer__data').annotate(
        participant_count=Count('participants', distinct=True),
    )
    scope = request.query_params.get('scope', '')
    if scope == 'operating':
        if not user.is_authenticated:
            return _error('로그인이 필요합니다.', status=401)
        queryset = queryset.filter(organizer=user)
    else:
        queryset = _apply_visible_tournament_filter(queryset, user)
    status = request.query_params.get('status', '')
    if status in dict(Tournament.STATUS_CHOICES):
        queryset = queryset.filter(status=status)
    query = str(request.query_params.get('q') or '').strip()
    if query:
        queryset = queryset.filter(name__icontains=query[:80])
    page = Paginator(queryset.order_by('-event_date', '-created_at'), PAGE_SIZE).get_page(request.query_params.get('page', 1))
    joined = set()
    if user.is_authenticated:
        joined = set(TournamentParticipant.objects.filter(
            user=user, dropped=False, tournament_id__in=[t.id for t in page],
        ).values_list('tournament_id', flat=True))
    rows = []
    for tournament in page:
        tournament.joined = tournament.id in joined
        rows.append(summary_payload(tournament, user))
    return Response({'tournaments': rows, 'page': page.number, 'has_next': page.has_next()})


@api_view(['GET'])
@permission_classes([AllowAny])
def join_code(request, code):
    """일부 공개 대회의 참가 코드로 대회를 찾는다(웹 joinCodeV2)."""
    code = _normalize_join_code(code)
    tournament = Tournament.objects.filter(
        visibility=Tournament.VISIBILITY_UNLISTED, join_code__iexact=code,
    ).order_by('-event_date', '-created_at').first() if code else None
    if not tournament:
        return _error('해당 참가 코드의 대회를 찾을 수 없습니다.')
    return Response({'id': tournament.id, 'join_code': code})


def _submission_payload(submission, can_view=True):
    snapshot = submission.snapshot or {}
    return {
        'submission_id': submission.pk, 'slot': submission.slot,
        'deck_id': submission.deck_id if can_view else None,
        'name': snapshot.get('name') or submission.deck.name,
        'character_id': submission.deck.character_id,
        'validation': submission.validation or {},
    }


def _player(participant):
    return {'id': participant.id, 'name': participant.name, 'is_ai': participant.is_ai} if participant else None


def _round_payload(round_obj, tournament, user, operator):
    from battlelog.tournament_online import can_reveal_cards, online_summary

    matches = []
    for match in round_obj.matches.all():
        row = {
            'id': match.id, 'table': match.table_label, 'status': match.status, 'is_bye': match.is_bye,
            'third_place': match.is_third_place,
            'players': {'p1': _player(match.player1), 'p2': _player(match.player2)},
            'score': {'p1': match.player1_score, 'p2': match.player2_score},
            'winner': 'draw' if match.is_draw else 'p1' if match.winner_id and match.winner_id == match.player1_id
            else 'p2' if match.winner_id else '',
            'reported_at': match.reported_at.isoformat() if match.reported_at else None,
            'can_report': round_obj.status == TournamentRound.STATUS_RUNNING and _can_report_match(user, tournament, match),
        }
        if tournament.is_online and not match.is_bye:
            row['online'] = online_summary(match)
            if operator and can_reveal_cards(user, tournament):
                # 웹 저지 화면(양쪽 카드가 보여 대회 생성자만, 로그인한 브라우저에서 연다). 관전은 watch 경로로 WebView 주소를 받는다.
                row['judge_url'] = reverse('tournament:judge', kwargs={'id': tournament.id, 'match_id': match.id})
        matches.append(row)
    return {
        'id': round_obj.id, 'number': round_obj.number, 'stage': round_obj.stage, 'status': round_obj.status,
        'set_count': round_obj.set_count, 'duration_minutes': round_obj.duration_minutes,
        'started_at': round_obj.started_at.isoformat(), 'ends_at': round_obj.ends_at.isoformat(),
        'ended_at': round_obj.ended_at.isoformat() if round_obj.ended_at else None,
        'points': {'win': round_obj.win_points, 'draw': round_obj.draw_points, 'loss': round_obj.loss_points},
        'matches': matches,
    }


def _default_stage(form):
    """웹 양식의 기본 매칭 방식. 고를 수 있는 방식에 없으면(토너먼트 전용 대회) 첫 방식."""
    field = form.fields['stage']
    values = [value for value, _label in field.choices]
    return field.initial if field.initial in values else values[0]


def _round_form_payload(tournament, language):
    form = RoundStartForm(tournament=tournament, language=language)
    fields = form.fields
    return {
        'stages': [{'value': value, 'label': str(label)} for value, label in fields['stage'].choices],
        'stage': _default_stage(form),
        **{name: fields[name].initial for name in ('duration_minutes', 'set_count', 'win_points', 'draw_points', 'loss_points')},
    }


def _third_place_pair(tournament):
    """지금 더할 수 있는 3·4위전 대진(없으면 None). 웹 대회 상세와 같은 판단이다."""
    if tournament.status == Tournament.STATUS_FINISHED:
        return None
    final_round = tournament.rounds.filter(stage=TournamentRound.STAGE_ELIMINATION).order_by('-number').first()
    try:
        player1, player2 = third_place_pairing(tournament, final_round)
    except ValueError:
        return None
    return {'p1': _player(player1), 'p2': _player(player2)}


def _kickable_participants(tournament):
    """대회 시작 전(첫 라운드 전)에만 내보낼 수 있다."""
    if tournament.status != Tournament.STATUS_REGISTRATION or tournament.rounds.exists():
        return []
    return [_player(p) for p in tournament.participants.filter(dropped=False).select_related('user__data').order_by('id')]


def overview_payload(tournament, request):
    user = request.user
    language = _language(request)
    operator = _is_operator(user, tournament)
    participant = None
    if user.is_authenticated:
        participant = TournamentParticipant.objects.filter(tournament=tournament, user=user).first()

    standings = visible_standings(build_standings(tournament), user, tournament)
    _attach_standing_submissions(tournament, standings, user)
    show_decklists = tournament.require_decklist and (tournament.status == Tournament.STATUS_FINISHED or operator)
    elimination_started = tournament.rounds.filter(stage=TournamentRound.STAGE_ELIMINATION).exists()
    show_top_cut = tournament.format == Tournament.FORMAT_HYBRID and tournament.top_cut_count > 0 and not elimination_started
    standing_rows = []
    for rank, row in enumerate(standings, start=1):
        person = row['participant']
        standing_rows.append({
            'rank': rank, 'participant_id': person.id, 'name': person.name, 'is_ai': person.is_ai,
            'is_me': bool(participant and person.id == participant.id),
            'points': row['points'], 'wins': row['wins'], 'draws': row['draws'], 'losses': row['losses'], 'byes': row['byes'],
            'tiebreaker': row['tiebreaker_display'],
            'in_top_cut': show_top_cut and rank <= tournament.top_cut_count,
            'decks': [_submission_payload(s) for s in row['deck_submissions'] if s.can_view] if show_decklists else [],
        })

    rounds = tournament.rounds.prefetch_related(
        'matches', Prefetch('matches__simulator_session', queryset=sessions_without_document()),
        'matches__player1', 'matches__player1__user__data', 'matches__player2', 'matches__player2__user__data', 'matches__winner',
    ).order_by('-number')
    winner = get_elimination_winner(tournament)
    active_participant = bool(participant and not participant.dropped)
    registration = tournament.status == Tournament.STATUS_REGISTRATION
    me = None
    if participant:
        submissions = participant.deck_submissions.select_related('deck', 'participant__tournament').order_by('slot')
        me = {
            'participant_id': participant.id, 'name': participant.name, 'display_name': participant.display_name,
            'dropped': participant.dropped,
            'decks': [{
                **_submission_payload(s), 'is_copy': s.is_copy, 'visibility': s.deck.visibility,
                # 끝난 대회에 낸 자기 덱의 공개 범위는 대회 화면에서 바꾼다(제출 덱은 잠겨 있다).
                'can_set_visibility': tournament.status == Tournament.STATUS_FINISHED and s.deck.author_id == user.id,
            } for s in submissions],
            'can_edit': registration and (active_participant or tournament.can_join),
            'can_drop': registration and active_participant,
        }
    regulation = tournament.regulation_version
    payload = {
        **summary_payload(tournament, user),
        'participant_count': tournament.participants.filter(dropped=False).count(),
        'joined': active_participant,
        'description': tournament.description,
        'settings': {
            'elimination_mode': tournament.elimination_mode, 'tiebreaker': tournament.tiebreaker,
            'swiss_round_count': tournament.swiss_round_count, 'top_cut_count': tournament.top_cut_count,
            'round_duration_minutes': tournament.round_duration_minutes, 'round_set_count': tournament.round_set_count,
            'later_round_label': tournament.later_round_label,
            'later_round_set_count': tournament.later_round_set_count if tournament.later_round_from else None,
            'points': {'win': tournament.win_points, 'draw': tournament.draw_points, 'loss': tournament.loss_points},
            'decklist_required_count': tournament.decklist_required_count,
            # 온라인 대회 대전 제한 시간(초, 0은 제한 없음)
            'ready_timeout_seconds': tournament.online_ready_timeout_seconds,
            'effect_timeout_seconds': tournament.online_effect_timeout_seconds,
            'regulation': {'id': regulation.pk, 'name': regulation.regulation.name, 'version': regulation.version} if regulation else None,
        },
        'registration': {
            'open': registration and (tournament.can_join or active_participant),
            'needs_join_code': tournament.visibility == Tournament.VISIBILITY_UNLISTED and not participant,
            'decklist_required_count': tournament.decklist_required_count,
        },
        'me': me,
        'my_matches': [
            match_payload(m, user)
            for m in my_matches(user).filter(round__tournament=tournament).order_by('-round__number', 'table_no')
        ] if participant else [],
        'standings': standing_rows,
        # 접수 중에는 운영자가 아니면 순위표에 자기 줄만 있다.
        'participants_hidden': participants_hidden(user, tournament),
        'rounds': [_round_payload(r, tournament, user, operator) for r in rounds],
        'winner': winner.name if winner else '',
        'operator': None,
    }
    if operator:
        payload['operator'] = {
            'join_code': tournament.join_code,
            'can_delete': _can_delete_tournament(user, tournament),
            'can_start_round': tournament.status != Tournament.STATUS_FINISHED and not winner
            and not tournament.rounds.filter(status=TournamentRound.STATUS_RUNNING).exists(),
            'can_finish': tournament.status != Tournament.STATUS_FINISHED,
            # 안내 없이 낸 비공개 덱(private)은 작성자만 공개할 수 있다.
            'submitted_decks': dict(zip(('publishable', 'private'), map(len, submitted_deck_groups(tournament))))
            if tournament.status == Tournament.STATUS_FINISHED else None,
            'third_place': _third_place_pair(tournament),
            'kickable': _kickable_participants(tournament),
            'round_form': _round_form_payload(tournament, language),
            'web_url': reverse('tournament:detail', kwargs={'id': tournament.id}),
        }
    return payload


def _tournament(tournament_id):
    return get_object_or_404(Tournament.objects.select_related('organizer__data', 'regulation_version__regulation'), id=tournament_id)


@api_view(['GET'])
@permission_classes([AllowAny])
def overview(request, tournament_id):
    """대회 정보·순위·라운드·내 참가 정보. 웹 대회 상세처럼 주소(id)를 아는 누구나 볼 수 있다."""
    return Response(overview_payload(_tournament(tournament_id), request))


def _form_errors(form):
    """양식 오류를 '항목: 내용' 문장으로(항목에 매이지 않은 오류는 내용만)."""
    messages = []
    for field, errors in form.errors.items():
        label = form.fields[field].label if field in form.fields else ''
        messages.extend(f'{label}: {error}' if label else str(error) for error in errors)
    return messages


@api_view(['POST'])
def join(request, tournament_id):
    """참가 신청·수정. body: display_name, join_code(일부 공개 대회 첫 참가), deck_ids(제출할 덱 id, 순서대로),
    deck_publish_notice(대회가 끝나면 비공개 덱도 공개될 수 있다고 알린 화면에서 냈으면 true. 예전 앱은 보내지 않는다)."""
    tournament = _tournament(tournament_id)
    body = request.data if isinstance(request.data, dict) else {}
    participant = TournamentParticipant.objects.filter(tournament=tournament, user=request.user).first()
    active_participant = participant and not participant.dropped
    if tournament.status != Tournament.STATUS_REGISTRATION:
        return _error('참가 접수 중인 대회만 참가 정보를 수정할 수 있습니다.')
    if not tournament.can_join and not active_participant:
        return _error('현재 참가할 수 없는 대회입니다.')
    deck_ids = body.get('deck_ids') or []
    if not isinstance(deck_ids, list) or any(isinstance(d, bool) or not isinstance(d, int) for d in deck_ids):
        return _error('제출할 덱을 확인해주세요.')
    data = {'display_name': str(body.get('display_name') or '')[:40], 'join_code': str(body.get('join_code') or '')}
    for slot, deck_id in enumerate(deck_ids[:tournament.decklist_required_count], start=1):
        data[f'deck_{slot}'] = deck_id
    form = TournamentJoinForm(data, user=request.user, tournament=tournament, instance=participant, language=_language(request))
    if not form.is_valid():
        errors = _form_errors(form)
        return _error(errors[0] if errors else '참가 정보를 확인해주세요.', errors=errors)
    _entry, copied, external = save_entry(form, tournament, request.user, publish_notice=body.get('deck_publish_notice') is True)
    # copied_decks는 예전 앱이 '타인의 덱 N개'로 읽는다. 대회용 복사본 전체 수는 submitted_copies로 보낸다.
    return Response({'ok': True, 'copied_decks': external, 'submitted_copies': copied, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def drop(request, tournament_id):
    tournament = _tournament(tournament_id)
    participant = TournamentParticipant.objects.filter(tournament=tournament, user=request.user).first()
    if not participant:
        return _error('참가하지 않은 대회입니다.')
    if tournament.status != Tournament.STATUS_REGISTRATION:
        return _error('대회 시작 후에는 참가를 취소할 수 없습니다.')
    participant.dropped = True
    participant.save(update_fields=['dropped'])
    return Response({'ok': True, 'tournament': overview_payload(tournament, request)})


def _operator_tournament(request, tournament_id):
    tournament = _tournament(tournament_id)
    if not _is_operator(request.user, tournament):
        return tournament, _error('대회 운영자만 사용할 수 있습니다.', status=403)
    return tournament, None


@api_view(['POST'])
def start_round(request, tournament_id):
    """운영자: 다음 라운드를 시작한다. body는 웹의 라운드 시작 양식과 같다(비우면 대회 설정)."""
    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    body = request.data if isinstance(request.data, dict) else {}
    data = {key: body.get(key) for key in ('stage', 'duration_minutes', 'set_count', 'win_points', 'draw_points', 'loss_points')
            if body.get(key) not in (None, '')}
    if 'stage' not in data:
        data['stage'] = _default_stage(RoundStartForm(tournament=tournament))
    form = RoundStartForm(data, tournament=tournament, language=_language(request))
    if not form.is_valid():
        errors = _form_errors(form)
        return _error(errors[0] if errors else '라운드 시작 설정을 확인해주세요.', errors=errors)
    try:
        round_obj = create_round(tournament=tournament, **form.cleaned_data)
    except ValueError as exc:
        return _error(str(exc))
    warnings = [f'대전 세션을 만들지 못했습니다 {error}' for error in getattr(round_obj, 'online_errors', None) or []]
    return Response({'ok': True, 'round_id': round_obj.id, 'warnings': warnings, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def sudden_death(request, tournament_id, round_id):
    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    round_obj = get_object_or_404(TournamentRound, id=round_id, tournament=tournament)
    try:
        result = sudden_death_round(tournament, round_obj, request.user)
    except ValueError as exc:
        return _error(str(exc))
    return Response({'ok': True, **result, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def match_result(request, tournament_id, match_id):
    """결과 입력·수정(웹 reportMatchV2와 같은 권한: 운영자는 언제든, 오프라인 대회 참가자는 미제출 경기만)."""
    tournament = _tournament(tournament_id)
    match = get_object_or_404(
        TournamentMatch.objects.select_related('round', 'player1__user__data', 'player2__user__data'),
        id=match_id, round__tournament=tournament,
    )
    body = request.data if isinstance(request.data, dict) else {}
    scores = [body.get('player1_score'), body.get('player2_score')]
    if any(isinstance(s, bool) or not isinstance(s, int) or not 0 <= s <= 32767 for s in scores):
        return _error('점수는 0 이상의 정수로 입력해주세요.')
    winner = body.get('winner')
    winner_value = (str(match.player1_id) if winner == 'p1' else str(match.player2_id) if winner == 'p2' and match.player2_id
                    else 'draw' if winner == 'draw' else '')
    try:
        report_match(match, request.user, winner_value, *scores,
                     can_report=lambda locked: _can_report_match(request.user, tournament, locked))
    except PermissionError as exc:
        return _error(str(exc), status=403)
    except ValueError as exc:
        return _error(str(exc))
    return Response({'ok': True, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def finish(request, tournament_id):
    from django.db import transaction

    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    if tournament.status == Tournament.STATUS_FINISHED:
        return _error('이미 종료된 대회입니다.')
    with transaction.atomic():
        tournament.status = Tournament.STATUS_FINISHED
        tournament.save(update_fields=['status', 'updated_at'])
        lock_submitted_decks(tournament)
        tag_submitted_decks(tournament)
    return Response({'ok': True, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def publish_decks(request, tournament_id):
    """운영자: 끝난 대회의 제출 덱을 한 번에 공개한다(웹 publishDecksV2)."""
    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    try:
        count = publish_submitted_decks(tournament)
    except ValueError as exc:
        return _error(str(exc))
    return Response({'ok': True, 'published': count, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def submission_visibility(request, tournament_id, submission_id):
    """참가자: 끝난 대회에 낸 자기 덱의 공개 범위를 바꾼다. body: visibility."""
    submission = get_object_or_404(
        TournamentDeckSubmission.objects.select_related('deck', 'participant__tournament'),
        pk=submission_id, participant__tournament_id=tournament_id,
    )
    body = request.data if isinstance(request.data, dict) else {}
    try:
        set_submitted_deck_visibility(submission, request.user, str(body.get('visibility', '')))
    except PermissionError as exc:
        return _error(str(exc), status=403)
    except ValueError as exc:
        return _error(str(exc))
    return Response({'ok': True, 'tournament': overview_payload(_tournament(tournament_id), request)})


@api_view(['POST'])
def third_place(request, tournament_id):
    """운영자: 결승 라운드에 3·4위전을 더한다(웹 addThirdPlaceV2)."""
    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    try:
        match = add_third_place_match(tournament)
    except ValueError as exc:
        return _error(str(exc))
    warnings = [f'대전 세션을 만들지 못했습니다 {error}' for error in getattr(match, 'online_errors', None) or []]
    return Response({'ok': True, 'match_id': match.id, 'warnings': warnings, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def kick(request, tournament_id, participant_id):
    """운영자: 대회 시작 전에 참가자(노쇼 등)를 내보낸다(웹 kickParticipantV2)."""
    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    participant = get_object_or_404(
        TournamentParticipant.objects.select_related('user__data'), id=participant_id, tournament=tournament,
    )
    name = participant.name
    try:
        kick_participant(tournament, participant)
    except ValueError as exc:
        return _error(str(exc))
    return Response({'ok': True, 'name': name, 'tournament': overview_payload(tournament, request)})


@api_view(['POST'])
def watch(request, tournament_id, match_id):
    """운영자: 온라인 대회 테이블을 관전하는 대전 화면 주소(앱은 WebView로 연다). body.reveal=false면 카드 비공개."""
    from battlelog.tournament_online import can_reveal_cards, ensure_online_session, judge_watch_url

    tournament, denied = _operator_tournament(request, tournament_id)
    if denied:
        return denied
    if not tournament.is_online:
        return _error('온라인 대회만 관전할 수 있습니다.')
    match = get_object_or_404(
        TournamentMatch.objects.select_related('round', 'player1', 'player2', 'simulator_session'),
        id=match_id, round__tournament=tournament,
    )
    if match.is_bye:
        return _error('BYE 매치는 대전이 없습니다.')
    try:
        session = ensure_online_session(match)
    except ValueError as exc:
        return _error(f'대전 세션을 만들 수 없습니다: {exc}')
    if session is None:
        return _error('이 매치에는 대전 세션이 없습니다.')
    reveal = (request.data or {}).get('reveal', True) is not False if isinstance(request.data, dict) else True
    # 카드 공개 관전은 대회 생성자만. 다른 운영자는 카드 비공개 주소를 받는다.
    reveal = reveal and can_reveal_cards(request.user, tournament)
    return Response({'url': request.build_absolute_uri(judge_watch_url(session, reveal=reveal))})
