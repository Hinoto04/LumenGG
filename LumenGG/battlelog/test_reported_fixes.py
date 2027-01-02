"""덱 관리·자동 시뮬레이터 제보(2026-11) 회귀 테스트."""
import copy
from types import SimpleNamespace

from django.test import SimpleTestCase

from deck.game_validation import validate_automatic_deck

from .automatic_services import _remove_game_start_counter_grants
from .game.effects import EffectResolutionError
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset


class OpeningReviewTests(SimpleTestCase):
    """게임 시작 효과 전에 양쪽이 서로의 시작 패를 확인한다."""

    def setUp(self):
        self.p1_card = attack('review-p1', 'p1', code='REVIEW-P1')
        self.p2_card = defense('review-p2', 'p2')
        self.engine = AutomaticGameEngine.initialize(
            base_state([self.p1_card], [self.p2_card]),
            ruleset(self.p1_card, self.p2_card),
            seed='opening-review', settings={'opening_review': True},
        )

    def confirm(self, role):
        [action] = self.engine.legal_actions(role)
        self.assertEqual(action['type'], 'confirm_opening_review')
        self.engine.submit_action(role, action['action_id'])

    def test_game_start_waits_until_both_players_confirm(self):
        self.assertEqual(self.engine.engine_state['startup_stage'], 'opening_review')
        self.confirm('p1')
        self.assertEqual(self.engine.legal_actions('p1'), [])
        self.assertEqual(self.engine.engine_state['startup_stage'], 'opening_review')
        self.confirm('p2')
        self.assertNotEqual(self.engine.engine_state.get('startup_stage'), 'opening_review')
        self.assertNotIn('opening_review', self.engine.engine_state)
        self.assertTrue(any(e['type'] == 'opening_review_confirmed' and e['actor'] == 'p2' for e in self.engine.events))
        self.assertEqual(self.engine.legal_actions('p1')[0]['type'] != 'confirm_opening_review', True)

    def test_opponent_hand_is_visible_only_during_review(self):
        hand = self.engine.observe('p1')['state']['players']['p2']['zones']['hand']
        self.assertEqual(hand[0]['instance_id'], 'review-p2')
        self.confirm('p1')
        self.confirm('p2')
        hand = self.engine.observe('p1')['state']['players']['p2']['zones']['hand']
        self.assertTrue(hand[0]['hidden'])

    def test_without_setting_game_starts_immediately(self):
        engine = AutomaticGameEngine.initialize(
            base_state([self.p1_card], [self.p2_card]),
            ruleset(self.p1_card, self.p2_card), seed='opening-review-off',
        )
        self.assertNotEqual(engine.engine_state.get('startup_stage'), 'opening_review')


class GameStartCounterGrantTests(SimpleTestCase):
    """요한: 수동 계산기의 예지 2는 게임 시작 효과 결과이므로 자동 모드는 0에서 시작한다."""

    def test_trait_game_start_counter_is_not_granted_twice(self):
        player = {
            'passive_state': {'foresight_counter': {'count': 2, 'label': '예지 카운터'}},
            'zones': {'passive': [{'code': 'CRS-PS-002'}]},
        }
        cards = {'CRS-PS-002': {'effect_definition': {'abilities': [{
            'trigger': {'event': 'game_start'}, 'active_zones': ['passive'],
            'effects': [{
                'op': 'change_counter', 'player': {'controller': True},
                'counter': 'foresight', 'amount': 2, 'min': 0,
            }],
        }]}}}
        _remove_game_start_counter_grants(player, cards)
        self.assertEqual(player['passive_state']['foresight_counter']['count'], 0)


class PresentedComboCostTests(SimpleTestCase):
    """키스 슈타이너: 함께 제시돼 먼저 배틀 존에 놓여도 리스트 사용 비용(패 2장 버리기)을 지불한다."""

    def test_list_cost_applies_to_card_presented_from_list(self):
        starter = attack('keith-starter', 'p1', frame=5, hit='콤보')
        first = attack('keith-first', 'p1', frame=5)
        keith = attack('keith-card', 'p1', frame=6, code='KEITH')
        fodder = [attack(f'keith-fodder-{i}', 'p1', frame=9) for i in range(2)]
        opposing = attack('keith-opposing', 'p2', frame=7)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [starter]
        state['players']['p1']['zones']['hand'] = [first, *fodder]
        state['players']['p1']['zones']['list'] = [keith]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(starter, first, keith, *fodder, opposing)
        rules['cards']['KEITH']['effect_definition'] = {
            **copy.deepcopy(rules['cards']['KEITH']['effect_definition']),
            'combo_rules': [{'allow_zones': ['list']}],
            'play_costs': [{
                'operation': 'discard', 'use_contexts': ['combo'], 'source_zones': ['list'],
                'selector': {
                    'kind': 'card', 'player': {'controller': True}, 'zones': ['hand'],
                    'min': 2, 'max': 2, 'exclude_source': True,
                },
            }],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='keith-presented')
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'keith-starter', 'card': starter},
            'p2': {'instance_id': 'keith-opposing', 'card': opposing},
        }
        engine.grant_combo('p1', source='keith-starter')
        engine._play_combo('p1', ['keith-first', 'keith-card'])
        engine._continue()
        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('kind'), 'play_cost')
        self.assertEqual(
            sorted(option['id'] for option in decision['options']),
            ['keith-fodder-0', 'keith-fodder-1'],
        )


class PartsSupplementDeckTests(SimpleTestCase):
    """핀프 Parts는 핀프 카드이며 기본 20장에도, 추가 4장 슬롯에도 들어갈 수 있다."""

    PINP = 17

    def card(self, name, *, character_id=PINP, card_type='공격', parts=False):
        return SimpleNamespace(
            name=name, code=name, type=card_type, ultimate=False, character_id=character_id,
            text='', effect_definition={'token_key': 'parts'} if parts else {},
        )

    def validate(self, base_pinp, base_parts, base_neutral, supplement_parts):
        rules = {
            'supplements': [{
                'where': {'token_key': 'parts'}, 'max_count': 4,
                'allow_foreign_mark': False, 'allow_non_technique': False,
                'allow_base_copies': True,
            }],
            'main_size': {'min': 20, 'max': 24, 'base_excludes_supplements': True},
        }
        trait = SimpleNamespace(trait_config={}, effect_definition={'deck_rules': rules}, code='RFS-PS-002')
        deck = SimpleNamespace(
            character_id=self.PINP, schema_version=2, trait_card=trait,
            character=SimpleNamespace(datas={}),
        )
        cards = (
            [self.card(f'pinp-{i}') for i in range(base_pinp)]
            + [self.card(f'parts-{i}', card_type='특수', parts=True) for i in range(base_parts + supplement_parts)]
            + [self.card(f'neutral-{i}', character_id=1) for i in range(base_neutral)]
        )
        entries = [SimpleNamespace(card=c, count=1, hand=0, side=0) for c in cards]
        return validate_automatic_deck(deck, entries=entries, check_setup=False).errors

    def test_parts_in_base_deck_count_as_pinp_marks(self):
        self.assertEqual(self.validate(8, 2, 10, 4), [])

    def test_extra_parts_beyond_supplement_slots_fill_base_deck(self):
        self.assertEqual(self.validate(10, 2, 8, 4), [])

    def test_base_deck_must_still_be_twenty(self):
        errors = self.validate(10, 0, 9, 0)
        self.assertTrue(any('기술 카드' in error or '기본 기술 덱' in error for error in errors), errors)


class ChimeraImportedDeckTests(SimpleTestCase):
    """키메라: 타 캐릭터 공격 기술은 키메라 기술로도 취급하므로 최소 10장에 포함된다."""

    CHIMERA = 15
    RULES = {
        'main_size': {'min': 30, 'max': 30},
        'other_character_cards': {
            'allowed_types': ['공격'], 'exclude_ultimate': True,
            'exclude_character_ids': [1], 'max_per_character': 3,
            'treat_as_own_character': True, 'negate_effects': True,
            'break_after_use': True,
        },
    }

    def card(self, name, character_id, card_type='공격'):
        return SimpleNamespace(
            name=name, code=name, type=card_type, ultimate=False,
            character_id=character_id, text='', effect_definition={},
        )

    def validate(self, cards, rules=None):
        trait = SimpleNamespace(
            trait_config={}, effect_definition={'deck_rules': rules or self.RULES},
            code='CB02-PS-001',
        )
        deck = SimpleNamespace(
            character_id=self.CHIMERA, schema_version=2, trait_card=trait,
            character=SimpleNamespace(datas={}),
        )
        entries = [SimpleNamespace(card=c, count=1, hand=0, side=0) for c in cards]
        return validate_automatic_deck(deck, entries=entries, check_setup=False).errors

    def imported_deck(self):
        # 실제 키메라 덱처럼 키메라 기술 1장 + 세츠메이(중립)가 아닌 타 캐릭터 공격 29장
        cards = [self.card('chimera-own', self.CHIMERA)]
        for index in range(29):
            cards.append(self.card(f'foreign-{index}', 2 + index // 3))
        return cards

    def test_imported_attacks_count_toward_character_minimum(self):
        self.assertEqual(self.validate(self.imported_deck()), [])

    def test_without_own_treatment_imported_attacks_do_not_count(self):
        rules = copy.deepcopy(self.RULES)
        rules['other_character_cards']['treat_as_own_character'] = False
        errors = self.validate(self.imported_deck(), rules)
        self.assertTrue(any('캐릭터 마크 기술은 최소' in e for e in errors), errors)

    def test_neutral_cards_are_not_imported(self):
        cards = self.imported_deck()[:-3] + [
            self.card(f'neutral-{index}', 1) for index in range(3)
        ]
        self.assertEqual(self.validate(cards), [])
        defenses = self.imported_deck()[:-1] + [self.card('foreign-def', 9, '수비')]
        errors = self.validate(defenses)
        self.assertTrue(any('사용할 수 없는 캐릭터 마크' in e for e in errors), errors)


PROVIDENCE_ACQUIRE_ABILITY = {
    'id': 'cb02-at-002-n1', 'kind': 'effect', 'mode': 'optional', 'timing': 'cleanup',
    'visibility': 'public', 'trigger': {'event': 'card_broken'}, 'active_zones': ['lumen'],
    'recheck_condition': True,
    'condition': {'op': 'all', 'conditions': [
        {'op': 'equals', 'left': 'context.event_controller', 'right': {'controller': True}},
        {'op': 'card_matches', 'card': {'path': 'context.event_card'}, 'where': {'is_technique': True}},
        {'op': 'equals', 'left': {'path': 'engine.combo'}, 'right': None},
    ]},
    'availability_selector': {
        'kind': 'card', 'player': {'controller': True}, 'zones': ['list'],
        'min': 1, 'max': 1, 'as_operation': 'move_card', 'to_zone': 'hand',
    },
    'effects': [{
        'op': 'request_choice', 'player': {'controller': True},
        'prompt': '리스트에서 획득할 기술을 선택하세요.',
        'selector': {
            'kind': 'card', 'player': {'controller': True}, 'zones': ['list'],
            'min': 1, 'max': 1, 'as_operation': 'move_card', 'to_zone': 'hand',
        },
        'selection_key': 'cb02_at_002_acquire', 'default': [],
        'then': [{'op': 'move_card', 'selection_key': 'cb02_at_002_acquire', 'to_zone': 'hand'}],
    }],
}


class BreakReplenishBeforeProvidenceTests(SimpleTestCase):
    """9.2.1: 브레이크 보충을 먼저 끼워 넣고, 섭리의 궤 획득은 그 뒤에 묻는다."""

    def build(self):
        broken = attack('chimera-broken', 'p1', code='CHIMERA-BROKEN')
        listed = attack('chimera-listed', 'p1', code='CHIMERA-LISTED')
        spare = attack('chimera-spare', 'p1', code='CHIMERA-SPARE')
        providence = {
            'instance_id': 'p1-providence', 'kind': 'card', 'owner': 'p1',
            'code': 'CB02-AT-002', 'name': '섭리의 궤', 'type': '특수', 'face_up': True,
        }
        state = base_state([broken], [])
        zones = state['players']['p1']['zones']
        zones['list'] = [listed]
        zones['side'] = [spare]
        zones['lumen'] = [providence]
        rules = ruleset(broken, listed, spare)
        rules['cards']['CB02-AT-002'] = {
            'code': 'CB02-AT-002', 'name': '섭리의 궤', 'type': '특수',
            'effect_definition': {'abilities': [PROVIDENCE_ACQUIRE_ABILITY]},
        }
        return AutomaticGameEngine.initialize(state, rules, seed='providence-order', run_startup=False)

    def assert_replenish_then_providence(self, engine):
        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('kind'), 'break_replenish')
        # 어떤 카드가 브레이크되어 보충하는지 결정에 담고, 선택자의 관찰에도 보인다
        self.assertEqual(decision.get('broken_card'), {
            'instance_id': 'chimera-broken', 'code': 'CHIMERA-BROKEN', 'name': decision['broken_card'].get('name'),
        })
        observed = engine.observe('p1')['pending_decision']
        self.assertEqual(observed['broken_card']['code'], 'CHIMERA-BROKEN')
        engine._submit_decision('p1', decision['id'], ['chimera-spare'])
        engine._continue()
        list_ids = [c['instance_id'] for c in engine.state['players']['p1']['zones']['list']]
        self.assertIn('chimera-spare', list_ids)
        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('kind'), 'optional_effect')
        ability = ((decision.get('continuation') or {}).get('item') or {}).get('ability') or {}
        self.assertEqual(ability.get('id'), 'cb02-at-002-n1')

    def test_single_break_offers_replenish_before_providence(self):
        engine = self.build()
        engine.break_card('chimera-broken', reason='deck_rule_after_use')
        engine._continue()
        self.assert_replenish_then_providence(engine)

    def test_batch_break_offers_replenish_before_providence(self):
        engine = self.build()
        engine.break_cards(['chimera-broken'], reason='deck_rule_after_use')
        engine._continue()
        self.assert_replenish_then_providence(engine)


SPIDER_PAYMENT_ABILITY = {
    'id': 'pmp-ps-001-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'result',
    'visibility': 'public', 'trigger': {'event': 'hp_changed'}, 'active_zones': ['passive'],
    'condition': {'op': 'all', 'conditions': [
        {'op': 'equals', 'left': 'context.player', 'right': {'controller': True}},
        {'op': 'equals', 'left': 'context.effect_cost', 'right': True},
        {'op': 'lt', 'left': 'context.amount', 'right': 0},
    ]},
    'availability_selector': {
        'kind': 'card', 'player': {'controller': True}, 'zones': ['side'], 'min': 1, 'max': 1,
        'where': {'token_key': 'spider'}, 'as_operation': 'move_card', 'to_zone': 'lumen',
    },
    'effects': [{
        'op': 'request_choice', 'player': {'controller': True},
        'prompt': '루멘 존에 배치할 거미 토큰을 선택하세요.',
        'selector': {
            'kind': 'card', 'player': {'controller': True}, 'zones': ['side'], 'min': 1, 'max': 1,
            'where': {'token_key': 'spider'}, 'as_operation': 'move_card', 'to_zone': 'lumen',
        },
        'selection_key': 'pmp_ps_001_payment_spider', 'default': [],
        'then': [{'op': 'move_card', 'selection_key': 'pmp_ps_001_payment_spider', 'to_zone': 'lumen'}],
    }],
}


class SideTokenSupplyTests(SimpleTestCase):
    """이제벨 특성 ①: 거미 토큰은 덱에 없어도 사이드 공급분에서 루멘 존으로 배치된다."""

    JEZEBEL = 13

    def build(self, character_id):
        passive = {
            'instance_id': 'p1-passive-1', 'kind': 'card', 'owner': 'p1',
            'code': 'PMP-PS-001', 'name': '피의 잔향', 'type': '특성', 'face_up': True,
        }
        state = base_state([], [])
        state['players']['p1']['character'] = {'id': character_id}
        state['players']['p1']['zones']['passive'] = [passive]
        rules = ruleset()
        rules['cards'] = {
            'PMP-PS-001': {
                'code': 'PMP-PS-001', 'name': '피의 잔향', 'type': '특성',
                'character_id': self.JEZEBEL,
                'effect_definition': {'abilities': [SPIDER_PAYMENT_ABILITY]},
            },
            'PMP-AT-053': {
                'code': 'PMP-AT-053', 'name': '「거미」', 'type': '토큰',
                'character_id': self.JEZEBEL,
                'effect_definition': {'token_key': 'spider', 'token_usage': ['token', 'counter']},
            },
        }
        return AutomaticGameEngine.initialize(state, rules, seed='spider-supply', run_startup=False)

    def spiders(self, engine, zone):
        return [c for c in engine.state['players']['p1']['zones'][zone] if c.get('token_key') == 'spider']

    def test_hp_payment_places_spider_from_supply(self):
        engine = self.build(self.JEZEBEL)
        self.assertGreater(len(self.spiders(engine, 'side')), 0)
        engine.change_hp('p1', -200, context={'controller': 'p1', 'effect_cost': True})
        engine._continue()
        decision = engine.engine_state.get('pending_decision')
        if decision:
            engine._submit_decision('p1', decision['id'], [decision['options'][0]['id']])
        self.assertEqual(len(self.spiders(engine, 'lumen')), 1)
        # 공급분은 다시 채워진다.
        engine._continue()
        self.assertEqual(len(self.spiders(engine, 'side')), 8)

    def test_other_characters_do_not_receive_the_supply(self):
        engine = self.build(2)
        self.assertEqual(self.spiders(engine, 'side'), [])

    def pay_hp(self, engine):
        engine.change_hp('p1', -200, context={'controller': 'p1', 'effect_cost': True})
        engine._continue()
        decision = engine.engine_state.get('pending_decision')
        if decision:
            engine._submit_decision('p1', decision['id'], [decision['options'][0]['id']])
        engine._continue()

    def test_placed_spider_is_created_not_taken_from_side_deck(self):
        """Q-AUTO-012: 토큰은 사이드 덱에서 꺼내는 것이 아니라 생성한다."""
        engine = self.build(self.JEZEBEL)
        self.pay_hp(engine)
        [spider] = self.spiders(engine, 'lumen')
        self.assertNotIn('token_supply', spider)
        created = [
            event for event in engine.events
            if event['type'] == 'token_created'
            and event['payload'].get('card_instance_id') == spider['instance_id']
        ]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]['payload']['zone'], 'lumen')

    def test_spider_count_has_no_supply_limit(self):
        """Q-AUTO-012: 카드에 최대 수가 없으면 토큰 수 제한도 없다."""
        engine = self.build(self.JEZEBEL)
        for _ in range(12):
            self.pay_hp(engine)
        self.assertEqual(len(self.spiders(engine, 'lumen')), 12)

    def test_waiting_tokens_are_not_side_deck_cards(self):
        """생성 대기 토큰은 사이드 덱 장 수·일반 사이드 덱 선택에 들어가지 않는다."""
        engine = self.build(self.JEZEBEL)
        real = {
            'instance_id': 'p1-side-real', 'kind': 'card', 'owner': 'p1',
            'code': 'X-AT-001', 'name': '사이드 기술', 'type': '공격', 'face_up': False,
        }
        engine.state['players']['p1']['zones']['side'].insert(0, real)
        context = {'controller': 'p1'}
        any_side = {'kind': 'card', 'player': {'controller': True}, 'zones': ['side'], 'min': 0, 'max': 9}
        self.assertEqual(
            [option['id'] for option in engine.selector_options(any_side, context)],
            ['p1-side-real'],
        )
        spider_side = {**any_side, 'where': {'token_key': 'spider'}}
        self.assertEqual(len(engine.selector_options(spider_side, context)), 8)
        from .game.effects import condition_matches, resolve_value
        self.assertEqual(resolve_value(
            {'op': 'zone_count', 'player': {'controller': True}, 'zone': 'side'},
            engine.state, context,
        ), 1)
        self.assertTrue(condition_matches(
            {'op': 'zone_count', 'player': {'controller': True}, 'zone': 'side',
             'min': 2, 'where': {'token_key': 'spider'}},
            engine.state, context,
        ))
        observed = engine.observe('p1')['state']['players']['p1']['zones']['side']
        self.assertEqual([card.get('instance_id') for card in observed], ['p1-side-real'])
        opponent_view = engine.observe('p2')['state']['players']['p1']['zones']['side']
        self.assertEqual(len(opponent_view), 1)

    def test_token_returned_to_side_deck_disappears(self):
        engine = self.build(self.JEZEBEL)
        self.pay_hp(engine)
        [spider] = self.spiders(engine, 'lumen')
        engine.move_card(spider['instance_id'], 'side', reason='test')
        engine._continue()
        self.assertEqual(self.spiders(engine, 'lumen'), [])
        side = self.spiders(engine, 'side')
        self.assertEqual(len(side), 8)
        self.assertTrue(all(card.get('token_supply') for card in side))
        self.assertEqual(engine.observe('p1')['state']['players']['p1']['zones']['side'], [])

    def test_spiders_are_shown_as_player_state_counter(self):
        """Q-AUTO-012: 무한히 쌓이는 거미는 플레이어 상태에 개수로 표시한다."""
        engine = self.build(self.JEZEBEL)
        state = engine.observe('p2')['state']
        self.assertEqual(state['players']['p1']['passive_state']['spider_token']['count'], 0)
        for _ in range(3):
            self.pay_hp(engine)
        state = engine.observe('p2')['state']
        counter = state['players']['p1']['passive_state']['spider_token']
        self.assertEqual(counter['count'], 3)
        self.assertEqual(counter['label'], '거미 토큰')
        self.assertTrue(counter['derived'])
        lumen = state['players']['p1']['zones']['lumen']
        self.assertEqual(
            [card.get('state_counter_token') for card in lumen],
            ['spider_token'] * 3,
        )
        # 표시 전용: 엔진 상태에는 표식이 남지 않는다.
        self.assertNotIn('spider_token', engine.state['players']['p1']['passive_state'])
        self.assertNotIn('state_counter_token', self.spiders(engine, 'lumen')[0])
        self.assertNotIn('spider_token', engine.observe('p1')['state']['players']['p2']['passive_state'])


class UnrestrictedSetupPlacementTests(SimpleTestCase):
    """무금제 덱도 시작 배치 규칙(특수 기술은 사이드, 얼티밋은 얼티밋 영역)을 지킨다."""

    def snapshot(self, special_side, ultimate_side=0):
        from deck.validation import validate
        catalog = {
            '1': {'id': 1, 'name': '특성', 'code': 'X-PS-001', 'type': '특성', 'character_id': 2, 'effect_definition': None},
            '2': {'id': 2, 'name': '특수기', 'code': 'X-AT-002', 'type': '특수', 'character_id': 2, 'effect_definition': None},
            '3': {'id': 3, 'name': '얼티밋', 'code': 'X-AT-003', 'type': '공격', 'character_id': 2, 'ultimate': True, 'effect_definition': None},
        }
        snapshot = {
            'character_id': 2, 'character': {'id': 2, 'name': 'X', 'datas': {}},
            'trait_card_id': 1, 'catalog': catalog, 'reserve_cards': [],
            'regulation_rules': None,
            'cards': [
                {'card_id': 2, 'count': 1, 'hand': 0, 'side': special_side},
                {'card_id': 3, 'count': 1, 'hand': 0, 'side': ultimate_side},
            ],
        }
        return validate(snapshot, stage='setup')

    def test_special_in_list_blocks_setup(self):
        report = self.snapshot(special_side=0)
        self.assertFalse(report['is_valid'])
        self.assertIn('setup_placement', [issue['code'] for issue in report['issues']])

    def test_special_in_side_is_allowed(self):
        self.assertTrue(self.snapshot(special_side=1)['is_valid'])

    def test_ultimate_in_side_blocks_setup(self):
        self.assertFalse(self.snapshot(special_side=1, ultimate_side=1)['is_valid'])


class ForcedFirstNoResponseTests(SimpleTestCase):
    """상대가 먼저 레디해야 할 때(서드아이 등) 그 플레이어가 무응답이면, 남은 플레이어의 레디를 기다린다.

    자동 오류 리포트 #10·#11: 바로 배틀로 넘어가 '배틀 카드가 없습니다'로 엔진이 멈췄다.
    """

    def test_battle_waits_for_the_other_player_after_forced_first_timeout(self):
        p1_cards = [attack('ff-p1-a', 'p1', frame=5)]
        p2_cards = [attack('ff-p2-a', 'p2', frame=6)]
        engine = AutomaticGameEngine.initialize(
            base_state(p1_cards, p2_cards), ruleset(*p1_cards, *p2_cards),
            seed='forced-first', run_startup=False,
            settings={'ready_timeout_seconds': 30},
        )
        engine.state['phase'] = 'ready'
        engine.engine_state.update({'step': 'ready_actions', 'ready_cards': {}, 'forced_ready_first': 'p2'})
        self.assertEqual([a['type'] for a in engine.legal_actions('p1') if a['type'] == 'ready_card'], [])

        engine._ready_timeout('p2')
        decision = engine.engine_state['pending_decision']
        self.assertEqual((decision['owner'], decision['kind']), ('p1', 'no_response_card'))
        engine._submit_decision('p1', decision['id'], ['ff-p2-a'])
        engine._continue()

        self.assertEqual(engine.state['phase'], 'ready')
        self.assertEqual(engine.engine_state['ready_cards'], {'p2': 'ff-p2-a'})
        ready = next(a for a in engine.legal_actions('p1') if a['type'] == 'ready_card')
        engine.submit_action('p1', ready['action_id'])
        self.assertEqual(engine.engine_state['status'], 'running')
        self.assertNotEqual(engine.state['phase'], 'ready')


class SameNameLimitedTriggerTests(SimpleTestCase):
    """턴 1회 제한 효과는 같은 이름 카드 여러 장이 동시에 유발돼도 한 번만 제시한다(드리프트 컨버전)."""

    def test_two_copies_collect_one_optional_trigger(self):
        ability = {
            'id': 'same-name-n1', 'kind': 'effect', 'mode': 'optional', 'timing': 'function',
            'trigger': {'event': 'phase_start'}, 'active_zones': ['side'],
            'limit': {'scope': 'turn', 'max': 1},
            'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
        }
        copies = [
            {**attack(f'same-{index}', 'p1', code='SAME-NAME'), 'type': '특수'}
            for index in range(2)
        ]
        state = base_state([], [])
        state['players']['p1']['zones']['side'] = copies
        rules = ruleset(*copies)
        rules['cards']['SAME-NAME']['effect_definition'] = {'abilities': [ability]}
        engine = AutomaticGameEngine.initialize(state, rules, seed='same-name', run_startup=False)
        engine._fire('phase_start', {'phase': 'lumen'})
        engine._continue()
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'optional_effect')


class SideToHandRevealTests(SimpleTestCase):
    """사이드 덱에서 패로 가져가는 카드는 공개한다(패에 들어간 뒤에는 비공개)."""

    def test_side_to_hand_move_is_public_but_card_stays_hidden(self):
        card = attack('side-card', 'p1')
        state = base_state([], [])
        state['players']['p1']['zones']['side'] = [card]
        engine = AutomaticGameEngine.initialize(state, ruleset(card), seed='side-hand', run_startup=False)
        engine.move_card('side-card', 'hand', reason='effect')
        event = next(e for e in reversed(engine.events) if e['type'] == 'card_moved')
        self.assertEqual(event['visibility'], 'public')
        self.assertTrue(event['payload']['revealed'])
        self.assertFalse(engine._find_card('side-card')['face_up'])
        hand = engine.observe('p2')['state']['players']['p1']['zones']['hand']
        self.assertTrue(hand[0]['hidden'])


class AnyZoneToHandRevealTests(SimpleTestCase):
    """패로 들어가는 카드는 어느 존에서 오든 공개한다(특수 기술이 아님을 확인할 의무)."""

    def test_face_down_lumen_card_to_hand_is_public(self):
        card = {**attack('lumen-face-down', 'p1'), 'face_up': False}
        state = base_state([], [])
        state['players']['p1']['zones']['lumen'] = [card]
        engine = AutomaticGameEngine.initialize(state, ruleset(card), seed='lumen-hand', run_startup=False)
        engine.set_card_visibility('lumen-face-down', False)
        engine.move_card('lumen-face-down', 'hand', reason='effect')
        event = next(e for e in reversed(engine.events) if e['type'] == 'card_moved')
        self.assertEqual(event['visibility'], 'public')
        self.assertTrue(event['payload']['revealed'])
        self.assertTrue(engine.observe('p2')['state']['players']['p1']['zones']['hand'][0]['hidden'])

    def test_move_between_other_zones_stays_private(self):
        card = attack('side-to-list', 'p1')
        state = base_state([], [])
        state['players']['p1']['zones']['side'] = [card]
        engine = AutomaticGameEngine.initialize(state, ruleset(card), seed='side-lumen', run_startup=False)
        engine.move_card('side-to-list', 'battle', reason='effect', face_up=False)
        event = next(e for e in reversed(engine.events) if e['type'] == 'card_moved')
        self.assertEqual(event['visibility'], 'private')


def _jezebel_engine_with_empress():
    engine = SideTokenSupplyTests().build(SideTokenSupplyTests.JEZEBEL)
    source = attack('empress', 'p1', code='PMP-AT-010')
    engine.ruleset['cards']['PMP-AT-010'] = {
        'code': 'PMP-AT-010', 'name': '여제의 영역', 'type': '공격', 'character_id': 13,
        'effect_definition': {'abilities': [{
            'id': 'pmp-at-010-n1', 'label': '사용 시, 체력 300을 지불한다.',
            'kind': 'effect', 'mode': 'mandatory', 'timing': 'use', 'visibility': 'public',
            'draft_text': '사용 시, 체력 300을 지불한다.',
            'effects': [{'op': 'change_hp', 'player': {'controller': True}, 'amount': -300}],
            'cost': [], 'trigger': {'event': 'use'}, 'active_zones': ['battle'],
            'condition': {'op': 'equals', 'left': 'context.event_controller', 'right': {'controller': True}},
        }]},
    }
    engine.state['players']['p1']['zones']['battle'] = [source]
    return engine, source


class EffectHpPaymentSpiderTests(SimpleTestCase):
    """여제의 영역: 사용 시 효과로 체력을 지불하면 이제벨 특성 ①이 발동한다.
    똑같은 거미 토큰 중에서 고르는 선택은 엔진이 고를 카드를 정해 준다(auto_select)."""

    def lumen_spiders(self, engine):
        return [c for c in engine.state['players']['p1']['zones']['lumen'] if c.get('token_key') == 'spider']

    def test_use_effect_payment_places_spider_without_choice(self):
        engine, source = _jezebel_engine_with_empress()
        before = engine.state['players']['p1']['hp']
        engine._fire('use', {
            'controller': 'p1', 'source_card': source, 'source_card_instance_id': 'empress',
        })
        engine._continue()
        self.assertEqual(engine.state['players']['p1']['hp'], before - 300)
        decision = engine.observe('p1')['pending_decision']
        # 똑같은 거미 중에서 고르는 선택은 화면이 묻지 않고 auto_select를 바로 제출한다.
        self.assertEqual(len(decision['auto_select']), 1)
        engine._submit_decision('p1', decision['id'], decision['auto_select'])
        engine._continue()
        self.assertEqual(len(self.lumen_spiders(engine)), 1)
        moved = next(e for e in reversed(engine.events) if e['type'] == 'card_moved')
        self.assertEqual(moved['payload']['counter_token'], 'spider_token')

    def test_damage_is_not_a_payment(self):
        engine, _source = _jezebel_engine_with_empress()
        engine.change_hp('p1', -300, source='effect', context={'controller': 'p2'})
        engine._continue()
        self.assertEqual(self.lumen_spiders(engine), [])


class DaggerCounterTokenTests(SimpleTestCase):
    """레브 단검도 루멘 존 카드 대신 체력 아래 개수로 보여 준다."""

    def test_daggers_in_lumen_are_shown_as_counter(self):
        daggers = [{
            'instance_id': f'dagger-{i}', 'kind': 'token', 'owner': 'p1', 'code': 'LMI-TK-DAGGER',
            'name': '「단검」', 'type': '토큰', 'token_key': 'dagger', 'face_up': True,
        } for i in range(2)]
        state = base_state([], [])
        state['players']['p1']['zones']['lumen'] = daggers
        engine = AutomaticGameEngine.initialize(state, ruleset(), seed='dagger-counter', run_startup=False)
        observed = engine.observe('p2')['state']['players']['p1']
        self.assertEqual(observed['passive_state']['dagger_token']['count'], 2)
        self.assertEqual(observed['passive_state']['dagger_token']['label'], '단검 토큰')
        self.assertEqual(
            [card.get('state_counter_token') for card in observed['zones']['lumen']],
            ['dagger_token', 'dagger_token'],
        )


DRIFT_TEXT = (
    '이 기술은 3장까지 덱에 넣을 수 있다.\n'
    '①콤보 시, 사이드 덱에서 이 기술을 브레이크할 수 있다.'
    '(사이드 덱에서 브레이크할 경우, 사이드 덱에서 리스트로 카드를 놓지 않는다.)\n'
    '그 경우, 3콤보 기술을 속도를 무시하고 패에서 1장 이을 수 있다.\n'
    '그 기술의 사용 후, 콤보 타임을 종료한다.'
)


class DriftConversionComboEntryTests(SimpleTestCase):
    """드리프트 컨버전(Q-AUTO-030): 콤보 타임 진입 때 묻지 않는다. 2콤보 기술을 고른 뒤
    그 효과 없이는 이을 수 없는 3콤보 기술을 고르면 자동으로 사이드에서 브레이크한다.

    3콤보만 패에서 속도를 무시하고 잇고, 3콤보 후 콤보 타임을 끝낸다.
    """

    def build(self, hand_frames):
        from .game.drafts import build_effect_draft
        starter = attack('st', 'p1', frame=5, hit='콤보')
        hand = [attack(f'h{i}', 'p1', frame=frame) for i, frame in enumerate(hand_frames)]
        drift = {**attack('drift', 'p1', code='CRS-AT-054'), 'type': '특수', 'frame': None, 'damage': None}
        opposing = defense('opp', 'p2', top=None, mid=None, bottom=None)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [starter]
        state['players']['p1']['zones']['hand'] = hand
        state['players']['p1']['zones']['side'] = [drift]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(starter, *hand, drift, opposing)
        rules['cards']['CRS-AT-054'].update({
            'type': '특수', 'effect_definition': build_effect_draft('CRS-AT-054', DRIFT_TEXT, qna_ids=[594]),
        })
        engine = AutomaticGameEngine.initialize(state, rules, seed='drift-entry', run_startup=False)
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'st', 'card': starter},
            'p2': {'instance_id': 'opp', 'card': opposing},
        }
        return engine

    def open_combo(self, engine):
        item = {'owner': 'p1', 'source': 'st', 'special': False, 'combo_triggered': True}
        can_open = engine._combo_grant_can_open(item)
        if can_open:
            engine.grant_combo('p1', source='st', trigger_event=False)
            engine._continue()
        return can_open

    def followups(self, engine, first):
        action = next(
            a for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_first' and a['payload'].get('card_instance_id') == first
        )
        engine.submit_action('p1', action['action_id'])
        return [a for a in engine.legal_actions('p1') if a['type'] == 'select_combo_followup']

    def choose(self, engine, followups, second):
        action = next(a for a in followups if a['payload']['card_instance_id'] == second)
        engine.submit_action('p1', action['action_id'])

    def test_not_asked_on_combo_entry(self):
        engine = self.build([10, 2])
        self.assertTrue(self.open_combo(engine))
        self.assertIsNone(engine.engine_state.get('pending_decision'))
        self.assertEqual(engine._find_location('drift')[1], 'side')

    def test_slow_third_breaks_conversion_automatically(self):
        engine = self.build([10, 2])
        self.open_combo(engine)
        followups = self.followups(engine, 'h0')
        self.assertEqual(
            [(a['payload']['card_instance_id'], bool(a['payload']['proposal'].get('link_grant'))) for a in followups],
            [('h1', True)],
        )
        self.choose(engine, followups, 'h1')
        self.assertEqual(engine._find_location('drift')[1], 'break')
        used = [e['payload']['card_instance_id'] for e in engine.events if e['type'] == 'combo_card_used']
        self.assertEqual(used, ['h0', 'h1'])
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))
        self.assertFalse(any(e['type'] == 'combo_continuation_opened' for e in engine.events))

    def test_linkable_third_does_not_use_conversion(self):
        engine = self.build([10, 11, 12])
        self.open_combo(engine)
        followups = self.followups(engine, 'h0')
        by_card = {a['payload']['card_instance_id']: bool(a['payload']['proposal'].get('link_grant')) for a in followups}
        # 11은 그냥 이을 수 있고, 12는 드리프트 컨버전으로만 이을 수 있다.
        self.assertEqual(by_card, {'h1': False, 'h2': True})
        self.choose(engine, followups, 'h1')
        self.assertEqual(engine._find_location('drift')[1], 'side')
        self.assertFalse(any(e['type'] == 'combo_ended' for e in engine.events))

    def test_combo_ends_after_three_with_conversion(self):
        engine = self.build([10, 11, 12])
        self.open_combo(engine)
        followups = self.followups(engine, 'h0')
        self.choose(engine, followups, 'h2')
        self.assertEqual(engine._find_location('drift')[1], 'break')
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))
        self.assertFalse(any(e['type'] == 'combo_continuation_opened' for e in engine.events))

    def test_ending_combo_keeps_conversion_in_side(self):
        engine = self.build([10, 2])
        self.open_combo(engine)
        end = next(a for a in engine.legal_actions('p1') if a['type'] == 'end_combo')
        engine.submit_action('p1', end['action_id'])
        self.assertEqual(engine._find_location('drift')[1], 'side')
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))

    def test_not_offered_without_two_hand_techniques(self):
        engine = self.build([10])
        self.assertFalse(self.open_combo(engine))
        self.assertEqual(engine._find_location('drift')[1], 'side')


class IdenticalTokenPlayCostTests(SimpleTestCase):
    """피의 만찬: 루멘 존의 거미 4장을 제거하는 사용 비용은 고를 카드를 엔진이 정해 준다."""

    def test_spider_play_cost_is_paid_without_choice(self):
        feast = attack('feast', 'p1', code='PMP-AT-009', frame=7)
        spiders = [{
            'instance_id': f'spider-{i}', 'kind': 'token', 'owner': 'p1', 'code': 'PMP-AT-053',
            'name': '「거미」', 'type': '토큰', 'token_key': 'spider', 'face_up': True,
        } for i in range(5)]
        state = base_state([feast], [defense('guard', 'p2')])
        state['players']['p1']['zones']['lumen'] = spiders
        rules = ruleset(feast)
        rules['cards']['PMP-AT-009']['effect_definition'] = {
            **copy.deepcopy(rules['cards']['PMP-AT-009']['effect_definition']),
            'play_costs': [{'operation': 'delete_token', 'selector': {
                'kind': 'card', 'player': {'controller': True}, 'zones': ['lumen'],
                'min': 4, 'max': 4, 'where': {'token_key': 'spider'},
            }}],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='feast-cost', run_startup=False)
        engine.state['phase'] = 'ready'
        engine._ready_card('p1', 'feast')
        engine._continue()
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'play_cost')
        self.assertEqual(len(decision['auto_select']), 4)
        engine._submit_decision('p1', decision['id'], decision['auto_select'])
        engine._continue()
        left = [c for c in engine.state['players']['p1']['zones']['lumen'] if c.get('token_key') == 'spider']
        self.assertEqual(len(left), 1)
        self.assertEqual(engine._find_location('feast')[1], 'battle')


class UltimateTechniqueComboBanScopeTests(SimpleTestCase):
    """스톰슬레이어(얼티밋 존)의 "이 기술은 콤보에 사용할 수 없다"는 그 기술에만 적용된다."""

    BAN = {'abilities': [{
        'id': 'dfr-at-015-function', 'kind': 'function', 'mode': 'continuous',
        'timing': 'function', 'visibility': 'public',
        'effects': [{'op': 'prevent', 'kind': 'combo', 'player': {'controller': True}, 'duration': 'continuous'}],
    }]}

    def build(self, zone):
        slayer = attack('slayer', 'p1', code='DFR-AT-015', frame=6)
        follow = attack('follow', 'p1', frame=6)
        state = base_state([], [])
        state['players']['p1']['zones'][zone] = [slayer]
        state['players']['p1']['zones']['hand'] += [follow]
        rules = ruleset(slayer, follow)
        rules['cards']['DFR-AT-015']['effect_definition'] = self.BAN
        engine = AutomaticGameEngine.initialize(state, rules, seed=f'slayer-{zone}', run_startup=False)
        engine._refresh_continuous_rules()
        return engine, slayer, follow

    def test_ultimate_zone_ban_does_not_block_other_techniques(self):
        engine, slayer, follow = self.build('ultimate')
        self.assertFalse(engine._rule_blocked('combo', 'p1', follow))
        self.assertTrue(engine._rule_blocked('combo', 'p1', engine._find_card('slayer')))

    def test_ultimate_unguardable_text_applies_only_to_that_technique(self):
        """라스트 워드(얼티밋 존)의 "상대는 이 기술을 방어할 수 없다"가
        히트 매니퓰레이터 등 다른 기술의 방어까지 막던 문제."""
        last_word = attack('last-word', 'p1', code='RFS-AT-013', frame=6)
        manipulator = attack('manipulator', 'p1', frame=9)
        state = base_state([], [])
        state['players']['p1']['zones']['ultimate'] = [last_word]
        state['players']['p1']['zones']['battle'] = [manipulator]
        rules = ruleset(last_word, manipulator)
        rules['cards']['RFS-AT-013']['effect_definition'] = {'abilities': [{
            'id': 'rfs-at-013-function', 'kind': 'function', 'mode': 'continuous',
            'timing': 'function', 'visibility': 'public',
            'effects': [{'op': 'prevent', 'kind': 'guard', 'player': {'opponent': True}, 'duration': 'continuous'}],
        }]}
        engine = AutomaticGameEngine.initialize(state, rules, seed='last-word', run_startup=False)
        engine._refresh_continuous_rules()
        self.assertFalse(engine._rule_blocked('guard', 'p2', None, manipulator))
        self.assertTrue(engine._rule_blocked('guard', 'p2', None, engine._find_card('last-word')))

    def test_special_card_in_lumen_still_bans_globally(self):
        engine, slayer, follow = self.build('lumen')
        engine._find_card('slayer').update({'type': '특수', 'frame': None, 'damage': None})
        engine._refresh_continuous_rules()
        self.assertTrue(engine._rule_blocked('combo', 'p1', follow))


class CatchCardRevealTests(SimpleTestCase):
    """캐치한 기술은 공개된 채 배틀 존으로 이동한다(상대 화면에 뒷면으로 남지 않는다)."""

    def test_catch_move_event_is_public(self):
        source = attack('catch-source', 'p1', hit='+5')
        catcher = attack('catcher', 'p1', frame=3)
        opposing = attack('catch-opposing', 'p2')
        state = base_state([catcher], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p2']['zones']['battle'] = [opposing]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(source, catcher, opposing), seed='catch-reveal', run_startup=False,
        )
        engine.state['phase'] = 'battle'
        engine.engine_state['step'] = 'catch'
        engine.engine_state['catch'] = {'owner': 'p1', 'source': 'fp', 'max_speed': 5}
        engine.state['players']['p1']['fp'] = 5
        engine._play_catch('p1', 'catcher')
        moved = next(
            e for e in engine.events
            if e['type'] == 'card_moved' and e['payload'].get('card_instance_id') == 'catcher'
        )
        self.assertEqual(moved['visibility'], 'public')
        battle = engine.observe('p2')['state']['players']['p1']['zones']['battle']
        self.assertIn('catcher', [card.get('instance_id') for card in battle])


class ChildOfStarlightSpecialExclusionTests(SimpleTestCase):
    """별빛의 아이 ①: 사이드 덱의 특수 기술(빛의 루멘)은 세트 대상이 아니다."""

    def test_special_card_is_not_offered(self):
        from .game.drafts import build_effect_draft
        text = (
            '①턴당 1번 카운터/상쇄/캐치/콤보 시, 사이드 덱에서 '
            '[[state:saintess]] 효과를 가진 기술 1장을 이 기술에 세트할 수 있다.'
        )
        definition = build_effect_draft('DFR-AT-027', text)
        attach = next(a for a in definition['abilities'] if a['id'] == 'dfr-at-027-n1')
        selector = attach['effects'][0]['selector']
        self.assertEqual(selector['where'].get('type_not_contains'), '특수')
        technique = {**attack('saintess-attack', 'p1'), 'text': '①[[state:saintess]]: 효과'}
        light = {
            **attack('light-lumen', 'p1', code='LMI-AT-001'), 'type': '특수',
            'frame': None, 'damage': None, 'text': '①[[state:saintess]]: 효과',
        }
        state = base_state([], [])
        state['players']['p1']['zones']['side'] = [technique, light]
        engine = AutomaticGameEngine.initialize(state, ruleset(technique, light), seed='starlight', run_startup=False)
        options = engine.selector_options(selector, {'controller': 'p1'})
        self.assertEqual([option['id'] for option in options], ['saintess-attack'])


class RecoveryKeepsNegativeFpTests(SimpleTestCase):
    """Q-AUTO-023: 가디언·화접으로 캐치가 성립하지 않아도 음수 FP는 리커버리에서 유지된다."""

    def test_negative_fp_survives_recovery_when_opponent_has_fp(self):
        state = base_state([], [], p1_fp=-6, p2_fp=2)
        engine = AutomaticGameEngine.initialize(state, ruleset(), seed='recovery-fp', run_startup=False)
        engine._recovery_core()
        self.assertEqual(engine.state['players']['p1']['fp'], -6)
        self.assertEqual(engine.state['players']['p2']['fp'], 2)


class AttackClashSpeedTests(SimpleTestCase):
    """Q-AUTO-024: 공격 상쇄는 FP까지 반영한 판정 속도가 상대보다 느릴 때만 일어난다."""

    def judge(self, p1_fp):
        stomp = attack('stomp', 'p1', frame=7, position='하단', special='하단 상쇄')
        slide = attack('slide', 'p2', frame=6, position='하단')
        state = base_state([stomp], [slide], p1_fp=p1_fp)
        engine = AutomaticGameEngine.initialize(state, ruleset(stomp, slide), seed=f'clash-{p1_fp}', run_startup=False)
        act = lambda role, kind: engine.submit_action(role, next(
            a for a in engine.legal_actions(role) if a['type'] == kind)['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card'); act('p2', 'ready_card')
        return next(e for e in engine.events if e['type'] == 'battle_judged')['payload']['result']

    def test_slower_clash_attack_clashes(self):
        self.assertEqual(self.judge(0), {'p1': 'clash', 'p2': 'clash'})

    def test_clash_attack_made_faster_by_fp_counters(self):
        self.assertEqual(self.judge(2), {'p1': 'counter', 'p2': 'countered'})


class ClashTimingOwnerTests(SimpleTestCase):
    """6.1.3: "상쇄 시"는 "자신이 상쇄 시"다. 상쇄 판정을 쓴 쪽만 상쇄 시 효과를 맞는다.

    허퓨즈가 상대 방어를 상쇄로 바꿔 수비 상쇄가 나도 공격 측(레브)의 검은 깃털은
    유발되지 않는다. 공격끼리의 상쇄도 상쇄 판정을 가진 느린 공격 쪽만 해당한다.
    """

    ON_CLASH = {'abilities': [{
        'id': 'on-clash', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'clash',
        'visibility': 'public', 'trigger': {'event': 'clash'},
        'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 10}],
    }]}

    def run_battle(self, p1_card, p2_card):
        rules = ruleset(p1_card, p2_card)
        for card in (p1_card, p2_card):
            rules['cards'][card['code']]['effect_definition'] = self.ON_CLASH
        engine = AutomaticGameEngine.initialize(
            base_state([p1_card], [p2_card]), rules, seed='clash-owner', run_startup=False,
        )
        act = lambda role, kind: engine.submit_action(role, next(
            a for a in engine.legal_actions(role) if a['type'] == kind)['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card'); act('p2', 'ready_card')
        judged = next(e for e in engine.events if e['type'] == 'battle_judged')['payload']['result']
        resolved = [
            e['actor'] for e in engine.events
            if e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'on-clash'
        ]
        return judged, resolved

    def test_defense_clash_triggers_only_defender(self):
        hit = attack('hapfuse', 'p1', frame=11, position='상단')
        guard = defense('changed-guard', 'p2', top='상쇄')
        judged, resolved = self.run_battle(hit, guard)
        self.assertEqual(judged, {'p1': 'clash', 'p2': 'clash'})
        self.assertEqual(resolved, ['p2'])

    def test_attack_clash_triggers_only_slower_clashing_attack(self):
        cutter = attack('cutter', 'p1', frame=10, position='하단', special='하단 상쇄')
        slide = attack('slide', 'p2', frame=6, position='하단')
        judged, resolved = self.run_battle(cutter, slide)
        self.assertEqual(judged, {'p1': 'clash', 'p2': 'clash'})
        self.assertEqual(resolved, ['p1'])


class ChainedFpCatchTests(SimpleTestCase):
    """8.8.1 연속 캐치: 캐치 기술의 히트로 다시 같은 FP를 얻어도 다시 캐치할 수 있다.

    네메시스(히트 +5) → 달빛화살 캐치(히트 +5) → 패의 5속도 달빛펀치로 캐치.
    """

    def test_same_fp_after_catch_opens_next_catch(self):
        nemesis = attack('nemesis', 'p1', frame=8, hit='5')
        arrow = attack('arrow', 'p1', frame=5, hit='5')
        punch = attack('punch', 'p1', frame=5, hit='1')
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        state = base_state([nemesis, arrow, punch], [guard])
        engine = AutomaticGameEngine.initialize(
            state, ruleset(nemesis, arrow, punch, guard), seed='chain-catch', run_startup=False,
        )
        act = lambda role, kind, pick=None: engine.submit_action(role, next(
            a for a in engine.legal_actions(role)
            if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
        )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'nemesis'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        act('p1', 'play_catch_card', 'arrow')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        self.assertEqual(engine.engine_state['catch'].get('max_speed'), 5)
        act('p1', 'play_catch_card', 'punch')
        caught = [
            e['payload']['card_instance_id'] for e in engine.events
            if e['type'] == 'card_moved' and e['payload'].get('reason') == 'catch'
        ]
        self.assertEqual(caught, ['arrow', 'punch'])


class DeckRuleBreakAfterUseTimingTests(SimpleTestCase):
    """키메라 특성: 타 캐릭터 기술의 '사용 후 브레이크'는 그 기술의 사용 후 타이밍에 처리한다.

    배틀 정리까지 미루면 프레임 캐치보다 늦게 브레이크된다.
    """

    def build(self, ready_imported=True, catch_imported=False):
        ready = attack('ready', 'p1', frame=8, hit='5')
        arrow = attack('arrow', 'p1', frame=5, hit='5')
        punch = attack('punch', 'p1', frame=5, hit='1')
        if ready_imported:
            ready['break_after_use'] = True
        if catch_imported:
            arrow['break_after_use'] = True
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        engine = AutomaticGameEngine.initialize(
            base_state([ready, arrow, punch], [guard]),
            ruleset(ready, arrow, punch, guard), seed='after-use-break', run_startup=False,
        )

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        return engine, act

    def zone_of(self, engine, instance_id):
        return engine._find_location(instance_id)[1]

    def test_ready_card_breaks_before_frame_catch_opens(self):
        engine, act = self.build()
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'ready'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        self.assertEqual(self.zone_of(engine, 'ready'), 'break')

    def test_catch_card_breaks_before_next_catch_opens(self):
        engine, act = self.build(ready_imported=False, catch_imported=True)
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'ready'); act('p2', 'ready_card')
        act('p1', 'play_catch_card', 'arrow')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        self.assertEqual(self.zone_of(engine, 'arrow'), 'break')
        breaks = [
            e for e in engine.events
            if e['type'] == 'card_broken' and e['payload'].get('card_instance_id') == 'arrow'
        ]
        self.assertEqual(len(breaks), 1)


class ChimeraImportedFunctionTests(SimpleTestCase):
    """키메라 특성: 가져온 기술은 번호 효과(①…)만 무효이고, 번호 없는 기능은 적용된다."""

    def test_unnumbered_function_applies_and_numbered_effect_is_negated(self):
        from .game.drafts import build_effect_draft

        imported = attack('imported', 'p1', code='IMPORTED', frame=5, position='상단')
        guard = defense('guard', 'p2', top='방어')
        state = base_state([imported], [guard])
        state['players']['p1']['character'] = {'id': 15}
        state['players']['p2']['character'] = {'id': 2}
        rules = ruleset(imported, guard)
        rules['cards']['IMPORTED']['character_id'] = 3
        rules['cards']['IMPORTED']['type'] = '공격'
        rules['cards']['IMPORTED']['effect_definition'] = build_effect_draft(
            'IMPORTED', '이 기술은 방어할 수 없다.\n①히트 시, 자신은 2FP를 얻는다.',
        )
        rules['characters'] = {
            '2': {'id': 2, 'key': 'opponent'},
            '3': {'id': 3, 'key': 'foreign'},
            '15': {'id': 15, 'key': 'chimera', 'deck_rules': {
                'other_character_cards': {
                    'allowed_types': ['공격'], 'exclude_ultimate': True,
                    'exclude_character_ids': [1], 'max_per_character': 3,
                    'treat_as_own_character': True, 'negate_effects': True,
                    'break_after_use': True,
                },
            }},
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='chimera-function', run_startup=False)
        live = engine._find_card('imported')
        self.assertTrue(live.get('numbered_effects_negated'))
        self.assertNotEqual(engine._definition_for_card(live), {})

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'imported'); act('p2', 'ready_card')
        results = [e['payload'] for e in engine.events if e['type'] == 'battle_judged']
        self.assertTrue(results, [e['type'] for e in engine.events][-30:])
        self.assertEqual((results[-1].get('result') or results[-1]).get('p1'), 'hit')
        self.assertFalse(any(
            e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'imported-n1'
            for e in engine.events
        ))
        self.assertEqual(engine.state['players']['p1']['fp'], 0)


class AiWorkerRulesetConnectionTests(SimpleTestCase):
    """AI 워커가 끊긴 MySQL 연결로 새 룰셋을 읽다 실패하면 한 번 다시 연결해 읽는다."""

    def test_retries_once_after_lost_connection(self):
        from unittest import mock

        from django.db.utils import OperationalError

        from . import ai_compute

        calls = []

        def flaky(release_id):
            calls.append(release_id)
            if len(calls) == 1:
                raise OperationalError(2013, 'Lost connection to MySQL server during query')
            return {'version': 'ok'}

        with mock.patch('battlelog.automatic_services._cached_ruleset', side_effect=flaky), \
                mock.patch('django.db.connection.close') as close:
            self.assertEqual(ai_compute._worker_ruleset(6), {'version': 'ok'})
        self.assertEqual(calls, [6, 6])
        self.assertEqual(close.call_count, 2)

    def test_second_failure_is_raised(self):
        from unittest import mock

        from django.db.utils import OperationalError

        from . import ai_compute

        with mock.patch(
            'battlelog.automatic_services._cached_ruleset',
            side_effect=OperationalError(2013, 'lost'),
        ), mock.patch('django.db.connection.close'):
            with self.assertRaises(OperationalError):
                ai_compute._worker_ruleset(6)


    def test_pool_spawns_workers_instead_of_forking(self):
        """fork는 서버의 MySQL 소켓을 워커와 공유해 첫 질의부터 연결이 끊긴다."""
        from unittest import mock

        from . import ai_compute

        with mock.patch.object(ai_compute, '_pool', None),                 mock.patch.object(ai_compute, 'ProcessPoolExecutor') as executor:
            ai_compute._get_pool()
        self.assertEqual(executor.call_args.kwargs['mp_context'].get_start_method(), 'spawn')


class ComboPairFollowupConditionTests(SimpleTestCase):
    """2·3콤보를 함께 낼 때 2번째 카드의 사용 조건은 1번째 카드 처리 후 기준으로 본다."""

    def build(self, first_effect, second_condition, *, filler=False):
        opener = attack('opener', 'p1', frame=8, hit='콤보')
        first = attack('first', 'p1', code='FIRST', frame=5)
        second = attack('second', 'p1', code='SECOND', frame=6)
        extra = [attack('filler', 'p1', code='FILLER', frame=6)] if filler else []
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        rules = ruleset(opener, first, second, guard, *extra)
        rules['cards']['FIRST']['effect_definition'] = {'abilities': [{
            'id': 'first-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'use',
            'visibility': 'public', 'trigger': {'event': 'use'}, 'active_zones': ['battle'],
            'effects': [first_effect],
        }]}
        rules['cards']['SECOND']['effect_definition'] = {
            'abilities': [], 'play_condition': second_condition,
        }
        engine = AutomaticGameEngine.initialize(
            base_state([opener, first, second, *extra], [guard]), rules,
            seed='combo-followup-condition', run_startup=False,
        )

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'opener'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        return engine

    def pair_offered(self, engine):
        combo = engine.engine_state.get('combo') or {}
        return any(
            action.get('type') == 'play_combo_pair'
            and (action.get('payload') or {}).get('card_instance_ids') == ['first', 'second']
            for action in engine._combo_actions('p1', combo)
        )

    def test_counter_gained_by_first_card_allows_second(self):
        engine = self.build(
            {'op': 'change_counter', 'player': {'controller': True}, 'counter': 'test_charge', 'amount': 1},
            {'op': 'counter_at_least', 'player': {'controller': True}, 'counter': 'test_charge', 'value': 1},
        )
        self.assertTrue(self.pair_offered(engine))

    def test_down_stance_from_first_card_blocks_second(self):
        engine = self.build(
            {'op': 'gain_state', 'player': {'controller': True}, 'state': 'down_stance'},
            {'op': 'not', 'condition': {
                'op': 'has_state', 'player': {'controller': True}, 'state': 'down_stance',
            }},
            filler=True,
        )
        self.assertFalse(self.pair_offered(engine))
        combo = engine.engine_state.get('combo') or {}
        self.assertTrue(any(
            (action.get('payload') or {}).get('card_instance_ids') == ['first', 'filler']
            for action in engine._combo_actions('p1', combo)
        ))
        self.assertFalse(engine.state['players']['p1'].get('passive_state', {}).get('down_stance'))


SAFETY_DISTANCE_TEXT = (
    '게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. '
    '①기술의 사용 시, 상대 기술의 가드 판정이 <-7> 이상이라면 '
    '패에서 수비 기술 1장을 버리고 이 기술을 브레이크할 수 있다. '
    '그 경우, 이번 턴 상대는 추가로 카드를 사용할 수 없다.'
)


class SafetyDistanceLumenTriggerTests(SimpleTestCase):
    """세이프티 디스턴스: 루멘 존에서 자신의 기술 사용 시 유발한다(상대 사용 시에는 아님)."""

    def build(self):
        from .game.drafts import build_effect_draft

        mine = attack('mine', 'p1', code='MINE', frame=5)
        spare = defense('spare', 'p1')
        theirs = attack('theirs', 'p2', code='THEIRS', frame=6)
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
        engine = AutomaticGameEngine.initialize(state, rules, seed='safety-distance', run_startup=False)

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'mine'); act('p2', 'ready_card')
        return engine

    def test_own_technique_use_offers_safety_distance_once(self):
        engine = self.build()
        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('owner'), 'p1')
        self.assertEqual(decision.get('kind'), 'optional_effect')
        ability = ((decision.get('continuation') or {}).get('item') or {}).get('ability') or {}
        self.assertEqual(ability.get('id'), 'cb03-at-034-n1')
        engine._submit_decision('p1', decision['id'], ['accept'])
        engine._continue()
        choice = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(choice.get('kind'), 'effect_choice')
        engine._submit_decision('p1', choice['id'], ['spare'])
        engine._continue()
        self.assertEqual(engine._find_location('p1-distance')[1], 'break')
        self.assertEqual(engine._find_location('spare')[1], 'list')
        offers = [
            e for e in engine.events
            if e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'cb03-at-034-n1'
        ]
        self.assertEqual(len(offers), 1)


class ArmLumenOwnComboOnlyTests(SimpleTestCase):
    """어질리티 핸즈·멧서 슈나이더 ①은 루멘 존에서 자신의 콤보에만 유발한다."""

    TEXTS = {
        'RFS-AT-015': (
            '"L ARM"명을 포함하는 기술은 루멘 존에 1장만 배치할 수 있다.\n'
            '①턴당 1번 콤보 시, 리스트의 <[[character:pinp]]> 기술 '
            '1장을 콤보에 사용할 수 있다.'
        ),
        'RFS-AT-018': (
            '"R ARM"명을 포함하는 기술은 루멘 존에 1장만 배치할 수 있다.\n'
            '①턴당 1번 <[[character:pinp]]> 기술의 콤보 시, 해당 기술에 '
            '이하의 효과를 적용할 수 있다.\n'
            '-해당 기술 데미지+300\n'
            '-사용 후, 해당 기술을 사이드 덱으로 보낸다.'
        ),
    }

    def test_migration_matches_draft_condition(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0038_arm_lumen_own_combo_only')
        for (code, ability_id), (condition, _old) in migration.CHANGES.items():
            definition = build_effect_draft(code, self.TEXTS[code])
            ability = next(a for a in definition['abilities'] if a['id'] == ability_id)
            self.assertEqual(ability['condition'], condition, code)

    def test_opponent_combo_does_not_offer(self):
        from .game import review

        for runner, code in (
            (review._run_rfs_at_015_combo_scenario, 'RFS-AT-015'),
            (review._run_rfs_at_018_combo_scenario, 'RFS-AT-018'),
        ):
            from .game.drafts import build_effect_draft

            definition = build_effect_draft(code, self.TEXTS[code])
            snapshot = {'code': code, 'name': code, 'type': '특수', 'text': self.TEXTS[code]}
            own = runner(definition, snapshot, 'p1')
            opponent = runner(definition, snapshot, 'p1', event_owner='p2')
            self.assertTrue(own['offered'], code)
            self.assertFalse(opponent['offered'], code)
            self.assertFalse(opponent['resolved'], code)


ENDLESS_BALLARE_TEXT = (
    '이 기술은 자신의 체력이 3000 이하일 경우에만 사용할 수 있다.\n'
    '이 기술은 데미지 보정을 받지 않는다.\n'
    '①사용 시, 이번 턴 리커버리 페이즈 종료 시에 패/리스트/사이드 '
    '덱의 [엔드리스 발라레]를 브레이크한다.\n'
    '②콤보 타임 종료 시, 이하의 효과를 적용한다.\n'
    '-리스트나 배틀 존의 기술을 3장까지 패로 가져올 수 있다.\n'
    '-상대는 리스트에서 기술 1장을 획득할 수 있다.\n\n'
    '-레디 페이즈를 다시 진행한다.'
)


class EndlessBallareReadyRestartFpTests(SimpleTestCase):
    """엔드리스 발라레 ②로 레디를 다시 진행해도 콤보 타임 종료 시 양쪽 FP는 0이 된다(룰 8.4.2)."""

    def test_ready_restart_clears_both_fp(self):
        from .game.drafts import build_effect_draft

        endless = attack('endless', 'p1', code='DFR-AT-020', frame=9, damage=100)
        endless['name'] = '엔드리스 발라레'
        starter = attack('starter', 'p1', code='STARTER')
        opposing = attack('opposing', 'p2', code='OPPOSING')
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['hp'] = 3000
        state['players']['p1']['fp'] = 6
        state['players']['p2']['fp'] = -2
        state['players']['p1']['zones']['battle'] = [starter, endless]
        state['players']['p2']['zones']['battle'] = [opposing]
        release = ruleset(endless, starter, opposing)
        release['cards']['DFR-AT-020']['effect_definition'] = build_effect_draft(
            'DFR-AT-020', ENDLESS_BALLARE_TEXT,
        )
        engine = AutomaticGameEngine(state, release, seed='endless-fp')
        engine.engine_state.update({
            'step': 'combo',
            'combo': {
                'owner': 'p1', 'source': starter['instance_id'],
                'used': [endless['instance_id']], 'next_penalty': 200,
            },
        })
        engine.end_combo()
        engine._continue()
        for _ in range(4):
            decision = engine.engine_state.get('pending_decision')
            if not decision:
                break
            engine._submit_decision(decision['owner'], decision['id'], [])
            engine._continue()

        self.assertEqual(engine.state['phase'], 'ready')
        self.assertEqual(engine.state['players']['p1']['fp'], 0)
        self.assertEqual(engine.state['players']['p2']['fp'], 0)


DIVERTISSEMENT_TEXT = (
    '①콤보 시, [[token:hidden_bond]]카운터 3개가 있을 경우 리스트에서 '
    '사용할 수 있다.\n'
    '②콤보 시, [[token:hidden_bond]]카운터 1개를 소모하고 이 기술 외 '
    '콤보에 사용한 〈발〉 혹은 〈손〉판정 기술 1장을 속도를 무시하고 '
    '이 기술 뒤에 이을 수 있다.\n'
    '그 기술의 사용 후, 콤보 타임을 종료하고 해당 기술을 패로 가져온다.'
)


class DivertissementOwnSpeedTests(SimpleTestCase):
    """디베르티스망 ②의 속도 무시는 뒤에 잇는 기술의 것이다. 자신은 9속 뒤 13속으로 이을 수 없다."""

    def pairs(self, definition):
        one_combo = attack('one', 'p1', frame=3, damage=500, hit='콤보')
        one_combo['body'] = '손'
        diver = attack('diver', 'p1', code='CRS-AT-037', frame=13, damage=400)
        low = attack('low', 'p1', code='LOW', frame=9, damage=400)
        state = base_state([diver, low], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [one_combo]
        state['players']['p1']['passive_state']['hidden_bond'] = {'count': 1, 'label': 'hidden_bond'}
        release = ruleset(one_combo, diver, low)
        release['cards']['CRS-AT-037']['effect_definition'] = definition
        engine = AutomaticGameEngine.initialize(state, release, seed='divertissement-speed')
        engine.state['phase'] = 'battle'
        engine.grant_combo('p1', source=one_combo['instance_id'])
        return [
            action['payload']['card_instance_ids']
            for action in engine._combo_actions('p1', engine.engine_state['combo'])
            if action['type'] == 'play_combo_pair'
        ]

    def test_cannot_follow_nine_speed_but_reuse_pair_remains(self):
        from .game.drafts import build_effect_draft

        definition = build_effect_draft('CRS-AT-037', DIVERTISSEMENT_TEXT)
        self.assertFalse(any(rule.get('ignore_speed') for rule in definition['combo_rules']))
        pairs = self.pairs(definition)
        self.assertNotIn(['low', 'diver'], pairs)
        self.assertIn(['diver', 'one'], pairs)  # Q&A 643: 디베르티스망 → 손/발 기술 재사용

    def test_migration_removes_own_ignore_speed(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0039_divertissement_own_speed')
        definition = build_effect_draft('CRS-AT-037', DIVERTISSEMENT_TEXT)
        legacy = [*definition['combo_rules'], {'ignore_speed': True, 'numbered_effect': True}]
        self.assertEqual(migration.fixed_rules(legacy), definition['combo_rules'])


class MujinActivationAndBreakTests(SimpleTestCase):
    """음양순환극 무진: 3000 이하면 유발 타이밍마다 적용을 고르고, 브레이크는 모든 유발이 끝난 뒤 본다."""

    def build(self, *, yin=0, yang=1, hp=3000):
        from .game.drafts import build_effect_draft
        from .game.review import _cb01_at_025_bagua_definition

        mujin = {
            'instance_id': 'p1-mujin', 'kind': 'card', 'owner': 'p1', 'code': 'CB01-AT-025',
            'name': '음양순환극 무진', 'type': '특수', 'ultimate': True, 'face_up': True,
        }
        bagua = {
            'instance_id': 'p1-bagua', 'kind': 'card', 'owner': 'p1', 'code': 'UNC-PS-001',
            'name': '팔괘엔진', 'type': '특성', 'face_up': True,
        }
        opposing = attack('opposing', 'p2', code='OPPOSING')
        state = base_state([], [opposing])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['ultimate'] = [mujin]
        state['players']['p1']['zones']['passive'] = [bagua]
        state['players']['p1']['hp'] = hp
        state['players']['p1']['passive_state']['yin'] = {'count': yin}
        state['players']['p1']['passive_state']['yang'] = {'count': yang}
        rules = ruleset(opposing)
        rules['cards']['CB01-AT-025'] = {**mujin, 'effect_definition': build_effect_draft('CB01-AT-025', '검토용 원문')}
        rules['cards']['UNC-PS-001'] = {**bagua, 'effect_definition': _cb01_at_025_bagua_definition()}
        engine = AutomaticGameEngine(state, rules, seed='mujin-activation')
        engine.state['phase'] = 'battle'
        return engine

    def tao_hit(self, engine, frame=8):
        tao = attack('tao', 'p1', code='TAO', frame=frame)
        tao['character_key'] = 'tao'
        engine._fire('damage_after', {
            'controller': 'p1', 'player': 'p2', 'amount': 300,
            'source_card_instance_id': 'tao', 'source_card': tao, 'event_card': tao,
        })
        engine._continue()

    def decide(self, engine, pick):
        decision = engine.engine_state['pending_decision']
        option = next(option['id'] for option in decision['options'] if pick(option))
        engine._submit_decision(decision['owner'], decision['id'], [option])
        engine._continue()
        return decision

    def counters(self, engine):
        state = engine.state['players']['p1']['passive_state']
        return state['yin']['count'], state['yang']['count']

    def test_activate_first_then_choose_yin_does_not_break(self):
        engine = self.build()
        self.tao_hit(engine)
        order = self.decide(engine, lambda option: 'cb01' in str(option.get('label')) or '무진' in str(option.get('label')))
        # 순서 선택에서 임의 효과(무진 적용)를 먼저 고르면 그 효과를 발동한 것이다.
        self.assertEqual(order['kind'], 'effect_order')
        self.assertTrue(engine.state['players']['p1']['passive_state']['mujin_active']['value'])
        self.assertIsNotNone(engine._find_card('p1-mujin', owner='p1', zone='ultimate'))  # 적용 직후 브레이크 안 됨
        self.decide(engine, lambda option: option['id'] == 'yin')
        self.assertEqual(self.counters(engine), (1, 1))
        self.assertIsNone(engine.engine_state.get('pending_decision'))
        self.assertIsNotNone(engine._find_card('p1-mujin', owner='p1', zone='ultimate'))

    def test_declining_offers_again_and_accepting_stops_offers(self):
        engine = self.build(yin=1, yang=1)
        engine._fire('phase_start', {'phase': 'battle'})
        engine._continue()
        self.decide(engine, lambda option: option['id'] == 'decline')
        self.assertFalse(engine.state['players']['p1']['passive_state'].get('mujin_active'))
        engine._fire('phase_start', {'phase': 'battle'})
        engine._continue()
        self.decide(engine, lambda option: option['id'] == 'accept')
        self.assertTrue(engine.state['players']['p1']['passive_state']['mujin_active']['value'])
        engine._fire('phase_start', {'phase': 'battle'})
        engine._continue()
        self.assertIsNone(engine.engine_state.get('pending_decision'))

    def test_active_mujin_breaks_after_triggers_when_counter_is_zero(self):
        engine = self.build(yin=1, yang=1)
        engine.state['players']['p1']['passive_state']['mujin_active'] = {'value': True}
        engine.change_counter('p1', 'yin', -1)
        engine._continue()
        self.assertIsNotNone(engine._find_card('p1-mujin', owner='p1', zone='break'))

    def test_activating_with_a_zero_counter_breaks_after_triggers(self):
        # 적용할 때 이미 음 카운터가 0개면 카운터 변화가 없어도 모든 유발 해결 후 브레이크한다.
        engine = self.build(yin=0, yang=2)
        engine._fire('phase_start', {'phase': 'battle'})
        engine._continue()
        self.decide(engine, lambda option: option['id'] == 'accept')
        self.assertIsNotNone(engine._find_card('p1-mujin', owner='p1', zone='break'))

    def test_migration_replaces_legacy_counter_changed_break(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0061_tao_yin_any_hit_and_mujin_state_break')
        draft = build_effect_draft('CB01-AT-025', '검토용 원문')
        expected = [
            {key: value for key, value in ability.items() if key not in {'draft', 'source_refs'}}
            for ability in draft['abilities']
        ]
        actual = [
            {key: value for key, value in ability.items() if key != 'draft'}
            for ability in migration.MUJIN_ABILITIES
        ]
        self.assertEqual(actual, expected)


class NegatedNumberedRootComboRuleTests(SimpleTestCase):
    """번호 효과만 쓰는 루트 combo_rules(라이! 레피! 로켓! ②)는 키메라가 가져와 번호 효과가 무효면 적용하지 않는다."""

    def build(self, negated):
        opener = attack('opener', 'p1', frame=8, hit='콤보')
        first = attack('first', 'p1', code='FIRST', frame=12, damage=600)
        rocket = attack('rocket', 'p1', code='ROCKET', frame=13, damage=1200)
        if negated:
            rocket['numbered_effects_negated'] = True
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        rules = ruleset(opener, first, rocket, guard)
        rules['cards']['ROCKET']['effect_definition'] = {
            'abilities': [{
                'id': 'rocket-n2', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'combo',
                'visibility': 'public', 'trigger': {'event': 'combo'},
                'effects': [{'op': 'static_rule', 'rules': ['combo_rules']}],
            }],
            'combo_rules': [{'min_combo': 4, 'damage_bonus': -400}],
        }
        engine = AutomaticGameEngine.initialize(
            base_state([opener, first, rocket], [guard]), rules,
            seed='negated-root-combo-rule', run_startup=False,
        )
        for role, kind, pick in (('p1', 'pass_phase', None), ('p2', 'pass_phase', None),
                                 ('p1', 'ready_card', 'opener'), ('p2', 'ready_card', None)):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        return engine

    def pair_offered(self, engine):
        combo = engine.engine_state.get('combo') or {}
        return any(
            (action.get('payload') or {}).get('card_instance_ids') == ['first', 'rocket']
            for action in engine._combo_actions('p1', combo)
        )

    def test_negated_numbered_restriction_is_ignored(self):
        engine = self.build(negated=True)
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        self.assertTrue(self.pair_offered(engine))

    def test_restriction_applies_without_negation(self):
        engine = self.build(negated=False)
        self.assertFalse(self.pair_offered(engine))


PROVIDENCE_TEXT = (
    '루멘 존의 이 기술은 다른 기술의 효과를 받지 않는다.\n'
    '이 기술을 덱에 편성할 경우, 특수 기술은 [[character:chimera]]의 기술만 편성할 수 있다. \n'
    '게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. \n'
    '①이 기술이 루멘 존에 있는 동안 이하의 효과를 적용한다. \n'
    '- 자신의 기술이 브레이크 될 때마다 리스트에서 1장을 획득할 수 있다. '
    '이 효과는 콤보 타임 중에는 적용하지 않는다. \n'
    '-패  매수 상한이 1장 늘어난다.'
)


class ProvidenceOneComboAfterUseBreakTests(SimpleTestCase):
    """콤보 판정이 난 1콤보 기술의 사용 후 브레이크는 콤보 타임 중이라 섭리의 궤가 유발되지 않는다(8.1.1)."""

    def run_battle(self, hit):
        from .game.drafts import build_effect_draft

        mine = attack('mine', 'p1', code='MINE', frame=5, damage=300, hit=hit)
        mine['break_after_use'] = True
        listed = attack('listed', 'p1', code='LISTED', frame=9)
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        providence = {
            'instance_id': 'p1-providence', 'kind': 'card', 'owner': 'p1',
            'code': 'CB02-AT-002', 'name': '섭리의 궤', 'type': '특수', 'face_up': True,
        }
        state = base_state([mine], [guard])
        state['players']['p1']['zones']['list'] = [listed]
        state['players']['p1']['zones']['lumen'] = [providence]
        rules = ruleset(mine, listed, guard)
        rules['cards']['CB02-AT-002'] = {
            **providence, 'effect_definition': build_effect_draft('CB02-AT-002', PROVIDENCE_TEXT),
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='providence-one-combo', run_startup=False)
        for role, kind, pick in (('p1', 'pass_phase', None), ('p2', 'pass_phase', None),
                                 ('p1', 'ready_card', 'mine'), ('p2', 'ready_card', None)):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        self.assertIsNotNone(engine._find_card('mine', owner='p1', zone='break'))
        return engine

    def providence_offered(self, engine):
        return any(
            event.get('type') == 'decision_requested'
            and (event.get('payload') or {}).get('kind') == 'optional_effect'
            for event in engine.events
        )

    def test_one_combo_after_use_break_does_not_offer(self):
        engine = self.run_battle('콤보')
        self.assertFalse(self.providence_offered(engine))
        self.assertFalse(engine.engine_state.get('combo_time'))

    def test_normal_hit_after_use_break_still_offers(self):
        engine = self.run_battle('2')
        self.assertTrue(self.providence_offered(engine))


TEMPO_DE_DEUX_TEXT = (
    '①1턴에 1번 콤보 시, [[token:hidden_bond]]카운터가 있을 경우 배틀 존의 이 기술을 '
    '다른 <[[character:viola]]> 기술 뒤에 속도를 무시하고 이을 수 있다. \n'
    '②이 기술이 한 턴에 두 번 이상 사용되었을 경우, 이 기술은 데미지 보정을 적용하지 않는다.'
)


class TempoDeDeuxRepeatUseWaiverTests(SimpleTestCase):
    """템포 드 두 ②: 이번 턴 첫 사용이면 콤보 데미지 보정을 그대로 받는다."""

    def combo_damage(self, *, used_before):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', frame=8, hit='콤보')
        mid = attack('mid', 'p1', code='MID', frame=5, damage=400)
        tempo = attack('tempo', 'p1', code='CB02-AT-026', frame=6, damage=300)
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        rules = ruleset(opener, mid, tempo, guard)
        rules['cards']['CB02-AT-026']['effect_definition'] = build_effect_draft(
            'CB02-AT-026', TEMPO_DE_DEUX_TEXT,
        )
        engine = AutomaticGameEngine.initialize(
            base_state([opener, mid, tempo], [guard]), rules,
            seed='tempo-de-deux-waiver', run_startup=False,
        )

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'opener'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        if used_before:
            engine._mark_card_used(engine._find_card('tempo'), 'p1', 'ready')
        pair = next(
            a for a in engine._combo_actions('p1', engine.engine_state['combo'])
            if a['type'] == 'play_combo_pair'
            and a['payload']['card_instance_ids'] == ['mid', 'tempo']
        )
        payload = pair['payload']
        first = next(
            a for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_first'
            and a['payload']['card_instance_id'] == 'mid'
            and a['payload']['combo_speed'] == payload['combo_speeds'][0]
        )
        engine.submit_action('p1', first['action_id'])
        engine.submit_action('p1', next(
            a for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_followup' and a['payload'].get('proposal') == payload
        )['action_id'])
        damages = [
            e['payload']['amount'] for e in engine.events
            if e['type'] == 'damage_dealt' and e['payload'].get('target') == 'p2'
        ]
        return damages[-1]

    def test_first_use_keeps_three_combo_penalty(self):
        self.assertEqual(self.combo_damage(used_before=False), 100)

    def test_second_use_ignores_penalty(self):
        self.assertEqual(self.combo_damage(used_before=True), 300)


class TempoDeDeuxAfterCatchTests(SimpleTestCase):
    """템포 드 두 ①: 히트 후 다른 비올라 기술로 캐치해 콤보에 들어가면 2콤보로 다시 쓴다."""

    def build(self, *, catcher='viola', old_release=False):
        from .game.drafts import build_effect_draft
        tempo = attack('tempo', 'p1', code='CB02-AT-026', frame=11, damage=300, hit='8', counter='콤보')
        catch = attack('catch', 'p1', code='CATCH', frame=5, damage=600, hit='콤보')
        follow = attack('follow', 'p1', code='FOLLOW', frame=12, damage=700)
        tempo['character_key'] = follow['character_key'] = 'viola'
        catch['character_key'] = catcher
        foe = defense('foe', 'p2', top=None, mid=None, bottom=None)
        cards = [tempo, catch, follow]
        definition = build_effect_draft('CB02-AT-026', TEMPO_DE_DEUX_TEXT)
        if old_release:
            definition['combo_rules'][0]['min_combo'] = 3
        engine = _combo_engine({'hand': cards}, [foe], cards, definitions={'CB02-AT-026': definition})
        engine.state['players']['p1']['passive_state']['hidden_bond'] = {'count': 1, 'label': '은연'}
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'tempo')
        _act(engine, 'p2', 'ready_card', 'foe')
        return engine

    def firsts(self, engine):
        return [
            a['payload']['card_instance_id'] for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_first'
        ]

    def test_reused_as_two_combo_after_viola_catch(self):
        for old_release in (False, True):
            with self.subTest(old_release=old_release):
                engine = self.build(old_release=old_release)
                _act(engine, 'p1', 'play_catch_card', 'catch')
                self.assertIn('tempo', self.firsts(engine))
                _act(engine, 'p1', 'select_combo_first', 'tempo')
                _act(engine, 'p1', 'select_combo_followup', 'follow')
                # ②로 두 번째 사용이라 보정을 받지 않는다. 3콤보는 -200.
                damages = [e['payload']['amount'] for e in engine.events if e['type'] == 'damage_dealt']
                self.assertEqual(damages[-3:], [600, 300, 500])

    def finish_battle(self, engine):
        for _ in range(20):
            if engine.state['phase'] != 'battle':
                return
            action = next(
                (a for a in engine.legal_actions('p1') + engine.legal_actions('p2')
                 if a['type'] in ('pass_combo', 'end_combo', 'pass_catch', 'decline_catch')), None,
            )
            self.assertIsNotNone(action, engine.engine_state.get('step'))
            role = 'p1' if action in engine.legal_actions('p1') else 'p2'
            engine.submit_action(role, action['action_id'])
        self.fail('배틀이 끝나지 않았습니다.')

    def test_reused_card_goes_to_list_after_combo(self):
        """콤보에 다시 쓴 템포 드 두는 레디한 기술이어도 배틀 종료 시 리스트로 간다."""
        engine = self.build()
        _act(engine, 'p1', 'play_catch_card', 'catch')
        _act(engine, 'p1', 'select_combo_first', 'tempo')
        _act(engine, 'p1', 'select_combo_followup', 'follow')
        self.finish_battle(engine)
        for card in ('tempo', 'catch', 'follow'):
            self.assertEqual(engine._find_location(card)[:2], ('p1', 'list'), card)
        self.assertNotIn('combo_used_ids', engine.engine_state)

    def test_unused_ready_card_still_returns_to_hand(self):
        """캐치 콤보에 다시 쓰지 않은 템포 드 두는 종전대로 패로 돌아온다."""
        engine = self.build()
        _act(engine, 'p1', 'play_catch_card', 'catch')
        self.finish_battle(engine)
        self.assertEqual(engine._find_location('tempo')[:2], ('p1', 'hand'))
        self.assertEqual(engine._find_location('catch')[:2], ('p1', 'list'))

    def test_other_character_catch_does_not_allow_reuse(self):
        engine = self.build(catcher='other')
        _act(engine, 'p1', 'play_catch_card', 'catch')
        self.assertNotIn('tempo', self.firsts(engine))

    def test_cannot_follow_itself_when_it_opened_the_combo(self):
        engine = self.build()
        combo = {'owner': 'p1', 'source': 'tempo', 'used': [], 'last_speed': 11}
        self.assertFalse(engine._combo_zone_allowed('p1', engine._find_card('tempo'), 'battle', combo))


RAI_CHOP_TEXT = (
    '이 기술은 발 판정만 상쇄할 수 있다.\n'
    '①콤보 시 속도에 관계없이 [[keyword:lefi]]명이 들어간 기술 다음으로 이을 수 있다.\n'
    '②[[state:over_limit]]: 콤보 시 루멘 존에 있는 기술 1장을 브레이크 후 리스트에서 기술 1장을 획득한다.'
)
OVER_LIMIT_TEXT = (
    '①[[keyword:rai]] 및 [[keyword:lefi]]명이 들어간 기술의 사용 후, 패나 리스트에서 기술 1장을 루멘 존으로 보낸다.\n'
    '②루멘 존에 공격·수비 기술이 4장 이상일 때 [[state:over_limit]]상태가 되며 이하의 효과를 적용한다.\n'
    '-모든 <[[character:nya]] 공격> 기술 데미지+100\n'
    '-리커버리 페이즈 시 루멘 존에 있는 <[[character:nya]]> 기술 1장을 브레이크 하거나\n'
    '패나 리스트에서 기술 2장을 루멘 존으로 보낸다.\n'
    '-루멘 페이즈 시 루멘 존의 기술이 8장 이상일 경우\n'
    '그 기술 1장당 100데미지를 받고 공격·수비 기술을 모두 리스트로 보낸다. \n'
    '그 후, 2FP를 잃고 [[state:over_limit]]을 해제한다.'
)


class CatchComboJudgmentOrderTests(SimpleTestCase):
    """캐치한 기술의 "콤보 시"도 배틀·콤보처럼 데미지와 "사용 후"보다 먼저 해결한다(Q&A 78·387)."""

    def play(self, *, lumen, how='catch'):
        """라이! 촙!을 캐치 또는 레디로 히트시키고, 나온 선택을 모두 첫 후보로 고른다."""
        from .game.drafts import build_effect_draft
        opener = attack('opener', 'p1', code='OPENER', frame=8, damage=300, hit='9')
        chop = attack('chop', 'p1', code='ST1-005', frame=9, damage=500, hit='콤보')
        chop.update({'name': '라이! 촙!', 'character_key': 'nya'})
        spares = [attack(f'spare{n}', 'p1', code=f'SPARE{n}', frame=20 + n) for n in range(2)]
        stacked = [
            {**attack(f'lumen{n}', 'p1', code=f'LUMEN{n}'), 'face_up': True} for n in range(lumen)
        ]
        trait = {
            'instance_id': 'trait', 'kind': 'card', 'owner': 'p1', 'code': 'ST1-PS1',
            'name': '「오버 리밋」', 'type': '특성', 'face_up': True,
        }
        foe = defense('foe', 'p2', top=None, mid=None, bottom=None)
        engine = _combo_engine(
            {'hand': [opener, chop], 'list': spares, 'lumen': stacked, 'passive': [trait]},
            [foe], [opener, chop, trait, *spares, *stacked],
            definitions={
                'ST1-005': build_effect_draft('ST1-005', RAI_CHOP_TEXT),
                'ST1-PS1': build_effect_draft('ST1-PS1', OVER_LIMIT_TEXT),
            },
        )
        if lumen >= 4:
            engine.state['players']['p1']['passive_state']['over_limit'] = {
                'value': True, 'label': 'over_limit',
            }
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener' if how == 'catch' else 'chop')
        _act(engine, 'p2', 'ready_card', 'foe')
        if how == 'catch':
            _act(engine, 'p1', 'play_catch_card', 'chop')
        prompts = []
        for _ in range(10):
            decision = engine.engine_state.get('pending_decision')
            if not decision:
                break
            if decision['kind'] != 'effect_order':
                prompts.append(decision['prompt'])
            engine._submit_decision(
                decision['owner'], decision['id'], [decision['options'][0]['id']],
            )
            engine._continue()
        return engine, prompts

    def test_chop_that_enters_over_limit_does_not_use_its_own_effect(self):
        for how in ('catch', 'ready'):
            with self.subTest(how=how):
                engine, prompts = self.play(lumen=3, how=how)
                self.assertEqual(prompts, ['루멘 존으로 보낼 기술을 선택하세요.'])
                self.assertTrue(engine.state['players']['p1']['passive_state']['over_limit']['value'])
                self.assertEqual(engine.state['players']['p1']['zones']['break'], [])

    def test_chop_used_during_over_limit_resolves_before_after_use(self):
        for how in ('catch', 'ready'):
            with self.subTest(how=how):
                engine, prompts = self.play(lumen=4, how=how)
                self.assertEqual(prompts, [
                    '브레이크할 앞면 루멘 존 기술을 선택하세요.',
                    '획득할 리스트의 기술을 선택하세요.',
                    '루멘 존으로 보낼 기술을 선택하세요.',
                ])

    def test_combo_timing_damage_bonus_applies_to_the_catch(self):
        """까치발 걷기 등 "콤보 시, 이 기술의 데미지+N"은 캐치 데미지에도 적용한다."""
        damages, engine = self.catch_with_combo_effect({
            'op': 'modify_stat', 'card_instance_id': {'path': 'context.source_card_instance_id'},
            'stat': 'damage', 'amount': 200, 'duration': 'battle',
        })
        self.assertEqual(damages, [300, 700])

    def test_breaking_the_catch_card_at_combo_timing_keeps_its_damage(self):
        """작열대선풍처럼 "콤보 시" 자신을 브레이크해도 캐치는 끊기지 않고 데미지를 준다."""
        damages, engine = self.catch_with_combo_effect({'op': 'break_card'})
        self.assertEqual(damages, [300, 500])
        self.assertEqual(engine._find_location('caught')[:2], ('p1', 'break'))
        self.assertFalse(any(e['type'] == 'catch_interrupted' for e in engine.events))

    def catch_with_combo_effect(self, effect):
        opener = attack('opener', 'p1', code='OPENER', frame=8, damage=300, hit='9')
        caught = attack('caught', 'p1', code='CAUGHT', frame=9, damage=500, hit='콤보')
        foe = defense('foe', 'p2', top=None, mid=None, bottom=None)
        engine = _combo_engine({'hand': [opener, caught]}, [foe], [opener, caught], definitions={
            'CAUGHT': {'schema_version': 1, 'abilities': [{
                'id': 'caught-n1', 'label': '콤보 시', 'kind': 'effect', 'mode': 'mandatory',
                'timing': 'combo', 'active_zones': ['battle'], 'trigger': {'event': 'combo'},
                'effects': [effect],
            }]},
        })
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card', 'foe')
        _act(engine, 'p1', 'play_catch_card', 'caught')
        fired = [
            e for e in engine.events
            if e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'caught-n1'
        ]
        self.assertEqual(len(fired), 1)
        return [
            e['payload']['amount'] for e in engine.events if e['type'] == 'damage_dealt'
        ], engine


MY_SOUL_TEXT = (
    '패에서 [[state:guardian]], [[state:assassin]], [[state:paladin]] 효과가 있는 기술 2장을 버리지 않으면 사용할 수 없다.\n'
    ' ①사용 시, 이번 턴 자신의 겟 페이즈를 스킵한다.\n'
    ' ②[[state:saintess]]: 방어 시, 자신의 루멘 존에 [[card:LMI-AT-001]]이 있을 경우 리스트에서 '
    '[[state:saintess]]효과가 있는 <10속도 이하>기술로 캐치할 수 있다.\n'
    ' 그 경우, 이하의 효과를 적용한다.\n'
    ' -캐치한 기술의 데미지+200, 사용한 기술을 패로 가져온다.'
)
TRINITY_TEXT = (
    '<[[character:lita]]> 기술의 효과로 이 기술을 버릴 때, [[state:guardian]], [[state:assassin]], '
    '[[state:paladin]] 효과가 있는 것으로 취급한다.\n'
    '①[[state:saintess]]: 캐치 시, <5속도>로 사용할 수 있다.\n'
    '그 경우, 리스트에서 기술 1장을 획득할 수 있다.'
)


class TrinityUsageConditionTests(SimpleTestCase):
    """트리니티는 리타 기술의 "효과로" 버릴 때만 다른 상태로 취급한다.

    나의 영혼은 성녀를 위해의 버리기는 번호 없는 사용 조건(Q&A 222·526)이므로 해당하지 않는다.
    """

    def build(self, *, guardians, numbered=False):
        from .game.drafts import build_effect_draft
        soul = defense('soul', 'p1')
        soul['code'] = 'LMI-AT-010'
        trinity = attack('trinity', 'p1', code='RFS-AT-041', frame=9)
        others = [attack(f'guardian{n}', 'p1', code=f'GUARDIAN{n}') for n in range(guardians)]
        for card in others:
            card['text'] = '①[[state:guardian]]: 이 기술 데미지+100'
        trinity['text'] = TRINITY_TEXT
        for card in (soul, trinity, *others):
            card['character_key'] = 'lita'
        foe = attack('foe', 'p2')
        definition = build_effect_draft('LMI-AT-010', MY_SOUL_TEXT)
        if numbered:
            definition['play_costs'][0]['numbered_effect'] = True
        engine = _combo_engine(
            {'hand': [soul, trinity, *others]}, [foe], [soul, trinity, *others],
            definitions={
                'LMI-AT-010': definition,
                'RFS-AT-041': build_effect_draft('RFS-AT-041', TRINITY_TEXT),
            },
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        return engine

    def readiable(self, engine):
        return [
            a['payload'].get('card_instance_id') for a in engine.legal_actions('p1')
            if a['type'] == 'ready_card'
        ]

    def test_trinity_is_not_offered_for_the_usage_condition(self):
        engine = self.build(guardians=2)
        _act(engine, 'p1', 'ready_card', 'soul')
        _act(engine, 'p2', 'ready_card', 'foe')
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'play_cost')
        self.assertEqual(
            sorted(option['id'] for option in decision['options']), ['guardian0', 'guardian1'],
        )

    def test_trinity_does_not_make_the_usage_condition_payable(self):
        engine = self.build(guardians=1)
        soul = engine._find_card('soul')
        self.assertFalse(engine._play_costs_affordable(soul, 'p1', 'ready'))
        self.assertTrue(
            self.build(guardians=2)._play_costs_affordable(soul, 'p1', 'ready'),
        )

    def test_numbered_cost_is_still_a_discard_by_effect(self):
        engine = self.build(guardians=1, numbered=True)
        self.assertTrue(engine._play_costs_affordable(engine._find_card('soul'), 'p1', 'ready'))


class StateEffectTechniqueFilterTests(SimpleTestCase):
    """「X」 효과가 있는 기술은 효과 번호 바로 뒤에 상태 조건이 붙은 기술(①[[state:x]]:)이다."""

    GRAND_LEGIONS = (
        '①사용 시, 패 4장까지 버리고 해당 기술에 있는 효과에 따라 이하의 효과를 각각 1번씩 적용할 수 있다.\n'
        '-[[state:saintess]]: 사용 후, 리스트에서 기술 2장을 획득한다.\n'
        '-[[state:guardian]]: 이 기술 데미지+200'
    )
    PROMISED_VICTORY = (
        '①[[state:paladin]]: 판정 전, 패에서 [[state:guardian]]효과가 있는 기술을 1장 버린다면 이 기술의 데미지+200\n '
        '②[[state:paladin]]: 콤보 시, 리스트에서 [[state:saintess]]효과가 있는 기술 1장을 사용할 수 있다.'
    )

    def matches(self, text, where):
        from .game.effects import card_matches

        return card_matches({'type': '공격', 'text': text}, {'is_technique': True, **where}, {}, {})

    def test_bullet_branch_is_not_a_state_effect(self):
        self.assertFalse(self.matches(self.GRAND_LEGIONS, {'text_contains': '[[state:saintess]]'}))
        self.assertFalse(self.matches(self.GRAND_LEGIONS, {
            'text_contains_any': ['[[state:paladin]]', '[[state:saintess]]'],
        }))

    def test_mentioned_state_is_not_a_state_effect(self):
        self.assertFalse(self.matches(self.PROMISED_VICTORY, {'text_contains': '[[state:guardian]]'}))
        self.assertTrue(self.matches(self.PROMISED_VICTORY, {'text_contains': '[[state:paladin]]'}))

    def test_numbered_state_effect_matches(self):
        self.assertTrue(self.matches('①[[state:saintess]]: 캐치 시, <5속도>로 사용할 수 있다', {
            'text_contains': '[[state:saintess]]',
        }))
        self.assertTrue(self.matches('① [[state:dark_night]] : 이 기술 데미지+200', {
            'text_contains': '[[state:dark_night]]',
        }))
        self.assertFalse(self.matches('①[[state:saintess]]: 효과', {
            'text_not_contains': '[[state:saintess]]',
        }))

    def test_replacement_line_is_not_a_state_effect(self):
        self.assertFalse(self.matches(
            '①캐치 시, <9속도>로 사용할 수 있다.\n[[state:assassin]] : 대신 1FP를 얻는다.',
            {'text_contains': '[[state:assassin]]'},
        ))

    def test_other_markers_stay_literal(self):
        self.assertTrue(self.matches('[[token:drum]] 카운터', {'text_contains': '[[token:drum]]'}))


class BattleJudgmentVisibleOnBoardTests(SimpleTestCase):
    """인스턴트 스매시 ①: 판정 전 히트 판정 변경이 배틀 존 카드(화면)에도 보이고, 배틀 후 되돌아간다."""

    TEXT = (
        '①[[state:charge]]: 판정 전, 이 기술의 속도를 7로 고정한다, 그 후 이하의 효과를 적용한다.\n'
        '-이 기술의 데미지-100, 히트 판정을 <+3>로 변경한다.\n'
        '②상쇄 시, 자신의 패 1장을 브레이크한다.'
    )

    def test_hit_change_is_on_battle_zone_card_then_restored(self):
        from .game.drafts import build_effect_draft

        smash = attack('smash', 'p1', code='UNC-AT-017', frame=8, damage=400)
        smash.update({'hit': '4', 'counter': '4', 'guard': '-6'})
        foe = defense('foe', 'p2', top=None, bottom='방어')
        state = base_state([smash], [foe])
        state['players']['p1']['passive_state']['charge'] = {'value': True}
        rules = ruleset(smash, foe)
        rules['cards']['UNC-AT-017']['effect_definition'] = build_effect_draft('UNC-AT-017', self.TEXT)
        engine = AutomaticGameEngine.initialize(state, rules, seed='smash-board-hit', run_startup=False)
        seen = []
        fire = engine._fire

        def spy(event, *args, **kwargs):
            if event == 'hit':
                seen.append(engine._find_card('smash', owner='p1', zone='battle').get('hit'))
            return fire(event, *args, **kwargs)
        engine._fire = spy
        act = lambda role, kind: engine.submit_action(role, next(
            a for a in engine.legal_actions(role) if a['type'] == kind)['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card'); act('p2', 'ready_card')
        self.assertEqual(seen, ['+3'])
        self.assertEqual(engine.state['players']['p1']['fp'], 3)
        self.assertEqual(engine._find_card('smash').get('hit'), '4')


class BaguaReconcileQuietTests(SimpleTestCase):
    """팔괘엔진 상태 갱신은 바뀌는 상태가 있을 때만 발동으로 남는다(레디·유발마다 연출 반복 방지)."""

    def build(self, *, yin=0, yang=0):
        bagua = {
            'instance_id': 'p1-bagua', 'kind': 'card', 'owner': 'p1', 'code': 'UNC-PS-001',
            'name': '팔괘엔진', 'type': '특성', 'face_up': True,
        }
        opposing = attack('opposing', 'p2', code='OPPOSING')
        state = base_state([], [opposing])
        state['players']['p1']['zones']['passive'] = [bagua]
        # 게임 시작 때 한 번 갱신된 뒤의 상태(값이 기록된 상태)에서 시작한다.
        state['players']['p1']['passive_state']['yin'] = {'count': yin, 'value': False}
        state['players']['p1']['passive_state']['yang'] = {'count': yang, 'value': False}
        rules = ruleset(opposing)
        rules['cards']['UNC-PS-001'] = {**bagua, 'effect_definition': {
            'schema_version': 1, 'reviewed': True,
            'source_refs': {'rulebook_pages': [], 'qna_ids': []},
            'abilities': [{
                'id': 'unc-ps-001-state-reconcile', 'label': '음·양 카운터에 따른 상태 갱신',
                'kind': 'effect', 'mode': 'mandatory', 'timing': 'result',
                'visibility': 'public', 'active_zones': ['passive'],
                'trigger': {'event': 'counter_changed', 'events': ['game_start', 'card_moved', 'counter_changed']},
                'handler': 'tao_bagua_reconcile',
            }],
        }}
        return AutomaticGameEngine(state, rules, seed='bagua-quiet')

    def resolved(self, engine):
        return [
            event for event in engine.events
            if event.get('type') == 'effect_resolved' and event.get('payload', {}).get('ability_id') == 'unc-ps-001-state-reconcile'
        ]

    def test_counter_change_that_flips_state_resolves_once_then_stays_quiet(self):
        engine = self.build()
        engine.change_counter('p1', 'yin', 1)
        engine._continue()
        self.assertTrue(engine.state['players']['p1']['passive_state']['yin']['value'])
        self.assertEqual(len(self.resolved(engine)), 1)
        # 상태가 그대로인 카드 이동·카운터 변화에서는 발동하지 않는다.
        engine._fire('card_moved', {'controller': 'p1', 'player': 'p1'})
        engine._continue()
        engine.change_counter('p1', 'yin', 1)
        engine._continue()
        self.assertEqual(len(self.resolved(engine)), 1)
        self.assertTrue(engine.state['players']['p1']['passive_state']['yin']['value'])
        # 다시 같아지면 음 상태가 풀리면서 한 번 발동한다.
        engine.change_counter('p1', 'yang', 2)
        engine._continue()
        self.assertFalse(engine.state['players']['p1']['passive_state']['yin']['value'])
        self.assertEqual(len(self.resolved(engine)), 2)

    def test_no_state_change_without_counters(self):
        engine = self.build()
        engine._fire('card_moved', {'controller': 'p1', 'player': 'p1'})
        engine._continue()
        self.assertEqual(self.resolved(engine), [])


class DefenseJudgmentComparisonTests(SimpleTestCase):
    """수비 기술의 히트·가드·카운터 판정은 비교 조건을 항상 만족하지 않는다(인쇄값이 0이어도)."""

    SAFETY_DISTANCE = (
        '게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. ①기술의 사용 시, 상대 기술의 가드 판정이 '
        '<-7> 이상이라면 패에서 수비 기술 1장을 버리고 이 기술을 브레이크할 수 있다. '
        '그 경우, 이번 턴 상대는 추가로 카드를 사용할 수 없다.'
    )
    STEEL_FAITH = (
        '①[[state:guardian]]: 판정 전, 이하의 효과를 적용한다.\n'
        ' -<8속도 이상 중단 상쇄>특수 판정을 추가한다.\n'
        ' -상쇄 시, 상대 기술의 히트 판정이 <콤보>일 경우, 그 판정을 <+4>로 변경한다.\n'
        ' ②상쇄 시, 상대 기술의 히트 판정이 <+6> 이상일 경우 그 판정을 <+4>로 변경한다.'
    )

    def condition(self, code, text, ability_id):
        from .game.drafts import build_effect_draft

        definition = build_effect_draft(code, text)
        return next(a for a in definition['abilities'] if a['id'] == ability_id)['condition']

    def matches(self, condition, opponent_card):
        from .game.effects import condition_matches

        context = {'controller': 'p1', 'event_controller': 'p1', 'opponent_card': opponent_card}
        return condition_matches(condition, {'players': {}}, context)

    def test_safety_distance_ignores_defense_opponent(self):
        condition = self.condition('CB03-AT-034', self.SAFETY_DISTANCE, 'cb03-at-034-n1')
        self.assertTrue(self.matches(condition, {**attack('a', 'p2'), 'guard': '-3'}))
        self.assertFalse(self.matches(condition, {**attack('a', 'p2'), 'guard': '-8'}))
        self.assertFalse(self.matches(condition, defense('d', 'p2')))

    def test_steel_faith_hit_comparison_ignores_defense_opponent(self):
        from .game.effects import condition_matches

        gte = {'op': 'gte', 'left': 'context.opponent_card.hit', 'right': 6}
        self.assertTrue(self.matches(gte, attack('a', 'p2', hit='+6')))
        self.assertFalse(self.matches(gte, {**defense('d', 'p2'), 'hit': '+6'}))
        # 비교 대상이 오른쪽에 있어도, 판정이 아닌 수비 기술 값은 그대로 비교한다.
        right = {'op': 'lte', 'left': -7, 'right': {'path': 'context.opponent_card.guard'}}
        self.assertFalse(condition_matches(right, {}, {'opponent_card': defense('d', 'p2')}))
        self.assertTrue(condition_matches(
            {'op': 'equals', 'left': 'context.opponent_card.type', 'right': '수비'},
            {}, {'opponent_card': defense('d', 'p2')},
        ))
        steel = self.condition('LMI-AT-009', self.STEEL_FAITH, 'lmi-at-009-n2')
        self.assertFalse(self.matches(steel, {**defense('d', 'p2'), 'hit': '+6'}))


class BitterColdContinuousComboTests(SimpleTestCase):
    """혹한: 루멘 존에 있는 동안 콤보에 쓰인 부쿠키 기술 데미지 +100. 콤보마다 유발·중첩하지 않는다."""

    def test_real_combo_adds_100_once_per_card_without_activation(self):
        from .game.drafts import build_effect_draft

        def bukuki(card):
            card['character_key'] = '부쿠키'
            return card

        cold = bukuki(attack('cold', 'p1', code='CB04-AT-012', frame=14, damage=600))
        opener = bukuki(attack('opener', 'p1', frame=8, hit='콤보', damage=400))
        mid = bukuki(attack('mid', 'p1', code='MID', frame=5, damage=400))
        last = bukuki(attack('last', 'p1', code='LAST', frame=6, damage=400))
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        rules = ruleset(cold, opener, mid, last, guard)
        rules['cards']['CB04-AT-012']['effect_definition'] = build_effect_draft('CB04-AT-012', '')
        state = base_state([opener, mid, last], [guard])
        state['players']['p1']['zones']['lumen'] = [cold]
        engine = AutomaticGameEngine.initialize(state, rules, seed='bitter-cold-real-combo', run_startup=False)

        def act(role, kind, pick=None):
            engine.submit_action(role, next(
                a for a in engine.legal_actions(role)
                if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
            )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'opener'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        pair = next(
            a for a in engine._combo_actions('p1', engine.engine_state['combo'])
            if a['type'] == 'play_combo_pair'
            and a['payload']['card_instance_ids'] == ['mid', 'last']
        )
        payload = pair['payload']
        engine.submit_action('p1', next(
            a for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_first'
            and a['payload']['card_instance_id'] == 'mid'
            and a['payload']['combo_speed'] == payload['combo_speeds'][0]
        )['action_id'])
        engine.submit_action('p1', next(
            a for a in engine.legal_actions('p1')
            if a['type'] == 'select_combo_followup' and a['payload'].get('proposal') == payload
        )['action_id'])
        damages = [
            e['payload']['amount'] for e in engine.events
            if e['type'] == 'damage_dealt' and e['payload'].get('target') == 'p2'
        ]
        # 시동 400+100, 2콤보 400+100-100, 3콤보 400+100-200: 카드마다 한 번씩만 +100.
        self.assertEqual(damages, [500, 400, 300])
        self.assertFalse([
            e for e in engine.events
            if e['type'] in {'effect_resolved', 'decision_requested'}
            and e['payload'].get('card_code') == 'CB04-AT-012'
        ])


def _combo_engine(p1_zones, p2_cards, cards, *, definitions=None, seed='combo-fix'):
    state = base_state([], p2_cards)
    state['players']['p1']['zones'].update(p1_zones)
    rules = ruleset(*cards, *p2_cards)
    for code, definition in (definitions or {}).items():
        rules['cards'][code]['effect_definition'] = definition
    return AutomaticGameEngine.initialize(state, rules, seed=seed, run_startup=False)


def _act(engine, role, kind, pick=None):
    engine.submit_action(role, next(
        a for a in engine.legal_actions(role)
        if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
    )['action_id'])


class AnySpeedComboWindowTests(SimpleTestCase):
    """호신장 ②: 원하는 속도로 사용해도 3콤보 이후에는 직전 속도 +1 연결 규칙을 따른다."""

    def test_any_speed_after_three_combo_keeps_link_window(self):
        guard = attack('guard', 'p1', code='UNC-AT-004', frame=8, damage=200)
        engine = _combo_engine(
            {'hand': [guard]}, [], [guard],
            definitions={'UNC-AT-004': {
                'schema_version': 1, 'abilities': [],
                'combo_rules': [{'any_speed': True, 'numbered_effect': True}],
            }},
        )
        combo = {'owner': 'p1', 'used': ['a', 'b'], 'last_speed': 6}
        self.assertEqual(engine._combo_speed_options('p1', guard, combo), [7])
        # 2콤보 첫 기술은 직전 속도가 없으므로 원하는 속도를 고를 수 있다.
        self.assertIn(3, engine._combo_speed_options('p1', guard, {'owner': 'p1', 'used': []}))


class DownStanceTests(SimpleTestCase):
    """다운 스탠스: "②[[state:down_stance]] :"처럼 콜론 앞에 공백이 있어도 상태 효과가 있는 기술이다."""

    TRAIT = (
        '자신의 <상단 회피> 및 <하단> 위치 판정 기술 사용 후 [[state:down_stance]]상태가 된다.\n'
        '[[state:down_stance]] 상태인 경우 [[state:down_stance]] 상태 효과가 없는 기술을 사용할 때 1속도가 느려진다.\n'
        '<상단 회피> 및 <하단> 위치 판정 이외 기술 사용 후 [[state:down_stance]] 상태가 해제된다.'
    )

    def test_spaced_marker_counts_as_down_stance_effect(self):
        from .game.effects import card_matches

        kick = {'kind': 'card', 'type': '공격', 'text': '①상대 회피 시 3FP\n②[[state:down_stance]] : 이 기술 데미지+200'}
        plain = {'kind': 'card', 'type': '공격', 'text': '①히트 시 1FP'}
        where = {'kind': 'card', 'text_not_contains': '[[state:down_stance]]:'}
        self.assertFalse(card_matches(kick, where))
        self.assertTrue(card_matches(plain, where))

    def test_pair_follow_up_speed_reflects_down_stance_from_first_card(self):
        from .game.drafts import build_effect_draft

        trait = {
            'instance_id': 'ds', 'kind': 'card', 'owner': 'p1', 'code': 'ST3-PS1',
            'name': '다운 스탠스', 'type': '특성', 'face_up': True,
        }
        toss = attack('toss', 'p1', code='TOSS', frame=7, damage=400, position='하단')
        funky = attack('funky', 'p1', code='FUNKY', frame=8, damage=400)
        funky['text'] = '①[[state:down_stance]]: 이 기술의 속도가 2 빨라진다.'
        kick = attack('kick', 'p1', code='KICK', frame=6, damage=400)
        foe = attack('foe', 'p2', code='FOE', frame=14)
        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        engine = _combo_engine(
            {'hand': [opener, toss, funky, kick], 'passive': [trait]}, [foe],
            [toss, funky, kick, opener],
            definitions={
                'FUNKY': {'schema_version': 1, 'abilities': [{
                    'id': 'funky-n1', 'kind': 'effect', 'mode': 'continuous',
                    'timing': 'function', 'active_zones': ['battle'],
                    'condition': {'op': 'has_state', 'player': {'controller': True}, 'state': 'down_stance'},
                    'effects': [{'op': 'modify_stat', 'player': {'controller': True}, 'stat': 'frame',
                                 'amount': -2, 'duration': 'continuous'}],
                }]},
            },
        )
        engine.ruleset['cards']['ST3-PS1'] = {
            **trait, 'effect_definition': build_effect_draft('ST3-PS1', self.TRAIT),
        }
        engine._refresh_continuous_rules()
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        pairs = {
            tuple(a['payload']['card_instance_ids']): a['payload']['combo_speeds']
            for a in engine._combo_actions('p1', engine.engine_state['combo'])
        }
        # Q&A 149: 다운 토스(하단) 뒤의 펑키정키는 다운 스탠스로 6속도가 되어 이을 수 없다.
        self.assertNotIn(('toss', 'funky'), pairs)
        self.assertEqual(pairs.get(('kick', 'toss')), [6, 7])


class SelfBreakingComboCardTests(SimpleTestCase):
    """도펠슈베르터 츠바이: 「콤보 시」 효과로 자신을 브레이크해도 콤보 타임은 끝나지 않는다."""

    def test_combo_continues_after_card_breaks_itself(self):
        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        first = attack('first', 'p1', code='FIRST', frame=6, damage=300)
        breaker = attack('breaker', 'p1', code='BREAKER', frame=7, damage=300)
        fourth = attack('fourth', 'p1', code='FOURTH', frame=8, damage=400)
        foe = attack('foe', 'p2', code='FOE', frame=14)
        engine = _combo_engine(
            {'hand': [opener, first, breaker, fourth]}, [foe], [opener, first, breaker, fourth],
            definitions={'BREAKER': {'schema_version': 1, 'abilities': [{
                'id': 'breaker-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'combo',
                'active_zones': ['battle'], 'trigger': {'event': 'combo'},
                'effects': [{'op': 'break_card', 'card_instance_id': {'path': 'context.source_card_instance_id'}}],
            }]}},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        _act(engine, 'p1', 'select_combo_first', 'first')
        _act(engine, 'p1', 'select_combo_followup', 'breaker')
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        self.assertEqual(engine._find_location('breaker')[1], 'break')
        self.assertTrue(any(
            a['type'] == 'play_combo_card' and a['payload']['card_instance_id'] == 'fourth'
            for a in engine.legal_actions('p1')
        ))


class LumenComboGrantWithoutLimitTests(SimpleTestCase):
    """블리자드 ③: 루멘 존의 부쿠키 기술 사용 허가에는 장수 제한이 없다."""

    def test_draft_grant_has_no_usage_key(self):
        from .game.drafts import build_effect_draft

        for code in ('CB04-AT-007', 'CB04-AT-005'):
            definition = build_effect_draft(code, '')
            grants = [
                effect for ability in definition['abilities']
                for effect in ability.get('effects') or []
                if effect.get('op') == 'modify_combo' and 'lumen' in (effect.get('allow_zones') or [])
            ]
            self.assertTrue(grants, code)
            self.assertTrue(all('usage_key' not in grant for grant in grants), code)

    def test_two_lumen_cards_can_link(self):
        cards = [
            attack(f'l{frame}', 'p1', code=f'L{frame}', frame=frame) for frame in (5, 6)
        ]
        for card in cards:
            card['character_key'] = '부쿠키'
            card['face_up'] = True
        engine = _combo_engine({'lumen': cards}, [], cards)
        engine.engine_state['modifiers'] = [{
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1',
            'allow_zones': ['lumen'], 'where': {'character_key': '부쿠키', 'is_technique': True},
            'duration': 'turn', 'source': 'bliz',
        }]
        combo = {'owner': 'p1', 'source': 'bliz', 'used': [], 'next_penalty': 100}
        proposals = [a['payload']['card_instance_ids'] for a in engine._combo_actions('p1', combo)]
        self.assertIn(['l5', 'l6'], proposals)

    def test_ice_blow_combo_uses_lumen_bukuki_techniques(self):
        """아이스 블로: 루멘 존 부쿠키 기술 3장으로 콤보 판정이 되고 그 기술들로 콤보한다."""
        from .game.drafts import build_effect_draft

        ice = attack('ice', 'p1', code='CB04-AT-005', frame=7, damage=400, hit='2', counter='3')
        lumen = [attack(f'b{f}', 'p1', code=f'BK{f}', frame=f, damage=300) for f in (5, 6, 7)]
        for card in (ice, *lumen):
            card['character_key'] = '부쿠키'
        for card in lumen:
            card['face_up'] = True
        foe = attack('foe', 'p2', code='FOE', frame=12, damage=300)
        engine = _combo_engine(
            {'battle': [], 'hand': [ice], 'lumen': lumen}, [foe], [ice, *lumen],
            definitions={'CB04-AT-005': build_effect_draft(
                'CB04-AT-005',
                '①판정 전, 루멘 존에 <[[character:부쿠키]]> 기술이 3장 이상인 경우 '
                '히트 및 카운터 판정을 <콤보>로 변경한다. \n'
                '②콤보 시, 이번 턴 루멘 존의 <[[character:부쿠키]]> 기술을 콤보에 사용할 수 있다.',
            )},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'ice')
        _act(engine, 'p2', 'ready_card', 'foe')
        _act(engine, 'p1', 'select_combo_first', 'b5')
        _act(engine, 'p1', 'select_combo_followup', 'b6')
        used = [
            e['payload']['card_instance_id'] for e in engine.events if e['type'] == 'combo_card_used'
        ]
        self.assertEqual(used, ['b5', 'b6'])


class BreakZoneOwnSpeedGrantTests(SimpleTestCase):
    """나찰파쇄열권 ②: <8속도 이하> 허가는 자기 효과로 6~8속도로 쓸 수 있는 폭염천뢰도 포함한다."""

    def test_twelve_speed_card_with_six_to_eight_option_is_usable_at_those_speeds(self):
        bakuen = attack('bakuen', 'p1', code='CB04-AT-024', frame=12, damage=500)
        bakuen.update({'character_key': 'rin', 'face_up': True})
        engine = _combo_engine(
            {'break': [bakuen]}, [], [bakuen],
            definitions={'CB04-AT-024': {
                'schema_version': 1, 'abilities': [],
                'combo_rules': [{'speed_options': [6, 7, 8], 'numbered_effect': True}],
            }},
        )
        engine.engine_state['modifiers'] = [{
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1',
            'allow_zones': ['break'], 'where': {'character_key': 'rin', 'frame_lte': 8},
            'ignore_speed': True, 'duration': 'turn', 'source': 'rasetsu',
        }]
        combo = {'owner': 'p1', 'source': 'rasetsu', 'used': ['a', 'b'], 'last_speed': 9, 'next_penalty': 300}
        self.assertTrue(engine._combo_zone_allowed('p1', bakuen, 'break', combo))
        self.assertEqual(engine._combo_speed_options('p1', bakuen, combo), [6, 7, 8])


class AddedSpecialSpeedLimitTests(SimpleTestCase):
    """호버 부스터: 덧붙인 "9속도 이하 하단 회피"는 10속도 기술을 회피하지 않는다."""

    def test_speed_bound_in_added_special(self):
        from .game.engine import _special_result

        card = {'special': '9속도 이하 하단 회피'}
        self.assertEqual(_special_result(card, '하단', 10), '')
        self.assertEqual(_special_result(card, '하단', 9), 'dodge')
        self.assertEqual(_special_result({'special': '8속도 이상 하단 회피'}, '하단', 7), '')
        # 판정마다 위치를 따로 본다: 상단 회피가 중단 상쇄를 회피로 만들지 않는다.
        self.assertEqual(_special_result({'special': '상단 회피 · 중단 상쇄'}, '중단', 5), 'clash')
        self.assertEqual(_special_result({'special': '상·중·하단 상쇄'}, '하단'), 'clash')


class LumenTechniqueUnguardableScopeTests(SimpleTestCase):
    """니아: 루멘 존의 「상대는 이 기술을 방어할 수 없다」 기술이 다른 기술까지 방어 불가로 만들지 않는다."""

    def test_lumen_technique_prevent_applies_only_to_itself(self):
        rocket = attack('rocket', 'p1', code='ROCKET', frame=13)
        rocket['face_up'] = True
        cats = attack('cats', 'p1', code='CATS', frame=5, position='하단')
        guard = defense('guard', 'p2', top='방어', mid='방어', bottom='방어')
        engine = _combo_engine(
            {'hand': [cats], 'lumen': [rocket]}, [guard], [rocket, cats],
            definitions={'ROCKET': {'schema_version': 1, 'abilities': [{
                'id': 'rocket-function', 'kind': 'function', 'mode': 'continuous', 'timing': 'function',
                'effects': [{'op': 'prevent', 'kind': 'guard', 'player': {'opponent': True}, 'duration': 'continuous'}],
            }]}},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'cats')
        _act(engine, 'p2', 'ready_card')
        judged = next(e for e in engine.events if e['type'] == 'battle_judged')
        self.assertEqual(judged['payload']['result'], {'p1': 'guarded', 'p2': 'guard'})


class SpecialComboCapTests(SimpleTestCase):
    """여제의 영역 ②: 효과로 연 콤보 타임도 "3콤보까지"라면 3번째 기술을 이을 수 있다."""

    def build(self, frames):
        cards = [attack(f'c{frame}', 'p1', code=f'C{frame}', frame=frame, damage=400) for frame in frames]
        return _combo_engine({'hand': cards}, [], cards)

    def test_capped_special_combo_offers_third_card(self):
        engine = self.build((5, 6, 7, 8))
        engine.state['phase'] = 'battle'
        engine.engine_state['modifiers'] = [{
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1', 'max_combo': 3,
            'duration': 'battle', 'source': 'queen',
        }]
        engine.grant_combo('p1', source='queen', special=True, trigger_event=False)
        _act(engine, 'p1', 'select_combo_first', 'c5')
        _act(engine, 'p1', 'select_combo_followup', 'c6')
        self.assertEqual(engine.engine_state['combo']['used'], ['c5', 'c6'])
        _act(engine, 'p1', 'play_combo_card', 'c7')
        self.assertFalse(any(
            a['type'] == 'play_combo_card' for a in engine.legal_actions('p1')
        ))
        damages = [e['payload']['amount'] for e in engine.events if e['type'] == 'damage_dealt']
        self.assertEqual(damages, [400, 300, 200])

    def test_uncapped_special_combo_keeps_linking(self):
        """쉐프레파라시옹처럼 상한이 없으면 3콤보 이후도 이을 수 있다(Q-AUTO-037)."""
        engine = self.build((5, 6, 7, 8, 10))
        engine.state['phase'] = 'battle'
        engine.grant_combo('p1', source='chef', special=True, trigger_event=False)
        _act(engine, 'p1', 'select_combo_first', 'c5')
        _act(engine, 'p1', 'select_combo_followup', 'c6')
        _act(engine, 'p1', 'play_combo_card', 'c7')
        _act(engine, 'p1', 'play_combo_card', 'c8')
        damages = [e['payload']['amount'] for e in engine.events if e['type'] == 'damage_dealt']
        self.assertEqual(damages, [400, 300, 200, 100])
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))


class SpecialComboDriftConversionTests(SimpleTestCase):
    """효과로 연 콤보 타임(여제의 영역 등)의 3콤보에도 드리프트 컨버전을 쓸 수 있다(Q-AUTO-030)."""

    def build(self, frames, *, max_combo=3):
        from .game.drafts import build_effect_draft
        cards = [attack(f'c{frame}', 'p1', code=f'C{frame}', frame=frame, damage=700) for frame in frames]
        drift = {**attack('drift', 'p1', code='CRS-AT-054'), 'type': '특수', 'frame': None, 'damage': None}
        engine = _combo_engine(
            {'hand': cards, 'side': [drift]}, [], [*cards, drift],
            definitions={'CRS-AT-054': build_effect_draft('CRS-AT-054', DRIFT_TEXT, qna_ids=[594])},
        )
        engine.state['phase'] = 'battle'
        engine.engine_state['modifiers'] = [{
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1', 'max_combo': max_combo,
            'duration': 'battle', 'source': 'queen',
        }]
        engine.grant_combo('p1', source='queen', special=True, trigger_event=False)
        return engine

    def thirds(self, engine):
        return {
            a['payload']['card_instance_id']: bool(a['payload'].get('link_grant'))
            for a in engine.legal_actions('p1') if a['type'] == 'play_combo_card'
        }

    def open_pair(self, engine):
        _act(engine, 'p1', 'select_combo_first', 'c5')
        _act(engine, 'p1', 'select_combo_followup', 'c6')

    def test_unlinked_third_uses_conversion_and_ends_combo(self):
        engine = self.build((5, 6, 12))
        self.open_pair(engine)
        self.assertEqual(engine._find_location('drift')[1], 'side')
        self.assertEqual(self.thirds(engine), {'c12': True})
        _act(engine, 'p1', 'play_combo_card', 'c12')
        self.assertEqual(engine._find_location('drift')[1], 'break')
        damages = [e['payload']['amount'] for e in engine.events if e['type'] == 'damage_dealt']
        self.assertEqual(damages, [700, 600, 500])
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))

    def test_linkable_third_keeps_conversion(self):
        engine = self.build((5, 6, 7, 12))
        self.open_pair(engine)
        self.assertEqual(self.thirds(engine), {'c7': False, 'c12': True})
        _act(engine, 'p1', 'play_combo_card', 'c7')
        self.assertEqual(engine._find_location('drift')[1], 'side')

    def test_conversion_ends_a_four_combo_window_at_three(self):
        # 레드 라인은 4콤보까지지만, 드리프트 컨버전을 쓰면 3콤보에서 끝난다.
        engine = self.build((5, 6, 12, 13), max_combo=4)
        self.open_pair(engine)
        _act(engine, 'p1', 'play_combo_card', 'c12')
        self.assertEqual(self.thirds(engine), {})
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))

    def test_fourth_combo_does_not_offer_conversion(self):
        engine = self.build((5, 6, 7, 8, 12), max_combo=4)
        self.open_pair(engine)
        _act(engine, 'p1', 'play_combo_card', 'c7')
        self.assertEqual(self.thirds(engine), {'c8': False})

    def test_first_pair_still_needs_linked_speed(self):
        engine = self.build((5, 12))
        self.assertFalse(any(
            a['type'].startswith(('select_combo', 'play_combo')) for a in engine.legal_actions('p1')
        ))
        self.assertEqual(engine._find_location('drift')[1], 'side')


class SpecialComboFirstTechniqueTests(SimpleTestCase):
    """효과로 연 콤보 타임의 첫 기술도 1콤보다(Q&A 455). 배드 캐쳐 ①이 적용된다."""

    def test_first_technique_counts_as_one_combo(self):
        cards = [attack(f'c{frame}', 'p1', code=f'C{frame}', frame=frame, damage=700) for frame in (5, 6)]
        starter_only = {'schema_version': 1, 'abilities': [{
            'id': 'one-combo', 'mode': 'mandatory', 'timing': 'combo', 'trigger': {'event': 'combo'},
            'condition': {'op': 'equals', 'left': 'context.combo_judgment', 'right': True},
            'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
        }]}
        engine = _combo_engine(
            {'hand': cards}, [], cards, definitions={'C5': starter_only, 'C6': copy.deepcopy(starter_only)},
        )
        engine.state['phase'] = 'battle'
        engine.grant_combo('p1', source='nocturne', special=True, trigger_event=False)
        _act(engine, 'p1', 'select_combo_first', 'c5')
        _act(engine, 'p1', 'select_combo_followup', 'c6')
        resolved = [
            e['payload'].get('source') or e['payload'].get('source_card_instance_id')
            for e in engine.events if e['type'] == 'effect_resolved'
        ]
        self.assertEqual(len(resolved), 1)
        self.assertNotIn('c6', resolved)


class ChargeRefreshTests(SimpleTestCase):
    """루트아스트라 ②: 차지를 다음 턴 종료까지 갱신하면 이번 턴 해제 예약은 사라진다(Q&A 509)."""

    def test_refresh_with_expiry_drops_scheduled_loss(self):
        engine = _combo_engine({}, [], [])
        engine.set_passive('p1', 'charge', value=True)
        engine.engine_state['scheduled'] = [{
            'when': {'event': 'phase_end', 'phase': 'recovery'},
            'effect': {'op': 'lose_state', 'player': {'controller': True}, 'state': 'charge'},
            'context': {'controller': 'p1'}, 'duration': 'turn',
        }, {
            'when': {'event': 'phase_end', 'phase': 'recovery'},
            'effect': {'op': 'lose_state', 'player': {'controller': True}, 'state': 'other'},
            'context': {'controller': 'p1'}, 'duration': 'turn',
        }]
        engine.set_passive(
            'p1', 'charge', value=True,
            expires={'event': 'phase_end', 'phase': 'recovery', 'occurrences': 2},
        )
        self.assertEqual(
            [item['effect']['state'] for item in engine.engine_state['scheduled']], ['other'],
        )
        self.assertTrue(engine.state['players']['p1']['passive_state']['charge']['value'])


class CatchGrabNegationTests(SimpleTestCase):
    """8.8.2·8.8.3: 캐치로 사용한 그랩도 패의 그랩을 브레이크해 무효로 할 수 있다."""

    def build(self):
        opener = attack('opener', 'p1', code='OPENER', frame=4, damage=300, counter='6')
        grab = attack('grab', 'p1', code='GRAB', frame=5, damage=500, special='그랩')
        foe = attack('foe', 'p2', code='FOE', frame=10, damage=400)
        hand_grab = attack('hand-grab', 'p2', code='HAND-GRAB', frame=12, special='그랩')
        state = base_state([opener, grab], [foe, hand_grab])
        rules = ruleset(opener, grab, foe, hand_grab)
        engine = AutomaticGameEngine.initialize(state, rules, seed='catch-grab', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card', 'foe')
        # 카운터로 FP 우위를 얻어 FP 캐치 기회가 열린다.
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        _act(engine, 'p1', 'play_catch_card', 'grab')
        return engine

    def test_defender_can_negate_catch_grab_and_ready_restarts(self):
        engine = self.build()
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['owner'], 'p2')
        self.assertEqual(decision['kind'], 'grab_negation')
        self.assertEqual([o['id'] for o in decision['options']], ['hand-grab'])
        hp_before = engine.state['players']['p2']['hp']
        action = next(a for a in engine.legal_actions('p2') if a['type'] == 'submit_decision')
        engine.submit_action('p2', action['action_id'], {'selected': ['hand-grab']})
        self.assertEqual(engine.state['players']['p2']['hp'], hp_before)
        self.assertEqual(engine._find_location('hand-grab')[1], 'break')
        self.assertEqual(engine._find_location('grab')[1], 'hand')
        self.assertEqual(engine.state['phase'], 'ready')
        self.assertEqual(engine.engine_state['step'], 'ready_actions')
        self.assertEqual(engine.state['players']['p1']['zones']['battle'], [])
        self.assertEqual(engine.state['players']['p2']['zones']['battle'], [])
        self.assertFalse(any(e['type'] == 'phase_started' and e['payload'].get('phase') == 'get' for e in engine.events))

    def test_declining_lets_catch_hit(self):
        engine = self.build()
        hp_before = engine.state['players']['p2']['hp']
        action = next(a for a in engine.legal_actions('p2') if a['type'] == 'submit_decision')
        engine.submit_action('p2', action['action_id'], {'selected': []})
        self.assertEqual(engine.state['players']['p2']['hp'], hp_before - 500)


class JetpackOwnCatchTests(SimpleTestCase):
    """제트팩 ①은 자신의 <핀프> 캐치에만 반응하고, 상대의 핀프 캐치에는 반응하지 않는다."""

    TEXT = (
        '"OPTION"명을 포함하는 기술은 루멘 존에 1장만 배치할 수 있다.\n'
        '①턴당 1번 <[[character:pinp]]> 기술로 캐치 시, '
        '배틀 페이즈 종료 시에 1FP를 얻는다.'
    )

    def run_catch(self, jetpack_owner):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', code='OPENER', frame=4, damage=300, counter='6')
        catcher = attack('catcher', 'p1', code='CATCHER', frame=5, damage=500)
        catcher['character_key'] = 'pinp'
        foe = attack('foe', 'p2', code='FOE', frame=10, damage=400)
        jetpack = {
            'instance_id': 'jetpack', 'owner': jetpack_owner, 'kind': 'card',
            'code': 'RFS-AT-017', 'name': 'OPTION: 제트팩', 'type': '특수',
            'face_up': True,
        }
        state = base_state([opener, catcher], [foe])
        state['players'][jetpack_owner]['zones']['lumen'].append(jetpack)
        rules = ruleset(opener, catcher, foe)
        rules['cards']['CATCHER']['character_key'] = 'pinp'
        rules['cards']['RFS-AT-017'] = {
            **jetpack, 'effect_definition': build_effect_draft('RFS-AT-017', self.TEXT),
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='jetpack', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card', 'foe')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        fp_before = engine.state['players'][jetpack_owner]['fp']
        _act(engine, 'p1', 'play_catch_card', 'catcher')
        self.assertEqual(engine.state['phase'], 'get')
        resolved = any(
            e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'rfs-at-017-n1'
            for e in engine.events
        )
        return engine, fp_before, resolved

    def test_own_pinp_catch_gains_fp_at_battle_end(self):
        engine, fp_before, resolved = self.run_catch('p1')
        self.assertTrue(resolved)
        # FP 캐치 비용 6을 낸 뒤 배틀 종료 시 1FP를 얻는다.
        self.assertEqual(engine.state['players']['p1']['fp'], fp_before - 6 + 1)

    def test_opponent_pinp_catch_does_not_trigger(self):
        engine, fp_before, resolved = self.run_catch('p2')
        self.assertFalse(resolved)
        self.assertEqual(engine.state['players']['p2']['fp'], fp_before)


RABBIT_TEXT = (
    '이 기술은 8~11속도만 회피할 수 있다.\n'
    '①[[state:advance_notice]]: 판정 전 회피 속도 제한이 해제되고\n'
    '상대의 기술 데미지만큼 이 기술의 데미지를 올린다.'
)
CHOYEOM_TEXT = (
    '①판정 전, 상대 기술에 <회피> 특수 판정이 있을 경우, 이 기술은 <6속도>로 고정된다. \n'
    '②상대 방어 시, [[token:ember]] 카운터 1개당 1FP를 잃는다. (최대 8) \n'
    '③카운터 시, [[token:ember]] 카운터 1개당 1FP를 얻는다.(최대 9)'
)


class RabbitStampNoticeTests(SimpleTestCase):
    """래빗 스탬프 예고로 회피 속도 제한이 풀려도 없던 상쇄 판정을 얻지는 않는다."""

    def judge(self, notice):
        from .game.drafts import build_effect_draft

        rabbit = attack(
            'rabbit', 'p1', code='ST4-006', frame=10, damage=300,
            special='중단 회피', hit='5', counter='콤보',
        )
        choyeom = attack(
            'choyeom', 'p2', code='CB03-AT-019', frame=9, damage=500,
            position='하단', hit='4',
        )
        state = base_state([rabbit], [choyeom])
        if notice:
            state['players']['p1']['passive_state']['advance_notice'] = {
                'active': True, 'value': True,
            }
        rules = ruleset(rabbit, choyeom)
        rules['cards']['ST4-006']['effect_definition'] = build_effect_draft('ST4-006', RABBIT_TEXT)
        rules['cards']['CB03-AT-019']['effect_definition'] = build_effect_draft(
            'CB03-AT-019', CHOYEOM_TEXT,
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='rabbit', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'rabbit')
        _act(engine, 'p2', 'ready_card', 'choyeom')
        return next(e['payload'] for e in engine.events if e['type'] == 'battle_judged')

    def test_notice_does_not_turn_counter_into_clash(self):
        judged = self.judge(notice=True)
        self.assertEqual(judged['speed'], {'p1': 10, 'p2': 6})
        self.assertEqual(judged['result'], {'p1': 'countered', 'p2': 'counter'})

    def test_without_notice_is_counter(self):
        self.assertEqual(
            self.judge(notice=False)['result'], {'p1': 'countered', 'p2': 'counter'},
        )


class ShieldAbsorbedDamageTests(SimpleTestCase):
    """보호막이 모두 흡수한 데미지는 체력에 받은 데미지가 아니므로 "데미지를 받았을 때"가 유발되지 않는다."""

    def build(self):
        watcher = {
            'instance_id': 'watcher', 'kind': 'card', 'owner': 'p2', 'code': 'WATCHER',
            'name': 'watcher', 'type': '특수', 'face_up': True,
        }
        state = base_state([], [])
        state['players']['p2']['zones']['lumen'].append(watcher)
        definition = {
            'schema_version': 1, 'abilities': [{
                'id': 'watcher-n1', 'kind': 'effect', 'mode': 'mandatory',
                'timing': 'result', 'active_zones': ['lumen'],
                'trigger': {'event': 'damage_after'},
                'condition': {
                    'op': 'equals', 'left': {'path': 'context.player'},
                    'right': {'path': 'context.controller'},
                },
                'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
            }],
        }
        rules = {'version': 'test-v1', 'cards': {
            'WATCHER': {**watcher, 'effect_definition': definition},
        }}
        return AutomaticGameEngine.initialize(state, rules, seed='shield', run_startup=False)

    def resolved(self, engine):
        return [
            e for e in engine.events
            if e['type'] == 'effect_resolved' and e['payload'].get('ability_id') == 'watcher-n1'
        ]

    def test_fully_absorbed_damage_is_not_received(self):
        engine = self.build()
        engine.gain_shield('p2', 500)
        engine.deal_damage('p2', 300, source='effect', context={'controller': 'p1'})
        self.assertEqual(engine.state['players']['p2']['hp'], 5000)
        self.assertEqual(self.resolved(engine), [])
        self.assertEqual(engine.state['players']['p2']['fp'], 0)

    def test_damage_past_shield_is_received(self):
        engine = self.build()
        engine.gain_shield('p2', 100)
        engine.deal_damage('p2', 300, source='effect', context={'controller': 'p1'})
        self.assertEqual(engine.state['players']['p2']['hp'], 4800)
        self.assertEqual(len(self.resolved(engine)), 1)
        self.assertEqual(engine.state['players']['p2']['fp'], 1)


STORMSLAYER_TEXT = (
    '이 기술은 자신의 체력이 2500 이하일 경우에만 사용할 수 있다.\n'
    '이 기술은 효과로 속도가 느려지지 않는다.\n'
    '이 기술은 콤보에 사용할 수 없다.\n'
    '① 사용 시, 패나 리스트의 [[card:LMI-AT-016]]를 브레이크한다.\n'
    '그 후, 이 기술은 상대가 방어 및 상쇄할 수 없으며 이 기술 데미지+500\n'
    '②사용 후, 이 기술을 브레이크한다.\n'
    '그 후, 브레이크 존의 [[card:LMI-AT-016]]를 패로 가져올 수 있다.'
)


class StormslayerSpeedImmunityTests(SimpleTestCase):
    """스톰슬레이어는 효과로 느려지지 않지만, 더 빠르게 하는 효과는 받는다."""

    def judge(self, effect):
        from .game.drafts import build_effect_draft

        storm = attack('storm', 'p1', code='DFR-AT-015', frame=9, damage=500, hit='3', counter='4')
        slower = attack('slower', 'p2', code='SLOWER', frame=13, damage=400)
        state = base_state([storm], [slower], hp=2000)
        rules = ruleset(storm, slower)
        rules['cards']['DFR-AT-015']['effect_definition'] = build_effect_draft(
            'DFR-AT-015', STORMSLAYER_TEXT,
        )
        rules['cards']['SLOWER']['effect_definition'] = {'schema_version': 1, 'abilities': [{
            'id': 'slower-n1', 'kind': 'effect', 'mode': 'mandatory',
            'timing': 'before_judgment', 'active_zones': ['battle'],
            'trigger': {'event': 'before_judgment'},
            'effects': [{
                **effect, 'player': {'opponent': True}, 'stat': 'frame', 'duration': 'battle',
            }],
        }]}
        engine = AutomaticGameEngine.initialize(state, rules, seed='storm', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'storm')
        _act(engine, 'p2', 'ready_card', 'slower')
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            action = next(
                a for a in engine.legal_actions(decision['owner'])
                if a['type'] == 'submit_decision'
            )
            engine.submit_action(decision['owner'], action['action_id'], {'selected': []})
        added = next(
            e['payload'] for e in engine.events
            if e['type'] == 'modifier_added' and e['payload']['modifier'].get('source') == 'slower'
        )
        judged = next(e['payload'] for e in engine.events if e['type'] == 'battle_judged')
        return judged['speed']['p1'], added.get('ignored_card_instance_ids')

    def test_slowing_modifier_is_ignored_and_reported(self):
        self.assertEqual(self.judge({'op': 'modify_stat', 'amount': 12}), (9, ['storm']))

    def test_slower_fixed_speed_is_ignored(self):
        self.assertEqual(self.judge({'op': 'fix_speed', 'value': 12}), (9, ['storm']))

    def test_faster_fixed_speed_still_applies(self):
        self.assertEqual(self.judge({'op': 'fix_speed', 'value': 5}), (5, None))


GWIHWA_TEXT = (
    '①판정 전, 체력 200을 지불한다. 그 후, <7속도 이상 중단 회피 특수 판정을 추가한다. \n'
    '②[[state:blue_flame]]: 히트/카운터/콤보 시, 이번 턴 리커버리 페이즈에 루멘 존의 '
    '[[card:RFS-AT-002]] 1장당 1FP를 얻는다. (최대 3)'
)
BAMKKACHI_TEXT = (
    '[[character:muyoung]]은 덱에 [[card:RFS-AT-002]]을 5장까지 추가로 넣을 수 있다.\n'
    '게임 시작 시, 사이드 덱에서 [[card:RFS-AT-002]]을 3장까지 루멘 존에 배치할 수 있다.\n'
    '①자신의 체력이 2500 이하일 동안, 자신은 [[state:blue_flame]] 상태를 부여한다.\n'
    '②겟 페이즈 시, 리스트에서 기술을 패로 가져오는 대신 사이드 덱의 [[card:RFS-AT-002]]을 '
    '루멘 존에 배치할 수 있다.\n'
    '③[[state:blue_flame]]: 리커버리 페이즈 시, 사이드 덱의 [[card:RFS-AT-002]]을 2장까지 '
    '루멘 존에 배치할 수 있다.'
)


class GwihwaRecoveryOrderTests(SimpleTestCase):
    """귀화 ②의 리커버리 FP와 밤까치 ③의 귀섬 배치는 같은 시점이므로 해결 순서를 고른다(종합 규칙 6.4.1)."""

    def build(self):
        from .game.drafts import build_effect_draft

        gwihwa = attack('gwihwa', 'p1', code='CB03-AT-027', frame=10, damage=500)
        passive = {
            'instance_id': 'bamkkachi', 'kind': 'card', 'owner': 'p1', 'code': 'RFS-PS-001',
            'name': '밤까치', 'type': '패시브', 'face_up': True,
        }
        guisum = [attack(f'guisum-{i}', 'p1', code='RFS-AT-002', frame=3, damage=100) for i in range(2)]
        state = base_state([], [], hp=2000)
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [gwihwa]
        state['players']['p1']['zones'].setdefault('passive', []).append(passive)
        state['players']['p1']['zones']['side'] = guisum
        rules = ruleset(gwihwa, *guisum)
        rules['cards']['CB03-AT-027']['effect_definition'] = build_effect_draft('CB03-AT-027', GWIHWA_TEXT)
        rules['cards']['RFS-PS-001'] = {
            **passive, 'effect_definition': build_effect_draft('RFS-PS-001', BAMKKACHI_TEXT),
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='gwihwa', run_startup=False)
        engine.state['phase'] = 'battle'
        engine.set_passive('p1', 'blue_flame', value=True)
        engine._fire('hit', {
            'controller': 'p1', 'source_card': gwihwa, 'source_card_instance_id': 'gwihwa',
        })
        self.assertEqual(len(engine.engine_state['scheduled']), 1)
        engine.state['phase'] = 'recovery'
        engine._fire('phase_start', {'phase': 'recovery'})
        return engine

    def answer(self, engine, picker):
        decision = engine.engine_state['pending_decision']
        engine._submit_decision('p1', decision['id'], picker(decision))
        engine._continue()

    def order(self, ability_id):
        return lambda decision: [next(
            str(o['id']) for o in decision['options'] if o.get('ability_id') == ability_id
        )]

    def test_placing_guisum_first_counts_them(self):
        engine = self.build()
        self.assertEqual(engine.engine_state['pending_decision']['kind'], 'effect_order')
        self.answer(engine, self.order('rfs-ps-001-n3'))
        self.assertEqual(engine.engine_state['pending_decision']['kind'], 'effect_choice')
        self.answer(engine, lambda d: ['guisum-0', 'guisum-1'])
        self.assertIsNone(engine.engine_state.get('pending_decision'))
        self.assertEqual(engine.state['players']['p1']['fp'], 2)
        self.assertEqual(engine.engine_state['scheduled'], [])

    def test_fp_first_counts_only_current_lumen(self):
        engine = self.build()
        self.answer(engine, self.order('cb03-at-027-n2-scheduled'))
        self.assertEqual(engine.state['players']['p1']['fp'], 0)
        self.assertEqual(engine.engine_state['pending_decision']['kind'], 'effect_choice')


class BamkkachiOwnGetTurnTests(SimpleTestCase):
    """밤까치 ②는 겟 페이즈 시작이 아니라 자신의 Get 차례가 왔을 때 유발된다."""

    def build(self, priority):
        from .game.drafts import build_effect_draft

        passive = {
            'instance_id': 'bamkkachi', 'kind': 'card', 'owner': 'p1', 'code': 'RFS-PS-001',
            'name': '밤까치', 'type': '패시브', 'face_up': True,
        }
        guisum = attack('guisum-0', 'p1', code='RFS-AT-002', frame=3, damage=100)
        p1_list = attack('p1-list', 'p1', code='LIST-P1')
        p2_list = attack('p2-list', 'p2', code='LIST-P2')
        state = base_state([], [])
        state['priority_player'] = priority
        state['players']['p1']['zones']['passive'].append(passive)
        state['players']['p1']['zones']['side'] = [guisum]
        state['players']['p1']['zones']['list'] = [p1_list]
        state['players']['p2']['zones']['list'] = [p2_list]
        rules = ruleset(guisum, p1_list, p2_list)
        rules['cards']['RFS-PS-001'] = {
            **passive, 'effect_definition': build_effect_draft('RFS-PS-001', BAMKKACHI_TEXT),
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='bamkkachi-get', run_startup=False)
        engine._advance_phase('get')
        engine._continue()
        return engine

    def get(self, engine, role):
        [action] = [
            item for item in engine.legal_actions(role)
            if item['type'] == 'select_get_card'
        ]
        engine.submit_action(role, action['action_id'])

    def test_priority_owner_chooses_at_own_get_turn(self):
        engine = self.build('p1')
        decision = engine.engine_state['pending_decision']
        self.assertEqual((decision['kind'], decision['owner']), ('effect_choice', 'p1'))
        engine._submit_decision('p1', decision['id'], ['guisum-0'])
        engine._continue()
        self.assertEqual(engine._find_location('guisum-0')[1], 'lumen')
        self.assertEqual(engine.engine_state['get_done'], ['p1'])
        self.assertEqual(engine.engine_state['current_actor'], 'p2')

    def test_second_owner_waits_until_opponent_get_finishes(self):
        engine = self.build('p2')
        self.assertIsNone(engine.engine_state.get('pending_decision'))
        self.assertEqual(engine.engine_state['current_actor'], 'p2')
        self.get(engine, 'p2')
        decision = engine.engine_state['pending_decision']
        self.assertEqual((decision['kind'], decision['owner']), ('effect_choice', 'p1'))
        self.assertEqual(engine.engine_state['get_done'], ['p2'])
        engine._submit_decision('p1', decision['id'], ['guisum-0'])
        engine._continue()
        self.assertEqual(engine._find_location('guisum-0')[1], 'lumen')
        self.assertEqual(engine.state['phase'], 'recovery')

    def test_declining_keeps_normal_get(self):
        engine = self.build('p2')
        self.get(engine, 'p2')
        decision = engine.engine_state['pending_decision']
        engine._submit_decision('p1', decision['id'], [])
        engine._continue()
        self.assertEqual(engine.engine_state['current_actor'], 'p1')
        self.get(engine, 'p1')
        self.assertEqual(engine._find_location('p1-list')[1], 'hand')
        self.assertEqual(engine._find_location('guisum-0')[1], 'side')


class LaterCallingCardTokenTests(SimpleTestCase):
    """스타터 밖의 예고장도 예고장으로 표시되어 「예고」 ①로 사이드 덱에서 배치된다(Q&A 484)."""

    def test_later_calling_cards_have_token_key(self):
        from .game.drafts import build_effect_draft

        for code in ('AWL-SP-002', 'CB01-AT-015', 'LMI-AT-024'):
            self.assertEqual(build_effect_draft(code, '')['token_key'], 'calling_card', code)

    def test_notice_places_ruby_from_side(self):
        from .game.drafts import build_effect_draft

        notice = {
            'instance_id': 'notice', 'kind': 'card', 'owner': 'p1', 'code': 'ST4-PS1',
            'name': '「예고」', 'type': '특성', 'face_up': True,
        }
        ruby = {
            'instance_id': 'ruby', 'kind': 'card', 'owner': 'p1', 'code': 'AWL-SP-002',
            'name': '홍련의 루비에트', 'type': '특수',
        }
        state = base_state([], [])
        state['players']['p1']['zones'].setdefault('passive', []).append(notice)
        state['players']['p1']['zones']['side'] = [ruby]
        rules = {'version': 'test-v1', 'cards': {
            'ST4-PS1': {**notice, 'effect_definition': build_effect_draft(
                'ST4-PS1',
                '[[character:kiss]]는 [[token:calling_card]]을 덱에 3장까지 추가로 넣을 수 있다. \n'
                '①루멘 페이즈 시, 패가 4장 이하일 경우 [[token:calling_card]] 1장을 사이드 덱에서 '
                '루멘 존에 배치한다. 다음 이 효과 적용 시, 해당 기술은 배치할 수 없다. '
                '(이 효과로 [[token:calling_card]]은 최대 1장까지 루멘 존에 배치할 수 있다.)\n'
                '②루멘 존에 [[token:calling_card]]이 있는 동안 자신에게 [[state:advance_notice]] '
                '상태를 부여한다.\n'
                '③[[token:calling_card]]이 브레이크 될 경우, 2FP를 잃고 사이드 덱에서 기술 1장을 '
                '브레이크한다.',
            )},
            'AWL-SP-002': {**ruby, 'effect_definition': build_effect_draft('AWL-SP-002', '')},
        }}
        engine = AutomaticGameEngine.initialize(state, rules, seed='notice', run_startup=False)
        self.assertEqual(engine._find_card('ruby').get('token_key'), 'calling_card')
        engine.state['phase'] = 'lumen'
        engine._fire('phase_start', {'phase': 'lumen'})
        decision = engine.engine_state.get('pending_decision')
        if decision:
            engine._submit_decision('p1', decision['id'], ['ruby'])
            engine._continue()
        self.assertEqual(engine._find_location('ruby')[1], 'lumen')


DEAD_FALL_RAM_TEXT = (
    '① 판정 전, 루멘 존의 [[token:spider]] 토큰이 8장 이상일 경우 상대 기술의 속도가 3 느려진다. \n'
    '② 히트/카운터/콤보 시, 리스트에서 기술 1장을 브레이크할 수 있다. 그 경우, 체력 400을 회복한다.'
)


class DeadFallRamListTechniqueTests(SimpleTestCase):
    """데드 폴 램 ②: 리스트의 기술만 브레이크하고, 브레이크했을 때만 체력을 회복한다."""

    def build(self, list_cards):
        from .game.drafts import build_effect_draft

        ram = attack('ram', 'p1', code='CB02-AT-044', frame=8, damage=400)
        state = base_state([], [], hp=3000)
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [ram]
        state['players']['p1']['zones']['list'] = list_cards
        rules = ruleset(ram, *[c for c in list_cards if c.get('type') != '토큰'])
        rules['cards']['CB02-AT-044']['effect_definition'] = build_effect_draft(
            'CB02-AT-044', DEAD_FALL_RAM_TEXT,
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='ram', run_startup=False)
        engine.state['phase'] = 'battle'
        engine._fire('hit', {
            'controller': 'p1', 'source_card': ram, 'source_card_instance_id': 'ram',
        })
        return engine

    @staticmethod
    def spider():
        return {
            'instance_id': 'spider', 'kind': 'card', 'owner': 'p2', 'code': 'PMP-AT-053',
            'name': '거미 토큰', 'type': '토큰', 'token_key': 'spider', 'face_up': True,
        }

    def accept_and_pick(self, engine, pick):
        decision = engine.engine_state['pending_decision']
        if decision['kind'] == 'optional_effect':
            engine._submit_decision('p1', decision['id'], ['accept'])
            engine._continue()
            decision = engine.engine_state['pending_decision']
        self.assertNotIn('spider', [str(o['id']) for o in decision['options']])
        engine._submit_decision('p1', decision['id'], [pick])
        engine._continue()

    def test_spider_token_is_not_a_target_and_technique_heals(self):
        technique = attack('tech', 'p1', code='TECH', frame=9)
        engine = self.build([self.spider(), technique])
        self.accept_and_pick(engine, 'tech')
        self.assertEqual(engine._find_location('tech')[1], 'break')
        self.assertEqual(engine._find_location('spider')[1], 'list')
        self.assertEqual(engine.state['players']['p1']['hp'], 3400)

    def test_only_spider_in_list_does_not_offer_or_heal(self):
        engine = self.build([self.spider()])
        self.assertIsNone(engine.engine_state.get('pending_decision'))
        self.assertEqual(engine._find_location('spider')[1], 'list')
        self.assertEqual(engine.state['players']['p1']['hp'], 3000)


PROPHETES_TEXT = (
    '①루멘 페이즈 시, 자신의 체력이 2000 이하일 경우 얼티밋 존의 이 기술을 브레이크하고 '
    '상대 패 1장을 골라 홀수 혹은 짝수를 선언한 후, 고른 카드의 속도를 서로 확인할 수 있다.\n'
    '맞힐 경우, [[token:foresight]]카운터 2개를 얻는다.\n'
    '그 후, 이번 턴 상대는 무작위 패 1장을 공개하고 먼저 레디해야 한다. 틀릴 경우, 자신은 패 1장을 골라 버린다.'
)
CASSANDRA_TEXT = (
    '이 기술은 덱에 2장까지 넣을 수 있다. 게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. \n'
    "①턴당 1번 <[[character:yohann]]> 기술의 사용 시, 루멘 존의 이 기술을 브레이크할 수 있다. "
    "그 경우, 해당 기술의 '홀수 혹은 짝수를 선언'하는 효과를 '공격 혹은 수비를 선언'하는 효과로 변경한다."
)


class ProphetesCassandraTests(SimpleTestCase):
    """프로페테스 발동도 요한 기술의 사용이므로 레이디 카산드라로 선언을 바꿀 수 있다."""

    def test_cassandra_changes_prophetes_declaration(self):
        from .game.drafts import build_effect_draft

        pro = {
            'instance_id': 'pro', 'kind': 'card', 'owner': 'p1', 'code': 'CB01-AT-034',
            'name': '프로페테스', 'type': '특수', 'character_key': 'yohann', 'face_up': True,
        }
        cas = {
            'instance_id': 'cas', 'kind': 'card', 'owner': 'p1', 'code': 'DFR-AT-032',
            'name': '레이디 카산드라', 'type': '특수', 'character_key': 'yohann', 'face_up': True,
        }
        hand = [attack(f'o{i}', 'p2', code=f'O{i}', frame=5 + i) for i in range(2)]
        state = base_state([], hand, hp=1500)
        state['players']['p1']['zones']['ultimate'] = [pro]
        state['players']['p1']['zones']['lumen'] = [cas]
        rules = ruleset(*hand)
        rules['cards']['CB01-AT-034'] = {
            **pro, 'effect_definition': build_effect_draft('CB01-AT-034', PROPHETES_TEXT),
        }
        rules['cards']['DFR-AT-032'] = {
            **cas, 'effect_definition': build_effect_draft('DFR-AT-032', CASSANDRA_TEXT),
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='prophetes', run_startup=False)
        engine.state['phase'] = 'lumen'
        engine._fire('phase_start', {'phase': 'lumen'})
        kinds = []
        while engine.engine_state.get('pending_decision') and len(kinds) < 6:
            decision = engine.engine_state['pending_decision']
            kinds.append((decision['kind'], [str(o['id']) for o in decision['options']]))
            ids = [str(o['id']) for o in decision['options']]
            pick = 'accept' if 'accept' in ids else ids[0]
            engine._submit_decision(decision['owner'], decision['id'], [pick])
            engine._continue()
        self.assertEqual([kind for kind, _ in kinds][:2], ['optional_effect', 'optional_effect'])
        self.assertIn(('hand_guess_parity', ['attack', 'defense']), kinds)
        self.assertEqual(engine._find_location('cas')[1], 'break')


class EffectEndedComboTimeResetsFpTests(SimpleTestCase):
    """효과로 콤보 타임을 끝내도 콤보 타임 종료로 양쪽 FP를 0으로 하고 캐치를 열지 않는다(8.2.6, 8.4.2).

    음양각성 ②: 동시히트로 콤보에 들어간 뒤 700데미지를 주고 콤보 타임을 끝냈는데,
    상대가 히트로 얻은 FP가 남아 캐치 기회까지 생겼다.
    """

    def test_one_combo_end_effect_clears_fp_after_mutual_hit(self):
        starter = attack('starter', 'p1', code='STARTER', frame=7, damage=300, hit='콤보', counter='콤보')
        foe = attack('foe', 'p2', code='FOE', frame=7, damage=300, hit='+3', counter='+4')
        follow = attack('follow', 'p2', code='FOLLOW', frame=3, damage=100)
        ender = {
            'instance_id': 'ender', 'kind': 'card', 'owner': 'p1', 'code': 'ENDER',
            'name': 'ender', 'type': '특수', 'face_up': True,
        }
        state = base_state([starter], [foe, follow])
        state['players']['p1']['zones']['lumen'] = [ender]
        rules = ruleset(starter, foe, follow)
        rules['cards']['ENDER'] = {**ender, 'effect_definition': {'schema_version': 1, 'abilities': [{
            'id': 'ender-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'after_use',
            'active_zones': ['lumen'], 'trigger': {'event': 'after_use'},
            'condition': {'op': 'all', 'conditions': [
                {'op': 'equals', 'left': 'context.event_controller', 'right': {'controller': True}},
                {'op': 'equals', 'left': 'context.combo_judgment', 'right': True},
                {'op': 'equals', 'left': 'context.combo_number', 'right': 1},
            ]},
            'effects': [
                {'op': 'deal_damage', 'player': {'opponent': True}, 'amount': 700},
                {'op': 'end_combo', 'source_event_card': True},
            ],
        }]}}
        engine = AutomaticGameEngine.initialize(state, rules, seed='ender', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'starter')
        _act(engine, 'p2', 'ready_card', 'foe')
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            ids = [str(o['id']) for o in decision['options']]
            engine._submit_decision(decision['owner'], decision['id'], ids[:1] if decision.get('minimum') else [])
            engine._continue()
        judged = next(e['payload'] for e in engine.events if e['type'] == 'battle_judged')
        self.assertEqual(judged['result'], {'p1': 'hit', 'p2': 'hit'})
        self.assertTrue(any(
            e['type'] == 'fp_changed' and e['payload'].get('source') == 'combo_cleanup'
            for e in engine.events
        ))
        self.assertFalse(any(e['type'] == 'catch_started' for e in engine.events))
        self.assertEqual(engine.state['players']['p2']['fp'], 0)
        self.assertNotEqual(engine.state['phase'], 'battle')


class ReadyRestartReturnsBattleCardsTests(SimpleTestCase):
    """레디 페이즈를 다시 진행하면 배틀 존에 남은 기술을 패로 되돌린다.

    오더: 아이기스 ③(사용 후 레디 재시작)처럼 효과가 카드를 직접 옮기지 않으면
    배틀 존의 기술이 남은 채로 다시 레디해야 했다. 풀 퍼지도 같은 경로다.
    """

    def test_after_use_restart_returns_both_ready_cards_to_hand(self):
        aegis = defense('aegis', 'p1')
        foe = attack('foe', 'p2', code='FOE', frame=7, damage=300)
        rules = ruleset(aegis, foe)
        rules['cards']['AEGIS']['effect_definition'] = {'schema_version': 1, 'abilities': [{
            'id': 'aegis-n3', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'after_use',
            'active_zones': ['battle', 'list'], 'trigger': {'event': 'after_use'},
            'condition': {
                'op': 'equals', 'left': 'context.event_card_instance_id',
                'right': {'path': 'context.source_card_instance_id'},
            },
            'effects': [{'op': 'repeat_phase', 'phase': 'ready'}],
        }]}
        engine = AutomaticGameEngine.initialize(
            base_state([aegis], [foe]), rules, seed='aegis', run_startup=False,
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'aegis')
        _act(engine, 'p2', 'ready_card', 'foe')
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            ids = [str(o['id']) for o in decision['options']]
            engine._submit_decision(decision['owner'], decision['id'], ids[:1] if decision.get('minimum') else [])
            engine._continue()
        self.assertTrue(any(e['type'] == 'phase_restarted' for e in engine.events))
        self.assertEqual(engine.state['phase'], 'ready')
        for side in ('p1', 'p2'):
            self.assertEqual(engine.state['players'][side]['zones']['battle'], [])
        self.assertIn('aegis', [c['instance_id'] for c in engine.state['players']['p1']['zones']['hand']])
        self.assertIn('foe', [c['instance_id'] for c in engine.state['players']['p2']['zones']['hand']])


class ProphetesRevealEndsWithTurnTests(SimpleTestCase):
    """프로페테스 적중으로 "이번 턴" 공개한 상대 패는 턴 종료 시 다시 뒷면이 된다."""

    def test_forced_ready_card_is_hidden_at_turn_end(self):
        from .game.drafts import PROPHETES_HIDE_AT_TURN_END

        card = attack('shown', 'p2', code='SHOWN')
        card['face_up'] = True
        engine = AutomaticGameEngine.initialize(
            base_state([], [card]), ruleset(card), seed='prophetes-hide', run_startup=False,
        )
        engine.resolver.execute_effect(
            copy.deepcopy(PROPHETES_HIDE_AT_TURN_END),
            {'controller': 'p1', 'prophetes_forced_ready': ['shown']},
        )
        engine._run_scheduled('turn_end', {'turn': engine.state.get('turn')})
        self.assertFalse(engine._find_card('shown')['face_up'])


class ComboSpeedResetsAtComboEndTests(SimpleTestCase):
    """콤보에서 고른 속도는 콤보 타임 종료까지만 적용한다.

    엔드리스 발라레 ②(콤보 타임 종료 시)로 패에 가져온 기술이 콤보 때 고른 속도로
    남아 있었다. 콤보 타임이 끝나면 어느 영역으로 가든 인쇄 속도로 돌아온다.
    """

    def test_combo_end_clears_selected_speeds_for_any_destination(self):
        first = attack('first', 'p1', code='FIRST', frame=12)
        second = attack('second', 'p1', code='SECOND', frame=9)
        state = base_state([], [])
        state['players']['p1']['zones']['battle'] = [first, second]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(first, second), seed='combo-speed', run_startup=False,
        )
        engine.engine_state['combo'] = {'owner': 'p1', 'used': ['first', 'second']}
        for target in ('first', 'second'):
            engine.add_modifier({
                'op': 'fix_speed', 'controller': 'p1', 'player': 'p1', 'source': target,
                'where': {'instance_id': target}, 'stat': 'frame', 'value': 4,
                'duration': 'battle', 'combo_selected_speed': True,
            })
        # 콤보 타임 중에는 고른 속도가 다음 연결의 기준으로 남는다.
        engine.move_card('second', 'break', reason='effect')
        self.assertEqual(engine.card_stat(engine._find_card('second'), 'frame', 'p1'), 4)
        engine.end_combo()
        engine.move_card('first', 'hand', reason='effect')
        self.assertEqual(engine.card_stat(engine._find_card('first'), 'frame', 'p1'), 12)
        self.assertEqual(engine.card_stat(engine._find_card('second'), 'frame', 'p1'), 9)
        self.assertFalse(any(
            item.get('combo_selected_speed') for item in engine.engine_state['modifiers']
        ))


class BrokenSetCardLeavesSetTests(SimpleTestCase):
    """잼 데이로 세트된 뉴 싱글은 사용 시 브레이크되면 세트가 끝나 배틀 종료 시 패로 오지 않는다."""

    def test_new_single_broken_on_use_stays_in_break_after_battle(self):
        from .game.drafts import build_effect_draft

        host = attack('host', 'p1', frame=3, damage=300)
        host['character_key'] = 'cmyk'
        foe = defense('foe', 'p2')
        token = {
            'instance_id': 'single', 'kind': 'card', 'owner': 'p1', 'code': 'DFR-TK-001',
            'name': '뉴 싱글', 'type': '토큰', 'frame': None, 'damage': None, 'pos': None,
            'special': '', 'hit': '0', 'guard': '0', 'counter': '0', 'face_up': False,
            'character_key': 'cmyk', 'token_key': 'new_single',
        }
        rules = ruleset(host, foe, token)
        rules['cards']['HOST']['character_key'] = 'cmyk'
        rules['cards']['DFR-TK-001'].update({
            'character_key': 'cmyk', 'token_key': 'new_single',
            'effect_definition': build_effect_draft('DFR-TK-001', (
                '패의 [[token:new_single]] 토큰은 <1속도 [[character:cmyk]] 공격 기술>로 취급한다.\n'
                '①<[[character:cmyk]]> 기술에 세트된 경우, 사용 시 이 토큰을 브레이크한다. '
                '그 후, 리스트에서 <[[character:cmyk]]> 기술 1장을 획득할 수 있다.'
            )),
        })
        state = base_state([host], [foe])
        state['players']['p1']['zones']['battle'] = [token]
        engine = AutomaticGameEngine.initialize(state, rules, seed='new-single', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'host')
        engine.attach_card(
            'single', 'host', controller='p1', face_up=True,
            attachment_expires='battle', return_to_hand_on_expiry=True,
        )
        _act(engine, 'p2', 'ready_card', 'foe')
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            ids = [str(o['id']) for o in decision['options']]
            engine._submit_decision(decision['owner'], decision['id'], ids[:1] if decision.get('minimum') else [])
            engine._continue()
        self.assertTrue(any(
            e['type'] == 'card_moved' and e['payload'].get('card_instance_id') == 'single'
            and e['payload'].get('to_zone') == 'break' for e in engine.events
        ))
        self.assertTrue(engine.engine_state.get('battle') in ({}, None))
        self.assertEqual(engine._find_location('single')[1], 'break')
        self.assertNotIn('attached_to', engine._find_card('single'))
        self.assertEqual(engine._find_location('host')[1], 'hand')


class RisingTensionBrokenNewSingleCountTests(SimpleTestCase):
    """라이징 텐션 ②: 사용 시 브레이크된 뉴 싱글은 판정 전 "세트된 CMYK 기술" 수에 넣지 않는다."""

    RISING_TEXT = (
        '①[[token:vocal]](사용 시, 이 기술에 세트된 <[[character:cmyk]]> 기술의 효과를 '
        '적용할 때 그 수치를 2배로 한다.)\n'
        '②판정 전, 이 기술에 세트된 <[[character:cmyk]]> 기술이 3장 이상이라면 '
        '상대는 이 기술을 방어할 수 없고 이 기술은 <12속도>로 고정된다.'
    )
    SINGLE_TEXT = (
        '패의 [[token:new_single]] 토큰은 <1속도 [[character:cmyk]] 공격 기술>로 취급한다.\n'
        '①<[[character:cmyk]]> 기술에 세트된 경우, 사용 시 이 토큰을 브레이크한다. '
        '그 후, 리스트에서 <[[character:cmyk]]> 기술 1장을 획득할 수 있다.'
    )

    def _run(self, set_ids):
        from .game.drafts import build_effect_draft

        rising = attack('rising', 'p1', code='DFR-AT-009', frame=12, damage=500)
        rising['character_key'] = 'cmyk'
        drums = [attack(f'drum-{n}', 'p1', code='DRUM', frame=3, damage=200) for n in (1, 2, 3)]
        for drum in drums:
            drum['character_key'] = 'cmyk'
        foe = defense('foe', 'p2', top='방어', mid='방어', bottom='방어')
        singles = [{
            'instance_id': f'single-{n}', 'kind': 'card', 'owner': 'p1', 'code': 'DFR-TK-001',
            'name': '뉴 싱글', 'type': '토큰', 'frame': None, 'damage': None, 'pos': None,
            'special': '', 'hit': '0', 'guard': '0', 'counter': '0', 'face_up': False,
            'character_key': 'cmyk', 'token_key': 'new_single',
        } for n in (1, 2)]
        rules = ruleset(rising, drums[0], foe, singles[0])
        rules['cards']['DFR-AT-009'].update({
            'character_key': 'cmyk',
            'effect_definition': build_effect_draft('DFR-AT-009', self.RISING_TEXT),
        })
        rules['cards']['DRUM']['character_key'] = 'cmyk'
        rules['cards']['DFR-TK-001'].update({
            'character_key': 'cmyk', 'token_key': 'new_single',
            'effect_definition': build_effect_draft('DFR-TK-001', self.SINGLE_TEXT),
        })
        state = base_state([rising], [foe])
        state['players']['p1']['zones']['battle'] = [
            card for card in [*singles, *drums] if card['instance_id'] in set_ids
        ]
        engine = AutomaticGameEngine.initialize(state, rules, seed='rising-tension', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'rising')
        for instance_id in set_ids:
            engine.attach_card(
                instance_id, 'rising', controller='p1', face_up=True,
                attachment_expires='battle', return_to_hand_on_expiry=True,
            )
        _act(engine, 'p2', 'ready_card', 'foe')
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            ids = [str(o['id']) for o in decision['options']]
            engine._submit_decision(decision['owner'], decision['id'], ids[:1] if decision.get('minimum') else [])
            engine._continue()
        return engine

    def _lock_resolved(self, engine):
        return any(
            e['type'] == 'effect_resolved'
            and (e.get('payload') or {}).get('ability_id') == 'dfr-at-009-n2'
            for e in engine.events
        )

    def test_two_broken_singles_and_drum_do_not_lock_guard(self):
        engine = self._run(['single-1', 'single-2', 'drum-1'])
        self.assertEqual(engine._find_location('single-1')[1], 'break')
        self.assertEqual(engine._find_location('single-2')[1], 'break')
        self.assertFalse(self._lock_resolved(engine))

    def test_three_remaining_cmyk_cards_still_lock_guard(self):
        engine = self._run(['drum-1', 'drum-2', 'drum-3'])
        self.assertTrue(self._lock_resolved(engine))


class IntroDrumBrokenNewSingleCatchTests(SimpleTestCase):
    """인트로 드럼 ②: 사용 시 브레이크된 뉴 싱글은 더 이상 세트된 카드가 아니므로 캐치할 수 없다."""

    DRUM_TEXT = (
        '①[[token:drum]](<[[character:cmyk]]> 기술에 세트된 경우, 사용 시 1FP를 얻는다. '
        '이 효과는 중첩되지 않는다.)\n'
        '②히트 및 카운터 시, 이 기술에 세트된 <6속도 이하 [[character:cmyk]]>기술로 캐치할 수 있다.'
    )

    def test_only_remaining_set_card_is_catch_candidate(self):
        from .game.drafts import build_effect_draft

        drum = attack('drum', 'p1', code='DFR-AT-002', frame=3, damage=200)
        drum['character_key'] = 'cmyk'
        kick = attack('kick', 'p1', code='KICK', frame=5, damage=100)
        kick['character_key'] = 'cmyk'
        foe = attack('foe', 'p2', code='FOE', frame=9, damage=300)
        single = {
            'instance_id': 'single', 'kind': 'card', 'owner': 'p1', 'code': 'DFR-TK-001',
            'name': '뉴 싱글', 'type': '토큰', 'frame': None, 'damage': None, 'pos': None,
            'special': '', 'hit': '0', 'guard': '0', 'counter': '0', 'face_up': False,
            'character_key': 'cmyk', 'token_key': 'new_single',
        }
        rules = ruleset(drum, kick, foe, single)
        rules['cards']['DFR-AT-002'].update({
            'character_key': 'cmyk',
            'effect_definition': build_effect_draft('DFR-AT-002', self.DRUM_TEXT),
        })
        rules['cards']['KICK']['character_key'] = 'cmyk'
        rules['cards']['DFR-TK-001'].update({
            'character_key': 'cmyk', 'token_key': 'new_single',
            'effect_definition': build_effect_draft(
                'DFR-TK-001', RisingTensionBrokenNewSingleCountTests.SINGLE_TEXT,
            ),
        })
        state = base_state([drum, single], [foe])
        state['players']['p1']['zones']['battle'] = [kick]
        engine = AutomaticGameEngine.initialize(state, rules, seed='intro-drum', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'drum')
        # 패에서 꺼낸 뉴 싱글은 <1속도 CMYK 공격 기술> 형태를 유지한다.
        engine.move_card('single', 'battle', reason='effect')
        for instance_id in ('kick', 'single'):
            engine.attach_card(
                instance_id, 'drum', controller='p1', face_up=True,
                attachment_expires='battle', return_to_hand_on_expiry=True,
            )
        _act(engine, 'p2', 'ready_card', 'foe')
        self.assertEqual(engine._find_location('single')[1], 'break')
        catch_ids = [
            a['payload'].get('card_instance_id') for a in engine.legal_actions('p1')
            if a['type'] == 'play_catch_card'
        ]
        self.assertEqual(catch_ids, ['kick'])


class CreatedTokenCardIdTests(SimpleTestCase):
    """효과로 생성한 토큰도 card_id를 가져야 화면이 카드 메타데이터(이미지)를 받는다."""

    def setUp(self):
        self.rules = {'version': 'test-v1', 'cards': {
            'DFR-TK-001': {
                'id': 505, 'code': 'DFR-TK-001', 'name': '뉴 싱글', 'type': '토큰',
                'effect_definition': {'schema_version': 1, 'token_key': 'new_single', 'abilities': []},
            },
            'CB04-TK-001': {
                'id': 1000, 'code': 'CB04-TK-001', 'name': '「개러지」', 'type': '토큰',
                'effect_definition': {
                    'schema_version': 1, 'token_key': 'garage',
                    'token_usage': ['token', 'counter'], 'abilities': [],
                },
            },
        }}
        self.engine = AutomaticGameEngine.initialize(
            base_state([], []), self.rules, seed='token-card-id', run_startup=False,
        )

    def test_token_created_by_code_has_card_id(self):
        token = self.engine.create_token('p1', {
            'zone': 'lumen', 'name': '뉴 싱글', 'code': 'DFR-TK-001', 'type': '토큰',
            'card': {'token_key': 'new_single'},
        })
        self.assertEqual(token['card_id'], 505)

    def test_token_created_by_token_key_is_linked_to_its_card(self):
        token = self.engine.create_token('p1', {
            'zone': 'lumen', 'name': '개러지', 'card': {'token_key': 'garage'},
        })
        self.assertEqual((token['code'], token['card_id']), ('CB04-TK-001', 1000))
        self.assertEqual(token['token_usage'], ['token', 'counter'])


class SnowCountryEndsBattleAfterReplenishTests(SimpleTestCase):
    """설국 ②: 자신을 브레이크할 때 보충 선택을 기다려도 "배틀 페이즈를 종료한다"가 적용되어
    상대가 캐치할 수 없다."""

    SNOW_N2 = {
        'id': 'cb04-at-001-n2', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'after_use',
        'active_zones': ['battle'], 'trigger': {'event': 'after_use'},
        'effects': [
            {'op': 'break_card', 'continue_resolution': True},
            {
                'op': 'gain_state', 'player': {'opponent': True}, 'state': 'frost', 'label': '서리',
                'expires': {'event': 'phase_end', 'phase': 'recovery', 'occurrences': 2, 'keep_longer': True},
                'refire_when_active': True,
            },
            {'op': 'end_battle'},
        ],
    }

    def test_hit_opponent_cannot_catch_after_replenish_choice(self):
        snow = defense('snow', 'p1', top=None)
        snow['code'] = 'CB04-AT-001'
        foe = attack('foe', 'p2', code='FOE', frame=5, damage=300, hit='5')
        follow = attack('follow', 'p2', code='FOLLOW', frame=3, damage=100)
        spare = attack('spare', 'p1', code='SPARE')
        state = base_state([snow], [foe, follow])
        state['players']['p1']['zones']['side'] = [spare]
        rules = ruleset(snow, foe, follow, spare)
        rules['cards']['CB04-AT-001']['effect_definition'] = {
            'schema_version': 1, 'abilities': [copy.deepcopy(self.SNOW_N2)],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='snow-country', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'snow')
        _act(engine, 'p2', 'ready_card', 'foe')
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'break_replenish')
        engine._submit_decision('p1', decision['id'], ['spare'])
        engine._continue()
        self.assertFalse(engine.engine_state.get('catch'))
        self.assertFalse(any(e['type'] == 'catch_started' for e in engine.events))
        self.assertNotEqual(engine.state['phase'], 'battle')
        self.assertNotIn('play_catch_card', [a['type'] for a in engine.legal_actions('p2')])
        self.assertTrue(engine.state['players']['p2'].get('passive_state', {}).get('frost') or any(
            e['type'] == 'state_gained' for e in engine.events
        ))

    def test_guarded_battle_does_not_leave_end_request_for_next_battle(self):
        """블리자드 제보(세션 1119): 앞 배틀의 설국 종료 요청이 남아 다음 배틀이 판정 없이 끝났다."""
        snow = defense('snow', 'p1')
        snow['code'] = 'CB04-AT-001'
        foe = attack('foe', 'p2', code='FOE', frame=5, damage=300)
        spare = attack('spare', 'p1', code='SPARE')
        state = base_state([snow], [foe])
        state['players']['p1']['zones']['side'] = [spare]
        rules = ruleset(snow, foe, spare)
        rules['cards']['CB04-AT-001']['effect_definition'] = {
            'schema_version': 1, 'abilities': [copy.deepcopy(self.SNOW_N2)],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='snow-stale', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'snow')
        _act(engine, 'p2', 'ready_card', 'foe')
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'break_replenish')
        engine._submit_decision('p1', decision['id'], ['spare'])
        engine._continue()
        self.assertNotEqual(engine.state['phase'], 'battle')
        self.assertFalse(engine.engine_state.get('end_battle_requested'))


class OverLimitUnpayableUpkeepTests(SimpleTestCase):
    """「오버 리밋」: 리커버리 유지 비용을 둘 다 낼 수 없으면 아무 일 없이 넘어가고 오버 리밋을
    유지한다(Q-AUTO-041, 운영진 결정 2027-01-02). 예전에는 오류로 게임이 멈췄다."""

    SELECTOR = {'kind': 'card', 'player': {'controller': True}, 'where': {'is_technique': True}}

    def definition(self, ability_id):
        pay = lambda zones, count, op: {
            'selector_available': {**self.SELECTOR, 'zones': zones, 'min': count, 'max': count},
            'effects': [{'op': op, 'selector': {**self.SELECTOR, 'zones': zones, 'min': count, 'max': count}}],
        }
        return {'schema_version': 1, 'abilities': [{
            'id': ability_id, 'kind': 'effect', 'mode': 'mandatory', 'timing': 'function',
            'active_zones': ['passive'], 'trigger': {'event': 'phase_start'},
            'condition': {'op': 'all', 'conditions': [
                {'op': 'phase_is', 'phase': 'recovery'},
                {'op': 'has_state', 'player': {'controller': True}, 'state': 'over_limit'},
            ]},
            'effects': [{
                'op': 'choose_effect', 'player': {'controller': True}, 'default': 'send_two',
                'options': [
                    {'id': 'break_nya', 'label': '브레이크', **pay(['lumen'], 1, 'break_card')},
                    {'id': 'send_two', 'label': '2장 보내기', **pay(['hand', 'list'], 2, 'move_card')},
                ],
            }],
        }]}

    def recovery(self, hand, ability_id='st1-ps1-over-limit-recovery'):
        passive = {**attack('passive', 'p1', code='ST1-PS1'), 'type': '특성', 'frame': None, 'damage': None}
        cards = [attack(f'own-{n}', 'p1', code=f'OWN{n}') for n in range(hand)]
        foe = attack('foe', 'p2', code='FOE')
        state = base_state(cards, [foe])
        state['phase'] = 'recovery'
        state['players']['p1']['zones']['passive'] = [passive]
        state['players']['p1']['passive_state']['over_limit'] = {'value': True, 'label': 'over_limit'}
        rules = ruleset(passive, foe, *cards)
        rules['cards']['ST1-PS1']['effect_definition'] = self.definition(ability_id)
        engine = AutomaticGameEngine(state, rules, seed='over-limit-upkeep')
        engine._fire('phase_start', {'phase': 'recovery'})
        return engine

    def test_over_limit_stays_when_neither_cost_can_be_paid(self):
        for hand in (0, 1):
            with self.subTest(hand=hand):
                engine = self.recovery(hand)
                self.assertIsNone(engine.engine_state.get('pending_decision'))
                player = engine.state['players']['p1']
                self.assertTrue(player['passive_state']['over_limit']['value'])
                self.assertEqual(len(player['zones']['hand']), hand)
                self.assertEqual(player['zones'].get('lumen') or [], [])
                skipped = [e for e in engine.events if e['type'] == 'effect_choice_skipped']
                self.assertEqual(len(skipped), 1)

    def test_payable_cost_is_still_asked(self):
        decision = self.recovery(2).engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'effect_branch')
        self.assertEqual([option['id'] for option in decision['options']], ['send_two'])

    def test_other_forced_choices_still_stop(self):
        with self.assertRaises(EffectResolutionError):
            self.recovery(0, ability_id='some-other-n1')


class HiddenCardChoiceShuffleTests(SimpleTestCase):
    """요한: 뒷면 카드를 맞추는 선택지는 매번 순서가 섞이고 자리·고유 ID로 추적할 수 없다."""

    def build(self):
        own = attack('own', 'p1', code='OWN')
        hand = [attack(f'rival-{n}', 'p2', code=f'RIVAL{n}', frame=n) for n in range(1, 6)]
        return AutomaticGameEngine.initialize(
            base_state([own], hand), ruleset(own, *hand), seed='hidden-shuffle', run_startup=False,
        )

    def guess(self, engine):
        engine.resolver.begin_hand_parity_guess(
            {'categories': ['odd', 'even']}, {'controller': 'p1', 'source_card_instance_id': 'own'},
        )
        return engine.engine_state['pending_decision']

    def submit(self, engine, selected):
        action = next(a for a in engine.legal_actions('p1') if a['type'] == 'submit_decision')
        engine.submit_action('p1', action['action_id'], {'selected': selected})

    def test_options_are_opaque_shuffled_and_detached_from_board(self):
        engine = self.build()
        orders = set()
        for _ in range(8):
            decision = self.guess(engine)
            observed = engine.observe('p1')['pending_decision']
            self.assertNotIn('hidden_options', observed)
            ids = [option['id'] for option in observed['options']]
            self.assertTrue(all(not item.startswith('rival-') for item in ids))
            self.assertTrue(all(option['ui'] == {} for option in observed['options']))
            self.assertTrue(all('RIVAL' not in str(option) for option in observed['options']))
            action = next(a for a in engine.legal_actions('p1') if a['type'] == 'submit_decision')
            self.assertEqual([o['id'] for o in action['options']], ids)
            orders.add(tuple(decision['hidden_options'][item] for item in ids))
            self.submit(engine, [ids[0]])
            parity = engine.engine_state['pending_decision']
            self.assertEqual(parity['kind'], 'hand_guess_parity')
            self.assertEqual(
                parity['continuation']['card_instance_id'], decision['hidden_options'][ids[0]],
            )
            engine.engine_state['pending_decision'] = None
        self.assertGreater(len(orders), 1)

    def test_player_cannot_submit_the_real_hidden_card_id(self):
        from .game.engine import IllegalAction

        engine = self.build()
        self.guess(engine)
        with self.assertRaises(IllegalAction):
            self.submit(engine, ['rival-1'])

    def test_resolved_event_does_not_name_the_hidden_card(self):
        engine = self.build()
        self.guess(engine)
        chosen = engine.observe('p1')['pending_decision']['options'][0]['id']
        self.submit(engine, [chosen])
        resolved = next(e for e in engine.events if e['type'] == 'decision_resolved')
        self.assertEqual(resolved['payload']['selected'], [chosen])
        self.assertNotIn('card_code', resolved['payload']['selected_options'][0])

    def test_own_cards_keep_board_selection(self):
        engine = self.build()
        engine.create_decision(
            owner='p1', kind='effect_choice', prompt='', minimum=1, maximum=1,
            options=[{'id': 'own', 'label': 'own'}],
            continuation={'type': 'effect_choice', 'context': {}, 'effects': []},
        )
        observed = engine.observe('p1')['pending_decision']
        self.assertEqual(observed['options'][0]['id'], 'own')
        self.assertEqual(observed['options'][0]['ui']['card']['index'], 0)


class GetOpponentPlacedTokenTests(SimpleTestCase):
    """비올라 vs 이제벨(세션 1133): 스파이더링 브루드가 비올라 리스트에 놓은 거미를 비올라가 겟하면
    이제벨의 패로 가던 문제. 겟은 가져간 플레이어의 패로 가고, 패에서 기술로 취급되지 않는
    토큰은 리스트·루멘 밖으로 가면 즉시 소멸한다(Q-AUTO-029)."""

    def build(self):
        spider = {
            'instance_id': 'spider', 'kind': 'token', 'owner': 'p1', 'code': 'PMP-AT-053',
            'name': '「거미」', 'type': '토큰', 'face_up': True, 'token_key': 'spider',
        }
        single = {
            'instance_id': 'single', 'kind': 'token', 'owner': 'p2', 'code': 'DFR-TK-001',
            'name': '뉴 싱글', 'type': '토큰', 'face_up': True, 'token_key': 'new_single',
        }
        normal = attack('normal', 'p2', code='NORMAL')
        state = base_state([], [])
        state['players']['p2']['zones']['list'] = [spider, single, normal]
        rules = ruleset(normal)
        rules['cards']['PMP-AT-053'] = {
            'code': 'PMP-AT-053', 'name': '「거미」', 'type': '토큰',
            'effect_definition': {'schema_version': 1, 'token_key': 'spider', 'abilities': []},
        }
        rules['cards']['DFR-TK-001'] = {
            'code': 'DFR-TK-001', 'name': '뉴 싱글', 'type': '토큰',
            'effect_definition': {
                'schema_version': 1, 'token_key': 'new_single', 'abilities': [],
                'card_form': {'active_zones': ['hand'], 'type': '공격', 'frame': 1},
            },
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='get-token', run_startup=False)
        engine.state['phase'] = 'get'
        engine.engine_state['current_actor'] = 'p2'
        return engine

    def test_got_spider_vanishes_instead_of_reaching_any_hand(self):
        engine = self.build()
        engine._get_card('p2', 'spider')
        self.assertIsNone(engine._find_card('spider'))
        self.assertEqual(engine.state['players']['p1']['zones']['hand'], [])
        self.assertTrue(any(e['type'] == 'token_vanished' for e in engine.events))
        self.assertIn('p2', engine.engine_state.get('get_done') or [])

    def test_get_moves_card_into_the_getting_players_hand(self):
        engine = self.build()
        engine._get_card('p2', 'normal')
        self.assertEqual(engine._find_location('normal')[:2], ('p2', 'hand'))

    def test_hand_form_token_stays_in_hand(self):
        engine = self.build()
        engine._get_card('p2', 'single')
        self.assertEqual(engine._find_location('single')[:2], ('p2', 'hand'))

    def test_forced_designated_get_moves_card_to_beneficiary(self):
        engine = self.build()
        engine.engine_state['forced_get_designators'] = {'p2': 'p1'}
        engine._resolve_forced_get_designation('p2', 'normal')
        self.assertEqual(engine._find_location('normal')[:2], ('p2', 'hand'))

    def test_list_and_lumen_moves_keep_the_spider(self):
        engine = self.build()
        engine.move_card('spider', 'lumen', to_player='p1', reason='effect')
        self.assertEqual(engine._find_location('spider')[:2], ('p1', 'lumen'))

    def test_broken_spider_vanishes(self):
        engine = self.build()
        engine.move_card('spider', 'lumen', to_player='p1', reason='effect')
        engine.break_card('spider', reason='effect')
        engine._continue()
        self.assertIsNone(engine._find_card('spider'))


NIGHTMARE_JETE_TEXT = (
    '[[token:hidden_bond]]카운터가 없으면 사용할 수 없다.\n'
    ' 이 기술은 10속도 이하 기술만 회피할 수 있다.\n'
    ' ①히트 및 카운터 시, 리스트에서 [[token:hidden_bond]]카운터를 소모하는 기술로 '
    '캐치할 수 있다.\n'
    ' 그 경우, 이 기술을 브레이크한다면 캐치한 기술은 [[token:hidden_bond]]을 소모하지 않는다.'
)


class NightmareJeteSpendingCatchTests(SimpleTestCase):
    """나이트메어 주테는 은연을 소모하는 기술로만 캐치한다(아리나 바트망은 은연이 있는지만 본다)."""

    CARD_TEXTS = {
        'ST6-007': (
            '①콤보 시 [[token:hidden_bond]]카운터가 있다면 10, 12속도로 사용할 수 있다.\n'
            '5콤보 후 사용했다면 데미지 보정이 적용되지 않는다.'
        ),
        'ST6-008': (
            '상대는 이 기술을 회피할 수 없다.\n'
            '①캐치 시 [[token:hidden_bond]]카운터를 1개 소모한다면 9속도로 사용할 수 있다.'
        ),
        'ST6-009': (
            '이 기술은 [[token:hidden_bond]]카운터가 없다면 사용할 수 없다.\n'
            '①판정 전 자신 FP가 유리하면 이 기술 데미지+300, 그 이외 시 이 기술의 속도가 8 빨라진다.'
        ),
        'ST6-005': (
            '[[token:hidden_bond]]카운터가 없다면 사용할 수 없다.\n'
            '①콤보 시 이 기술이 1콤보인 경우 [[token:hidden_bond]]카운터를 1개 소모한다.'
        ),
    }

    def test_only_hidden_bond_spending_list_techniques_are_catch_options(self):
        from .game.drafts import build_effect_draft

        source = attack('nightmare-jete', 'p1', code='UNC-AT-037', frame=12, damage=500)
        opposing = attack('opposing', 'p2', code='OPPOSING', frame=13)
        listed = []
        for code, text in self.CARD_TEXTS.items():
            card = attack(code.lower(), 'p1', code=code, frame=10, damage=400)
            card['text'] = text
            listed.append(card)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['list'] = listed
        state['players']['p2']['zones']['battle'] = [opposing]
        release = ruleset(source, opposing, *listed)
        release['cards']['UNC-AT-037']['effect_definition'] = build_effect_draft(
            'UNC-AT-037', NIGHTMARE_JETE_TEXT,
        )
        engine = AutomaticGameEngine.initialize(state, release, seed='nightmare-jete-spenders')
        engine.state['phase'] = 'battle'
        engine.change_counter('p1', 'hidden_bond', 2)
        engine.engine_state['battle'] = {
            'p1': {'card': copy.deepcopy(source), 'instance_id': source['instance_id']},
            'p2': {'card': copy.deepcopy(opposing), 'instance_id': opposing['instance_id']},
            'result': {'p1': 'hit', 'p2': 'countered'},
        }
        engine._fire('hit', {
            'controller': 'p1', 'source_card_instance_id': source['instance_id'],
            'source_card': source, 'opponent_card': opposing,
            'result': 'hit', 'source_battle_card_only': True,
        })
        # 브레이크 여부를 먼저 묻는다. 브레이크하지 않으면 은연 소모 기술 중 은연으로 쓸 수 있는 것만 제시한다.
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'effect_branch')
        engine._submit_decision('p1', decision['id'], ['keep'])
        engine._continue()
        engine._open_catch_or_cleanup()

        offered = {
            action['payload']['card_instance_id']
            for action in engine.legal_actions('p1')
            if action['type'] == 'play_catch_card'
        }
        self.assertEqual(offered, {'st6-008', 'st6-005'})


class SacredCircleListFollowupTests(SimpleTestCase):
    """세이크리드 서클 ②(팔라딘): 세이크리드 서클만 2콤보로 내고 리스트의 성녀·팔라딘
    기술을 3콤보로 이을 수 있다(Q&A 643). 패에 3콤보 기술이 없다는 이유로 콤보를 건너뛰었다."""

    def test_list_saintess_technique_follows_sacred_circle_in_combo(self):
        from .game.drafts import build_effect_draft

        source = attack('sacred-source', 'p1', frame=5, hit='콤보')
        circle = attack('sacred-circle', 'p1', code='DFR-AT-026', frame=6, damage=500)
        listed = attack('sacred-list-saintess', 'p1', frame=7, damage=500)
        listed['text'] = '①[[state:saintess]]: 테스트'
        plain = attack('sacred-list-plain', 'p1', frame=7, damage=500)
        opposing = attack('sacred-opposing', 'p2', frame=9)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['hand'] = [circle]
        state['players']['p1']['zones']['list'] = [listed, plain]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(source, circle, listed, plain, opposing)
        rules['cards']['DFR-AT-026']['effect_definition'] = build_effect_draft(
            'DFR-AT-026',
            '②[[state:paladin]]: 사용 후, 이번 턴 리스트에서 '
            '[[state:paladin]] 혹은 [[state:saintess]] 효과가 있는 '
            '기술을 1장 사용할 수 있다.',
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='sacred-followup')
        engine.state['phase'] = 'battle'
        engine.set_passive('p1', 'paladin', value=True)
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'sacred-source', 'card': source},
            'p2': {'instance_id': 'sacred-opposing', 'card': opposing},
        }

        self.assertTrue(engine._combo_has_legal_initial_pair('p1', source='sacred-source'))
        engine.grant_combo('p1', source='sacred-source')
        pairs = [
            action['payload']['card_instance_ids']
            for action in engine._combo_actions('p1', engine.engine_state['combo'])
            if action['type'] == 'play_combo_pair'
        ]
        self.assertEqual(pairs, [['sacred-circle', 'sacred-list-saintess']])

        engine.set_passive('p1', 'paladin', value=False)
        self.assertFalse(engine._combo_has_legal_initial_pair('p1', source='sacred-source'))


class SpecialDodgeBattleResultTests(SimpleTestCase):
    """해넘이(공격 특수 판정 회피)로 커팅을 회피하면 결과는 카운터지만 "회피했다면"을 만족한다.
    푸른 연꽃 캐치의 데미지+300·패 회수가 일어나지 않던 문제."""

    def test_attack_special_dodge_counts_as_dodge_for_battle_result(self):
        dodger = attack('sunset', 'p1', frame=12, special='8속도 이하 상·중·하단 회피')
        opposing = attack('cutting', 'p2', frame=5)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [dodger]
        state['players']['p2']['zones']['battle'] = [opposing]
        engine = AutomaticGameEngine.initialize(state, ruleset(dodger, opposing), seed='special-dodge')
        engine.state['phase'] = 'battle'
        engine.engine_state['ready_cards'] = {'p1': 'sunset', 'p2': 'cutting'}
        engine.engine_state['pipeline'] = {'kind': 'battle', 'stage': 'start'}
        engine._continue()

        judged = next(e for e in engine.events if e['type'] == 'battle_judged')
        self.assertEqual(judged['payload']['result']['p1'], 'counter')
        condition = {
            'op': 'battle_result', 'player': {'controller': True},
            'results': ['guard', 'dodge'], 'opponent_where': {'type_contains': '공격'},
        }
        from .game.effects import condition_matches
        self.assertTrue(condition_matches(condition, engine.state, {'controller': 'p1'}))
        self.assertFalse(condition_matches(condition, engine.state, {'controller': 'p2'}))


class MatudeOpeningSpeedHiddenBondTests(SimpleTestCase):
    """매튜드: 세츠메이 킥(8)으로 시동해 2콤보를 10속도로 이으면 사용 후 은연 +1이 된다.
    함께 내는 3콤보 아리나 바트망은 그 은연으로 12속도를 쓸 수 있어야 하는데, 함께 제시할 때
    시동 기술 속도를 지우고 콤보 규칙 조건도 실제 카운터로만 봐서 12속도가 빠졌다."""

    def test_two_speed_link_from_opener_previews_hidden_bond_for_third_card(self):
        passive = {
            'instance_id': 'p1-matude', 'kind': 'card', 'owner': 'p1',
            'code': 'ST6-PS1', 'name': '매튜드', 'type': '특성', 'face_up': True,
        }
        opener = attack('setsume-kick', 'p1', frame=8, hit='콤보')
        second = attack('fouette', 'p1', frame=10)
        third = attack('arina', 'p1', frame=11)
        opposing = attack('arina-opposing', 'p2', frame=11)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['passive'] = [passive]
        state['players']['p1']['zones']['battle'] = [opener]
        state['players']['p1']['zones']['hand'] = [second, third]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(opener, second, third, opposing)
        rules['cards']['ST6-PS1'] = {
            'code': 'ST6-PS1', 'name': '매튜드', 'type': '특성',
            'effect_definition': {'abilities': [{
                'id': 'st6-ps1-grace-gain', 'kind': 'effect', 'mode': 'mandatory',
                'timing': 'after_use', 'visibility': 'public',
                'active_zones': ['passive'], 'trigger': {'event': 'after_use'},
                'condition': {'op': 'all', 'conditions': [
                    {'op': 'equals', 'left': 'context.event_controller', 'right': {'controller': True}},
                    {'op': 'equals', 'left': 'context.combo', 'right': True},
                    {'op': 'equals', 'left': 'context.combo_speed', 'right': {
                        'op': 'add', 'values': [{'path': 'context.combo_previous_speed'}, 2],
                    }},
                ]},
                'effects': [{
                    'op': 'change_counter', 'player': {'controller': True},
                    'counter': 'hidden_bond', 'amount': 1, 'min': 0, 'max': 3,
                }],
            }, {
                'id': 'st6-ps1-grace-preview', 'kind': 'function', 'mode': 'continuous',
                'timing': 'function', 'visibility': 'public', 'active_zones': ['passive'],
                'effects': [{
                    'op': 'modify_combo', 'player': {'controller': True},
                    'max_speed_delta': 2,
                    'counter_on_speed_delta': {
                        'counter': 'hidden_bond', 'delta': 2, 'amount': 1, 'max': 3,
                    },
                    'duration': 'continuous',
                }],
            }]},
        }
        rules['cards']['ARINA']['effect_definition'] = {
            'abilities': [],
            'combo_rules': [{
                'speed_options': [10, 12],
                'condition': {
                    'op': 'counter_at_least', 'player': {'controller': True},
                    'counter': 'hidden_bond', 'value': 1,
                },
            }],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='matude-opening')
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'setsume-kick', 'card': opener},
            'p2': {'instance_id': 'arina-opposing', 'card': opposing},
        }
        engine.grant_combo('p1', source='setsume-kick')

        pairs = [
            action['payload']['combo_speeds']
            for action in engine._combo_actions('p1', engine.engine_state['combo'])
            if action['type'] == 'play_combo_pair'
            and action['payload']['card_instance_ids'] == ['fouette', 'arina']
        ]
        self.assertIn([10, 12], pairs)
        # 실제 은연은 아직 없다. 미리보기가 상태를 바꾸지 않는다.
        self.assertFalse(
            (engine.state['players']['p1']['passive_state'].get('hidden_bond') or {}).get('count')
        )


class ComboProposalShortcutTests(SimpleTestCase):
    """리타 대전에서 콤보 명령 하나가 수십 초 걸려 접속이 끊겼다. 콤보 제시를 빨리 끝내는
    지름길(첫 조합에서 멈춤, 첫 카드별로 조합 하나만 찾기, 고른 첫 카드만 보기)이 전체 조합을
    만든 뒤 걸러 낸 결과와 같아야 한다."""

    def build(self):
        source = attack('shortcut-source', 'p1', frame=5, hit='콤보')
        hand = [
            attack('shortcut-a', 'p1', frame=6),
            attack('shortcut-b', 'p1', frame=7),
            attack('shortcut-c', 'p1', frame=8),
        ]
        opposing = attack('shortcut-opposing', 'p2', frame=9)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['hand'] = hand
        state['players']['p2']['zones']['battle'] = [opposing]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(source, *hand, opposing), seed='combo-shortcut',
        )
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'shortcut-source', 'card': source},
            'p2': {'instance_id': 'shortcut-opposing', 'card': opposing},
        }
        engine.grant_combo('p1', source='shortcut-source')
        return engine

    @staticmethod
    def first_key(payload):
        return (
            payload['card_instance_ids'][0], payload['combo_speeds'][0],
            bool((payload.get('ignore_damage_penalty') or [False])[0]),
            bool((payload.get('ignore_speed') or [False])[0]),
        )

    def test_shortcuts_match_full_enumeration(self):
        engine = self.build()
        combo = engine.engine_state['combo']
        pairs = [
            action['payload'] for action in engine._combo_actions('p1', combo)
            if action['type'] == 'play_combo_pair'
        ]
        self.assertGreater(len({self.first_key(p) for p in pairs}), 1)

        found = engine._combo_actions('p1', combo, first_pair_only=True)
        self.assertEqual(len(found), 1)
        self.assertIn(found[0]['payload'], pairs)
        self.assertTrue(engine._combo_has_legal_initial_pair('p1', source='shortcut-source'))

        expected_firsts = []
        for payload in pairs:
            key = self.first_key(payload)
            if key not in expected_firsts:
                expected_firsts.append(key)
        staged = [
            action['payload'] for action in engine._combo_actions('p1', combo, staged=True)
        ]
        self.assertEqual(
            [
                (p['card_instance_id'], p['combo_speed'], p['ignore_damage_penalty'], p['ignore_speed'])
                for p in staged
            ],
            expected_firsts,
        )

        selected = staged[0]
        combo['initial_selection'] = {
            'card_instance_id': selected['card_instance_id'],
            'combo_speed': selected['combo_speed'],
            'ignore_damage_penalty': selected['ignore_damage_penalty'],
            'ignore_speed': selected['ignore_speed'],
        }
        followups = [
            (action['payload']['card_instance_id'], action['payload']['choice_speed'])
            for action in engine._combo_actions('p1', combo, staged=True)
            if action['type'] == 'select_combo_followup'
        ]
        self.assertEqual(followups, [
            (p['card_instance_ids'][1], p['combo_speeds'][1])
            for p in pairs if self.first_key(p) == expected_firsts[0]
        ])
        self.assertTrue(followups)

    def test_existence_check_keeps_action_presence(self):
        engine = self.build()
        full = engine.legal_actions('p1')
        quick = engine.legal_actions('p1', exists_only=True)
        self.assertEqual(bool(full), bool(quick))
        self.assertEqual(
            {action['type'] for action in full} - {'select_combo_first'},
            {action['type'] for action in quick} - {'play_combo_pair'},
        )


class LazyComboFirstCardTests(SimpleTestCase):
    """이어질 카드를 확인하려면 첫 카드 처리를 시뮬레이션해야 하는 경우(뒤 카드에 사용 조건이
    있음) 첫 카드 목록은 시뮬레이션 없이 제시하고, 첫 카드를 고를 때 그 한 장만 확인한다."""

    def build(self, *, follower_allowed):
        """첫 카드는 사용 후 상태를 얻는다. follower_allowed면 그 상태가 뒤 카드의 사용 조건이다."""
        source = attack('lazy-source', 'p1', frame=5, hit='콤보')
        first = attack('lazy-first', 'p1', frame=6)
        follower = attack('lazy-follower', 'p1', frame=7)
        opposing = attack('lazy-opposing', 'p2', frame=9)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['hand'] = [first, follower]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(source, first, follower, opposing)
        rules['cards']['LAZY-FIRST']['effect_definition'] = {
            'schema_version': 1,
            'abilities': [{
                'id': 'lazy-first-after-use', 'kind': 'effect',
                'mode': 'mandatory', 'timing': 'after_use',
                'visibility': 'public',
                'trigger': {'event': 'after_use'},
                'effects': [{
                    'op': 'gain_state', 'player': {'controller': True},
                    'state': 'lazy_ready' if follower_allowed else 'lazy_other',
                }],
            }],
        }
        rules['cards']['LAZY-FOLLOWER']['effect_definition'] = {
            'schema_version': 1, 'abilities': [],
            'play_condition': {
                'op': 'has_state', 'player': {'controller': True}, 'state': 'lazy_ready',
            },
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='lazy-combo')
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'lazy-source', 'card': source},
            'p2': {'instance_id': 'lazy-opposing', 'card': opposing},
        }
        engine.engine_state['step'] = 'combo'
        engine.engine_state['pipeline'] = None
        engine.engine_state['combo'] = {
            'owner': 'p1', 'source': 'lazy-source', 'special': False,
            'used': [], 'next_penalty': 100, 'proposal_submitted': False,
        }
        return engine

    def first_choices(self, engine):
        return [
            action for action in engine.legal_actions('p1')
            if action['type'] == 'select_combo_first'
        ]

    def test_first_card_is_listed_without_simulation(self):
        engine = self.build(follower_allowed=False)
        calls = []
        original = engine._simulate_combo_first_card

        def counted(*args, **kwargs):
            calls.append(args)
            return original(*args, **kwargs)

        engine._simulate_combo_first_card = counted
        choices = self.first_choices(engine)
        self.assertEqual(
            [action['payload']['card_instance_id'] for action in choices], ['lazy-first'],
        )
        self.assertEqual(calls, [])

    def test_dead_first_card_is_rejected_and_removed(self):
        engine = self.build(follower_allowed=False)
        choice = self.first_choices(engine)[0]
        engine.submit_action('p1', choice['action_id'], {})
        combo = engine.engine_state.get('combo') or {}
        self.assertFalse(combo.get('initial_selection'))
        self.assertIn('combo_first_unavailable', [event['type'] for event in engine.events])
        self.assertNotIn(
            'select_combo_first',
            [action['type'] for action in engine.legal_actions('p1')],
        )

    def test_live_first_card_offers_followups(self):
        engine = self.build(follower_allowed=True)
        choice = self.first_choices(engine)[0]
        engine.submit_action('p1', choice['action_id'], {})
        self.assertEqual(
            engine.engine_state['combo']['initial_selection']['card_instance_id'], 'lazy-first',
        )
        followups = [
            action['payload']['card_instance_id'] for action in engine.legal_actions('p1')
            if action['type'] == 'select_combo_followup'
        ]
        self.assertEqual(followups, ['lazy-follower'])


class ListComboGrantBreakScopeTests(SimpleTestCase):
    """시프 기믹: 「리스트에 있는 기술 1장을 콤보에 사용할 수 있다. 그 경우 해당 기술을
    브레이크한다」. 허가가 남아 있어도 패에서 쓴 기술은 브레이크하지 않는다."""

    def build(self):
        source = attack('thief-source', 'p1', frame=9, hit='콤보')
        hand_card = attack('thief-hand', 'p1', frame=10)
        list_card = attack('thief-list', 'p1', frame=11)
        opposing = attack('thief-opposing', 'p2', frame=9)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['hand'] = [hand_card]
        state['players']['p1']['zones']['list'] = [list_card]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(source, hand_card, list_card, opposing)
        engine = AutomaticGameEngine.initialize(state, rules, seed='thief-break-scope')
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'thief-source', 'card': source},
            'p2': {'instance_id': 'thief-opposing', 'card': opposing},
        }
        engine.add_modifier({
            'op': 'modify_combo', 'controller': 'p1', 'player': 'p1',
            'allow_zones': ['list'], 'break_after_use': True,
            'usage_key': 'st4-005-list-combo', 'usage_key_source_scoped': True,
            'usage_scope': 'battle', 'max_uses': 1, 'duration': 'battle',
            'source': 'thief-source',
        })
        engine.engine_state['step'] = 'combo'
        engine.engine_state['pipeline'] = None
        engine.engine_state['combo'] = {
            'owner': 'p1', 'source': 'thief-source', 'special': False,
            'used': [], 'next_penalty': 100, 'last_speed': 9,
            'proposal_submitted': False,
        }
        return engine

    def use(self, engine, instance_id, speed):
        engine._start_combo_card('p1', [instance_id], [speed], [False], [])
        engine._continue()
        return engine._find_location(instance_id)[1]

    def test_hand_technique_is_not_broken(self):
        engine = self.build()
        self.assertNotEqual(self.use(engine, 'thief-hand', 10), 'break')
        self.assertNotIn('combo_rule_after_use', [
            (event.get('payload') or {}).get('reason')
            for event in engine.events if event.get('type') == 'card_broken'
        ])

    def test_list_technique_is_broken(self):
        engine = self.build()
        self.assertEqual(self.use(engine, 'thief-list', 11), 'break')


class SimultaneousEffectCatchPriorityTests(SimpleTestCase):
    """Q&A 641: 서로 효과로 캐치 권한을 얻으면 우선권이 있는 쪽이 먼저 캐치한다.
    권한이 생긴 순서(호러블 킨드레드의 체력 지불 뒤 피의 잔향 선택 등)와 관계없다."""

    def build(self, priority):
        p1_battle = attack('prio-p1-battle', 'p1', frame=5)
        p2_battle = attack('prio-p2-battle', 'p2', frame=5)
        p1_hand = attack('prio-p1-hand', 'p1', frame=6)
        p2_lumen = attack('prio-p2-lumen', 'p2', frame=6)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['priority_player'] = priority
        state['players']['p1']['zones']['battle'] = [p1_battle]
        state['players']['p2']['zones']['battle'] = [p2_battle]
        state['players']['p1']['zones']['hand'] = [p1_hand]
        state['players']['p2']['zones']['lumen'] = [p2_lumen]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(p1_battle, p2_battle, p1_hand, p2_lumen), seed='catch-priority',
        )
        engine.state['phase'] = 'battle'
        engine.state['priority_player'] = priority
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'prio-p1-battle', 'card': p1_battle},
            'p2': {'instance_id': 'prio-p2-battle', 'card': p2_battle},
        }
        engine.engine_state['pipeline'] = None
        # 우선권이 없는 p2(니야아앙)의 권한이 먼저 생겼다.
        engine.engine_state['granted_catches'] = [
            {'owner': 'p2', 'where': {}, 'allow_zones': ['lumen'], 'max_speed': 8,
             'source': 'prio-p2-battle', 'damage_bonus': 0},
            {'owner': 'p1', 'where': {}, 'allow_zones': ['hand'], 'max_speed': 8,
             'source': 'prio-p1-battle', 'damage_bonus': 200},
        ]
        engine._open_catch_or_cleanup()
        return engine

    def test_priority_player_catches_first(self):
        engine = self.build('p1')
        self.assertEqual(engine.engine_state['catch']['owner'], 'p1')
        self.assertEqual(
            [item['owner'] for item in engine.engine_state['catch_queue']], ['p2'],
        )

    def test_other_priority_keeps_its_order(self):
        engine = self.build('p2')
        self.assertEqual(engine.engine_state['catch']['owner'], 'p2')

    def test_catch_damage_bonus_is_kept_for_display_until_battle_ends(self):
        engine = self.build('p1')
        engine._play_catch('p1', 'prio-p1-hand')
        self.assertEqual(
            engine.engine_state.get('catch_damage_bonus'), {'prio-p1-hand': 200},
        )


class SpeedLimitedDodgeUsesModifiedSpeedTests(SimpleTestCase):
    """신출귀몰 「<10속도 이하> 기술만 회피한다」는 판정 때의 속도(FP 제외)를 본다.

    페인 프리즌(13속도)이 판정 전 효과로 8 빨라져 5속도가 되면 회피할 수 있다.
    회피 여부가 결과를 가르도록 회피하는 쪽을 12속도로 둔다.
    """

    DODGE_LIMIT = {
        'id': 'shin-function', 'kind': 'function', 'mode': 'continuous',
        'timing': 'function', 'visibility': 'public',
        'effects': [{
            'op': 'prevent', 'kind': 'dodge', 'player': {'controller': True},
            'duration': 'continuous',
            'condition': {
                'op': 'gt', 'left': 'context.opponent_card.frame', 'right': 10,
            },
        }],
    }
    FASTER = {
        'id': 'prison-faster', 'kind': 'effect', 'mode': 'mandatory',
        'timing': 'before_judgment', 'visibility': 'public',
        'trigger': {'event': 'before_judgment'},
        'effects': [{
            'op': 'modify_stat', 'player': {'controller': True},
            'stat': 'frame', 'amount': -8, 'duration': 'battle',
        }],
    }

    def faster_by(self, amount):
        ability = copy.deepcopy(self.FASTER)
        ability['effects'][0]['amount'] = -amount
        return ability

    def judge(self, *, faster, prison_fp=0):
        shin = attack('shin', 'p1', frame=12, position='하단', special='하단 회피')
        prison = attack('prison', 'p2', frame=13, position='하단')
        rules = ruleset(shin, prison)
        rules['cards']['SHIN']['effect_definition'] = {'abilities': [self.DODGE_LIMIT]}
        rules['cards']['PRISON']['effect_definition'] = {
            'abilities': [self.faster_by(faster)],
        }
        engine = AutomaticGameEngine.initialize(
            base_state([shin], [prison], p2_fp=prison_fp), rules,
            seed=f'shin-{faster}-{prison_fp}',
            run_startup=False,
        )
        act = lambda role, kind: engine.submit_action(role, next(
            a for a in engine.legal_actions(role) if a['type'] == kind)['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card'); act('p2', 'ready_card')
        return next(
            e for e in engine.events if e['type'] == 'battle_judged'
        )['payload']['result']

    def test_dodges_technique_made_faster_below_limit(self):
        # 13 → 5속도: 10속도 이하이므로 회피한다(공격끼리의 회피는 카운터).
        self.assertEqual(self.judge(faster=8), {'p1': 'counter', 'p2': 'countered'})

    def test_still_above_limit_after_effect_is_not_dodged(self):
        # 13 → 11속도: 여전히 10속도를 넘으므로 회피하지 못하고 빠른 쪽이 카운터한다.
        self.assertEqual(self.judge(faster=2), {'p1': 'countered', 'p2': 'counter'})

    def test_fp_speed_up_is_not_counted_for_dodge_limit(self):
        # 13 → 11속도(효과), FP 3으로 판정 속도는 8이지만 회피 제한은 FP를 빼고 11로 본다.
        self.assertEqual(
            self.judge(faster=2, prison_fp=3), {'p1': 'countered', 'p2': 'counter'},
        )



class JuteCatchComboCounterWaiverTests(SimpleTestCase):
    """Q&A 131: 나이트메어 주테를 브레이크하고 캐치한 배드 캐쳐는 모든 효과에서 은연을 소모하지 않는다.

    사용 후(②)뿐 아니라 캐치 처리 뒤 콤보 타임에 유발되는 「1콤보라면 은연 1개를 소모」(①)도
    면제한다.
    """

    def run_catch(self, *, exempt):
        jute = attack('jute', 'p1', code='UNC-AT-037', frame=12)
        catcher = attack('catcher', 'p1', code='ST6-005', frame=9, damage=600, hit='콤보')
        spend = {
            'op': 'change_counter', 'player': {'controller': True},
            'counter': 'hidden_bond', 'amount': -1, 'min': 0,
        }
        release = ruleset(jute, catcher)
        release['cards']['ST6-005']['effect_definition'] = {
            'schema_version': 1,
            'abilities': [
                {
                    'id': 'catcher-combo-spend', 'kind': 'effect', 'mode': 'mandatory',
                    'timing': 'combo', 'trigger': {'event': 'combo'},
                    'condition': {
                        'op': 'equals', 'left': 'context.combo_judgment', 'right': True,
                    },
                    'effects': [dict(spend)],
                },
                {
                    'id': 'catcher-after-use-spend', 'kind': 'effect', 'mode': 'mandatory',
                    'timing': 'after_use', 'trigger': {'event': 'after_use'},
                    'effects': [dict(spend)],
                },
            ],
        }
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [jute]
        state['players']['p1']['zones']['list'] = [catcher]
        state['players']['p1']['passive_state']['hidden_bond'] = {'count': 2, 'label': '은연'}
        engine = AutomaticGameEngine.initialize(state, release, seed=f'jute-combo:{exempt}')
        engine.state['phase'] = 'battle'
        engine.engine_state['catch'] = {
            'owner': 'p1', 'source': 'jute', 'allow_zones': ['list'],
            'where': {'is_technique': True},
            'counter_exemption_on_source_break': {'counter': 'hidden_bond'},
        }
        engine.engine_state['step'] = 'catch'
        action = next(
            a for a in engine.legal_actions('p1')
            if a.get('type') == 'play_catch_card'
            and (
                (a.get('payload') or {}).get('source_break_counter_exemption') == 'hidden_bond'
            ) == exempt
        )
        engine.submit_action('p1', action['action_id'], command_id='catch')
        for _ in range(6):
            decision = engine.engine_state.get('pending_decision')
            if not decision:
                break
            options = [str(item.get('id')) for item in decision.get('options') or []]
            engine._submit_decision('p1', decision.get('id'), options[-1:])
            engine._continue()
        return engine

    def test_combo_effect_spend_is_waived_after_source_break(self):
        engine = self.run_catch(exempt=True)
        # 캐치한 콤보 기술의 1콤보 처리(콤보 시)까지 진행한 뒤 배틀이 끝난다.
        self.assertTrue(any(e['type'] == 'combo_ended' for e in engine.events))
        self.assertEqual(
            engine.state['players']['p1']['passive_state']['hidden_bond']['count'], 2,
        )
        self.assertEqual(
            sum(e['type'] == 'counter_spend_waived' for e in engine.events), 2,
        )

    def test_waiver_is_cleared_when_the_battle_ends(self):
        engine = self.run_catch(exempt=True)
        self.assertEqual(engine.state.get('phase'), 'get')
        self.assertNotIn('counter_spend_exemptions', engine.engine_state)

    def test_paid_catch_still_spends(self):
        engine = self.run_catch(exempt=False)
        self.assertFalse(any(e['type'] == 'counter_spend_waived' for e in engine.events))
        self.assertNotIn('counter_spend_exemptions', engine.engine_state)


class DefenseOverConditionTests(SimpleTestCase):
    """디펜스 오버(운영 결정 2026-12-04, Q-AUTO-031).

    1. 양 플레이어가 모두 수비 기술을 냈다.
    2. 레디한 수비 기술의 효과가 발동하지 않았다.
    3. FP 보정(배틀 속도에 쓴 FP)을 제외한 방법으로 FP나 체력이 변하지 않았다.

    긴 대전에서는 서버가 명령 사이에 오래된 이벤트를 보관함으로 옮기므로 이벤트
    총수가 아니라 배틀마다 기록한 플래그로 판정한다.
    """

    def make_engine(self):
        p1 = defense('p1-standing', 'p1')
        p2 = defense('p2-down', 'p2')
        state = base_state([p1], [p2])
        engine = AutomaticGameEngine.initialize(state, ruleset(p1, p2), seed='defense-over', run_startup=False)
        return engine, p1, p2

    def battle(self, engine, p1, p2, *, archive=False, activity=None):
        engine.engine_state['battle'] = {
            'p1': {'card': p1, 'instance_id': p1['instance_id']},
            'p2': {'card': p2, 'instance_id': p2['instance_id']},
            'defense_over_activity': False,
        }
        if activity:
            activity(engine)
        if archive:
            # 배틀 도중 다음 명령에서 엔진을 다시 만들 때 앞쪽 이벤트가 빠진 상태
            engine = AutomaticGameEngine(
                engine.state, engine.ruleset, events=engine.events[-1:], seed='defense-over',
            )
        return engine._record_defense_over(engine.engine_state['battle']), engine

    def third_battle(self, activity):
        engine, p1, p2 = self.make_engine()
        self.battle(engine, p1, p2)
        self.battle(engine, p1, p2)
        return self.battle(engine, p1, p2, activity=activity)[0]

    def test_archive_during_quiet_battles_still_counts_to_defense_over(self):
        engine, p1, p2 = self.make_engine()
        # 앞선 턴의 기록. 보관함으로 옮겨지면 이벤트 총수가 줄어든다.
        for event_type in ('effect_resolved', 'fp_changed', 'damage_dealt'):
            engine.emit(event_type, 'p1', {'amount': 1})
        results = []
        for _ in range(3):
            result, engine = self.battle(engine, p1, p2, archive=True)
            results.append(result)
        self.assertEqual(results, [False, False, True])

    def test_readied_defense_effect_resets(self):
        self.assertFalse(self.third_battle(lambda e: e.emit(
            'effect_resolved', 'p1', {'card_instance_id': 'p1-standing'})))

    def test_other_card_effect_without_fp_or_hp_change_does_not_reset(self):
        # 세션 1372: 루멘 존의 R ARM: 파워 건틀릿이 매 배틀 발동했다.
        self.assertTrue(self.third_battle(lambda e: e.emit(
            'effect_resolved', 'p2', {'card_instance_id': 'p2-power-gauntlet'})))

    def test_fp_spent_on_battle_speed_does_not_reset(self):
        def spend(engine):
            engine.state['players']['p2']['fp'] = 5
            engine.set_fp('p2', 0, source='battle_speed')
        self.assertTrue(self.third_battle(spend))

    def test_fp_change_by_effect_resets(self):
        self.assertFalse(self.third_battle(
            lambda e: e.change_fp('p1', 1, source='effect')))

    def test_hp_change_resets(self):
        self.assertFalse(self.third_battle(
            lambda e: e.change_hp('p1', -200, source='effect')))

    def test_real_defense_battle_records_quiet_battle(self):
        engine, p1, p2 = self.make_engine()
        act = lambda role, kind: engine.submit_action(role, next(
            a for a in engine.legal_actions(role) if a['type'] == kind)['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card'); act('p2', 'ready_card')
        self.assertTrue(any(e['type'] == 'battle_judged' for e in engine.events))
        self.assertEqual(engine.engine_state['defense_over_count'], 1)


class MutualHitOpponentHitTests(SimpleTestCase):
    """동시히트에서도 상대의 공격이 히트했으므로 "상대 히트 시"가 유발된다.

    Q&A 697: 잼 데이 ③(상대 회피/방어/히트/카운터 시 세트된 카드를 리스트로 보내고
    이번 배틀 페이즈 동안 패로 가져올 수 없다)은 동시 히트에도 적용된다. 이전에는
    동시히트에서 ③이 유발되지 않아 세트된 CMYK 기술이 배틀 종료 시 패로 돌아왔다.
    """

    JAM_DAY_TEXT = (
        '①루멘 페이즈 시, 패의 <[[character:cmyk]]> 기술을 3장까지 '
        '배틀 존에 뒷면으로 배치할 수 있다. 레디한 기술의 사용 시, '
        '배치한 카드를 공개하고 레디한 기술에 세트한다.\n'
        '그 경우, 세트된 기술은 배틀 페이즈 종료 시 패로 가져온다.\n'
        '②<8속도 이상 [[character:cmyk]]>기술의 판정 전, 3장이 '
        '세트되어 있다면 히트 및 카운터 판정을 <콤보>로 변경한다.\n'
        '그 경우, 세트된 기술만 콤보에 사용할 수 있다.\n'
        '③상대 회피/방어/히트/카운터 시, 세트된 카드를 리스트로 '
        '보내고 이번 배틀 페이즈 동안 패로 가져올 수 없다.'
    )

    def act(self, engine, role, action_type, card_id=None):
        action = next(
            item for item in engine.legal_actions(role)
            if item['type'] == action_type
            and (card_id is None or (item.get('payload') or {}).get('card_instance_id') == card_id)
        )
        engine.submit_action(role, action['action_id'], {}, command_id=f'cmd-{len(engine.events)}')

    def decide(self, engine, role, selected):
        decision = engine.engine_state['pending_decision']
        action = next(
            item for item in engine.legal_actions(role) if item['type'] == 'submit_decision'
        )
        engine.submit_action(role, action['action_id'], {
            'selected': engine._decision_public_ids(decision, selected),
        }, command_id=f'cmd-{len(engine.events)}')

    def play(self, opponent_frame):
        from .game.drafts import build_effect_draft

        passive = attack('jam-day', 'p1', code='DFR-PS-001')
        passive['type'] = '패시브'
        host = attack('cmyk-host', 'p1', code='CMYK-HOST', frame=5, damage=300)
        staged = attack('cmyk-staged', 'p1', code='CMYK-STAGED', frame=6, damage=300)
        for card in (host, staged):
            card['character_key'] = 'cmyk'
        foe = attack('foe-attack', 'p2', code='FOE', frame=opponent_frame, damage=300)
        state = base_state([host, staged], [foe])
        state['players']['p1']['zones']['passive'] = [passive]
        release = ruleset(passive, host, staged, foe)
        release['cards']['DFR-PS-001']['effect_definition'] = build_effect_draft(
            'DFR-PS-001', self.JAM_DAY_TEXT, qna_ids=[696, 697],
        )
        engine = AutomaticGameEngine.initialize(state, release, seed='jam-day-mutual-hit')
        self.assertEqual(engine.engine_state['pending_decision']['kind'], 'optional_effect')
        self.decide(engine, 'p1', ['accept'])
        self.decide(engine, 'p1', [staged['instance_id']])
        self.act(engine, 'p1', 'pass_phase')
        self.act(engine, 'p2', 'pass_phase')
        self.assertEqual(engine.state['phase'], 'ready')
        self.act(engine, 'p1', 'ready_card', host['instance_id'])
        self.act(engine, 'p2', 'ready_card', foe['instance_id'])
        judged = next(event for event in engine.events if event['type'] == 'battle_judged')
        return engine, judged['payload']['result'], staged

    def test_mutual_hit_sends_jam_day_set_card_to_list(self):
        engine, result, staged = self.play(opponent_frame=5)

        self.assertEqual(result, {'p1': 'hit', 'p2': 'hit'})
        self.assertIsNone(engine._find_card(staged['instance_id'], owner='p1', zone='hand'))
        self.assertIsNotNone(engine._find_card(staged['instance_id'], owner='p1', zone='list'))

    def test_hit_without_opponent_hit_still_returns_set_card_to_hand(self):
        # 상대보다 빨라 카운터하면 ③이 유발되지 않으므로 ①대로 패로 가져온다.
        engine, result, staged = self.play(opponent_frame=7)

        self.assertEqual(result, {'p1': 'counter', 'p2': 'countered'})
        self.assertIsNotNone(engine._find_card(staged['instance_id'], owner='p1', zone='hand'))

    def test_result_sequence_adds_opponent_hit_for_both_sides_only_on_mutual_hit(self):
        p1 = attack('seq-p1', 'p1')
        p2 = attack('seq-p2', 'p2')
        engine = AutomaticGameEngine.initialize(
            base_state([p1], [p2]), ruleset(p1, p2), seed='mutual-seq', run_startup=False,
        )
        engine.engine_state['battle'] = {
            side: {'card': card, 'instance_id': card['instance_id']}
            for side, card in (('p1', p1), ('p2', p2))
        }
        mutual = engine._result_trigger_sequence({'p1': 'hit', 'p2': 'hit'})
        self.assertEqual(
            sorted(context['controller'] for event, context in mutual if event == 'opponent_hit'),
            ['p1', 'p2'],
        )
        self.assertLess(
            max(index for index, (event, _context) in enumerate(mutual) if event == 'hit'),
            min(index for index, (event, _context) in enumerate(mutual) if event == 'opponent_hit'),
        )
        counter = engine._result_trigger_sequence({'p1': 'counter', 'p2': 'countered'})
        self.assertFalse(any(event == 'opponent_hit' for event, _context in counter))
        clash = engine._result_trigger_sequence({'p1': 'clash', 'p2': 'clash'})
        self.assertFalse(any(event == 'opponent_hit' for event, _context in clash))


class VocalDoublesBassTests(SimpleTestCase):
    """라이징 텐션【보컬】은 사용 중 적용하는 세트 효과 전체의 수치를 2배로 한다.

    제보: 베이스 1장을 세트한 라이징 텐션이 냉기 방출에 히트해 FP가 +7(+6 히트,
    베이스 +1)이 되었다. 베이스는 히트 및 카운터 시 효과이므로 이전에는 "사용 시"
    이벤트에만 걸리던 보컬 배수가 적용되지 않았다. 기대값은 +6 + 2 = +8.
    """

    RISING_TENSION = (
        '①[[token:vocal]](사용 시, 이 기술에 세트된 <[[character:cmyk]]> 기술의 '
        '효과를 적용할 때 그 수치를 2배로 한다.)\n'
        '②판정 전, 이 기술에 세트된 <[[character:cmyk]]> 기술이 3장 이상이라면 '
        '상대는 이 기술을 방어할 수 없고 이 기술은 <12속도>로 고정된다.'
    )
    WALKING_BASS = (
        '①[[token:bass]](<[[character:cmyk]]> 기술에 세트된 경우, 히트 및 카운터 시 '
        '1FP를 얻는다. 이 효과는 중첩되지 않는다.)\n②캐치 시, <5속도>로 사용할 수 있다.'
    )

    def make_engine(self, host_zone):
        from .game.drafts import build_effect_draft

        host = attack('rising', 'p1', code='DFR-AT-009', frame=12, hit='+6', counter='+6')
        bass = attack('walking', 'p1', code='DFR-AT-003', frame=6)
        for card in (host, bass):
            card['character_key'] = 'cmyk'
        bass['attached_to'] = host['instance_id']
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones'][host_zone] = [host]
        state['players']['p1']['zones']['battle' if host_zone != 'battle' else 'list'] = [bass]
        release = ruleset(host, bass)
        release['cards']['DFR-AT-009']['effect_definition'] = build_effect_draft('DFR-AT-009', self.RISING_TENSION)
        release['cards']['DFR-AT-003']['effect_definition'] = build_effect_draft('DFR-AT-003', self.WALKING_BASS)
        return AutomaticGameEngine(state, release, seed='vocal-bass'), host

    def test_bass_hit_fp_is_doubled_while_rising_tension_is_used(self):
        engine, host = self.make_engine('battle')
        engine._fire('hit', {
            'controller': 'p1', 'source_card': host,
            'source_card_instance_id': host['instance_id'], 'source_only_event': True,
        })
        self.assertEqual(engine.state['players']['p1']['fp'], 2)

    def test_host_outside_battle_does_not_double(self):
        engine, host = self.make_engine('list')
        engine._fire('hit', {
            'controller': 'p1', 'source_card': host,
            'source_card_instance_id': host['instance_id'], 'source_only_event': True,
        })
        self.assertEqual(engine.state['players']['p1']['fp'], 1)


class SelfBreakTriggerTests(SimpleTestCase):
    """"이 카드의 브레이크 시"는 자기 자신이 브레이크될 때만 유발된다.

    제보: 상대 키스의 시크릿 타임으로 루멘 존에 니어 커팅이 뒷면으로 있을 때
    자신의 세츠메이 킥이 브레이크되자 서로의 겟 페이즈가 스킵되었다.
    """

    NEAR_CUTTING = (
        '①히트 및 카운터 시, 상대는 패 1장을 무작위로 버린다.\n'
        '②이 카드의 브레이크 시, 이번 턴 서로의 겟 페이즈를 스킵한다.'
    )

    def make_engine(self):
        from .game.drafts import build_effect_draft

        near = attack('near-cutting', 'p2', code='AWL-AT-030', frame=8)
        near['face_up'] = False
        kick = attack('setsumei', 'p1', code='ST1-018', frame=8)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p2']['zones']['lumen'] = [near]
        state['players']['p1']['zones']['battle'] = [kick]
        release = ruleset(near, kick)
        release['cards']['AWL-AT-030']['effect_definition'] = build_effect_draft('AWL-AT-030', self.NEAR_CUTTING)
        return AutomaticGameEngine(state, release, seed='near-cutting')

    def test_other_card_break_does_not_trigger_lumen_near_cutting(self):
        engine = self.make_engine()
        engine.break_card('setsumei', reason='effect')
        self.assertFalse(any((engine.engine_state.get('skip_get') or {}).values()))

    def test_near_cutting_own_break_still_skips_both_get_phases(self):
        engine = self.make_engine()
        engine.break_card('near-cutting', reason='effect')
        self.assertEqual(
            {side for side, skipped in (engine.engine_state.get('skip_get') or {}).items() if skipped},
            {'p1', 'p2'},
        )


class ZephyrCatchTests(SimpleTestCase):
    """서풍의 제피르: 캐치한 8속도 키스 기술의 히트 시에도 발동해 그 기술의 히트를 콤보로 바꾼다.

    제보: 시크릿 타임으로 루멘 존의 8속도 키스 기술을 캐치했을 때 제피르가 발동하지 않았다.
    캐치 컨텍스트에 속도가 없어 "8속도" 조건이 항상 거짓이었고, 판정 변경도 캐치한 기술이
    아니라 레디 기술을 대상으로 했다.
    """

    ZEPHYR = (
        '①<8속도 [[character:kiss]]>기술의 히트 시, 패 1장을 버리고 히트 판정을 <콤보>로 변경한다.\n'
        ' 그 후, 콤보 타임 종료 후 이 [[token:calling_card]]을 사이드 덱으로 보낸다.'
    )

    def make_engine(self, frame):
        from .game.drafts import build_effect_draft

        zephyr = attack('zephyr', 'p1', code='LMI-AT-024')
        zephyr['type'] = '특수'
        caught = attack('kiss-eight', 'p1', code='KISS-8', frame=frame, damage=300, hit='2')
        caught['character_key'] = 'kiss'
        fodder = attack('fodder', 'p1', code='FODDER', frame=3)
        state = base_state([fodder], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['lumen'] = [zephyr, caught]
        release = ruleset(zephyr, caught, fodder)
        release['cards']['LMI-AT-024']['effect_definition'] = build_effect_draft('LMI-AT-024', self.ZEPHYR)
        engine = AutomaticGameEngine(state, release, seed='zephyr-catch')
        engine.engine_state.update({
            'step': 'catch',
            'catch': {'owner': 'p1', 'source': 'secret-time', 'allow_zones': ['lumen'], 'max_speed': 8},
        })
        return engine

    def resolve(self, engine):
        engine._play_catch('p1', 'kiss-eight')
        engine._continue()
        for _ in range(10):
            decision = engine.engine_state.get('pending_decision') or {}
            if decision.get('owner') != 'p1':
                break
            options = [option['id'] for option in decision.get('options') or []]
            pick = 'fodder' if 'fodder' in options else ('accept' if 'accept' in options else options[0])
            action = next(item for item in engine.legal_actions('p1') if item['type'] == 'submit_decision')
            engine.submit_action('p1', action['action_id'], {
                'selected': engine._decision_public_ids(decision, [pick]),
            })

    def test_caught_eight_speed_kiss_hit_becomes_combo(self):
        engine = self.make_engine(frame=8)
        self.resolve(engine)
        self.assertTrue(any(
            event['type'] == 'effect_resolved' and event['payload'].get('ability_id') == 'lmi-at-024-n1'
            for event in engine.events
        ))
        self.assertIsNotNone(engine._find_card('fodder', owner='p1', zone='list'))
        self.assertTrue(any(
            event['type'] == 'judgment_modified'
            and event['payload'].get('card_instance_id') == 'kiss-eight'
            and event['payload'].get('after') == '콤보'
            for event in engine.events
        ))

    def test_caught_seven_speed_kiss_does_not_trigger(self):
        engine = self.make_engine(frame=7)
        self.resolve(engine)
        self.assertFalse(any(
            event['type'] == 'effect_resolved' and event['payload'].get('ability_id') == 'lmi-at-024-n1'
            for event in engine.events
        ))


class CatchComboTriggersBeforePairCheckTests(SimpleTestCase):
    """캐치한 기술의 히트 판정이 콤보면 "콤보 시" 효과를 먼저 해결한 뒤 첫 2장 조합을 본다.

    제보(세션 1671): 블레이드 오브 상투스를 캐치해 팔라딘 효과로 콤보로 바꿨는데, 손패만으로는
    2·3콤보 조합이 없다며 콤보가 건너뛰어졌고 레기온 「팔라딘」의 리스트 획득(콤보 시)은 그 뒤에
    해결되었다. 리스트에서 더스트 스윕을 가져오면 이을 수 있었다.
    """

    ACQUIRE = {
        'schema_version': 1, 'reviewed': True,
        'abilities': [{
            'id': 'review-combo-acquire', 'kind': 'effect', 'mode': 'mandatory',
            'timing': 'combo', 'visibility': 'public', 'active_zones': ['passive'],
            'trigger': {'event': 'combo'},
            'condition': {'op': 'equals', 'left': 'context.controller', 'right': {'controller': True}},
            'effects': [{
                'op': 'request_choice', 'player': {'controller': True},
                'prompt': '리스트에서 획득할 기술 1장을 선택하세요.',
                'selector': {
                    'kind': 'card', 'player': {'controller': True}, 'zones': ['list'],
                    'min': 1, 'max': 1, 'where': {'is_technique': True},
                    'as_operation': 'move_card', 'to_zone': 'hand',
                },
                'selection_key': 'review_combo_acquire', 'default': [],
                'then': [{'op': 'move_card', 'selection_key': 'review_combo_acquire', 'to_zone': 'hand'}],
            }],
        }],
    }

    def make_engine(self, *, with_acquire):
        caught = attack('caught', 'p1', code='CAUGHT', frame=5, damage=300, hit='콤보')
        single = attack('single', 'p1', code='SINGLE', frame=9, damage=300)
        linker = attack('linker', 'p1', code='LINKER', frame=10, damage=300)
        passive = attack('acquirer', 'p1', code='ACQUIRER')
        passive['type'] = '특성'
        state = base_state([single], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['lumen'] = [caught]
        state['players']['p1']['zones']['list'] = [linker]
        if with_acquire:
            state['players']['p1']['zones']['passive'] = [passive]
        release = ruleset(caught, single, linker, passive)
        release['cards']['ACQUIRER']['effect_definition'] = copy.deepcopy(self.ACQUIRE)
        engine = AutomaticGameEngine(state, release, seed='catch-combo-trigger-order')
        engine.engine_state.update({
            'step': 'catch',
            'catch': {'owner': 'p1', 'source': 'secret-time', 'allow_zones': ['lumen']},
        })
        engine._play_catch('p1', 'caught')
        engine._continue()
        for _ in range(5):
            decision = engine.engine_state.get('pending_decision') or {}
            if decision.get('owner') != 'p1':
                break
            options = [option['id'] for option in decision.get('options') or []]
            pick = 'linker' if 'linker' in options else options[0]
            engine._submit_decision('p1', decision['id'], [pick])
            engine._continue()
        return engine

    def test_combo_acquisition_resolves_before_pair_check(self):
        engine = self.make_engine(with_acquire=True)
        self.assertIsNotNone(engine._find_card('linker', owner='p1', zone='hand'))
        types = [event['type'] for event in engine.events]
        self.assertNotIn('combo_skipped', types)
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        self.assertLess(
            next(i for i, event in enumerate(engine.events) if event['payload'].get('ability_id') == 'review-combo-acquire'),
            types.index('combo_started'),
        )
        self.assertTrue(any(
            action['type'] == 'select_combo_first' and action['payload'].get('card_instance_id') == 'single'
            for action in engine.legal_actions('p1')
        ))

    def test_without_pair_combo_still_skips_after_triggers(self):
        engine = self.make_engine(with_acquire=False)
        self.assertIn('combo_skipped', [event['type'] for event in engine.events])
        self.assertNotEqual(engine.engine_state.get('step'), 'combo')


class BlizzardBitterColdArrivesBeforeDamageTests(SimpleTestCase):
    """블리자드 히트 → 서리 → 프로스트 베일 ②로 혹한을 루멘 존에 배치하면 그 블리자드 데미지에도
    혹한 ①(콤보에 쓰인 부쿠키 기술 +100)이 적용된다.

    제보: 이 순서에서 블리자드가 400+서리 200=600만 주었다(세션 1568·1695). 히트 시 효과로 들어온
    지속 효과 카드가 데미지 계산 전에 반영되지 않았다.
    """

    def make_engine(self, *, cold_zone):
        from .game.drafts import build_effect_draft

        blizzard = attack('blizzard', 'p1', code='CB04-AT-007', frame=9, damage=400, hit='콤보', counter='콤보')
        cold = attack('cold', 'p1', code='CB04-AT-012', frame=14, damage=600, hit='5', counter='5')
        veil = attack('veil', 'p1', code='CB04-PS-001')
        veil['type'] = '특성'
        veil['face_up'] = True
        for card in (blizzard, cold):
            card['character_key'] = '부쿠키'
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        state = base_state([blizzard], [guard])
        state['players']['p1']['zones']['passive'] = [veil]
        state['players']['p1']['zones'][cold_zone] = [cold]
        release = ruleset(blizzard, cold, veil, guard)
        for code in ('CB04-AT-007', 'CB04-AT-012', 'CB04-PS-001'):
            release['cards'][code]['effect_definition'] = build_effect_draft(code, '검토용 원문')
            release['cards'][code]['character_key'] = '부쿠키'
        engine = AutomaticGameEngine.initialize(state, release, seed='blizzard-bitter-cold', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'blizzard')
        _act(engine, 'p2', 'ready_card', 'guard')
        for _ in range(10):
            decision = engine.engine_state.get('pending_decision') or {}
            if not decision:
                break
            options = [option['id'] for option in decision.get('options') or []]
            pick = 'cold' if 'cold' in options else ('accept' if 'accept' in options else options[0])
            engine._submit_decision(decision['owner'], decision['id'], [pick])
            engine._continue()
        return engine

    def battle_damage(self, engine):
        return [
            event['payload'].get('amount') for event in engine.events
            if event['type'] == 'damage_dealt' and event['payload'].get('source') == 'battle'
        ]

    def test_bitter_cold_placed_by_frost_veil_applies_to_blizzard(self):
        engine = self.make_engine(cold_zone='list')
        self.assertIsNotNone(engine._find_card('cold', owner='p1', zone='lumen'))
        self.assertEqual(self.battle_damage(engine), [700])

    def test_bitter_cold_already_in_lumen_applies_to_blizzard(self):
        engine = self.make_engine(cold_zone='lumen')
        self.assertEqual(self.battle_damage(engine), [700])


class SkippedGetPhaseDurationTests(SimpleTestCase):
    """위압 "겟 페이즈 종료 시까지"는 울프의 겟 페이즈가 스킵되어도 겟 페이즈가 끝나면 해제된다.

    제보: 데미스 엔드로 다시 레디한 뒤 겟 페이즈가 스킵되자 위압 해제 예약이 함께
    버려져 위압이 계속 유지되었다.
    """

    def make_engine(self, scheduled_effect):
        p1 = attack('wolf', 'p1')
        p2 = attack('foe', 'p2')
        state = base_state([p1], [p2])
        state['phase'] = 'get'
        engine = AutomaticGameEngine(state, ruleset(p1, p2), seed='skipped-get-duration')
        engine.state['players']['p1'].setdefault('passive_state', {})['intimidation'] = {
            'value': True, 'label': '위압', 'owner': 'p1',
        }
        engine.engine_state['scheduled'] = [{
            'when': {'event': 'phase_end', 'phase': 'get'}, 'duration': 'turn',
            'effect': scheduled_effect,
            'context': {'controller': 'p1', 'source_card_instance_id': 'p1-passive'},
        }]
        engine.engine_state['get_skipped_players'] = ['p1']
        return engine

    def test_state_duration_ends_even_when_owner_skipped_get(self):
        engine = self.make_engine({
            'op': 'lose_state', 'player': {'controller': True}, 'state': 'intimidation',
        })
        engine._advance_phase()
        self.assertFalse(
            (engine.state['players']['p1']['passive_state'].get('intimidation') or {}).get('value')
        )

    def test_other_get_end_effect_of_skipped_player_is_still_skipped(self):
        engine = self.make_engine({'op': 'change_fp', 'player': {'controller': True}, 'amount': 3})
        engine._advance_phase()
        self.assertEqual(engine.state['players']['p1']['fp'], 0)


class DustSweepKeepsAgilityHandsTests(SimpleTestCase):
    """더스트 스윕 허가로 리스트의 13속도 기술을 이으면 어질리티 핸즈 ①(턴당 1번)은 쓰지 않은 것이다.

    제보: 핀프가 더스트 스윕을 2콤보로 쓰고 리스트의 13속도 기술을 3콤보로 쓰면, 어질리티 핸즈를
    쓴 것으로 보아 4콤보에 리스트의 핀프 기술을 쓸 수 없었다. 두 허가가 겹치면 횟수 제한이 없는
    더스트 스윕 허가를 쓴다.
    """

    TEXTS = {
        'RFS-AT-015': ArmLumenOwnComboOnlyTests.TEXTS['RFS-AT-015'],
        'CB04-AT-041': (
            '①콤보 시, 데미지 보정을 적용하지 않고 이 기술 데미지-500\n'
            '그 후,  이 기술 뒤에 리스트의 <13속도> 기술로 이을 수 있다.'
        ),
    }

    def make_engine(self):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        dust = attack('dust', 'p1', code='CB04-AT-041', frame=12, damage=800)
        thirteen = attack('thirteen', 'p1', code='THIRTEEN', frame=13, damage=400)
        fourteen = attack('fourteen', 'p1', code='FOURTEEN', frame=14, damage=400)
        hands = attack('hands', 'p1', code='RFS-AT-015')
        hands.update({'name': 'L ARM: 어질리티 핸즈', 'type': '특수', 'face_up': True})
        cards = [opener, dust, thirteen, fourteen, hands]
        for card in cards:
            card['character_key'] = 'pinp'
        foe = attack('foe', 'p2', code='FOE', frame=14)
        engine = _combo_engine(
            {'hand': [opener, dust], 'list': [thirteen, fourteen], 'lumen': [hands]},
            [foe], cards,
            definitions={
                code: build_effect_draft(code, text) for code, text in self.TEXTS.items()
            },
        )
        for code in ('RFS-AT-015', 'CB04-AT-041', 'THIRTEEN', 'FOURTEEN'):
            engine.ruleset['cards'][code]['character_key'] = 'pinp'
        engine.ruleset['cards']['RFS-AT-015']['name'] = 'L ARM: 어질리티 핸즈'
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        # 4콤보까지 이을 수 있는 상황을 만든다.
        engine.engine_state.setdefault('modifiers', []).append({
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1', 'max_combo': 4,
            'duration': 'battle', 'source': 'review-four-combo',
        })
        # 콤보가 열릴 때 어질리티 핸즈 ①을 적용한다(이번 턴 리스트의 핀프 기술 1장).
        self.resolve(engine)
        _act(engine, 'p1', 'select_combo_first', 'dust')
        self.resolve(engine)
        return engine

    def resolve(self, engine):
        for _ in range(6):
            decision = engine.engine_state.get('pending_decision') or {}
            if decision.get('owner') != 'p1':
                return
            options = [option['id'] for option in decision.get('options') or []]
            pick = 'accept' if 'accept' in options else options[0]
            engine._submit_decision('p1', decision['id'], [pick])
            engine._continue()

    def playable(self, engine):
        return {
            a['payload'].get('card_instance_id') for a in engine.legal_actions('p1')
            if a['type'] == 'play_combo_card'
        }

    def test_list_fourteen_still_usable_after_dust_sweep_link(self):
        engine = self.make_engine()
        # 2콤보 더스트 스윕 → 3콤보 리스트의 13속도 기술(더스트 스윕 허가).
        _act(engine, 'p1', 'select_combo_followup', 'thirteen')
        self.resolve(engine)
        self.assertEqual(engine.engine_state['combo']['used'], ['dust', 'thirteen'])
        self.assertFalse(any(
            e['type'] == 'limited_use_consumed' and e['payload']['usage_key'] == 'rfs-at-015-list-combo'
            for e in engine.events
        ))
        # 4콤보: 어질리티 핸즈로 리스트의 핀프 기술.
        self.assertIn('fourteen', self.playable(engine))
        _act(engine, 'p1', 'play_combo_card', 'fourteen')
        self.assertEqual([
            e['payload'].get('card_instance_id') for e in engine.events if e['type'] == 'combo_card_used'
        ], ['dust', 'thirteen', 'fourteen'])
        self.assertTrue(any(
            e['type'] == 'limited_use_consumed' and e['payload']['usage_key'] == 'rfs-at-015-list-combo'
            for e in engine.events
        ))

    def test_agility_hands_alone_is_consumed_once(self):
        engine = AutomaticGameEngine.__new__(AutomaticGameEngine)
        hands = {
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1', 'source': 'hands',
            'where': {'character_key': 'pinp'}, 'allow_zones': ['list'],
            'usage_key': 'rfs-at-015-list-combo', 'usage_scope': 'turn', 'max_uses': 1,
            'duration': 'battle',
        }
        dust = {
            'op': 'modify_combo', 'player': 'p1', 'controller': 'p1', 'source': 'dust',
            'where': {'is_technique': True}, 'allow_zones': ['list'], 'usable_speed': 13,
            'after_where': {'instance_id': 'dust'}, 'duration': 'battle',
        }
        self.assertEqual(engine._combo_rules_to_consume([hands], 'list'), [hands])
        self.assertEqual(engine._combo_rules_to_consume([hands, dust], 'list'), [])
        self.assertEqual(engine._combo_rules_to_consume([dust, hands], 'list'), [])


class HeresyComboOptionLabelTests(SimpleTestCase):
    """이단처형을 콤보에 쓸 때 선택지가 일반 사용·보정 없음·속도 무시로 구별되어 보인다.

    제보: 이단처형 ②(어쌔신: 패 3장을 버리면 원하는 속도)와 ③(보정 없음)의 조합이 모두 같은 이름
    「이단처형(N속도)」으로 수십 개 떠서 일반 사용을 고를 수 없었다. 원래 속도로 이을 수 있는 속도에서는
    비용만 더 내는 속도 무시 선택지를 빼고, 나머지는 라벨에 표시를 붙인다.
    """

    TEXT = (
        '상대는 이 기술을 회피할 수 없다.\n'
        ' 이 기술은 [[state:assassin]]을 축복하지 않으면 사용할 수 없다.\n'
        ' ①[[state:assassin]]: 상대 체력이 1500 이하일 경우 이 기술의 데미지+300\n'
        ' ②[[state:assassin]]: 콤보 시, 패 3장을 버린다면 원하는 속도로 사용할 수 있다.\n'
        ' ③콤보 시, 이 기술은 데미지 보정을 적용하지 않을 수 있다.\n'
        ' 그 경우, 처리한 이 기술을 브레이크한다.'
    )

    def make_engine(self):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        heresy = attack('heresy', 'p1', code='LMI-AT-005', frame=9, damage=700)
        heresy['name'] = '이단처형'
        others = [attack(f'h{frame}', 'p1', code=f'H{frame}', frame=frame, damage=300) for frame in (8, 10, 11, 12)]
        foe = attack('foe', 'p2', code='FOE', frame=14)
        engine = _combo_engine(
            {'hand': [opener, heresy, *others]}, [foe], [opener, heresy, *others],
            definitions={'LMI-AT-005': build_effect_draft('LMI-AT-005', self.TEXT)},
        )
        engine.state['players']['p1'].setdefault('passive_state', {})['assassin'] = {'value': True}
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        return engine

    def heresy_actions(self, engine, kind):
        return [
            action for action in engine.legal_actions('p1')
            if action['type'] == kind and action['payload'].get('card_instance_id') == 'heresy'
        ]

    def assert_distinct_labels(self, actions):
        labels = [action['label'] for action in actions]
        self.assertEqual(len(labels), len(set(labels)), labels)

    def test_first_card_options_are_labelled(self):
        engine = self.make_engine()
        actions = self.heresy_actions(engine, 'select_combo_first')
        self.assert_distinct_labels(actions)
        labels = [action['label'] for action in actions]
        self.assertIn('이단처형(9속도)', labels)
        self.assertIn('이단처형(9속도)·보정 없음', labels)
        # 원래 속도(9)로 쓸 수 있으면 같은 속도의 속도 무시(패 3장 버림)는 보이지 않는다.
        self.assertNotIn('이단처형(9속도)·속도 무시', labels)
        self.assertTrue(all(
            action['payload']['ignore_speed'] == ('속도 무시' in action['label'])
            for action in actions
        ))

    def test_followup_options_are_labelled(self):
        engine = self.make_engine()
        _act(engine, 'p1', 'select_combo_first', 'h8')
        actions = self.heresy_actions(engine, 'select_combo_followup')
        self.assert_distinct_labels(actions)
        self.assertEqual(actions[0]['label'], '이단처형(9속도)')
        self.assertFalse((actions[0]['payload']['proposal'].get('ignore_speed') or [False, False])[1])
        for action in actions:
            proposal = action['payload']['proposal']
            speed_ignore = bool((proposal.get('ignore_speed') or [False, False])[1])
            self.assertEqual(speed_ignore, '속도 무시' in action['label'], action['label'])
            self.assertEqual(bool(proposal['ignore_damage_penalty'][1]), '보정 없음' in action['label'])


class GarageStyleCatchLockAfterCatchTests(SimpleTestCase):
    """록 암바로 캐치한 뒤 개러지 스타일로 다운 스탠스가 되어도 다음 캐치(스트레이트 킥)는 할 수 있다."""

    def test_activation_after_catch_locks_only_from_next_catch(self):
        from .game.drafts import build_effect_draft
        from .game.review import _run_dfr_at_017_effect_scenario

        text = (
            '게임 시작 시, 【개러지】토큰 3장을 루멘 존에 배치한다.\r\n'
            '①이 기술이 얼티밋 존에 있는 동안 기술의 사용 후, 루멘 존의 '
            '【개러지】토큰 1장을 제거할 수 있다.\r\n'
            '그 경우, 이하의 효과를 적용한다.\r\n'
            '-이번 턴 동안 캐치 시, 턴 종료 시까지 더 이상 캐치할 수 없다.\r\n'
            '-[[state:down_stance]] 상태를 해제할 수 있다.\r\n'
            '-<상단 회피>판정 기술 혹은 <하단>판정 공격 기술을 버릴 수 있다.\r\n'
            '그 경우, 자신에게 [[state:down_stance]] 상태를 부여한다.'
        )
        snapshot = {
            'code': 'DFR-AT-017', 'name': '개러지 스타일', 'type': '특수',
            'text': text, 'detail_text': '', 'frame': None, 'damage': None,
            'pos': None, 'body': None, 'special': None,
            'hit': '0', 'guard': '0', 'counter': '0',
            'g_top': None, 'g_mid': None, 'g_bot': None,
            'character_id': 4, 'ultimate': True,
        }
        result = _run_dfr_at_017_effect_scenario(
            build_effect_draft('DFR-AT-017', text), snapshot, 'p1',
            catch_context=True,
        )

        self.assertTrue(result['down'])
        self.assertEqual(result['selected_zone'], 'list')
        self.assertFalse(result['catch_blocked_before'])
        self.assertTrue(result['catch_blocked_after'])
        self.assertFalse(result['catch_blocked_after_expiry'])


class ComboTriggerDamageBonusLegalityTests(SimpleTestCase):
    """콤보 사용 가능 여부는 "콤보 시 데미지±N" 효과와 콤보 보정을 합한 데미지로 본다.

    리플레이: 세츠메이 킥 카운터 → 5콤보 더스트 스윕 뒤 6콤보(보정 -600)로 리스트의
    에어 슬래시 킥(600, 콤보 시 +300)을 이을 수 없었다.
    """

    TEXT = (
        '이 기술은 7~9속도 기술만 회피할 수 있다.\n'
        '①콤보 시, 4콤보 후 사용 할 수 있다.\n'
        '②콤보 시, 이 기술의 데미지+300'
    )

    def _engine(self, *, negated=False):
        from .game.drafts import build_effect_draft

        kick = attack('air', 'p1', code='UNC-AT-052', frame=13, damage=600)
        kick.update({'name': '에어 슬래시 킥', 'pos': '중단', 'special': '하단 회피'})
        if negated:
            kick['numbered_effects_negated'] = True
        engine = _combo_engine(
            {'hand': [kick]}, [], [kick],
            definitions={'UNC-AT-052': build_effect_draft('UNC-AT-052', self.TEXT)},
        )
        combo = {
            'owner': 'p1', 'used': ['a', 'b', 'c', 'd', 'e'],
            'last_speed': 12, 'next_penalty': 600, 'special': False,
        }
        return engine, engine._find_card('air'), combo

    def test_combo_damage_bonus_keeps_sixth_combo_legal(self):
        engine, kick, combo = self._engine()
        self.assertEqual(engine._combo_projected_use_damage(
            'p1', kick, combo, engine._combo_rules('p1', kick, combo),
        ), 900)
        self.assertTrue(engine._combo_card_legal('p1', kick, combo))

    def test_without_bonus_zero_damage_is_not_legal(self):
        engine, kick, combo = self._engine(negated=True)
        self.assertFalse(engine._combo_card_legal('p1', kick, combo))


class BattleNegationEndsWhenCardLeavesBattleTests(SimpleTestCase):
    """「설국」① "배틀 존의 상대 기술 효과를 무효"는 배틀 존을 떠나면 풀린다.

    제보(세션 1826): 설국으로 무효가 된 블레이드 오브 상투스가 정리되어 패로 돌아간 뒤, 같은 턴에
    그 카드로 캐치하자 ② 「팔라딘」 히트 효과가 제시되지 않아 콤보로 바꿀 수 없었다.
    """

    SANCTUS = (
        '①콤보 시, 이 기술이 1콤보일 경우 3콤보에 사용한 기술은 데미지 보정을 적용하지 않는다.\n '
        '②[[state:paladin]]: 히트 시, 자신의 패에서 [[state:saintess]]효과가 있는 기술을 버린다면 '
        '히트 판정을 <콤보>로 변경한다.\n 그 경우, 이 효과로 버린 기술은 이번 턴 겟 페이즈에서 가져올 수 없다.'
    )

    def make_engine(self):
        from .game.drafts import build_effect_draft

        sanctus = attack('sanc', 'p1', code='LMI-AT-004', frame=8, damage=500, hit='4')
        sanctus.update({'name': '블레이드 오브 상투스', 'counter': '콤보', 'text': self.SANCTUS})
        saint = attack('saint', 'p1', code='SAINT', frame=10, damage=300)
        saint['text'] = '①[[state:saintess]]: 히트 시 1FP'
        state = base_state([saint], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [sanctus]
        state['players']['p1']['passive_state']['paladin'] = {'value': True}
        release = ruleset(sanctus, saint)
        release['cards']['LMI-AT-004']['effect_definition'] = build_effect_draft(
            'LMI-AT-004', self.SANCTUS, qna_ids=[237, 242],
        )
        return AutomaticGameEngine(state, release, seed='battle-negation-leaves')

    def test_negation_is_cleared_after_cleanup_and_catch_offers_paladin_effect(self):
        engine = self.make_engine()
        self.assertTrue(engine.negate_battle_card_effects('sanc', effect_controller='p2'))
        self.assertTrue(engine._find_card('sanc')['numbered_effects_negated'])
        engine.move_card('sanc', 'hand', reason='battle_cleanup')
        self.assertFalse(engine._find_card('sanc').get('numbered_effects_negated'))

        engine.engine_state.update({
            'step': 'catch', 'catch': {'owner': 'p1', 'source': 'fp', 'max_speed': 8},
        })
        engine._play_catch('p1', 'sanc')
        engine._continue()
        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(
            decision['continuation']['item']['ability']['id'], 'lmi-at-004-n2',
        )

    def test_negation_from_other_sources_is_kept(self):
        engine = self.make_engine()
        card = engine._find_card('sanc')
        card['numbered_effects_negated'] = True
        engine.negate_battle_card_effects('sanc', effect_controller='p2')
        engine.move_card('sanc', 'hand', reason='battle_cleanup')
        self.assertTrue(engine._find_card('sanc')['numbered_effects_negated'])


class DoppelschwerterZweiComboContinuesTests(SimpleTestCase):
    """도펠슈베르터 츠바이 ②: 콤보 시 자기 브레이크 뒤에도 데미지와 함께 제시한 다음 기술을 처리한다.

    제보(게임 542): 세츠 슬래시로 시동 → 리스트의 도펠슈베르터 츠바이 + 패의 복서 건을 제시했는데,
    츠바이가 브레이크되자 콤보가 중단되어 데미지(리볼버 런처 추가 데미지 포함)가 없고 복서 건이 패로 돌아갔다.
    """

    TEXT = (
        '①히트 및 카운터 시, 루멘 존에 "ARM"명을 포함하는 기술 2장이 있을 경우 상대에게 300데미지를 준다.\n'
        '②콤보 시, 리스트에서 <[[character:pinp]]> 기술 1장을 획득하고 이 기술을 브레이크한다.'
    )

    def test_damage_and_presented_follow_up_resolve_after_self_break(self):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        zwei = attack('zwei', 'p1', code='CB03-AT-029', frame=7, damage=300, hit='3')
        boxer = attack('boxer', 'p1', code='BOXER', frame=8, damage=400, hit='4')
        listed = attack('listed', 'p1', code='LISTED', frame=9, damage=300)
        for card in (zwei, boxer, listed):
            card['character_key'] = 'pinp'
        zwei['text'] = self.TEXT
        listed['face_up'] = True
        foe = attack('foe', 'p2', code='FOE', frame=14)
        engine = _combo_engine(
            {'hand': [opener, zwei, boxer], 'list': [listed]}, [foe],
            [opener, zwei, boxer, listed],
            definitions={'CB03-AT-029': build_effect_draft('CB03-AT-029', self.TEXT)},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        hp_before = engine.state['players']['p2']['hp']
        _act(engine, 'p1', 'select_combo_first', 'zwei')
        _act(engine, 'p1', 'select_combo_followup', 'boxer')
        action = next(a for a in engine.legal_actions('p1') if a['type'] == 'submit_decision')
        engine.submit_action('p1', action['action_id'], {'selected': ['listed']})

        self.assertEqual(engine._find_location('zwei')[1], 'break')
        self.assertEqual(engine._find_location('listed')[1], 'hand')
        self.assertFalse([e for e in engine.events if e['type'] == 'combo_interrupted'])
        combo_damage = [
            e['payload']['amount'] for e in engine.events
            if e['type'] == 'damage_dealt' and e['payload'].get('source') == 'combo'
        ]
        # 츠바이 300-100(2콤보 보정), 복서 건 400-200(3콤보 보정)
        self.assertEqual(combo_damage, [200, 200])
        self.assertEqual(engine.state['players']['p2']['hp'], hp_before - 400)
        self.assertEqual([
            e['payload']['card_instance_id'] for e in engine.events
            if e['type'] == 'combo_card_used'
        ], ['zwei', 'boxer'])


class NightmareJeteAsksBreakBeforeCatchTests(SimpleTestCase):
    """나이트메어 주테 ①: 캐치 기술을 고르기 전에 브레이크 여부를 묻는다.

    먼저 브레이크하므로 그 브레이크로 리스트에 보충된 은연 소모 기술도 은연을 소모하지 않고
    캐치할 수 있다. 예전에는 캐치할 기술을 고른 뒤 브레이크해 보충된 기술을 고를 수 없었다.
    """

    def make_engine(self):
        from .game.drafts import build_effect_draft

        source = attack('jute', 'p1', code='UNC-AT-037', frame=12, damage=500)
        opposing = attack('opposing', 'p2', code='OPPOSING', frame=13)
        listed = attack('st6-005', 'p1', code='ST6-005', frame=9, damage=400)
        listed['text'] = NightmareJeteSpendingCatchTests.CARD_TEXTS['ST6-005']
        listed['face_up'] = True
        side = attack('st6-008', 'p1', code='ST6-008', frame=12, damage=500)
        side['text'] = NightmareJeteSpendingCatchTests.CARD_TEXTS['ST6-008']
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['list'] = [listed]
        state['players']['p1']['zones']['side'] = [side]
        state['players']['p2']['zones']['battle'] = [opposing]
        release = ruleset(source, opposing, listed, side)
        release['cards']['UNC-AT-037']['effect_definition'] = build_effect_draft(
            'UNC-AT-037', NIGHTMARE_JETE_TEXT,
        )
        for card in (listed, side):
            release['cards'][card['code']]['effect_definition'] = build_effect_draft(
                card['code'], card['text'],
            )
        engine = AutomaticGameEngine.initialize(state, release, seed='nightmare-jete-ask-break')
        engine.state['phase'] = 'battle'
        engine.change_counter('p1', 'hidden_bond', 1)
        engine.engine_state['battle'] = {
            'p1': {'card': copy.deepcopy(source), 'instance_id': source['instance_id']},
            'p2': {'card': copy.deepcopy(opposing), 'instance_id': opposing['instance_id']},
            'result': {'p1': 'hit', 'p2': 'countered'},
        }
        engine._fire('hit', {
            'controller': 'p1', 'source_card_instance_id': source['instance_id'],
            'source_card': source, 'opponent_card': opposing,
            'result': 'hit', 'source_battle_card_only': True,
        })
        return engine

    def answer(self, engine, selected):
        decision = engine.engine_state['pending_decision']
        engine._submit_decision('p1', decision['id'], selected)
        engine._continue()

    def catch_actions(self, engine):
        engine._open_catch_or_cleanup()
        return [a for a in engine.legal_actions('p1') if a['type'] == 'play_catch_card']

    def test_break_first_allows_catching_replenished_card_without_hidden_bond(self):
        engine = self.make_engine()
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'effect_branch')
        self.assertEqual({o['id'] for o in decision['options']}, {'break', 'keep'})
        self.answer(engine, ['break'])
        self.assertEqual(engine._find_location('jute')[1], 'break')
        # 브레이크 보충으로 사이드의 기술을 리스트에 넣는다.
        self.answer(engine, ['st6-008'])
        self.assertEqual(engine._find_location('st6-008')[1], 'list')
        actions = self.catch_actions(engine)
        offered = {a['payload']['card_instance_id'] for a in actions}
        self.assertIn('st6-008', offered)
        self.assertFalse(any('source_break_counter_exemption' in a['payload'] for a in actions))
        nine = next(
            a for a in actions
            if a['payload']['card_instance_id'] == 'st6-008' and a['payload'].get('choice_speed') == 9
        )
        engine.submit_action('p1', nine['action_id'], command_id='catch')
        self.assertEqual(engine.state['players']['p1']['passive_state']['hidden_bond']['count'], 1)

    def test_keeping_source_spends_hidden_bond(self):
        engine = self.make_engine()
        self.answer(engine, ['keep'])
        self.assertEqual(engine._find_location('jute')[1], 'battle')
        actions = self.catch_actions(engine)
        self.assertEqual({a['payload']['card_instance_id'] for a in actions}, {'st6-005'})


class ComboDamageDisplayKeepsPenaltyTests(SimpleTestCase):
    """에어 슬래시 킥 ②「콤보 시, 이 기술의 데미지+300」: 표시 데미지에 콤보 보정이 남아 있어야 한다.

    서버가 보내는 카드 표시(stat_changes)는 card_stat만 보아, 효과로 +300된 뒤 상태가 오면
    콤보 보정 없이 인쇄값+300으로 표시됐다.
    """

    def test_stat_changes_include_combo_penalty_after_combo_bonus(self):
        from .play_card_changes import card_changes

        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        first = attack('first', 'p1', code='FIRST', frame=6, damage=300)
        kick = attack('kick', 'p1', code='KICK', frame=7, damage=600)
        last = attack('last', 'p1', code='LAST', frame=8, damage=400)
        foe = attack('foe', 'p2', code='FOE', frame=14)
        engine = _combo_engine(
            {'hand': [opener, first, kick, last]}, [foe], [opener, first, kick, last],
            definitions={'KICK': {'schema_version': 1, 'abilities': [{
                'id': 'kick-n2', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'combo',
                'active_zones': ['battle'], 'trigger': {'event': 'combo'},
                'effects': [{
                    'op': 'modify_stat', 'player': {'controller': True}, 'stat': 'damage',
                    'amount': 300, 'duration': 'battle',
                    'where': {'instance_id': 'kick'},
                }],
            }]}},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')
        _act(engine, 'p1', 'select_combo_first', 'first')
        _act(engine, 'p1', 'select_combo_followup', 'kick')
        used = {
            e['payload']['card_instance_id']: e['payload']['damage']
            for e in engine.events if e['type'] == 'combo_card_used'
        }
        dealt = [
            e['payload']['amount'] for e in engine.events
            if e['type'] == 'damage_dealt' and e['payload'].get('source') == 'combo'
        ]
        # 3콤보 보정 -200, 효과 +300: 600 → 700
        self.assertEqual(dealt[-1], 700)
        self.assertEqual(used['kick'], 400)
        live = engine._find_card('kick', owner='p1', zone='battle')
        self.assertEqual(card_changes(engine, live, 'p1', 'battle')['damage'], {'base': 600, 'current': 700})


class FriendsShieldClashEndsComboJudgmentTests(SimpleTestCase):
    """프렌즈 실드 ②「상쇄 시, 상대 공격의 히트 판정이 <콤보>일 경우 그 판정을 <+6>으로」.

    게임 823: 판정은 <+6>으로 바뀌고 6FP도 얻었는데, 판정 때 기록한 콤보 판정이 남아
    콤보 타임이 시작됐다.
    """

    def test_changed_combo_judgment_does_not_open_combo_time(self):
        opener = attack('opener', 'p1', code='OPENER', frame=5, hit='콤보', counter='콤보')
        first = attack('first', 'p1', code='FIRST', frame=6)
        second = attack('second', 'p1', code='SECOND', frame=7)
        shield = defense('shield', 'p2', top='상쇄')
        shield['code'] = 'CB02-AT-012'
        engine = _combo_engine(
            {'hand': [opener, first, second]}, [shield], [opener, first, second],
            definitions={'CB02-AT-012': {'schema_version': 1, 'abilities': [{
                'id': 'cb02-at-012-n2', 'kind': 'effect', 'mode': 'mandatory',
                'timing': 'clash', 'active_zones': ['battle'],
                'trigger': {'event': 'clash'},
                'condition': {
                    'op': 'equals', 'left': 'context.opponent_card.hit',
                    'right': '콤보',
                },
                'effects': [{
                    'op': 'modify_judgment', 'player': {'opponent': True},
                    'field': 'hit', 'value': '+6',
                }],
            }]}},
        )
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card')

        types = [e['type'] for e in engine.events]
        self.assertIn('judgment_modified', types)
        self.assertNotIn('combo_started', types)
        self.assertFalse(engine.engine_state.get('combo_time'))
        self.assertFalse(any(
            a['type'] == 'select_combo_first' for a in engine.legal_actions('p1')
        ))
        fp = [
            e['payload']['amount'] for e in engine.events
            if e['type'] == 'fp_changed' and e['payload'].get('source') == 'judgment'
            and e['actor'] == 'p1'
        ]
        self.assertEqual(fp, [6])


class GlacialBloomOpponentCatchHitTests(SimpleTestCase):
    """글레이셜 블룸 ②「상대 히트 시, 루멘 존의 이 기술을 브레이크할 수 있다」.

    상대가 캐치한 기술로 히트했을 때 유발되지 않았다. 캐치 히트는 캐치한 쪽의 "히트 시"만
    열고 맞은 쪽의 "상대 히트 시"는 열지 않았다.
    """

    BLOOM = (
        '이 기술은 <8속도 이하> 기술만 상쇄한다. \n'
        '①상쇄 시, 상대 기술의 히트 판정을 <-2>로 변경한다. \n'
        '②상대 히트 시, 루멘 존의 이 기술을 브레이크할 수 있다. 그 경우, 보호막 400을 얻고 3FP를 얻는다.'
    )

    def make_engine(self):
        from .game.drafts import build_effect_draft

        bloom = attack('bloom', 'p2', code='CB04-AT-006', frame=8)
        bloom['face_up'] = True
        caught = attack('caught', 'p1', code='CAUGHT', frame=5, damage=300, hit='2')
        caught['face_up'] = True
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['list'] = [caught]
        state['players']['p2']['zones']['lumen'] = [bloom]
        release = ruleset(bloom, caught)
        release['cards']['CB04-AT-006']['effect_definition'] = build_effect_draft(
            'CB04-AT-006', self.BLOOM,
        )
        engine = AutomaticGameEngine(state, release, seed='bloom-catch-hit')
        engine.engine_state.update({
            'step': 'catch',
            'catch': {'owner': 'p1', 'source': 'fp', 'allow_zones': ['list'], 'max_speed': 8},
        })
        return engine

    def test_opponent_catch_hit_offers_lumen_bloom(self):
        engine = self.make_engine()
        engine._play_catch('p1', 'caught')
        engine._continue()

        decision = engine.engine_state.get('pending_decision') or {}
        self.assertEqual(decision.get('owner'), 'p2')
        self.assertEqual(decision.get('kind'), 'optional_effect')
        self.assertEqual(
            decision['continuation']['item']['ability']['id'], 'cb04-at-006-n2',
        )
        # 데미지는 상대 히트 시 효과 처리 뒤에 들어간다.
        self.assertFalse(any(e['type'] == 'damage_dealt' for e in engine.events))
        action = next(
            item for item in engine.legal_actions('p2') if item['type'] == 'submit_decision'
        )
        engine.submit_action('p2', action['action_id'], {
            'selected': engine._decision_public_ids(decision, ['accept']),
        })
        self.assertIsNotNone(engine._find_card('bloom', owner='p2', zone='break'))
        self.assertTrue(any(e['type'] == 'shield_gained' for e in engine.events))
        self.assertEqual(engine.state['players']['p2']['hp'], 5000)


class TwilightGuisumPairTests(SimpleTestCase):
    """어스름 ②「루멘 존의 귀섬 2장을 속도를 무시하고 2, 3콤보로 취급하여 사용할 수 있다」.

    제보 #61: 패의 까치발 걷기를 2콤보로 쓰고 귀섬 한 장만 3콤보로 이을 수 있었다.
    귀섬은 2·3콤보 두 칸을 함께 채울 때만 이 효과로 쓸 수 있다.
    """

    TEXT = (
        '①히트 및 카운터 시, 루멘 존에 [[card:RFS-AT-002]]이 있다면 '
        '이 기술의 히트 및 카운터 판정을 <콤보>로 변경한다.\n'
        '②콤보 시, 루멘 존의 [[card:RFS-AT-002]] 2장을 속도를 '
        '무시하고 2, 3콤보로 취급하여 사용할 수 있다.\n'
        '그 경우, 해당 기술 데미지+500'
    )

    def build(self, *, use_together=True):
        from .game.drafts import build_effect_draft

        source = attack('twilight', 'p1', code='RFS-AT-011', frame=13, damage=500, hit='콤보')
        guisum = [
            attack(f'guisum-{index}', 'p1', code='RFS-AT-002', frame=1, damage=100)
            for index in (1, 2)
        ]
        hand = [
            attack(f'twilight-hand-{frame}', 'p1', frame=frame)
            for frame in (11, 12, 14, 15)
        ]
        opposing = attack('twilight-opposing', 'p2', frame=9)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [source]
        state['players']['p1']['zones']['lumen'] = guisum
        state['players']['p1']['zones']['hand'] = hand
        state['players']['p2']['zones']['battle'] = [opposing]
        release = ruleset(source, *guisum, *hand, opposing)
        definition = build_effect_draft('RFS-AT-011', self.TEXT)
        if not use_together:
            definition['abilities'][1]['effects'][0].pop('use_together')
        release['cards']['RFS-AT-011']['effect_definition'] = definition
        engine = AutomaticGameEngine.initialize(state, release, seed='twilight-pair')
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'twilight', 'card': engine._find_card('twilight')},
            'p2': {'instance_id': 'twilight-opposing', 'card': engine._find_card('twilight-opposing')},
        }
        engine.grant_combo('p1', source='twilight')
        engine._fire('combo', {
            'controller': 'p1',
            'source_card_instance_id': 'twilight',
            'source_card': engine._find_card('twilight'),
            'source_only_event': True,
        })
        return engine

    @staticmethod
    def pairs(engine):
        return [
            tuple(action['payload']['card_instance_ids'])
            for action in engine._combo_actions('p1', engine.engine_state['combo'])
            if action['type'] == 'play_combo_pair'
        ]

    def test_guisum_fills_both_second_and_third_combo(self):
        pairs = self.pairs(self.build())
        guisum_pairs = [pair for pair in pairs if any(i.startswith('guisum') for i in pair)]
        self.assertIn(('guisum-1', 'guisum-2'), guisum_pairs)
        self.assertTrue(all(
            all(i.startswith('guisum') for i in pair) for pair in guisum_pairs
        ), guisum_pairs)
        self.assertTrue(any(
            all(i.startswith('twilight-hand') for i in pair) for pair in pairs
        ))

    def test_without_pair_rule_a_single_guisum_could_follow_a_hand_card(self):
        pairs = self.pairs(self.build(use_together=False))
        self.assertTrue(any(
            pair[0].startswith('twilight-hand') and pair[1].startswith('guisum')
            for pair in pairs
        ), pairs)


class PowerGauntletCatchTests(SimpleTestCase):
    """R ARM: 파워 건틀릿 ①: 판정 전은 배틀 판정에만 있으므로 캐치에는 +100이 없다."""

    TEXT = (
        '"R ARM"명을 포함하는 기술은 루멘 존에 1장만 배치할 수 있다.\n'
        '①판정 전, <[[character:pinp]] 손>판정 기술 데미지+100'
    )

    def test_catch_card_does_not_gain_before_judgment_bonus(self):
        from .game.drafts import build_effect_draft

        power = {
            'instance_id': 'power-gauntlet', 'kind': 'card', 'owner': 'p1',
            'code': 'RFS-AT-014', 'name': 'R ARM: 파워 건틀릿',
            'type': '특수', 'frame': None, 'damage': None,
            'hit': '0', 'guard': '0', 'counter': '0', 'face_up': True,
        }
        nemesis = attack('nemesis', 'p1', frame=8, hit='5', damage=500)
        punch = attack('punch', 'p1', frame=5, hit='1', damage=500)
        for card in (nemesis, punch):
            card.update({'character_key': 'pinp', 'body': '손'})
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        state = base_state([nemesis, punch], [guard], hp=4000)
        state['players']['p1']['zones']['lumen'] = [power]
        rules = ruleset(power, nemesis, punch, guard)
        rules['cards']['RFS-AT-014']['effect_definition'] = (
            build_effect_draft('RFS-AT-014', self.TEXT)
        )
        engine = AutomaticGameEngine.initialize(
            state, rules, seed='power-gauntlet-catch', run_startup=False,
        )
        act = lambda role, kind, pick=None: engine.submit_action(role, next(
            a for a in engine.legal_actions(role)
            if a['type'] == kind and (pick is None or a['payload'].get('card_instance_id') == pick)
        )['action_id'])
        act('p1', 'pass_phase'); act('p2', 'pass_phase')
        act('p1', 'ready_card', 'nemesis'); act('p2', 'ready_card')
        self.assertEqual(engine.engine_state.get('step'), 'catch')
        act('p1', 'play_catch_card', 'punch')
        dealt = [
            (e['payload'].get('source'), e['payload'].get('amount'))
            for e in engine.events
            if e['type'] == 'damage_dealt' and e.get('actor') == 'p1'
        ]
        self.assertEqual(dealt[0][1], 600, dealt)
        self.assertEqual([amount for _, amount in dealt[1:]], [500], dealt)


class SlapAndCrashJamDaySetHostTests(SimpleTestCase):
    """슬랩&크래시 ③: 잼 데이로 세트되어 아직 콤보에 쓰지 않은 기술도 배틀 존의 CMYK 기술이다."""

    TEXT = (
        '①[[token:bass]]: (<[[character:cmyk]]> 기술에 세트된 경우, 히트 및 카운터 시 '
        '1FP를 얻는다. 이 효과는 중첩되지 않는다.)\n'
        '②판정 전, 세트된 기술 중 [[token:drum]]효과가 있다면 이 기술의 속도가 2 빨라진다.\n'
        '③콤보 시, 패 또는 리스트에서 <[[character:cmyk]]> 기술 하나를 배틀 존의 '
        '<[[character:cmyk]]> 기술에 세트할 수 있다. 그 경우, 리스트의 '
        '[[token:new_single]] 토큰을 2장까지 획득할 수 있다.'
    )

    def test_set_technique_still_attached_is_offered_as_host(self):
        from .game.drafts import build_effect_draft

        rising = attack('rising', 'p1', code='DFR-AT-009')
        slap = attack('slap', 'p1', code='CB03-AT-032')
        waiting = attack('waiting', 'p1', code='DFR-AT-004')
        candidate = attack('candidate', 'p1', code='DFR-AT-002')
        for card in (rising, slap, waiting, candidate):
            card['character_key'] = 'cmyk'
        # 잼 데이로 라이징 텐션에 세트된 기술. 슬랩&크래시는 콤보에 쓰여 세트에서 벗어났다.
        waiting['attached_to'] = rising['instance_id']
        state = base_state([candidate], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [rising, slap, waiting]
        release = ruleset(rising, slap, waiting, candidate)
        release['cards']['CB03-AT-032']['effect_definition'] = build_effect_draft('CB03-AT-032', self.TEXT)
        engine = AutomaticGameEngine(state, release, seed='slap-jam-day-host')
        engine._fire('combo', {
            'controller': 'p1', 'source_card': slap,
            'source_card_instance_id': slap['instance_id'], 'source_only_event': True,
        })
        accept = engine.engine_state['pending_decision']
        engine._submit_decision('p1', accept['id'], ['accept'])
        engine._continue()
        host_choice = engine.engine_state['pending_decision']
        offered = {str(option['id']) for option in host_choice['options']}
        self.assertEqual(offered, {'rising', 'slap', 'waiting'})


class SacredCircleListCatchTests(SimpleTestCase):
    """세이크리드 서클 ②(팔라딘): 사용 후 이번 턴 리스트의 성녀·팔라딘 기술 1장을 쓸 수 있다.
    리플레이 8bgB…: 서클 사용 후 9FP 캐치에서 리스트의 블레이드 오브 상투스(8속도)를 쓰지 못했다."""

    TEXT = (
        '② [[state:paladin]]: 사용 후, 이번 턴 리스트에서 [[state:paladin]] 혹은 '
        '[[state:saintess]] 효과가 있는 기술을 1장 사용할 수 있다.'
    )

    def make_engine(self):
        from .game.drafts import build_effect_draft

        circle = attack('circle', 'p1', code='DFR-AT-026', frame=9, damage=500)
        blade = attack('blade', 'p1', code='LMI-AT-004', frame=8, damage=500)
        blade['text'] = '②[[state:paladin]]: 히트 시, 테스트'
        second = attack('second', 'p1', code='LMI-AT-005', frame=8, damage=500)
        second['text'] = '①[[state:saintess]]: 테스트'
        plain = attack('plain', 'p1', code='PLAIN-LIST', frame=8, damage=500)
        opposing = attack('opposing', 'p2', frame=12)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [circle]
        state['players']['p1']['zones']['list'] = [blade, second, plain]
        state['players']['p2']['zones']['battle'] = [opposing]
        rules = ruleset(circle, blade, second, plain, opposing)
        rules['cards']['DFR-AT-026']['effect_definition'] = build_effect_draft(
            'DFR-AT-026', self.TEXT, qna_ids=[643],
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='sacred-catch')
        engine.state['phase'] = 'battle'
        engine.set_passive('p1', 'paladin', value=True)
        engine._fire('after_use', {
            'controller': 'p1', 'source_card_instance_id': 'circle',
            'source_card': circle, 'use_context': 'ready',
        })
        return engine

    def catch_ids(self, engine):
        catch = {'owner': 'p1', 'source': 'fp', 'max_speed': 9}
        return sorted(
            option['card']['instance_id']
            for option in engine._legal_catch_options('p1', catch)
        )

    def test_list_technique_is_offered_in_fp_catch_once(self):
        engine = self.make_engine()
        self.assertEqual(self.catch_ids(engine), ['blade', 'second'])
        engine.engine_state['catch'] = {'owner': 'p1', 'source': 'fp', 'max_speed': 9}
        engine._play_catch('p1', 'blade')
        self.assertEqual(engine._find_location('blade')[1], 'battle')
        # 1장만: 남은 리스트 기술은 더는 캐치·콤보에 쓸 수 없다.
        self.assertEqual(self.catch_ids(engine), [])


class PromisedVictoryOptionalListComboTests(SimpleTestCase):
    """약속된 승리를 위하여 ②(팔라딘): 콤보 시 리스트의 성녀 기술 1장을 '사용할 수 있다'.
    수락하면 다음 카드를 리스트 카드로 강제해, 리스트 카드로 이어 갈 수 없는 패에서는
    거절하면 가능한 패 콤보까지 통째로 건너뛰었다(normal_combo_requires_two_cards)."""

    TEXT = (
        '①[[state:paladin]]: 판정 전, 패에서 '
        '[[state:guardian]]효과가 있는 기술을 1장 버린다면 '
        '이 기술의 데미지+200\n '
        '추가로 [[state:assassin]]효과가 있는 기술을 1장 버릴 경우, '
        '상대는 이 기술을 회피할 수 없고 자신은 2FP를 얻는다.\n '
        '이 효과로 버린 기술은 이번 턴, 겟 페이즈에서 가져올 수 없다.\n '
        '②[[state:paladin]]: 콤보 시, 리스트에서 '
        '[[state:saintess]]효과가 있는 기술 1장을 사용할 수 있다.'
    )

    def run_to_combo(self, hand_frames, list_frames, answer):
        from .game.drafts import build_effect_draft

        pv = attack('pv', 'p1', code='LMI-AT-008', frame=12, damage=500, hit='콤보')
        pv['counter'] = '콤보'
        hand = [
            attack(f'h{index}', 'p1', frame=frame, damage=300, hit='콤보')
            for index, frame in enumerate(hand_frames)
        ]
        listed = []
        for index, frame in enumerate(list_frames):
            card = attack(f'l{index}', 'p1', frame=frame, damage=300, hit='콤보')
            card['text'] = '①[[state:saintess]]: 테스트'
            listed.append(card)
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        state = base_state([pv, *hand], [guard])
        state['players']['p1']['zones']['list'] = listed
        rules = ruleset(pv, *hand, *listed, guard)
        rules['cards']['LMI-AT-008']['effect_definition'] = build_effect_draft(
            'LMI-AT-008', self.TEXT, qna_ids=[242, 442, 536],
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='pv-list', run_startup=False)
        engine.set_passive('p1', 'paladin', value=True)

        def act(role, kind, card_id=None):
            action = next(
                item for item in engine.legal_actions(role)
                if item['type'] == kind and (
                    card_id is None
                    or item['payload'].get('card_instance_id') == card_id
                )
            )
            engine.submit_action(role, action['action_id'])

        act('p1', 'pass_phase')
        act('p2', 'pass_phase')
        act('p1', 'ready_card', 'pv')
        act('p2', 'ready_card')
        for _ in range(10):
            decision = engine.engine_state.get('pending_decision') or {}
            if decision.get('kind') == 'optional_effect' and decision.get('player') in {None, 'p1'}:
                submit = next(
                    item for item in engine.legal_actions('p1')
                    if item['type'] == 'submit_decision'
                )
                engine.submit_action('p1', submit['action_id'], {'selected': [answer]})
                break
            act('p2', next(
                item['type'] for item in engine.legal_actions('p2')
                if item['type'] not in {'concede', 'pause_clock', 'resume_clock', 'request_rewind'}
            ))
        return engine

    def combo_choices(self, engine):
        return [
            (item['type'], item['payload'].get('card_instance_id'))
            for item in engine.legal_actions('p1')
            if item['type'] in {'select_combo_first', 'end_combo'}
        ]

    def test_accepting_keeps_hand_combo_when_list_card_cannot_lead(self):
        engine = self.run_to_combo([12, 13, 14], [15], 'accept')
        skipped = [event for event in engine.events if event['type'] == 'combo_skipped']
        self.assertEqual(skipped, [])
        choices = self.combo_choices(engine)
        self.assertIn(('select_combo_first', 'h0'), choices)
        self.assertIn(('end_combo', None), choices)

    def test_accepting_still_offers_list_saintess_after_source(self):
        engine = self.run_to_combo([10, 11], [9], 'accept')
        choices = self.combo_choices(engine)
        self.assertIn(('select_combo_first', 'l0'), choices)
        self.assertIn(('select_combo_first', 'h0'), choices)
        self.assertIn(('end_combo', None), choices)

    def test_declining_keeps_list_illegal(self):
        engine = self.run_to_combo([12, 13], [9], 'decline')
        choices = self.combo_choices(engine)
        self.assertNotIn(('select_combo_first', 'l0'), choices)
        self.assertIn(('select_combo_first', 'h0'), choices)


class ProvidenceOpponentComboBreakTests(SimpleTestCase):
    """섭리의 궤 ①: 자신의 기술이 브레이크될 때 리스트에서 1장 획득(자신의 콤보 타임 중 제외).
    키메라 파워풀 스윕 vs 울프 펜리르 스틱스(카운터 <콤보>): 파워풀 스윕이 사용 후 브레이크돼도
    울프의 콤보 타임이라는 이유로 유발되지 않았다(Q-AUTO-035)."""

    PROVIDENCE_TEXT = (
        '루멘 존의 이 기술은 다른 기술의 효과를 받지 않는다.\n'
        '이 기술을 덱에 편성할 경우, 특수 기술은 [[character:chimera]]의 기술만 편성할 수 있다. \n'
        '게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. \n'
        '①이 기술이 루멘 존에 있는 동안 이하의 효과를 적용한다. \n'
        '- 자신의 기술이 브레이크 될 때마다 리스트에서 1장을 획득할 수 있다. '
        '이 효과는 콤보 타임 중에는 적용하지 않는다. \n'
        '-패  매수 상한이 1장 늘어난다.'
    )

    def make_engine(self, *, own_combo=False):
        from .game.drafts import build_effect_draft

        providence = attack('providence', 'p1', code='CB02-AT-002', special='특수')
        if own_combo:
            # 자신의 콤보: 자신의 카운터 <콤보> 공격이 사용 후 브레이크된다.
            sweep = attack('sweep', 'p1', code='SWEEP', frame=8, damage=500, hit='콤보', counter='콤보')
            fenrir = attack('fenrir', 'p2', code='FENRIR', frame=11, damage=500)
        else:
            sweep = attack('sweep', 'p1', code='SWEEP', frame=11, damage=500)
            fenrir = attack('fenrir', 'p2', code='FENRIR', frame=8, damage=500, hit='콤보', counter='콤보')
        loot = attack('loot', 'p1', code='LOOT', frame=6)
        state = base_state([sweep], [fenrir])
        state['players']['p1']['zones']['lumen'] = [providence]
        state['players']['p1']['zones']['list'] = [loot]
        rules = ruleset(providence, sweep, fenrir, loot)
        rules['cards']['CB02-AT-002']['effect_definition'] = build_effect_draft(
            'CB02-AT-002', self.PROVIDENCE_TEXT,
        )
        rules['cards']['SWEEP']['effect_definition'] = {
            'abilities': [{
                'id': 'sweep-after-use-break', 'kind': 'effect', 'mode': 'mandatory',
                'timing': 'after_use', 'trigger': {'event': 'after_use'},
                'active_zones': ['battle'],
                'effects': [{'op': 'break_card'}],
            }],
        }
        engine = AutomaticGameEngine.initialize(state, rules, seed='providence-combo', run_startup=False)

        def act(role, kind):
            action = next(item for item in engine.legal_actions(role) if item['type'] == kind)
            engine.submit_action(role, action['action_id'])

        act('p1', 'pass_phase')
        act('p2', 'pass_phase')
        act('p1', 'ready_card')
        act('p2', 'ready_card')
        return engine

    def providence_offer(self, engine):
        decision = engine.engine_state.get('pending_decision') or {}
        return [
            option.get('card_instance_id') for option in decision.get('options') or []
            if option.get('id') == 'accept'
        ]

    def test_break_during_opponent_combo_offers_acquisition(self):
        engine = self.make_engine()
        broken = [e for e in engine.events if e['type'] == 'card_broken']
        self.assertTrue(broken, [e['type'] for e in engine.events][-20:])
        self.assertEqual(self.providence_offer(engine), ['providence'])

    def test_break_during_own_combo_time_does_not_trigger(self):
        engine = self.make_engine(own_combo=True)
        broken = [e for e in engine.events if e['type'] == 'card_broken']
        self.assertTrue(broken, [e['type'] for e in engine.events][-20:])
        self.assertEqual(self.providence_offer(engine), [])


class ZeroSumProvidenceReplenishOrderTests(SimpleTestCase):
    """제로-섬(LMI-AT-050)으로 리스트 2장을 브레이크하면 보충 2번을 모두 마친 뒤
    섭리의 궤 ① 획득 2번을 해결한다(9.2.1). 첫 보충의 카드 이동이 남은 보충보다
    섭리의 궤를 먼저 해결시키던 문제의 회귀 테스트."""

    ZERO_SUM_TEXT = (
        '①판정 전, 자신의 리스트에서 2장까지 브레이크할 수 있다.\n'
        ' 그 후, 브레이크한 기술 1장당 자신은 2FP를 얻는다.'
    )

    def test_both_replenishments_precede_providence_acquisitions(self):
        from .game.drafts import build_effect_draft

        providence = attack('providence', 'p1', code='CB02-AT-002', special='특수')
        zero_sum = attack('zero-sum', 'p1', code='LMI-AT-050', frame=11)
        foe = attack('foe', 'p2', code='FOE', frame=11)
        listed = [attack(f'list-{i}', 'p1', code=f'LIST-{i}') for i in range(3)]
        side = [attack(f'side-{i}', 'p1', code=f'SIDE-{i}') for i in range(2)]
        state = base_state([zero_sum], [foe])
        zones = state['players']['p1']['zones']
        zones['lumen'] = [providence]
        zones['list'] = listed
        zones['side'] = side
        rules = ruleset(providence, zero_sum, foe, *listed, *side)
        rules['cards']['CB02-AT-002']['effect_definition'] = build_effect_draft(
            'CB02-AT-002', ProvidenceOpponentComboBreakTests.PROVIDENCE_TEXT,
        )
        rules['cards']['LMI-AT-050']['effect_definition'] = build_effect_draft(
            'LMI-AT-050', self.ZERO_SUM_TEXT,
        )
        engine = AutomaticGameEngine.initialize(state, rules, seed='zero-sum-providence', run_startup=False)

        def act(role, kind):
            action = next(item for item in engine.legal_actions(role) if item['type'] == kind)
            engine.submit_action(role, action['action_id'])

        act('p1', 'pass_phase')
        act('p2', 'pass_phase')
        act('p1', 'ready_card')
        act('p2', 'ready_card')

        kinds = []
        for _ in range(20):
            decision = engine.engine_state.get('pending_decision')
            if not decision:
                break
            ids = [option['id'] for option in decision['options']]
            if decision['kind'] == 'effect_choice' and 'list-0' in ids:
                selected = ['list-0', 'list-1']
                kinds.append('zero_sum')
            elif decision['kind'] == 'break_replenish':
                selected = [ids[0]]
                kinds.append('replenish')
            elif decision['kind'] == 'effect_choice':
                selected = [ids[0]]
                kinds.append('acquire')
            else:
                selected = ['accept'] if 'accept' in ids else [ids[0]]
            action = next(
                item for item in engine.legal_actions(decision['owner'])
                if item['type'] == 'submit_decision'
            )
            engine.submit_action(decision['owner'], action['action_id'], {'selected': selected})

        self.assertEqual(
            kinds, ['zero_sum', 'replenish', 'replenish', 'acquire', 'acquire'],
        )


class SafetyDistanceReadyExemptionTests(SimpleTestCase):
    """세이프티 디스턴스 ①의 카드 사용 금지는 레디에는 적용하지 않는다(Q-AUTO-036).
    엔드리스 발라레로 레디 페이즈를 다시 진행하면 레디할 수 있어야 한다."""

    SAFETY_DISTANCE_TEXT = (
        '게임 시작 시, 사이드 덱에서 루멘 존에 배치한다. ①기술의 사용 시, 상대 기술의 가드 판정이 '
        '<-7> 이상이라면 패에서 수비 기술 1장을 버리고 이 기술을 브레이크할 수 있다. '
        '그 경우, 이번 턴 상대는 추가로 카드를 사용할 수 없다.'
    )

    def _prevent_effect(self):
        from .game.drafts import build_effect_draft

        definition = build_effect_draft('CB03-AT-034', self.SAFETY_DISTANCE_TEXT)
        ability = next(a for a in definition['abilities'] if a['id'] == 'cb03-at-034-n1')
        found = []

        def walk(effects):
            for effect in effects or []:
                if effect.get('op') == 'prevent':
                    found.append(effect)
                for key in ('then', 'else'):
                    walk(effect.get(key))

        walk(ability['effects'])
        self.assertEqual(len(found), 1)
        return found[0]

    def make_engine(self, effect):
        card = attack('next', 'p2', code='NEXT', frame=5)
        state = base_state([attack('own', 'p1', code='OWN')], [card])
        engine = AutomaticGameEngine.initialize(
            state, ruleset(card, attack('own', 'p1', code='OWN')),
            seed='safety-ready', run_startup=False,
        )
        engine.resolver.continue_effects([effect], {
            'controller': 'p1', 'opponent': 'p2', 'source_card_instance_id': 'safety',
        })
        return engine, card

    def test_ready_is_allowed_but_other_use_is_blocked(self):
        effect = self._prevent_effect()
        self.assertEqual(effect.get('except_use_contexts'), ['ready'])
        engine, card = self.make_engine(effect)
        self.assertTrue(engine._card_use_allowed(card, 'p2', 'ready'))
        self.assertFalse(engine._card_use_allowed(card, 'p2', 'combo'))
        self.assertFalse(engine._card_use_allowed(card, 'p2', 'catch'))

    def test_legacy_prevention_still_blocks_ready(self):
        effect = dict(self._prevent_effect())
        effect.pop('except_use_contexts')
        engine, card = self.make_engine(effect)
        self.assertFalse(engine._card_use_allowed(card, 'p2', 'ready'))


class MuyeongchamEveryGuisumBonusTests(SimpleTestCase):
    """극검 -무영참-(RFS-AT-001) ① "이번 턴 캐치하는 귀섬의 데미지+100"은 이번 턴 캐치하는
    모든 귀섬에 적용한다. 예약이 첫 캐치에서 소모돼 두 번째 귀섬은 +100을 받지 못했다
    (리플레이 hYtf9AliAaMkz7fwrnjyjm84vVkfvfkh)."""

    TEXT = (
        '이 기술은 [[state:blue_flame]]상태일 경우에만 사용할 수 있다.\n'
        '이 기술로는 캐치할 수 없다.\n'
        '①히트 및 카운터 시, 사이드 덱에서 [[card:RFS-AT-002]]을 5장까지 루멘 존에 배치할 수 있다.\n'
        '그 후, 이번 턴 캐치하는 [[card:RFS-AT-002]]의 데미지+100\n'
        '②배틀 페이즈 종료 시, 이 기술을 브레이크한다.\n'
        '그 후, 사이드 덱의 [[card:RFS-AT-002]]을 3장까지 루멘 존에 배치할 수 있다.'
    )

    def test_second_guisum_caught_this_turn_also_gets_bonus(self):
        from .game.drafts import build_effect_draft

        definition = build_effect_draft('RFS-AT-001', self.TEXT)
        hit = next(a for a in definition['abilities'] if a['id'] == 'rfs-at-001-n1')
        schedule = hit['effects'][0]['then'][1]
        self.assertEqual(schedule['op'], 'schedule')
        self.assertIs(schedule.get('repeat'), True)

        first = attack('guisum-1', 'p1', code='RFS-AT-002', frame=1, damage=100)
        second = attack('guisum-2', 'p1', code='RFS-AT-002', frame=1, damage=100)
        state = base_state([], [])
        state['players']['p1']['zones']['lumen'] = [first, second]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(first), seed='muyeongcham-every-guisum', run_startup=False,
        )
        engine.resolver.continue_effects([schedule], {
            'controller': 'p1', 'opponent': 'p2', 'source_card_instance_id': 'muyeongcham',
        })
        for card in (first, second):
            live = engine._find_card(card['instance_id'])
            engine._fire('catch', {
                'controller': 'p1',
                'source_card_instance_id': live['instance_id'],
                'source_card': copy.deepcopy(live),
            })
            self.assertEqual(engine.card_stat(live, 'damage', 'p1'), 200, card['instance_id'])
        self.assertEqual(len(engine.engine_state.get('scheduled') or []), 1)
        engine._expire_modifiers('turn')
        self.assertEqual(engine.engine_state.get('scheduled') or [], [])


class DivertissementReusesLaterComboTechniqueTests(SimpleTestCase):
    """디베르티스망 ②는 1콤보뿐 아니라 2콤보 이후에 쓴 손·발 기술도 다시 이을 수 있다.

    제보: 페인 프리즌(시동) → 포르티시모(9) → 아리나 바트망(11) → 디베르티스망(13)에서
    ②를 쓰자 포르티시모를 고를 수 없어 콤보 타임이 바로 끝났다.
    """

    def build(self, definition):
        starter = attack('starter', 'p1', frame=5, hit='콤보')
        fort = attack('fort', 'p1', frame=8, damage=700, hit='콤보')
        fort['body'] = '손'
        arina = attack('arina', 'p1', frame=12, damage=400, hit='6')
        diver = attack('diver', 'p1', code='CRS-AT-037', frame=13, damage=400, hit='4')
        diver['body'] = '발'
        opposing = attack('opposing', 'p2', code='OPPOSING')
        state = base_state([diver], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [starter, fort, arina]
        state['players']['p2']['zones']['battle'] = [opposing]
        state['players']['p1']['passive_state']['hidden_bond'] = {'count': 1, 'label': 'hidden_bond'}
        release = ruleset(starter, fort, arina, diver, opposing)
        release['cards']['CRS-AT-037']['effect_definition'] = definition
        engine = AutomaticGameEngine.initialize(state, release, seed='divertissement-later')
        engine.state['phase'] = 'battle'
        engine.engine_state.update({
            'step': 'combo',
            'combo': {
                'owner': 'p1', 'source': 'starter', 'special': False,
                'used': ['fort', 'arina'], 'last_speed': 12,
                'next_penalty': 300, 'proposal_submitted': False,
                'damage_adjustments': {'fort': -100, 'arina': -200},
            },
        })
        # 2콤보에서 9속도로 고른 흔적(포르티시모 ①)
        engine.engine_state.setdefault('modifiers', []).append({
            'op': 'fix_speed', 'controller': 'p1', 'player': 'p1',
            'source': 'fort', 'where': {'instance_id': 'fort'},
            'stat': 'frame', 'value': 9, 'duration': 'battle',
            'combo_selected_speed': True, 'override_fixed': False,
        })
        return engine

    def play(self, engine, card_id, speed=None):
        action = next(
            item for item in engine.legal_actions('p1')
            if item['type'] == 'play_combo_card'
            and item['payload']['card_instance_id'] == card_id
            and (speed is None or item['payload']['combo_speed'] == speed)
        )
        engine.submit_action('p1', action['action_id'], {}, command_id=f'play-{card_id}-{len(engine.events)}')

    def assert_reuses_fortissimo(self, definition):
        engine = self.build(definition)
        self.play(engine, 'diver')
        decision = engine.engine_state['pending_decision']
        self.assertEqual(decision['kind'], 'optional_effect')
        engine._submit_decision('p1', decision['id'], ['accept'])
        engine._continue()
        self.assertEqual(engine.engine_state.get('step'), 'combo')
        # 재사용은 원래 속도(8)에서 다시 고른다. 앞서 고른 9속도에 묶이지 않는다.
        speeds = sorted(
            item['payload']['combo_speed'] for item in engine.legal_actions('p1')
            if item['type'] == 'play_combo_card'
            and item['payload']['card_instance_id'] == 'fort'
        )
        self.assertEqual(speeds, [8])
        self.play(engine, 'fort', 8)
        used = [
            event['payload']['damage'] for event in engine.events
            if event['type'] == 'combo_card_used'
            and event['payload']['card_instance_id'] == 'fort'
        ]
        # 원래 데미지 700에서 5콤보 보정 400만 뺀다(2콤보 때 받은 보정은 다시 빼지 않는다).
        self.assertEqual(used, [300])
        self.assertIsNotNone(engine._find_card('fort', owner='p1', zone='hand'))
        self.assertTrue(any(event['type'] == 'combo_ended' for event in engine.events))

    def test_draft_reuses_second_combo_technique(self):
        from .game.drafts import build_effect_draft

        self.assert_reuses_fortissimo(build_effect_draft('CRS-AT-037', DIVERTISSEMENT_TEXT))

    def test_published_definition_without_allow_reuse_still_reuses(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0075_divertissement_reuses_used_combo')
        definition = build_effect_draft('CRS-AT-037', DIVERTISSEMENT_TEXT)
        legacy = copy.deepcopy(definition)
        grant = legacy['abilities'][1]['effects'][1]
        for key in migration.REUSE:
            grant.pop(key)
        self.assertNotIn('allow_reuse', grant)
        self.assert_reuses_fortissimo(legacy)

    def test_migration_adds_reuse_permission(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0075_divertissement_reuses_used_combo')
        definition = build_effect_draft('CRS-AT-037', DIVERTISSEMENT_TEXT)
        legacy = copy.deepcopy(definition)
        for key in migration.REUSE:
            legacy['abilities'][1]['effects'][1].pop(key)

        class Card:
            code = 'CRS-AT-037'
            effect_revision = 1

            def __init__(self, value):
                self.effect_definition = value

            def save(self, update_fields):
                self.saved = True

        card = Card(legacy)
        apps = SimpleNamespace(get_model=lambda *_: SimpleNamespace(
            objects=SimpleNamespace(filter=lambda **_: [card]),
        ))
        migration.forwards(apps, None)
        self.assertEqual(card.effect_definition, definition)
        self.assertEqual(
            list(card.effect_definition['abilities'][1]['effects'][1]),
            list(definition['abilities'][1]['effects'][1]),
        )
        migration.backwards(apps, None)
        self.assertEqual(card.effect_definition, legacy)


class JamDayOpponentCatchHitTests(SimpleTestCase):
    """잼 데이 ③은 상대가 캐치로 히트해도 세트된 카드만 리스트로 보낸다.

    리플레이 GmAN…: 상대가 캐치한 기술에 맞으면 "사용한 기술"이 정해지지 않아 레디한 기술까지
    리스트로 갔고, 리스트의 모든 카드가 배틀 페이즈 동안 패로 갈 수 없게 되었다.
    """

    def catch_hit(self, *, attached):
        from .game.drafts import build_effect_draft

        passive = attack('jam-day', 'p1', code='DFR-PS-001')
        passive['type'] = '패시브'
        host = attack('host', 'p1', code='HOST', frame=8)
        staged = attack('staged', 'p1', code='STAGED', frame=6)
        listed = attack('listed', 'p1', code='LISTED', frame=6)
        used = defense('used', 'p2')
        caught = attack('caught', 'p2', code='CAUGHT', frame=5, damage=300, hit='2')
        for card in (host, staged, listed):
            card['character_key'] = 'cmyk'
        if attached:
            staged.update({
                'attached_to': 'host', 'attachment_expires': 'battle',
                'return_to_hand_on_attachment_expiry': True,
            })
        state = base_state([], [caught])
        state['phase'] = 'battle'
        state['players']['p1']['zones'].update({
            'passive': [passive], 'list': [listed],
            'battle': [host, staged] if attached else [host],
        })
        state['players']['p2']['zones']['battle'] = [used]
        release = ruleset(passive, host, staged, listed, used, caught)
        release['cards']['DFR-PS-001']['effect_definition'] = build_effect_draft(
            'DFR-PS-001', MutualHitOpponentHitTests.JAM_DAY_TEXT, qna_ids=[696, 697],
        )
        engine = AutomaticGameEngine(state, release, seed='jam-day-catch')
        engine.engine_state.update({
            'step': 'catch',
            'battle': {
                'p1': {'card': copy.deepcopy(host), 'instance_id': 'host'},
                'p2': {'card': copy.deepcopy(used), 'instance_id': 'used'},
            },
            'catch': {'owner': 'p2', 'source': 'fp', 'allow_zones': ['hand'], 'max_speed': 8},
        })
        engine._play_catch('p2', 'caught')
        engine._continue()
        self.assertEqual(engine.state['players']['p1']['hp'], 4700)
        moved = [
            event['payload']['card_instance_id'] for event in engine.events
            if event['type'] == 'card_moved' and event['payload'].get('reason') == 'effect'
        ]
        return engine, moved

    def test_readied_technique_returns_to_hand_after_catch(self):
        engine, moved = self.catch_hit(attached=False)

        self.assertEqual(moved, [])
        self.assertIsNotNone(engine._find_card('host', owner='p1', zone='hand'))
        self.assertFalse(engine._find_card('listed').get('move_to_hand_blocked_until'))

    def test_only_set_card_goes_to_list(self):
        engine, moved = self.catch_hit(attached=True)

        self.assertEqual(moved, ['staged'])
        self.assertIsNotNone(engine._find_card('staged', owner='p1', zone='list'))
        self.assertIsNotNone(engine._find_card('host', owner='p1', zone='hand'))

    def test_attached_selector_without_host_selects_nothing(self):
        engine, _moved = self.catch_hit(attached=False)
        for key in ('attached_to_event', 'attached_to_source'):
            self.assertEqual(engine.selector_options(
                {'kind': 'card', 'player': {'controller': True}, 'zones': ['hand', 'list'], key: True},
                {'controller': 'p1'},
            ), [])


class ViciousBiteAgainstDefenseTests(SimpleTestCase):
    """제보 #68: 수비 기술은 속도가 없으므로(Q&A 112) 비셔스 바이트 ①의 "5속도 이하"가 아니다."""

    TEXT = (
        '이 기술은 <7속도 이하> 기술만 회피한다. \n'
        '①판정 전, 상대 기술이 <5속도 이하>일 경우 이 기술의 특수 판정을 <중단 회피>로 변경한다. \n'
        '②카운터 시, 상대 기술에 <손>판정이 있을 경우 이 기술의 데미지+200'
    )

    def special_after_battle_start(self, opposing):
        from .game.drafts import build_effect_draft

        bite = attack('bite', 'p1', code='CB03-AT-035', frame=10, damage=400)
        bite['special'] = '상단 회피'
        rules = ruleset(bite, opposing)
        rules['cards']['CB03-AT-035']['effect_definition'] = build_effect_draft('CB03-AT-035', self.TEXT)
        engine = AutomaticGameEngine.initialize(
            base_state([bite], [opposing]), rules, seed='vicious-bite', run_startup=False,
        )
        for role in ('p1', 'p2'):
            action = next(a for a in engine.legal_actions(role) if a['type'] == 'pass_phase')
            engine.submit_action(role, action['action_id'])
        for role, card_id in (('p1', 'bite'), ('p2', opposing['instance_id'])):
            action = next(
                a for a in engine.legal_actions(role)
                if a['type'] == 'ready_card' and a['payload'].get('card_instance_id') == card_id
            )
            engine.submit_action(role, action['action_id'])
        return [
            event['payload']['after'] for event in engine.events
            if event['type'] == 'judgment_modified' and event['payload'].get('field') == 'special'
        ]

    def test_defense_technique_keeps_printed_judgment(self):
        self.assertEqual(self.special_after_battle_start(defense('guard', 'p2')), [])

    def test_five_speed_attack_still_changes_judgment(self):
        self.assertEqual(
            self.special_after_battle_start(attack('fast', 'p2', frame=5)), ['중단 회피'],
        )


class EndlessBallareReturnsReadyCardsTests(SimpleTestCase):
    """엔드리스 발라레 ②로 레디를 다시 진행하면 레디한 기술은 패, 콤보에 쓴 기술은 리스트로 간다.

    제보 #64·#67: 상대가 레디한 수비 기술이 리스트로 내려가 획득 후보가 되었다(Q-AUTO-039).
    """

    def play(self):
        from .game.drafts import build_effect_draft

        endless = attack('endless', 'p1', code='DFR-AT-020', frame=9, damage=100, hit='콤보')
        endless['name'] = '엔드리스 발라레'
        second = attack('second', 'p1', code='SECOND', frame=5, damage=400)
        third = attack('third', 'p1', code='THIRD', frame=6, damage=400)
        guard = defense('guard', 'p2', top=None, mid=None, bottom=None)
        listed = attack('listed', 'p2', code='LISTED')
        state = base_state([endless, second, third], [guard])
        state['players']['p1']['hp'] = 3000
        state['players']['p2']['zones']['list'] = [listed]
        release = ruleset(endless, second, third, guard, listed)
        release['cards']['DFR-AT-020']['effect_definition'] = build_effect_draft(
            'DFR-AT-020', ENDLESS_BALLARE_TEXT,
        )
        engine = AutomaticGameEngine.initialize(state, release, seed='ballare-ready', run_startup=False)

        def act(role, kind, card_id=None):
            action = next(
                item for item in engine.legal_actions(role)
                if item['type'] == kind and (
                    card_id is None or item['payload'].get('card_instance_id') == card_id
                )
            )
            engine.submit_action(role, action['action_id'])

        act('p1', 'pass_phase')
        act('p2', 'pass_phase')
        act('p1', 'ready_card', 'endless')
        act('p2', 'ready_card', 'guard')
        act('p1', 'select_combo_first', 'second')
        act('p1', 'select_combo_followup', 'third')
        if engine.engine_state.get('combo'):
            act('p1', 'end_combo')
        options = {}
        while engine.engine_state.get('pending_decision'):
            decision = engine.engine_state['pending_decision']
            options[decision['owner']] = [option['id'] for option in decision['options']]
            engine._submit_decision(decision['owner'], decision['id'], [])
            engine._continue()
        return engine, options

    def test_readied_defense_returns_to_hand_and_can_be_readied_again(self):
        engine, options = self.play()

        self.assertEqual(options['p2'], ['listed'])
        self.assertEqual(engine.state['phase'], 'ready')
        self.assertIsNotNone(engine._find_card('guard', owner='p2', zone='hand'))
        self.assertIn('guard', [
            item['payload'].get('card_instance_id') for item in engine.legal_actions('p2')
            if item['type'] == 'ready_card'
        ])
        for used in ('endless', 'second', 'third'):
            self.assertIsNotNone(engine._find_card(used, owner='p1', zone='list'), used)

    def test_migration_removes_and_restores_the_list_step(self):
        import importlib

        from .game.drafts import build_effect_draft

        migration = importlib.import_module('card.migrations.0078_endless_ballare_keeps_battle_cards')
        definition = build_effect_draft('DFR-AT-020', ENDLESS_BALLARE_TEXT)
        effects = next(
            ability for ability in definition['abilities'] if ability['id'] == 'dfr-at-020-n2'
        )['effects']
        legacy = migration.with_clear(effects)
        self.assertEqual(len(legacy), len(effects) + 1)
        self.assertEqual(legacy[1], migration.CLEAR_BATTLE)
        self.assertEqual(migration.without_clear(legacy), effects)
        self.assertEqual(migration.without_clear(effects), effects)


class ContinuousJudgmentLogTests(SimpleTestCase):
    """지속 효과가 바꾼 판정은 상태가 바뀔 때마다 다시 적용되지만, 기록은 바뀐 때 한 번만 남긴다."""

    FUNKY = '①[[state:down_stance]]: 이 기술의 속도가 2 빨라지고 히트 판정 및 카운터 판정이 〈+2〉로 변경된다.'

    def ready_funky(self, *, opposing=None, passive=None):
        from .game.drafts import build_effect_draft

        funky = attack('funky', 'p1', code='CRS-AT-026', frame=5, hit='3', counter='4')
        opposing = opposing or attack('slow', 'p2', frame=9)
        rules = ruleset(funky, opposing, *([passive] if passive else []))
        rules['cards']['CRS-AT-026']['effect_definition'] = build_effect_draft('CRS-AT-026', self.FUNKY)
        state = base_state([funky], [opposing])
        state['players']['p1']['passive_state']['down_stance'] = {'value': True}
        if passive:
            rules['cards'][passive['code']]['effect_definition'] = {'schema_version': 1, 'abilities': [{
                'id': 'remove-special', 'kind': 'effect', 'mode': 'continuous', 'timing': 'function',
                'active_zones': ['passive'],
                'effects': [{
                    'op': 'modify_judgment', 'player': {'opponent': True}, 'field': 'special',
                    'value': '', 'mode': 'clear', 'duration': 'continuous', 'scope': 'all_zones',
                }],
            }]}
            state['players']['p1']['zones']['passive'] = [passive]
        engine = AutomaticGameEngine.initialize(state, rules, seed='judgment-log', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'funky')
        _act(engine, 'p2', 'ready_card', opposing['instance_id'])
        return engine

    def changes(self, engine):
        return [
            (event['payload']['card_instance_id'], event['payload']['field'], event['payload']['after'])
            for event in engine.events if event['type'] == 'judgment_modified'
        ]

    def test_each_change_is_logged_once_through_the_battle(self):
        engine = self.ready_funky()

        self.assertNotEqual(engine.state['phase'], 'ready')
        self.assertEqual(self.changes(engine), [('funky', 'hit', '+2'), ('funky', 'counter', '+2')])
        self.assertEqual([
            event['payload']['amount'] for event in engine.events
            if event['type'] == 'fp_changed' and event['payload'].get('source') == 'judgment' and event['actor'] == 'p1'
        ], [2])

    def test_clearing_an_empty_judgment_is_not_logged(self):
        passive = {**attack('curtain', 'p1'), 'type': '특성'}
        for special, expected in ((None, []), ('상단 회피', [('slow', 'special', '')])):
            with self.subTest(special=special):
                engine = self.ready_funky(opposing=attack('slow', 'p2', frame=9, special=special), passive=passive)
                self.assertEqual([item for item in self.changes(engine) if item[1] == 'special'], expected)

    def test_change_is_logged_again_after_it_ended(self):
        engine = self.ready_funky()
        funky = engine._find_card('funky') or attack('funky', 'p1', code='CRS-AT-026', hit='3', counter='4')
        funky.update({'hit': '3', 'counter': '4'})
        engine.move_card('funky', 'battle', to_player='p1', reason='test')
        state = engine.state['players']['p1']['passive_state']
        entry = {'instance_id': 'funky', 'card': copy.deepcopy(engine._find_card('funky'))}
        engine.engine_state['battle'] = {'p1': entry}
        engine.engine_state.pop('announced_judgments', None)
        engine.events.clear()

        logged = []
        for active in (True, True, False, False, True, True):
            state['down_stance'] = {'value': active}
            engine._refresh_continuous_rules()
            self.assertEqual(entry['card']['hit'], '+2' if active else '3')
            logged.append(len(self.changes(engine)))
        self.assertEqual(logged, [2, 2, 2, 2, 4, 4])


class ContinuousJudgmentOverwriteTests(SimpleTestCase):
    """발동한 효과가 바꾼 판정을 지속 효과가 다시 덮어쓰지 않는다.

    제2회 뉴-네오 LCDCS 5라운드(세션 3731, 2게임 23턴): 「조화」의 수류포(히트 <콤보>)를 스트리트 룰이
    상쇄해 <-5>로 바꾸고 5FP를 잃었는데, 곧바로 수류포의 지속 효과가 <콤보>로 되돌려 콤보 타임이 열렸다.
    """

    @staticmethod
    def continuous(field, value, state='harmony', **extra):
        return {'schema_version': 1, 'abilities': [{
            'id': f'continuous-{field}', 'kind': 'effect', 'mode': 'continuous', 'timing': 'function',
            'condition': {'op': 'has_state', 'player': {'controller': True}, 'state': state},
            'effects': [{
                'op': 'modify_judgment', 'player': {'controller': True}, 'field': field,
                'value': value, 'duration': 'continuous', **extra,
            }],
        }]}

    @staticmethod
    def timed(event, field, value, **extra):
        return {'schema_version': 1, 'abilities': [{
            'id': f'timed-{field}', 'kind': 'effect', 'mode': 'mandatory', 'timing': event,
            'active_zones': ['battle'], 'trigger': {'event': event},
            'effects': [{
                'op': 'modify_judgment', 'player': {'opponent': True}, 'field': field, 'value': value, **extra,
            }],
        }]}

    def battle(self, mine, mine_rule, other, other_rule, *, state='harmony', followups=(), foe_followups=()):
        rules = ruleset(mine, other, *followups, *foe_followups)
        rules['cards'][mine['code']]['effect_definition'] = mine_rule
        rules['cards'][other['code']]['effect_definition'] = other_rule
        document = base_state([mine, *followups], [other, *foe_followups])
        document['players']['p1']['passive_state'][state] = {'value': True}
        engine = AutomaticGameEngine.initialize(document, rules, seed='judgment-overwrite', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', mine['instance_id'])
        _act(engine, 'p2', 'ready_card', other['instance_id'])
        return engine

    def changes(self, engine, instance_id, field):
        return [
            (event['payload']['before'], event['payload']['after']) for event in engine.events
            if event['type'] == 'judgment_modified'
            and event['payload']['card_instance_id'] == instance_id and event['payload']['field'] == field
        ]

    def followups(self):
        return [
            attack('first', 'p1', code='FIRST', frame=9), attack('second', 'p1', code='SECOND', frame=10),
        ]

    def test_clash_change_is_kept_and_opens_no_combo_time(self):
        for value, fp in (('-5', -5), ('+6', 6)):
            with self.subTest(value=value):
                engine = self.battle(
                    attack('flow', 'p1', code='PMP-AT-038', frame=8, damage=0, hit='0'),
                    self.continuous('hit', '콤보'),
                    {**defense('rule', 'p2', top='상쇄'), 'code': 'LMI-AT-020'},
                    self.timed('clash', 'hit', value), followups=self.followups(),
                )
                self.assertEqual(self.changes(engine, 'flow', 'hit'), [('0', '콤보'), ('콤보', value)])
                self.assertEqual([
                    event['payload']['amount'] for event in engine.events
                    if event['type'] == 'fp_changed' and event['actor'] == 'p1'
                    and event['payload'].get('source') == 'judgment'
                ], [fp])
                self.assertNotIn('combo_started', [event['type'] for event in engine.events])
                self.assertFalse(any(
                    action['type'] == 'select_combo_first' for action in engine.legal_actions('p1')
                ))

    def test_unchanged_combo_judgment_still_opens_combo_time(self):
        engine = self.battle(
            attack('flow', 'p1', code='PMP-AT-038', frame=8, damage=0, hit='0'),
            self.continuous('hit', '콤보'),
            defense('rule', 'p2', top='상쇄'), {'schema_version': 1, 'abilities': []},
            followups=self.followups(),
        )
        self.assertTrue(any(
            action['type'] == 'select_combo_first' for action in engine.legal_actions('p1')
        ))

    def test_special_judgment_changed_before_judgment_decides_the_result(self):
        # 크레센트 ①: 「차지」 루시드 디거의 <중단 회피>를 <중단 상쇄>로 바꾸면 회피가 아니라 상쇄다.
        engine = self.battle(
            attack('digger', 'p1', code='ST2-006', frame=10, position='상단', special='하단 회피'),
            self.continuous('special', '중단 회피', state='charge'),
            attack('crescent', 'p2', code='AWL-AT-005', frame=7, position='중단'),
            self.timed('before_judgment', 'special', '중단 상쇄'), state='charge',
        )
        self.assertEqual(
            self.changes(engine, 'digger', 'special'),
            [('하단 회피', '중단 회피'), ('중단 회피', '중단 상쇄')],
        )
        [judged] = [event for event in engine.events if event['type'] == 'battle_judged']
        self.assertEqual(judged['payload']['result'], {'p1': 'clash', 'p2': 'clash'})

    def in_battle(self):
        engine = self.battle(
            attack('flow', 'p1', code='PMP-AT-038', frame=8, hit='0'), self.continuous('hit', '콤보'),
            defense('rule', 'p2', top='상쇄'), {'schema_version': 1, 'abilities': []},
        )
        flow = engine._find_card('flow')
        flow['hit'] = '0'
        engine.move_card('flow', 'battle', to_player='p1', reason='test')
        entry = {'instance_id': 'flow', 'card': copy.deepcopy(engine._find_card('flow'))}
        engine.engine_state['battle'] = {'p1': entry}
        engine.engine_state.update({'temporary_judgments': [], 'continuous_judgments': {}})
        harmony = engine.state['players']['p1']['passive_state'].setdefault('harmony', {})
        return engine, entry['card'], harmony

    def test_changed_judgment_stays_when_the_condition_toggles(self):
        engine, card, harmony = self.in_battle()
        for start in (True, False):
            with self.subTest(harmony_before_change=start):
                harmony['value'] = start
                engine._refresh_continuous_rules()
                self.assertEqual(card['hit'], '콤보' if start else '0')
                engine.modify_judgment('p1', 'hit', '-5', source='rule', effect_controller='p2')
                for active in (True, False, True):
                    harmony['value'] = active
                    engine._refresh_continuous_rules()
                    self.assertEqual(card['hit'], '-5')
                # 화면에 보이는 배틀 존의 카드도 같은 판정을 보이고, 끝나면 인쇄된 판정으로 돌아간다.
                self.assertEqual(engine._find_card('flow')['hit'], '-5')
                engine._expire_temporary_judgments('battle')
                self.assertEqual(engine._find_card('flow')['hit'], '0')
                self.assertEqual(card['hit'], '0')
                engine._refresh_continuous_rules()
                self.assertEqual(card['hit'], '콤보')

    def test_same_value_from_an_effect_survives_the_end_of_the_condition(self):
        engine, card, harmony = self.in_battle()
        harmony['value'] = True
        engine._refresh_continuous_rules()
        engine.modify_judgment('p1', 'hit', '콤보', source='other')
        harmony['value'] = False
        engine._refresh_continuous_rules()
        self.assertEqual(card['hit'], '콤보')
        engine._expire_temporary_judgments('battle')
        self.assertEqual(card['hit'], '0')

    def test_constant_removal_still_removes_a_judgment_gained_later(self):
        # 「장막을 두른 칼날」: 나중에 얻은 특수 판정도 제거한다(Q&A 552).
        passive = {**attack('curtain', 'p2', code='CURTAIN'), 'type': '특성'}
        mine = attack('gain', 'p1', code='GAIN', frame=8)
        foe = attack('foe', 'p2', code='FOE', frame=9)
        rules = ruleset(mine, foe, passive)
        gained = self.timed('before_judgment', 'special', '중단 회피', mode='append')
        gained['abilities'][0]['effects'][0]['player'] = {'controller': True}
        rules['cards']['GAIN']['effect_definition'] = gained
        curtain = self.continuous('special', '', mode='clear', scope='all_zones')
        curtain['abilities'][0].update({'condition': None, 'active_zones': ['passive']})
        curtain['abilities'][0]['effects'][0]['player'] = {'opponent': True}
        rules['cards']['CURTAIN']['effect_definition'] = curtain
        document = base_state([mine], [foe])
        document['players']['p2']['zones']['passive'] = [passive]
        engine = AutomaticGameEngine.initialize(document, rules, seed='curtain', run_startup=False)
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'gain')
        _act(engine, 'p2', 'ready_card', 'foe')
        self.assertEqual(self.changes(engine, 'gain', 'special')[-1], ('중단 회피', ''))

    def test_cancelled_side_leaves_combo_time_when_only_the_opponent_keeps_it(self):
        # 모라스는 자신의 히트 판정도 <콤보>라 상쇄 뒤 모라스 쪽 콤보 타임만 남는다.
        engine = self.battle(
            attack('dragon', 'p1', code='UNC-AT-003', frame=7, hit='0'), self.continuous('hit', '콤보'),
            attack('moras', 'p2', code='CRS-AT-040', frame=12, hit='콤보', special='상단 상쇄'),
            self.timed('clash', 'hit', '+0'), foe_followups=[
                attack('foe-first', 'p2', code='FOE-FIRST', frame=13),
                attack('foe-second', 'p2', code='FOE-SECOND', frame=14),
            ],
        )
        [judged] = [event for event in engine.events if event['type'] == 'battle_judged']
        self.assertEqual(judged['payload']['result'], {'p1': 'clash', 'p2': 'clash'})
        self.assertEqual(self.changes(engine, 'dragon', 'hit'), [('0', '콤보'), ('콤보', '+0')])
        self.assertEqual(engine.engine_state.get('combo_time_sides'), ['p2'])


class ClimaxComboBonusExpiryTests(SimpleTestCase):
    """클라이막스! ②의 "이번 턴 콤보 타임 중" 데미지+100은 콤보 타임이 없었어도 그 배틀과 함께 끝난다."""

    TEXT = (
        '이 기술은 자신의 체력이 2500 이하일 경우에만 사용할 수 있다.\n'
        '상대는 이 기술을 회피할 수 없다.\n'
        '①히트 및 카운터 시, 패에서 <[[character:cmyk]]> 기술 1장을 이 기술에 세트할 수 있다.\n'
        '그 경우, 이번 턴 콤보 타임 중 속도를 무시하고 기술을 사용할 수 있다.\n'
        '②사용 후, 이번 턴 콤보 타임 중 사용하는 <[[character:cmyk]]> 기술 데미지+100 '
        '그 후, 콤보 타임 종료 시 이 기술을 브레이크한다.'
    )

    def make_engine(self, *, hit):
        from .game.drafts import build_effect_draft

        climax = attack('climax', 'p1', code='DFR-AT-001', frame=5, damage=500, hit=hit, counter=hit)
        cards = [climax] + [attack(name, 'p1', frame=frame, damage=300) for name, frame in (('second', 6), ('third', 7))]
        for card in cards:
            card['character_key'] = 'cmyk'
        foes = [attack(f'slow-{number}', 'p2', frame=11) for number in range(3)]
        rules = ruleset(*cards, *foes)
        for card in cards:
            rules['cards'][card['code']]['character_key'] = 'cmyk'
        rules['cards']['DFR-AT-001']['effect_definition'] = build_effect_draft('DFR-AT-001', self.TEXT)
        state = base_state(cards, foes)
        state['players']['p1']['hp'] = 2000
        return AutomaticGameEngine.initialize(state, rules, seed='climax-bonus', run_startup=False)

    def advance(self, engine, stop, *, prefer=()):
        """``stop``이 참이 될 때까지 고를 것은 거절하고 넘긴다. ``prefer``의 행동은 있으면 먼저 한다."""
        for _ in range(60):
            if stop(engine):
                return
            decision = engine.engine_state.get('pending_decision')
            if decision:
                options = [option['id'] for option in decision.get('options') or []]
                picked = ['decline'] if 'decline' in options else options[:decision.get('min', 0) or 0]
                engine._submit_decision(decision['owner'], decision['id'], picked)
                engine._continue()
                continue
            for role, kinds in [(role, kinds) for kinds in (prefer, (
                'end_combo', 'decline_catch', 'pass_phase', 'skip_get', 'select_get_card',
            )) for role in ('p1', 'p2')]:
                action = next((a for a in engine.legal_actions(role) if a['type'] in kinds), None)
                if action:
                    engine.submit_action(role, action['action_id'])
                    break
            else:
                self.fail((engine.state['phase'], [a['type'] for r in ('p1', 'p2') for a in engine.legal_actions(r)]))
        self.fail('끝나지 않았습니다.')

    def bonuses(self, engine):
        return [item for item in engine.engine_state['modifiers'] if item.get('source_code') == 'DFR-AT-001'
                and item.get('stat') == 'damage']

    def use_climax(self, engine, foe):
        self.advance(engine, lambda e: e.state['phase'] == 'ready')
        _act(engine, 'p1', 'ready_card', 'climax')
        _act(engine, 'p2', 'ready_card', foe)

    def test_bonus_without_combo_time_does_not_reach_the_next_turn(self):
        engine = self.make_engine(hit='5')
        for number in range(3):
            self.use_climax(engine, f'slow-{number}')
            self.advance(engine, lambda e: e.state['phase'] not in {'ready', 'battle'})
            self.assertEqual(self.bonuses(engine), [])

        self.assertEqual([
            event['payload']['amount'] for event in engine.events
            if event['type'] == 'damage_dealt' and event['payload'].get('source') == 'battle'
        ], [500, 500, 500])

    def test_bonus_still_applies_during_combo_time(self):
        engine = self.make_engine(hit='콤보')
        self.use_climax(engine, 'slow-0')
        self.advance(engine, lambda e: any(a['type'] == 'select_combo_first' for a in e.legal_actions('p1')))

        self.assertEqual(len(self.bonuses(engine)), 1)
        self.assertEqual(engine.card_stat(engine._find_card('second'), 'damage', 'p1'), 400)
        self.advance(engine, lambda e: e.state['phase'] not in {'ready', 'battle'}, prefer=(
            'select_combo_first', 'select_combo_followup',
        ))
        self.assertEqual(self.bonuses(engine), [])


class SetTechniqueComboTests(SimpleTestCase):
    """잼 데이 ② "세트된 기술만 콤보에 사용할 수 있다": 슬랩&크래시 ③으로 레디한 기술이 아닌 배틀 존의
    CMYK 기술에 세트한 카드로도 콤보를 잇는다. 세트되지 않은 카드는 전과 같이 쓸 수 없다."""

    def play(self, *, host_pick, order, climax=False, new_card_frame=11):
        """3장을 세트한 기술로 콤보를 열고, 콤보에 쓴 슬랩&크래시로 리스트의 카드를 ``host_pick``에 세트한다.

        ``order``대로 콤보를 잇는다. (콤보에 쓴 카드, 한 번이라도 고를 수 있던 카드)를 돌려준다.
        """
        from .game.drafts import build_effect_draft

        code = 'DFR-AT-001' if climax else 'HOST'
        host = attack('host', 'p1', code=code, frame=8, damage=500, hit='콤보', counter='콤보')
        early = attack('early', 'p1', frame=9)
        slap = attack('slap', 'p1', code='CB03-AT-032', frame=10)
        waiting = attack('waiting', 'p1', frame=12)
        listed = attack('listed', 'p1', frame=new_card_frame)
        spare = attack('spare', 'p1', frame=11)
        foe = attack('foe', 'p2', frame=12)
        passive = {**attack('jam-day', 'p1', code='DFR-PS-001'), 'type': '패시브'}
        cards = [host, early, slap, waiting, listed, spare]
        for position, card in enumerate(cards):
            # 데미지 보정(콤보마다 -100)으로 0이 되면 이을 수 없으므로 넉넉히 준다.
            card.update({'character_key': 'cmyk', 'damage': 700})
            if card in (early, slap, waiting):
                card.update({
                    'attached_to': 'host', 'attachment_expires': 'battle', 'set_order': position,
                    'return_to_hand_on_attachment_expiry': True, 'face_up': True,
                })
        host['face_up'] = foe['face_up'] = True
        rules = ruleset(*cards, foe, passive)
        for card in cards:
            rules['cards'][card['code']]['character_key'] = 'cmyk'
        rules['cards']['DFR-PS-001']['effect_definition'] = build_effect_draft(
            'DFR-PS-001', MutualHitOpponentHitTests.JAM_DAY_TEXT, qna_ids=[696, 697],
        )
        rules['cards']['CB03-AT-032']['effect_definition'] = build_effect_draft(
            'CB03-AT-032', SlapAndCrashJamDaySetHostTests.TEXT,
        )
        if climax:
            rules['cards'][code]['effect_definition'] = build_effect_draft(code, ClimaxComboBonusExpiryTests.TEXT)
        state = base_state([spare], [])
        state['phase'] = 'ready'
        state['players']['p1']['hp'] = 2000
        state['players']['p1']['zones'].update({
            'battle': [host, early, slap, waiting], 'list': [listed], 'passive': [passive],
        })
        state['players']['p2']['zones']['battle'] = [foe]
        engine = AutomaticGameEngine(state, rules, seed='set-combo')
        engine.engine_state['ready_cards'] = {'p1': 'host', 'p2': 'foe'}
        engine._advance_phase('battle')
        engine._continue()
        picks = {'세트 대상': host_pick, '세트할 패': 'listed'}
        remaining = list(order)
        offered = set()
        for _ in range(60):
            decision = engine.engine_state.get('pending_decision')
            if decision:
                options = [str(option['id']) for option in decision['options']]
                chosen = next((
                    card_id for text, card_id in picks.items() if decision['prompt'].startswith(text)
                ), 'accept' if 'accept' in options else options[0])
                engine._submit_decision(decision['owner'], decision['id'], [chosen])
                engine._continue()
                continue
            legal = {
                action['payload'].get('card_instance_id'): action for action in engine.legal_actions('p1')
                if action['type'] in {'select_combo_first', 'select_combo_followup', 'play_combo_card'}
            }
            offered.update(legal)
            if not remaining or remaining[0] not in legal:
                break
            engine.submit_action('p1', legal[remaining.pop(0)]['action_id'])
        return [
            event['payload']['card_instance_id'] for event in engine.events if event['type'] == 'combo_card_used'
        ], offered

    def test_set_card_continues_the_combo_on_any_host(self):
        order = ['early', 'slap', 'listed', 'waiting']
        for host_pick in ('host', 'slap', 'waiting'):
            with self.subTest(host=host_pick):
                used, offered = self.play(host_pick=host_pick, order=order)
                self.assertEqual(used, order)
                self.assertNotIn('spare', offered)  # 패에 있는, 세트되지 않은 카드

    def test_set_card_continues_the_combo_while_ignoring_speed(self):
        order = ['early', 'slap', 'waiting', 'listed', 'spare']
        for host_pick in ('host', 'slap', 'waiting'):
            with self.subTest(host=host_pick):
                used, _offered = self.play(host_pick=host_pick, order=order, climax=True, new_card_frame=5)
                self.assertEqual(used, order)


class ClimaxCatchBonusTests(SimpleTestCase):
    """Q-AUTO-040: 클라이막스! ②의 +100은 콤보 판정으로 콤보 타임을 여는 캐치에만 붙는다."""

    def caught_damage(self, catch_hit):
        helper = ClimaxComboBonusExpiryTests()
        engine = helper.make_engine(hit='7')
        for card in (engine._find_card('second'), engine.ruleset['cards']['SECOND']):
            card['hit'] = catch_hit
        helper.use_climax(engine, 'slow-0')
        helper.advance(engine, lambda e: any(a['type'] == 'play_catch_card' for a in e.legal_actions('p1')))
        self.assertEqual(len(helper.bonuses(engine)), 1)
        _act(engine, 'p1', 'play_catch_card', 'second')
        return next(
            event['payload']['amount'] for event in engine.events
            if event['type'] == 'damage_dealt' and event['payload'].get('source') == 'catch'
        )

    def test_bonus_needs_a_combo_judgment(self):
        self.assertEqual(self.caught_damage('3'), 300)
        self.assertEqual(self.caught_damage('콤보'), 400)


class PakiDefenseOnlyWhenPlayedTests(SimpleTestCase):
    """파키 디펜스 ②: 이번 배틀에 낸 카드일 때만, 콤보 타임 전체에서 1장만 보정을 무시한다(Q&A 334·542)."""

    PAKI_TEXT = (
        '①상쇄 시 판정에 <콤보>가 없는 공격 기술을 사용했다면 상대의 기술 데미지-500, '
        '그 후 히트 판정을 <-5>로 변경한다. 이번 턴 자신은 캐치할 수 없다.\n'
        '②상대 콤보 시 상대는 콤보 타임 중 사용하는 기술 중 1장은 데미지 보정을 적용하지 않을 수 있다.'
    )

    def make_engine(self, *, paki_zone, opener_code='OPENER', opener_definition=None):
        from .game.drafts import build_effect_draft

        opener = attack('opener', 'p1', code=opener_code, frame=5, hit='콤보', counter='콤보')
        chain = [
            attack(f'chain-{index}', 'p1', code=f'CHAIN-{index}', frame=index + 6, damage=600)
            for index in range(4)
        ]
        paki = defense('paki', 'p2', top=None)
        paki.update({'code': 'ST3-010', 'name': '파키 디펜스'})
        guard = defense('standing-guard', 'p2', top=None)
        guard['code'] = 'STANDING-GUARD'
        definitions = {'ST3-010': build_effect_draft('ST3-010', self.PAKI_TEXT)}
        if opener_definition:
            definitions[opener_code] = opener_definition
        state = base_state([opener, *chain], [guard, paki] if paki_zone == 'hand' else [guard])
        if paki_zone == 'list':
            state['players']['p2']['zones']['list'] = [paki]
        release = ruleset(opener, *chain, paki, guard)
        for code, definition in definitions.items():
            release['cards'][code]['effect_definition'] = definition
        return AutomaticGameEngine.initialize(state, release, seed='paki-played')

    def start_combo(self, engine, defender):
        _act(engine, 'p1', 'pass_phase')
        _act(engine, 'p2', 'pass_phase')
        _act(engine, 'p1', 'ready_card', 'opener')
        _act(engine, 'p2', 'ready_card', defender)
        self.assertIsNotNone(engine.engine_state.get('combo'))

    def play_all_waiving_when_possible(self, engine):
        """이을 수 있는 기술을 차례로 쓰면서, 고를 수 있으면 언제나 보정을 무시한다."""
        for index in range(4):
            actions = [
                action for action in engine.legal_actions('p1')
                if action['type'] in {'select_combo_first', 'select_combo_followup', 'play_combo_card'}
                and action['payload'].get('card_instance_id') == f'chain-{index}'
            ]
            self.assertTrue(actions, index)

            def waives(action):
                value = action['payload'].get('ignore_damage_penalty')
                if value is None:
                    value = (action['payload'].get('proposal') or {}).get('ignore_damage_penalty')
                return any(value) if isinstance(value, list) else bool(value)

            engine.submit_action('p1', max(actions, key=waives)['action_id'])
        return [
            event['payload']['penalty_ignored'] for event in engine.events
            if event['type'] == 'combo_card_used'
        ]

    def resolved(self, engine):
        return sum(
            event['type'] == 'effect_resolved'
            and event['payload'].get('ability_id') == 'st3-010-opponent-combo'
            for event in engine.events
        )

    def test_card_already_in_list_does_not_react(self):
        engine = self.make_engine(paki_zone='list')
        self.start_combo(engine, 'standing-guard')
        self.assertEqual(self.resolved(engine), 0)
        self.assertEqual(self.play_all_waiving_when_possible(engine), [False] * 4)

    def test_played_card_waives_one_card_in_the_whole_combo(self):
        engine = self.make_engine(paki_zone='hand')
        self.start_combo(engine, 'paki')
        self.assertEqual(self.resolved(engine), 1)
        self.assertEqual(self.play_all_waiving_when_possible(engine), [True, False, False, False])

    def test_played_card_sent_to_list_before_combo_still_reacts(self):
        engine = self.make_engine(paki_zone='hand', opener_code='SENDS-TO-LIST', opener_definition={
            'schema_version': 1, 'abilities': [{
                'id': 'sends-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'hit',
                'active_zones': ['battle'], 'trigger': {'event': 'hit'},
                'effects': [{'op': 'move_card', 'card_instance_id': 'paki', 'to_zone': 'list'}],
            }],
        })
        self.start_combo(engine, 'paki')
        self.assertIsNotNone(engine._find_card('paki', owner='p2', zone='list'))
        self.assertEqual(self.resolved(engine), 1)

    def test_waiver_does_not_spend_raging_punch(self):
        """레이징 펀치 ②와 겹치면 대가 없는 파키 디펜스를 먼저 쓰고, 두 장까지 무시할 수 있다."""
        engine = self.make_engine(paki_zone='hand', opener_code='WAIVES', opener_definition={
            'schema_version': 1, 'abilities': [{
                'id': 'waives-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'combo',
                'active_zones': ['battle'], 'trigger': {'event': 'combo'},
                'condition': {
                    'op': 'equals', 'left': 'context.event_card_instance_id',
                    'right': {'path': 'context.source_card_instance_id'},
                },
                'effects': [{
                    'op': 'modify_combo', 'player': {'controller': True},
                    'optional_ignore_damage_penalty': True, 'skip_get_on_use': True,
                    'usage_key': 'waives', 'usage_scope': 'battle', 'max_uses': 1, 'duration': 'combo',
                }],
            }],
        })
        self.start_combo(engine, 'paki')
        actions = [
            action for action in engine.legal_actions('p1')
            if action['type'] == 'select_combo_first'
            and action['payload']['card_instance_id'] == 'chain-0'
            and action['payload']['ignore_damage_penalty']
        ]
        engine.submit_action('p1', actions[0]['action_id'])
        _act(engine, 'p1', 'select_combo_followup', 'chain-1')
        self.assertFalse((engine.engine_state.get('skip_get') or {}).get('p1'))
        self.assertIn(True, [
            action['payload']['ignore_damage_penalty'][0] for action in engine.legal_actions('p1')
            if action['type'] == 'play_combo_card'
        ])


class TakenCardSourceTests(SimpleTestCase):
    """상대가 패로 가져간 카드 창: card_moved가 원인 카드를 알려 준다(docs/PLAY_PROTOCOL.md)."""

    def setUp(self):
        self.source = attack('taken-source', 'p1', code='TAKEN-SOURCE')
        self.card = attack('taken-card', 'p1', code='TAKEN-CARD')
        self.other = attack('taken-other', 'p1', code='TAKEN-OTHER')
        self.engine = AutomaticGameEngine.initialize(
            base_state([self.source, self.card, self.other], [defense('taken-p2', 'p2')]),
            ruleset(self.source, self.card, self.other), seed='taken-source',
        )
        self.engine.move_card('taken-card', 'list')
        self.engine.move_card('taken-other', 'list')

    def moved(self):
        return next(event for event in reversed(self.engine.events) if event['type'] == 'card_moved')

    def test_effect_names_its_public_source_card(self):
        self.engine.move_card('taken-source', 'lumen')
        self.engine.move_card('taken-card', 'hand', reason='effect', effect_source='taken-source')
        event = self.moved()
        self.assertEqual(event['visibility'], 'public')
        self.assertTrue(event['payload']['revealed'])
        self.assertEqual(event['payload']['source_card']['code'], 'TAKEN-SOURCE')
        self.engine.draw_cards('p1', 1, cause='taken-source')
        self.assertEqual(self.moved()['payload']['source_card']['code'], 'TAKEN-SOURCE')

    def test_hidden_source_and_get_have_no_source_card(self):
        # 패에 있는 카드는 상대에게 비공개다. 발동을 알린 적이 없으면 이름을 알려 주지 않는다.
        self.engine.move_card('taken-card', 'hand', reason='effect', effect_source='taken-source')
        self.assertNotIn('source_card', self.moved()['payload'])
        self.engine.move_card('taken-other', 'hand', to_player='p1', reason='get')
        self.assertNotIn('source_card', self.moved()['payload'])

    def test_source_announced_by_its_effect_is_named_even_in_hand(self):
        self.engine.emit('effect_resolved', 'p1', {'card_instance_id': 'taken-source'})
        self.engine.move_card('taken-card', 'hand', reason='effect', effect_source='taken-source')
        self.assertEqual(self.moved()['payload']['source_card']['code'], 'TAKEN-SOURCE')

    def test_revealed_hand_card_names_its_zone_and_source(self):
        self.engine.move_card('taken-source', 'lumen')
        self.engine.move_card('taken-card', 'hand')
        self.engine.set_card_visibility('taken-card', True, effect_source='taken-source')
        payload = self.engine.events[-1]['payload']
        self.assertEqual((payload['zone'], payload['source_card']['code']), ('hand', 'TAKEN-SOURCE'))
        self.engine.set_card_visibility('taken-card', False, effect_source='taken-source')
        self.assertNotIn('source_card', self.engine.events[-1]['payload'])

    def test_exchange_reveals_only_the_card_that_enters_the_hand(self):
        self.engine.move_card('taken-card', 'side')
        self.assertTrue(self.engine.exchange_cards('taken-source', 'taken-card', reason='effect'))
        events = {
            event['payload']['card_instance_id']: event for event in self.engine.events[-6:]
            if event['type'] == 'card_moved' and event['payload']['reason'] == 'effect'
        }
        self.assertEqual(events['taken-card']['visibility'], 'public')
        self.assertEqual(events['taken-card']['payload']['card_code'], 'TAKEN-CARD')
        self.assertEqual(events['taken-source']['visibility'], 'private')
        self.assertNotIn('card_code', events['taken-source']['payload'])
