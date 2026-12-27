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
from .game import ai_difficulty, neural_ai
from .game.ai_combo import plan_combo
from .game.ai_decisions import annotate_effect_codes
from .game.ai_player import decide_action
from .game.ai_profile import ProfileError, parse_profile_text
from .game.engine import AutomaticGameEngine
from .test_ai_combo import combo_engine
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


def get_engine():
    """첫 배틀이 끝나 p1이 가져올 카드를 고르는 국면. 리스트에 센 카드와 약한 카드가 있다."""
    p1 = [attack('p1-fast', 'p1', frame=4), attack('p1-slow', 'p1', frame=9, damage=900), defense('p1-guard', 'p1')]
    p2 = [attack('p2-fast', 'p2', frame=5), attack('p2-slow', 'p2', frame=8), defense('p2-guard', 'p2')]
    listed = [attack('p1-strong', 'p1', frame=3, damage=1200), attack('p1-weak', 'p1', frame=15, damage=100)]
    state = base_state(p1, p2)
    state['players']['p1']['zones']['list'] = listed
    engine = AutomaticGameEngine.initialize(
        state, ruleset(*p1, *p2, *listed), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='get-test',
    )
    idle = {'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind'}
    for _step in range(20):
        if engine.state['phase'] == 'get' and engine.engine_state.get('current_actor') == 'p1':
            return engine
        role, action = next(
            (role, action) for role in ('p1', 'p2') for action in engine.legal_actions(role)
            if action['type'] not in idle and (action['type'] != 'ready_card' or action['payload']['card_instance_id'] in ('p1-fast', 'p2-guard'))
        )
        engine.submit_action(role, action['action_id'], {})
    raise AssertionError('겟 차례가 오지 않았다')


def effect_engine(target):
    """배틀 중, p1이 "사용 시 1000 데미지를 줄 수 있다"를 쓸지 고르는 국면. 데미지를 받는 쪽은 ``target``(opponent, controller)이다."""
    p1 = [attack('p1-fast', 'p1', frame=4), defense('p1-guard', 'p1')]
    p2 = [attack('p2-slow', 'p2', frame=8), defense('p2-guard', 'p2')]
    rules = ruleset(*p1, *p2)
    rules['cards'][p1[0]['code']]['effect_definition'] = {'schema_version': 1, 'abilities': [{
        'id': 'optional-damage', 'kind': 'effect', 'mode': 'optional', 'visibility': 'public', 'timing': 'use', 'trigger': {'event': 'use'},
        'effects': [{'op': 'deal_damage', 'player': {target: True}, 'amount': 1000}],
    }]}
    engine = AutomaticGameEngine.initialize(base_state(p1, p2), rules, now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='effect-test')
    for role, kind, card in (('p1', 'pass_phase', None), ('p2', 'pass_phase', None), ('p1', 'ready_card', 'p1-fast'), ('p2', 'ready_card', 'p2-slow')):
        action = next(a for a in engine.legal_actions(role) if a['type'] == kind and (card is None or a['payload']['card_instance_id'] == card))
        engine.submit_action(role, action['action_id'], {})
    assert (engine.engine_state.get('pending_decision') or {}).get('owner') == 'p1'
    return engine


def lumen_engine(target):
    """턴이 시작될 때(루멘 단계) p1이 "1000 데미지를 줄 수 있다"를 쓸지 고르는 국면."""
    trait = {**attack('p1-trait', 'p1', code='TRAIT'), 'type': '특성', 'face_up': True}
    p1 = [attack('p1-fast', 'p1', frame=4), defense('p1-guard', 'p1')]
    p2 = [attack('p2-slow', 'p2', frame=8), defense('p2-guard', 'p2')]
    state, rules = base_state(p1, p2), ruleset(trait, *p1, *p2)
    state['players']['p1']['zones']['passive'] = [trait]
    rules['cards']['TRAIT']['effect_definition'] = {'schema_version': 1, 'abilities': [{
        'id': 'start-damage', 'kind': 'effect', 'mode': 'optional', 'visibility': 'public', 'timing': 'function', 'trigger': {'event': 'turn_start'},
        'active_zones': ['passive'], 'effects': [{'op': 'deal_damage', 'player': {target: True}, 'amount': 1000}],
    }]}
    engine = AutomaticGameEngine.initialize(state, rules, now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='lumen-test')
    assert engine.state['phase'] == 'lumen' and (engine.engine_state.get('pending_decision') or {}).get('owner') == 'p1'
    return engine


