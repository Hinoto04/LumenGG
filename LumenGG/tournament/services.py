import copy
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from deck.models import CardInDeck, Deck

from .models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound


SWISS_REMATCH_PENALTY = 1_000_000_000
SWISS_REPEAT_BYE_PENALTY = 1_200_000_000
SWISS_EXACT_PAIRING_LIMIT = 20
SWISS_SEARCH_STATE_LIMIT = 120_000
SWISS_GREEDY_CANDIDATE_LIMIT = 8


class SwissPairingSearchLimit(Exception):
    pass


def _split_tag_text(value):
    return [
        tag.strip().lstrip('#')
        for tag in str(value or '').replace(',', '/').split('/')
        if tag.strip().lstrip('#')
    ]


def _append_tag_text(value, tag, max_length=255):
    normalized_tag = str(tag or '').strip().lstrip('#')
    if not normalized_tag:
        return value or ''

    tags = _split_tag_text(value)
    existing_tags = {existing_tag.casefold() for existing_tag in tags}
    if normalized_tag.casefold() not in existing_tags:
        tags.append(normalized_tag)
        # 칸을 넘치면 대회 태그를 남기고 원래 있던 태그를 뒤에서부터 뺀다.
        while len('/'.join(tags)) > max_length and len(tags) > 1:
            tags.pop(-2)
    return '/'.join(tags)


def tournament_deck_tags(tournament):
    """대회에 제출한 덱에 붙이는 태그: 대회 이름과 대회에 설정한 태그."""
    return [tournament.name.replace('/', ' ').replace(',', ' '), *tournament.tag_list]


def _with_tournament_tags(value, tournament):
    # 이름이 마지막에 들어가야 칸이 모자라도 남는다.
    for tag in reversed(tournament_deck_tags(tournament)):
        value = _append_tag_text(value, tag)
    return value


def _without_tournament_tags(value, tournament):
    removed = {tag.casefold() for tag in tournament_deck_tags(tournament)}
    return '/'.join(tag for tag in _split_tag_text(value) if tag.casefold() not in removed)


def copy_deck_for_tournament_submission(deck, user, tournament):
    """제출용 복사본을 만든다. 원본은 대회와 상관없이 계속 고칠 수 있고, 대회가 시작되면 복사본만 잠긴다."""
    own = deck.author_id == user.id
    name = f'[{tournament.name}] {deck.name}' if own else f'[{tournament.name}] 참가용 from {deck.author.nickname}'
    # 대회가 끝나기 전에 공개 덱 목록에서 제출 덱이 보이지 않게 한다(종료하면 tag_submitted_decks가 되돌린다).
    private = own and (deck.private or deck.visibility == Deck.VISIBILITY_PRIVATE)
    copied_deck = Deck.objects.create(
        name=name[:255],
        author=user,
        character=deck.character,
        version=deck.version,
        keyword=_with_tournament_tags(deck.keyword, tournament),
        description=deck.description,
        visibility=Deck.VISIBILITY_PRIVATE if private else Deck.VISIBILITY_UNLISTED,
        tags=_with_tournament_tags(deck.tags, tournament),
        tournament_copy=True,
    )
    CardInDeck.objects.bulk_create([
        CardInDeck(
            deck=copied_deck,
            card_id=card_in_deck.card_id,
            count=card_in_deck.count,
            hand=card_in_deck.hand,
            side=card_in_deck.side,
        )
        for card_in_deck in CardInDeck.objects.filter(deck=deck)
    ])
    from deck.extensions import copy_extensions
    copy_extensions(deck, copied_deck)
    return copied_deck


def copy_uncopied_submissions(tournament):
    """복사본이 아닌 제출 덱을 복사본으로 바꾼다(타인의 덱, 그리고 제출 때 복사하지 않던 때에 낸 자기 덱).

    자기 덱은 대회를 시작할 때만 바꾼다. 이미 시작한 대회의 제출 덱은 그대로 둔다.
    """
    copied_count = 0
    # AI 참가자(tournament/ai_entries.py)의 덱은 AI 덱 원본 그대로 쓴다. 복사·잠금·태그를 하지 않는다.
    submissions = TournamentDeckSubmission.objects.filter(participant__tournament=tournament, participant__ai_deck__isnull=True).select_related(
        'participant',
        'participant__tournament',
        'participant__user',
        'deck',
        'deck__author',
        'deck__character',
    )
    starting = tournament.status == Tournament.STATUS_REGISTRATION
    for submission in submissions:
        if submission.deck.author_id == submission.participant.user_id and (submission.is_copy or not starting):
            continue
        original_deck = submission.deck
        copied_deck = copy_deck_for_tournament_submission(
            original_deck,
            submission.participant.user,
            tournament,
        )
        submission.deck = copied_deck
        submission.source_deck = original_deck
        submission.save(update_fields=['deck', 'source_deck'])
        if submission.participant.deck_id == original_deck.pk:
            submission.participant.deck = copied_deck
            submission.participant.save(update_fields=['deck'])
        copied_count += 1
    return copied_count


