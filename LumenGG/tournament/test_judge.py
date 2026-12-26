"""온라인 대회 운영자(저지) 조치(battlelog/tournament_judge.py)."""

import copy
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from battlelog.automatic_services import reconcile_automatic_session
from battlelog.models import LumenSimulatorSession
from battlelog.realtime import broadcast_simulator_session
from battlelog.tournament_judge import JudgeError, perform_judge_action, record_turn_snapshot

from .models import TournamentMatch, TournamentRound
from .test_online import OnlineTournamentFixture


class JudgeTests(OnlineTournamentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.event = self.tournament()
        self.round, self.match = self.start_round(self.event)
        session = self.ready(self.match.simulator_session)
        for seat in ('p1', 'p2'):
            session = self.act(session, seat, 'confirm_opening_review')
        self.session = session

    def judge(self, action, **data):
        session = perform_judge_action(self.session, self.organizer, action, data)
        broadcast_simulator_session(session)
        self.session = session
        return session

    def state(self):
        self.session.refresh_from_db()
        return self.session.document['state']

    def test_only_operators_can_judge(self):
        with self.assertRaises(PermissionDenied):
            perform_judge_action(self.session, self.user, 'set_player', {'side': 'p1', 'hp': '1'})
        url = reverse('tournament:judge', kwargs={'id': self.event.id, 'match_id': self.match.id})
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.organizer)
        response = self.client.get(url)
        self.assertContains(response, '수동 모드로 전환')
        self.assertContains(response, 'Technique')  # 비공개 카드까지 보인다
        response = self.client.post(url, {'action': 'set_player', 'side': 'p2', 'hp': '777'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.state()['players']['p2']['hp'], 777)

    def test_board_edits_change_state_and_leave_a_record(self):
        self.judge('set_player', side='p1', hp='1234', fp='3')
        self.judge('set_state', side='p2', key='judge_flag', value='true', count='2')
        hand_card = self.state()['players']['p1']['zones']['hand'][0]
        self.judge('move_card', card=hand_card['instance_id'], zone='break')
        self.judge('create_card', side='p2', code=self.cards[20].code, zone='lumen', face='up')

        state = self.state()
        self.assertEqual((state['players']['p1']['hp'], state['players']['p1']['fp']), (1234, 3))
        self.assertEqual(state['players']['p2']['passive_state']['judge_flag']['value'], True)
        self.assertEqual(state['players']['p2']['passive_state']['judge_flag']['count'], 2)
        self.assertIn(hand_card['instance_id'], [c['instance_id'] for c in state['players']['p1']['zones']['break']])
        self.assertIn(self.cards[20].code, [c.get('code') for c in state['players']['p2']['zones']['lumen']])
        document = self.session.document
        self.assertEqual(len(document['judge_log']), 4)
        self.assertEqual(document['judge_log'][0]['user'], 'organizer')
        self.assertEqual(sum(1 for e in document['events'] if e['type'] == 'judge_action'), 4)

    def test_rewind_restores_the_start_of_an_earlier_turn(self):
        hp = self.state()['players']['p1']['hp']
        # 2턴 시작 상태를 만들어 남긴다(실제 진행 대신 턴 번호만 바꾼다).
        document = copy.deepcopy(self.session.document)
        document['state']['turn'] = 2
        document['state']['players']['p1']['hp'] = hp - 300
        record_turn_snapshot(document, document['state'], len(document['events']))
        LumenSimulatorSession.objects.filter(pk=self.session.pk).update(document=document)
        self.session.refresh_from_db()

        self.judge('set_player', side='p1', hp='5')
        self.judge('rewind', turns='0')
        self.assertEqual((self.state()['turn'], self.state()['players']['p1']['hp']), (2, hp - 300))
        self.judge('rewind', turns='1')
        self.assertEqual((self.state()['turn'], self.state()['players']['p1']['hp']), (1, hp))
        with self.assertRaisesMessage(JudgeError, '1턴 전 기록이 없습니다'):
            self.judge('rewind', turns='1')

    def test_rewinding_a_finished_match_reopens_the_tournament_result(self):
        self.session = self.act(self.session, 'p1', 'concede')
        broadcast_simulator_session(self.session)
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_REPORTED)
        self.judge('rewind', turns='0')
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_PENDING)
        self.assertIsNone(self.match.winner_id)
        self.assertEqual(self.state()['engine']['status'], 'running')

    def test_game_result_reports_the_match_except_double_loss(self):
        self.judge('game_result', result='double_loss')
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_PENDING)
        self.assertEqual(self.state()['engine']['reason'], 'judge_double_loss')

        self.judge('rewind', turns='0')
        side = self.seat(self.match, self.guest)
        self.judge('game_result', result=side)
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_REPORTED)
        self.assertEqual(self.match.winner.user_id, self.guest.id)

    def test_sudden_death_and_bulk_sudden_death(self):
        self.judge('sudden_death')
        # 새 게임처럼 패·리스트·사이드 덱을 다시 고른다.
        self.assertEqual(self.session.document['preparation']['status'], 'editing')
        for action in ('sudden_death', 'manual_mode'):
            with self.assertRaisesMessage(JudgeError, '준비 중'):
                self.judge(action)
        self.session = self.ready(self.session)
        state = self.state()
        self.assertTrue(state['engine']['sudden_death'])
        self.assertEqual([state['players'][s]['hp'] for s in ('p1', 'p2')], [1000, 1000])
        with self.assertRaisesMessage(JudgeError, '이미 서든 데스 중입니다.'):
            self.judge('sudden_death')

        # 서든 데스 시작 시점과 그 전 턴으로 되돌릴 수 있다.
        self.judge('set_player', side='p1', hp='10')
        self.judge('rewind', turns='0')
        self.assertEqual(self.state()['players']['p1']['hp'], 1000)
        self.judge('rewind', turns='1')
        self.assertFalse(self.state()['engine'].get('sudden_death'))

    def test_bulk_sudden_death_converts_running_tables(self):
        TournamentRound.objects.filter(pk=self.round.pk).update(started_at=timezone.now() - timedelta(hours=2))
        self.client.force_login(self.organizer)
        response = self.client.post(reverse('tournament:roundSuddenDeath', kwargs={'id': self.event.id, 'round_id': self.round.id}), follow=True)
        self.assertContains(response, '서든 데스로 전환했습니다')
        self.assertTrue(self.state()['engine']['sudden_death_setup'])
        self.assertTrue(self.session.document['preparation']['sudden_death'])

    def test_ready_limit_warns_once_then_ends_in_a_double_loss(self):
        self.judge('ready_limit', seconds='30')
        clock = self.state()['engine']['clock']
        self.assertEqual((clock['kind'], clock['owner'], clock['duration_seconds']), ('ready', 'both', 30))

        later = timezone.now() + timedelta(minutes=2)
        with patch('battlelog.automatic_services.timezone.now', return_value=later):
            self.session = reconcile_automatic_session(self.session)
        state = self.state()
        self.assertEqual(state['engine']['status'], 'running')
        self.assertTrue(any(e['type'] == 'judge_ready_warning' for e in self.session.document['events']))
        self.assertEqual(state['engine']['clock']['owner'], 'both')

        with patch('battlelog.automatic_services.timezone.now', return_value=later + timedelta(minutes=2)):
            self.session = reconcile_automatic_session(self.session)
        broadcast_simulator_session(self.session)
        engine = self.state()['engine']
        self.assertEqual((engine['status'], engine['winner'], engine['reason']), ('finished', None, 'ready_delay_double_loss'))
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_PENDING)

    def test_ready_limit_needs_both_players_unready(self):
        self.session = self.act(self.session, 'p1', 'ready_card')
        with self.assertRaisesMessage(JudgeError, '양쪽 모두 아직 레디하지 않은'):
            self.judge('ready_limit')

    def test_manual_mode_lets_players_play_on_and_next_game_is_automatic_again(self):
        from battlelog.simulator_services import perform_simulator_action, serialize_simulator_session

        before = self.session.document.get('archived_event_count', 0) + len(self.session.document['events'])
        session = self.judge('manual_mode')
        self.assertEqual(session.mode, 'manual')
        self.assertIsNone(session.automation_failure or None)
        self.assertEqual(session.document['archived_event_count'] + len(session.document['events']), before + 1)
        envelope = serialize_simulator_session(session, 'p1', session.player1_token)
        self.assertIsNone(envelope['automation_failure'])

        # 플레이어가 직접 보드를 조작하고, 운영자는 수동 모드에서도 같은 도구를 쓴다.
        session = perform_simulator_action(session, {'action': 'hp', 'seat': 'p1', 'seat_token': session.player1_token, 'payload': {'target': 'p2', 'amount': -100}})
        self.session = session
        self.judge('set_player', side='p1', fp='2')
        self.judge('create_card', side='p1', code=self.cards[21].code, zone='hand', face='down')
        self.assertEqual(self.state()['players']['p1']['fp'], 2)
        self.assertIn(self.cards[21].id, [c.get('card_id') for c in self.state()['players']['p1']['zones']['hand']])
        with self.assertRaisesMessage(JudgeError, '자동 모드 게임에서만'):
            self.judge('rewind', turns='0')

        self.judge('game_result', result='p1')
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, TournamentMatch.STATUS_REPORTED)
        self.assertEqual(self.match.winner_id, self.match.player1_id)


