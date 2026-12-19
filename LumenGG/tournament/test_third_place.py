"""싱글 엘리미네이션 3·4위전(tournament/services.py third_place_pairing·add_third_place_match)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound
from .services import (
    add_third_place_match,
    complete_round_if_ready,
    create_round,
    get_elimination_winner,
    set_match_result,
)
from .test_online import OnlineTournamentFixture

ELIMINATION = TournamentRound.STAGE_ELIMINATION


class ThirdPlaceMatchTests(OnlineTournamentFixture, TestCase):
    def make_tournament(self, players=4, **fields):
        fields.setdefault('format', Tournament.FORMAT_ELIMINATION)
        tournament = Tournament.objects.create(name='토너먼트', organizer=self.organizer, **fields)
        tournament_no = Tournament.objects.count()
        users = [self.user, self.guest] + [
            User.objects.create_user(f'player{tournament_no}-{index}') for index in range(players - 2)
        ]
        for seed, user in enumerate(users[:players], start=1):
            participant = TournamentParticipant.objects.create(tournament=tournament, user=user, deck=self.deck, seed=seed)
            TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
        return tournament

    def report(self, match, winner):
        match.refresh_from_db()
        if winner == 'p1':
            set_match_result(match, str(match.player1_id), 1, 0)
        else:
            set_match_result(match, str(match.player2_id), 0, 1)
        match.status = TournamentMatch.STATUS_REPORTED
        match.save()
        complete_round_if_ready(match.round)

    def play_semifinal(self, tournament):
        semifinal = create_round(tournament, ELIMINATION)
        matches = list(semifinal.matches.order_by('table_no'))
        self.assertEqual(len(matches), 2)
        for match in matches:
            self.report(match, 'p1')
        losers = [match.player2 for match in matches]
        return losers

    def test_setting_opens_the_third_place_match_with_the_final(self):
        tournament = self.make_tournament(third_place_match=True)
        losers = self.play_semifinal(tournament)

        final_round = create_round(tournament, ELIMINATION)
        final, third = list(final_round.matches.order_by('table_no'))
        self.assertFalse(final.is_third_place)
        self.assertTrue(third.is_third_place)
        self.assertEqual((third.player1, third.player2), tuple(losers))
        self.assertEqual(third.table_label, 'T2')

        # 결승이 끝나면 3·4위전이 남아 있어도 우승자가 정해지고, 라운드는 3·4위전까지 끝나야 닫힌다.
        self.report(final, 'p1')
        self.assertEqual(get_elimination_winner(tournament), final.player1)
        final_round.refresh_from_db()
        self.assertEqual(final_round.status, TournamentRound.STATUS_RUNNING)
        self.report(third, 'p2')
        final_round.refresh_from_db()
        self.assertEqual(final_round.status, TournamentRound.STATUS_FINISHED)
        self.assertEqual(get_elimination_winner(tournament), final.player1)
        with self.assertRaises(ValueError):
            create_round(tournament, ELIMINATION)

    def test_operator_adds_it_during_or_after_the_final(self):
        tournament = self.make_tournament()
        losers = self.play_semifinal(tournament)
        final_round = create_round(tournament, ELIMINATION)
        self.assertEqual(final_round.matches.count(), 1)

        # 결승이 끝난 뒤에도 만들 수 있고, 그러면 결승 라운드를 다시 연다.
        self.report(final_round.matches.get(), 'p1')
        final_round.refresh_from_db()
        self.assertEqual(final_round.status, TournamentRound.STATUS_FINISHED)

        match = add_third_place_match(tournament)
        self.assertTrue(match.is_third_place)
        self.assertEqual(match.round_id, final_round.id)
        self.assertEqual([match.player1, match.player2], losers)
        final_round.refresh_from_db()
        self.assertEqual(final_round.status, TournamentRound.STATUS_RUNNING)
        self.assertIsNone(final_round.ended_at)
        # 오프라인 대회는 계산기 세션도 만든다.
        from battlelog.models import BattleSession

        self.assertTrue(BattleSession.objects.filter(tournament_match=match).exists())

        with self.assertRaises(ValueError):
            add_third_place_match(tournament)
        with self.assertRaises(ValueError):
            set_match_result(match, 'draw', 0, 0)

    def test_only_available_for_a_single_elimination_final(self):
        # 준결승 전(결승 라운드가 아님)
        tournament = self.make_tournament()
        create_round(tournament, ELIMINATION)
        with self.assertRaises(ValueError):
            add_third_place_match(tournament)

        # 두 명뿐이라 준결승이 없음
        duo = self.make_tournament(players=2, third_place_match=True)
        final_round = create_round(duo, ELIMINATION)
        self.assertEqual(final_round.matches.count(), 1)
        with self.assertRaises(ValueError):
            add_third_place_match(duo)

        # 더블 엘리미네이션·스위스
        double = self.make_tournament(elimination_mode=Tournament.ELIMINATION_DOUBLE)
        with self.assertRaises(ValueError):
            add_third_place_match(double)
        swiss = self.make_tournament(format=Tournament.FORMAT_SWISS)
        create_round(swiss, TournamentRound.STAGE_SWISS)
        with self.assertRaises(ValueError):
            add_third_place_match(swiss)

        # 3명: 준결승이 한 경기 + BYE라 패자가 한 명뿐
        trio = self.make_tournament(players=3, third_place_match=True)
        semifinal = create_round(trio, ELIMINATION)
        self.report(semifinal.matches.get(player2__isnull=False), 'p1')
        final_round = create_round(trio, ELIMINATION)
        self.assertEqual(final_round.matches.count(), 1)
        with self.assertRaises(ValueError):
            add_third_place_match(trio)

    def test_hybrid_top_cut_with_the_setting(self):
        tournament = self.make_tournament(
            players=4, format=Tournament.FORMAT_HYBRID, top_cut_count=4, third_place_match=True,
        )
        self.report(create_round(tournament, TournamentRound.STAGE_SWISS).matches.order_by('table_no')[0], 'p1')
        swiss = tournament.rounds.get()
        for match in swiss.matches.filter(status=TournamentMatch.STATUS_PENDING):
            self.report(match, 'p1')
        self.play_semifinal(tournament)
        final_round = create_round(tournament, ELIMINATION)
        self.assertEqual(final_round.matches.filter(bracket=TournamentMatch.BRACKET_THIRD_PLACE).count(), 1)

    def test_detail_page_button_for_operators(self):
        tournament = self.make_tournament()
        self.play_semifinal(tournament)
        create_round(tournament, ELIMINATION)
        url = reverse('tournament:addThirdPlace', kwargs={'id': tournament.id})

        self.client.force_login(self.guest)
        self.assertNotContains(self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id})), url)
        self.assertEqual(self.client.post(url).status_code, 403)

        self.client.force_login(self.organizer)
        self.assertContains(self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id})), url)
        self.client.post(url)
        self.assertTrue(TournamentMatch.objects.filter(
            round__tournament=tournament, bracket=TournamentMatch.BRACKET_THIRD_PLACE,
        ).exists())
        detail = self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id}))
        self.assertNotContains(detail, url)
        self.assertContains(detail, 'T2 · 3·4위전')

    def test_settings_form_has_the_option(self):
        self.client.force_login(self.organizer)
        response = self.client.get(reverse('tournament:create'))
        self.assertContains(response, 'name="third_place_match"')

    def test_online_third_place_match_gets_a_simulator_session(self):
        tournament = self.make_tournament(play_mode=Tournament.PLAY_ONLINE, third_place_match=True)
        semifinal = create_round(tournament, ELIMINATION)
        for match in semifinal.matches.all():
            self.report(match, 'p1')
        final_round = create_round(tournament, ELIMINATION)
        self.assertEqual(getattr(final_round, 'online_errors', []), [])
        third = final_round.matches.get(bracket=TournamentMatch.BRACKET_THIRD_PLACE)
        self.assertIsNotNone(third.simulator_session_id)
