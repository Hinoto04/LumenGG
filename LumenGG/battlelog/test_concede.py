"""항복(기권): 사람 플레이어는 선택·시작 패 확인 중에도 언제든 항복할 수 있다(engine.player_actions)."""

from django.test import TestCase

from . import test_play_records as records
from .automatic_services import automatic_observation


class ConcedeAnytimeTests(TestCase):
    setUp_regulation = records.PlayRecordTests.setUp_regulation
    setUp = records.PlayRecordTests.setUp
    start = records.PlayRecordTests.start
    act = records.PlayRecordTests.act

    def types(self, session, side):
        return [action['type'] for action in automatic_observation(session, side, include_state=False)['legal_actions']]

    def finished(self, session):
        session.refresh_from_db()
        engine = session.document['state']['engine']
        return engine['status'], engine.get('winner'), engine.get('reason')

    def test_concede_during_opening_review(self):
        session = self.start()
        self.assertEqual(self.types(session, 'p1'), ['confirm_opening_review', 'concede'])
        self.act(session, 'p2', 'concede')
        self.assertEqual(self.finished(session), ('finished', 'p1', 'concede'))

    def test_concede_while_the_opponent_has_a_pending_decision(self):
        session = self.start()
        for seat in ('p1', 'p2'):
            session = self.act(session, seat, 'confirm_opening_review')
        session.refresh_from_db()
        # 상대(p2)가 효과를 고르는 중: 예전에는 기다리는 쪽에 기권이 없었다.
        document = session.document
        document['state']['engine']['pending_decision'] = {
            'id': 'test-decision', 'owner': 'p2', 'prompt': '선택', 'options': [], 'minimum': 1, 'maximum': 1,
        }
        session.document = document
        session.save(update_fields=['document'])
        self.assertIn('concede', self.types(session, 'p1'))
        self.act(session, 'p1', 'concede')
        self.assertEqual(self.finished(session), ('finished', 'p2', 'concede'))
        self.assertIsNone(session.document['state']['engine'].get('pending_decision'))
        self.assertEqual(self.types(session, 'p1'), [])

    def test_ai_list_is_unchanged(self):
        from .automatic_services import _ruleset
        from .game.engine import AutomaticGameEngine

        session = self.start()
        engine = AutomaticGameEngine(session.document['state'], _ruleset(session), version=session.version)
        self.assertNotIn('concede', [action['type'] for action in engine.legal_actions('p1')])
        self.assertIn('concede', [action['type'] for action in engine.player_actions('p1')])
