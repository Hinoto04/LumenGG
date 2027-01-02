"""앱 대회 알림: 알림 내용(tournament/live_status.py), 기기 등록, 푸시 전송(mobile_api/push.py)."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache, caches
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from battlelog.realtime import broadcast_simulator_session
from tournament.live_status import LiveStatus
from tournament.models import Tournament, TournamentMatch, TournamentParticipant, TournamentRound
from tournament.operations import report_match
from tournament.services import create_round
from tournament.test_online import OnlineTournamentFixture

from . import fcm
from .models import PushDevice
from .push import notify_game_change, push_tournament

API = '/api/mobile/v1'


def device_token(name):
    return f'{name}:' + 'x' * 40


class PushCase:
    """보낸 푸시를 ``self.sent``에 {기기 이름: [(내용, urgent)]}로 모은다."""

    def capture_pushes(self):
        self.sent = {}

        def send(token, data, *, urgent=False, collapse_key=''):
            self.assertTrue(all(isinstance(value, str) for value in data.values()), data)
            self.assertLess(len(json.dumps(data, ensure_ascii=False).encode()), 4000)
            self.sent.setdefault(token.split(':')[0], []).append((data, urgent))
            return True

        for target, options in (('configured', {'return_value': True}), ('send', {'side_effect': send})):
            patcher = patch.object(fcm, target, **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def add_device(self, user, language='ko'):
        token = device_token(user.username)
        return PushDevice.objects.create(user=user, token=token, token_hash=PushDevice.hash_token(token), language=language)


class TournamentAlertTests(PushCase, TestCase):
    def setUp(self):
        self.host, *self.players = [
            User.objects.create_user(username=name) for name in ('host', 'p1', 'p2', 'p3', 'p4', 'p5')
        ]
        self.outsider = User.objects.create_user(username='outsider')
        self.tournament = Tournament.objects.create(name='여름 대회', organizer=self.host, decklist_required_count=0)
        for user in self.players:
            TournamentParticipant.objects.create(tournament=self.tournament, user=user)
        self.client = APIClient()
        # 요청 횟수 제한은 캐시에 쌓여 다른 테스트까지 이어진다.
        self.addCleanup(cache.clear)

    def start(self, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return create_round(self.tournament, TournamentRound.STAGE_SWISS, **kwargs)

    def report(self, match):
        with self.captureOnCommitCallbacks(execute=True):
            report_match(match, self.host, str(match.player1_id), 1, 0, can_report=lambda _match: True)

    def status(self, user, language='ko'):
        return LiveStatus(Tournament.objects.get(pk=self.tournament.pk)).payload(user.id, language)

    def test_nothing_before_the_first_round(self):
        self.assertIsNone(self.status(self.host))

    def test_running_round_shows_my_match_remaining_matches_and_deadline(self):
        round_obj = self.start(duration_minutes=40)
        match, other = round_obj.matches.filter(player2__isnull=False)
        player, rival = match.player1, match.player2
        payload = self.status(player.user)
        self.assertEqual(payload['state'], 'round')
        self.assertEqual(payload['ends_at'], str(int(round_obj.ends_at.timestamp() * 1000)))
        self.assertEqual(payload['title'], f'R1 · {match.table_label} · vs {rival.name}')
        self.assertIn('남은 매치 2/2', payload['lines'])
        self.assertIn(f'{other.table_label} {other.player1.name} vs {other.player2.name}', payload['lines'])
        self.assertEqual(payload['action_url'], f'/tournament/{self.tournament.id}?enter={match.id}')
        self.assertEqual(payload['action_label'], '경기 계산기')
        self.assertEqual(payload['alert_key'], f'start:{match.id}')
        self.assertIn('40분', payload['alert_text'])

        bye = round_obj.matches.get(player2__isnull=True)
        self.assertIn('부전승', self.status(bye.player1.user)['title'])
        host = self.status(self.host)
        self.assertEqual(host['title'], 'R1 진행 중')
        self.assertEqual(host['action_url'], f'/tournament/{self.tournament.id}?section=rounds')
        self.assertNotIn('alert_key', host)

        self.report(match)
        self.assertIn('패배 0:1', self.status(rival.user)['lines'])
        self.assertIn('남은 매치 1/2', self.status(self.host)['lines'])
        self.assertNotIn('action_url', self.status(rival.user))

    def test_old_start_is_silent_and_stale_tournament_is_hidden(self):
        round_obj = self.start()
        user = round_obj.matches.first().player1.user
        TournamentRound.objects.filter(pk=round_obj.pk).update(started_at=timezone.now() - timedelta(minutes=15))
        self.assertNotIn('alert_key', self.status(user))
        TournamentRound.objects.filter(pk=round_obj.pk).update(started_at=timezone.now() - timedelta(days=1))
        self.assertIsNone(self.status(user))

    def test_translations(self):
        round_obj = self.start()
        user = round_obj.matches.first().player1.user
        for language in ('en', 'ja'):
            payload = self.status(user, language)
            text = ''.join(value for key, value in payload.items() if key != 'name')
            self.assertNotRegex(text, '[가-힣]')

    def test_pushes_follow_the_tournament(self):
        self.capture_pushes()
        for user in (self.host, self.outsider, *self.players):
            self.add_device(user)
        round_obj = self.start()
        self.assertNotIn('outsider', self.sent)
        self.assertEqual(set(self.sent), {'host', *(user.username for user in self.players)})
        self.assertTrue(any(urgent for _data, urgent in self.sent['p1']))
        self.assertTrue(all(data['user_id'] == str(self.players[0].id) for data, _urgent in self.sent['p1']))

        matches = list(round_obj.matches.filter(player2__isnull=False))
        self.sent.clear()
        self.report(matches[0])
        data, urgent = self.sent['host'][-1]
        self.assertIn('남은 매치 1/2', data['lines'])
        self.assertFalse(urgent)
        self.sent.clear()
        self.report(matches[1])
        data, _urgent = self.sent['host'][-1]
        self.assertEqual((data['state'], data['alert_key']), ('waiting', f'end:{round_obj.id}'))
        self.assertEqual(data['action_url'], f'/tournament/{self.tournament.id}?section=operator')
        self.assertTrue(any(urgent for _data, urgent in self.sent['host']))
        self.assertNotIn('action_url', self.sent['p1'][-1][0])

        self.sent.clear()
        self.client.force_authenticate(self.host)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(f'{API}/tournaments/{self.tournament.id}/finish').status_code, 200)
        self.assertEqual(self.sent['p1'][-1][0]['state'], 'finished')
        self.assertEqual(self.sent['p1'][-1][0]['alert_key'], f'finish:{self.tournament.id}')

    def test_unregistered_devices_are_removed_and_errors_are_contained(self):
        self.start()
        self.add_device(self.host)
        self.add_device(self.players[0])
        with patch.object(fcm, 'send', side_effect=lambda token, *_args, **_kwargs: not token.startswith('host')):
            self.assertEqual(push_tournament(self.tournament.id), 1)
        self.assertEqual(list(PushDevice.objects.values_list('user__username', flat=True)), ['p1'])
        with patch.object(fcm, 'send', side_effect=OSError('offline')), self.assertLogs('mobile_api.push', 'ERROR'):
            push_tournament(self.tournament.id)
        self.assertEqual(PushDevice.objects.count(), 1)

    def test_no_push_without_firebase(self):
        self.add_device(self.players[0])
        with patch.object(fcm, 'send') as send:
            self.start()
        send.assert_not_called()

    def test_live_lists_only_my_running_tournaments(self):
        self.start()
        for user, count in ((self.host, 1), (self.players[0], 1), (self.outsider, 0)):
            self.client.force_authenticate(user)
            data = self.client.get(f'{API}/tournaments/live').data
            self.assertEqual(len(data['notifications']), count)
            self.assertFalse(data['push'])
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'{API}/tournaments/live').status_code, 401)

    def test_device_moves_between_accounts_and_can_be_removed_after_logout(self):
        token = device_token('phone')
        for user in self.players[:2]:
            self.client.force_authenticate(user)
            response = self.client.post(f'{API}/push/devices', {'token': token, 'language': 'ja'}, format='json')
            self.assertEqual(response.status_code, 200)
        device = PushDevice.objects.get()
        self.assertEqual((device.user, device.language), (self.players[1], 'ja'))
        self.assertEqual(self.client.post(f'{API}/push/devices', {'token': 'bad'}, format='json').status_code, 400)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(f'{API}/push/devices', {'token': token}, format='json').status_code, 401)
        self.assertEqual(self.client.post(f'{API}/push/devices/remove', {'token': token}, format='json').status_code, 200)
        self.assertFalse(PushDevice.objects.exists())


class OnlineGameAlertTests(PushCase, OnlineTournamentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.capture_pushes()

    def test_next_game_alerts_only_the_two_players_once(self):
        tournament = self.tournament()
        for user in (self.user, self.guest, self.organizer):
            self.add_device(user)
        _round, match = self.start_round(tournament, set_count=3)
        tournament.refresh_from_db()
        payload = LiveStatus(tournament).payload(self.user.id)
        self.assertEqual(payload['action_label'], '대전 입장')
        self.assertIn('1게임 준비 중', payload['lines'])
        self.assertEqual(payload['alert_kind'], 'round')

        session = match.simulator_session
        # 대전은 그대로 두고 진행 상황만 흉내 내므로, 앞에서 저장한 대전 요약을 비운다.
        caches['battle'].clear()
        with patch('battlelog.play_match.match_view', return_value={
            'game_number': 2, 'wins': {'p1': 1, 'p2': 0}, 'over': False,
        }):
            for _ in range(2):
                with self.captureOnCommitCallbacks(execute=True):
                    notify_game_change(session)
        self.assertEqual(set(self.sent), {self.user.username, self.guest.username})
        self.assertEqual([len(rows) for rows in self.sent.values()], [1, 1])
        data, urgent = self.sent[self.guest.username][0]
        self.assertTrue(urgent)
        self.assertEqual(data['alert_key'], f'game:{match.id}:2')
        self.assertEqual(data['alert_kind'], 'game')

    def test_push_failure_does_not_break_the_battle(self):
        _round, match = self.start_round(self.tournament())
        with patch('mobile_api.push.notify_game_change', side_effect=RuntimeError('boom')), \
                self.assertLogs('battlelog.tournament_online', 'ERROR'):
            broadcast_simulator_session(match.simulator_session)


class FcmRequestTests(TestCase):
    def test_send_signs_in_once_and_reports_dead_tokens(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ).decode()
        account = {'project_id': 'demo', 'client_email': 'a@demo', 'private_key': key, 'token_uri': 'https://oauth.test/token'}

        class Reply:
            ok, text = True, ''

            def __init__(self, status=200):
                self.status_code = status

            def raise_for_status(self):
                pass

            def json(self):
                return {'access_token': 'secret', 'expires_in': 3600}

        replies = [Reply(), Reply(), Reply(404)]
        with patch.object(fcm, '_account', return_value=account), patch.dict(fcm._access, token='', until=0), \
                patch.object(fcm.requests, 'post', side_effect=replies) as post:
            self.assertTrue(fcm.send('t', {'a': 'b'}, urgent=True, collapse_key='k'))
            self.assertFalse(fcm.send('t', {'a': 'b'}))
        urls = [call.args[0] for call in post.call_args_list]
        self.assertEqual(urls[0], 'https://oauth.test/token')
        self.assertTrue(all(url.endswith('/projects/demo/messages:send') for url in urls[1:]))
        self.assertEqual(post.call_args_list[1].kwargs['json']['message']['android']['priority'], 'high')
