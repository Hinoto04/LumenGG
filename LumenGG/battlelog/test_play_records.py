"""전적과 리플레이(play_records.py): 장면 기록, 게임 종료 시 압축, 목록·리플레이 API, 정리."""

import gzip
import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from deck import test_regulations as fixtures

from .models import SimulatorGameRecord, SimulatorReplayFrame
from .play_records import capture, cleanup, load_replay
from .preparation_services import perform_simulator_preparation
from .realtime import broadcast_simulator_session
from .simulator_services import create_simulator_session


class PlayRecordTests(TestCase):
    setUp_regulation = fixtures.RegulationTests.setUp

    def setUp(self):
        from .game.catalog import build_ruleset_snapshot
        from .models import RulesetRelease

        self.setUp_regulation()
        self.guest = User.objects.create_user('guest')
        self.release = RulesetRelease.objects.create(
            version='test-records', content_hash='e' * 64, snapshot=build_ruleset_snapshot(),
        )
        patcher = patch('battlelog.automatic_services.automatic_mode_release', return_value=self.release)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, seat_users=None):
        session = create_simulator_session(
            'A', 'B', self.deck, self.deck, mode='automatic',
            seat_users=seat_users if seat_users is not None else {'p1': self.user.id, 'p2': self.guest.id},
        )
        for side in ('p1', 'p2'):
            session = perform_simulator_preparation(session, {
                'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
                'preparation_action': 'ready', 'seat': side,
                'seat_token': session.player1_token if side == 'p1' else session.player2_token,
            })
        self.assertEqual(session.document['preparation']['status'], 'playing')
        return session

    def act(self, session, side, action_type):
        from .automatic_services import automatic_observation, perform_automatic_command

        action = next(a for a in automatic_observation(session, side, include_state=False)['legal_actions'] if a['type'] == action_type)
        return perform_automatic_command(session, {
            'command_id': str(uuid.uuid4()), 'action_id': action['action_id'], 'expected_version': session.version,
            'seat': side, 'seat_token': session.player1_token if side == 'p1' else session.player2_token,
        })

    def concede(self, session, side='p1'):
        # 시작 패 확인을 마쳐야 기권할 수 있다.
        for seat in ('p1', 'p2'):
            session = self.act(session, seat, 'confirm_opening_review')
        return self.act(session, side, 'concede')

    def test_frames_are_recorded_per_seat_and_compressed_when_the_game_ends(self):
        session = self.start()
        broadcast_simulator_session(session)
        broadcast_simulator_session(session)  # 새 이벤트가 없으면 장면을 더하지 않는다
        record = SimulatorGameRecord.objects.get(session=session)
        self.assertEqual((record.status, record.frame_count, record.seats), ('playing', 1, ['p1', 'p2']))
        frame = SimulatorReplayFrame.objects.get(record=record).data
        self.assertEqual(set(frame), {'p1', 'p2'})
        self.assertEqual(frame['p1']['role'], 'p1')
        self.assertEqual(frame['p1']['legal_actions'], [])
        self.assertNotIn('player1_url', frame['p1'])
        self.assertEqual(frame['p1']['events'], [])
        # 각 자리의 장면은 그 자리에서 보이던 것만 담는다(상대의 비공개 카드는 가려져 있다).
        opponent_zones = frame['p1']['state']['players']['p2']['zones']
        self.assertTrue(any(card['hidden'] for cards in opponent_zones.values() for card in cards))

        session = self.concede(session, 'p1')
        broadcast_simulator_session(session)
        record.refresh_from_db()
        self.assertEqual((record.status, record.winner, record.reason), ('finished', 'p2', 'concede'))
        self.assertEqual(record.frame_count, 2)  # 시작 패 확인과 기권은 한 장면으로 이어 본다
        self.assertFalse(SimulatorReplayFrame.objects.filter(record=record).exists())
        frames = load_replay(record)
        self.assertEqual(len(frames), 2)
        self.assertTrue(any(event['type'] == 'game_finished' for event in frames[1]['p1']['events']))
        self.assertGreater(frames[1]['p1']['version'], frames[0]['p1']['version'])

        # 끝난 뒤의 알림은 기록을 바꾸지 않는다.
        broadcast_simulator_session(session)
        record.refresh_from_db()
        self.assertEqual(record.frame_count, 2)

    def test_hp_zero_while_effects_are_pending_waits_for_the_engine_winner(self):
        # 제보: 체력이 0이 된 직후 유발 효과의 선택이 남아 있을 때 기록이 닫혀 무승부로 남았다.
        session = self.start()
        capture(session)
        document = session.document
        document['state']['players']['p2']['hp'] = 0
        document['state']['engine'].update({'status': 'running', 'winner': None, 'reason': ''})
        session.document = document
        session.save(update_fields=['document'])
        capture(session)
        record = SimulatorGameRecord.objects.get(session=session)
        self.assertEqual(record.status, 'playing')

        document['state']['engine'].update({'status': 'finished', 'winner': 'p1', 'reason': 'hp_zero'})
        document.setdefault('events', []).append({'type': 'game_finished', 'payload': {}})
        session.document = document
        session.save(update_fields=['document'])
        capture(session)
        record.refresh_from_db()
        self.assertEqual((record.status, record.winner, record.reason), ('finished', 'p1', 'hp_zero'))

    def test_games_without_a_signed_in_seat_or_tutorials_are_not_recorded(self):
        session = self.start(seat_users={})
        capture(session)
        self.assertFalse(SimulatorGameRecord.objects.exists())

    def test_record_list_and_replay_api(self):
        session = self.start()
        capture(session)
        capture(self.concede(session, 'p1'))
        record = SimulatorGameRecord.objects.get()

        response = self.client.get(reverse('battlelog:playRecords'))
        self.assertTrue(response.json()['login_required'])

        self.client.force_login(self.user)
        data = self.client.get(reverse('battlelog:playRecords')).json()
        self.assertEqual(data['summary'], {'win': 0, 'loss': 1, 'draw': 0})
        self.assertEqual(data['summary_by_kind'], {
            'pvp': {'win': 0, 'loss': 1, 'draw': 0}, 'ai': {'win': 0, 'loss': 0, 'draw': 0},
        })
        row = data['records'][0]
        self.assertEqual((row['side'], row['result'], row['kind'], row['replay']), ('p1', 'loss', 'pvp', True))
        self.assertEqual(row['replay_url'], f'/battlelog/play/?replay={record.token}&seat=p1')

        self.client.force_login(self.guest)
        self.assertEqual(self.client.get(reverse('battlelog:playRecords')).json()['records'][0]['result'], 'win')

        self.client.logout()
        replay = self.client.get(reverse('battlelog:playReplay', args=[record.token]), {'seat': 'p2'}).json()
        self.assertEqual((replay['seat'], replay['seats'], len(replay['frames'])), ('p2', ['p1', 'p2'], 2))
        self.assertEqual(replay['frames'][0]['role'], 'p2')
        self.assertEqual(self.client.get(reverse('battlelog:playReplay', args=['missing'])).status_code, 404)
        # 긴 리플레이는 10MB를 넘으므로 압축을 받아들이는 클라이언트(앱 WebView 포함)에는 압축해 준다.
        packed = self.client.get(
            reverse('battlelog:playReplay', args=[record.token]), {'seat': 'p2'}, HTTP_ACCEPT_ENCODING='gzip',
        )
        self.assertEqual(packed['Content-Encoding'], 'gzip')
        self.assertEqual(json.loads(gzip.decompress(packed.content))['seat'], 'p2')

        card_id = next(
            card['card_id'] for cards in replay['frames'][0]['state']['players']['p2']['zones'].values()
            for card in cards if not card['hidden'] and card.get('card_id')
        )
        metadata = self.client.get(reverse('battlelog:playReplayCardMetadata', args=[record.token]), {'ids': card_id}).json()
        self.assertIn(str(card_id), metadata['cards'])

    def test_summary_is_split_by_opponent_kind(self):
        def record(token, winner, ai=False, status='finished'):
            SimulatorGameRecord.objects.create(
                token=token, player1_user=self.user, player1_controller='human',
                player2_controller='ai' if ai else 'human', status=status, winner=winner, seats=['p1'],
            )
        record('a', 'p1')
        record('b', 'p2')
        record('c', 'p1', ai=True)
        record('d', 'p1', ai=True)
        record('e', '', ai=True)
        record('f', '', status='abandoned')

        self.client.force_login(self.user)
        data = self.client.get(reverse('battlelog:playRecords')).json()
        self.assertEqual(data['summary'], {'win': 3, 'loss': 1, 'draw': 1})
        self.assertEqual(data['summary_by_kind'], {
            'pvp': {'win': 1, 'loss': 1, 'draw': 0}, 'ai': {'win': 2, 'loss': 0, 'draw': 1},
        })

    def test_rows_drop_the_character_suffix_from_names(self):
        SimulatorGameRecord.objects.create(
            token='a', player1_user=self.user, player1_controller='human', player2_controller='human',
            player1_name='나(이제벨)', player1_character={'name': '이제벨'},
            player2_name='별(아)(루트)', player2_character={'name': '루트'}, status='finished', winner='p1', seats=['p1'],
        )
        self.client.force_login(self.user)
        row = self.client.get(reverse('battlelog:playRecords')).json()['records'][0]
        self.assertEqual((row['me']['name'], row['opponent']['name']), ('나', '별(아)'))

    def test_my_rows_link_to_the_opponent_profile(self):
        from .models import SavedReplay

        def record(token, opponent=None, **fields):
            return SimulatorGameRecord.objects.create(
                token=token, player1_user=self.user, player2_user=opponent, status='finished', winner='p1',
                seats=['p1', 'p2'], replay=b'x', finished_at=timezone.now(), **fields,
            )
        played = record('friend', self.guest)
        record('visitor')
        record('ai', player2_controller='ai')
        record('self', self.user)
        profile = reverse('common:userpage', args=[self.guest.id])

        self.client.force_login(self.user)
        rows = self.client.get(reverse('battlelog:playRecords')).json()['records']
        self.assertEqual(
            {row['token']: row['opponent_profile_url'] for row in rows},
            {'friend': profile, 'visitor': '', 'ai': '', 'self': ''},
        )
        self.assertEqual(self.client.get(profile).status_code, 200)

        # 상대 시점으로 저장해도 내가 아니라 상대의 프로필이다.
        SavedReplay.objects.create(user=self.user, record=played, seat='p2', is_public=True)
        saved = self.client.get(reverse('battlelog:playSavedReplays')).json()['saved']
        self.assertEqual(saved[0]['opponent_profile_url'], profile)
        # 공개 목록에는 싣지 않고, 플레이하지 않은 사람이 저장한 줄에는 없다.
        public = self.client.get(reverse('battlelog:playPublicReplays')).json()['replays']
        self.assertNotIn('opponent_profile_url', public[0])
        outsider = User.objects.create_user('outsider')
        SavedReplay.objects.create(user=outsider, record=played, seat='p1')
        self.client.force_login(outsider)
        saved = self.client.get(reverse('battlelog:playSavedReplays')).json()['saved']
        self.assertEqual(saved[0]['opponent_profile_url'], '')

    def test_app_endpoint_returns_an_absolute_replay_url(self):
        from rest_framework.test import APIClient

        session = self.start()
        capture(session)
        capture(self.concede(session, 'p1'))
        record = SimulatorGameRecord.objects.get()

        self.assertTrue(APIClient().get('/api/mobile/v1/simulator/records').json()['login_required'])
        client = APIClient()
        client.force_authenticate(self.guest)
        row = client.get('/api/mobile/v1/simulator/records').json()['records'][0]
        self.assertEqual((row['side'], row['result']), ('p2', 'win'))
        self.assertEqual(row['replay_url'], f'http://testserver/battlelog/play/?replay={record.token}&seat=p2')

    def test_cleanup_closes_abandoned_games_and_expires_old_replays(self):
        session = self.start()
        capture(session)
        session.delete()
        record = SimulatorGameRecord.objects.get()
        self.assertIsNone(record.session_id)
        cleanup()
        record.refresh_from_db()
        self.assertEqual(record.status, 'abandoned')
        self.assertEqual(len(load_replay(record)), 1)

        SimulatorGameRecord.objects.filter(id=record.id).update(finished_at=timezone.now() - timedelta(days=31))
        cleanup()
        record.refresh_from_db()
        self.assertIsNone(record.replay)
        self.client.force_login(self.user)
        row = self.client.get(reverse('battlelog:playRecords')).json()['records'][0]
        self.assertEqual((row['result'], row['replay']), ('abandoned', False))
        self.assertEqual(self.client.get(reverse('battlelog:playReplay', args=[record.token])).status_code, 404)

    def finished_record(self):
        session = self.start()
        capture(session)
        capture(self.concede(session, 'p1'))
        return SimulatorGameRecord.objects.get()

    def test_finished_game_keeps_its_highlights(self):
        record = self.finished_record()
        self.assertEqual(record.highlights, {'p1': {'taken': 0}, 'p2': {'taken': 0}})

    def test_backfill_fills_only_missing_highlights(self):
        from io import StringIO

        from django.core.management import call_command

        record = self.finished_record()
        SimulatorGameRecord.objects.update(highlights=None)
        call_command('backfill_game_highlights', stdout=StringIO())
        record.refresh_from_db()
        self.assertIsNone(record.highlights)
        out = StringIO()
        call_command('backfill_game_highlights', '--apply', stdout=out)
        record.refresh_from_db()
        self.assertEqual(record.highlights['p1']['taken'], 0)
        self.assertIn('저장 1, 실패 0', out.getvalue())
        call_command('backfill_game_highlights', '--apply', stdout=out)
        self.assertIn('저장 0, 실패 0', out.getvalue())
        # --again은 이미 채운 게임도 리플레이가 있으면 다시 뽑는다. 없는 게임은 예전 값을 둔다.
        SimulatorGameRecord.objects.update(highlights={'p1': {'taken': 7}})
        call_command('backfill_game_highlights', '--again', '--apply', stdout=out)
        record.refresh_from_db()
        self.assertEqual(record.highlights['p1']['taken'], 0)
        SimulatorGameRecord.objects.update(highlights={'p1': {'taken': 7}}, replay=None)
        call_command('backfill_game_highlights', '--again', '--apply', stdout=out)
        record.refresh_from_db()
        self.assertEqual(record.highlights['p1']['taken'], 7)

    def post(self, name, token, body=None):
        import json

        return self.client.post(
            reverse(name, args=[token]), data=json.dumps(body or {}), content_type='application/json',
        )

    def test_saved_replays_survive_expiry_and_show_in_the_saved_list(self):
        record = self.finished_record()
        self.assertEqual(self.post('battlelog:playReplaySave', record.token).status_code, 401)

        self.client.force_login(self.user)
        saved = self.post('battlelog:playReplaySave', record.token, {'title': '  첫   승부 ', 'seat': 'p2'}).json()
        self.assertEqual((saved['saved']['title'], saved['saved']['seat'], saved['saved']['public']), ('첫 승부', 'p2', False))
        replay = self.client.get(reverse('battlelog:playReplay', args=[record.token])).json()
        self.assertEqual((replay['can_save'], replay['can_publish'], replay['saved']['title']), (True, True, '첫 승부'))
        rows = self.client.get(reverse('battlelog:playSavedReplays')).json()['saved']
        self.assertEqual((rows[0]['token'], rows[0]['side'], rows[0]['mine']), (record.token, 'p2', True))
        self.assertTrue(self.client.get(reverse('battlelog:playRecords')).json()['records'][0]['saved'])

        # 보관 기간이 지나도 저장한 리플레이는 지우지 않는다.
        SimulatorGameRecord.objects.filter(id=record.id).update(finished_at=timezone.now() - timedelta(days=90))
        cleanup()
        record.refresh_from_db()
        self.assertIsNotNone(record.replay)
        self.assertEqual(self.client.get(reverse('battlelog:playReplay', args=[record.token])).status_code, 200)
        self.assertTrue(self.client.get(reverse('battlelog:playRecords')).json()['records'][0]['replay'])

        # 저장을 풀면 다음 정리 때 지운다.
        self.assertTrue(self.post('battlelog:playReplayUnsave', record.token).json()['removed'])
        cleanup()
        record.refresh_from_db()
        self.assertIsNone(record.replay)

    def test_only_players_can_publish_and_public_replays_are_listed(self):
        record = self.finished_record()
        outsider = User.objects.create_user('outsider')
        self.client.force_login(outsider)
        # 주소를 받은 사람은 저장할 수 있지만 공개할 수는 없다.
        self.assertEqual(self.post('battlelog:playReplaySave', record.token, {'public': True}).status_code, 400)
        self.assertEqual(self.post('battlelog:playReplaySave', record.token).status_code, 200)
        self.assertEqual(self.client.get(reverse('battlelog:playPublicReplays')).json()['replays'], [])
        self.assertFalse(self.client.get(reverse('battlelog:playSavedReplays')).json()['saved'][0]['mine'])

        self.client.force_login(self.guest)
        self.post('battlelog:playReplaySave', record.token, {'public': True, 'title': '역전승'})
        self.client.logout()
        listed = self.client.get(reverse('battlelog:playPublicReplays')).json()
        self.assertEqual([(row['token'], row['title'], row['side'], row['result']) for row in listed['replays']],
                         [(record.token, '역전승', 'p2', 'win')])
        self.assertIsNone(listed['next_offset'])
        self.assertEqual(len(self.client.get(reverse('battlelog:playPublicReplays'), {'q': '역전'}).json()['replays']), 1)
        self.assertEqual(len(self.client.get(reverse('battlelog:playPublicReplays'), {'q': record.player1_name}).json()['replays']), 1)
        self.assertEqual(self.client.get(reverse('battlelog:playPublicReplays'), {'q': '없는 이름'}).json()['replays'], [])

    def test_saved_replay_limit(self):
        from . import play_records

        record = self.finished_record()
        self.client.force_login(self.user)
        with patch.object(play_records, 'SAVED_LIMIT', 0):
            response = self.post('battlelog:playReplaySave', record.token)
        self.assertEqual(response.status_code, 400)

    def test_active_games_let_another_device_take_over_the_seat(self):
        from rest_framework.test import APIClient

        session = self.start()
        self.assertTrue(self.client.get(reverse('battlelog:playActiveGames')).json()['login_required'])

        self.client.force_login(self.user)
        games = self.client.get(reverse('battlelog:playActiveGames')).json()['games']
        self.assertEqual(len(games), 1)
        game = games[0]
        self.assertEqual((game['view_token'], game['seat'], game['seat_token'], game['status'], game['kind']),
                         (session.view_token, 'p1', session.player1_token, 'playing', 'pvp'))
        self.assertIn(f'token={session.player1_token}', game['url'])
        self.assertEqual(game['opponent']['name'], session.document['state']['players']['p2']['name'])

        # 다른 계정에게는 그 계정의 자리만 보인다.
        self.client.force_login(self.guest)
        self.assertEqual([g['seat'] for g in self.client.get(reverse('battlelog:playActiveGames')).json()['games']], ['p2'])
        self.client.force_login(User.objects.create_user('stranger'))
        self.assertEqual(self.client.get(reverse('battlelog:playActiveGames')).json()['games'], [])

        # 앱(JWT)은 WebView로 여는 절대 주소를 받는다.
        app = APIClient()
        app.force_authenticate(self.user)
        url = app.get('/api/mobile/v1/simulator/active').json()['games'][0]['url']
        self.assertTrue(url.startswith('http://testserver/battlelog/play/?game='))

        # 끝난 게임은 이어받을 것이 없다.
        self.concede(session, 'p1')
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('battlelog:playActiveGames')).json()['games'], [])

    def test_public_replays_filter_by_opponent_kind(self):
        record = self.finished_record()
        self.client.force_login(self.user)
        self.post('battlelog:playReplaySave', record.token, {'public': True})
        url = reverse('battlelog:playPublicReplays')
        self.assertEqual(len(self.client.get(url, {'kind': 'pvp'}).json()['replays']), 1)
        self.assertEqual(self.client.get(url, {'kind': 'ai'}).json()['replays'], [])
