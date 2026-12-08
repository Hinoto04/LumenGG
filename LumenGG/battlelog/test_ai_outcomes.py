"""레디 결과표를 카드별 수치표로 채우는 평가(ai_outcomes)와 열 정리."""

from django.test import SimpleTestCase

from .game.ai import choose_action
from .game.ai_matrix import dominated_free_columns, ready_matrix
from .game.ai_outcomes import (
    MIN_SAMPLES, WIN_VALUE, OutcomeRecorder, OutcomeTable, TableReadyEvaluator, build_ready_evaluator,
    catch_after, state_key, table_for_profile,
)
from .game.ai_profile import ProfileError, parse_profile_text
from .test_ai_matrix import ready_engine
from .test_automatic_engine import attack, defense


def ready_actions(engine, side='p1'):
    return [action for action in engine.legal_actions(side) if action['type'] == 'ready_card']


class OutcomeTableTests(SimpleTestCase):
    def test_default_gain_uses_printed_damage_and_fp(self):
        card = {'code': 'A', 'damage': '700', 'hit': '+2'}

        gain = OutcomeTable().gain(card, 'hit')

        self.assertEqual(gain['damage'], 700)
        self.assertEqual(gain['fp'], 2)
        self.assertEqual(OutcomeTable().gain(card, 'countered')['damage'], 0)

    def test_few_samples_blend_with_the_default(self):
        table = OutcomeTable({'A': {'results': {'hit': {'n': 1, 'damage': 1600, 'fp': 0, 'counter': 3, 'card': 0}}}})

        gain = table.gain({'code': 'A', 'damage': '400'}, 'hit')

        self.assertAlmostEqual(gain['damage'], (1600 + 2 * 400) / MIN_SAMPLES)
        self.assertAlmostEqual(gain['counter'], 1.0)

    def test_measured_combo_damage_carries_to_unmeasured_starters(self):
        table = OutcomeTable({'A': {
            'character_id': 7, 'printed_damage': 400, 'combo': {'hit': True},
            'results': {'hit': {'n': 4, 'damage': 2400, 'fp': 0, 'counter': 0, 'card': 0}},
        }})

        gain = table.gain({'code': 'B', 'damage': '500', 'hit': '콤보', 'character_id': 7}, 'hit')

        self.assertEqual(gain['damage'], 2500)

    def test_profile_overrides_win(self):
        profile = parse_profile_text(
            '[outcome."A".hit]\ndamage = 2000\ncounter = 3\n[resources]\ncounter = 400\n'
        )
        table, rates = table_for_profile(profile, OutcomeTable({'A': {'results': {
            'hit': {'n': 9, 'damage': 900, 'fp': 1, 'counter': 0, 'card': 0},
        }}}))

        gain = table.gain({'code': 'A', 'damage': '400'}, 'hit')

        self.assertEqual((gain['damage'], gain['counter'], gain['fp']), (2000, 3, 1))
        self.assertEqual(rates['counter'], 1.0)

    def test_profile_rejects_unknown_result_and_resource(self):
        with self.assertRaises(ProfileError) as raised:
            parse_profile_text('[outcome."A".hitt]\ndamage = 1\n[outcome."B".hit]\nmana = 1\n')

        self.assertIn('hitt', str(raised.exception))
        self.assertIn('mana', str(raised.exception))

    def test_drift_needs_enough_judgments(self):
        table = OutcomeTable({'A': {'judged': 2, 'drift': 2}, 'B': {'judged': 10, 'drift': 5}})

        self.assertFalse(table.drifts({'code': 'A'}))
        self.assertTrue(table.drifts({'code': 'B'}))