def release_replaced_copy(deck, tournament):
    """다른 덱으로 바꿔 내서 쓰지 않게 된 복사본. 고친 내용이 있을 수 있어 지우지 않고, 대회 태그를 떼고 비공개로 둔다."""
    if TournamentDeckSubmission.objects.filter(deck=deck).exists():
        return
    deck.keyword = _without_tournament_tags(deck.keyword, tournament)
    deck.tags = _without_tournament_tags(deck.tags, tournament)
    if deck.visibility == Deck.VISIBILITY_UNLISTED:
        # 제출 기록이 없어져도 번호로 열어 어떤 덱을 준비했는지 볼 수 없게 한다.
        deck.visibility = Deck.VISIBILITY_PRIVATE
    deck.save(update_fields=['keyword', 'tags', 'visibility'])


def submitted_deck_errors(deck, tournament, slot, *, snapshot=None):
    """제출 덱이 대회 규정(온라인 대회의 첫 덱은 자동 판정 지원 카드까지)에 맞지 않는 까닭."""
    from deck.validation import snapshot_deck, validate

    errors = []
    if tournament.regulation_version_id or deck.schema_version >= 2:
        report = validate(snapshot or snapshot_deck(deck, tournament.regulation_version))
        errors = [issue['message'] for issue in report['issues'] if issue['severity'] == 'error']
    if tournament.is_online and slot == 1:
        # 온라인 대전은 첫 번째 제출 덱으로 자동 판정 시뮬레이터에서 겨룬다.
        from battlelog.automatic_services import automatic_mode_release
        from deck.game_validation import unreleased_card_message, unreleased_cards

        release = automatic_mode_release()
        missing = unreleased_cards(deck, release.snapshot) if release else None
        if missing:
            errors.append(unreleased_card_message(missing))
    return errors


def refresh_submissions_of(deck):
    """접수 중인 대회에 낸 덱을 고쳤을 때 제출 기록도 지금 구성으로 바꾼다. 규정에 맞지 않으면 저장을 막는다."""
    from deck.validation import snapshot_deck

    submissions = TournamentDeckSubmission.objects.filter(
        deck=deck, participant__tournament__status=Tournament.STATUS_REGISTRATION, participant__ai_deck__isnull=True,
    ).select_related('participant__tournament__regulation_version')
    for submission in submissions:
        tournament = submission.participant.tournament
        snapshot = snapshot_deck(deck, tournament.regulation_version)
        errors = [] if submission.participant.dropped else submitted_deck_errors(deck, tournament, submission.slot, snapshot=snapshot)
        if errors:
            raise ValidationError(f'"{tournament.name}" 대회에 제출한 덱이라 대회 규정에 맞아야 저장할 수 있습니다: ' + '; '.join(errors))
        submission.snapshot = snapshot
        submission.validation = {}
        submission.save(update_fields=['snapshot', 'validation', 'submitted_at'])


def lock_submitted_decks(tournament):
    copy_uncopied_submissions(tournament)
    Deck.objects.filter(
        tournament_submissions__participant__tournament=tournament,
        tournament_submissions__participant__ai_deck__isnull=True,
    ).distinct().update(locked=True)


def tag_submitted_decks(tournament):
    submissions = TournamentDeckSubmission.objects.filter(
        participant__tournament=tournament, participant__ai_deck__isnull=True,
    ).select_related('deck', 'source_deck')
    for submission in submissions:
        deck, source = submission.deck, submission.source_deck
        update_fields = []
        for name in ('keyword', 'tags'):
            value = _with_tournament_tags(getattr(deck, name), tournament)
            if value != getattr(deck, name):
                setattr(deck, name, value)
                update_fields.append(name)
        if not deck.locked:
            deck.locked = True
            update_fields.append('locked')
        # 공개 덱을 냈다면 대회가 끝난 뒤에는 복사본도 공개한다.
        if (
            source and source.author_id == deck.author_id and deck.visibility == Deck.VISIBILITY_UNLISTED
            and source.visibility == Deck.VISIBILITY_PUBLIC and not source.private and not source.deleted
        ):
            deck.visibility = Deck.VISIBILITY_PUBLIC
            update_fields.append('visibility')
        if update_fields:
            deck.save(update_fields=update_fields)


def submitted_deck_groups(tournament):
    """아직 공개하지 않은 제출 덱(대회용 복사본)을 (공개할 수 있는 번호, 비공개로 남는 번호)로 나눈다.

    비공개 덱은 공개될 수 있다는 안내를 보고 낸 것만 공개할 수 있다.
    원본을 그대로 낸 예전 기록과 참가를 취소한 사람, AI 참가자의 덱은 뺀다.
    """
    rows = TournamentDeckSubmission.objects.filter(
        participant__tournament=tournament, participant__dropped=False, participant__ai_deck__isnull=True,
        deck__tournament_copy=True, deck__deleted=False,
    ).exclude(deck__visibility=Deck.VISIBILITY_PUBLIC).values_list('deck_id', 'deck__visibility', 'publish_notice')
    publishable, kept = [], []
    for deck_id, visibility, notice in rows:
        (publishable if visibility == Deck.VISIBILITY_UNLISTED or notice else kept).append(deck_id)
    return publishable, kept


