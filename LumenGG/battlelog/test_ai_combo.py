"""AI 콤보 계획(ai_combo): 루트 파일, 엔진으로 끝까지 이어 보기, 난이도 연결."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.test import SimpleTestCase

from .game import ai_combo, ai_difficulty
from .game.ai import AIDecision
from .game.ai_player import decide_action
from .game.ai_profile import normalize_profile
from .game.combo_book import source_digest
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, ruleset

COMBO_DIR = Path(__file__).resolve().parents[2] / 'docs' / 'characters' / 'combos'


def combo_engine():
    """p1의 시동기가 맞아 콤보 타임이 열린 국면. 6속도 → 7속도 → 8속도로 이을 수 있다."""
    p1 = [
        attack('starter', 'p1', frame=4, damage=500, hit='콤보', counter='콤보'),
        attack('six', 'p1', frame=6, damage=600), attack('seven', 'p1', frame=7, damage=300),
        attack('eight', 'p1', frame=8, damage=700), attack('ten', 'p1', frame=10, damage=400),
        attack('eleven', 'p1', frame=11, damage=400),
    ]
    p2 = [attack('slow', 'p2', frame=9)]
    engine = AutomaticGameEngine.initialize(
        base_state(p1, p2), ruleset(*p1, *p2), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='combo-test',
    )
    for role in ('p1', 'p2'):
        submit(engine, role, 'pass_phase')
    submit(engine, 'p1', 'ready_card', 'starter')
    submit(engine, 'p2', 'ready_card', 'slow')
    assert engine.engine_state.get('step') == 'combo', engine.engine_state.get('step')
    return engine


def submit(engine, role, kind, instance_id=None):
    action = next(
        item for item in engine.legal_actions(role)
        if item['type'] == kind and (instance_id is None or item['payload'].get('card_instance_id') == instance_id)
    )
    engine.submit_action(role, action['action_id'], {})


def play_combo(engine, routes=None):
    """콤보가 끝날 때까지 계획기로 둔다. 낸 카드 순서를 돌려준다."""
    for _step in range(20):
        observation = engine.observe('p1', include_memory=True)
        plan = ai_combo.plan_combo(engine, observation, 'p1', **({} if routes is None else {'routes': routes}))
        if plan is None:
            break
        engine.submit_action('p1', plan.action['action_id'], plan.selections)
    return [
        event['payload']['card_instance_id'] for event in engine.events if event['type'] == 'combo_card_used'
    ]


class RouteFileTests(SimpleTestCase):
    @skipUnless(COMBO_DIR.is_dir(), '저장소의 docs/가 없는 배포본')
    def test_route_file_matches_the_books(self):
        payload = json.loads(ai_combo.ROUTES_PATH.read_text(encoding='utf-8'))['characters']
        exported = {item['character']: item['source'] for item in payload.values()}
        books = {
            path.stem: source_digest(path) for path in COMBO_DIR.glob('*.toml')
            if '\n[[combo]]' in path.read_text(encoding='utf-8')
        }

        self.assertEqual(exported, books, 'scripts/ai_research/combo_routes.py export를 다시 돌리세요.')

    def test_missing_file_is_an_empty_book(self):
        with self.assertLogs('battlelog.game.ai_combo', 'WARNING'):
            self.assertEqual(ai_combo.load_routes('없는-파일.json'), {})

    def test_route_progress_checks_cards_and_speeds(self):
        combo = {'name': '루트', 'route': [
            [{'codes': ['A']}], [{'codes': ['B'], 'speed_min': 6, 'speed_max': 6}, {'speed_min': 8, 'positions': ['하단']}],
        ]}
        a, b, c = {'code': 'A'}, {'code': 'B'}, {'code': 'C', 'pos': '하단'}

        self.assertEqual(ai_combo.route_progress(combo, ((a, None),)), 1)
        self.assertEqual(ai_combo.route_progress(combo, ((a, None), (b, 6))), 2)
        self.assertEqual(ai_combo.route_progress(combo, ((a, None), (b, 7))), 0)
        self.assertEqual(ai_combo.route_progress(combo, ((a, None), (c, 9))), 2)
        self.assertEqual(ai_combo.route_progress(combo, ((b, None),)), 0)


class PlannerTests(SimpleTestCase):
    def test_plays_the_longest_link_instead_of_the_strongest_pair(self):
        engine = combo_engine()

        self.assertEqual(play_combo(engine), ['six', 'seven', 'eight'])

    def test_planning_does_not_touch_the_game(self):
        engine = combo_engine()
        before = json.dumps(engine.state, sort_keys=True, default=str)

        ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1')

        self.assertEqual(json.dumps(engine.state, sort_keys=True, default=str), before)

    def test_book_route_is_found_with_a_tiny_budget(self):
        engine = combo_engine()
        codes = {card['instance_id']: card['code'] for card in engine.state['players']['p1']['zones']['hand']}
        starter = engine._find_card('starter')['code']
        character = int((engine.state['players']['p1'].get('character') or {}).get('id') or 0)
        routes = {character: [{'name': '책', 'route': [
            [{'codes': [starter]}], [{'codes': [codes['ten']]}], [{'codes': [codes['eleven']]}],
        ]}]}
        observation = engine.observe('p1', include_memory=True)

        plan = ai_combo.plan_combo(engine, observation, 'p1', routes=routes, max_nodes=3, passes=((1, 1),))

        self.assertEqual(plan.route_name, '책')
        self.assertEqual([code for code, _speed in plan.route], [starter, codes['ten'], codes['eleven']])

    def test_other_turns_are_left_to_the_usual_ai(self):
        engine = combo_engine()
        observation = engine.observe('p2', include_memory=True)

        self.assertIsNone(ai_combo.choose_combo_action(engine, observation, 'p2', lambda: None))

    def test_planner_error_falls_back(self):
        engine = combo_engine()
        observation = engine.observe('p1', include_memory=True)

        with patch.object(ai_combo.ComboPlanner, 'plan', side_effect=RuntimeError('boom')), \
                self.assertLogs('battlelog.game.ai_combo', 'ERROR'):
            self.assertIsNone(ai_combo.choose_combo_action(engine, observation, 'p1', lambda: None))

    def test_effect_choice_keeps_the_usual_answer_unless_clearly_better(self):
        action = {'type': 'submit_decision', 'action_id': 'd'}
        observation = {'legal_actions': [action], 'state': {'engine': {'combo': {'owner': 'p1'}}}}
        usual = AIDecision(action=action, selections={'selected': ['a']}, score=1.0)

        class Planner:
            gain = 50.0

            def __init__(self, *_args, **_options):
                self.root_values = {('d', ('a',)): 500.0, ('d', ('b',)): 500.0 + self.gain}

            def plan(self, _actions):
                return ai_combo.ComboPlan(action, {'selected': ['b']}, 500.0 + self.gain, 500.0, (), '', 1)

        with patch.object(ai_combo, 'ComboPlanner', Planner):
            self.assertIs(ai_combo.choose_combo_action(None, observation, 'p1', lambda: usual), usual)
            Planner.gain = 300.0
            changed = ai_combo.choose_combo_action(None, observation, 'p1', lambda: usual)
        self.assertEqual(changed.selections, {'selected': ['b']})


class DifficultyTests(SimpleTestCase):
    def decide(self, level):
        engine = combo_engine()
        observation = engine.observe('p1', include_memory=True)
        with patch('battlelog.game.ai_combo.choose_combo_action', wraps=ai_combo.choose_combo_action) as planner:
            decision = decide_action(
                engine, observation, 'p1', weights=None, seed='t', difficulty=ai_difficulty.fixed_difficulty(level),
            )
        return decision, planner.called

    def test_normal_and_hard_plan_combos_but_easy_does_not(self):
        for level, planned in ((ai_difficulty.EASY, False), (ai_difficulty.NORMAL, True), (ai_difficulty.HARD, True)):
            with self.subTest(level=level):
                decision, called = self.decide(level)

                self.assertIsNotNone(decision)
                self.assertEqual(called, planned)

    def test_only_hard_uses_the_neural_policy_and_a_deck_can_opt_out(self):
        engine = combo_engine()
        observation = engine.observe('p1', include_memory=True)
        off = {**normalize_profile({}), 'neural': {'enabled': False}}
        cases = (
            (ai_difficulty.EASY, None, False), (ai_difficulty.NORMAL, None, False),
            (ai_difficulty.HARD, None, True), (ai_difficulty.HARD, off, False),
        )
        for level, profile, expected in cases:
            with self.subTest(level=level, off=profile is not None), \
                    patch('battlelog.game.ai_combo.choose_combo_action', return_value=None), \
                    patch('battlelog.game.neural_ai.choose_neural_action', return_value=None) as neural:
                decision = decide_action(
                    engine, observation, 'p1', weights=None, seed='t', profile=profile,
                    difficulty=ai_difficulty.fixed_difficulty(level),
                )
                self.assertEqual(neural.called, expected)
                # 신경망이 고르지 못하면 규칙 AI가 둔다
                self.assertIsNotNone(decision)

    def test_potential_measures_the_combo_the_hand_can_really_play(self):
        p1 = [attack('starter', 'p1', frame=4, damage=500, hit='콤보', counter='콤보'),
              attack('six', 'p1', frame=6, damage=300), attack('seven', 'p1', frame=7, damage=300)]
        p2 = [attack('slow', 'p2', frame=9)]
        engine = AutomaticGameEngine.initialize(
            base_state(p1, p2), ruleset(*p1, *p2), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='potential',
        )
        for role in ('p1', 'p2'):
            submit(engine, role, 'pass_phase')
        potential = ai_combo.ComboPotential(engine, 'p1')

        damage = potential({'instance_id': 'starter'}, {'instance_id': 'slow'}, 'counter')

        # 시동 500 + 2콤보 300-100 + 3콤보 300-200
        self.assertEqual(damage, 800)
        self.assertEqual(engine.state['phase'], 'ready')