class TableEvaluatorTests(SimpleTestCase):
    def test_cells_follow_the_judgment_and_table(self):
        fast = attack('fast', 'p1', frame=3, damage=500)
        slow = attack('slow', 'p1', frame=9, damage=500)
        rival = attack('rival', 'p2', frame=6, damage=400)
        engine = ready_engine([fast, slow], [rival])
        observation = engine.observe('p1', include_memory=True)
        evaluator = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())
        by_id = {action['card']['instance_id']: action for action in ready_actions(engine)}
        rival_card = observation['memory']['rival_hand'][0]

        self.assertGreater(evaluator(by_id['fast'], rival_card), 0)
        self.assertLess(evaluator(by_id['slow'], rival_card), 0)

    def test_lethal_damage_adds_the_win_value(self):
        fast = attack('fast', 'p1', frame=3, damage=500)
        engine = ready_engine([fast, attack('slow', 'p1', frame=9)], [attack('rival', 'p2', frame=6)])
        engine.state['players']['p2']['hp'] = 500
        observation = engine.observe('p1', include_memory=True)
        evaluator = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'fast')

        self.assertGreater(evaluator(action, observation['memory']['rival_hand'][0]), WIN_VALUE)

    def test_choose_action_reports_a_table_evaluation(self):
        engine = ready_engine(
            [attack('fast', 'p1', frame=3), attack('even', 'p1', frame=6), attack('slow', 'p1', frame=9)],
            [attack('rival', 'p2', frame=6)],
        )
        observation = engine.observe('p1', include_memory=True)

        decision = choose_action(
            observation, 'p1', seed='t', temperature=0,
            ready_evaluator=build_ready_evaluator(engine, observation, 'p1', engine_cells=False),
        )

        self.assertEqual(decision.action['card']['instance_id'], 'fast')
        self.assertTrue(decision.details['table_evaluated'])
        self.assertFalse(decision.details['engine_evaluated'])
        self.assertEqual(decision.details['engine_cells'], 0)


class CatchCellTests(SimpleTestCase):
    """판정 FP가 여는 캐치는 측정 평균 대신 아는 손패로 따진다(요한 다운 가드 → 메두사 캐치)."""

    # 가드당하면 상대 캐치로 FP가 0이 되고 데미지는 가드 카드 쪽에 섞여, 측정값만으로는 거의 손해가 없어 보인다.
    CAUGHT_AVERAGE = {
        'POKE': {'results': {'guarded': {'n': 20, 'damage': 0, 'fp': 0, 'counter': 0, 'card': 1}}},
        'BLOCK': {'results': {'guard': {'n': 20, 'damage': 150, 'fp': 0, 'counter': 0, 'card': 1}}},
    }

    def cell(self, rival_extra, *, table=None):
        poke = attack('poke', 'p1', frame=4, position='상단')
        poke['guard'] = '-6'
        engine = ready_engine([poke, attack('other', 'p1', frame=9)], [defense('block', 'p2'), *rival_extra])
        observation = engine.observe('p1', include_memory=True)
        evaluator = TableReadyEvaluator(observation, 'p1', table=table or OutcomeTable(self.CAUGHT_AVERAGE))
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'poke')
        block = next(card for card in observation['memory']['rival_hand'] if card['instance_id'] == 'block')
        return evaluator(action, block)

    def test_catch_after_follows_the_fp_rule(self):
        self.assertEqual(catch_after(0, -6), ('mine', 6))
        self.assertEqual(catch_after(3, 0), ('mine', 3))
        self.assertEqual(catch_after(-6, 0), ('theirs', 6))
        self.assertEqual(catch_after(0, 2), ('theirs', 2))
        self.assertIsNone(catch_after(2, -1))
        self.assertIsNone(catch_after(0, 0))

    def test_guarded_attack_counts_the_rivals_catch(self):
        caught = self.cell([attack('quick', 'p2', frame=6, damage=800)])

        # 손해 = 캐치 800 데미지(2) + 처음 레디 카드(card 1)는 같으니 데미지만 본다. 가드 FP는 캐치로 사라진다.
        self.assertAlmostEqual(caught, -2.0)

    def test_without_a_fast_enough_card_the_fp_lead_remains(self):
        kept = self.cell([attack('slow', 'p2', frame=7, damage=800)])

        self.assertAlmostEqual(kept, -1.0)  # 가드 -6 FP / 6

    def test_my_guard_counts_my_catch(self):
        swing = attack('swing', 'p2', frame=8, position='상단')
        swing['guard'] = '-5'
        quick = attack('quick', 'p1', frame=5, damage=1200)
        engine = ready_engine([defense('block', 'p1'), quick], [swing])
        observation = engine.observe('p1', include_memory=True)
        evaluator = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'block')

        self.assertAlmostEqual(evaluator(action, observation['memory']['rival_hand'][0]), 3.0)


    def test_effect_catch_after_a_guard_counts_without_fp(self):
        """리타 「나의 영혼은 성녀를 위해」처럼 방어 뒤 효과로 캐치하는 수비에 막히면 캐치 데미지까지 본다."""
        poke = attack('poke', 'p1', frame=4, position='상단')
        poke['guard'] = '0'
        engine = ready_engine([poke, attack('other', 'p1', frame=9)], [defense('saint', 'p2'), attack('quick', 'p2', frame=9, damage=800)])
        observation = engine.observe('p1', include_memory=True)
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'poke')
        saint = next(card for card in observation['memory']['rival_hand'] if card['instance_id'] == 'saint')
        plain = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())(action, saint)
        observation['effect_combo_codes'] = {'start_combo': [], 'grant_catch': ['SAINT'], 'catch_speed': {'SAINT': 10.0}}
        caught = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())(action, saint)

        self.assertAlmostEqual(plain, 0.0)
        self.assertAlmostEqual(caught, -2.0)  # 9속도 800 캐치(속도 상한 10)


