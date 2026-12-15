"""설정 · 편의성: 발동 여부 선택에 서버가 붙이는 자동 선택 힌트(pending_decision.convenience)."""

from django.test import SimpleTestCase

from .game.drafts import build_effect_draft
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset
from .test_reported_fixes import SAFETY_DISTANCE_TEXT


def safety_distance_engine(my_frame, their_frame, *, ready='mine', spare_top='방어'):
    mine = attack('mine', 'p1', code='MINE', frame=my_frame)
    spare = defense('spare', 'p1', top=spare_top)
    # 비용으로 버릴 수비 기술(내가 수비 기술을 내도 패에 하나 남는다)
    cost = defense('cost', 'p1')
    theirs = attack('theirs', 'p2', code='THEIRS', frame=their_frame)
    theirs['guard'] = '-3'
    distance = {
        'instance_id': 'p1-distance', 'kind': 'card', 'owner': 'p1',
        'code': 'CB03-AT-034', 'name': '세이프티 디스턴스', 'type': '특수', 'face_up': True,
    }
    state = base_state([mine, spare, cost], [theirs])
    state['players']['p1']['zones']['lumen'] = [distance]
    rules = ruleset(mine, spare, cost, theirs)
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
    act('p1', 'ready_card', ready); act('p2', 'ready_card')
    return engine


class SafetyDistanceConvenienceTests(SimpleTestCase):
    def pending(self, engine, role='p1'):
        return engine.observe(role, include_state=False)['pending_decision'] or {}

    def test_only_me_counter_declines(self):
        engine = safety_distance_engine(5, 6)
        decision = self.pending(engine)
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(decision.get('convenience'), 'decline')
        self.assertEqual(decision.get('convenience_rule'), 'safety_distance')
        # 미리 판정해 본 것이 실제 대전 상태를 바꾸지 않는다.
        self.assertNotIn('result', engine.engine_state['battle'])

    def test_opponent_counter_leaves_choice(self):
        decision = self.pending(safety_distance_engine(7, 6))
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertNotIn('convenience', decision)

    def test_trade_hit_leaves_choice(self):
        decision = self.pending(safety_distance_engine(6, 6))
        self.assertNotIn('convenience', decision)

    def test_own_guard_declines(self):
        decision = self.pending(safety_distance_engine(5, 6, ready='spare'))
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(decision.get('convenience'), 'decline')

    def test_own_dodge_declines(self):
        decision = self.pending(safety_distance_engine(5, 6, ready='spare', spare_top='회피'))
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(decision.get('convenience'), 'decline')

    def test_failed_defense_leaves_choice(self):
        decision = self.pending(safety_distance_engine(5, 6, ready='spare', spare_top=None))
        self.assertEqual(decision.get('kind'), 'optional_effect')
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


def game_start_engine(modes, *, event='game_start'):
    """p1 패시브 존에 ``modes``(mandatory/optional) 순서대로 유발 효과를 가진 카드를 둔다."""
    cards = []
    for index in range(len(modes)):
        card = attack(f'start-{index}', 'p1', code=f'START-{index}')
        card.update({'type': '패시브', 'frame': None, 'damage': None, 'face_up': True})
        cards.append(card)
    state = base_state([], [], p1_fp=0)
    state['players']['p1']['zones']['passive'] = cards
    rules = ruleset(*cards)
    for index, (card, mode) in enumerate(zip(cards, modes)):
        rules['cards'][card['code']]['effect_definition'] = {
            'schema_version': 1,
            'abilities': [{
                'id': f'start-{index}', 'kind': 'effect', 'mode': mode,
                'timing': 'function', 'active_zones': ['passive'],
                'trigger': {'event': event},
                'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
            }],
        }
    engine = AutomaticGameEngine(state, rules, seed='game-start-order')
    if event == 'game_start':
        engine._fire('game_start', {'turn': 1})
    else:
        engine._fire(event, {'phase': 'lumen'})
    return engine


