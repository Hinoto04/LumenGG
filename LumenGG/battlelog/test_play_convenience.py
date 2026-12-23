"""설정 · 편의성: 발동 여부 선택에 서버가 붙이는 자동 선택 힌트(pending_decision.convenience)."""

from django.test import SimpleTestCase

from .game.drafts import build_effect_draft
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset
from .test_reported_fixes import PROVIDENCE_ACQUIRE_ABILITY, SAFETY_DISTANCE_TEXT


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


X05_TEXT = (
    '[[character:pinp]]는 덱에 [[token:parts]]를 4장까지 추가로 넣을 수 있다.\n'
    '게임 시작 시, 사이드 덱에서 루멘 존에 [[token:parts]]를 4장까지 배치할 수 있다.\n'
    '①500데미지 이상 받을 경우, 루멘 존의 [[token:parts]] 1장을 사이드 덱으로 보낸다.\n'
    '그 후, 100데미지를 받는다.\n'
    '②루멘 존에 [[token:parts]]가 없는 동안, 자신에게 [[state:zero_suit]] 상태를 부여한다.\n'
    '③[[state:zero_suit]]: 자신의 모든 기술 데미지-500'
)


X05_SLOTS = ('L ARM', 'R ARM', 'LEG', 'OPTION')


def x05_engine(part_count, *, extra_zone=None, slots=X05_SLOTS):
    """p1 패시브 존에 X-05 솔다트를, 사이드 덱에 Parts ``part_count``장을 두고 게임을 시작한다.

    Parts는 ``slots`` 순서대로 부위 이름을 가지며, 같은 부위는 루멘 존에 1장만 둘 수 있다.
    """
    source = attack('x05', 'p1', code='RFS-PS-002')
    source.update({'type': '특성', 'frame': None, 'damage': None, 'face_up': True})
    parts = []
    for index in range(part_count):
        part = attack(f'parts-{index}', 'p1', code=f'PARTS-{index}')
        part.update({
            'name': f'{slots[index % len(slots)]}: 파츠 {index}',
            'token_key': 'parts', 'face_up': True,
        })
        parts.append(part)
    state = base_state([], [])
    state['players']['p1']['zones']['passive'] = [source]
    state['players']['p1']['zones']['side'] = list(parts)
    if extra_zone:
        moved = parts.pop()
        state['players']['p1']['zones']['side'].remove(moved)
        state['players']['p1']['zones'][extra_zone].append(moved)
    rules = ruleset(source, *parts)
    rules['cards']['RFS-PS-002']['effect_definition'] = build_effect_draft('RFS-PS-002', X05_TEXT)
    for index, part in enumerate(parts):
        slot = slots[index % len(slots)]
        rules['cards'][part['code']]['effect_definition'] = {
            'schema_version': 1, 'token_key': 'parts', 'abilities': [],
            'zone_limits': [{'zone': 'lumen', 'max': 1, 'where': {'name_contains': slot}}],
        }
    engine = AutomaticGameEngine(state, rules, seed='x05-parts')
    engine._fire('game_start', {'turn': 1})
    return engine


class X05AutoEquipConvenienceTests(SimpleTestCase):
    """X-05 자동 장착: 덱의 Parts가 4장뿐이면 게임 시작 시 4장을 모두 고르는 힌트를 준다."""

    def test_four_parts_are_all_selected(self):
        engine = x05_engine(4)
        decision = engine.observe('p1')['pending_decision']
        self.assertEqual(decision['kind'], 'effect_choice')
        self.assertEqual(decision.get('convenience_rule'), 'x05_parts')
        self.assertEqual(sorted(decision['convenience_select']), [f'parts-{i}' for i in range(4)])
        engine._submit_decision('p1', decision['id'], decision['convenience_select'])
        engine._continue()
        lumen = engine.state['players']['p1']['zones']['lumen']
        self.assertEqual(sum(card.get('token_key') == 'parts' for card in lumen), 4)
        self.assertIsNone(engine.engine_state.get('pending_decision'))

    def test_fewer_parts_get_no_hint(self):
        for count in (1, 3):
            decision = x05_engine(count).observe('p1')['pending_decision']
            self.assertEqual(decision['kind'], 'effect_choice', count)
            self.assertNotIn('convenience_select', decision, count)

    def test_part_outside_side_deck_gets_no_hint(self):
        decision = x05_engine(4, extra_zone='hand').observe('p1')['pending_decision']
        self.assertEqual(len(decision['options']), 3)
        self.assertNotIn('convenience_select', decision)

    def test_duplicate_slot_gets_no_hint(self):
        """LEG가 2장이면 4장을 함께 둘 수 없으므로 어느 것을 둘지 직접 고른다."""
        decision = x05_engine(4, slots=('L ARM', 'LEG', 'LEG', 'OPTION')).observe('p1')['pending_decision']
        self.assertEqual(len(decision['options']), 4)
        self.assertNotIn('convenience_select', decision)

    def test_opponent_sees_no_hint(self):
        decision = x05_engine(4).observe('p2')['pending_decision']
        self.assertNotIn('convenience_select', decision)


