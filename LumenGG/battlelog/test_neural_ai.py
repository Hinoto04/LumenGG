"""신경망 AI(neural_ai): 덱 설정 [neural], 실제 엔진에서 한 수 고르기, 실패 시 TOML AI로 돌아가기."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from . import ai_compute
from .game import neural_ai
from .game.ai_decisions import annotate_effect_codes
from .game.ai_player import decide_action
from .game.ai_profile import ProfileError, parse_profile_text
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset

LUMENCONAI = Path(__file__).resolve().parents[2].parent / 'LumenConAI'


def ready_engine():
    p1 = [attack('p1-fast', 'p1', frame=4), attack('p1-slow', 'p1', frame=9, damage=900), defense('p1-guard', 'p1')]
    p2 = [attack('p2-fast', 'p2', frame=5), defense('p2-guard', 'p2')]
    engine = AutomaticGameEngine.initialize(
        base_state(p1, p2), ruleset(*p1, *p2), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='neural-test',
    )
    for role in ('p1', 'p2'):
        action = next(a for a in engine.legal_actions(role) if a['type'] == 'pass_phase')
        engine.submit_action(role, action['action_id'], {})
    assert engine.state['phase'] == 'ready'
    return engine


def observe(engine, role='p1'):
    return annotate_effect_codes(engine.observe(role, include_memory=True), engine.ruleset)


class NeuralProfileTests(SimpleTestCase):
    def test_profile_without_neural_is_unchanged(self):
        self.assertNotIn('neural', parse_profile_text('style = "balanced"'))

    def test_neural_table_is_parsed_with_defaults(self):
        profile = parse_profile_text('[neural]\nenabled = true')

        self.assertEqual(profile['neural'], {'enabled': True, 'model': '', 'search': True})
        self.assertIs(neural_ai.neural_setting(profile), profile['neural'])

    def test_unknown_model_and_keys_are_rejected(self):
        with self.assertRaisesMessage(ProfileError, '없는 모델'):
            parse_profile_text('[neural]\nmodel = "gen999"')
        with self.assertRaisesMessage(ProfileError, '알 수 없는 항목'):
            parse_profile_text('[neural]\nspeed = 3')

    def test_disabled_or_switched_off_is_not_used(self):
        self.assertIsNone(neural_ai.neural_setting(parse_profile_text('[neural]\nenabled = false')))
        with override_settings(LUMEN_AI_NEURAL=False):
            self.assertIsNone(neural_ai.neural_setting(parse_profile_text('[neural]\nenabled = true')))

    def test_bundled_models_exist(self):
        self.assertIn(neural_ai.DEFAULT_MODEL, neural_ai.available_models())


class NeuralDecisionTests(SimpleTestCase):
    def test_policy_and_search_pick_a_legal_ready_card(self):
        for search in (False, True):
            with self.subTest(search=search):
                engine = ready_engine()
                obs = observe(engine)
                decision = neural_ai.choose_neural_action(
                    engine, obs, 'p1', {'enabled': True, 'model': '', 'search': search}, seed='t',
                )

                self.assertEqual(decision.action['type'], 'ready_card')
                self.assertIn(decision.action['action_id'], {a['action_id'] for a in obs['legal_actions']})
                self.assertTrue(decision.details['ai'].startswith(f'neural:{neural_ai.DEFAULT_MODEL}'))

    def look(self, engine, role='p1', **kwargs):
        model = next((name for name in neural_ai.available_models() if (neural_ai.MODELS_DIR / name / 'critic_fp16.npz').is_file()), None)
        if model is None:
            self.skipTest('평가 신경망이 든 모델이 없다')
        return neural_ai.choose_neural_action(
            engine, observe(engine, role), role, {'enabled': True, 'model': model, 'search': False, 'look': 60}, seed='look', **kwargs,
        )

    def test_ready_look_ahead_plays_out_the_matchups_without_touching_the_game(self):
        engine = ready_engine()
        before = repr((engine.state, engine.engine_state))

        decision = self.look(engine)

        look = decision.details['look']
        self.assertEqual(set(look['win']), {'P1-FAST', 'P1-SLOW', 'P1-GUARD'})
        self.assertEqual(set(look['rival']), {'P2-FAST', 'P2-GUARD'})
        self.assertTrue(all(0 <= value <= 1 for value in look['win'].values()))
        self.assertEqual(repr((engine.state, engine.engine_state)), before)

    def test_ready_look_ahead_does_not_depend_on_the_card_the_rival_already_readied(self):
        looks = []
        for code in ('P2-FAST', 'P2-GUARD'):
            engine = ready_engine()
            action = next(a for a in engine.legal_actions('p2') if a['type'] == 'ready_card' and a['payload']['card_instance_id'] == code.lower())
            engine.submit_action('p2', action['action_id'], {})
            looks.append({key: value for key, value in self.look(engine).details['look'].items() if key != 'sec'})

        self.assertEqual(looks[0], looks[1])

    def test_hard_difficulty_readies_with_the_look_ahead(self):
        engine = ready_engine()

        decision = decide_action(engine, observe(engine), 'p1', weights=None, seed='hard', difficulty={'level': 'hard', 'strength': 1.0})

        self.assertEqual(decision.action['type'], 'ready_card')
        self.assertIn('look', decision.details)
        json.dumps(decision.details)      # 판단 기록은 JSON으로 저장된다

    def test_busy_server_skips_the_ready_look_ahead(self):
        self.assertNotIn('look', self.look(ready_engine(), busy=True).details)

    def test_same_seed_gives_the_same_move(self):
        neural = {'enabled': True, 'model': '', 'search': True}
        first = neural_ai.choose_neural_action(ready_engine(), observe(ready_engine()), 'p1', neural, seed='s')
        engine = ready_engine()
        second = neural_ai.choose_neural_action(engine, observe(engine), 'p1', neural, seed='s')

        self.assertEqual(first.action['action_id'], second.action['action_id'])

    def test_policy_ready_is_drawn_by_probability(self):
        """정책만 쓰는 레디는 1순위만 내지 않는다: 같은 국면도 시드(판·버전)마다 다른 패가 나올 수 있다."""
        from .game.neural.export.light_agent import sample_policy_index

        neural = {'enabled': True, 'model': '', 'search': False}
        picks = set()
        for index in range(40):
            engine = ready_engine()
            decision = neural_ai.choose_neural_action(engine, observe(engine), 'p1', neural, seed=f'v{index}')
            picks.add(decision.action['action_id'])
        self.assertGreater(len(picks), 1)
        # 아주 낮은 확률(5% 미만)은 뽑지 않고, 1순위만 남으면 늘 1순위다.
        probs = [0.9, 0.06, 0.04]
        drawn = {sample_policy_index(probs, f'k{i}', temperature=1.0) for i in range(200)}
        self.assertEqual(drawn, {0, 1})
        self.assertEqual({sample_policy_index([0.97, 0.02, 0.01], f'k{i}') for i in range(50)}, {0})

    def test_agent_error_returns_none(self):
        engine = ready_engine()
        agent = neural_ai._agent(neural_ai.DEFAULT_MODEL, False)
        with patch.object(agent, 'select_action', side_effect=RuntimeError('boom')), \
                self.assertLogs('battlelog.game.neural_ai', 'ERROR'):
            self.assertIsNone(neural_ai.choose_neural_action(
                engine, observe(engine), 'p1', {'enabled': True, 'search': False}, seed='t',
            ))

    def test_missing_model_returns_none(self):
        engine = ready_engine()
        with self.assertLogs('battlelog.game.neural_ai', 'ERROR'):
            self.assertIsNone(neural_ai.choose_neural_action(
                engine, observe(engine), 'p1', {'enabled': True, 'model': 'no-such-model'}, seed='t',
            ))


class NeuralComputeTests(SimpleTestCase):
    def job(self, profile):
        engine = ready_engine()
        return {
            'state': engine.state, 'release_id': 1, 'version': engine.version, 'now': engine.now.isoformat(),
            'engine_seed': 'neural-test', 'role': 'p1', 'weights': {}, 'profile': profile, 'seed': 's',
            'engine_eval': False, 'ready_eval': 'table',
        }

    def compute(self, profile):
        engine = ready_engine()
        with patch.object(ai_compute, '_worker_ruleset', return_value=engine.ruleset):
            return ai_compute.compute_decision(self.job(profile))

    def test_neural_deck_is_decided_by_the_network(self):
        decision = self.compute(parse_profile_text('[neural]\nenabled = true\nsearch = false'))

        self.assertTrue(decision.details['ai'].startswith('neural:'))

    def test_falls_back_to_rule_ai_when_the_network_fails(self):
        with patch.object(neural_ai, 'choose_neural_action', return_value=None):
            decision = self.compute(parse_profile_text('[neural]\nenabled = true'))

        self.assertEqual(decision.action['type'], 'ready_card')
        self.assertNotIn('ai', decision.details or {})

    def test_rule_deck_does_not_touch_the_network(self):
        with patch.object(neural_ai, 'choose_neural_action') as neural:
            self.compute(parse_profile_text('style = "balanced"'))

        neural.assert_not_called()


class NeuralResearchTests(SimpleTestCase):
    def test_strict_mode_raises_instead_of_falling_back(self):
        engine = ready_engine()
        with patch.dict('os.environ', {'LUMEN_AI_NEURAL_STRICT': '1'}), self.assertRaises(FileNotFoundError):
            neural_ai.choose_neural_action(engine, observe(engine), 'p1', {'enabled': True, 'model': 'missing-strict'}, seed='t')

    def test_neural_bundles_are_not_sent_to_pypy(self):
        import json
        import tempfile

        from .management.commands.audit_simulator_ai import _uses_neural

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bundle.json'
            path.write_text(json.dumps({'profiles': {'p1': {'neural': {'enabled': True}}}}), encoding='utf-8')
            self.assertTrue(_uses_neural(path))
            path.write_text(json.dumps({'profiles': {'p1': {'style': 'balanced'}}}), encoding='utf-8')
            self.assertFalse(_uses_neural(path))


@skipUnless((LUMENCONAI / 'scripts' / 'vendor_lumengg.py').is_file(), 'LumenConAI 저장소가 옆에 없다')
class VendoredCodeTests(SimpleTestCase):
    def test_vendored_copy_matches_lumenconai(self):
        result = subprocess.run(
            [sys.executable, 'scripts/vendor_lumengg.py', '--check'], cwd=LUMENCONAI,
            capture_output=True, text=True, encoding='utf-8', env={'PYTHONPATH': str(LUMENCONAI), 'PYTHONIOENCODING': 'utf-8',
                                                                     'SYSTEMROOT': __import__('os').environ.get('SYSTEMROOT', '')},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
