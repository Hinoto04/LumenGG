"""판정 예측에 카드 효과 반영(ai_judge): AI 대 AI 감사에서 판정 오독이 몰린 카드들의 정의 그대로."""

from django.test import SimpleTestCase

from .game.ai_judge import annotate_judge, compile_judge
from .game.ai_preview import preview_battle
from .test_automatic_engine import attack, defense

# 캐츠 머핀즈 ②: 판정 전 상대 공격 기술이 7속도 이하 손 판정 기술인 경우 자신은 2FP를 얻는다.
CATS_MUFFINS = {'abilities': [{
    'id': 'st1-002-n2', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'before_judgment',
    'trigger': {'event': 'before_judgment'},
    'condition': {'op': 'all', 'conditions': [
        {'op': 'card_matches', 'card': {'path': 'context.opponent_card'}, 'where': {'type_contains': '공격', 'body': '손'}},
        {'op': 'lte', 'left': 'context.opponent_speed', 'right': 7},
    ]},
    'effects': [{'op': 'change_fp', 'player': {'controller': True}, 'amount': 2}],
}]}
# 패니 슬라이드 ①: 판정 전 상대 기술의 위치 판정이 <상단>인 경우 이 기술의 속도는 2 빨라진다.
PANY_SLIDE = {'abilities': [{
    'id': 'st2-002-n1', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'before_judgment',
    'condition': {'op': 'card_matches', 'card': {'path': 'context.opponent_card'}, 'where': {'type_contains': '공격', 'pos': '상단'}},
    'effects': [{'op': 'modify_stat', 'player': {'controller': True}, 'target_card': 'event_card', 'stat': 'frame', 'amount': -2}],
}]}
# 라이! 촙!: 이 기술은 발 판정만 상쇄할 수 있다.
RAI_CHOP = {'defense_rules': [{'judgment': 'clash', 'where': {'body': '발'}}], 'abilities': []}
# 백스텝: 이 기술은 6속도 이하 기술만 회피할 수 있다.
BACKSTEP = {'abilities': [{
    'id': 'awl-at-046-function', 'kind': 'function', 'mode': 'continuous', 'timing': 'function',
    'effects': [{'op': 'prevent', 'kind': 'dodge', 'player': {'controller': True}, 'duration': 'continuous',
                 'condition': {'op': 'gt', 'left': 'context.opponent_card.frame', 'right': 6}}],
}]}


def judged(card, definition, **fields):
    return {**card, **fields, 'judge': compile_judge(definition)}


class JudgeEffectTests(SimpleTestCase):
    def setUp(self):
        self.muffins = judged(attack('muffins', 'p1', code='ST1-002', frame=6, position='중단'), CATS_MUFFINS, body='손')
        self.cutting = {**attack('cutting', 'p2', code='ST1-016', frame=5, position='상단'), 'body': '손'}

    def test_before_judgment_fp_makes_muffins_faster(self):
        # 6속도 대 5속도: 기본 수치로는 커팅이 카운터, 캐츠 머핀즈가 2FP를 얻어 4속도로 카운터한다.
        self.assertEqual(preview_battle({**self.muffins, 'judge': None}, self.cutting), ('countered', 'counter'))
        self.assertEqual(preview_battle(self.muffins, self.cutting), ('counter', 'countered'))

    def test_condition_must_hold(self):
        foot = {**self.cutting, 'body': '발'}

        self.assertEqual(preview_battle(self.muffins, foot), ('countered', 'counter'))

    def test_before_judgment_speed_vs_high_attacks(self):
        slide = judged(attack('slide', 'p1', code='ST2-002', frame=6, position='하단'), PANY_SLIDE)

        self.assertEqual(preview_battle(slide, self.cutting), ('counter', 'countered'))
        self.assertEqual(preview_battle(slide, {**self.cutting, 'pos': '중단'}), ('countered', 'counter'))

    def test_clash_only_against_foot_techniques(self):
        chop = judged(
            attack('chop', 'p2', code='ST1-005', frame=9, position='중단', special='중단 상쇄', hit='콤보'), RAI_CHOP,
        )
        hand = {**attack('jab', 'p1', frame=7, position='중단'), 'body': '손'}

        self.assertEqual(preview_battle(hand, chop), ('counter', 'countered'))
        self.assertEqual(preview_battle({**hand, 'body': '발'}, chop), ('clash', 'clash'))

    def test_dodge_prevented_against_slow_attacks(self):
        step = judged(defense('backstep', 'p2', top='회피', mid='회피', bottom='회피'), BACKSTEP)

        self.assertEqual(preview_battle(attack('fast', 'p1', frame=6), step), ('opponent_dodge', 'dodge'))
        self.assertEqual(preview_battle(attack('slow', 'p1', frame=8), step), ('hit', 'failed_defense'))

    def test_annotation_fills_judge_and_body_from_the_ruleset(self):
        ruleset = {'version': 't', 'cards': {
            'ST1-002': {'effect_definition': CATS_MUFFINS, 'body': '손'},
            'PLAIN': {'effect_definition': {}, 'body': '발'},
        }}
        observation = {'state': {'players': {'p1': {'zones': {'hand': [
            {'code': 'ST1-002', 'type': '공격'}, {'code': 'PLAIN', 'type': '공격'},
        ]}}}}, 'memory': {'rival_hand': [{'code': 'PLAIN', 'type': '공격'}]}}

        annotate_judge(observation, ruleset)

        mine, plain = observation['state']['players']['p1']['zones']['hand']
        self.assertEqual(mine['body'], '손')
        self.assertEqual(len(mine['judge']['before']), 1)
        self.assertNotIn('judge', plain)
        self.assertEqual(observation['memory']['rival_hand'][0]['body'], '발')
