"""손패 콤보 어림(ai_combo_estimate)."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from .game.ai_combo_estimate import HandCombo, estimate_followups, policy_bonus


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