def publish_submitted_decks(tournament):
    """끝난 대회의 제출 덱을 덱 목록에 공개하고 그 수를 돌려준다."""
    if tournament.status != Tournament.STATUS_FINISHED:
        raise ValueError('대회가 끝난 뒤에 제출 덱을 공개할 수 있습니다.')
    publishable, _kept = submitted_deck_groups(tournament)
    return Deck.objects.filter(pk__in=publishable).update(visibility=Deck.VISIBILITY_PUBLIC, private=False)


def set_submitted_deck_visibility(submission, user, visibility):
    """끝난 대회에 낸 자기 덱의 공개 범위를 바꾼다. 제출 덱은 잠겨 있어 덱 수정 화면에서는 바꿀 수 없다."""
    deck = submission.deck
    if submission.participant.user_id != user.id or deck.author_id != user.id:
        raise PermissionError('자기가 제출한 덱만 공개 범위를 바꿀 수 있습니다.')
    if submission.participant.tournament.status != Tournament.STATUS_FINISHED:
        raise ValueError('대회가 끝난 뒤에 공개 범위를 바꿀 수 있습니다.')
    if visibility not in dict(Deck.VISIBILITY_CHOICES):
        raise ValueError('공개 범위가 올바르지 않습니다.')
    deck.visibility = visibility
    deck.save(update_fields=['visibility'])


def get_reported_matches(tournament):
    return list(
        TournamentMatch.objects.filter(
            round__tournament=tournament,
            status=TournamentMatch.STATUS_REPORTED,
        ).select_related('player1', 'player2', 'winner', 'round')
    )


def build_standings(tournament):
    participants = list(
        TournamentParticipant.objects.filter(tournament=tournament, dropped=False)
        .select_related('user__data', 'deck', 'deck__character')
    )
    rows = {
        participant.id: {
            'participant': participant,
            'points': 0,
            'wins': 0,
            'draws': 0,
            'losses': 0,
            'byes': 0,
            'matches': 0,
            'opponent_ids': set(),
        }
        for participant in participants
    }

    for match in get_reported_matches(tournament):
        if match.player1_id not in rows:
            continue
        win_points = match.round.win_points
        draw_points = match.round.draw_points
        loss_points = match.round.loss_points
        if match.player2_id is None:
            rows[match.player1_id]['points'] += win_points
            rows[match.player1_id]['byes'] += 1
            continue

        if match.player2_id not in rows:
            continue

        rows[match.player1_id]['matches'] += 1
        rows[match.player2_id]['matches'] += 1
        rows[match.player1_id]['opponent_ids'].add(match.player2_id)
        rows[match.player2_id]['opponent_ids'].add(match.player1_id)

        if match.is_draw:
            rows[match.player1_id]['points'] += draw_points
            rows[match.player2_id]['points'] += draw_points
            rows[match.player1_id]['draws'] += 1
            rows[match.player2_id]['draws'] += 1
        elif match.winner_id == match.player1_id:
            rows[match.player1_id]['points'] += win_points
            rows[match.player2_id]['points'] += loss_points
            rows[match.player1_id]['wins'] += 1
            rows[match.player2_id]['losses'] += 1
        elif match.winner_id == match.player2_id:
            rows[match.player2_id]['points'] += win_points
            rows[match.player1_id]['points'] += loss_points
            rows[match.player2_id]['wins'] += 1
            rows[match.player1_id]['losses'] += 1

    for row in rows.values():
        if row['matches']:
            row['match_win_percentage'] = (row['wins'] + (row['draws'] * 0.5)) / row['matches']
        else:
            row['match_win_percentage'] = 0

    for row in rows.values():
        opponent_rows = [
            rows[opponent_id]
            for opponent_id in row['opponent_ids']
            if opponent_id in rows
        ]
        row['buchholz'] = sum(opponent_row['points'] for opponent_row in opponent_rows)
        if opponent_rows:
            row['owm_percentage'] = (
                sum(opponent_row['match_win_percentage'] for opponent_row in opponent_rows)
                / len(opponent_rows)
            )
        else:
            row['owm_percentage'] = 0
        if tournament.tiebreaker == Tournament.TIEBREAKER_OWM:
            row['tiebreaker_score'] = row['owm_percentage']
            row['tiebreaker_display'] = f'{row["owm_percentage"] * 100:.1f}%'
        else:
            row['tiebreaker_score'] = row['buchholz']
            row['tiebreaker_display'] = str(row['buchholz'])

    standings = list(rows.values())
    standings.sort(
        key=lambda row: (
            -row['points'],
            -row['tiebreaker_score'],
            -row['wins'],
            row['participant'].seed or 9999,
            row['participant'].joined_at,
        )
    )
    return standings


def has_open_round(tournament):
    return TournamentRound.objects.filter(
        tournament=tournament,
        status=TournamentRound.STATUS_RUNNING,
    ).exists()


