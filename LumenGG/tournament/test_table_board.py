"""테이블 보드: 온라인(시뮬레이터) 대전의 HP 표시, 끝난 테이블의 결과 표시, 관전 화면의 대회 링크."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from battlelog.realtime import broadcast_simulator_session
from battlelog.services import serialize_tournament_battle_state
from battlelog.tournament_online import simulator_battle_summary, tournament_view

from .models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound
from .services import create_round, set_match_result
from .test_online import OnlineTournamentFixture


class TableBoardTests(OnlineTournamentFixture, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def board(self, tournament):
        return self.client.get(reverse('tournament:tableBoard', kwargs={'id': tournament.id}))

    def test_online_board_shows_each_players_hp(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)

        # 덱 준비 중에는 아직 HP가 없다.
        summary = simulator_battle_summary(match)
        self.assertTrue(summary['online'])
        self.assertTrue(summary['preparing'])
        self.assertFalse(summary['p1_ready'])
        self.assertContains(self.board(tournament), '덱 준비 중')

        session = self.ready(match.simulator_session)
        match.refresh_from_db()
        summary = simulator_battle_summary(match)
        players = session.document['state']['players']
        self.assertTrue(summary['p1_ready'] and summary['p2_ready'])
        self.assertEqual(summary['p1_hp'], players['p1']['hp'])
        self.assertEqual(summary['p2_initial_hp'], players['p2']['initial_hp'])
        self.assertEqual((summary['set_number'], summary['p1_set_score'], summary['p2_set_score']), (1, 0, 0))

        response = self.board(tournament)
        self.assertContains(response, f'{players["p1"]["hp"]} HP / FP')
        self.assertContains(response, f'data-battle-p1-initial-hp="{players["p1"]["initial_hp"]}"')

        state = serialize_tournament_battle_state(tournament)
        self.assertEqual(state[str(match.id)]['p2_hp'], players['p2']['hp'])
        self.assertEqual(state[str(match.id)]['match_status'], TournamentMatch.STATUS_PENDING)
        self.assertEqual(state['_round']['status'], TournamentRound.STATUS_RUNNING)

    def test_finished_online_table_shows_the_winner(self):
        tournament = self.tournament()
        round_obj, match = self.start_round(tournament)
        session = self.concede(self.ready(match.simulator_session), 'p1')
        broadcast_simulator_session(session)
        match.refresh_from_db()
        self.assertEqual(match.status, TournamentMatch.STATUS_REPORTED)

        response = self.board(tournament)
        self.assertContains(response, 'is-finished is-p2-win')
        self.assertContains(response, f'{match.player2.name} 승')
        self.assertContains(response, 'is-loser')

        # 라운드가 끝나도 보드는 그 라운드의 결과를 받는다(화면이 다시 불러오기를 판단한다).
        state = serialize_tournament_battle_state(tournament)
        self.assertEqual(state['_round'], {'id': round_obj.id, 'status': TournamentRound.STATUS_FINISHED})
        self.assertEqual(state[str(match.id)]['result'], {'winner': 'p2', 'draw': False, 'p1_score': 0, 'p2_score': 1})

    def test_draw_is_marked_on_the_board(self):
        tournament = Tournament.objects.create(name='오프라인', organizer=self.organizer)
        for user in (self.user, self.guest):
            participant = TournamentParticipant.objects.create(tournament=tournament, user=user, deck=self.deck)
            TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
        round_obj = create_round(tournament, TournamentRound.STAGE_SWISS)
        match = round_obj.matches.get()
        set_match_result(match, 'draw', 0, 0)
        match.status = TournamentMatch.STATUS_REPORTED
        match.save()

        response = self.board(tournament)
        self.assertContains(response, 'is-finished is-draw')
        self.assertContains(response, 'v2-table-board-result is-draw')
        self.assertEqual(
            serialize_tournament_battle_state(tournament)[str(match.id)]['result'],
            {'winner': None, 'draw': True, 'p1_score': 0, 'p2_score': 0},
        )

    def test_simulator_changes_notify_the_board_at_most_once_a_second(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)
        session = self.ready(match.simulator_session)
        with patch('battlelog.tournament_online._notify_tournament') as notify:
            broadcast_simulator_session(session)
            broadcast_simulator_session(session)
        notify.assert_called_once_with(tournament.id)

    def test_watch_screen_links_to_the_board_and_tournament(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)
        view = tournament_view(match.simulator_session.document)
        self.assertEqual(view['board_url'], reverse('tournament:tableBoard', kwargs={'id': tournament.id}))
        self.assertEqual(view['url'], reverse('tournament:detail', kwargs={'id': tournament.id}))
