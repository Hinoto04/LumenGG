"""가치망 추론(ai_value)과 가치망을 더한 레디 평가(ValueNetReadyEvaluator)."""

import math

from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .game.ai_outcomes import OutcomeTable, TableReadyEvaluator, ValueNetReadyEvaluator
from .game.ai_value import DEFAULT_MODEL_PATH, ValueNet, get_bonus_setting, load_get_bonus, load_value_net
from .test_ai_matrix import ready_engine
from .test_automatic_engine import attack

HP_DIFF = 2  # 스칼라 특징 중 체력 차이(내 체력 비율 − 상대 체력 비율)의 위치


def hp_diff_net(slope=4.0):
    """카드 사전이 비어 있고, 로짓 = slope × 체력 차이인 작은 망."""
    first = [0.0] * 16
    first[HP_DIFF] = slope
    return ValueNet({
        'format': 1,
        'vocab': {'cards': [], 'chars': [], 'counters': []},
        # ReLU를 지나도 음수가 잘리지 않게 첫 층에 5를 더했다가 마지막 층에서 뺀다.
        'layers': [
            {'weight': [first], 'bias': [5.0]},
            {'weight': [[1.0]], 'bias': [0.0]},
            {'weight': [[1.0]], 'bias': [-5.0]},
        ],
    })


def position(my_hp, rival_hp):
    return {
        'turn': 3, 'side': 'p1',
        'me': {'char': '루트', 'hp': my_hp, 'initial_hp': 5000, 'fp': 0, 'hand': ['A'], 'list': []},
        'rival': {'char': '린', 'hp': rival_hp, 'initial_hp': 5000, 'fp': 0, 'hand_size': 4, 'list': []},
    }


class ValueNetTests(SimpleTestCase):
    def test_probability_follows_the_layers(self):
        net = hp_diff_net()

        probability = net.probability(position(5000, 2500))

        self.assertAlmostEqual(probability, 1 / (1 + math.exp(-4.0 * 0.5)))
        self.assertAlmostEqual(net.probability(position(2500, 2500)), 0.5)

    def test_unknown_cards_are_ignored(self):
        net = ValueNet({
            'format': 1, 'vocab': {'cards': ['A'], 'chars': [], 'counters': []},
            'layers': [
                {'weight': [[0.0] * 10 + [0.0] * 16], 'bias': [0.0]},
                {'weight': [[1.0]], 'bias': [0.0]},
                {'weight': [[1.0]], 'bias': [0.0]},
            ],
        })
        row = position(5000, 5000)
        row['me']['hand'] = ['A', 'NEW']

        features = net.features(row)

        # 카드 열은 아는 카드 A 한 장뿐이고, 손패 장수(스칼라)는 모르는 카드까지 센다(학습 쪽과 같음).
        self.assertEqual([key for key in features if key < 10], [0])
        self.assertEqual(features[10 + 7], 2 / 8)

    def test_verify_counts_mismatched_checks(self):
        payload_net = hp_diff_net()
        payload_net.checks = [
            {'position': position(5000, 2500), 'probability': payload_net.probability(position(5000, 2500))},
            {'position': position(5000, 5000), 'probability': 0.9},
        ]

        self.assertEqual(payload_net.verify(), 1)

    def test_rejects_other_formats(self):
        with self.assertRaises(ValueError):
            ValueNet({'format': 99})


class ValueNetEvaluatorTests(SimpleTestCase):
    def test_cell_adds_the_win_probability_change(self):
        fast = attack('fast', 'p1', frame=3, damage=500)
        engine = ready_engine([fast, attack('slow', 'p1', frame=9)], [attack('rival', 'p2', frame=6)])
        observation = engine.observe('p1', include_memory=True)
        action = next(a for a in engine.legal_actions('p1') if a.get('card', {}).get('instance_id') == 'fast')
        rival_card = observation['memory']['rival_hand'][0]
        plain = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())(action, rival_card)
        evaluator = ValueNetReadyEvaluator(observation, 'p1', net=hp_diff_net(), scale=10.0, table=OutcomeTable())

        value = evaluator(action, rival_card)
        _value, mine, mine_gain, theirs_gain = TableReadyEvaluator.outcome(evaluator, action, rival_card)
        later = evaluator.after(mine, rival_card, mine_gain, theirs_gain)

        self.assertLess(later['rival']['hp'], evaluator.position['rival']['hp'])
        self.assertNotIn(fast['code'], later['me']['hand'])
        self.assertGreater(value, plain)
        self.assertAlmostEqual(value - plain, 10.0 * (evaluator.net.probability(later) - evaluator.now))


