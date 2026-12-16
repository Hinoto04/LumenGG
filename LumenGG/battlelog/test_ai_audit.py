"""이상한 수 탐지기(ai_audit): 겟 실수, 지는 레디, 반복 패배, 판정 오독."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from .game.ai_audit import AuditRecorder, get_findings, ready_findings
from .test_ai_deck import observation, visible
from .test_ai_get_threats import PASS, down_guard, get_action
from .test_automatic_engine import attack


def ready_action(card):
    return {
        'type': 'ready_card', 'action_id': f'ready-{card["instance_id"]}',
        'card': {'instance_id': card['instance_id'], 'code': card['code']},
    }


class GetFindingTests(SimpleTestCase):
    def setUp(self):
        # 상대 손패의 5속도 하단 공격: 손의 느린 공격으로는 맞기만 하고 다운 가드는 막는다.
        self.threat = visible(attack('low', 'p2', code='T-LOW', frame=5, position='하단'))
        self.hand = [attack('slow', 'p1', code='M-SLOW', frame=12, position='상단')]
        self.guard = {**down_guard(), 'code': 'M-GUARD'}
        self.other = attack('heavy', 'p1', code='M-HEAVY', frame=13, damage=800, position='상단')
        self.obs = observation(rival={'hand': [self.threat]}, my_hand=self.hand, my_list=[self.guard, self.other])
        self.obs['legal_actions'] = [get_action(self.guard), get_action(self.other), PASS]

    def kinds(self, action):
        return sorted(finding.kind for finding in get_findings(self.obs, 'p1', action))

    def test_taking_another_card_misses_the_threat_and_defense(self):
        self.assertEqual(
            self.kinds(get_action(self.other)), ['get_ignores_threat', 'get_leaves_hole', 'no_defense_in_hand'],
        )

    def test_passing_is_flagged_too(self):
        finding = get_findings(self.obs, 'p1', PASS)[0]

        self.assertEqual(finding.kind, 'get_ignores_threat')
        self.assertEqual(finding.detail['answers'], ['M-GUARD'])
        self.assertIs(finding.observation, self.obs)

    def test_taking_the_guard_is_fine(self):
        self.assertEqual(self.kinds(get_action(self.guard)), [])


class ReadyFindingTests(SimpleTestCase):
    def setUp(self):
        self.fast = visible(attack('fast', 'p2', code='T-FAST', frame=5, position='상단'))
        self.slow = attack('slow', 'p1', code='M-SLOW', frame=12, position='상단')
        self.guard = {**down_guard(), 'code': 'M-GUARD', 'top': '방어'}

    def obs(self, rival_hand):
        obs = observation(rival={'hand': rival_hand}, my_hand=[self.slow, self.guard])
        obs['legal_actions'] = [ready_action(self.slow), ready_action(self.guard)]
        return obs

    def test_slow_attack_into_a_known_faster_hand_is_flagged(self):
        findings = ready_findings(self.obs([self.fast]), 'p1', ready_action(self.slow))

        self.assertEqual([finding.kind for finding in findings], ['hopeless_ready'])
        self.assertEqual(findings[0].detail['alternatives'], ['M-GUARD'])

    def test_unknown_rival_cards_are_not_judged(self):
        self.assertEqual(ready_findings(self.obs([self.fast, {'hidden': True}]), 'p1', ready_action(self.slow)), [])


class RecorderTests(SimpleTestCase):
    def engine(self, events, fp=(0, 0)):
        return SimpleNamespace(
            events=events, state={'turn': 3, 'players': {'p1': {'fp': fp[0]}, 'p2': {'fp': fp[1]}}},
            engine_state={},
        )

    def judged(self, p1, p2, result):
        return {'type': 'battle_judged', 'payload': {
            'result': {'p1': result[0], 'p2': result[1]},
            'cards': {'p1': {'card_code': p1['code'], 'card_label': p1['code']},
                      'p2': {'card_code': p2['code'], 'card_label': p2['code']}},
        }}

    def battle(self, recorder, events, mine, theirs, result):
        engine = self.engine(events)
        for side, card in (('p1', mine), ('p2', theirs)):
            obs = observation(my_hand=[card]) if side == 'p1' else {
                'state': {'players': {'p1': {'zones': {}}, 'p2': {'zones': {'hand': [card]}}}},
            }
            recorder.before(engine, side, obs, SimpleNamespace(action=ready_action(card)))
        events.append(self.judged(mine, theirs, result))
        recorder.after(engine)

    def test_misjudged_battle_and_repeat_loss(self):
        mine = attack('slow', 'p1', code='M-SLOW', frame=12, position='상단')
        theirs = attack('fast', 'p2', code='T-FAST', frame=5, position='상단')
        recorder, events = AuditRecorder(ai_sides=('p1',)), []

        for _ in range(3):
            self.battle(recorder, events, mine, theirs, ('countered', 'counter'))

        self.assertEqual(recorder.judged, 3)
        self.assertEqual(sum(recorder.misjudged.values()), 0)
        self.assertEqual([finding.kind for finding in recorder.findings], ['repeat_loss'])

        # 기본 수치로는 루트가 맞아야 하는데 엔진이 반대로 판정했다(효과가 판정을 바꿈).
        self.battle(recorder, events, mine, theirs, ('counter', 'countered'))
        self.assertEqual(list(recorder.misjudged.values()), [1])

    def test_same_situation_over_turns_is_one_finding(self):
        guard_test = GetFindingTests('test_passing_is_flagged_too')
        guard_test.setUp()
        recorder = AuditRecorder()
        engine = self.engine([])
        for turn in (4, 5, 6):
            guard_test.obs['state']['turn'] = turn
            recorder.before(engine, 'p1', guard_test.obs, SimpleNamespace(action=PASS))

        # 패스하면 위협도 못 막고(구멍도 남고) 손에 수비도 없다: 종류마다 한 번씩, 3턴 반복으로 남는다.
        self.assertEqual(
            sorted(finding.kind for finding in recorder.findings),
            ['get_ignores_threat', 'get_leaves_hole', 'no_defense_in_hand'],
        )
        self.assertEqual({finding.detail['repeats'] for finding in recorder.findings}, {3})


class SummaryTests(SimpleTestCase):
    def result(self, pair, game, winner, findings=()):
        return {
            'pair': pair, 'game': game, 'winner': winner, 'reason': 'hp_zero' if winner else 'engine_error: X',
            'judged': 10, 'findings': [
                {'kind': kind, 'side': 'p1', 'turn': 3, 'summary': kind, 'detail': {'pair': pair, 'game': game}}
                for kind in findings
            ],
            'misjudged': [['A', '가', 'B', '나', 'hit/hit', 'counter/countered', 2]],
        }

    def test_machines_merge_into_one_report(self):
        from .game.ai_audit import AuditSummary

        pc, imac = AuditSummary(), AuditSummary()
        pc.add(self.result('9:10', 0, 'p1', ['repeat_loss']))
        imac.add(self.result('9:10', 1, None, ['repeat_loss', 'no_defense_in_hand']))
        merged = AuditSummary()
        merged.merge(pc.payload())
        merged.merge(imac.payload())

        self.assertEqual(merged.games, 2)
        self.assertEqual(dict(merged.results['9:10']), {'p1': 1, 'engine_error': 1})
        self.assertEqual(merged.played, [['9:10', 0], ['9:10', 1]])
        self.assertEqual(merged.misjudged[('A', '가', 'B', '나', 'hit/hit', 'counter/countered')], 4)
        report = '\n'.join(merged.report())
        self.assertIn('[repeat_loss] 2건, 2판', report)
        self.assertIn('데미지가 바뀐 것 4건', report)

    def test_parse_pairs(self):
        from .ai_bundle import parse_pairs

        self.assertEqual(parse_pairs(['9:all', '5:9', '9:10'], [5, 9, 10]), [(9, 5), (9, 10), (5, 9)])