def order_engine():
    """루멘 단계에 상대 체력을 깎는 두 효과가 함께 일어나 "무엇을 먼저"를 묻는 국면. 아무것도 고르지 않으면 둘 다 쓰지 않는다."""
    p1 = [attack('p1-fast', 'p1', frame=4), attack('p1-slow', 'p1', frame=9, damage=900), defense('p1-guard', 'p1')]
    p2 = [attack('p2-fast', 'p2', frame=5), defense('p2-guard', 'p2')]
    rules, state = ruleset(*p1, *p2), base_state(p1, p2)
    state['players']['p1']['zones']['passive'] = [{'instance_id': 'p1-trait', 'kind': 'card', 'owner': 'p1', 'code': 'TRAIT', 'name': '특성', 'type': '특성', 'face_up': True}]
    rules['cards']['TRAIT'] = {'code': 'TRAIT', 'name': '특성', 'type': '특성', 'effect_definition': {'schema_version': 1, 'abilities': [{
        'id': f'damage-{amount}', 'kind': 'effect', 'mode': 'optional', 'visibility': 'public', 'timing': 'function', 'trigger': {'event': 'turn_start'},
        'active_zones': ['passive'], 'effects': [{'op': 'deal_damage', 'player': {'opponent': True}, 'amount': amount}],
    } for amount in (600, 900)]}}
    return AutomaticGameEngine.initialize(state, rules, now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='order-test')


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
        # 평가 신경망이 든 모델 가운데 가장 새것(지금 "어려움"이 쓰는 것)
        model = next((name for name in reversed(neural_ai.available_models()) if (neural_ai.MODELS_DIR / name / 'critic_fp16.npz').is_file()), None)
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

    def test_only_hard_reads_the_mind_of_the_rival(self):
        # 상대가 내 카드를 예상하고 받아치는 정도를 예측에 넣는 것은 어려움만 한다. 모델은 난이도끼리 함께 쓰므로 설정이 다음 판단에 남지 않아야 한다.
        from .game.neural.play_ai.rival_mind import reread

        seen = {}
        for level in ('hard', 'normal', 'hard'):
            engine = ready_engine()
            with patch('battlelog.game.neural.export.light_agent.reread', wraps=reread) as spy:
                decision = decide_action(engine, observe(engine), 'p1', weights=None, seed='mind', difficulty={'level': level, 'strength': 1.0})
            self.assertEqual(spy.called, level == 'hard')
            look = decision.details['look']
            self.assertAlmostEqual(sum(look['rival'].values()), 1.0, delta=0.01)
            self.assertEqual(set(look['usual']), {'P2-FAST', 'P2-GUARD'})          # 버릇은 보통과 싸운 판에서도 센다(ai_habits)
            seen.setdefault(level, []).append(look['rival'])

        self.assertEqual(*seen['hard'])
        self.assertNotEqual(seen['hard'][0], seen['normal'][0])

    def test_the_opening_of_the_last_game_is_played_less(self):
        # 사람은 지난 판에서 본 AI의 첫 카드를 기억하고 첫 턴에 받아친다. 보통도 같은 카드로 시작하는 일을 줄인다.
        for level in ('hard', 'normal'):
            shares = []
            for habits in (None, {'@openings': ['P1-FAST', 'P1-FAST']}):
                engine, seen = ready_engine(), []
                from .game.neural.play_ai.ready_lookahead import guard_scores

                def spy(*args, **kwargs):
                    seen.append(kwargs['fade'])
                    return guard_scores(*args, **kwargs)

                with patch('battlelog.game.neural.export.light_agent.guard_scores', spy):
                    decide_action(engine, observe(engine), 'p1', weights=None, seed='open', difficulty={'level': level, 'strength': 1.0}, habits=habits)
                shares.append(seen[0])
            self.assertEqual(shares[0].max(), 0.0)
            self.assertEqual((shares[1] > 0).sum(), 1)

    def test_the_ready_is_mixed_so_that_being_read_costs_little(self):
        # 가위바위보: 상대가 바위를 자주 낸다고 예측해도 보자기만 내면, 그것을 읽은 상대의 가위에 매번 진다.
        import numpy as np

        from .game.neural.play_ai.ready_lookahead import guarded_mix

        wins = np.array([[0.5, 0.0, 1.0], [1.0, 0.5, 0.0], [0.0, 1.0, 0.5]])      # 내 바위·보·가위 × 상대 바위·보·가위
        guess = np.array([0.6, 0.2, 0.2])
        sure, safe = guarded_mix(wins, guess, 0.0), guarded_mix(wins, guess, neural_ai.LOOK_WORST)

        self.assertEqual(list(sure), [0.0, 1.0, 0.0])
        self.assertEqual(int(safe.argmax()), 1)
        self.assertGreater((safe @ wins).min(), (sure @ wins).min() + 0.2)      # 읽혀도 크게 덜 진다
        self.assertGreater(safe @ wins @ guess, 0.5)                             # 예측이 맞으면 반반보다 낫다

    def test_the_card_of_the_last_turns_is_played_less_when_another_is_as_good(self):
        # "같은 카드를 반복해서 예상이 된다"는 의견(2026-12-24): 값이 같은 카드가 있으면 방금 두 번 낸 카드를 덜 낸다.
        import numpy as np

        from .game.neural.play_ai.ready_lookahead import guard_scores

        def odds(played):
            hand = [attack('p1-one', 'p1', frame=5), attack('p1-two', 'p1', frame=5)]
            rival = [attack('p2-fast', 'p2', frame=5), attack('p2-slow', 'p2', frame=7)]
            engine = AutomaticGameEngine.initialize(
                base_state(hand, rival), ruleset(*hand, *rival), now=datetime(2026, 8, 17, tzinfo=timezone.utc), seed='habit-test',
            )
            for role in ('p1', 'p2'):
                action = next(a for a in engine.legal_actions(role) if a['type'] == 'pass_phase')
                engine.submit_action(role, action['action_id'], {})
            engine.engine_state['battle_result_history'] = [
                {'turn': turn, 'player': side, 'result': 'hit', 'card': {'code': code}, 'fp': 0}
                for turn in range(played) for side, code in (('p1', hand[0]['code']), ('p2', rival[0]['code']))
            ]
            seen = []

            def spy(*args, **kwargs):
                seen.append(guard_scores(*args, **kwargs))
                return seen[-1]

            with patch('battlelog.game.neural.export.light_agent.guard_scores', spy):
                self.look(engine)
            p = np.exp(seen[0] - seen[0].max())
            return dict(zip([card['code'] for card in hand], p / p.sum()))[hand[0]['code']]

        self.assertAlmostEqual(odds(0), 0.5, delta=0.05)
        self.assertLess(odds(2), 0.35)

    def test_a_get_is_chosen_by_playing_out_the_next_turn(self):
        engine = get_engine()
        before = repr((engine.state, engine.engine_state))

        decision = self.look(engine)

        look = decision.details['look']
        self.assertEqual(decision.action['type'], 'select_get_card')
        self.assertGreater(look['win']['P1-STRONG'], look['win']['P1-WEAK'])
        self.assertTrue(set(look['rival']) <= {'P2-FAST', 'P2-SLOW', 'P2-GUARD'})
        self.assertEqual(repr((engine.state, engine.engine_state)), before)

    def test_passing_up_a_card_is_a_last_resort(self):
        # 자가대국으로 배운 정책은 가져올 수 있는 턴의 절반 가까이를 넘겼다. 정책이 넘기기를 꽤 좋아해도 카드를 가져와야 한다.
        def likes_passing(action):
            return 3.0 if action['type'] == 'pass_phase' else 0.0

        self.assertEqual(self.look(get_engine(), bonus=likes_passing).action['type'], 'select_get_card')
        self.assertEqual(self.look(get_engine(), bonus=likes_passing, busy=True).action['type'], 'pass_phase')

    def test_the_card_just_taken_is_not_thrown_away(self):
        # 자가대국으로 배운 정책은 패 한도에 걸리면 수읽기로 골라 온 카드를 절반이나 바로 버렸다.
        engine = get_engine()
        engine.state['players']['p1']['character'] = {'hand_limit': 3}
        action = next(a for a in engine.legal_actions('p1') if a['payload'].get('card_instance_id') == 'p1-strong')
        engine.submit_action('p1', action['action_id'], {})
        self.assertEqual(engine.engine_state['pending_decision']['kind'], 'hand_limit_discard')
        before = repr((engine.state, engine.engine_state))

        decision = self.look(engine)

        keep = decision.details['look']['keep']      # 그 카드를 버렸을 때 다음 턴 손패의 값
        self.assertEqual(set(keep), {'p1-strong', 'p1-fast', 'p1-slow', 'p1-guard'})
        self.assertEqual(min(keep, key=keep.get), 'p1-strong')
        self.assertEqual(len(decision.selections['selected']), 1)
        self.assertNotEqual(decision.selections['selected'], ['p1-strong'])
        self.assertEqual(repr((engine.state, engine.engine_state)), before)
        self.assertNotIn('look', self.look(engine, busy=True).details)

    def test_an_effect_is_used_only_when_the_battle_ends_better_for_it(self):
        for target, wanted in (('opponent', True), ('controller', False)):
            engine = effect_engine(target)
            before = repr((engine.state, engine.engine_state))

            decision = self.look(engine)

            chosen = decision.selections.get('selected') or []
            self.assertEqual(bool(chosen) and chosen != ['decline'], wanted, target)
            self.assertEqual(len(decision.details['look']['win']), 2)
            self.assertEqual(repr((engine.state, engine.engine_state)), before)
            self.assertNotIn('look', self.look(engine, busy=True).details)

    def test_an_effect_outside_battle_is_judged_at_the_next_ready(self):
        from .game.neural.play_ai import ready_lookahead

        for target, wanted in (('opponent', True), ('controller', False)):
            engine = lumen_engine(target)
            before = repr((engine.state, engine.engine_state))
            stops = []
            original = ready_lookahead.next_ready

            def spy(*args, **kwargs):
                stops.append(original(*args, **kwargs))
                return stops[-1]

            with patch.object(ready_lookahead, 'next_ready', spy):
                decision = self.look(engine)

            chosen = decision.selections.get('selected') or []
            self.assertEqual(bool(chosen) and chosen != ['decline'], wanted, target)
            self.assertEqual([(stop.state['turn'], stop.state['phase']) for stop in stops], [(1, 'ready')] * 2)      # 같은 턴의 레디에서 잰다
            self.assertEqual(repr((engine.state, engine.engine_state)), before)

    def test_what_comes_first_is_played_out_only_for_effects_that_are_saved(self):
        from .game.neural.play_ai import reserve

        engine = order_engine()
        pending = engine.engine_state['pending_decision']
        self.assertEqual((pending['kind'], pending['minimum'], len(pending['options'])), ('effect_order', 0, 2))
        self.assertNotIn('look', self.look(engine).details)          # 아끼지 않는 효과끼리의 차례는 정책이 고른다

        with patch.object(reserve, 'MEASURED', frozenset({pending['options'][0]['ability_id']})):
            decision = self.look(engine)

        self.assertEqual(len(decision.details['look']['win']), 3)
        self.assertEqual(len(decision.selections['selected']), 1)          # 정책만으로 고르던 때는 이런 물음을 그냥 넘기곤 했다

    def test_the_end_of_a_combo_is_judged_by_the_network(self):
        engine = combo_engine()
        observation = observe(engine)
        plans = []

        def judge(engine, role, neural, weights=None):
            def values(found):
                plans.append(len(found))
                return [float(index) for index in range(len(found))]         # 식으로 가장 나쁜 끝을 가장 좋게 본다
            return values

        with patch('battlelog.game.neural_ai.combo_judge', judge):
            judged = decide_action(engine, observation, 'p1', weights=None, seed='combo', difficulty={'level': 'hard', 'strength': 1.0})
        usual = decide_action(engine, observation, 'p1', weights=None, seed='combo', difficulty={'level': 'normal', 'strength': 1.0})

        self.assertGreater(plans[0], 1)
        self.assertLess(judged.details['combo_plan']['damage'], usual.details['combo_plan']['damage'])

    def test_plans_are_worth_what_the_battle_leaves(self):
        engine = combo_engine()
        judge = neural_ai.combo_judge(engine, 'p1', ai_difficulty.HARD_NEURAL)
        if judge is None:
            self.skipTest('평가 신경망이 든 모델이 없다')
        plan = plan_combo(engine, observe(engine), 'p1', routes={})
        before = plan.end.state['players']['p2']['hp']

        value, = judge([plan])

        self.assertTrue(0.5 < value < 1.0)              # 크게 앞선 콤보의 끝
        self.assertEqual(plan.end.state['players']['p2']['hp'], before)
        self.assertIsNone(neural_ai.combo_judge(engine, 'p1', None))
        self.assertIsNone(neural_ai.combo_judge(engine, 'p1', {'enabled': True, 'model': 'gen21', 'search': False}))

    def test_a_wider_spread_plays_more_of_the_hand(self):
        engine, seen = ready_engine(), {}
        for spread in (None, 5.0):
            neural = {**ai_difficulty.HARD_NEURAL, **({} if spread is None else {'spread': spread})}
            if neural_ai.load_agent(neural) is None:
                self.skipTest('모델이 없다')
            picks = [neural_ai.choose_neural_action(engine, observe(engine), 'p1', neural, seed=f's{index}').action['card']['code'] for index in range(16)]
            seen[spread] = len(set(picks))

        self.assertEqual(seen[5.0], 3)                     # 손패 세 장을 두루 낸다
        self.assertLess(seen[None], 3)
        agent = neural_ai.load_agent(ai_difficulty.HARD_NEURAL)
        self.assertEqual(agent.look_spread, neural_ai.LOOK_SPREAD)      # 보통과 어려움이 모델을 함께 써도 설정은 섞이지 않는다
        self.assertIs(agent, neural_ai.load_agent(ai_difficulty.NORMAL_NEURAL))

    def test_busy_server_skips_the_look_ahead(self):
        self.assertNotIn('look', self.look(ready_engine(), busy=True).details)
        self.assertNotIn('look', self.look(get_engine(), busy=True).details)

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