class ValueNetGetTests(SimpleTestCase):
    """겟 후보마다 "가져온 뒤 국면"을 가치망으로 보고, 승률이 더 오르는 카드에 점수를 더한다."""

    def net_liking(self, code):
        # 손패에 ``code``가 있으면 로짓 +2인 망: 카드 사전 [code], 손패 구역 열 0, 캐릭터 루트·린.
        return ValueNet({
            'format': 1, 'vocab': {'cards': [code], 'chars': ['루트', '린'], 'counters': []},
            'layers': [
                {'weight': [[2.0] + [0.0] * 9 + [0.0] * 4 + [0.0] * 16], 'bias': [0.0]},
                {'weight': [[1.0]], 'bias': [0.0]},
                {'weight': [[1.0]], 'bias': [0.0]},
            ],
        })

    def test_bonus_follows_the_hand_after_the_get(self):
        from .game.ai import _value_get_bonus
        from .test_ai_deck import observation
        from .test_ai_get_threats import get_action

        cards = [attack('jab', 'p1', frame=4), attack('kick', 'p1', frame=6)]
        obs = observation(rival={'hand': []}, my_hand=[], my_list=cards)
        obs['state']['players']['p1']['character'] = {'name': '루트'}
        obs['state']['players']['p2']['character'] = {'name': '린'}
        actions = [get_action(item) for item in cards]

        bonus = _value_get_bonus(obs, 'p1', actions, {'net': self.net_liking('KICK'), 'scale': 10.0})

        self.assertAlmostEqual(bonus['get-jab'], 0.0)
        self.assertAlmostEqual(bonus['get-kick'], 10.0 * (1 / (1 + math.exp(-2.0)) - 0.5))
        self.assertEqual(_value_get_bonus(obs, 'p1', actions, None), {})

    def test_unknown_character_gets_no_bonus(self):
        from .game.ai import _value_get_bonus
        from .test_ai_deck import observation
        from .test_ai_get_threats import get_action

        cards = [attack('kick', 'p1', frame=6)]
        obs = observation(rival={'hand': []}, my_hand=[], my_list=cards)
        obs['state']['players']['p1']['character'] = {'name': '루트'}
        obs['state']['players']['p2']['character'] = {'name': '니아'}

        bonus = _value_get_bonus(obs, 'p1', [get_action(cards[0])], {'net': self.net_liking('KICK'), 'scale': 10.0})

        self.assertEqual(bonus, {})


class ProductionValueNetTests(SimpleTestCase):
    """운영 AI(ai_compute)가 쓰는 설정과 함께 배포하는 모델."""

    def test_bundled_model_matches_training(self):
        net = load_value_net(str(DEFAULT_MODEL_PATH))

        self.assertTrue(net.checks)
        self.assertEqual(net.verify(), 0)
        self.assertNotIn('니아', net.chars)

    def test_on_by_default_with_scale_60(self):
        self.assertEqual(get_bonus_setting(), {'path': str(DEFAULT_MODEL_PATH), 'scale': 60.0})

    @override_settings(LUMEN_AI_VALUE_GET_SCALE=0)
    def test_scale_zero_turns_it_off(self):
        self.assertIsNone(get_bonus_setting())
        self.assertIsNone(load_get_bonus(get_bonus_setting()))

    @override_settings(LUMEN_AI_VALUE_NET='')
    def test_empty_path_turns_it_off(self):
        self.assertIsNone(get_bonus_setting())

    def test_unreadable_model_falls_back(self):
        with self.assertLogs('battlelog.game.ai_value', 'ERROR'):
            self.assertIsNone(load_get_bonus({'path': 'missing-value-net.json', 'scale': 60.0}))

    def test_compute_passes_the_bonus_to_choose_action(self):
        from . import ai_compute

        with patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job):
            job = ai_compute.choose_ai_decision({'role': 'p2'})
        self.assertEqual(job['value_get'], get_bonus_setting())

        with patch('battlelog.game.ai.choose_action', return_value='decided') as choose,                 patch('battlelog.ai_compute._worker_ruleset'),                 patch('battlelog.game.engine.AutomaticGameEngine'),                 patch('battlelog.game.ai_decisions.annotate_effect_codes', return_value={}),                 patch('battlelog.game.ai_outcomes.build_ready_evaluator'):
            ai_compute.compute_decision({
                **job, 'state': {}, 'release_id': 1, 'version': 1, 'now': '2026-12-03T00:00:00Z',
                'engine_seed': 1, 'seed': 1, 'weights': {}, 'profile': None, 'engine_eval': False,
            })
        value_net = choose.call_args.kwargs['value_net']
        self.assertEqual(value_net['scale'], 60.0)
        self.assertIs(value_net['net'], load_value_net(str(DEFAULT_MODEL_PATH)))


