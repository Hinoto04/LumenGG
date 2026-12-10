"""온라인 대회(battlelog/tournament_online.py): 시뮬레이터 세션 생성, 좌석 입장, 결과 자동 반영."""

import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from battlelog.play_match import match_view, tournament_match_settings
from battlelog.preparation_services import perform_simulator_preparation
from battlelog.realtime import broadcast_simulator_session
from battlelog.simulator_services import serialize_simulator_session
from deck import test_regulations as fixtures

from .models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound
from .services import create_round


class OnlineTournamentFixture:
    """온라인 대회 매치 픽스처(참가자 2명, 같은 덱, 테스트 규칙 릴리스)."""

    setUp_regulation = fixtures.RegulationTests.setUp

    def setUp(self):
        from battlelog.game.catalog import build_ruleset_snapshot
        from battlelog.models import RulesetRelease

        self.setUp_regulation()
        self.guest = User.objects.create_user('guest')
        self.organizer = User.objects.create_user('organizer')
        self.release = RulesetRelease.objects.create(
            version='test-online', content_hash='f' * 64, snapshot=build_ruleset_snapshot(),
        )
        patcher = patch('battlelog.automatic_services.automatic_mode_release', return_value=self.release)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tournament(self, **fields):
        tournament = Tournament.objects.create(
            name='온라인 시범', organizer=self.organizer, play_mode=Tournament.PLAY_ONLINE, **fields,
        )
        for user in (self.user, self.guest):
            participant = TournamentParticipant.objects.create(tournament=tournament, user=user, deck=self.deck)
            TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
        return tournament

    def start_round(self, tournament, **kwargs):
        round_obj = create_round(tournament, TournamentRound.STAGE_SWISS, **kwargs)
        self.assertEqual(getattr(round_obj, 'online_errors', []), [])
        match = round_obj.matches.select_related('player1__user', 'player2__user', 'simulator_session').get()
        return round_obj, match

    def seat(self, match, user):
        return 'p1' if match.player1.user_id == user.id else 'p2'

    def token(self, session, side):
        return session.player1_token if side == 'p1' else session.player2_token

    def ready(self, session):
        for side in ('p1', 'p2'):
            session = perform_simulator_preparation(session, {
                'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
                'preparation_action': 'ready', 'seat': side, 'seat_token': self.token(session, side),
            })
        self.assertEqual(session.document['preparation']['status'], 'playing')
        return session

    def act(self, session, side, action_type):
        from battlelog.automatic_services import automatic_observation, perform_automatic_command

        action = next(a for a in automatic_observation(session, side, include_state=False)['legal_actions'] if a['type'] == action_type)
        return perform_automatic_command(session, {
            'command_id': str(uuid.uuid4()), 'action_id': action['action_id'], 'expected_version': session.version,
            'seat': side, 'seat_token': self.token(session, side),
        })

    def concede(self, session, side):
        for seat in ('p1', 'p2'):
            session = self.act(session, seat, 'confirm_opening_review')
        return self.act(session, side, 'concede')



