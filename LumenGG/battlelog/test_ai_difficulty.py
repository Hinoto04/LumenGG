"""AI 난이도: 강도별 선택 설정, 자동 맞춤(플레이어 최근 AI 전적), 세션 고정."""

import json
import uuid

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .game import ai_difficulty as d
from .models import LumenSimulatorSession, SimulatorGameRecord
from .preparation_services import perform_simulator_preparation
from .realtime import broadcast_simulator_session
from .simulator_services import create_simulator_session
from . import test_automatic_engine as engine_tests, test_play_records as record_tests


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
    """자동: AI를 상대한 판들로 실력을 어림해 같은 세기의 AI를 준다."""

    def level(self, games):
        return d.resolve_difficulty(d.AUTO, games)

    def test_no_record_is_normal(self):
        for games in (None, []):
            result = self.level(games)
            self.assertEqual((result['requested'], result['level'], result['rating']), (d.AUTO, d.NORMAL, d.NORMAL_RATING))
            self.assertNotIn('options', result)

    def test_beating_an_old_weak_ai_does_not_mean_hard(self):
        """최근 승률만 보던 규칙에서는 규칙 AI를 8승 1패로 이긴 사람이 새 어려움에게 7판을 내리 져야 보통으로 내려갔다."""
        games = [(d.RULES_RATING, True)] * 8 + [(d.RULES_RATING, False)]
        first = self.level(games)
        self.assertEqual(first['level'], d.NORMAL)
        self.assertGreater(first['rating'], d.NORMAL_RATING)          # 잘 두는 사람이니 보통보다는 세다

        games += [(d.HARD_RATING, False)] * 7                         # 어려움에게 진 것은 당연한 결과라 실력을 거의 깎지 않는다
        self.assertAlmostEqual(self.level(games)['rating'], first['rating'], delta=0.9)
        games += [(first['rating'], False)]
        self.assertLess(self.level(games)['rating'], first['rating'] - 0.3)

    def test_beating_hard_keeps_hard(self):
        result = self.level([(d.HARD_RATING, True)] * 6)
        self.assertEqual((result['requested'], result['level'], result['rating']), (d.AUTO, d.HARD, d.HARD_RATING))
        self.assertNotIn('options', result)

    def test_the_ai_gets_steadily_stronger_with_the_rating(self):
        order, seen, step = {d.EASY: 0, d.NORMAL: 1, d.HARD: 2}, [], 0.05
        ratings = [-3.0 + step * index for index in range(140)]
        for rating in ratings:
            result = d.rated_difficulty(rating)
            ease = ((result.get('options') or {}).get('neural') or {}).get('ease')
            seen.append((order[result['level']], result['strength'], -1.0 if result['level'] == d.NORMAL and ease is None else -(ease or 0.0), result['rating']))
            if d.WEAKEST_RATING <= rating <= d.HARD_RATING:
                self.assertAlmostEqual(result['rating'], rating, delta=0.36)      # 고른 AI의 세기가 바란 세기와 비슷하다
        self.assertEqual(seen, sorted(seen))
        self.assertEqual({row[0] for row in seen}, {0, 1, 2})
        exact = [d.rated_difficulty(d.fixed_difficulty(level)['rating']) for level in (d.NORMAL, d.HARD)]
        self.assertFalse(any(result.get('fitted') for result in exact))
        self.assertTrue(all(d.rated_difficulty(rating)['fitted'] for rating in (-1.2, 0.6, 1.8)))
        self.assertEqual((seen[0][1], seen[-1][3]), (d.MIN_STRENGTH, d.HARD_RATING))

    def test_players_of_any_skill_win_about_half(self):
        import math
        import random

        for skill in (-1.2, 0.0, 1.2):
            draw, games, won, streak, longest = random.Random(5), [], 0, 0, 0
            for _ in range(400):
                rating = self.level(games)['rating']
                win = draw.random() < 1 / (1 + math.exp(rating - skill))
                games.append((rating, win))
                won, streak = won + win, 0 if win else streak + 1
                longest = max(longest, streak)
            with self.subTest(skill=skill):
                self.assertTrue(0.42 < won / 400 < 0.58, won / 400)
                self.assertLessEqual(longest, 9)

    def test_only_recent_games_count(self):
        recent = [(d.NORMAL_RATING, index % 2 == 0) for index in range(d.AUTO_WINDOW)]
        self.assertEqual(self.level([(d.HARD_RATING, True)] * 30 + recent)['rating'], self.level(recent)['rating'])

    def test_games_before_the_rating_was_recorded(self):
        from datetime import timedelta

        before, after = d.MIND_SINCE - timedelta(hours=1), d.MIND_SINCE + timedelta(hours=1)
        self.assertEqual(d.past_rating('', before), d.RULES_RATING)
        self.assertEqual(d.past_rating(d.HARD, before), d.OLD_HARD_RATING)
        self.assertEqual(d.past_rating(d.HARD, after), d.HARD_RATING)
        self.assertEqual(d.past_rating(d.NORMAL, after), d.NORMAL_RATING)
        self.assertEqual(d.past_rating(d.EASY, after), d.fixed_difficulty(d.EASY)['rating'])

    def test_fixed_choice_ignores_record(self):
        self.assertEqual(d.resolve_difficulty(d.EASY, [(d.HARD_RATING, True)] * 20)['strength'], d.LEVEL_STRENGTH[d.EASY])
        self.assertEqual(d.resolve_difficulty('nonsense', None)['level'], d.NORMAL)

    def test_the_next_game_is_decided_again_only_for_auto(self):
        hard = d.fixed_difficulty(d.HARD)
        self.assertIs(d.next_difficulty(hard, [(d.HARD_RATING, False)] * 5, False), hard)
        self.assertIsNone(d.next_difficulty(None, [], False))

        auto = self.level([(d.NORMAL_RATING, True)] * 5)
        games = [(d.NORMAL_RATING, True)] * 5 + [(auto['rating'], False)] * 3
        self.assertEqual(d.next_difficulty(auto, games, False), self.level(games))

    def test_a_guest_is_judged_by_this_session(self):
        first = self.level(None)
        second = d.next_difficulty(first, None, True)
        third = d.next_difficulty(second, None, False)

        self.assertGreater(second['rating'], first['rating'])
        self.assertLess(third['rating'], second['rating'])
        self.assertEqual(third['played'], [[first['rating'], True], [second['rating'], False]])


