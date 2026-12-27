"""손패 콤보 어림(ai_combo_estimate)."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from .game.ai_combo_estimate import HandCombo, estimate_followups, opens_combo, policy_bonus


def card(ident, frame, damage, **extra):
    return {'instance_id': ident, 'code': ident, 'type': '공격', 'frame': frame, 'damage': damage, 'hit': '2', 'counter': '3', **extra}


def rule(**values):
    return {'effect_definition': {'combo_rules': [values]}}


STARTER = card('S', 9, 300, hit='콤보', counter='콤보')


class EstimateTests(SimpleTestCase):
    def test_links_need_the_next_speed_and_lose_damage(self):
        hand = [card('A', 6, 400), card('B', 7, 500), card('C', 9, 600)]
        # A(400-100) → B(500-200) = 600, C만 쓰면 500
        self.assertEqual(estimate_followups(STARTER, hand, {}), 600)

    def test_guards_and_empty_hands_do_not_link(self):
        self.assertEqual(estimate_followups(STARTER, [card('G', None, None, type='수비')], {}), 0)
        self.assertEqual(estimate_followups(STARTER, [], {}), 0)

    def test_printed_combo_rules_count_only_without_conditions(self):
        hand = [card('A', 6, 400), card('B', 9, 500)]
        self.assertEqual(estimate_followups(STARTER, hand, {}), 400)
        self.assertEqual(estimate_followups(STARTER, hand, {'B': rule(speed_options=[7], ignore_damage_penalty=True)}), 800)
        self.assertEqual(estimate_followups(STARTER, hand, {'B': rule(speed_options=[7], condition={'op': 'x'})}), 400)
        self.assertEqual(estimate_followups(STARTER, hand, {'B': rule(min_combo=3)}), 300)


class StateAwareEstimateTests(SimpleTestCase):
    """국면을 주면 상태·카운터에 따라 달라지는 규칙과 효과 데미지까지 센다."""

    ME = {'controller': True}

    def state(self, *, yang=0, states=(), zones=None):
        passive = {'yang': {'count': yang}, **{name: {'value': True} for name in states}}
        return {'players': {
            'p1': {'character': {'id': 8}, 'passive_state': passive, 'zones': {'trait': [{'code': 'UNC-PS-001'}], **(zones or {})}},
            'p2': {'character': {'id': 1}, 'zones': {}},
        }}

    def followups(self, hand, definitions, state, starter=STARTER):
        return estimate_followups(starter, hand, definitions, state=state, side='p1')

    def test_a_rule_counts_only_while_its_state_lasts(self):
        hand = [card('A', 6, 400), card('B', 9, 500)]
        rules = {'B': rule(ignore_speed=True, condition={'op': 'has_state', 'player': self.ME, 'state': 'charge'})}
        self.assertEqual(self.followups(hand, rules, self.state()), 400)
        self.assertEqual(self.followups(hand, rules, self.state(states=['charge'])), 300 + 300)

    def test_a_rule_can_depend_on_the_combo_number(self):
        hand = [card('A', 6, 400), card('B', 7, 500)]
        rules = {'B': rule(ignore_damage_penalty=True, condition={'op': 'gte', 'left': 'context.combo_number', 'right': 3})}
        self.assertEqual(self.followups(hand, rules, self.state()), 300 + 500)

    def test_cards_that_cannot_be_used_in_a_combo_are_not_linked(self):
        hand = [card('A', 6, 400)]
        barred = {'A': {'effect_definition': {'play_condition': {'op': 'not_equals', 'left': 'context.use_context', 'right': 'combo'}}}}
        self.assertEqual(self.followups(hand, {}, self.state()), 300)
        self.assertEqual(self.followups(hand, barred, self.state()), 0)

    def test_effect_damage_counts_once_the_counters_are_there(self):
        """타오의 「양극 유성연섬권」: 양 4개로 100 데미지를 12번. 콤보 도중 짝수 속도 기술로 차는 카운터도 센다."""
        flurry = {'character_id': 8, 'effect_definition': {
            'play_condition': {'op': 'counter_at_least', 'player': self.ME, 'counter': 'yang', 'value': 4}, 'combo_rules': [{'ignore_damage_penalty': True}],
            'abilities': [
                {'mode': 'mandatory', 'trigger': {'event': 'hit', 'events': ['hit', 'counter', 'combo']},
                 'condition': {'op': 'equals', 'left': 'context.event_controller', 'right': self.ME},
                 'effects': [{'op': 'deal_damage', 'player': {'opponent': True}, 'amount': 100, 'repeat': 12}]},
                {'mode': 'mandatory', 'trigger': {'event': 'after_use'}, 'effects': [{'op': 'conditional', 'then': [{'op': 'end_combo'}]}]},
            ],
        }}
        definitions = {'S': {'character_id': 8}, 'A': {'character_id': 8}, 'F': flurry}
        starter, hand = card('S', 8, 300, hit='콤보'), [card('A', 10, 400), card('F', 12, 100), card('Z', 13, 900)]

        self.assertEqual(estimate_followups(starter, hand[:2], definitions), 300)          # 국면을 모르면 인쇄된 100으로만 본다
        self.assertEqual(self.followups(hand, definitions, self.state(yang=4), starter), 1300)
        self.assertEqual(self.followups([*hand, card('B', 11, 200)], definitions, self.state(yang=2), starter), 300 + 0 + 1300)
        self.assertEqual(self.followups(hand, definitions, self.state(yang=1), starter), 800)

    def test_a_hit_that_opens_a_combo_only_in_some_state(self):
        definitions = {'W': {'effect_definition': {'abilities': [{
            'trigger': {'event': 'use'}, 'condition': {'op': 'has_state', 'player': self.ME, 'state': 'yang'},
            'effects': [{'op': 'modify_judgment', 'player': self.ME, 'field': 'hit', 'value': '콤보'}],
        }]}}}
        wheel = card('W', 8, 300, counter='콤보')
        self.assertFalse(opens_combo(wheel, 'hit'))
        self.assertFalse(opens_combo(wheel, 'hit', self.state(), 'p1', definitions))
        self.assertTrue(opens_combo(wheel, 'hit', self.state(states=['yang']), 'p1', definitions))
        self.assertTrue(opens_combo(wheel, 'counter', self.state(), 'p1', definitions))


class HandComboTests(SimpleTestCase):
    def engine(self, hand, side_list=()):
        return SimpleNamespace(
            ruleset={'cards': {}}, state={'players': {'p1': {'zones': {'hand': hand, 'list': list(side_list)}}}},
        )

    def test_ready_bonus_follows_the_hand(self):
        good = HandCombo(self.engine([STARTER, card('A', 6, 700), card('B', 7, 700)]), 'p1')
        bad = HandCombo(self.engine([STARTER, card('A', 6, 200)]), 'p1')
        self.assertGreater(good.ready_bonus(STARTER), 0)
        self.assertLess(bad.ready_bonus(STARTER), 0)
        self.assertEqual(good.ready_bonus(card('A', 6, 700)), 0)
        self.assertEqual(good(STARTER), 300 + 600 + 500)

    def test_get_bonus_prefers_the_card_that_extends_the_combo(self):
        link, other = card('B', 7, 700), card('Z', 12, 700)
        combo = HandCombo(self.engine([STARTER, card('A', 6, 700)], [link, other]), 'p1')
        self.assertGreater(combo.get_bonus(link), combo.get_bonus(other))

    def test_policy_bonus_is_off_without_options(self):
        engine = self.engine([STARTER, card('A', 6, 700), card('B', 7, 700)])
        self.assertIsNone(policy_bonus(engine, 'p1', None))
        bonus = policy_bonus(engine, 'p1', {'ready': 1.0})
        self.assertGreater(bonus({'type': 'ready_card', 'payload': {'card_instance_id': 'S'}}), 0)
        self.assertEqual(bonus({'type': 'select_get_card', 'payload': {'card_instance_id': 'A'}}), 0)
        self.assertEqual(bonus({'type': 'end_combo'}), 0)