class OnlineTournamentTests(OnlineTournamentFixture, TestCase):
    def test_round_start_creates_an_automatic_session_per_match(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)
        session = match.simulator_session
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, 'automatic')
        self.assertEqual(session.document['match'], {'format': 'single'})
        self.assertEqual(session.document['tournament']['match_id'], match.id)
        self.assertEqual(session.document['seat_users'], {'p1': match.player1.user_id, 'p2': match.player2.user_id})
        self.assertEqual({session.player1_name, session.player2_name}, {'player(Tester)', 'guest(Tester)'})
        # 계산기 세션은 만들지 않는다.
        from battlelog.models import BattleSession

        self.assertFalse(BattleSession.objects.filter(tournament_match=match).exists())

    def test_players_enter_their_own_seat_and_others_watch(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)
        session = match.simulator_session
        url = reverse('tournament:battleEntry', kwargs={'id': tournament.id, 'match_id': match.id})

        for user in (self.user, self.guest):
            self.client.force_login(user)
            side = self.seat(match, user)
            location = self.client.get(url)['Location']
            self.assertIn(f'seat={side}', location)
            self.assertIn(f'token={self.token(session, side)}', location)

        # 운영자는 카드 공개 운영자 관전으로, 그 밖의 사람은 일반 관전으로 들어간다.
        from battlelog.tournament_online import judge_token

        self.client.force_login(self.organizer)
        location = self.client.get(url)['Location']
        self.assertIn(f'game={session.view_token}', location)
        self.assertIn(f'seat=judge&token={judge_token(session)}', location)
        self.client.force_login(User.objects.create_user('stranger'))
        location = self.client.get(url)['Location']
        self.assertIn(f'game={session.view_token}', location)
        self.assertNotIn('token=', location)

        # 앱(/api/mobile/v1/)도 자기 좌석 주소를 절대 주소로 받는다. 참가자가 아니면 찾을 수 없다.
        from rest_framework.test import APIClient

        api = APIClient()
        app_url = f'/api/mobile/v1/tournaments/{tournament.id}/matches/{match.id}/battle'
        for user in (self.user, self.guest):
            api.force_authenticate(user)
            side = self.seat(match, user)
            response = api.post(app_url)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertTrue(response.data['url'].startswith('http'))
            self.assertIn(f'seat={side}&token={self.token(session, side)}', response.data['url'])
        api.force_authenticate(self.organizer)
        self.assertEqual(api.post(app_url).status_code, 404)

        # 상대 좌석 링크는 주지 않는다.
        envelope = serialize_simulator_session(session, 'p1', session.player1_token)
        self.assertEqual(envelope['player2_url'], '')
        self.assertEqual(envelope['tournament']['url'], reverse('tournament:detail', kwargs={'id': tournament.id}))

    def test_finished_single_game_reports_the_tournament_match(self):
        tournament = self.tournament()
        round_obj, match = self.start_round(tournament)
        session = self.ready(match.simulator_session)
        session = self.concede(session, 'p1')
        broadcast_simulator_session(session)

        match.refresh_from_db()
        self.assertEqual(match.status, TournamentMatch.STATUS_REPORTED)
        self.assertEqual(match.winner_id, match.player2_id)
        self.assertEqual((match.player1_score, match.player2_score), (0, 1))
        round_obj.refresh_from_db()
        self.assertEqual(round_obj.status, TournamentRound.STATUS_FINISHED)

        # 결과가 나온 뒤의 알림은 결과를 바꾸지 않는다.
        broadcast_simulator_session(session)
        match.refresh_from_db()
        self.assertEqual(match.winner_id, match.player2_id)

    def test_best_of_three_continues_until_a_player_takes_two_games(self):
        tournament = self.tournament(round_set_count=3)
        _, match = self.start_round(tournament)
        session = match.simulator_session
        self.assertEqual(session.document['match'], {'format': 'bestof', 'games': 3})

        session = self.concede(self.ready(session), 'p1')
        broadcast_simulator_session(session)
        match.refresh_from_db()
        self.assertEqual(match.status, TournamentMatch.STATUS_PENDING)
        self.assertEqual(match_view(session.document)['wins'], {'p1': 0, 'p2': 1})

        # 대회 대전은 다음 게임에서 덱을 바꿀 수 없다.
        session = perform_simulator_preparation(session, {
            'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
            'preparation_action': 'next_game', 'seat': 'p1', 'seat_token': session.player1_token,
        })
        with self.assertRaisesMessage(ValueError, '대회 대전은 제출한 덱으로만 진행합니다.'):
            perform_simulator_preparation(session, {
                'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
                'preparation_action': 'select_deck', 'seat': 'p1', 'seat_token': session.player1_token,
                'deck_id': self.deck.id,
            })

        session = self.concede(self.ready(session), 'p1')
        broadcast_simulator_session(session)
        match.refresh_from_db()
        self.assertEqual(match.status, TournamentMatch.STATUS_REPORTED)
        self.assertEqual(match.winner_id, match.player2_id)
        self.assertEqual((match.player1_score, match.player2_score), (0, 2))

    def test_players_cannot_report_online_results_by_hand(self):
        tournament = self.tournament()
        _, match = self.start_round(tournament)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('tournament:reportMatch', kwargs={'id': tournament.id, 'match_id': match.id}),
            {f'match_{match.id}_winner': str(match.player1_id), f'match_{match.id}_player1_score': 1, f'match_{match.id}_player2_score': 0},
        )
        self.assertEqual(response.status_code, 403)

    def test_detail_page_shows_entry_buttons(self):
        tournament = self.tournament()
        self.start_round(tournament)
        self.client.force_login(self.user)
        response = self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id}))
        self.assertContains(response, '대전 입장')
        self.assertNotContains(response, '계산기 대기')

    def test_mobile_payload_marks_online_matches(self):
        from mobile_api.tournaments import match_payload

        tournament = self.tournament()
        _, match = self.start_round(tournament)
        payload = match_payload(match, self.user)
        self.assertEqual(payload['play_mode'], 'online')
        self.assertFalse(payload['can_open_calculator'])
        self.assertFalse(payload['can_report'])
        self.assertTrue(payload['game_entry_path'])


class TournamentMatchFormatTests(TestCase):
    @staticmethod
    def document(fmt, winners, current=None):
        games = [{'state': {'engine': {'status': 'finished', 'winner': winner}}} for winner in winners]
        state = {'engine': {'status': 'finished', 'winner': current}} if current is not None else {'engine': {'status': 'playing'}}
        return {
            'match': fmt, 'games': games, 'state': state,
            'preparation': {'status': 'playing', 'game_number': len(winners) + 1},
        }

    def test_settings_follow_round_set_count(self):
        self.assertEqual(tournament_match_settings(1), {'format': 'single'})
        self.assertEqual(tournament_match_settings(5), {'format': 'bestof', 'games': 5})

    def test_best_of_view(self):
        fmt = tournament_match_settings(3)
        view = match_view(self.document(fmt, ['p1']))
        self.assertEqual((view['over'], view['wins_needed'], view['wins']), (False, 2, {'p1': 1, 'p2': 0}))
        view = match_view(self.document(fmt, ['p1'], current='p1'))
        self.assertEqual((view['over'], view['winner']), (True, 'p1'))
        # 무승부가 섞여 세 판을 다 치르면 승수가 많은 쪽, 같으면 무승부다.
        view = match_view(self.document(fmt, ['p1', ''], current='p2'))
        self.assertEqual((view['over'], view['winner']), (True, None))
        view = match_view(self.document(fmt, ['', ''], current='p2'))
        self.assertEqual((view['over'], view['winner']), (True, 'p2'))
        # 2판(짝수)은 1:1이면 무승부로 끝난다.
        view = match_view(self.document(tournament_match_settings(2), ['p1'], current='p2'))
        self.assertEqual((view['over'], view['winner'], view['wins_needed']), (True, None, 2))