def _next_round_number(tournament):
    latest_round = tournament.rounds.order_by('-number').first()
    return latest_round.number + 1 if latest_round else 1


def _create_bye(round_obj, table_no, participant):
    return TournamentMatch.objects.create(
        round=round_obj,
        table_no=table_no,
        bracket=getattr(participant, '_tournament_next_bracket', TournamentMatch.BRACKET_NONE),
        player1=participant,
        winner=participant,
        status=TournamentMatch.STATUS_REPORTED,
        reported_at=timezone.now(),
    )


def _elimination_rounds(tournament):
    return tournament.rounds.filter(stage=TournamentRound.STAGE_ELIMINATION)


def _initial_elimination_players(tournament):
    matched_player_ids = []
    seen_ids = set()
    elimination_matches = TournamentMatch.objects.filter(
        round__tournament=tournament,
        round__stage=TournamentRound.STAGE_ELIMINATION,
    ).order_by('round__number', 'table_no')
    for match in elimination_matches:
        for participant_id in [match.player1_id, match.player2_id]:
            if participant_id and participant_id not in seen_ids:
                matched_player_ids.append(participant_id)
                seen_ids.add(participant_id)

    if matched_player_ids:
        participants_by_id = TournamentParticipant.objects.select_related('user__data', 'deck', 'deck__character').in_bulk(matched_player_ids)
        return [
            participants_by_id[participant_id]
            for participant_id in matched_player_ids
            if participant_id in participants_by_id
        ]

    players = [row['participant'] for row in build_standings(tournament)]
    if tournament.format == Tournament.FORMAT_HYBRID and tournament.top_cut_count:
        players = players[:tournament.top_cut_count]
    return players


def _elimination_loss_map(tournament):
    losses = {}
    matches = TournamentMatch.objects.filter(
        round__tournament=tournament,
        round__stage=TournamentRound.STAGE_ELIMINATION,
        status=TournamentMatch.STATUS_REPORTED,
    )
    for match in matches:
        if not match.player2_id or not match.winner_id:
            continue
        if match.winner_id == match.player1_id:
            loser_id = match.player2_id
        elif match.winner_id == match.player2_id:
            loser_id = match.player1_id
        else:
            continue
        losses[loser_id] = losses.get(loser_id, 0) + 1
    return losses


def _main_matches(round_obj):
    """3·4위전을 뺀 라운드 매치. 우승자 판정과 다음 라운드 대진은 이 매치들로만 정한다."""
    return round_obj.matches.exclude(bracket=TournamentMatch.BRACKET_THIRD_PLACE)


def get_elimination_winner(tournament):
    elimination_rounds = _elimination_rounds(tournament)
    if not elimination_rounds.exists():
        return None

    if tournament.elimination_mode == Tournament.ELIMINATION_DOUBLE:
        if elimination_rounds.filter(status=TournamentRound.STATUS_RUNNING).exists():
            return None
        losses = _elimination_loss_map(tournament)
        active_players = [
            participant
            for participant in _initial_elimination_players(tournament)
            if losses.get(participant.id, 0) < 2
        ]
        return active_players[0] if len(active_players) == 1 else None

    # 결승과 같은 라운드의 3·4위전이 아직 진행 중이어도 결승이 끝났으면 우승자가 정해진다.
    latest_round = elimination_rounds.order_by('-number').first()
    if not latest_round or _main_matches(latest_round).filter(status=TournamentMatch.STATUS_PENDING).exists():
        return None
    winners = [
        match.winner
        for match in _main_matches(latest_round).select_related('winner').order_by('table_no')
        if match.winner_id
    ]
    return winners[0] if len(winners) == 1 else None


def _match_loser(match):
    if not match.player2_id or not match.winner_id:
        return None
    if match.winner_id == match.player1_id:
        return match.player2
    if match.winner_id == match.player2_id:
        return match.player1
    return None


def third_place_pairing(tournament, final_round):
    """결승 라운드(``final_round``)에 넣을 3·4위전 대진: 바로 앞 토너먼트 라운드(준결승) 두 경기의 패자.

    싱글 엘리미네이션에서, 준결승이 BYE 없는 두 경기였을 때만 만든다. 만들 수 없으면 ValueError.
    """
    if tournament.format == Tournament.FORMAT_SWISS or tournament.elimination_mode != Tournament.ELIMINATION_SINGLE:
        raise ValueError('3·4위전은 싱글 엘리미네이션 토너먼트에서만 진행할 수 있습니다.')
    if final_round is None or final_round.stage != TournamentRound.STAGE_ELIMINATION:
        raise ValueError('결승 라운드를 시작한 뒤 3·4위전을 만들 수 있습니다.')
    if TournamentMatch.objects.filter(
        round__tournament=tournament, bracket=TournamentMatch.BRACKET_THIRD_PLACE,
    ).exists():
        raise ValueError('이미 3·4위전이 있습니다.')
    final_matches = list(_main_matches(final_round))
    if len(final_matches) != 1 or final_matches[0].is_bye:
        raise ValueError('결승 라운드에서만 3·4위전을 만들 수 있습니다.')
    semifinal = (
        _elimination_rounds(tournament).filter(number__lt=final_round.number).order_by('-number').first()
    )
    if semifinal is None:
        raise ValueError('준결승이 없어 3·4위전 대진을 정할 수 없습니다.')
    semifinal_matches = list(
        _main_matches(semifinal).select_related('player1', 'player2').order_by('table_no')
    )
    losers = [_match_loser(match) for match in semifinal_matches]
    if len(semifinal_matches) != 2 or any(loser is None for loser in losers):
        raise ValueError('준결승 두 경기의 패자가 정해져 있어야 3·4위전을 만들 수 있습니다.')
    return losers[0], losers[1]


