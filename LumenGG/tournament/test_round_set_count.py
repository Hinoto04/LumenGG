"""정해진 라운드부터 Bo3/Bo5로 바꾸는 대회 설정(Tournament.later_round_from)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from .forms import RoundStartForm, TournamentForm
from .models import Tournament, TournamentMatch, TournamentParticipant, TournamentRound
from .services import complete_round_if_ready, create_round, set_match_result


class LaterRoundSetCountTests(TestCase):
    def setUp(self):
        self.organizer = User.objects.create_user('organizer')

    def tournament(self, players, **fields):
        tournament = Tournament.objects.create(
            name='세트 수 시험', organizer=self.organizer, decklist_required_count=0, **fields,
        )
        for index in range(players):
            TournamentParticipant.objects.create(tournament=tournament, user=User.objects.create_user(f'player{index}'))
        return tournament

    def finish(self, round_obj):
        for match in round_obj.matches.filter(player2__isnull=False):
            wins = (round_obj.set_count // 2) + 1
            set_match_result(match, str(match.player1_id), wins, 0)
            match.status = TournamentMatch.STATUS_REPORTED
            match.reported_at = timezone.now()
            match.save()
        complete_round_if_ready(round_obj)

    def test_positive_value_switches_from_that_round_number(self):
        tournament = self.tournament(4, later_round_from=3, later_round_set_count=5)
        counts = []
        for _ in range(3):
            self.assertEqual(
                RoundStartForm(tournament=tournament).fields['set_count'].initial,
                tournament.set_count_for_round(len(counts) + 1),
            )
            round_obj = create_round(tournament, TournamentRound.STAGE_SWISS)
            counts.append(round_obj.set_count)
            self.finish(round_obj)
        self.assertEqual(counts, [1, 1, 5])

    def test_minus_one_starts_at_the_final_whatever_the_bracket_size(self):
        for players, expected in ((8, [1, 1, 3]), (4, [1, 3]), (3, [1, 3])):
            with self.subTest(players=players):
                tournament = self.tournament(
                    players, format=Tournament.FORMAT_ELIMINATION, later_round_from=-1, later_round_set_count=3,
                )
                counts = []
                while True:
                    try:
                        round_obj = create_round(tournament, TournamentRound.STAGE_ELIMINATION)
                    except ValueError:
                        break
                    counts.append(round_obj.set_count)
                    self.finish(round_obj)
                self.assertEqual(counts, expected)
                User.objects.filter(tournament_entries__tournament=tournament).delete()

    def test_minus_two_starts_at_the_semifinal(self):
        tournament = self.tournament(8, format=Tournament.FORMAT_ELIMINATION, later_round_from=-2, later_round_set_count=5)
        counts = []
        for _ in range(3):
            round_obj = create_round(tournament, TournamentRound.STAGE_ELIMINATION)
            counts.append(round_obj.set_count)
            self.finish(round_obj)
        self.assertEqual(counts, [1, 5, 5])

    def test_double_elimination_uses_the_players_left_in_the_round(self):
        tournament = self.tournament(
            4, format=Tournament.FORMAT_ELIMINATION, elimination_mode=Tournament.ELIMINATION_DOUBLE,
            later_round_from=-1, later_round_set_count=3,
        )
        rounds = []
        while True:
            try:
                round_obj = create_round(tournament, TournamentRound.STAGE_ELIMINATION)
            except ValueError:
                break
            players = round_obj.matches.count() * 2 - round_obj.matches.filter(player2__isnull=True).count()
            rounds.append((players, round_obj.set_count))
            self.finish(round_obj)
        self.assertTrue(rounds)
        self.assertEqual(rounds[-1], (2, 3))
        self.assertTrue(all(count == (3 if players <= 2 else 1) for players, count in rounds))

    def test_negative_value_never_applies_to_swiss_rounds(self):
        tournament = self.tournament(2, later_round_from=-1)
        self.assertEqual(create_round(tournament, TournamentRound.STAGE_SWISS).set_count, 1)

    def test_operator_value_still_overrides_and_negative_leaves_the_form_blank(self):
        tournament = self.tournament(2, format=Tournament.FORMAT_ELIMINATION, later_round_from=-1)
        self.assertIsNone(RoundStartForm(tournament=tournament).fields['set_count'].initial)
        self.assertEqual(create_round(tournament, TournamentRound.STAGE_ELIMINATION, set_count=7).set_count, 7)
        self.assertEqual(tournament.later_round_label, '결승~')

    def test_form_validates_the_round(self):
        base = {
            'name': '검증', 'play_mode': 'offline', 'event_date': '2026-12-20T10:00', 'format': 'swiss',
            'elimination_mode': 'single', 'visibility': 'public', 'decklist_required_count': 0,
            'round_duration_minutes': 30, 'round_set_count': 1, 'later_round_set_count': 3, 'tiebreaker': 'buchholz',
            'win_points': 3, 'draw_points': 1, 'loss_points': 0,
        }
        for value, valid in ((0, True), (4, True), (-2, True), (1, False), (-7, False)):
            with self.subTest(value=value):
                form = TournamentForm({**base, 'later_round_from': value}, user=self.organizer)
                self.assertEqual(form.is_valid(), valid, form.errors)
