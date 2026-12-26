"""전적에 남는 덱·AI 난이도와 지난 게임 채우기(backfill_game_decks)."""

import json
import lzma
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase

from .management.commands.backfill_game_decks import first_frame
from .models import SimulatorGameRecord
from .play_records import ai_difficulty_fields, used_decks
from .realtime import broadcast_simulator_session
from .test_play_records import PlayRecordTests as Fixture


class RecordedDeckTests(SimpleTestCase):
    def test_deck_and_difficulty_from_a_document(self):
        document = {
            'preparation': {'players': {
                'p1': {'registered': {'deck_id': 7, 'name': '리타'}, 'active': {'trait_card_id': 3, 'cards': [
                    {'card_id': 1, 'count': 2, 'hand': 1}, {'card_id': 2, 'count': 1},
                ]}},
                'p2': {'registered': None, 'active': None},
            }},
            'ai_difficulty': {'requested': 'auto', 'level': 'hard', 'strength': 1.0},
        }
        self.assertEqual(used_decks(document), {'p1': {'id': 7, 'name': '리타', 'trait': 3, 'cards': {'1': 2, '2': 1}}})
        self.assertEqual(ai_difficulty_fields(document), {'ai_level': 'hard', 'ai_requested': 'auto', 'ai_rating': None})
        document['ai_difficulty']['rating'] = 1.25
        self.assertEqual(ai_difficulty_fields(document)['ai_rating'], 1.25)
        # 자동이 세 난이도 사이에 맞춘 판은 따로 남긴다("보통"의 승률에 섞이지 않는다).
        document['ai_difficulty'].update(level='normal', fitted=True)
        self.assertEqual(ai_difficulty_fields(document)['ai_level'], 'fit')
        self.assertIsNone(used_decks({}))
        self.assertEqual(ai_difficulty_fields({'ai_difficulty': None}), {'ai_level': '', 'ai_requested': '', 'ai_rating': None})


class FirstFrameTests(SimpleTestCase):
    def pack(self, *frames):
        return lzma.compress(json.dumps({'frames': frames}, ensure_ascii=False, separators=(',', ':')).encode())

    def test_only_the_first_frame_is_read(self):
        # 한 번에 푸는 크기(1MB)보다 큰 장면도 이어서 푼다.
        frame = {'p1': {'글': '가나다' * 400_000}}
        self.assertEqual(first_frame(self.pack(frame, {'p1': 2})), frame)

    def test_missing_or_broken_replays(self):
        packed = self.pack({'p1': {'글': '가' * 1000}})
        for replay in (None, b'', b'broken', packed[:40], self.pack(), lzma.compress(b'[]')):
            self.assertEqual(first_frame(replay), {})


class BackfillTests(Fixture):
    """``PlayRecordTests``의 준비만 빌려 쓴다."""

    def run_command(self, *args):
        out = StringIO()
        call_command('backfill_game_decks', *args, stdout=out)
        return out.getvalue()

    def finished(self):
        session = self.start()
        broadcast_simulator_session(session)
        return self.concede(session)

    def test_new_games_keep_the_deck_and_backfill_restores_the_same(self):
        session = self.finished()
        broadcast_simulator_session(session)
        record = SimulatorGameRecord.objects.get(session=session)
        self.assertEqual(set(record.decks), {'p1', 'p2'})
        self.assertEqual(record.decks['p1']['id'], self.deck.id)
        self.assertEqual(sum(record.decks['p1']['cards'].values()), sum(self.deck.cids.values_list('count', flat=True)))
        self.assertEqual((record.ai_level, record.ai_requested), ('', ''))
        kept = record.decks

        SimulatorGameRecord.objects.update(decks=None)
        self.assertIn('덱 1', self.run_command())
        record.refresh_from_db()
        self.assertIsNone(record.decks)  # --apply가 없으면 저장하지 않는다
        self.run_command('--apply')
        record.refresh_from_db()
        self.assertEqual(record.decks, kept)
        self.assertIn('빈 게임: 0', self.run_command('--apply'))

    def test_levels_from_session_archive_and_replay(self):
        def replay(level):
            view = {'viewer_players': {'p2': {'name': 'AI', 'level': level}}, 'state': {'players': {
                'p1': {'deck_id': 1, 'deck_name': '내 덱', 'zones': {'hand': [{'card_id': 5}], 'passive': [{'card_id': 6}], 'character': [{'card_id': 9}]}},
                'p2': {'deck_id': 2, 'deck_name': 'AI 덱', 'zones': {'hand': [{'hidden': True}], 'list': [{'card_id': 8}]}},
            }}}
            return lzma.compress(json.dumps({'frames': [{'p1': view}]}, ensure_ascii=False, separators=(',', ':')).encode())

        records = [
            SimulatorGameRecord.objects.create(token=f'ai-{level}-{index}', player2_controller='ai', status='finished', replay=replay(level))
            for index, level in enumerate(('auto', 'auto', 'easy'))
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sessions.jsonl.xz'
            with lzma.open(path, 'wb') as stream:
                stream.write(json.dumps({
                    'id': 1, 'links': {'game_records': [records[0].id]},
                    'document': {'ai_difficulty': {'requested': 'auto', 'level': 'hard'}},
                }).encode() + b'\n')
            self.run_command('--apply', '--sessions', str(path))
        rows = list(SimulatorGameRecord.objects.order_by('id').values_list('ai_level', 'ai_requested'))
        self.assertEqual(rows, [('hard', 'auto'), ('', 'auto'), ('easy', 'easy')])
        records[0].refresh_from_db()
        self.assertEqual(records[0].decks, {
            'p1': {'id': 1, 'name': '내 덱', 'cards': {'5': 1}, 'trait': 6}, 'p2': {'id': 2, 'name': 'AI 덱'},
        })


# 빌려 온 클래스의 테스트를 여기서 다시 돌리지 않는다.
for _name in [name for name in dir(Fixture) if name.startswith('test_')]:
    setattr(BackfillTests, _name, None)
del Fixture