def hp_fp_net(hp_slope=4.0, fp_slope=4.0):
    """캐릭터 루트·린을 알고, 로짓 = hp_slope × 체력 차이 + fp_slope × (FP 차이 / 10)인 작은 망."""
    first = [0.0] * 4 + [0.0] * 16
    first[4 + HP_DIFF] = hp_slope
    first[4 + 5] = fp_slope
    return ValueNet({
        'format': 1,
        'vocab': {'cards': [], 'chars': ['루트', '린'], 'counters': []},
        'layers': [
            {'weight': [first], 'bias': [5.0]},
            {'weight': [[1.0]], 'bias': [0.0]},
            {'weight': [[1.0]], 'bias': [-5.0]},
        ],
    })


class ValueNetCatchTests(SimpleTestCase):
    """캐치 뒤 국면(상대 체력 −, 양쪽 FP 0 + 히트 FP)과 거절(FP 우위 유지)을 가치망으로 비교한다."""

    def catch_spot(self, damage, *, rival_hp=5000, hit='2'):
        from .test_ai_deck import observation

        card = attack('jab', 'p1', frame=4, damage=damage, hit=hit)
        obs = observation(rival={'hand': []}, my_hand=[card], rival_hp=rival_hp)
        obs['state']['players']['p1']['character'] = {'name': '루트'}
        obs['state']['players']['p2']['character'] = {'name': '린'}
        obs['state']['players']['p1']['fp'] = 8
        actions = [
            {'type': 'play_catch_card', 'action_id': 'catch-jab', 'card': card},
            {'type': 'decline_catch', 'action_id': 'decline'},
        ]
        obs['legal_actions'] = actions
        return obs, actions

    def test_small_catch_that_throws_away_a_big_fp_lead_is_declined(self):
        from .game.ai import _value_catch_plan, choose_action

        obs, actions = self.catch_spot(100)
        value_net = {'net': hp_fp_net(), 'scale': 0.0, 'catch_scale': 10.0}

        plan = _value_catch_plan(obs, 'p1', actions, value_net)

        # 지금 로짓 4 × 0.8 = 3.2, 캐치 뒤 4 × 0.02 + 4 × 0.2 = 0.88
        self.assertLess(plan['deltas']['catch-jab'], 0)
        self.assertEqual(plan['decline']['type'], 'decline_catch')
        self.assertEqual(choose_action(obs, 'p1', value_net=value_net).action['type'], 'decline_catch')

    def test_catch_that_gains_more_than_the_fp_lead_is_kept(self):
        from .game.ai import _value_catch_plan

        obs, actions = self.catch_spot(1500)
        # FP를 덜 중요하게 보는 망: 지금 0.8, 캐치 뒤 4 × 0.3 + 0.2 = 1.4
        plan = _value_catch_plan(obs, 'p1', actions, {'net': hp_fp_net(fp_slope=1.0), 'scale': 0.0, 'catch_scale': 10.0})

        self.assertGreater(plan['bonus']['catch-jab'], 0)
        self.assertIsNone(plan['decline'])

    def test_lethal_catch_is_never_declined(self):
        from .game.ai import _value_catch_plan

        obs, actions = self.catch_spot(100, rival_hp=100)

        plan = _value_catch_plan(obs, 'p1', actions, {'net': hp_fp_net(hp_slope=0.0), 'scale': 0.0, 'catch_scale': 10.0})

        self.assertIsNone(plan['decline'])

    def test_off_without_catch_scale(self):
        from .game.ai import _value_catch_plan, choose_action

        obs, actions = self.catch_spot(100)
        value_net = {'net': hp_fp_net(), 'scale': 60.0}

        self.assertEqual(_value_catch_plan(obs, 'p1', actions, value_net), {'bonus': {}, 'decline': None, 'deltas': {}})
        self.assertEqual(choose_action(obs, 'p1', value_net=value_net).action['type'], 'play_catch_card')

    @override_settings(LUMEN_AI_VALUE_CATCH_SCALE=30)
    def test_catch_scale_setting_reaches_the_ai(self):
        setting = get_bonus_setting()

        self.assertEqual(setting['catch_scale'], 30.0)
        self.assertEqual(load_get_bonus(setting)['catch_scale'], 30.0)