class MujinSkipConvenienceTests(SimpleTestCase):
    """음양순환극 무진 자동 스킵: 루멘·배틀 페이즈 외에는 발동하지 않기를 고른다."""

    def engine(self, phase):
        state = base_state([], [])
        state['phase'] = phase
        return AutomaticGameEngine(state, ruleset(), seed='mujin')

    def optional(self, trigger_event='phase_start'):
        return {
            'kind': 'optional_effect', 'owner': 'p1',
            'source': {'card_code': 'CB01-AT-025', 'ability_id': 'cb01-at-025-n1-activate'},
            'options': [
                {'id': 'accept', 'card_instance_id': 'p1-mujin', 'trigger_event': trigger_event},
                {'id': 'decline'},
            ],
        }

    def order(self):
        return {
            'kind': 'effect_order', 'owner': 'p1',
            'options': [
                {'id': 'mujin', 'card_code': 'CB01-AT-025', 'trigger_event': 'phase_start'},
                {'id': 'other', 'card_code': 'OTHER', 'trigger_event': 'phase_start'},
            ],
        }

    def test_declines_outside_lumen_and_battle(self):
        for phase in ('ready', 'get', 'recovery'):
            self.assertEqual(self.engine(phase)._convenience_choice(self.optional()), 'decline', phase)

    def test_lumen_and_battle_are_left_to_player(self):
        for phase in ('lumen', 'battle'):
            self.assertIsNone(self.engine(phase)._convenience_choice(self.optional('hp_changed')), phase)

    def test_game_start_declines(self):
        self.assertEqual(self.engine('lumen')._convenience_choice(self.optional('game_start')), 'decline')

    def test_order_hides_mujin_outside_lumen_and_battle(self):
        decision = self.order()
        self.assertEqual(self.engine('recovery')._convenience_hidden(decision, decision['options']), ['mujin'])
        self.assertIsNone(self.engine('battle')._convenience_hidden(decision, decision['options']))

    def test_order_with_only_mujin_hides_nothing(self):
        decision = self.order()
        decision['options'] = decision['options'][:1]
        self.assertIsNone(self.engine('recovery')._convenience_hidden(decision, decision['options']))

    def test_rule_name_is_sent(self):
        engine = self.engine('recovery')
        decision = self.optional()
        decision.update({'id': 'd1', 'prompt': '무진'})
        engine.engine_state['pending_decision'] = decision
        payload = engine.observe('p1')['pending_decision']
        self.assertEqual(payload.get('convenience'), 'decline')
        self.assertEqual(payload.get('convenience_rule'), 'mujin_skip')


class ProvidenceAutoConvenienceTests(SimpleTestCase):
    """섭리의 궤 자동 발동: 항상 발동하고, 다른 효과와 함께 유발되면 섭리의 궤를 먼저 발동한다."""

    def engine(self, other_mode=None):
        """p1의 기술이 브레이크되어 섭리의 궤(와 ``other_mode`` 효과)가 유발된 상태."""
        broken = attack('broken', 'p1', code='BROKEN')
        listed = attack('listed', 'p1', code='LISTED')
        providence = attack('providence', 'p1', code='CB02-AT-002')
        other = attack('other', 'p1', code='OTHER')
        for card in (providence, other):
            card.update({'type': '특수', 'face_up': True})
        state = base_state([broken], [], p1_fp=0)
        zones = state['players']['p1']['zones']
        zones['list'] = [listed]
        # 다른 효과를 앞에 두어 첫 번째 선택지라서 고르는 것이 아님을 확인한다.
        zones['lumen'] = [other, providence] if other_mode else [providence]
        rules = ruleset(broken, listed, providence, other)
        rules['cards']['CB02-AT-002']['effect_definition'] = {
            'schema_version': 1, 'abilities': [PROVIDENCE_ACQUIRE_ABILITY],
        }
        if other_mode:
            rules['cards']['OTHER']['effect_definition'] = {'schema_version': 1, 'abilities': [{
                'id': 'other-n1', 'kind': 'effect', 'mode': other_mode, 'timing': 'cleanup',
                'visibility': 'public',
                'active_zones': ['lumen'], 'trigger': {'event': 'card_broken'},
                'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
            }]}
        engine = AutomaticGameEngine.initialize(state, rules, seed='providence', run_startup=False)
        engine.break_card('broken', reason='effect')
        engine._continue()
        return engine

    def assert_acquire_choice(self, engine):
        decision = engine.observe('p1')['pending_decision']
        self.assertEqual(decision['kind'], 'effect_choice')
        self.assertEqual([option['id'] for option in decision['options']], ['listed'])
        # 어느 기술을 가져올지는 직접 고른다.
        self.assertNotIn('convenience_select', decision)

    def test_single_trigger_accepts(self):
        engine = self.engine()
        decision = engine.observe('p1')['pending_decision']
        self.assertEqual(decision['kind'], 'optional_effect')
        self.assertEqual(decision.get('convenience'), 'accept')
        self.assertEqual(decision.get('convenience_rule'), 'providence_auto')
        engine._submit_decision('p1', decision['id'], ['accept'])
        engine._continue()
        self.assert_acquire_choice(engine)

    def test_providence_goes_first_among_simultaneous_effects(self):
        for mode in ('mandatory', 'optional'):
            with self.subTest(mode=mode):
                engine = self.engine(mode)
                decision = engine.observe('p1')['pending_decision']
                self.assertEqual(decision['kind'], 'effect_order')
                self.assertEqual(decision.get('convenience_rule'), 'providence_auto')
                picked = [o for o in decision['options'] if o['id'] in decision['convenience_select']]
                self.assertEqual([o['card_code'] for o in picked], ['CB02-AT-002'])
                engine._submit_decision('p1', decision['id'], decision['convenience_select'])
                engine._continue()
                self.assert_acquire_choice(engine)

    def test_opponent_sees_no_hint(self):
        self.assertNotIn('convenience_select', self.engine('mandatory').observe('p2')['pending_decision'])
