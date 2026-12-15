"""랜덤 관전(play_watch.py): 진행 중인 게임 하나를 골라 관전자 주소를 주고, 비공개 카드는 가린다."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import LumenSimulatorSession
from .play_records import capture
from .simulator_services import serialize_simulator_session
from . import test_play_records as records


class RandomWatchTests(TestCase):
    setUp_regulation = records.PlayRecordTests.setUp_regulation
    setUp = records.PlayRecordTests.setUp
    start = records.PlayRecordTests.start
    act = records.PlayRecordTests.act
    concede = records.PlayRecordTests.concede

    def watch(self, client=None, **query):
        return (client or Client()).get(reverse('battlelog:playWatchRandom'), query)

    def live(self, client=None):
        return (client or Client()).get(reverse('battlelog:playQuickStatus')).json()['live']

    def test_no_live_game(self):
        response = self.watch()
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.json()['ok'])
        self.assertEqual(self.live(), 0)

    def test_random_watch_gives_a_viewer_url_without_seat_tokens(self):
        session = self.start()
        capture(session)
        self.assertEqual(self.live(), 1)
        data = self.watch().json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['view_token'], session.view_token)
        query = parse_qs(urlparse(data['url']).query)
        self.assertEqual(query, {'game': [session.view_token]})
        self.assertNotIn(session.player1_token, str(data))
        self.assertNotIn(session.player2_token, str(data))
        self.assertTrue(data['p1']['name'].startswith('A') and data['p2']['name'].startswith('B'))

        # 관전자 시점에서는 어느 쪽의 손패도 보이지 않는다.
        envelope = serialize_simulator_session(session, '', '')
        self.assertEqual(envelope['role'], 'viewer')
        for side in ('p1', 'p2'):
            zones = envelope['state']['players'][side]['zones']
            self.assertTrue(zones['hand'])
            self.assertTrue(all(card['hidden'] for card in zones['hand']), side)
            self.assertFalse(any(card.get('card_id') for card in zones['hand']), side)

    def test_my_own_game_finished_and_stale_games_are_skipped(self):
        session = self.start()
        capture(session)
        client = Client()
        client.force_login(self.user)
        self.assertEqual(self.watch(client).status_code, 404)  # 내가 앉은 게임
        self.assertEqual(self.live(client), 0)

        LumenSimulatorSession.objects.filter(id=session.id).update(updated_at=timezone.now() - timedelta(minutes=30))
        self.assertEqual(self.watch().status_code, 404)  # 오래 멈춘 게임

        LumenSimulatorSession.objects.filter(id=session.id).update(updated_at=timezone.now())
        session.refresh_from_db()
        session = self.concede(session, 'p1')
        capture(session)
        self.assertEqual(self.watch().status_code, 404)  # 끝난 게임

    def test_exclude_picks_another_game_when_there_is_one(self):
        other = User.objects.create_user('other')
        first = self.start()
        second = self.start(seat_users={'p1': other.id, 'p2': self.guest.id})
        capture(first)
        capture(second)
        self.assertEqual(self.live(), 2)
        for _ in range(5):
            self.assertEqual(self.watch(exclude=first.view_token).json()['view_token'], second.view_token)
        # 지금 보던 게임밖에 없으면 다시 주지 않는다.
        self.concede(second, 'p1')
        capture(second)
        self.assertEqual(self.watch(exclude=first.view_token).status_code, 404)
        self.assertEqual(self.watch().json()['view_token'], first.view_token)
