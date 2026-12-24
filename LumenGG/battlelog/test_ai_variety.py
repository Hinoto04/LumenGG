"""자기 패턴 숨기기: AI가 최근 자기가 낸 레디 카드를 다시 낼 확률을 낮춘다.

사람 상대 리플레이(2026-12, AI 578판)에서 AI는 직전 턴과 같은 카드를 27% 다시 냈고(사람끼리 15%),
다른 게임 기록으로 만든 빈도표만으로 다음 레디가 36% 맞았다(사람 21%). 판정은 52%로 대등했지만
사람은 AI가 늘 내는 카드를 노려 콤보를 넣었다(LumenConAI research/ai_predictability.py).
"""

from django.test import SimpleTestCase

from .game.ai import _sample_card_action, choose_action
from .game.ai_matrix import own_recent_weights, vary_own_pattern
from .game.ai_player import SAME_TURN_READIES, decide_action, without_worn_readies
from .game.ai_profile import DEFAULT_VARIETY, ProfileError, normalize_profile
from .test_ai_matrix import ready_engine
from .test_automatic_engine import attack


def memory(*codes):
    return {'memory': {'own_recent_readies': list(codes)}}


class OwnRecentWeightTests(SimpleTestCase):
    def test_recent_own_readies_weigh_more(self):
        self.assertEqual(own_recent_weights(memory('B', 'A', 'A'), ['A', 'B', 'C']), [1.5, 0.25, 0.0])

    def test_no_history(self):
        self.assertEqual(own_recent_weights({}, ['A', 'B']), [0.0, 0.0])
        self.assertEqual(own_recent_weights(memory('A'), ['', 'B']), [0.0, 0.0])


class SituationTests(SimpleTestCase):
    """"이럴 때는 늘 이 카드"도 읽힌다: 비슷한 FP 상황에서 냈던 카드도 피한다."""

    def observation(self, *history, lead=0):
        state = {'players': {'p1': {'fp': lead}, 'p2': {'fp': 0}}}
        return {'state': state, 'memory': {'battle_history': [{'me': code, 'me_fp': then, 'rival_fp': 0, 'rival': 'X'} for code, then in history]}}

    def test_the_card_of_this_situation_weighs_more_than_a_later_one(self):
        weights = own_recent_weights(self.observation(('A', 3), ('B', -3), lead=3), ['A', 'B', 'C'], 'p1')

        self.assertGreater(weights[0], weights[1])
        self.assertAlmostEqual(weights[0], 0.85)
        self.assertEqual(weights[2], 0.0)

    def test_the_lead_is_read_from_the_own_seat(self):
        observation = self.observation(('A', -3), lead=3)

        self.assertAlmostEqual(own_recent_weights(observation, ['A'], 'p2')[0], 1.0)      # p2에게는 -3인 상황
        self.assertLess(own_recent_weights(observation, ['A'], 'p1')[0], 0.1)

    def test_battles_without_an_own_card_are_skipped(self):
        observation = self.observation(('A', 0))
        observation['memory']['battle_history'].append({'rival': 'X'})

        self.assertAlmostEqual(own_recent_weights(observation, ['A', ''], 'p1')[0], 0.85)


class VaryOwnPatternTests(SimpleTestCase):
    def test_last_card_loses_probability(self):
        varied = vary_own_pattern([0.5, 0.5], [1.0, 0.0], 0.7)

        self.assertLess(varied[0], 0.4)
        self.assertAlmostEqual(sum(varied), 1.0)

    def test_zero_strength_or_history_keeps_probabilities(self):
        self.assertEqual(vary_own_pattern([0.5, 0.5], [1.0, 0.0], 0.0), [0.5, 0.5])
        self.assertEqual(vary_own_pattern([0.5, 0.5], [0.0, 0.0], 1.0), [0.5, 0.5])

    def test_impossible_options_stay_impossible(self):
        self.assertEqual(vary_own_pattern([1.0, 0.0], [1.0, 0.0], 1.0), [1.0, 0.0])


class ProfileTests(SimpleTestCase):
    def test_default_and_bounds(self):
        self.assertEqual(normalize_profile({})['ready']['variety'], DEFAULT_VARIETY)
        self.assertEqual(normalize_profile({'ready': {'variety': 0}})['ready']['variety'], 0.0)
        with self.assertRaises(ProfileError):
            normalize_profile({'ready': {'variety': -1}})
        with self.assertRaises(ProfileError):
            normalize_profile({'ready': {'variety': 9}})


def ready_actions(engine):
    return [action for action in engine.legal_actions('p1') if action['type'] == 'ready_card']