def _create_third_place_match(round_obj, player1, player2):
    last = round_obj.matches.order_by('-table_no').first()
    return TournamentMatch.objects.create(
        round=round_obj,
        table_no=(last.table_no if last else 0) + 1,
        bracket=TournamentMatch.BRACKET_THIRD_PLACE,
        player1=player1,
        player2=player2,
    )


def _ensure_round_sessions(tournament, round_obj):
    if tournament.is_online:
        from battlelog.tournament_online import ensure_online_sessions_for_round

        # 만들지 못한 매치는 플레이어가 입장할 때 다시 만든다.
        return ensure_online_sessions_for_round(round_obj)
    from battlelog.services import ensure_tournament_sessions_for_round

    ensure_tournament_sessions_for_round(round_obj)
    return []


def add_third_place_match(tournament):
    """운영자가 결승 라운드에 3·4위전을 더한다. 결승이 이미 끝났으면 그 라운드를 다시 연다."""
    with transaction.atomic():
        tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
        if tournament.status == Tournament.STATUS_FINISHED:
            raise ValueError('종료된 대회에는 3·4위전을 만들 수 없습니다.')
        final_round = _elimination_rounds(tournament).order_by('-number').first()
        if final_round is not None:
            final_round = TournamentRound.objects.select_for_update().get(pk=final_round.pk)
        player1, player2 = third_place_pairing(tournament, final_round)
        match = _create_third_place_match(final_round, player1, player2)
        if final_round.status == TournamentRound.STATUS_FINISHED:
            final_round.status = TournamentRound.STATUS_RUNNING
            final_round.ended_at = None
            final_round.started_at = timezone.now()
            final_round.save(update_fields=['status', 'ended_at', 'started_at'])
    match.online_errors = _ensure_round_sessions(tournament, final_round)
    return match


def _swiss_pair_cost(player1, player2, row_by_id, rank_by_id, opponent_map):
    point_gap = abs(row_by_id[player1.id]['points'] - row_by_id[player2.id]['points'])
    rank_gap = abs(rank_by_id[player1.id] - rank_by_id[player2.id])
    cost = (point_gap * 10_000) + (rank_gap * 10)
    if player2.id in opponent_map.get(player1.id, set()):
        cost += SWISS_REMATCH_PENALTY
    return cost


def _swiss_bye_cost(participant, player_count, rank_by_id, bye_ids):
    # 하위권 참가자에게 BYE를 주는 것을 기본 선호하되, 중복 BYE는 큰 비용으로 둔다.
    cost = (player_count - rank_by_id[participant.id]) * 10
    if participant.id in bye_ids:
        cost += SWISS_REPEAT_BYE_PENALTY
    return cost


def _pair_swiss_players_greedy(players, row_by_id, rank_by_id, opponent_map):
    remaining = list(players)
    pairs = []
    total_cost = 0
    while remaining:
        player1 = remaining.pop(0)
        candidates = [
            (_swiss_pair_cost(player1, candidate, row_by_id, rank_by_id, opponent_map), index, candidate)
            for index, candidate in enumerate(remaining)
        ]
        candidates.sort(key=lambda item: (item[0], rank_by_id[item[2].id]))
        pair_cost, index, player2 = candidates[0]
        remaining.pop(index)
        pairs.append((player1, player2))
        total_cost += pair_cost
    return pairs, total_cost


def _pair_swiss_players_exact(players, row_by_id, rank_by_id, opponent_map):
    state_count = 0
    memo = {}

    def solve(remaining_indexes):
        nonlocal state_count
        state_count += 1
        if state_count > SWISS_SEARCH_STATE_LIMIT:
            raise SwissPairingSearchLimit

        if not remaining_indexes:
            return 0, []
        if remaining_indexes in memo:
            return memo[remaining_indexes]

        first_index = remaining_indexes[0]
        player1 = players[first_index]
        rest_indexes = remaining_indexes[1:]
        candidates = []
        for player2_index in rest_indexes:
            player2 = players[player2_index]
            candidates.append((
                _swiss_pair_cost(player1, player2, row_by_id, rank_by_id, opponent_map),
                rank_by_id[player2.id],
                player2_index,
            ))
        candidates.sort()

        # 참가자가 많을 때는 상태 폭발을 막기 위해 낮은 비용 후보부터 제한적으로 탐색한다.
        if len(players) > SWISS_EXACT_PAIRING_LIMIT:
            candidates = candidates[:SWISS_GREEDY_CANDIDATE_LIMIT]

        best_cost = None
        best_pairs = None
        for pair_cost, _, player2_index in candidates:
            next_remaining = tuple(index for index in rest_indexes if index != player2_index)
            rest_cost, rest_pairs = solve(next_remaining)
            total_cost = pair_cost + rest_cost
            if best_cost is None or total_cost < best_cost:
                best_cost = total_cost
                best_pairs = [(player1, players[player2_index])] + rest_pairs

        memo[remaining_indexes] = best_cost, best_pairs
        return memo[remaining_indexes]

    return solve(tuple(range(len(players))))


