"""AI 콤보 계획(ai_combo): 루트 파일, 엔진으로 끝까지 이어 보기, 난이도 연결."""

import json
from dataclasses import replace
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
from .test_automatic_engine import EMPTY_DEFINITION, attack, base_state, ruleset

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


def catch_engine(*cards, rules=None):
    """p1이 가드에 성공해 FP 8을 앞선 채 캐치 차례를 맞은 국면."""
    engine = AutomaticGameEngine.initialize(
        base_state(list(cards), [], p2_fp=-8), rules or ruleset(*cards), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='catch-test',
    )
    engine.state['phase'] = 'battle'
    engine.engine_state['battle'] = {'p1': {}, 'p2': {}}
    engine._open_catch_or_cleanup()
    assert engine.engine_state.get('step') == 'catch', engine.engine_state.get('step')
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

    def test_what_is_saved_up_is_not_spent_for_a_little_damage(self):
        """쌓아 둔 것의 값(``stock``, 이제벨의 거미 등)을 주면 그것을 쓰는 길의 데미지에서 뺀다."""
        engine = combo_engine()
        observation = engine.observe('p1', include_memory=True)

        free = ai_combo.plan_combo(engine, observation, 'p1', routes={})
        saved = ai_combo.plan_combo(engine, observation, 'p1', routes={}, stock=lambda player: 2000.0 * len(player['zones']['hand']))

        self.assertGreater(free.damage, saved.damage)
        self.assertGreater(len(free.route), len(saved.route))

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

    def test_a_plan_carries_the_position_it_ends_in(self):
        # 레디 수읽기는 한 장 낼 때마다 다시 계획하지 않고 이 국면에서 이어 간다.
        engine = combo_engine()
        before = engine.state['players']['p2']['hp']

        plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1')

        self.assertEqual(plan.end.state['players']['p2']['hp'], before - plan.damage)
        self.assertEqual(engine.state['players']['p2']['hp'], before)
        self.assertIn((plan.leave or {}).get('type'), (None, 'end_combo'))

    def test_a_narrow_look_widens_when_the_rival_is_nearly_down(self):
        # 라이브 #2945: 좁은 탐색이 600 데미지에서 멈춰, 1,700으로 끝나는 콤보를 못 보고 "86% 이긴다"고 여겼다.
        # 여기서는 데미지가 큰 캐치(big)를 먼저 보지만, 끝내려면 콤보를 여는 약한 캐치(opener)부터 쳐야 한다.
        def position(hp):
            engine = catch_engine(
                attack('big', 'p1', frame=8, damage=600, hit='2'), attack('opener', 'p1', frame=7, damage=300, hit='콤보'),
                attack('next', 'p1', frame=8, damage=500), attack('last', 'p1', frame=9, damage=500),
            )
            engine.state['players']['p2']['hp'] = hp
            return engine, engine.observe('p1', include_memory=True)

        narrow = {'routes': {}, 'max_nodes': 6, 'passes': ((1, 1),)}
        with patch.object(ai_combo.ComboPlanner, '_priority', lambda _self, node, move: float((node.engine._find_card(
                (move[1].get('payload') or {}).get('card_instance_id')) or {}).get('damage') or 0)):
            engine, observation = position(1000)
            blind = ai_combo.plan_combo(engine, observation, 'p1', **narrow)
            sharp = ai_combo.plan_combo(engine, observation, 'p1', near=ai_combo.NEAR_FINISH, **narrow)
            far, seen = position(5000)
            distant = ai_combo.plan_combo(far, seen, 'p1', near=ai_combo.NEAR_FINISH, **narrow)

        self.assertIsNone(blind.end.engine_state.get('winner'))
        self.assertEqual(sharp.end.engine_state.get('winner'), 'p1')
        self.assertEqual(distant.damage, blind.damage)                    # 멀쩡한 상대에게는 넓히지 않는다
        self.assertLess(distant.nodes, sharp.nodes)

    def test_a_judge_chooses_among_endings_the_formula_finds_alike(self):
        # 식은 데미지를 끝까지 늘리지만(6 → 7 → 8속도), 남길 카드가 더 귀하다고 판정하면 거기서 끝낸다.
        engine, seen = combo_engine(), []

        def judge(plans):
            seen.extend(plans)
            return [0.9 if 'eight' in [card['instance_id'] for card in plan.end.state['players']['p1']['zones']['hand']] else 0.5 for plan in plans]

        observation = engine.observe('p1', include_memory=True)
        usual = ai_combo.ComboPlanner(engine, 'p1', routes={}).plan(observation['legal_actions'])
        judged = ai_combo.ComboPlanner(engine, 'p1', routes={}).plan(observation['legal_actions'], judge)

        self.assertGreater(len(seen), 1)
        self.assertLessEqual(len(seen), ai_combo.JUDGE_ENDS)
        self.assertGreater(usual.damage, judged.damage)
        self.assertIn('eight', [card['instance_id'] for card in judged.end.state['players']['p1']['zones']['hand']])
        self.assertTrue(all(plan.value >= usual.value - ai_combo.JUDGE_MARGIN for plan in seen))

    def test_a_judge_that_knows_nothing_leaves_the_formula_in_charge(self):
        engine = combo_engine()
        actions = engine.observe('p1', include_memory=True)['legal_actions']
        usual = ai_combo.ComboPlanner(engine, 'p1', routes={}).plan(actions)

        silent = ai_combo.ComboPlanner(engine, 'p1', routes={}).plan(actions, lambda plans: [None] * len(plans))

        self.assertEqual((silent.route, silent.damage), (usual.route, usual.damage))

    def test_a_combo_found_in_a_sibling_position_is_replayed(self):
        # 레디 수읽기: 상대 카드만 다른 배틀에서 같은 콤보가 또 열린다. 상대의 남은 체력과 FP가 달라도 같은 길을 다시 찾지 않는다.
        memo, first, second = {}, combo_engine(), combo_engine()
        second.state['players']['p2'].update({'hp': 4100, 'fp': -1})

        plans = [ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, memo=memo) for engine in (first, second)]

        self.assertEqual(len(memo), 1)
        self.assertEqual((plans[1].route, plans[1].damage), (plans[0].route, plans[0].damage))
        self.assertEqual(plans[1].nodes, len(plans[0].path))
        self.assertLess(plans[1].nodes, plans[0].nodes)
        self.assertEqual(plans[1].end.state['players']['p2']['hp'], 4100 - plans[1].damage)

    def test_a_remembered_combo_that_no_longer_links_is_searched_again(self):
        engine = combo_engine()
        observation, memo = engine.observe('p1', include_memory=True), {}
        plan = ai_combo.plan_combo(engine, observation, 'p1', routes={}, memo=memo)
        for broken in (
            replace(plan, path=(*plan.path[:1], ('p1', 'play_combo_card', '{}', None))), replace(plan, path=plan.path[:1]), replace(plan, damage=1.0),
        ):
            again = ai_combo.plan_combo(engine, observation, 'p1', routes={}, memo={key: broken for key in memo})
            self.assertEqual((again.route, again.damage), (plan.route, plan.damage))

    def test_a_rival_who_can_be_finished_is_searched_separately(self):
        memo = {}
        for hp in (5000, 1500, 1600):
            engine = combo_engine()
            engine.state['players']['p2']['hp'] = hp
            ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, memo=memo)

        self.assertEqual(len(memo), 3)

    def test_leaving_a_catch_does_not_crowd_out_one_that_pays_later(self):
        # 첫 타만 보면 FP 8을 지키는 쪽(250)이 콤보를 여는 캐치(180)보다 높다. 레디 수읽기처럼 한 길만 훑어도 콤보까지 보고 골라야 한다.
        engine = catch_engine(
            attack('opener', 'p1', frame=8, damage=300, hit='콤보'), attack('plain', 'p1', frame=5, damage=100, hit='2'),
            attack('next', 'p1', frame=9, damage=600), attack('last', 'p1', frame=10, damage=400),
        )

        plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, max_nodes=14, passes=((1, 2),))

        self.assertEqual(plan.action['type'], 'play_catch_card')
        self.assertGreater(plan.damage, 300)

    def test_ending_a_combo_does_not_crowd_out_its_first_card(self):
        # 라이브 #2906: 콤보의 첫 카드는 둘째 카드를 고를 때까지 데미지가 찍히지 않는다. FP가 뒤져 있으면 콤보를 끝내(양쪽 FP 0) 얻는 값이 더 커 보여서,
        # 한 길만 훑을 때 "끝내기"가 그 자리를 차지하고 800 데미지 콤보를 보지 못했다.
        engine = combo_engine()
        engine.state['players']['p2']['fp'] = 3

        plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, max_nodes=20, passes=((1, 3),))

        self.assertEqual(plan.action['type'], 'select_combo_first')
        self.assertGreater(plan.damage, 0)

    def test_a_catch_waiting_on_an_effect_is_not_taken_for_a_harmless_one(self):
        # 라이브 #2947, #3015: 니아의 「라이! 촙!」은 데미지가 들어가기 전에 효과를 고르는 차례가 끼어든다. 그때를 0 데미지로 보고 바로 400이 찍히는 캐치를 골라,
        # 이어지는 2,000 데미지 콤보를 "막힌다"고 여겼다.
        cards = [
            attack('opener', 'p1', frame=8, damage=500, hit='콤보'), attack('quick', 'p1', frame=7, damage=400, hit='2'),
            attack('next', 'p1', frame=9, damage=600), attack('last', 'p1', frame=10, damage=400),
        ]
        rules = ruleset(*cards)
        rules['cards'][cards[0]['code']]['effect_definition'] = {**EMPTY_DEFINITION, 'abilities': [{
            'id': 'opener-n1', 'kind': 'effect', 'mode': 'optional', 'visibility': 'public', 'timing': 'use', 'trigger': {'event': 'use'},
            'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 1}],
        }]}

        engine = catch_engine(*cards, rules=rules)
        plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, max_nodes=30, passes=((1, 3),))

        self.assertEqual(plan.action['payload']['card_instance_id'], 'opener')
        self.assertGreater(plan.damage, 1000)

    def test_a_catch_worth_less_than_the_frames_is_left(self):
        engine = catch_engine(attack('plain', 'p1', frame=5, damage=100, hit='2'))

        for passes in (((1, 2),), ai_combo.PASSES):
            plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={}, passes=passes)
            self.assertEqual(plan.action['type'], 'decline_catch')

    def test_a_rival_who_is_nearly_down_is_hit_instead_of_saving_frames(self):
        # 라이브 #2902: 상대 체력 500에서 FP를 아끼려고 300 데미지 캐치를 포기했다. 같은 캐치라도 상대가 얼마 남지 않았으면 값이 크다.
        for hp, wanted in ((5000, 'decline_catch'), (500, 'play_catch_card')):
            engine = catch_engine(attack('plain', 'p1', frame=5, damage=100, hit='2'))
            engine.state['players']['p2']['hp'] = hp

            plan = ai_combo.plan_combo(engine, engine.observe('p1', include_memory=True), 'p1', routes={})

            self.assertEqual(plan.action['type'], wanted, hp)

    def test_frames_stop_paying_after_a_few_and_life_is_dearer_near_the_end(self):
        leads = [ai_combo.fp_worth(lead) for lead in range(0, 29)]
        self.assertEqual(leads, sorted(leads))
        self.assertEqual(leads[5], leads[28])                                    # 콤보로 FP를 28까지 쌓아도 5와 같다
        self.assertEqual(ai_combo.fp_worth(-3), -ai_combo.fp_worth(3))
        steps = [ai_combo.hp_worth(hp + 100) - ai_combo.hp_worth(hp) for hp in range(0, 6000, 100)]
        self.assertTrue(all(first >= second - 1e-6 for first, second in zip(steps, steps[1:])))
        self.assertEqual(ai_combo.hp_worth(0), 0)
        self.assertAlmostEqual(ai_combo.hp_worth(2600) - ai_combo.hp_worth(2500), 100)

    def test_a_combo_that_leaves_no_cards_and_no_get_is_not_played(self):
        # 「키스 슈타이너」: 쓰면 이번 겟을 건너뛴다. 마지막 손패까지 쓰면 다음 턴부터 무응답이 쌓여 실격하므로 피해가 커도 콤보를 끝낸다.
        self.assertEqual(play_combo(self.skip_engine(None), routes={}), ['six', 'seven'])
        self.assertEqual(play_combo(self.skip_engine('controller'), routes={}), [])

    def test_making_the_rival_skip_a_get_is_worth_as_much_as_losing_one(self):
        plans = {}
        for who in (None, 'opponent'):
            position = self.skip_engine(who)
            plans[who] = ai_combo.plan_combo(position, position.observe('p1', include_memory=True), 'p1', routes={})

        self.assertEqual(plans['opponent'].damage, plans[None].damage)
        self.assertEqual(plans['opponent'].value - plans[None].value, ai_combo.SKIP_GET_PENALTY)

    @staticmethod
    def skip_engine(who):
        """p1의 콤보 차례. 남은 패는 두 장이고, 7속도는 ``who``(controller, opponent)가 이번 겟을 건너뛰게 한다."""
        p1 = [
            attack('starter', 'p1', frame=4, damage=500, hit='콤보', counter='콤보'),
            attack('six', 'p1', frame=6, damage=900), attack('seven', 'p1', frame=7, damage=900),
        ]
        p2 = [attack('slow', 'p2', frame=9), attack('spare', 'p2', frame=10)]
        rules = ruleset(*p1, *p2)
        if who:
            rules['cards'][p1[2]['code']]['effect_definition'] = {**EMPTY_DEFINITION, 'abilities': [{
                'id': 'seven-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'combo', 'trigger': {'event': 'combo'},
                'effects': [{'op': 'skip_get', 'player': {who: True}}],
            }]}
        engine = AutomaticGameEngine.initialize(base_state(p1, p2), rules, now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='skip-test')
        for role in ('p1', 'p2'):
            submit(engine, role, 'pass_phase')
        submit(engine, 'p1', 'ready_card', 'starter')
        submit(engine, 'p2', 'ready_card', 'slow')
        return engine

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

    def test_normal_and_hard_use_the_neural_policy_and_a_deck_can_opt_out(self):
        engine = combo_engine()
        observation = engine.observe('p1', include_memory=True)
        off = {**normalize_profile({}), 'neural': {'enabled': False}}
        cases = (
            (ai_difficulty.EASY, None, False), (ai_difficulty.NORMAL, None, True), (ai_difficulty.NORMAL, off, False),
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
