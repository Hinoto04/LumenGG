"""이번 턴 발동하지 않기: 고른 임의 효과를 그 턴 동안 묻지 않는다(selections.mute_turn)."""

from django.test import SimpleTestCase

from .game.engine import AutomaticGameEngine, IllegalAction
from .test_automatic_engine import attack, base_state, ruleset


def ability(code, mode, amount):
    return {
        'id': f'{code.lower()}-n1', 'label': code, 'kind': 'effect', 'mode': mode, 'timing': 'cleanup',
        'visibility': 'public', 'active_zones': ['lumen'], 'trigger': {'event': 'card_broken'},
        'effects': [{'op': 'change_hp', 'player': {'controller': True}, 'amount': amount}],
    }


class EffectMuteTests(SimpleTestCase):
    """카드가 브레이크될 때마다 유발되는 효과들(이름: 방식, HP 변화)."""

    def engine(self, **effects):
        broken = [attack(f'broken-{index}', 'p1', code='BROKEN') for index in range(4)]
        sources = []
        for code in effects:
            card = attack(code.lower(), 'p1', code=code)
            card.update({'type': '특수', 'face_up': True})
            sources.append(card)
        state = base_state(broken, [], hp=1000)
        state['players']['p1']['zones']['lumen'] = sources
        rules = ruleset(*broken, *sources)
        for code, (mode, amount) in effects.items():
            rules['cards'][code]['effect_definition'] = {
                'schema_version': 1, 'abilities': [ability(code, mode, amount)],
            }
        self.game = AutomaticGameEngine.initialize(state, rules, seed='mute', run_startup=False)
        self.breaks = 0
        self.trigger()

    def trigger(self):
        self.game.break_card(f'broken-{self.breaks}', reason='effect')
        self.breaks += 1
        self.game._continue()

    @property
    def decision(self):
        return self.game.engine_state.get('pending_decision') or {}

    @property
    def hp(self):
        return self.game.state['players']['p1']['hp']

    def codes(self):
        return [option.get('card_code') for option in self.decision.get('options') or []]

    def submit(self, pick, **extra):
        option = next(
            option['id'] for option in self.decision['options']
            if option['id'] == pick or option.get('card_code') == pick
        )
        action = next(a for a in self.game.legal_actions('p1') if a['type'] == 'submit_decision')
        self.game.submit_action('p1', action['action_id'], {'selected': [option], **extra})

    def mute(self, pick):
        self.submit(pick, mute_turn=True)

    def test_single_optional_is_declined_and_not_asked_again_this_turn(self):
        self.engine(A=('optional', 100))
        self.assertEqual(self.decision['kind'], 'optional_effect')
        self.mute('accept')
        self.assertEqual((self.decision, self.hp), ({}, 1000))
        self.trigger()
        self.assertEqual((self.decision, self.hp), ({}, 1000))

    def test_asked_again_next_turn(self):
        self.engine(A=('optional', 100))
        self.mute('accept')
        self.game.state['turn'] += 1
        self.trigger()
        self.assertEqual(self.decision['kind'], 'optional_effect')

    def test_plain_decline_still_asks_again(self):
        self.engine(A=('optional', 100))
        self.submit('decline')
        self.trigger()
        self.assertEqual(self.decision['kind'], 'optional_effect')

    def test_remaining_mandatory_resolves_by_itself(self):
        self.engine(A=('optional', 100), M=('mandatory', 10))
        self.assertEqual(self.decision['kind'], 'effect_order')
        self.mute('A')
        self.assertEqual((self.decision, self.hp), ({}, 1010))
        self.trigger()
        self.assertEqual((self.decision, self.hp), ({}, 1020))

    def test_other_optional_keeps_the_window(self):
        self.engine(A=('optional', 100), B=('optional', 1), C=('optional', 10))
        self.mute('A')
        self.assertEqual((self.decision['kind'], self.codes()), ('effect_order', ['B', 'C']))
        self.mute('B')
        self.assertEqual(self.decision['kind'], 'optional_effect')
        self.assertEqual(self.decision['source']['card_code'], 'C')
        self.submit('accept')
        self.assertEqual((self.decision, self.hp), ({}, 1010))
        self.trigger()
        self.assertEqual(self.decision['source']['card_code'], 'C')

    def test_optional_and_two_mandatory_keep_the_order_choice(self):
        self.engine(A=('optional', 100), M=('mandatory', 10), N=('mandatory', 1))
        self.mute('A')
        self.assertEqual((self.decision['minimum'], self.codes()), (1, ['M', 'N']))
        self.submit('N')
        self.assertEqual((self.decision, self.hp), ({}, 1011))

    def test_only_optional_effects_can_be_muted(self):
        self.engine(A=('optional', 100), M=('mandatory', 10))
        with self.assertRaises(IllegalAction):
            self.mute('M')
        self.engine(A=('optional', 100))
        with self.assertRaises(IllegalAction):
            self.mute('decline')

    def test_same_effect_of_another_card_is_still_asked(self):
        self.engine(A=('optional', 100), B=('optional', 1))
        self.mute('A')
        self.submit('decline')
        self.trigger()
        self.assertEqual(self.decision['source']['card_code'], 'B')

    def test_opponent_does_not_learn_about_it(self):
        self.engine(A=('optional', 100))
        self.mute('accept')
        self.assertNotIn('turn_muted_effects', str(self.game.observe('p2')))