def _pair_swiss_players_with_cost(players, row_by_id, rank_by_id, opponent_map):
    if not players:
        return [], 0
    if len(players) % 2 == 1:
        raise ValueError('스위스 매칭 대상은 짝수여야 합니다.')
    if len(players) <= 2:
        if not players:
            return [], 0
        pair = (players[0], players[1])
        return [pair], _swiss_pair_cost(pair[0], pair[1], row_by_id, rank_by_id, opponent_map)

    try:
        cost, pairs = _pair_swiss_players_exact(players, row_by_id, rank_by_id, opponent_map)
        return pairs, cost
    except SwissPairingSearchLimit:
        return _pair_swiss_players_greedy(players, row_by_id, rank_by_id, opponent_map)


def _select_swiss_bye_candidates(players, bye_ids, rank_by_id):
    no_bye_candidates = [participant for participant in players if participant.id not in bye_ids]
    candidates = no_bye_candidates or list(players)
    candidates.sort(key=lambda participant: _swiss_bye_cost(participant, len(players), rank_by_id, bye_ids))
    return candidates


def _pair_swiss_players(tournament):
    rows = build_standings(tournament)
    players = [row['participant'] for row in rows]
    row_by_id = {row['participant'].id: row for row in rows}
    rank_by_id = {row['participant'].id: index for index, row in enumerate(rows)}
    opponent_map = {row['participant'].id: row['opponent_ids'] for row in rows}
    bye_ids = {
        match.player1_id
        for match in TournamentMatch.objects.filter(
            round__tournament=tournament,
            player2__isnull=True,
            status=TournamentMatch.STATUS_REPORTED,
        )
    }

    bye_player = None
    if len(players) % 2 == 1:
        best_result = None
        for candidate in _select_swiss_bye_candidates(players, bye_ids, rank_by_id):
            pair_targets = [participant for participant in players if participant.id != candidate.id]
            pairs, pair_cost = _pair_swiss_players_with_cost(pair_targets, row_by_id, rank_by_id, opponent_map)
            bye_cost = _swiss_bye_cost(candidate, len(players), rank_by_id, bye_ids)
            total_cost = bye_cost + pair_cost
            result = (total_cost, bye_cost, rank_by_id[candidate.id], pairs, candidate)
            if best_result is None or result[:3] < best_result[:3]:
                best_result = result
        _, _, _, pairs, bye_player = best_result
    else:
        pairs, _ = _pair_swiss_players_with_cost(players, row_by_id, rank_by_id, opponent_map)

    return pairs, bye_player


def _pair_single_elimination_players(tournament):
    previous_rounds = _elimination_rounds(tournament)
    previous_elimination_round = previous_rounds.order_by('-number').first()
    if previous_elimination_round:
        players = [
            match.winner
            for match in _main_matches(previous_elimination_round).select_related('winner').order_by('table_no')
            if match.winner_id
        ]
    else:
        players = _initial_elimination_players(tournament)

    if len(players) <= 1:
        return [], None

    bye_player = None
    if len(players) % 2 == 1 and players:
        bye_player = players.pop(0)

    pairs = []
    while players:
        player1 = players.pop(0)
        player2 = players.pop(-1) if players else None
        if player2:
            pairs.append((player1, player2))
        else:
            bye_player = player1
    return pairs, bye_player


def _pair_double_elimination_players(tournament):
    players = _initial_elimination_players(tournament)
    losses = _elimination_loss_map(tournament)
    order_index = {participant.id: index for index, participant in enumerate(players)}
    active_players = [
        participant
        for participant in players
        if losses.get(participant.id, 0) < 2
    ]
    if len(active_players) <= 1:
        return [], None

    active_players.sort(key=lambda participant: (losses.get(participant.id, 0), order_index.get(participant.id, 9999)))
    bye_player = None
    if len(active_players) % 2 == 1:
        bye_player = active_players.pop(0)
        bye_player._tournament_next_bracket = (
            TournamentMatch.BRACKET_LOSERS
            if losses.get(bye_player.id, 0)
            else TournamentMatch.BRACKET_WINNERS
        )

    pairs = []
    while active_players:
        player1 = active_players.pop(0)
        player1_losses = losses.get(player1.id, 0)
        player2_index = None
        for index, candidate in enumerate(active_players):
            if losses.get(candidate.id, 0) == player1_losses:
                player2_index = index
                break
        if player2_index is None:
            player2_index = 0
        player2 = active_players.pop(player2_index)
        bracket = (
            TournamentMatch.BRACKET_LOSERS
            if player1_losses or losses.get(player2.id, 0)
            else TournamentMatch.BRACKET_WINNERS
        )
        pairs.append((player1, player2, bracket))
    return pairs, bye_player


