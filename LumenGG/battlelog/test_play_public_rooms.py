"""공개 방(play_rooms.py): 로비의 공개 방 목록과, 퀵 매치가 공개 방의 빈자리로 배정하는 흐름."""

import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import SimulatorRoom
from . import play_rooms
from . import test_automatic_engine as engine_tests


class PublicRoomTests(TestCase):
    # 검증된 릴리스, AI 정책, 공개 덱 두 개(self.decks)
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def post(self, client, name, body=None, **kwargs):
        return client.post(
            reverse(f'battlelog:{name}', kwargs=kwargs or None),
            data=json.dumps(body or {}), content_type='application/json',
        )

    def listed(self, client=None):
        response = (client or Client()).get(reverse('battlelog:playPublicRooms'))
        self.assertEqual(response.status_code, 200)
        return [row['code'] for row in response.json()['rooms']]

    def create(self, *, public, deck=0, ready=False, **body):
        client = Client()
        created = self.post(client, 'playRoomCreate', {
            'deck_id': self.decks[deck].id if deck is not None else None, 'public': public, **body,
        }).json()
        if ready:
            self.post(client, 'playRoomReady', {'token': created['token'], 'ready': True}, code=created['room']['code'])
        return client, created

    def test_only_public_waiting_rooms_are_listed(self):
        _, private = self.create(public=False)
        _, public = self.create(public=True)
        self.assertFalse(private['room']['public'])
        self.assertTrue(public['room']['public'])

        rows = Client().get(reverse('battlelog:playPublicRooms')).json()['rooms']
        self.assertEqual([row['code'] for row in rows], [public['room']['code']])
        row = rows[0]
        self.assertEqual(row['character'], self.decks[0].character.name)
        self.assertEqual(row['mode'], 'automatic')
        self.assertIn('created_at', row)
        # 목록에는 토큰·덱 구성이 실리지 않는다.
        self.assertNotIn('token', json.dumps(row))
        self.assertNotIn('host_token', row)

    def test_started_closed_expired_full_and_abandoned_rooms_are_not_listed(self):
        host, started = self.create(public=True, ready=True)
        guest = Client()
        joined = self.post(guest, 'playRoomJoin', {'deck_id': self.decks[1].id}, code=started['room']['code']).json()
        # 참가자가 들어온 방은 자리가 없으므로 목록에서 빠진다.
        self.assertNotIn(started['room']['code'], self.listed())
        self.post(guest, 'playRoomReady', {'token': joined['token'], 'ready': True}, code=started['room']['code'])
        self.assertEqual(SimulatorRoom.objects.get(code=started['room']['code']).status, SimulatorRoom.STATUS_STARTED)

        closer, closed = self.create(public=True)
        self.post(closer, 'playRoomLeave', {'token': closed['token']}, code=closed['room']['code'])

        _, expired = self.create(public=True)
        SimulatorRoom.objects.filter(code=expired['room']['code']).update(expires_at=timezone.now() - timedelta(seconds=1))

        _, abandoned = self.create(public=True)
        SimulatorRoom.objects.filter(code=abandoned['room']['code']).update(
            host_seen_at=timezone.now() - timedelta(minutes=5),
        )

        _, alive = self.create(public=True)
        self.assertEqual(self.listed(), [alive['room']['code']])

    def test_quick_match_waiting_rooms_are_not_listed(self):
        self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id})
        self.assertEqual(self.listed(), [])

    def test_anyone_can_join_a_listed_public_room(self):
        _, public = self.create(public=True)
        code = self.listed()[0]
        joined = self.post(Client(), 'playRoomJoin', {}, code=code).json()
        self.assertTrue(joined['ok'])
        self.assertEqual(joined['room']['seat'], 'guest')
        self.assertEqual(joined['room']['code'], public['room']['code'])

    def test_host_can_switch_visibility_while_waiting(self):
        host, created = self.create(public=False)
        code, token = created['room']['code'], created['token']
        changed = self.post(host, 'playRoomVisibility', {'token': token, 'public': True}, code=code).json()
        self.assertTrue(changed['room']['public'])
        self.assertEqual(self.listed(), [code])

        guest = Client()
        joined = self.post(guest, 'playRoomJoin', {}, code=code).json()
        refused = self.post(guest, 'playRoomVisibility', {'token': joined['token'], 'public': False}, code=code)
        self.assertEqual(refused.status_code, 400)
        self.post(host, 'playRoomVisibility', {'token': token, 'public': False}, code=code)
        self.assertFalse(SimulatorRoom.objects.get(code=code).is_public)

    def test_quick_match_takes_the_empty_seat_of_a_waiting_public_room(self):
        host, public = self.create(public=True)
        code = public['room']['code']
        matched = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'formats': ['bo3']}).json()
        self.assertEqual(matched['room']['code'], code)
        self.assertEqual(matched['room']['kind'], 'room')
        self.assertEqual(matched['room']['seat'], 'guest')
        # 퀵 매치로 들어온 참가자는 고른 덱으로 이미 준비 상태다. 방장이 준비하면 시작한다.
        self.assertTrue(matched['room']['seats']['guest']['ready'])
        self.assertEqual(matched['room']['seats']['guest']['deck']['id'], self.decks[1].id)
        polled = self.post(Client(), 'playRoomState', {'token': matched['token']}, code=code).json()
        self.assertEqual(polled['room']['seats']['guest']['deck']['id'], self.decks[1].id)
        self.assertEqual(matched['room']['status'], 'waiting')
        self.assertEqual(matched['room']['options']['format'], 'bo3')
        self.assertNotIn(code, self.listed())

        started = self.post(host, 'playRoomReady', {'token': public['token'], 'ready': True}, code=code).json()
        self.assertEqual(started['room']['status'], 'started', started)

    def test_quick_match_starts_at_once_when_the_public_host_is_ready(self):
        _, public = self.create(public=True, ready=True)
        matched = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id}).json()
        self.assertEqual(matched['room']['code'], public['room']['code'])
        self.assertEqual(matched['room']['status'], 'started')
        self.assertIn('seat=p2', matched['room']['play_url'])

    def test_quick_match_creates_a_new_waiting_room_when_none_is_open(self):
        _, private = self.create(public=False)
        _, manual = self.create(public=True, mode='manual')
        waiting = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id}).json()
        # 비공개 방과 수동(샌드박스) 공개 방은 퀵 매치에 잡히지 않는다.
        self.assertNotIn(waiting['room']['code'], (private['room']['code'], manual['room']['code']))
        self.assertEqual(waiting['room']['kind'], 'quick')
        self.assertEqual(waiting['room']['status'], 'waiting')
        self.assertIsNone(SimulatorRoom.objects.get(code=private['room']['code']).guest_token)

        # 다음 퀵 매치는 방금 만든 대기실과 짝을 짓는다.
        paired = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id}).json()
        self.assertEqual(paired['room']['code'], waiting['room']['code'])
        self.assertEqual(paired['room']['status'], 'started')

    def test_quick_match_does_not_join_own_public_room_or_incompatible_format(self):
        user = User.objects.create_user(username='public-host', password='pw')
        host = Client()
        host.force_login(user)
        own = self.post(host, 'playRoomCreate', {'deck_id': self.decks[0].id, 'public': True}).json()
        # 같은 계정은 자기 공개 방에 퀵 매치되지 않는다.
        mine = self.post(host, 'playQuick', {'deck_id': self.decks[0].id}).json()
        self.assertNotEqual(mine['room']['code'], own['room']['code'])
        listed = host.get(reverse('battlelog:playPublicRooms')).json()['rooms']
        self.assertTrue(listed[0]['mine'])

        # 진행 방식이 정해진 공개 방은 겹치는 방식을 고른 사람만 들어간다.
        SimulatorRoom.objects.filter(code=own['room']['code']).update(options={'mode': 'automatic', 'format': 'single'})
        other = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'formats': ['bo3'], 'rooms': True}).json()
        self.assertNotEqual(other['room']['code'], own['room']['code'])

    def test_old_clients_can_turn_off_public_room_matching(self):
        _, public = self.create(public=True)
        waiting = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id, 'rooms': False}).json()
        self.assertNotEqual(waiting['room']['code'], public['room']['code'])
        # 앱 API(mobile_api)처럼 rooms를 켜지 않고 부르면 예전처럼 퀵 매치 대기열만 쓴다.
        room, _ = play_rooms.quick_match(None, {'deck_id': self.decks[0].id})
        self.assertNotEqual(room.code, public['room']['code'])

    def test_waiting_quick_matcher_starts_when_a_ready_public_room_appears(self):
        client = Client()
        waiting = self.post(client, 'playQuick', {'deck_id': self.decks[1].id}).json()
        poll = lambda: self.post(client, 'playRoomState', {'token': waiting['token']}, code=waiting['room']['code']).json()['room']
        host, public = self.create(public=True)
        # 방장이 준비하지 않은 방으로는 줄에서 빼내지 않는다.
        self.assertEqual((poll()['kind'], poll()['status']), ('quick', 'waiting'))
        self.post(host, 'playRoomReady', {'token': public['token'], 'ready': True}, code=public['room']['code'])
        room = poll()
        self.assertEqual((room['code'], room['status'], room['seat']), (public['room']['code'], 'started', 'guest'))
        self.assertIn('seat=p2', room['play_url'])

    def test_two_quick_matchers_never_share_one_public_seat(self):
        _, public = self.create(public=True)
        code = public['room']['code']
        first = self.post(Client(), 'playQuick', {'deck_id': self.decks[1].id}).json()
        second = self.post(Client(), 'playQuick', {'deck_id': self.decks[0].id}).json()
        self.assertEqual(first['room']['code'], code)
        self.assertNotEqual(second['room']['code'], code)
        # 조건부 갱신: 이미 자리가 찬 방은 다른 요청이 덮어쓰지 못한다.
        room = SimulatorRoom.objects.get(code=code)
        self.assertEqual(room.guest_token, first['token'])
        claimed = play_rooms._claim_public_room(SimulatorRoom.objects.get(code=second['room']['code']))
        self.assertIsNone(claimed)
        self.assertEqual(SimulatorRoom.objects.get(code=code).guest_token, first['token'])