class JudgeWatchTests(OnlineTournamentFixture, TestCase):
    """운영자 관전: 카드 공개 전환과 이전·다음 테이블 이동."""

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import User

        from .models import TournamentDeckSubmission, TournamentParticipant

        self.event = self.tournament()
        for name in ('third', 'fourth'):
            participant = TournamentParticipant.objects.create(
                tournament=self.event, user=User.objects.create_user(name), deck=self.deck,
            )
            TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
        from .services import create_round

        self.round = create_round(self.event, TournamentRound.STAGE_SWISS)
        self.matches = list(self.round.matches.select_related('simulator_session').order_by('table_no'))
        self.assertEqual(len(self.matches), 2)
        session = self.ready(self.matches[0].simulator_session)
        for seat in ('p1', 'p2'):
            session = self.act(session, seat, 'confirm_opening_review')
        self.session = session

    @staticmethod
    def hand(envelope, side):
        return envelope['state']['players'][side]['zones']['hand']

    def test_reveal_shows_both_hands_and_hidden_matches_a_spectator(self):
        from battlelog.simulator_services import serialize_simulator_session
        from battlelog.tournament_online import judge_token

        token = judge_token(self.session)
        revealed = serialize_simulator_session(self.session, 'judge', token)
        hidden_token = judge_token(self.session, reveal=False)
        hidden = serialize_simulator_session(self.session, 'judge-hidden', hidden_token)
        spectator = serialize_simulator_session(self.session)
        forged = serialize_simulator_session(self.session, 'judge', 'x' * 64)
        # 카드 비공개 링크의 자리만 'judge'로 바꿔서는 카드를 볼 수 없다.
        swapped = serialize_simulator_session(self.session, 'judge', hidden_token)
        self.assertNotEqual(token, hidden_token)
        self.assertNotIn('judge', swapped['tournament'])

        for side in ('p1', 'p2'):
            self.assertTrue(self.hand(revealed, side))
            self.assertTrue(all(not card['hidden'] for card in self.hand(revealed, side)))
            self.assertTrue(all(card['hidden'] for card in self.hand(spectator, side)))
            self.assertEqual(self.hand(hidden, side), self.hand(spectator, side))
            self.assertEqual(self.hand(forged, side), self.hand(spectator, side))
            self.assertEqual(self.hand(swapped, side), self.hand(spectator, side))
        # 운영자 관전은 관전자일 뿐 조작할 수 없다.
        self.assertEqual(revealed['role'], 'viewer')
        self.assertFalse(revealed['can_submit_commands'])
        self.assertEqual(revealed['legal_actions'], [])
        self.assertTrue(revealed['tournament']['judge']['reveal'])
        self.assertFalse(hidden['tournament']['judge']['reveal'])
        self.assertNotIn('judge', spectator['tournament'])
        self.assertNotIn('judge', forged['tournament'])
        # 비공개 이벤트(손패 확인 등)도 운영자에게는 그대로 보인다.
        self.assertFalse(any(event['type'] == 'private_event' for event in revealed['events']))

    def test_navigation_links_neighbour_tables_with_the_same_reveal_setting(self):
        from battlelog.simulator_services import serialize_simulator_session
        from battlelog.tournament_online import judge_token, judge_watch_url

        first, second = (match.simulator_session for match in self.matches)

        def watch(match, reveal):
            url = reverse('tournament:judgeWatch', kwargs={'id': self.event.id, 'match_id': match.id})
            return f'{url}?reveal={reveal}'

        judge = serialize_simulator_session(first, 'judge', judge_token(first))['tournament']['judge']
        self.assertIsNone(judge['previous'])
        self.assertEqual(judge['next'], {'table': self.matches[1].table_label, 'url': watch(self.matches[1], 1)})
        self.assertEqual(judge['toggle_url'], watch(self.matches[0], 0))
        self.assertEqual(judge['judge_url'], reverse('tournament:judge', kwargs={'id': self.event.id, 'match_id': self.matches[0].id}))

        judge = serialize_simulator_session(second, 'judge-hidden', judge_token(second, reveal=False))['tournament']['judge']
        self.assertEqual(judge['toggle_url'], watch(self.matches[1], 1))
        self.assertEqual(judge['previous'], {'table': self.matches[0].table_label, 'url': watch(self.matches[0], 0)})
        self.assertIsNone(judge['next'])
        # 다른 세션의 운영자 토큰으로는 들어갈 수 없다.
        self.assertNotIn('judge', serialize_simulator_session(second, 'judge', judge_token(first))['tournament'])

        # 링크는 운영자만 따라갈 수 있고, 세션이 없어졌으면 새로 만들어 그 운영자 관전으로 보낸다.
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(watch(self.matches[1], 1)).status_code, 403)
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(watch(self.matches[1], 0))['Location'], judge_watch_url(second, False))
        TournamentMatch.objects.filter(pk=self.matches[1].pk).update(simulator_session=None)
        location = self.client.get(watch(self.matches[1], 1))['Location']
        recreated = TournamentMatch.objects.get(pk=self.matches[1].pk).simulator_session
        self.assertNotEqual(recreated.pk, second.pk)
        self.assertEqual(location, judge_watch_url(recreated, True))

    def test_judge_page_links_watch_modes_and_tables(self):
        from battlelog.tournament_online import judge_watch_url

        self.client.force_login(self.organizer)
        response = self.client.get(reverse('tournament:judge', kwargs={'id': self.event.id, 'match_id': self.matches[0].id}))
        self.assertContains(response, judge_watch_url(self.matches[0].simulator_session, True).replace('&', '&amp;'))
        self.assertContains(response, judge_watch_url(self.matches[0].simulator_session, False).replace('&', '&amp;'))
        self.assertContains(response, reverse('tournament:judge', kwargs={'id': self.event.id, 'match_id': self.matches[1].id}))
        self.assertContains(response, '이전 테이블 없음')

    def test_only_the_organizer_sees_hidden_cards(self):
        """스태프 운영자도 관전은 카드 비공개로만, 양쪽 카드가 보이는 저지 화면은 대회 생성자만."""
        from battlelog.tournament_online import judge_watch_url

        staff = User.objects.create_user('staff-judge', is_staff=True)
        match = self.matches[0]
        session = match.simulator_session
        watch = reverse('tournament:judgeWatch', kwargs={'id': self.event.id, 'match_id': match.id})
        entry = reverse('tournament:battleEntry', kwargs={'id': self.event.id, 'match_id': match.id})
        judge = reverse('tournament:judge', kwargs={'id': self.event.id, 'match_id': match.id})
        detail = reverse('tournament:detail', kwargs={'id': self.event.id})

        self.client.force_login(staff)
        self.assertEqual(self.client.get(f'{watch}?reveal=1')['Location'], judge_watch_url(session, False))
        self.assertEqual(self.client.get(entry)['Location'], judge_watch_url(session, False))
        self.assertEqual(self.client.get(judge).status_code, 403)
        self.assertNotContains(self.client.get(detail), judge)
        from rest_framework.test import APIClient

        api = APIClient()
        api.force_authenticate(staff)
        response = api.post(f'/api/mobile/v1/tournaments/{self.event.id}/matches/{match.id}/watch', {'reveal': True}, format='json')
        self.assertTrue(response.data['url'].endswith(judge_watch_url(session, False)))

        # 다른 참가자는 일반 관전 화면(카드 비공개)으로만 들어간다.
        other = User.objects.create_user('spectator')
        self.client.force_login(other)
        location = self.client.get(entry)['Location']
        self.assertNotIn('judge', location)

        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(f'{watch}?reveal=1')['Location'], judge_watch_url(session, True))
        self.assertEqual(self.client.get(entry)['Location'], judge_watch_url(session, True))
        self.assertEqual(self.client.get(judge).status_code, 200)
        self.assertContains(self.client.get(detail), judge)