def _pair_elimination_players(tournament):
    if tournament.elimination_mode == Tournament.ELIMINATION_DOUBLE:
        return _pair_double_elimination_players(tournament)
    return _pair_single_elimination_players(tournament)


def _normalize_pairing(pair):
    if len(pair) == 3:
        return pair
    player1, player2 = pair
    return player1, player2, TournamentMatch.BRACKET_NONE


def create_round(
    tournament,
    stage,
    duration_minutes=None,
    set_count=None,
    win_points=None,
    draw_points=None,
    loss_points=None,
):
    with transaction.atomic():
        locked_tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
        return _create_round_unlocked(
            tournament=locked_tournament,
            stage=stage,
            duration_minutes=duration_minutes,
            set_count=set_count,
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
        )


def _create_round_unlocked(
    tournament,
    stage,
    duration_minutes=None,
    set_count=None,
    win_points=None,
    draw_points=None,
    loss_points=None,
):
    if tournament.status == Tournament.STATUS_FINISHED:
        raise ValueError('종료된 대회에서는 라운드를 시작할 수 없습니다.')
    winner = get_elimination_winner(tournament)
    if winner:
        raise ValueError(f'이미 우승자가 결정되었습니다: {winner.name}')
    if has_open_round(tournament):
        raise ValueError('진행 중인 라운드가 있습니다.')

    participants = TournamentParticipant.objects.filter(tournament=tournament, dropped=False)
    if participants.count() < 2:
        raise ValueError('참가자가 2명 이상 필요합니다.')
    if stage == TournamentRound.STAGE_SWISS and tournament.swiss_round_count:
        started_swiss_rounds = tournament.rounds.filter(stage=TournamentRound.STAGE_SWISS).count()
        if started_swiss_rounds >= tournament.swiss_round_count:
            raise ValueError(f'설정된 스위스 라운드 수({tournament.swiss_round_count}라운드)를 모두 진행했습니다.')
    if stage == TournamentRound.STAGE_ELIMINATION and tournament.format == Tournament.FORMAT_HYBRID:
        if tournament.top_cut_count < 2:
            raise ValueError('토너먼트 진출자 수를 2명 이상으로 설정해야 합니다.')
        if tournament.swiss_round_count:
            finished_swiss_rounds = tournament.rounds.filter(
                stage=TournamentRound.STAGE_SWISS,
                status=TournamentRound.STATUS_FINISHED,
            ).count()
            if finished_swiss_rounds < tournament.swiss_round_count:
                raise ValueError(
                    f'스위스 {tournament.swiss_round_count}라운드를 모두 종료한 뒤 토너먼트를 시작할 수 있습니다.'
                )

    if stage == TournamentRound.STAGE_ELIMINATION:
        pairs, bye_player = _pair_elimination_players(tournament)
    else:
        pairs, bye_player = _pair_swiss_players(tournament)

    if not pairs:
        raise ValueError('새 라운드를 만들 수 있는 매칭 대상이 없습니다.')

    issues = revalidate_submissions(tournament, require_all=True)
    if issues:
        raise ValueError('제출 덱을 확인해주세요: ' + '; '.join(issues))
    if tournament.is_online:
        from battlelog.tournament_online import online_deck_issues

        issues = online_deck_issues(tournament)
        if issues:
            raise ValueError('온라인 대전을 시작할 수 없습니다: ' + '; '.join(issues))
    lock_submitted_decks(tournament)

    number = _next_round_number(tournament)
    round_obj = TournamentRound.objects.create(
        tournament=tournament,
        number=number,
        stage=stage,
        duration_minutes=duration_minutes or tournament.round_duration_minutes,
        # 대회 설정에 따라 정해진 라운드부터 Bo3/Bo5(later_round_from).
        # 음수 설정은 토너먼트 끝에서 세므로 이번 라운드 인원(BYE 포함)을 넘긴다.
        set_count=set_count or tournament.set_count_for_round(
            number, stage=stage, players=len(pairs) * 2 + (1 if bye_player else 0),
        ),
        win_points=tournament.win_points if win_points is None else win_points,
        draw_points=tournament.draw_points if draw_points is None else draw_points,
        loss_points=tournament.loss_points if loss_points is None else loss_points,
        started_at=timezone.now(),
    )

    table_no = 1
    for pair in pairs:
        player1, player2, bracket = _normalize_pairing(pair)
        TournamentMatch.objects.create(
            round=round_obj,
            table_no=table_no,
            bracket=bracket,
            player1=player1,
            player2=player2,
        )
        table_no += 1

    if bye_player:
        _create_bye(round_obj, table_no, bye_player)

    if (
        stage == TournamentRound.STAGE_ELIMINATION
        and tournament.third_place_match
        and len(pairs) == 1
        and not bye_player
    ):
        # 결승 라운드: 대회 설정에 따라 준결승 패자끼리 3·4위전을 함께 연다. 대진을 정할 수 없으면 건너뛴다.
        try:
            _create_third_place_match(round_obj, *third_place_pairing(tournament, round_obj))
        except ValueError:
            pass

    tournament.status = Tournament.STATUS_RUNNING
    tournament.save(update_fields=['status', 'updated_at'])
    errors = _ensure_round_sessions(tournament, round_obj)
    if tournament.is_online:
        round_obj.online_errors = errors
    return round_obj


