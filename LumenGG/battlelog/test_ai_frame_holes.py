"""겟 페이즈 구멍 막기(``ai.close_holes``): 불리 프레임에 상대가 반드시 이기는 카드를 남기지 않는다.

사용자 보고(2026-12-16): 운영 AI가 상대 FP 우위인데 스탠딩 가드만 쥐고 하단을 막을 카드를 두고 온다.
상대는 리스트의 빠른 하단 공격 하나만 가져오면 다음 레디에 반드시 이긴다.
"""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from .game import neural_ai
from .game.ai import _hand_limit_discard, choose_action, close_holes, get_hole_keys
from .game.ai_preview import hand_holes, next_ready_threats
from .test_ai_deck import observation, visible
from .test_ai_get_threats import PASS, get_action
from .test_automatic_engine import attack, defense


def standing_guard(owner='p1'):
    return {**defense('standing', owner, top='방어', mid='방어'), 'code': 'M-STAND'}


def down_guard(owner='p1'):
    return {**defense('down', owner, top='회피', bottom='방어'), 'code': 'M-DOWN'}


class FrameHoleTests(SimpleTestCase):
    def setUp(self):
        # 상대 FP 4 우위: 내 7속도 공격은 상대의 6속도 공격(판정 속도 2)에 진다. 상단·중단은 스탠딩 가드가 막는다.
        self.mid = visible(attack('mid', 'p2', code='T-MID', frame=6, position='중단'))
        self.low = attack('low', 'p2', code='T-LOW', frame=6, position='하단')
        self.hand = [standing_guard(), attack('jab', 'p1', code='M-JAB', frame=7, position='상단')]
        self.down = down_guard()
        self.strong = attack('strong', 'p1', code='M-STRONG', frame=5, damage=900, position='상단')
        self.obs = observation(
            rival={'hand': [self.mid], 'list': [self.low]}, my_hand=self.hand, my_list=[self.down, self.strong],
        )
        state = self.obs['state']
        state.update({'phase': 'get', 'priority_player': 'p1'})
        state['players']['p2']['fp'] = 4
        self.obs['legal_actions'] = [get_action(self.down), get_action(self.strong), PASS]

    def ids(self, actions):
        return [action['action_id'] for action in actions]

    def test_rival_list_low_attack_is_a_hole_while_their_get_is_pending(self):
        threats = next_ready_threats(self.obs, 'p1')

        self.assertEqual(sorted((card['code'], source) for card, source in threats), [('T-LOW', 'list'), ('T-MID', 'hand')])
        holes = hand_holes(self.obs, 'p1', self.hand, threats)
        self.assertEqual([card['code'] for card, _source in holes], ['T-LOW'])
        self.assertEqual(hand_holes(self.obs, 'p1', [*self.hand, self.down], threats), [])

    def test_only_the_down_guard_closes_the_hole(self):
        keys = get_hole_keys(self.obs, 'p1', self.obs['legal_actions'])

        self.assertEqual(keys, {'get-down': (0, 0), 'get-strong': (0, 1), 'pass': (0, 1)})
        self.assertEqual(self.ids(close_holes(self.obs, 'p1', self.obs['legal_actions'])), ['get-down'])

    def test_choose_action_takes_the_down_guard(self):
        for seed in range(12):
            decision = choose_action(self.obs, 'p1', seed=f's{seed}')
            self.assertEqual(decision.action['action_id'], 'get-down')

    def test_profile_can_turn_it_off(self):
        profile = {'safety': {'close_holes': False}}

        self.assertEqual(close_holes(self.obs, 'p1', self.obs['legal_actions'], profile), self.obs['legal_actions'])

    def test_rival_list_is_ignored_once_they_have_taken_their_card(self):
        # 상대가 먼저 겟했다면 다음 레디에 낼 카드는 (공개된) 손패뿐이다.
        self.obs['state']['priority_player'] = 'p2'

        self.assertEqual(get_hole_keys(self.obs, 'p1', self.obs['legal_actions']), {
            'get-down': (0, 0), 'get-strong': (0, 0), 'pass': (0, 0),
        })
        self.assertEqual(close_holes(self.obs, 'p1', self.obs['legal_actions']), self.obs['legal_actions'])

    def test_known_hand_threat_counts_before_list_threats(self):
        # 상대 손패의 하단 공격이 리스트의 위협보다 먼저다.
        self.obs['state']['players']['p2']['zones']['hand'].append(visible({**self.low, 'instance_id': 'low-hand'}))

        keys = get_hole_keys(self.obs, 'p1', self.obs['legal_actions'])
        self.assertEqual(keys['get-down'], (0, 0))
        self.assertEqual(keys['get-strong'], (1, 1))

    def test_even_frame_has_no_hole_to_close(self):
        # FP가 같으면 내 5속도 공격이 상대 6속도 하단보다 빠르다: 어떤 겟이든 구멍이 없다.
        self.obs['state']['players']['p2']['fp'] = 0
        self.hand[1]['frame'] = 5

        self.assertEqual(close_holes(self.obs, 'p1', self.obs['legal_actions']), self.obs['legal_actions'])

    def test_hand_limit_discard_keeps_the_down_guard(self):
        hand = [
            standing_guard(), down_guard(),
            attack('a', 'p1', code='M-A', frame=7, damage=700, position='상단'),
            attack('b', 'p1', code='M-B', frame=8, damage=800, position='중단'),
        ]
        obs = observation(rival={'hand': [self.mid, visible(self.low)]}, my_hand=hand)
        obs['state'].update({'phase': 'get', 'priority_player': 'p2'})
        obs['state']['players']['p2']['fp'] = 4
        obs['pending_decision'] = {'kind': 'hand_limit_discard'}
        action = {
            'type': 'submit_decision', 'action_id': 'discard', 'minimum': 1, 'maximum': 1,
            'options': [{'id': card['instance_id']} for card in hand],
        }

        selected = _hand_limit_discard(obs, 'p1', action, None)['selected']
        self.assertNotIn('down', selected)
        self.assertEqual(len(selected), 1)