class SamplingTests(SimpleTestCase):
    def test_shortlist_avoids_the_card_just_played(self):
        engine = ready_engine([attack('a', 'p1', frame=5), attack('b', 'p1', frame=5)], [attack('rival', 'p2')])
        actions = ready_actions(engine)
        ranked = [(1.0, actions[0]), (1.0, actions[1])]
        repeated_code = actions[0]['card']['code']
        observation = memory(repeated_code, repeated_code)

        picks = [
            _sample_card_action(ranked, seed=f's{i}', role='p1', top_k=3, margin=2.5, temperature=0.75,
                                observation=observation, variety=1.5)[1]['card']['code']
            for i in range(200)
        ]
        plain = [
            _sample_card_action(ranked, seed=f's{i}', role='p1', top_k=3, margin=2.5, temperature=0.75)[1]['card']['code']
            for i in range(200)
        ]

        self.assertLess(picks.count(repeated_code), plain.count(repeated_code) - 40)

    def test_greedy_choice_is_unchanged(self):
        engine = ready_engine([attack('a', 'p1', frame=3), attack('b', 'p1', frame=9)], [attack('rival', 'p2', frame=6)])
        observation = engine.observe('p1', include_memory=True)
        observation['memory']['own_recent_readies'] = ['A']

        decision = choose_action(observation, 'p1', seed='m', temperature=0)

        self.assertEqual(decision.action['card']['instance_id'], 'a')


class EngineMemoryTests(SimpleTestCase):
    def test_memory_lists_own_recent_readies(self):
        engine = ready_engine([attack('a', 'p1')], [attack('rival', 'p2')])

        observed = engine.observe('p1', include_memory=True)['memory']

        self.assertEqual(observed['own_recent_readies'], [])


class ComboStarterFeatureTests(SimpleTestCase):
    def features(self, hand, card_id):
        from .game.ai import action_features

        engine = ready_engine(hand, [attack('rival', 'p2')])
        observation = engine.observe('p1', include_memory=True)
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == card_id)
        return action_features(observation, 'p1', action)

    def test_hit_combo_with_followup(self):
        hand = [attack('starter', 'p1', frame=9, hit='콤보'), attack('next', 'p1', frame=5)]
        self.assertEqual(self.features(hand, 'starter')['combo_starter'], 1.0)
        self.assertEqual(self.features(hand, 'next')['combo_starter'], 0.0)

    def test_counter_only_combo_counts_half(self):
        hand = [attack('starter', 'p1', frame=9, counter='콤보'), attack('next', 'p1', frame=5)]
        self.assertEqual(self.features(hand, 'starter')['combo_starter'], 0.5)

    def test_no_followup_no_bonus(self):
        hand = [attack('starter', 'p1', frame=9, hit='콤보')]
        self.assertEqual(self.features(hand, 'starter')['combo_starter'], 0.0)


class SameTurnTests(SimpleTestCase):
    """레디 페이즈를 다시 하게 하는 효과(오더: 아이기스)로 같은 턴에 같은 카드를 끝없이 내지 않는다."""

    def position(self, played):
        """p1이 이번 턴에 ``played``를 차례로 내고 다시 레디할 차례가 된 국면. p2도 같은 턴에 배틀했다."""
        engine = ready_engine(
            [attack(f'mine-{frame}', 'p1', code=f'M{frame}', frame=frame) for frame in (4, 6, 9)], [attack('rival', 'p2', code='R', frame=6)],
        )
        engine.engine_state['battle_result_history'] = [
            {'turn': turn, 'player': side, 'result': 'none', 'card': {'code': code}, 'fp': 0}
            for turn, side, code in played
        ]
        return engine, engine.observe('p1', include_memory=True)

    @staticmethod
    def codes(observation):
        return sorted(str((item.get('card') or {}).get('code')) for item in observation['legal_actions'] if item['type'] == 'ready_card')

    def test_a_card_already_played_twice_this_turn_is_left_out(self):
        engine, observation = self.position([])
        first, *others = self.codes(observation)
        turn = engine.state['turn']
        cases = {
            'once': ([(turn, 'p1', first)], True), 'twice': ([(turn, 'p1', first)] * SAME_TURN_READIES, False),
            'earlier turns': ([(turn - 1, 'p1', first)] * 5, True), 'the rival': ([(turn, 'p2', first)] * 5, True),
        }
        for name, (played, stays) in cases.items():
            engine, observation = self.position(played)
            with self.subTest(name):
                self.assertEqual(self.codes(without_worn_readies(engine, observation, 'p1')), sorted([first, *others]) if stays else others)

    def test_every_difficulty_moves_on_to_another_card(self):
        engine, observation = self.position([])
        for worn in self.codes(observation):
            for level in ('easy', 'normal', 'hard'):
                engine, observation = self.position([(engine.state['turn'], 'p1', worn)] * SAME_TURN_READIES)
                decision = decide_action(engine, observation, 'p1', weights=None, seed='loop', difficulty={'level': level, 'strength': 1.0})
                self.assertNotEqual((decision.action.get('card') or {}).get('code'), worn, level)

    def test_the_only_card_left_may_be_played_again(self):
        engine, observation = self.position([])
        turn = engine.state['turn']
        engine, observation = self.position([(turn, 'p1', code) for code in self.codes(observation)] * SAME_TURN_READIES)

        self.assertIs(without_worn_readies(engine, observation, 'p1'), observation)