def complete_round_if_ready(round_obj):
    # Different tables may finish concurrently through web/mobile calculators.
    with transaction.atomic():
        TournamentRound.objects.select_for_update().get(pk=round_obj.pk)
        if not round_obj.matches.filter(status=TournamentMatch.STATUS_PENDING).exists():
            round_obj.status = TournamentRound.STATUS_FINISHED
            round_obj.ended_at = timezone.now()
            round_obj.save(update_fields=['status', 'ended_at'])
            return True
    return False


def set_match_result(match, winner_value, player1_score, player2_score):
    if player1_score < 0 or player2_score < 0:
        raise ValueError('점수는 0 이상으로 입력해주세요.')
    if player1_score + player2_score > match.round.set_count:
        raise ValueError(f'세트 점수 합계는 {match.round.set_count}세트를 넘을 수 없습니다.')

    match.player1_score = player1_score
    match.player2_score = player2_score
    match.is_draw = winner_value == 'draw'

    if match.is_draw:
        if match.round.stage == TournamentRound.STAGE_ELIMINATION:
            raise ValueError('토너먼트 라운드는 무승부를 입력할 수 없습니다.')
        if player1_score != player2_score:
            raise ValueError('무승부는 양쪽 세트 점수가 같아야 합니다.')
        match.winner = None
    elif winner_value == str(match.player1_id):
        if player1_score <= player2_score:
            raise ValueError('승자의 세트 점수가 더 높아야 합니다.')
        match.winner = match.player1
    elif winner_value == str(match.player2_id):
        if player2_score <= player1_score:
            raise ValueError('승자의 세트 점수가 더 높아야 합니다.')
        match.winner = match.player2
    else:
        raise ValueError('승자를 선택해주세요.')


def revalidate_submissions(tournament, *, require_all=False):
    from deck.validation import snapshot_deck, validate
    errors = []
    modern = bool(tournament.regulation_version_id)
    for participant in tournament.participants.filter(dropped=False):
        submissions = list(participant.deck_submissions.select_related('deck__character', 'deck__trait_card', 'deck__regulation_version'))
        # AI 참가자는 AI 덱 하나로 참가한다(tournament/ai_entries.py).
        required = 1 if participant.ai_deck_id else tournament.decklist_required_count
        if require_all and tournament.require_decklist and len(submissions) != required:
            errors.append(f'{participant.name}: 제출 덱 수를 확인해주세요.')
        for submission in submissions:
            if not submission.snapshot:
                submission.snapshot = snapshot_deck(submission.deck, tournament.regulation_version)
            snapshot = copy.deepcopy(submission.snapshot)
            if tournament.regulation_version_id:
                snapshot['regulation_version_id'] = tournament.regulation_version_id
                snapshot['regulation_rules'] = copy.deepcopy(tournament.regulation_version.rules)
            if tournament.require_decklist and (modern or submission.deck.schema_version >= 2):
                result = validate(snapshot, stage='registration')
                submission.validation = result
                if not result['is_valid']:
                    errors.append(f'{participant.name} #{submission.slot}: ' + '; '.join(i['message'] for i in result['issues'] if i['severity'] == 'error'))
            else:
                submission.validation = {'stage': 'registration', 'issues': [], 'is_valid': None}
            submission.snapshot = snapshot
            submission.save(update_fields=['snapshot', 'validation'])
    return errors


def kick_participant(tournament, participant):
    """운영자가 대회 시작 전에 참가자를 내보낸다(노쇼 등). 참가 신청과 제출 덱 기록을 지운다.

    대회가 시작되면(첫 라운드 이후) 대진·전적에 남아야 하므로 내보낼 수 없다. AI 참가자는 전용 계정도 지운다.
    """
    if participant.tournament_id != tournament.id:
        raise ValueError('이 대회의 참가자가 아닙니다.')
    if tournament.status != Tournament.STATUS_REGISTRATION or tournament.rounds.exists():
        raise ValueError('대회가 시작된 뒤에는 참가자를 내보낼 수 없습니다.')
    if participant.is_ai:
        from .ai_entries import remove_ai_participant

        remove_ai_participant(tournament, participant)
        return
    copies = [
        submission.deck for submission in participant.deck_submissions.select_related('deck', 'participant__tournament')
        if submission.is_copy and submission.deck.author_id == participant.user_id
    ]
    participant.delete()
    for deck in copies:
        release_replaced_copy(deck, tournament)