class NeuralFilterTests(SimpleTestCase):
    def test_neural_agent_only_sees_the_hole_closing_gets(self):
        case = FrameHoleTests('test_only_the_down_guard_closes_the_hole')
        case.setUp()
        seen = {}

        class Agent:
            def select_action(self, engine, observation, side, step, seed):
                seen['ids'] = [action['action_id'] for action in observation['legal_actions']]
                action = observation['legal_actions'][-1]
                return SimpleNamespace(action=action, selections={}, score=1.0, details={})

        with mock.patch.object(neural_ai, '_agent', return_value=Agent()):
            decision = neural_ai.choose_neural_action(None, case.obs, 'p1', {'enabled': True}, seed='s')

        self.assertEqual(seen['ids'], ['get-down'])
        self.assertEqual(decision.action['action_id'], 'get-down')
        self.assertEqual(decision.details['hole_filtered'], 2)

    def test_profile_off_leaves_the_neural_choices_alone(self):
        case = FrameHoleTests('test_only_the_down_guard_closes_the_hole')
        case.setUp()
        seen = {}

        class Agent:
            def select_action(self, engine, observation, side, step, seed):
                seen['ids'] = [action['action_id'] for action in observation['legal_actions']]
                return SimpleNamespace(action=observation['legal_actions'][0], selections={}, score=1.0, details={})

        with mock.patch.object(neural_ai, '_agent', return_value=Agent()):
            neural_ai.choose_neural_action(
                None, case.obs, 'p1', {'enabled': True}, seed='s', profile={'safety': {'close_holes': False}},
            )

        self.assertEqual(seen['ids'], ['get-down', 'get-strong', 'pass'])
