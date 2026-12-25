"""AI 난이도: 강도별 선택 설정, 자동 맞춤(플레이어 최근 AI 전적), 세션 고정."""

import json

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .game import ai_difficulty as d
from .models import LumenSimulatorSession, SimulatorGameRecord
from . import test_automatic_engine as engine_tests


class KnobTests(SimpleTestCase):
    def test_normal_keeps_the_current_ai(self):
        self.assertEqual(d.decision_knobs(d.fixed_difficulty(d.NORMAL)), ({}, {}))
        self.assertEqual(d.decision_knobs(None), ({}, {}))

    def test_easy_samples_wider_without_matrix(self):
        kwargs, ready = d.decision_knobs(d.fixed_difficulty(d.EASY))

        self.assertGreater(kwargs['temperature'], d.BASE_TEMPERATURE)
        self.assertGreater(kwargs['margin'], d.BASE_MARGIN)
        self.assertGreater(kwargs['top_k'], d.BASE_TOP_K)
        self.assertEqual(kwargs['ready_strategy'], 'policy')
        self.assertEqual(ready, {})

    def test_hard_reads_repetition(self):
        kwargs, ready = d.decision_knobs(d.fixed_difficulty(d.HARD))

        self.assertEqual(kwargs, {})
        self.assertEqual(ready, {'repetition': d.HARD_REPETITION})
        profile = d.apply_profile(None, ready)
        self.assertEqual(profile['ready']['repetition'], d.HARD_REPETITION)
        self.assertIn('variety', profile['ready'])

    def test_bad_strength_falls_back(self):
        self.assertEqual(d.decision_knobs({'level': 'normal', 'strength': 'x'}), ({}, {}))


class NeuralChoiceTests(SimpleTestCase):
    OLD = {'neural': {'enabled': True, 'model': 'gen21', 'search': False}}

    def choice(self, level, profile):
        return d.neural_choice(d.power_options({'level': level}), profile)

    def test_hard_uses_its_own_network_even_if_the_deck_names_an_older_one(self):
        self.assertEqual(self.choice('hard', self.OLD), d.HARD_NEURAL)
        self.assertEqual(self.choice('hard', None), d.HARD_NEURAL)

    def test_easy_and_games_without_a_level_keep_the_deck_setting(self):
        for level in ('easy', None):
            self.assertEqual(self.choice(level, self.OLD), self.OLD['neural'])
            self.assertIsNone(self.choice(level, {}))
        self.assertTrue(d.power_options({})['combo_plan'])           # AI 도구와 예전 세션은 콤보 계획만 켠 규칙 AI

    def test_normal_is_the_hard_ai_that_mixes_more(self):
        normal = self.choice('normal', self.OLD)

        self.assertEqual({**normal, 'spread': None, 'mind': None}, {**d.HARD_NEURAL, 'spread': None, 'mind': None})
        self.assertEqual(normal['spread'], d.NORMAL_SPREAD)
        self.assertNotIn('spread', d.HARD_NEURAL)
        self.assertTrue(d.HARD_NEURAL['mind'])          # 심리 읽기는 어려움만 한다. 보통은 사람과 반반에 맞춰 둔 그대로다
        self.assertFalse(normal['mind'])

    def test_a_deck_can_still_turn_the_network_off(self):
        for level in ('hard', 'normal'):
            self.assertIsNone(self.choice(level, {'neural': {'enabled': False}}))

    def test_the_browser_is_asked_for_the_same_network(self):
        from .game.ai_job import neural_options

        self.assertEqual(neural_options({'level': 'hard'}, self.OLD), d.HARD_NEURAL)
        self.assertEqual(neural_options({'level': 'normal'}, self.OLD), d.NORMAL_NEURAL)
        self.assertEqual(neural_options({'level': 'easy'}, self.OLD)['model'], 'gen21')


