"""대전 화면의 프로필 패널과 카드 슬리브(player_profiles)."""

import json
import uuid

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from common.models import UserAchievement, UserData

from . import test_automatic_engine as engine_tests
from . import test_play_records as records
from . import test_play_rooms as rooms
from .models import LumenSimulatorSession, SimulatorGameRecord
from .play_practice import KEPT_DOCUMENT_KEYS
from .simulator_services import player_profiles, serialize_simulator_session


class PlayerProfileTests(TestCase):
    setUp_regulation = records.PlayRecordTests.setUp_regulation
    setUp = records.PlayRecordTests.setUp
    start = records.PlayRecordTests.start

    def test_every_role_sees_both_profiles(self):
        UserAchievement.objects.create(user=self.user, key='first_battle')
        UserData.objects.create(user=self.user, panel='arena', sleeve='lumen')
        session = self.start()
        for seat, token in (('p1', session.player1_token), ('p2', session.player2_token), ('', '')):
            profiles = serialize_simulator_session(session, seat, token)['player_profiles']
            self.assertEqual(profiles['p1']['panel']['key'], 'arena')
            self.assertIn('lumen.webp', profiles['p1']['sleeve']['background'])
            # 꾸미지 않은 플레이어는 기본값이고, 화면이 원래 모양으로 그린다.
            self.assertEqual(profiles['p2']['panel'], {'key': 'default', 'name': '기본', 'accent': '#e0b45b', 'background': ''})
            self.assertEqual(profiles['p2']['sleeve']['background'], '')

    def test_profiles_survive_deck_preparation_and_do_not_change_mid_match(self):
        """``start``는 두 사람이 준비를 마친 뒤의 세션이다(문서를 새로 만든다)."""
        UserAchievement.objects.create(user=self.user, key='first_battle')
        UserData.objects.create(user=self.user, panel='arena', sleeve='lumen')
        session = self.start()
        self.assertEqual(session.document['preparation']['status'], 'playing')
        UserData.objects.filter(user=self.user).update(panel='duel', sleeve='default')
        profile = serialize_simulator_session(session, 'p1', session.player1_token)['player_profiles']['p1']
        self.assertEqual((profile['panel']['key'], profile['sleeve']['key']), ('arena', 'lumen'))
        self.assertIn('player_cards', KEPT_DOCUMENT_KEYS)

    def test_sleeve_follows_the_character_of_each_game(self):
        """캐릭터별 슬리브는 그 자리의 지금 캐릭터를 따른다. 다음 게임을 준비할 때는 새로 고른 덱의 캐릭터다."""
        session = self.start()
        character = session.document['state']['players']['p1']['character']['id']
        card = {'name': 'x', 'sleeve': 'default', 'character_sleeves': {str(character): 'lumen'}}
        document = {**session.document, 'player_cards': {'p1': card}}
        self.assertEqual(player_profiles(document)['p1']['sleeve']['key'], 'lumen')
        preparation = {'status': 'editing', 'players': {'p1': {'registered': {'character_id': 999999}}}}
        self.assertEqual(player_profiles({**document, 'preparation': preparation})['p1']['sleeve']['key'], 'default')

    def test_match_name_wins_over_the_account_name(self):
        profiles = serialize_simulator_session(self.start(), '', '')['player_profiles']
        self.assertEqual((profiles['p1']['name'], profiles['p2']['name']), ('A', 'B'))

    def test_profiles_do_not_expose_account_ids(self):
        session = self.start()
        payload = json.dumps(serialize_simulator_session(session, 'p1', session.player1_token)['player_profiles'])
        self.assertNotIn(str(self.guest.email or 'no-email'), payload)
        self.assertNotIn('"id"', payload)

    def test_unlocks_can_be_read_with_the_seat_token(self):
        """앱의 대전 화면(WebView)은 로그인이 없다. 자리 토큰으로 그 자리 계정의 해금만 본다."""
        session = self.start()
        SimulatorGameRecord.objects.create(
            token=str(uuid.uuid4()), player1_user=self.user, player2_controller='ai', winner='p1', status='finished',
        )

        def ask(seat, token, **extra):
            body = {'game': session.view_token, 'seat': seat, 'seat_token': token, **extra}
            return Client().post(reverse('common:unlocks'), json.dumps(body), content_type='application/json').json()

        mine = [item['key'] for item in ask('p1', session.player1_token)['unlocks']]
        self.assertIn('first_battle', mine)
        self.assertNotIn('first_battle', [item['key'] for item in ask('p2', session.player2_token)['unlocks']])
        self.assertEqual(ask('p1', session.player2_token)['unlocks'], [])
        self.assertEqual(ask('p1', 'wrong')['unlocks'], [])
        ask('p1', session.player1_token, seen=mine)
        self.assertEqual(ask('p1', session.player1_token)['unlocks'], [])

    def test_old_sessions_and_guests_have_no_profile(self):
        session = self.start(seat_users={})
        self.assertEqual(serialize_simulator_session(session, '', '')['player_profiles'], {'p1': None, 'p2': None})


class RoomProfileTests(TestCase):
    setUp = engine_tests.SimulatorAIHTTPTests.setUp
    post = rooms.PlayRoomTests.post

    def test_waiting_room_shows_profiles_of_signed_in_players(self):
        user = User.objects.create_user('room-host')
        UserAchievement.objects.create(user=user, key='tournament_host')
        UserData.objects.create(user=user, panel='stage', sleeve='color-3')
        host = Client()
        host.force_login(user)
        created = self.post(host, 'playRoomCreate', {'deck_id': self.decks[0].id}).json()
        code = created['room']['code']
        joined = self.post(Client(), 'playRoomJoin', {'deck_id': self.decks[1].id}, code=code).json()
        seats = joined['room']['seats']
        self.assertEqual(seats['host']['profile']['panel']['key'], 'stage')
        self.assertEqual(seats['host']['profile']['name'], 'room-host')
        self.assertIsNone(seats['guest']['profile'])

    def test_ai_seat_has_no_profile(self):
        user = User.objects.create_user('ai-challenger')
        client = Client()
        client.force_login(user)
        response = self.post(client, 'playNew', {
            'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'ai',
        }).json()
        self.assertTrue(response['ok'], response)
        session = LumenSimulatorSession.objects.get(view_token=response['view_token'])
        profiles = serialize_simulator_session(session, 'p1', session.player1_token)['player_profiles']
        self.assertEqual(profiles['p1']['name'], 'ai-challenger')
        self.assertIsNone(profiles['p2'])