class ClashCellTests(SimpleTestCase):
    """서로 상쇄한 칸. 사용자 제보(2026-12): 델피 AI가 10턴 가까이 숏 클러치만 냈다.

    숏 클러치(5속, 400, 히트 1)는 제트 라이징(11속, 700, 중단 상쇄, 히트 콤보)에 상쇄당해 매번 300을
    맞았는데, AI는 숏 클러치의 히트 FP 1로 캐치가 열린다고 보고 측정 데미지를 지워 +0.6으로 셌다.
    """

    def cell(self, rival_hit, table):
        jab = attack('jab', 'p1', frame=5, damage=400, position='중단', hit='1')
        rising = attack('rising', 'p2', frame=11, damage=700, position='중단', special='중단 상쇄', hit=rival_hit)
        rising['g_mid'] = '상쇄'
        engine = ready_engine([jab, attack('other', 'p1', frame=9)], [rising])
        observation = engine.observe('p1', include_memory=True)
        evaluator = TableReadyEvaluator(observation, 'p1', table=OutcomeTable(table))
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'jab')
        rival = observation['memory']['rival_hand'][0]
        return evaluator.outcome(action, rival)

    def test_combo_from_a_clash_keeps_the_measured_damage(self):
        measured = {'RISING': {'results': {'clash': {'n': 20, 'damage': 880, 'fp': 0, 'counter': 0, 'card': 0}}}}
        value, _mine, mine_gain, theirs_gain = self.cell('콤보', measured)

        self.assertEqual(theirs_gain['damage'], 880)  # 콤보 타임 뒤에는 FP 캐치가 없다
        self.assertAlmostEqual(value, 1 / 6 - 880 * 0.0025)

    def test_mutual_clash_deals_the_damage_difference(self):
        value, _mine, mine_gain, theirs_gain = self.cell('0', {})

        # 숏 클러치 FP 1로 캐치가 열리지만 1속 카드가 없어 FP만 남고, 상쇄 데미지 700-400은 상대가 준다.
        self.assertEqual((mine_gain['damage'], theirs_gain['damage']), (0, 300))
        self.assertAlmostEqual(value, 1 / 6 - 300 * 0.0025)


class RefineTests(SimpleTestCase):
    def test_only_drifting_cards_in_kept_columns_are_simulated(self):
        engine = ready_engine(
            [attack('fast', 'p1', frame=3), attack('slow', 'p1', frame=9)],
            [attack('quick', 'p2', frame=4), attack('dull', 'p2', frame=12), attack('odd', 'p2', frame=7)],
        )
        observation = engine.observe('p1', include_memory=True)
        calls = []

        def refiner(action, rival_card):
            calls.append((action['card']['instance_id'], rival_card['instance_id']))
            return 0.0

        table = OutcomeTable({'ODD': {'judged': 10, 'drift': 8}})
        evaluator = TableReadyEvaluator(observation, 'p1', table=table, refiner=refiner)

        matrix, options, _coverage = ready_matrix(observation, 'p1', ready_actions(engine), evaluator=evaluator)

        codes = [card['code'] for card in options]
        self.assertNotIn('DULL', codes)  # 'quick'보다 항상 상대에게 나쁜 카드
        self.assertIn('ODD', codes)  # 판정이 자주 바뀌는 카드는 남겨 엔진으로 본다
        self.assertEqual(evaluator.pruned, ['DULL'])
        self.assertEqual(sorted(rival for _mine, rival in calls), ['odd', 'odd'])
        self.assertEqual(matrix[0][codes.index('ODD')], 0.0)

    def test_dominated_columns(self):
        matrix = [[1, 3, 1, 0], [2, 4, 2, 5]]

        self.assertEqual(dominated_free_columns(matrix), [0, 3])
        self.assertEqual(dominated_free_columns(matrix, protected={1}), [0, 1, 3])