class AutoTests(SimpleTestCase):
    def test_no_record_is_normal(self):
        self.assertEqual(d.resolve_difficulty(d.AUTO, None)['level'], d.NORMAL)
        self.assertEqual(d.resolve_difficulty(d.AUTO, (0, 0))['level'], d.NORMAL)

    def test_winning_players_get_hard(self):
        self.assertEqual(d.resolve_difficulty(d.AUTO, (20, 14))['level'], d.HARD)

    def test_losing_players_get_weaker_ai(self):
        result = d.resolve_difficulty(d.AUTO, (20, 3))

        self.assertEqual(result['level'], d.EASY)
        self.assertLess(result['strength'], 0.7)
        self.assertGreaterEqual(result['strength'], d.MIN_STRENGTH)
        self.assertEqual(result['basis']['games'], 20)

    def test_the_ai_gets_steadily_stronger_as_the_player_wins_more(self):
        order, seen = {d.EASY: 0, d.NORMAL: 1, d.HARD: 2}, []
        for wins in range(21):
            result = d.resolve_difficulty(d.AUTO, (20, wins))
            seen.append((order[result['level']], result['strength']))

        self.assertEqual(seen, sorted(seen))
        self.assertEqual({level for level, _strength in seen}, {0, 1, 2})
        # 반반인 사람은 보통에 머물고, 조금 밀리면 규칙 AI가 거의 제 실력으로 둔다(보통을 약하게 만들지 않는다).
        self.assertEqual(d.resolve_difficulty(d.AUTO, (20, 10))['level'], d.NORMAL)
        slipping = d.resolve_difficulty(d.AUTO, (20, 9))
        self.assertEqual(slipping['level'], d.EASY)
        self.assertGreater(slipping['strength'], 0.8)

    def test_fixed_choice_ignores_record(self):
        self.assertEqual(d.resolve_difficulty(d.EASY, (20, 20))['strength'], d.LEVEL_STRENGTH[d.EASY])
        self.assertEqual(d.resolve_difficulty('nonsense', None)['level'], d.NORMAL)


class SessionTests(TestCase):
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def new_game(self, **body):
        payload = {'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'ai', **body}
        return self.client.post(reverse('battlelog:playNew'), data=json.dumps(payload), content_type='application/json')

    def latest(self):
        return LumenSimulatorSession.objects.order_by('-id').first()

    def test_fixed_difficulty_is_pinned(self):
        self.client.force_login(self.user)

        self.assertEqual(self.new_game(ai_difficulty='easy').status_code, 201)

        self.assertEqual(self.latest().document['ai_difficulty']['level'], 'easy')

    def test_invalid_difficulty_is_rejected(self):
        self.client.force_login(self.user)

        self.assertEqual(self.new_game(ai_difficulty='insane').status_code, 400)

    def test_auto_uses_the_players_record(self):
        self.client.force_login(self.user)
        for index in range(10):
            SimulatorGameRecord.objects.create(
                token=f'r{index}', player1_user=self.user, player1_controller='human',
                player2_controller='ai', status='finished', winner='p1',
            )

        self.assertEqual(self.new_game().status_code, 201)

        difficulty = self.latest().document['ai_difficulty']
        self.assertEqual(difficulty['requested'], 'auto')
        self.assertEqual(difficulty['level'], 'hard')
        self.assertEqual(difficulty['basis']['games'], 10)


class ComputeDecisionTests(SimpleTestCase):
    def test_knobs_reach_choose_action(self):
        from unittest import mock

        from . import ai_compute

        engine = mock.MagicMock()
        engine.observe.return_value = {'legal_actions': []}
        job = {
            'state': {}, 'release_id': 1, 'version': 1, 'now': '2026-12-21T00:00:00+00:00', 'engine_seed': 's',
            'role': 'p2', 'weights': {}, 'profile': None, 'seed': 's', 'engine_eval': False,
            'difficulty': d.fixed_difficulty(d.EASY),
        }
        with mock.patch.object(ai_compute, '_worker_ruleset', return_value={}), \
                mock.patch('battlelog.game.engine.AutomaticGameEngine', return_value=engine), \
                mock.patch('battlelog.game.ai_decisions.annotate_effect_codes', side_effect=lambda o, r: o), \
                mock.patch('battlelog.game.ai_outcomes.build_ready_evaluator', return_value=None), \
                mock.patch('battlelog.game.ai.choose_action') as choose:
            ai_compute.compute_decision(job)

        kwargs = choose.call_args.kwargs
        self.assertEqual(kwargs['ready_strategy'], 'policy')
        self.assertGreater(kwargs['temperature'], d.BASE_TEMPERATURE)