class EaseTests(SimpleTestCase):
    """보통과 어려움 사이: 레디마다 정해진 비율로 보통처럼 둔다."""

    def test_the_share_of_easy_going_moves(self):
        from .game.neural_ai import _eased

        neural = {**d.HARD_NEURAL, 'ease': 0.3}
        plays = [_eased(neural, f'session:1:version:{index}') for index in range(3000)]
        eased = [play for play in plays if play is not neural]

        self.assertAlmostEqual(len(eased) / len(plays), 0.3, delta=0.03)
        self.assertEqual((eased[0]['spread'], eased[0]['mind']), (d.NORMAL_SPREAD, False))
        self.assertEqual(_eased(neural, 'same'), _eased(neural, 'same'))
        for full in (d.HARD_NEURAL, d.NORMAL_NEURAL):
            self.assertIs(_eased(full, 'any'), full)

    def test_server_and_browser_get_the_same_setting(self):
        from .game.ai_job import neural_options

        level = d.rated_difficulty((d.NORMAL_RATING + d.HARD_RATING) / 2)

        self.assertEqual(level['level'], d.NORMAL)
        self.assertEqual(neural_options(level), {**d.HARD_NEURAL, 'ease': 0.5})
        self.assertEqual(json.loads(json.dumps(level)), level)          # 세션 문서와 작업에 JSON으로 담긴다
        self.assertEqual(d.decision_knobs(level), ({}, {}))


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

    def win(self, count, **fields):
        for _ in range(count):
            SimulatorGameRecord.objects.create(
                token=f'r{SimulatorGameRecord.objects.count()}', player1_user=self.user, player1_controller='human',
                player2_controller='ai', status='finished', winner='p1', **fields,
            )

    def test_auto_uses_the_players_record(self):
        self.client.force_login(self.user)
        self.win(10)                                        # 세기를 남기지 않은 판: 규칙 AI였다

        self.assertEqual(self.new_game().status_code, 201)

        difficulty = self.latest().document['ai_difficulty']
        self.assertEqual((difficulty['requested'], difficulty['level']), ('auto', 'normal'))
        self.assertGreater(difficulty['rating'], 1.0)
        self.assertLess(difficulty['options']['neural']['ease'], 0.6)
        self.assertEqual(difficulty['basis']['games'], 10)

    def test_auto_reaches_hard_by_beating_strong_ais(self):
        self.client.force_login(self.user)
        self.win(8, ai_level='normal', ai_requested='auto', ai_rating=2.0)

        self.assertEqual(self.new_game().status_code, 201)

        difficulty = self.latest().document['ai_difficulty']
        self.assertEqual((difficulty['requested'], difficulty['level'], difficulty['rating']), ('auto', 'hard', d.HARD_RATING))

    def test_the_newest_games_weigh_most(self):
        from datetime import timedelta

        from django.utils import timezone

        from .play_start import player_ai_games

        self.win(1, ai_rating=2.0)
        self.win(1, ai_rating=1.0)
        SimulatorGameRecord.objects.filter(ai_rating=2.0).update(started_at=timezone.now() - timedelta(days=1), winner='p2')

        self.assertEqual(player_ai_games(self.user.id), [(2.0, False), (1.0, True)])
        self.assertIsNone(player_ai_games(None))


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