class RecorderTests(SimpleTestCase):
    def test_one_battle_is_recorded_for_both_cards(self):
        engine = ready_engine([attack('fast', 'p1', frame=3, damage=500)], [defense('wall', 'p2', top='방어')])
        recorder = OutcomeRecorder(engine.ruleset)
        turn = engine.state.get('turn')
        for step in range(60):
            recorder.step(engine)
            if engine.state.get('turn') != turn or engine.engine_state.get('status') != 'running':
                break
            decisions = [
                (side, choose_action(engine.observe(side, include_memory=True), side, seed=f'r{step}', temperature=0))
                for side in ('p1', 'p2')
            ]
            decisions = [(side, d) for side, d in decisions if d]
            side, decision = max(decisions, key=lambda item: item[1].score)
            engine.submit_action(side, decision.action['action_id'], decision.selections, command_id=f'r{step}')
        recorder.finish(engine)

        self.assertEqual(recorder.battles, 1)
        payload = recorder.table_payload()
        self.assertEqual(set(payload['cards']), {'FAST', 'WALL'})
        fast = payload['cards']['FAST']
        self.assertEqual(fast['judged'], 1)
        self.assertEqual(list(fast['results']), ['guarded'])
        self.assertEqual(fast['drift'], 0)


class SpeedOffsetTests(SimpleTestCase):
    def test_state_key_lists_on_off_states_only(self):
        player = {'passive_state': {'charge': {'value': True}, 'howling': {'count': 3, 'value': True}, 'off': {'value': False}}}
        engine_state = {'continuous_states': {'p1': {'saintess': ['src'], 'gone': []}}}

        self.assertEqual(state_key(player, engine_state, 'p1'), 'charge+saintess')

    def test_offset_prefers_card_state_then_state_average(self):
        table = OutcomeTable(
            {'A': {'speed': {'': {'n': 5, 'offset': 0.5}, 'charge': {'n': 4, 'offset': 2.0}}}},
            state_speed={'': {'n': 50, 'offset': 0.2}, 'charge': {'n': 20, 'offset': 2.2}, 'rare': {'n': 1, 'offset': 9}},
        )

        self.assertEqual(table.speed_offset('A'), 0.5)
        self.assertEqual(table.speed_offset('A', 'charge'), 2.0)
        self.assertAlmostEqual(table.speed_offset('B', 'charge'), 2.0)
        self.assertEqual(table.speed_offset('A', 'rare'), 0.5)

    def test_slower_own_card_flips_the_prediction(self):
        engine = ready_engine([attack('cut', 'p1', frame=5), attack('slow', 'p1', frame=9)], [attack('rival', 'p2', frame=6)])
        engine.state['players']['p1'].setdefault('passive_state', {})['charge'] = {'value': True}
        observation = engine.observe('p1', include_memory=True)
        action = next(a for a in ready_actions(engine) if a['card']['instance_id'] == 'cut')
        rival_card = observation['memory']['rival_hand'][0]
        plain = TableReadyEvaluator(observation, 'p1', table=OutcomeTable())
        charged = TableReadyEvaluator(observation, 'p1', table=OutcomeTable(
            {'CUT': {'speed': {'charge': {'n': 5, 'offset': 2.0}}}},
        ))

        self.assertEqual(charged.my_states, 'charge')
        self.assertGreater(plain(action, rival_card), 0)
        self.assertLess(charged(action, rival_card), 0)


class RecorderSpeedTests(SimpleTestCase):
    def test_recorder_keeps_the_real_speed(self):
        engine = ready_engine([attack('fast', 'p1', frame=3, damage=500)], [defense('wall', 'p2', top='방어')])
        recorder = OutcomeRecorder(engine.ruleset)
        turn = engine.state.get('turn')
        for step in range(60):
            recorder.step(engine)
            if engine.state.get('turn') != turn or engine.engine_state.get('status') != 'running':
                break
            decisions = [
                (side, choose_action(engine.observe(side, include_memory=True), side, seed=f's{step}', temperature=0))
                for side in ('p1', 'p2')
            ]
            side, decision = max([(s, d) for s, d in decisions if d], key=lambda item: item[1].score)
            engine.submit_action(side, decision.action['action_id'], decision.selections, command_id=f's{step}')
        recorder.finish(engine)

        payload = recorder.table_payload()
        self.assertEqual(payload['cards']['FAST']['speed'][''], {'n': 1, 'offset': 0.0})
        self.assertIn('', payload['state_speed'])
