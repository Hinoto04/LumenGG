from collections import Counter
from io import BytesIO
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from battlelog.services import (
    battle_summary_for_match,
    get_or_create_tournament_session,
    serialize_tournament_battle_state,
)
from battlelog.tournament_online import (
    entry_url as online_entry_url, online_summary, sessions_without_document, simulator_battle_summary,
)
from common.language import get_language, translated_character_field, ui_text
from common.nicknames import name_q
from deck.models import Deck

from .forms import RoundStartForm, TournamentForm, TournamentJoinForm
from .models import (
    Tournament,
    TournamentDeckSubmission,
    TournamentMatch,
    TournamentParticipant,
    TournamentRound,
)
from .operations import report_match, save_entry, sudden_death_round
from .services import (
    set_match_result as _set_match_result,
    add_third_place_match,
    build_standings,
    complete_round_if_ready,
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


def _is_operator(user, tournament):
    return user.is_authenticated and (user == tournament.organizer or user.is_staff)


def participants_hidden(user, tournament):
    """접수 중에는 누가 어떤 덱으로 신청했는지 운영자만 본다. 첫 라운드가 시작되면 모두에게 공개한다."""
    return tournament.status == Tournament.STATUS_REGISTRATION and not _is_operator(user, tournament)


def visible_standings(standings, user, tournament):
    """``user``에게 보여 줄 순위표 줄. 참가자를 숨기는 동안에는 자기 줄만 남긴다."""
    if not participants_hidden(user, tournament):
        return standings
    return [row for row in standings if user.is_authenticated and row['participant'].user_id == user.id]


def _visible_tournament_q(user):
    if user.is_staff:
        return Q()

    visible_q = Q(visibility=Tournament.VISIBILITY_PUBLIC)
    if user.is_authenticated:
        visible_q.add(Q(organizer=user), Q.OR)
        visible_q.add(Q(participants__user=user), Q.OR)
    return visible_q


def _apply_visible_tournament_filter(queryset, user):
    if user.is_staff:
        return queryset
    return queryset.filter(_visible_tournament_q(user)).distinct()


def _normalize_join_code(value):
    return ''.join(str(value or '').split()).upper()


def _normalize_tournament_tag(value):
    return str(value or '').strip().lstrip('#')


def _tournament_has_tag(tournament, tag):
    target = _normalize_tournament_tag(tag).casefold()
    return any(existing_tag.casefold() == target for existing_tag in tournament.tag_list)


def _tournament_tag_summaries(queryset):
    counts = Counter()
    for tournament in queryset.exclude(tags=''):
        for tag in tournament.tag_list:
            counts[tag] += 1
    return [
        {'name': tag, 'count': count}
        for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _join_code_url(request, tournament):
    if not tournament.join_code:
        return ''
    return request.build_absolute_uri(
        reverse('tournament:joinCodeLink', kwargs={'code': tournament.join_code})
    )


def _delete_requires_superuser(tournament):
    return (
        tournament.status == Tournament.STATUS_FINISHED
        or tournament.rounds.count() >= 2
    )


def _can_delete_tournament(user, tournament):
    if not _is_operator(user, tournament):
        return False
    if _delete_requires_superuser(tournament):
        return user.is_superuser
    return True


def _can_report_match(user, tournament, match):
    if not user.is_authenticated or match.is_bye:
        return False
    if _is_operator(user, tournament):
        return True
    if tournament.is_online:
        # 온라인 대회는 대전 결과가 자동으로 들어간다. 바로잡는 것은 운영자만 한다.
        return False
    if match.status == TournamentMatch.STATUS_REPORTED:
        return False
    return match.player1.user_id == user.id or (match.player2 and match.player2.user_id == user.id)


def _submission_queryset():
    return TournamentDeckSubmission.objects.select_related('deck', 'deck__character').order_by('slot')


def _can_view_submitted_deck(user, tournament, deck):
    if deck.visibility in (deck.VISIBILITY_PUBLIC, deck.VISIBILITY_UNLISTED):
        return True
    if not user.is_authenticated:
        return False
    return user.is_staff or tournament.organizer_id == user.id or deck.author_id == user.id


def _visible_submission_q(user, tournament):
    if _is_operator(user, tournament):
        return Q()
    visible_q = Q(deck__visibility__in=[Deck.VISIBILITY_PUBLIC, Deck.VISIBILITY_UNLISTED])
    if user.is_authenticated:
        visible_q.add(Q(deck__author=user), Q.OR)
    return visible_q


def _attach_standing_submissions(tournament, standings, user):
    submissions_by_participant = {}
    submissions = _submission_queryset().filter(participant__tournament=tournament)
    for submission in submissions:
        submission.can_view = _can_view_submitted_deck(user, tournament, submission.deck)
        submissions_by_participant.setdefault(submission.participant_id, []).append(submission)

    for row in standings:
        participant_id = row['participant'].id
        row['deck_submissions'] = submissions_by_participant.get(participant_id, [])
        row['submitted_deck_count'] = len(row['deck_submissions'])


def _round_character_stats(tournament, user):
    result = []
    rounds = tournament.rounds.prefetch_related('matches').order_by('number')
    for round_obj in rounds:
        participant_ids = set()
        for match in round_obj.matches.all():
            participant_ids.add(match.player1_id)
            if match.player2_id:
                participant_ids.add(match.player2_id)
        stats = (
            TournamentDeckSubmission.objects.filter(participant_id__in=participant_ids)
            .filter(_visible_submission_q(user, tournament))
            .values('deck__character__name')
            .annotate(count=Count('id'), player_count=Count('participant', distinct=True))
            .order_by('-count', 'deck__character__name')
        )
        result.append({'round': round_obj, 'stats': list(stats)})
    return result


def _join_deck_slots(form, tournament):
    slots = []
    if not tournament.decklist_required_count:
        return slots

    for slot in range(1, tournament.decklist_required_count + 1):
        field_name = f'deck_{slot}'
        slots.append({
            'slot': slot,
            'field': form[field_name],
            'deck': (deck := form.selected_decks_by_slot.get(slot)),
            'is_copy': bool(deck) and deck.id in form.copy_sources,
        })
    return slots



def _read_match_result(post_data, match, prefix=''):
    try:
        player1_score = int(post_data.get(f'{prefix}player1_score') or 0)
        player2_score = int(post_data.get(f'{prefix}player2_score') or 0)
    except ValueError as exc:
        raise ValueError('점수는 숫자로 입력해주세요.') from exc

    _set_match_result(match, post_data.get(f'{prefix}winner', ''), player1_score, player2_score)


def _round_match_result_touched(post_data, match):
    prefix = f'match_{match.id}_'
    winner_value = str(post_data.get(f'{prefix}winner', '') or '').strip()
    raw_player1_score = str(post_data.get(f'{prefix}player1_score', '') or '').strip()
    raw_player2_score = str(post_data.get(f'{prefix}player2_score', '') or '').strip()

    if winner_value:
        return True
    if match.status == TournamentMatch.STATUS_REPORTED:
        return False

    try:
        player1_score = int(raw_player1_score or 0)
        player2_score = int(raw_player2_score or 0)
    except ValueError:
        return True
    return player1_score != 0 or player2_score != 0


def indexV2(req):
    page = req.GET.get('page', '1')
    status = req.GET.get('status', '')
    tournaments = Tournament.objects.select_related('organizer__data').annotate(
        participant_count=Count('participants', distinct=True),
        round_count=Count('rounds', distinct=True),
    )
    tournaments = _apply_visible_tournament_filter(tournaments, req.user)
    if status:
        tournaments = tournaments.filter(status=status)
    tournaments = tournaments.order_by('-event_date', '-created_at')
    paginator = Paginator(tournaments, 18)
    context = {
        'tournaments': paginator.get_page(page),
        'status': status,
        'status_choices': Tournament.STATUS_CHOICES,
    }
    return render(req, 'tournament/list_v2.html', context)


@login_required(login_url='common:login', redirect_field_name='next')
def createV2(req):
    if req.method == 'POST':
        form = TournamentForm(req.POST, language=get_language(req), user=req.user)
        if form.is_valid():
            tournament = form.save(commit=False)
            tournament.organizer = req.user
            tournament.save()
            messages.success(req, '대회를 생성했습니다.')
            return redirect('tournament:detail', id=tournament.id)
    else:
        form = TournamentForm(initial={'event_date': timezone.now()}, language=get_language(req), user=req.user)
    return render(req, 'tournament/create_v2.html', {'form': form})


@login_required(login_url='common:login', redirect_field_name='next')
def editV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()

    if req.method == 'POST':
        form = TournamentForm(req.POST, instance=tournament, language=get_language(req), user=req.user)
        if form.is_valid():
            form.save()
            from .services import revalidate_submissions
            errors = revalidate_submissions(tournament)
            if errors:
                messages.warning(req, '규정에 맞지 않는 제출 덱이 있습니다: ' + '; '.join(errors))
            messages.success(req, '대회 설정을 저장했습니다.')
            return redirect('tournament:detail', id=tournament.id)
    else:
        form = TournamentForm(instance=tournament, language=get_language(req), user=req.user)
    return render(req, 'tournament/edit_v2.html', {'form': form, 'tournament': tournament})


def joinCodeV2(req, code=''):
    if req.method == 'POST':
        code = req.POST.get('join_code', '')
    code = _normalize_join_code(code)

    if not code:
        messages.error(req, '참가 코드를 입력해주세요.')
        return redirect('tournament:index')

    tournament = (
        Tournament.objects.filter(
            visibility=Tournament.VISIBILITY_UNLISTED,
            join_code__iexact=code,
        )
        .order_by('-event_date', '-created_at')
        .first()
    )
    if not tournament:
        messages.error(req, '해당 참가 코드의 대회를 찾을 수 없습니다.')
        return redirect('tournament:index')

    detail_url = reverse('tournament:detail', kwargs={'id': tournament.id})
    return redirect(f'{detail_url}?{urlencode({"join_code": code})}')


@login_required(login_url='common:login', redirect_field_name='next')
def joinQrV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if tournament.visibility != Tournament.VISIBILITY_UNLISTED or not tournament.join_code:
        raise Http404()

    try:
        import qrcode
    except ImportError as exc:
        raise Http404('QR 코드 생성 라이브러리가 설치되어 있지 않습니다.') from exc

    image_buffer = BytesIO()
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(_join_code_url(req, tournament))
    qr.make(fit=True)
    image = qr.make_image(fill_color='#111111', back_color='#f4f1ea').convert('RGB')
    image.save(image_buffer, format='PNG')
    image_buffer.seek(0)

    response = HttpResponse(image_buffer.getvalue(), content_type='image/png')
    response['Content-Disposition'] = f'inline; filename="tournament-{tournament.id}-join-qr.png"'
    return response


def detailV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    is_operator = _is_operator(req.user, tournament)
    participant = None
    if req.user.is_authenticated:
        participant = (
            TournamentParticipant.objects.filter(tournament=tournament, user=req.user)
            .prefetch_related(Prefetch('deck_submissions', queryset=_submission_queryset()))
            .first()
        )

    standings = build_standings(tournament)
    participant_count = len(standings)
    standings = visible_standings(standings, req.user, tournament)
    _attach_standing_submissions(tournament, standings, req.user)
    rounds = list(tournament.rounds.prefetch_related(
        'matches',
        'matches__battle_session',
        Prefetch('matches__simulator_session', queryset=sessions_without_document()),
        'matches__battle_session__player1_character',
        'matches__battle_session__player2_character',
        'matches__player1',
        'matches__player1__user__data',
        'matches__player2',
        'matches__player2__user__data',
        'matches__winner',
    ).order_by('-number'))
    for round_obj in rounds:
        round_obj.can_report = False
        for match in round_obj.matches.all():
            match.can_report = (
                round_obj.status == TournamentRound.STATUS_RUNNING
                and _can_report_match(req.user, tournament, match)
            )
            match.can_open_battle = round_obj.status == TournamentRound.STATUS_RUNNING and not match.is_bye
            _attach_match_battle(tournament, match, req.user)
            round_obj.can_report = round_obj.can_report or match.can_report
    current_round = next((round_obj for round_obj in rounds if round_obj.status == TournamentRound.STATUS_RUNNING), None)
    elimination_winner = get_elimination_winner(tournament)
    elimination_started = any(round_obj.stage == TournamentRound.STAGE_ELIMINATION for round_obj in rounds)
    show_top_cut_line = (
        tournament.format == Tournament.FORMAT_HYBRID
        and tournament.top_cut_count > 0
        and not elimination_started
    )
    for rank, row in enumerate(standings, start=1):
        row['rank'] = rank
        row['in_top_cut'] = show_top_cut_line and rank <= tournament.top_cut_count
        row['is_cut_line'] = show_top_cut_line and rank == tournament.top_cut_count
    active_participant = participant and not participant.dropped
    join_form_disabled = (
        tournament.status != Tournament.STATUS_REGISTRATION
        or (not tournament.can_join and not active_participant)
    )
    join_initial = {'join_code': _normalize_join_code(req.GET.get('join_code', ''))}
    join_form = TournamentJoinForm(
        user=req.user,
        tournament=tournament,
        instance=participant,
        initial=join_initial,
        language=get_language(req),
    )
    round_form = RoundStartForm(tournament=tournament, language=get_language(req))

    character_stats = []
    round_character_stats = []
    show_decklists = tournament.require_decklist and (tournament.status == Tournament.STATUS_FINISHED or is_operator)
    show_deck_stats = tournament.status == Tournament.STATUS_FINISHED and tournament.require_decklist
    if show_deck_stats:
        character_stats = list(
            TournamentDeckSubmission.objects.filter(participant__tournament=tournament)
            .filter(_visible_submission_q(req.user, tournament))
            .values('deck__character__name')
            .annotate(count=Count('id'), player_count=Count('participant', distinct=True))
            .order_by('-count', 'deck__character__name')
        )
        round_character_stats = _round_character_stats(tournament, req.user)

    context = {
        'tournament': tournament,
        'participant': participant,
        'join_form_disabled': join_form_disabled,
        'join_form': join_form,
        'join_deck_slots': _join_deck_slots(join_form, tournament),
        'round_form': round_form,
        'standings': standings,
        'participant_count': participant_count,
        'participants_hidden': participants_hidden(req.user, tournament),
        'rounds': rounds,
        'current_round': current_round,
        'elimination_winner': elimination_winner,
        'is_operator': is_operator,
        # 대회 시작 전(첫 라운드 전)에만 운영자가 참가자를 내보낼 수 있다(노쇼 정리).
        'can_kick_participants': is_operator and tournament.status == Tournament.STATUS_REGISTRATION and not rounds,
        # 양쪽 카드가 보이는 저지 화면·카드 공개 관전은 대회 생성자만
        'can_reveal_cards': req.user.is_authenticated and req.user.id == tournament.organizer_id,
        'join_code_url': _join_code_url(req, tournament),
        'can_delete_tournament': _can_delete_tournament(req.user, tournament),
        'delete_requires_superuser': _delete_requires_superuser(tournament),
        'show_decklists': show_decklists,
        'show_deck_stats': show_deck_stats,
        'show_top_cut_line': show_top_cut_line,
        'character_stats': character_stats,
        'round_character_stats': round_character_stats,
        'now': timezone.now(),
    }
    if tournament.status == Tournament.STATUS_FINISHED:
        if is_operator:
            publishable, kept_private = submitted_deck_groups(tournament)
            context['publishable_deck_count'] = len(publishable)
            context['private_deck_count'] = len(kept_private)
        if participant:
            context['my_finished_submissions'] = [s for s in participant.deck_submissions.all() if s.deck.author_id == req.user.id]
            context['deck_visibility_choices'] = Deck.VISIBILITY_CHOICES
    if is_operator and tournament.status != Tournament.STATUS_FINISHED:
        final_round = next((r for r in rounds if r.stage == TournamentRound.STAGE_ELIMINATION), None)
        try:
            context['third_place_pair'] = third_place_pairing(tournament, final_round)
            context['can_add_third_place'] = True
        except ValueError:
            pass
    if is_operator and tournament.is_online:
        from battlelog.play_start import active_ai_decks

        context['ai_decks'] = list(active_ai_decks())
        context['ai_participants'] = list(tournament.participants.filter(ai_deck__isnull=False).select_related('ai_deck', 'user__data'))
    return render(req, 'tournament/detail_v2.html', context)


def _attach_match_battle(tournament, match, user):
    """매치 행에 계산기(오프라인) 또는 시뮬레이터(온라인) 진행 상황을 붙인다."""
    match.battle_summary = None
    match.online = None
    match.is_my_match = bool(
        user.is_authenticated and not match.is_bye
        and user.id in (match.player1.user_id, match.player2.user_id)
    )
    if match.is_bye:
        return
    if tournament.is_online:
        match.online = online_summary(match)
        # 끝난 매치도 세션이 남아 있으면 관전(리플레이 대신 마지막 화면)으로 볼 수 있다.
        match.can_open_battle = match.can_open_battle or bool(match.online and not match.online['expired'])
        return
    match.battle_summary = battle_summary_for_match(match)


def tableBoardV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    rounds = (
        tournament.rounds.prefetch_related(
            'matches',
            'matches__battle_session',
            Prefetch('matches__simulator_session', queryset=sessions_without_document()),
            'matches__battle_session__player1_character',
            'matches__battle_session__player2_character',
            'matches__player1',
            'matches__player1__user__data',
            'matches__player2',
            'matches__player2__user__data',
            'matches__winner',
        )
        .order_by('-number')
    )
    round_obj = next((round_item for round_item in rounds if round_item.status == TournamentRound.STATUS_RUNNING), None)
    if round_obj is None:
        round_obj = next(iter(rounds), None)

    if round_obj:
        for match in round_obj.matches.all():
            match.can_open_battle = round_obj.status == TournamentRound.STATUS_RUNNING and not match.is_bye
            _attach_match_battle(tournament, match, req.user)
            if match.online:
                # 보드는 온라인 대전도 계산기처럼 양쪽 HP를 보여 준다.
                match.battle_summary = simulator_battle_summary(match)

    return render(req, 'tournament/table_board_v2.html', {
        'tournament': tournament,
        'round': round_obj,
        'now': timezone.now(),
    })


def battleEntryV2(req, id, match_id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    match = get_object_or_404(
        TournamentMatch.objects.select_related(
            'round',
            'round__tournament',
            'round__tournament__organizer',
            'player1',
            'player1__user__data',
            'player1__deck',
            'player1__deck__character',
            'player2',
            'player2__user__data',
            'player2__deck',
            'player2__deck__character',
        ).prefetch_related('player1__deck_submissions__deck__character', 'player2__deck_submissions__deck__character'),
        id=match_id,
        round__tournament=tournament,
    )
    if match.is_bye:
        messages.error(req, 'BYE 매치는 계산기를 사용할 수 없습니다.')
        return redirect('tournament:detail', id=tournament.id)
    if tournament.is_online:
        try:
            url = online_entry_url(match, req.user)
        except ValueError as exc:
            messages.error(req, f'대전을 시작할 수 없습니다: {exc}')
            return redirect('tournament:detail', id=tournament.id)
        if not url:
            messages.info(req, '아직 대전이 시작되지 않았습니다.')
            return redirect('tournament:detail', id=tournament.id)
        return redirect(url)
    session = get_or_create_tournament_session(match, req.user)
    return redirect('battlelog:sessionDetail', view_token=session.view_token)


def battleStateV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    return JsonResponse(serialize_tournament_battle_state(tournament))


@login_required(login_url='common:login', redirect_field_name='next')
def deckSearchV2(req):
    query = req.GET.get('q', '').strip()
    query_is_id = query.isdigit()
    if len(query) < 2 and not query_is_id:
        return JsonResponse([], safe=False)

    visible_q = Q(author=req.user) | Q(visibility=Deck.VISIBILITY_PUBLIC)
    if query_is_id:
        from deck.services import hidden_tournament_copies

        visible_q.add(Q(id=int(query), visibility=Deck.VISIBILITY_UNLISTED) & ~Q(pk__in=hidden_tournament_copies(req.user)), Q.OR)

    search_q = Q(name__icontains=query) | name_q('author', 'icontains', query)
    if query_is_id:
        search_q.add(Q(id=int(query)), Q.OR)

    decks = (
        Deck.objects.filter(deleted=False)
        .filter(visible_q)
        .filter(search_q)
        .select_related('author__data', 'character')
        .order_by('-created')[:20]
    )
    language = get_language(req)
    data = [
        {
            'id': deck.id,
            'name': deck.name,
            'author': deck.author.nickname,
            'character': translated_character_field(deck.character, language, 'name'),
            'version': deck.version,
            'visibility': ui_text(deck.get_visibility_display(), language),
            'is_owner': deck.author_id == req.user.id,
        }
        for deck in decks
    ]
    return JsonResponse(data, safe=False)


def tagStatsV2(req):
    tag = _normalize_tournament_tag(req.GET.get('tag', ''))
    if not tag:
        messages.error(req, '통계를 확인할 대회 태그를 선택해주세요.')
        return redirect('tournament:index')
    return render(req, 'tournament/tag_stats_v2.html', tag_stats_context(req.user, tag))


def tag_stats_context(user, tag):
    """태그가 붙은 대회의 통계. 웹과 앱 API(mobile_api/encyclopedia.py)가 함께 쓴다."""
    visible_tournaments = _apply_visible_tournament_filter(
        Tournament.objects.select_related('organizer__data').order_by('-event_date', '-created_at'),
        user,
    )
    tagged_tournaments = [
        tournament
        for tournament in visible_tournaments
        if _tournament_has_tag(tournament, tag)
    ]
    tournament_ids = [tournament.id for tournament in tagged_tournaments]
    finished_tournament_ids = [
        tournament.id
        for tournament in tagged_tournaments
        if tournament.status == Tournament.STATUS_FINISHED
    ]

    status_counts = Counter(tournament.status for tournament in tagged_tournaments)
    status_stats = [
        {'label': label, 'count': status_counts.get(value, 0)}
        for value, label in Tournament.STATUS_CHOICES
    ]

    format_counts = Counter(tournament.format for tournament in tagged_tournaments)
    format_stats = [
        {'label': label, 'count': format_counts.get(value, 0)}
        for value, label in Tournament.FORMAT_CHOICES
    ]

    round_stage_labels = dict(TournamentRound.STAGE_CHOICES)
    round_stage_stats = [
        {
            'label': round_stage_labels.get(row['stage'], row['stage']),
            'count': row['count'],
        }
        for row in TournamentRound.objects.filter(tournament_id__in=tournament_ids)
        .values('stage')
        .annotate(count=Count('id'))
        .order_by('stage')
    ]

    character_stats = (
        TournamentDeckSubmission.objects.filter(participant__tournament_id__in=finished_tournament_ids)
        .values('deck__character__name', 'deck__character_id')
        .annotate(
            deck_count=Count('id'),
            player_count=Count('participant', distinct=True),
            tournament_count=Count('participant__tournament', distinct=True),
        )
        .order_by('-deck_count', 'deck__character__name')
    )

    context = {
        'tag': tag,
        'tournaments': tagged_tournaments,
        'status_stats': status_stats,
        'format_stats': format_stats,
        'round_stage_stats': round_stage_stats,
        'character_stats': character_stats,
        'summary': {
            'tournament_count': len(tagged_tournaments),
            'participant_count': TournamentParticipant.objects.filter(
                tournament_id__in=tournament_ids,
                dropped=False,
            ).count(),
            'round_count': TournamentRound.objects.filter(tournament_id__in=tournament_ids).count(),
            'reported_match_count': TournamentMatch.objects.filter(
                round__tournament_id__in=tournament_ids,
                status=TournamentMatch.STATUS_REPORTED,
            ).count(),
            'submitted_deck_count': TournamentDeckSubmission.objects.filter(
                participant__tournament_id__in=finished_tournament_ids,
            ).count(),
            'finished_tournament_count': len(finished_tournament_ids),
        },
        'tag_summaries': _tournament_tag_summaries(
            _apply_visible_tournament_filter(Tournament.objects.all(), user)
        )[:18],
    }
    return context


def statsV2(req):
    return render(req, 'tournament/stats_v2.html', stats_context(req.user))


def stats_context(user):
    """볼 수 있는 모든 대회의 통계. 웹과 앱 API(mobile_api/encyclopedia.py)가 함께 쓴다."""
    visible_tournaments = _apply_visible_tournament_filter(
        Tournament.objects.select_related('organizer__data').order_by('-event_date', '-created_at'),
        user,
    )
    visible_tournament_ids = list(visible_tournaments.values_list('id', flat=True))
    finished_tournament_ids = list(
        visible_tournaments.filter(status=Tournament.STATUS_FINISHED).values_list('id', flat=True)
    )

    status_counts = Counter(visible_tournaments.values_list('status', flat=True))
    status_stats = [
        {'label': label, 'count': status_counts.get(value, 0)}
        for value, label in Tournament.STATUS_CHOICES
    ]

    format_counts = Counter(visible_tournaments.values_list('format', flat=True))
    format_stats = [
        {'label': label, 'count': format_counts.get(value, 0)}
        for value, label in Tournament.FORMAT_CHOICES
    ]

    tag_summaries = _tournament_tag_summaries(visible_tournaments)
    popular_tags = tag_summaries[:24]

    character_stats = (
        TournamentDeckSubmission.objects.filter(participant__tournament_id__in=finished_tournament_ids)
        .values('deck__character__name', 'deck__character_id')
        .annotate(
            deck_count=Count('id'),
            player_count=Count('participant', distinct=True),
            tournament_count=Count('participant__tournament', distinct=True),
        )
        .order_by('-deck_count', 'deck__character__name')[:24]
    )

    context = {
        'summary': {
            'tournament_count': len(visible_tournament_ids),
            'finished_tournament_count': len(finished_tournament_ids),
            'participant_count': TournamentParticipant.objects.filter(
                tournament_id__in=visible_tournament_ids,
                dropped=False,
            ).count(),
            'round_count': TournamentRound.objects.filter(tournament_id__in=visible_tournament_ids).count(),
            'reported_match_count': TournamentMatch.objects.filter(
                round__tournament_id__in=visible_tournament_ids,
                status=TournamentMatch.STATUS_REPORTED,
            ).count(),
            'submitted_deck_count': TournamentDeckSubmission.objects.filter(
                participant__tournament_id__in=finished_tournament_ids,
            ).count(),
        },
        'status_stats': status_stats,
        'format_stats': format_stats,
        'popular_tags': popular_tags,
        'character_stats': character_stats,
    }
    return context


@login_required(login_url='common:login', redirect_field_name='next')
def joinV2(req, id):
    tournament = get_object_or_404(Tournament, id=id)
    participant = TournamentParticipant.objects.filter(tournament=tournament, user=req.user).first()
    active_participant = participant and not participant.dropped
    if tournament.status != Tournament.STATUS_REGISTRATION:
        messages.error(req, '참가 접수 중인 대회만 참가 정보를 수정할 수 있습니다.')
        return redirect('tournament:detail', id=tournament.id)
    if not tournament.can_join and not active_participant:
        messages.error(req, '현재 참가할 수 없는 대회입니다.')
        return redirect('tournament:detail', id=tournament.id)

    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)

    form = TournamentJoinForm(req.POST, user=req.user, tournament=tournament, instance=participant, language=get_language(req))
    if form.is_valid():
        _entry, copied_count, _external_count = save_entry(form, tournament, req.user, publish_notice=req.POST.get('deck_publish_notice') == '1')
        messages.success(req, '참가 정보를 저장했습니다.')
        if copied_count:
            messages.info(req, ui_text('대회용 덱 복사본 {count}개를 만들어 제출했습니다. 대회 시작 전에 덱을 고치려면 원본이 아니라 복사본을 수정해주세요.', get_language(req)).format(count=copied_count))
    else:
        messages.error(req, '참가 정보를 확인해주세요.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def dropV2(req, id):
    tournament = get_object_or_404(Tournament, id=id)
    participant = get_object_or_404(TournamentParticipant, tournament=tournament, user=req.user)
    if req.method == 'POST':
        if tournament.status != Tournament.STATUS_REGISTRATION:
            messages.error(req, '대회 시작 후에는 참가를 취소할 수 없습니다.')
            return redirect('tournament:detail', id=tournament.id)
        participant.dropped = True
        participant.save(update_fields=['dropped'])
        messages.success(req, '대회 참가를 취소했습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def kickParticipantV2(req, id, participant_id):
    """운영자: 대회 시작 전에 참가자(노쇼 등)를 내보낸다."""
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    participant = get_object_or_404(
        TournamentParticipant.objects.select_related('user__data'), id=participant_id, tournament=tournament,
    )
    name = participant.name
    try:
        kick_participant(tournament, participant)
    except ValueError as exc:
        messages.error(req, str(exc))
    else:
        messages.success(req, f'{name}을(를) 대회에서 내보냈습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def startRoundV2(req, id):
    tournament = get_object_or_404(Tournament, id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)

    form = RoundStartForm(req.POST, tournament=tournament, language=get_language(req))
    if form.is_valid():
        try:
            round_obj = create_round(
                tournament=tournament,
                stage=form.cleaned_data['stage'],
                duration_minutes=form.cleaned_data['duration_minutes'],
                set_count=form.cleaned_data['set_count'],
                win_points=form.cleaned_data['win_points'],
                draw_points=form.cleaned_data['draw_points'],
                loss_points=form.cleaned_data['loss_points'],
            )
            messages.success(req, '라운드를 시작했습니다.')
            for error in getattr(round_obj, 'online_errors', None) or []:
                messages.warning(req, f'대전 세션을 만들지 못했습니다 {error}')
        except ValueError as exc:
            messages.error(req, str(exc))
    else:
        messages.error(req, '라운드 시작 설정을 확인해주세요.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def startRoundSuddenDeathV2(req, id, round_id):
    tournament = get_object_or_404(Tournament, id=id)
    round_obj = get_object_or_404(TournamentRound, id=round_id, tournament=tournament)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    try:
        result = sudden_death_round(tournament, round_obj, req.user)
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect('tournament:detail', id=tournament.id)
    converted = result['converted']
    if tournament.is_online:
        if converted:
            messages.success(req, f'테이블 {", ".join(converted)}을(를) 서든 데스로 전환했습니다.')
        for message in result['skipped']:
            messages.info(req, message)
        if not converted and not result['skipped']:
            messages.info(req, '서든 데스로 전환할 미종료 테이블이 없습니다.')
    elif converted:
        messages.success(req, f'미종료 테이블 {len(converted)}개를 서든 데스로 전환했습니다.')
    elif result['already']:
        messages.info(req, '모든 미종료 테이블이 이미 서든 데스 상태입니다.')
    else:
        messages.info(req, '서든 데스로 전환할 미종료 테이블이 없습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def reportMatchV2(req, id, match_id):
    tournament = get_object_or_404(Tournament, id=id)
    match = get_object_or_404(
        TournamentMatch.objects.select_related('round', 'player1', 'player1__user__data', 'player2', 'player2__user__data'),
        id=match_id,
        round__tournament=tournament,
    )
    if not _can_report_match(req.user, tournament, match):
        raise PermissionDenied()
    if match.round.status != TournamentRound.STATUS_RUNNING:
        messages.error(req, '이미 종료된 라운드는 결과를 수정할 수 없습니다.')
        return redirect('tournament:detail', id=tournament.id)
    if req.method != 'POST' or match.is_bye:
        return redirect('tournament:detail', id=tournament.id)

    try:
        player1_score = int(req.POST.get('player1_score') or 0)
        player2_score = int(req.POST.get('player2_score') or 0)
    except ValueError:
        messages.error(req, '점수는 숫자로 입력해주세요.')
        return redirect('tournament:detail', id=tournament.id)
    try:
        report_match(
            match, req.user, req.POST.get('winner', ''), player1_score, player2_score,
            can_report=lambda locked: _can_report_match(req.user, tournament, locked),
        )
    except PermissionError:
        raise PermissionDenied()
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect('tournament:detail', id=tournament.id)
    messages.success(req, '매치 결과를 저장했습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def reportRoundV2(req, id, round_id):
    tournament = get_object_or_404(Tournament, id=id)
    round_obj = get_object_or_404(TournamentRound, id=round_id, tournament=tournament)
    if round_obj.status != TournamentRound.STATUS_RUNNING:
        messages.error(req, '이미 종료된 라운드는 결과를 수정할 수 없습니다.')
        return redirect('tournament:detail', id=tournament.id)
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)

    posted_match_ids = {
        int(match_id)
        for match_id in req.POST.getlist('match_ids')
        if match_id.isdigit()
    }
    matches = list(
        TournamentMatch.objects.select_related('round', 'player1', 'player1__user__data', 'player2', 'player2__user__data')
        .filter(round=round_obj, id__in=posted_match_ids)
        .order_by('table_no')
    )
    matches = [
        match
        for match in matches
        if _can_report_match(req.user, tournament, match) and _round_match_result_touched(req.POST, match)
    ]

    if not matches:
        messages.error(req, '저장할 수 있는 매치 결과가 없습니다.')
        return redirect('tournament:detail', id=tournament.id)

    reported_at = timezone.now()
    try:
        for match in matches:
            prefix = f'match_{match.id}_'
            try:
                _read_match_result(req.POST, match, prefix)
            except ValueError as exc:
                player2_name = match.player2.name if match.player2 else 'BYE'
                raise ValueError(f'{match.table_label} {match.player1.name} vs {player2_name}: {exc}') from exc
            match.status = TournamentMatch.STATUS_REPORTED
            match.reported_at = reported_at
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect('tournament:detail', id=tournament.id)

    with transaction.atomic():
        for match in matches:
            match.save(update_fields=['player1_score', 'player2_score', 'is_draw', 'winner', 'status', 'reported_at'])
        complete_round_if_ready(round_obj)

    messages.success(req, f'{round_obj.number}라운드 결과 {len(matches)}건을 저장했습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def addThirdPlaceV2(req, id):
    tournament = get_object_or_404(Tournament, id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    try:
        match = add_third_place_match(tournament)
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect('tournament:detail', id=tournament.id)
    messages.success(req, f'3·4위전을 만들었습니다: {match.player1.name} vs {match.player2.name}')
    for error in getattr(match, 'online_errors', None) or []:
        messages.error(req, f'온라인 대전을 만들지 못했습니다: {error}')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def finishV2(req, id):
    tournament = get_object_or_404(Tournament, id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    # 이미 끝난 대회를 다시 종료하면 그사이 바꾼 덱 공개 범위가 되돌아간다.
    if req.method == 'POST' and tournament.status != Tournament.STATUS_FINISHED:
        with transaction.atomic():
            tournament.status = Tournament.STATUS_FINISHED
            tournament.save(update_fields=['status', 'updated_at'])
            lock_submitted_decks(tournament)
            tag_submitted_decks(tournament)
        messages.success(req, '대회를 종료했습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def publishDecksV2(req, id):
    """운영자: 끝난 대회의 제출 덱을 한 번에 공개한다."""
    tournament = get_object_or_404(Tournament, id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method == 'POST':
        try:
            count = publish_submitted_decks(tournament)
        except ValueError as exc:
            messages.error(req, str(exc))
        else:
            messages.success(req, f'제출 덱 {count}개를 공개했습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def submissionVisibilityV2(req, id, submission_id):
    """참가자: 끝난 대회에 낸 자기 덱의 공개 범위를 바꾼다."""
    submission = get_object_or_404(
        TournamentDeckSubmission.objects.select_related('deck', 'participant__tournament'),
        pk=submission_id, participant__tournament_id=id,
    )
    if req.method == 'POST':
        try:
            set_submitted_deck_visibility(submission, req.user, req.POST.get('visibility', ''))
        except PermissionError as exc:
            raise PermissionDenied() from exc
        except ValueError as exc:
            messages.error(req, str(exc))
        else:
            messages.success(req, '제출 덱의 공개 범위를 바꿨습니다.')
    return redirect('tournament:detail', id=id)


@login_required(login_url='common:login', redirect_field_name='next')
def deleteV2(req, id):
    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    if not _can_delete_tournament(req.user, tournament):
        messages.error(req, '종료되었거나 2라운드 이상 진행된 대회는 슈퍼유저만 삭제할 수 있습니다.')
        return redirect('tournament:detail', id=tournament.id)

    tournament_name = tournament.name
    from .ai_entries import AI_USERNAME_PREFIX
    ai_user_ids = list(tournament.participants.filter(ai_deck__isnull=False, user__username__startswith=AI_USERNAME_PREFIX, user__is_active=False).values_list('user_id', flat=True))
    with transaction.atomic():
        tournament.delete()
        # AI 참가자 전용 계정도 지운다(tournament/ai_entries.py).
        User.objects.filter(id__in=ai_user_ids).delete()
    messages.success(req, f'{tournament_name} 대회를 삭제했습니다.')
    return redirect('tournament:index')


@login_required(login_url='common:login', redirect_field_name='next')
def addAIParticipantsV2(req, id):
    """운영자가 온라인 대회에 AI 참가자를 넣는다(대회 기능 시험용, tournament/ai_entries.py)."""
    from battlelog.play_start import active_ai_decks

    from .ai_entries import AIEntryError, add_ai_participants

    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data', 'regulation_version'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    ai_deck_id = req.POST.get('ai_deck', '')
    ai_deck = active_ai_decks().filter(id=int(ai_deck_id)).first() if ai_deck_id.isdigit() else None
    if ai_deck is None:
        messages.error(req, 'AI 덱을 선택해주세요.')
        return redirect('tournament:detail', id=tournament.id)
    try:
        created = add_ai_participants(tournament, ai_deck, req.POST.get('count', 1), req.POST.get('display_name', ''))
    except AIEntryError as exc:
        messages.error(req, str(exc))
    else:
        messages.success(req, f'AI 참가자 {len(created)}명을 넣었습니다.')
    return redirect('tournament:detail', id=tournament.id)


@login_required(login_url='common:login', redirect_field_name='next')
def removeAIParticipantV2(req, id, participant_id):
    from .ai_entries import AIEntryError, remove_ai_participant

    tournament = get_object_or_404(Tournament.objects.select_related('organizer__data'), id=id)
    if not _is_operator(req.user, tournament):
        raise PermissionDenied()
    if req.method != 'POST':
        return redirect('tournament:detail', id=tournament.id)
    participant = get_object_or_404(TournamentParticipant.objects.select_related('user__data'), id=participant_id, tournament=tournament)
    try:
        remove_ai_participant(tournament, participant)
    except AIEntryError as exc:
        messages.error(req, str(exc))
    else:
        messages.success(req, f'{participant.name}을(를) 뺐습니다.')
    return redirect('tournament:detail', id=tournament.id)