class RematchTests(TestCase):
    """한 세션에서 이어 두는 게임마다 자동 난이도를 다시 정한다."""

    setUp_regulation = record_tests.PlayRecordTests.setUp_regulation
    setUp = record_tests.PlayRecordTests.setUp

    def prepare(self, session, action):
        return perform_simulator_preparation(session, {
            'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
            'preparation_action': action, 'seat': 'p1', 'seat_token': session.player1_token,
        })

    def lose_and_continue(self, requested, user_id):
        session = create_simulator_session(
            'A', 'AI', self.deck, self.deck, mode='automatic', player2_controller='ai', match_format='endless',
            seat_users={'p1': user_id, 'p2': None}, ai_difficulty=d.resolve_difficulty(requested, None),
        )
        session = self.prepare(session, 'ready')
        self.assertEqual(session.document['preparation']['status'], 'playing')
        session.document['state']['engine'].update(status='finished', winner='p2', reason='hp_zero')
        session.save(update_fields=['document'])
        broadcast_simulator_session(session)            # 끝난 게임의 전적을 닫는다
        return self.prepare(self.prepare(session, 'next_game'), 'ready')

    def test_a_loss_brings_a_weaker_ai_in_the_same_session(self):
        session = self.lose_and_continue('auto', self.user.id)

        difficulty = session.document['ai_difficulty']
        self.assertEqual(difficulty['requested'], 'auto')
        self.assertLess(difficulty['rating'], d.NORMAL_RATING)
        self.assertEqual(difficulty['basis']['games'], 1)
        broadcast_simulator_session(session)
        self.assertEqual(
            list(SimulatorGameRecord.objects.order_by('game_number').values_list('game_number', 'ai_requested', 'ai_rating')),
            [(1, 'auto', d.NORMAL_RATING), (2, 'auto', difficulty['rating'])],
        )

    def test_a_guest_also_gets_a_weaker_ai(self):
        difficulty = self.lose_and_continue('auto', None).document['ai_difficulty']

        self.assertLess(difficulty['rating'], d.NORMAL_RATING)
        self.assertEqual(difficulty['played'], [[d.NORMAL_RATING, False]])

    def test_a_chosen_level_stays(self):
        session = self.lose_and_continue('hard', self.user.id)

        self.assertEqual(session.document['ai_difficulty'], d.fixed_difficulty(d.HARD))