class GameStartConvenienceTests(SimpleTestCase):
    """게임 시작 시 효과의 자동 발동은 화면이 trigger_event로 처리한다. 서버는 순서 힌트를 주지 않는다."""

    def pending(self, engine, role='p1'):
        return engine.observe(role)['pending_decision'] or {}

    def resolve_like_convenience(self, engine):
        """편의성을 켠 화면처럼: 순서 선택은 첫 번째, 발동 여부는 발동."""
        while True:
            decision = self.pending(engine)
            options = decision.get('options') or []
            if decision.get('kind') == 'effect_order':
                self.assertTrue(all(o.get('trigger_event') == 'game_start' for o in options))
                selected = [str(options[0]['id'])]
            elif decision.get('kind') == 'optional_effect':
                accept = next(o for o in options if o['id'] == 'accept')
                self.assertEqual(accept.get('trigger_event'), 'game_start')
                selected = ['accept']
            else:
                return
            self.assertNotIn('convenience', decision)
            engine._submit_decision('p1', engine.engine_state['pending_decision']['id'], selected)
            engine._continue()

    def test_order_decision_has_no_hint(self):
        for modes in (['mandatory', 'mandatory'], ['optional', 'mandatory'], ['optional', 'optional']):
            decision = self.pending(game_start_engine(modes))
            self.assertEqual(decision.get('kind'), 'effect_order', modes)
            self.assertNotIn('convenience', decision, modes)

    def test_every_effect_activates_in_any_order(self):
        for modes in (
            ['mandatory', 'mandatory', 'mandatory'],
            ['optional', 'mandatory', 'optional'],
            ['optional', 'optional'],
        ):
            engine = game_start_engine(modes)
            self.resolve_like_convenience(engine)
            self.assertIsNone(engine.engine_state.get('pending_decision'), modes)
            self.assertEqual(engine.state['players']['p1']['fp'], len(modes), modes)

    def test_single_optional_effect_is_marked_game_start(self):
        engine = game_start_engine(['optional'])
        decision = self.pending(engine)
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.resolve_like_convenience(engine)
        self.assertEqual(engine.state['players']['p1']['fp'], 1)

    def test_other_timings_are_not_marked_game_start(self):
        decision = self.pending(game_start_engine(['mandatory', 'mandatory'], event='phase_start'))
        self.assertEqual(decision.get('kind'), 'effect_order')
        self.assertTrue(all(o.get('trigger_event') != 'game_start' for o in decision['options']))


class SafetyDistanceTurnDeclineTests(SimpleTestCase):
    """편의성으로 발동하지 않기를 고른 턴에는 그 뒤의 세이프티 디스턴스도 발동하지 않는다."""

    MUTUAL_HIT = {'p1': 'hit', 'p2': 'hit'}

    def decline(self, engine):
        decision = engine.engine_state['pending_decision']
        engine._submit_decision('p1', decision['id'], ['decline'])

    def later_decision(self, *, from_order_group=False):
        """같은 턴의 다음 세이프티 디스턴스(단독 유발 또는 동시 유발 후 단독으로 남은 것)."""
        return {
            'kind': 'optional_effect', 'owner': 'p1',
            'source': {'card_code': 'CB03-AT-034'},
            'options': [{'id': 'accept'}, {'id': 'decline'}],
            'continuation': {
                'type': 'optional_effect',
                'item': {'from_order_group': True} if from_order_group else {},
            },
        }

    def mutual_hit_later(self, engine, **kwargs):
        engine._projected_battle_result = lambda: dict(self.MUTUAL_HIT)
        return engine._convenience_choice(self.later_decision(**kwargs))

    def test_auto_decline_carries_over_the_turn(self):
        engine = safety_distance_engine(5, 6)
        self.decline(engine)
        turn = engine.state['turn']
        self.assertEqual(engine.engine_state['safety_distance_auto_declined'], {'p1': turn})
        # 상호 히트라 원래는 직접 고르지만, 이번 턴에는 발동하지 않기를 이어 간다.
        self.assertEqual(self.mutual_hit_later(engine), 'decline')

    def test_simultaneous_trigger_is_left_to_the_player(self):
        engine = safety_distance_engine(5, 6)
        self.decline(engine)
        self.assertIsNone(self.mutual_hit_later(engine, from_order_group=True))

    def test_next_turn_starts_fresh(self):
        engine = safety_distance_engine(5, 6)
        self.decline(engine)
        engine.state['turn'] += 1
        self.assertIsNone(self.mutual_hit_later(engine))

    def test_manual_decline_without_hint_is_not_remembered(self):
        engine = safety_distance_engine(7, 6)
        self.decline(engine)
        self.assertNotIn('safety_distance_auto_declined', engine.engine_state)

    def test_accept_is_not_remembered(self):
        engine = safety_distance_engine(5, 6)
        decision = engine.engine_state['pending_decision']
        engine._submit_decision('p1', decision['id'], ['accept'])
        self.assertNotIn('safety_distance_auto_declined', engine.engine_state)
