"""방 · 퀵 매치(play_rooms.py): 각 플레이어가 자기 덱만 골라 사람끼리 대전을 만든다."""

import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from deck.models import Deck

from .models import LumenSimulatorSession, SimulatorRoom
from . import test_automatic_engine as engine_tests


class PlayRoomTests(TestCase):
    # 검증된 릴리스, AI 정책, 공개 덱 두 개(self.decks)
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def post(self, client, name, body=None, **kwargs):
        return client.post(
            reverse(f'battlelog:{name}', kwargs=kwargs or None),
            data=json.dumps(body or {}), content_type='application/json',
        )

    def test_room_starts_when_both_players_choose_their_own_deck_and_ready(self):
        host, guest = Client(), Client()
        created = self.post(host, 'playRoomCreate', {'deck_id': self.decks[0].id}).json()
        code, host_token = created['room']['code'], created['token']
        self.assertEqual(created['room']['seat'], 'host')
        self.assertFalse(created['room']['seats']['guest']['present'])

        joined = self.post(guest, 'playRoomJoin', {'deck_id': self.decks[1].id}, code=code).json()
        guest_token = joined['token']
        self.assertEqual(joined['room']['seat'], 'guest')
        # 상대 덱은 캐릭터만 보인다.
        self.assertNotIn('id', joined['room']['seats']['host']['deck'])
        self.assertEqual(joined['room']['seats']['guest']['deck']['id'], self.decks[1].id)

        self.post(host, 'playRoomReady', {'token': host_token, 'ready': True}, code=code)
        started = self.post(guest, 'playRoomReady', {'token': guest_token, 'ready': True}, code=code).json()

        self.assertEqual(started['room']['status'], 'started', started)
        room = SimulatorRoom.objects.get(code=code)
        session = room.session
        self.assertEqual(session.player1_controller, LumenSimulatorSession.CONTROLLER_HUMAN)
        self.assertEqual(session.player2_controller, LumenSimulatorSession.CONTROLLER_HUMAN)
        # 각자 자기 좌석 주소만 받는다.
        self.assertIn(f'seat=p2&token={session.player2_token}', started['room']['play_url'])
        host_view = self.post(host, 'playRoomState', {'token': host_token}, code=code).json()
        self.assertIn(f'seat=p1&token={session.player1_token}', host_view['room']['play_url'])
        stranger = self.post(Client(), 'playRoomState', {'token': 'nope'}, code=code).json()
        self.assertNotIn('play_url', stranger['room'])

    def test_changing_deck_clears_ready_and_full_room_rejects_third_player(self):
        host = Client()
        created = self.post(host, 'playRoomCreate', {'deck_id': self.decks[0].id}).json()
        code, token = created['room']['code'], created['token']
        self.post(host, 'playRoomReady', {'token': token, 'ready': True}, code=code)
        changed = self.post(host, 'playRoomDeck', {'token': token, 'deck_id': self.decks[1].id}, code=code).json()
        self.assertFalse(changed['room']['seats']['host']['ready'])

        self.post(Client(), 'playRoomJoin', {}, code=code)
        third = self.post(Client(), 'playRoomJoin', {}, code=code)
        self.assertEqual(third.status_code, 400)
        self.assertIn('이미 상대가', third.json()['error'])

    def test_private_deck_of_another_user_cannot_be_used_in_a_room(self):
        other = User.objects.create_user(username='room-other', password='pw')
        private = Deck.objects.create(
            name='private', author=other, character=self.decks[0].character,
            visibility=Deck.VISIBILITY_PRIVATE,
        )
        response = self.post(Client(), 'playRoomCreate', {'deck_id': private.id})
        self.assertEqual(response.status_code, 400)
        self.assertIn('권한', response.json()['error'])

    def test_quick_match_pairs_two_waiting_players(self):
        first, second = Client(), Client()
        waiting = self.post(first, 'playQuick', {'deck_id': self.decks[0].id}).json()
        self.assertEqual(waiting['room']['status'], 'waiting')
        self.assertEqual(waiting['room']['kind'], 'quick')

        matched = self.post(second, 'playQuick', {'deck_id': self.decks[1].id}).json()
        self.assertEqual(matched['room']['code'], waiting['room']['code'])
        self.assertEqual(matched['room']['status'], 'started')
        self.assertIn('seat=p2', matched['room']['play_url'])

        polled = self.post(first, 'playRoomState', {'token': waiting['token']}, code=waiting['room']['code']).json()
        self.assertIn('seat=p1', polled['room']['play_url'])

    def test_quick_match_menu_shows_how_many_players_are_waiting(self):
        status = Client().get(reverse('battlelog:playQuickStatus')).json()
        self.assertEqual(status, {'ok': True, 'waiting': 0, 'formats': {'single': 0, 'bo3': 0, 'endless': 0}, 'live': 0})

        waiting = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id}).json()
        self.assertEqual(waiting['room']['quick_waiting'], 1)
        self.assertEqual(Client().get(reverse('battlelog:playQuickStatus')).json()['waiting'], 1)

        # 화면이 소식이 없는 대기자는 세지 않는다(짝을 짓는 기준과 같다).
        SimulatorRoom.objects.filter(code=waiting['room']['code']).update(
            host_seen_at=timezone.now() - timedelta(minutes=5),
        )
        self.assertEqual(Client().get(reverse('battlelog:playQuickStatus')).json()['waiting'], 0)

    def test_quick_match_skips_players_who_stopped_waiting(self):
        stale = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id}).json()
        SimulatorRoom.objects.filter(code=stale['room']['code']).update(
            host_seen_at=timezone.now() - timedelta(minutes=5),
        )
        fresh = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id}).json()
        self.assertNotEqual(fresh['room']['code'], stale['room']['code'])
        self.assertEqual(fresh['room']['status'], 'waiting')

    def test_quick_match_pairs_only_players_who_chose_the_same_format(self):
        single = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id, 'format': 'single'}).json()
        bo3 = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'format': 'bo3'}).json()
        self.assertEqual(bo3['room']['status'], 'waiting')
        self.assertNotEqual(bo3['room']['code'], single['room']['code'])
        self.assertEqual(bo3['room']['quick_waiting'], 1)
        status = Client().get(reverse('battlelog:playQuickStatus')).json()
        self.assertEqual(status['waiting'], 2)
        self.assertEqual(status['formats'], {'single': 1, 'bo3': 1, 'endless': 0})
        matched = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'format': 'bo3'}).json()
        self.assertEqual(matched['room']['code'], bo3['room']['code'])
        self.assertEqual(matched['room']['status'], 'started')
        room = SimulatorRoom.objects.get(code=bo3['room']['code'])
        self.assertEqual(room.options['format'], 'bo3')
        bad = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id, 'format': 'bo5'})
        self.assertEqual(bad.status_code, 400)

    def test_quick_match_with_several_formats_pairs_with_any_overlap(self):
        """상관없는 사람은 여러 방식을 고르고, 하나라도 겹치는 상대와 짝을 짓는다."""
        both = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id, 'formats': ['bo3', 'endless']}).json()
        self.assertEqual(both['room']['options']['formats'], ['bo3', 'endless'])
        self.assertNotIn('format', both['room']['options'])
        status = Client().get(reverse('battlelog:playQuickStatus')).json()
        # 여러 방식을 고른 사람은 방식별로 한 번씩, 전체로는 한 번 센다.
        self.assertEqual(status, {'ok': True, 'waiting': 1, 'formats': {'single': 0, 'bo3': 1, 'endless': 1}, 'live': 0})
        single = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'formats': ['single']}).json()
        self.assertEqual(single['room']['status'], 'waiting')
        self.assertEqual(single['room']['quick_waiting'], 1)
        self.assertEqual(Client().get(reverse('battlelog:playQuickStatus')).json()['waiting'], 2)
        # 셋 다 괜찮은 사람은 가장 오래 기다린 사람과 짝을 짓고, 겹치는 방식 중 앞선 것을 쓴다.
        anything = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'formats': ['endless', 'single', 'bo3']}).json()
        self.assertEqual(anything['room']['code'], both['room']['code'])
        self.assertEqual(anything['room']['status'], 'started')
        room = SimulatorRoom.objects.get(code=both['room']['code'])
        self.assertEqual(room.options['format'], 'bo3')
        # 쉼표로 이은 문자열도 받고, 잘못된 방식이 섞이면 거절한다.
        loose = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id, 'formats': 'endless,single'}).json()
        self.assertEqual(loose['room']['code'], single['room']['code'])
        self.assertEqual(SimulatorRoom.objects.get(code=single['room']['code']).options['format'], 'single')
        bad = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id, 'formats': ['bo3', 'bo5']})
        self.assertEqual(bad.status_code, 400)

    def test_site_start_page_is_the_game_client_lobby(self):
        response = self.client.get(reverse('battlelog:simulatorStart'))
        self.assertContains(response, 'play/play.js')
        legacy = self.client.get(reverse('battlelog:simulatorStart') + '?legacy=1')
        self.assertNotContains(legacy, 'play/play.js')

    def test_lobby_has_site_navbar_but_game_screen_is_full_screen(self):
        for name in ('simulatorStart', 'play'):
            lobby = self.client.get(reverse(f'battlelog:{name}'))
            self.assertContains(lobby, 'data-v2-header')
            self.assertContains(lobby, 'play-lobby-page')
        game = self.client.get(reverse('battlelog:play') + '?game=abc&seat=p1&token=x')
        self.assertContains(game, 'play/play.js')
        self.assertNotContains(game, 'data-v2-header')
        # 리플레이도 대전판을 화면 전체에 그린다(머리글이 있으면 체력 등이 잘린다).
        replay = self.client.get(reverse('battlelog:play') + '?replay=abc&seat=p1')
        self.assertContains(replay, 'play/play.js')
        self.assertNotContains(replay, 'data-v2-header')
