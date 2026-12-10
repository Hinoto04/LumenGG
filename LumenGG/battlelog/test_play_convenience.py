"""설정 · 편의성: 발동 여부 선택에 서버가 붙이는 자동 선택 힌트(pending_decision.convenience)."""

from django.test import SimpleTestCase

from .game.drafts import build_effect_draft
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset
from .test_reported_fixes import SAFETY_DISTANCE_TEXT


def safety_distance_engine(my_frame, their_frame):
    mine = attack('mine', 'p1', code='MINE', frame=my_frame)
    spare = defense('spare', 'p1')
    theirs = attack('theirs', 'p2', code='THEIRS', frame=their_frame)
    theirs['guard'] = '-3'
    distance = {
        'instance_id': 'p1-distance', 'kind': 'card', 'owner': 'p1',
        'code': 'CB03-AT-034', 'name': '세이프티 디스턴스', 'type': '특수', 'face_up': True,
    }
    state = base_state([mine, spare], [theirs])
    state['players']['p1']['zones']['lumen'] = [distance]
    rules = ruleset(mine, spare, theirs)
    rules['cards']['THEIRS']['guard'] = '-3'
    rules['cards']['CB03-AT-034'] = {
        'code': 'CB03-AT-034', 'name': '세이프티 디스턴스', 'type': '특수',
        'effect_definition': build_effect_draft('CB03-AT-034', SAFETY_DISTANCE_TEXT),
    }
    engine = AutomaticGameEngine.initialize(state, rules, seed='convenience', run_startup=False)

    def act(role, kind, pick=None):
        engine.submit_action(role, next(
            a for a in engine.legal_actions(role)
            if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
        )['action_id'])
    act('p1', 'pass_phase'); act('p2', 'pass_phase')
    act('p1', 'ready_card', 'mine'); act('p2', 'ready_card')
    return engine


class SafetyDistanceConvenienceTests(SimpleTestCase):
    def pending(self, engine, role='p1'):
        return engine.observe(role, include_state=False)['pending_decision'] or {}

    def test_only_me_counter_declines(self):
        engine = safety_distance_engine(5, 6)
        decision = self.pending(engine)
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(decision.get('convenience'), 'decline')
        # 미리 판정해 본 것이 실제 대전 상태를 바꾸지 않는다.
        self.assertNotIn('result', engine.engine_state['battle'])

    def test_opponent_counter_leaves_choice(self):
        decision = self.pending(safety_distance_engine(7, 6))
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertNotIn('convenience', decision)

    def test_trade_hit_leaves_choice(self):
        decision = self.pending(safety_distance_engine(6, 6))
        self.assertNotIn('convenience', decision)

    def test_opponent_never_sees_the_hint(self):
        engine = safety_distance_engine(5, 6)
        self.assertNotIn('convenience', self.pending(engine, 'p2'))


class PandoraBoxConvenienceTests(SimpleTestCase):
    def engine(self, disaster=False):
        state = base_state([], [])
        if disaster:
            state['players']['p1']['passive_state'] = {'disaster_one': {'value': True}}
        return AutomaticGameEngine(state, ruleset(), seed='pandora')

    def decision(self, zone):
        return {
            'kind': 'optional_effect', 'owner': 'p1',
            'source': {'card_code': 'CRS-AT-020', 'ability_id': 'crs-at-020-n1'},
            'options': [
                {'id': 'accept', 'card_instance_id': 'p1-pandora', 'source_zone': zone},
                {'id': 'decline'},
            ],
        }

    def test_side_deck_effect_activates(self):
        self.assertEqual(self.engine()._convenience_choice(self.decision('side')), 'accept')
        self.assertEqual(self.engine(True)._convenience_choice(self.decision('side')), 'accept')

    def test_lumen_effect_follows_disaster_one(self):
        self.assertEqual(self.engine()._convenience_choice(self.decision('lumen')), 'accept')
        self.assertEqual(self.engine(True)._convenience_choice(self.decision('lumen')), 'decline')

    def test_other_cards_get_no_hint(self):
        decision = self.decision('lumen')
        decision['source']['card_code'] = 'OTHER'
        self.assertIsNone(self.engine()._convenience_choice(decision))
