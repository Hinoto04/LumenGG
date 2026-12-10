"""AI의 선택형 효과·패시브 결정: [[effect]] 규칙, 캐릭터별 기본 규칙, 엔진 결정 출처."""

from django.test import SimpleTestCase

from .game.ai import _decision_selections, choose_action
from .game.ai_decisions import DEFAULT_EFFECT_RULES, decide
from .game.ai_profile import ProfileError, normalize_profile, parse_profile_text
from .game.drafts import build_effect_draft
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset

CHARGE_TEXT = (
    '①루멘 페이즈 시 이번 턴까지 자신에게 [[state:charge]]상태를 부여할 수 있다.\n'
    '②[[state:charge]]: 자신은 레디 페이즈에 공격 기술만 레디한다.\n'
    '레디한 기술 사용 시, 2속도가 느려지며 기술 데미지+200\n'
    '③[[state:charge]]상태 해제 시, 다음 자신 루멘 페이즈를 스킵한다.'
)
LEGION_TEXT = (
    '①게임 중, 자신에게 [[state:saintess]]를 부여한다.\n'
    '②루멘 페이즈 시, 자신은 [[state:guardian]], [[state:assassin]], [[state:paladin]] 중 하나의 레기온을 축복한다.\n'
    ' 이번 턴 종료까지 축복한 레기온의 효과와 상태를 적용한다.\n'
    ' -[[state:guardian]]: 방어 및 상쇄 시, 2FP를 얻는다.\n'
    ' -[[state:assassin]]: 카운터 시, 상대에게 100데미지를 준다.\n'
    ' -[[state:paladin]]: 1턴당 1번 콤보 시, 자신의 리스트에서 기술 1장을 획득한다.\n'
    ' 축복한 레기온은 다음 턴, 축복할 수 없다.'
)


def observation(kind, *, ability='some-ability', card='SOME-CARD', hand=(), lumen=(),
                passive_state=None, my_hp=5000, rival_hp=5000):
    return {
        'pending_decision': {'kind': kind, 'source': {'ability_id': ability, 'card_code': card}, 'default': []},
        'state': {'turn': 2, 'players': {
            'p1': {'hp': my_hp, 'fp': 0, 'passive_state': passive_state or {},
                   'zones': {'hand': list(hand), 'lumen': list(lumen), 'list': []}},
            'p2': {'hp': rival_hp, 'fp': 0, 'zones': {}},
        }, 'engine': {}},
    }


def decision_action(option_ids, minimum=1, maximum=1):
    return {
        'type': 'submit_decision', 'action_id': 'decide',
        'options': [{'id': option_id, 'label': option_id} for option_id in option_ids],
        'minimum': minimum, 'maximum': maximum,
    }


def card(instance_id, code, kind='공격'):
    return {'instance_id': instance_id, 'code': code, 'type': kind, 'owner': 'p1'}


class EffectRuleTextTests(SimpleTestCase):
    def test_effect_rules_parse(self):
        profile = parse_profile_text('''
[effects]
default_use = false
[[effect]]
name = "예지 카운터 2개 이상이면 사용"
ability = "crs-ps-002-n1"
when = { my_counter_min = { foresight = 2 } }
use = true
[[effect]]
card = ["X-1", "X-2"]
decision = "effect_choice"
pick = ["A", "B"]
avoid = "C"
count = "max"
''')

        first, second = profile['effects']
        self.assertEqual(first['when'], {'my_counter_min': {'foresight': 2.0}})
        self.assertTrue(first['use'])
        self.assertEqual(second['card'], ['X-1', 'X-2'])
        self.assertEqual(second['decision'], ['effect_choice'])
        self.assertEqual(second['avoid'], ['C'])
        self.assertFalse(profile['effect_settings']['default_use'])

    def test_effect_rule_errors(self):
        with self.assertRaises(ProfileError) as caught:
            parse_profile_text('''
[[effect]]
use = "yes"
[[effect]]
ability = "a"
decision = "mystery"
count = "all"
[[effect]]
ability = "b"
''')

        message = str(caught.exception)
        self.assertIn('ability, card, decision 중 하나는', message)
        self.assertIn('use는 true 또는 false', message)
        self.assertIn('알 수 없는 결정 종류입니다: mystery', message)
        self.assertIn('count는 "max", "min"', message)
        self.assertIn('use, choose, pick, avoid, count, amount 중 하나는', message)

    def test_built_in_defaults_cover_every_passive_with_a_choice(self):
        abilities = {ability for rule in DEFAULT_EFFECT_RULES for ability in rule['ability']}

        self.assertEqual(abilities, {
            'st2-ps1-charge-enter', 'crs-ps-002-n1', 'dfr-ps-001-n1', 'lmi-ps-001-bless',
            'pmp-ps-001-n2', 'st1-ps1-over-limit-recovery', 'st5-ps1-intimidation-enter',
            'cb01-ps-001-n3', 'cb04-ps-001-n2',
            # 루트 오버 라이트닝 차지 ①(차지 규칙이 감속을 전제로 해서 옮기지 않는다)
            'cb01-at-009-n1',
            # 패시브는 아니지만 사용 타이밍이 중요한 공용 특수 카드(세이프티 디스턴스)
            'cb03-at-034-n1',
        })


class EffectDecisionTests(SimpleTestCase):
    def test_optional_effects_are_used_unless_a_rule_or_setting_says_no(self):
        action = decision_action(['accept', 'decline'])
        obs = observation('optional_effect')

        self.assertEqual(decide(obs, 'p1', action), {'selected': ['accept']})
        self.assertEqual(
            decide(obs, 'p1', action, normalize_profile({'effects': {'default_use': False}})),
            {'selected': ['decline']},
        )
        profile = normalize_profile({'effect': [{'ability': 'some-ability', 'use': False}]})
        self.assertEqual(decide(obs, 'p1', action, profile), {'selected': ['decline']})

    def test_deck_rules_win_over_built_in_defaults(self):
        action = decision_action(['accept', 'decline'])
        obs = observation('optional_effect', ability='st2-ps1-charge-enter', card='ST2-PS1')
        always = normalize_profile({'effect': [{'ability': 'st2-ps1-charge-enter', 'use': True}]})

        self.assertEqual(decide(obs, 'p1', action), {'selected': ['decline']})  # 기본: 공격 2장 미만
        self.assertEqual(decide(obs, 'p1', action, always), {'selected': ['accept']})

    def test_conditions_on_hand_lumen_and_counters(self):
        action = decision_action(['accept', 'decline'])
        profile = normalize_profile({'effect': [
            {'ability': 'x', 'when': {'my_counter_min': {'foresight': 2}, 'my_lumen_max': 3}, 'use': True},
            {'ability': 'x', 'use': False},
        ]})

        rich = observation('optional_effect', ability='x', passive_state={'foresight': {'count': 2}})
        poor = observation('optional_effect', ability='x', passive_state={'foresight': {'count': 1}})
        crowded = observation(
            'optional_effect', ability='x', passive_state={'foresight': {'count': 3}},
            lumen=[card(f'l{i}', 'L') for i in range(4)],
        )

        self.assertEqual(decide(rich, 'p1', action, profile), {'selected': ['accept']})
        self.assertEqual(decide(poor, 'p1', action, profile), {'selected': ['decline']})
        self.assertEqual(decide(crowded, 'p1', action, profile), {'selected': ['decline']})

    def test_branch_choice_follows_preference_and_skips_unavailable(self):
        profile = normalize_profile({'effect': [{'ability': 'x', 'choose': ['paladin', 'guardian']}]})
        obs = observation('effect_branch', ability='x')

        self.assertEqual(decide(obs, 'p1', decision_action(['guardian', 'assassin', 'paladin']), profile),
                         {'selected': ['paladin']})
        self.assertEqual(decide(obs, 'p1', decision_action(['guardian', 'assassin']), profile),
                         {'selected': ['guardian']})

    def test_card_choice_picks_avoids_and_counts(self):
        hand = [card('h1', 'A'), card('h2', 'B'), card('h3', 'C'), card('h4', 'D')]
        obs = observation('effect_choice', ability='x', hand=hand)
        action = decision_action(['h1', 'h2', 'h3', 'h4'], minimum=1, maximum=3)

        picked = decide(obs, 'p1', action, normalize_profile({'effect': [{'ability': 'x', 'pick': ['C', 'A']}]}),
                        fallback={'selected': ['h1']})
        maxed = decide(obs, 'p1', action, normalize_profile({'effect': [{'ability': 'x', 'count': 'max', 'avoid': ['A']}]}),
                       fallback={'selected': ['h1']})
        none = decide(observation('effect_choice', ability='x', hand=hand),
                      'p1', decision_action(['h1', 'h2'], minimum=0, maximum=2),
                      normalize_profile({'effect': [{'ability': 'x', 'use': False}]}))

        self.assertEqual(picked, {'selected': ['h3', 'h1']})
        self.assertEqual(len(maxed['selected']), 3)
        self.assertNotIn('h1', maxed['selected'])
        self.assertEqual(none, {'selected': []})

    def test_amount(self):
        obs = observation('effect_amount', ability='x')
        action = decision_action(['0', '1', '2', '3'])

        for value, expected in (('min', '0'), ('max', '3'), (2, '2')):
            profile = normalize_profile({'effect': [{'ability': 'x', 'amount': value}]})
            self.assertEqual(decide(obs, 'p1', action, profile), {'selected': [expected]})

    def test_no_rule_keeps_the_engine_default(self):
        obs = observation('effect_choice', ability='unknown')
        fallback = {'selected': ['h2']}

        self.assertIs(decide(obs, 'p1', decision_action(['h1', 'h2']), fallback=fallback), fallback)


def common_observation(kind, prompt, *, hand=(), side=(), lists=(), rival=()):
    return {
        'pending_decision': {
            'kind': kind, 'prompt': prompt, 'default': ['decline'] if kind == 'break_replenish' else [],
            'source': {'ability_id': 'some-ability', 'card_code': 'SOME-CARD'},
        },
        'state': {'turn': 3, 'players': {
            'p1': {'hp': 5000, 'fp': 0, 'passive_state': {}, 'zones': {
                'hand': list(hand), 'side': list(side), 'list': list(lists), 'lumen': [],
            }},
            'p2': {'hp': 5000, 'fp': 0, 'passive_state': {}, 'zones': {
                'hand': [], 'list': [{**item, 'face_up': True} for item in rival], 'lumen': [],
            }},
        }, 'engine': {}},
    }


class CommonDefaultTests(SimpleTestCase):
    """전문가 연구로 바꾼 공통 기본 처리(docs/characters/*.md 9절)."""

    RIVAL = (
        attack('r-fast', 'p2', frame=4, damage=300, position='상단'),
        attack('r-mid', 'p2', frame=6, damage=500, position='중단'),
    )

    def test_break_replenish_takes_a_side_card_instead_of_declining(self):
        side = (attack('s1', 'p1', frame=9, damage=300), attack('s2', 'p1', frame=3, damage=600))
        obs = common_observation('break_replenish', '보충', side=side, rival=self.RIVAL)
        action = decision_action(['s1', 's2', 'decline'])

        selected = _decision_selections(obs, action, role='p1')['selected']

        self.assertEqual(len(selected), 1)
        self.assertIn(selected[0], {'s1', 's2'})
        self.assertEqual(
            _decision_selections(obs, action, role='p1', profile={'effect_settings': {'common_defaults': False}}),
            {'selected': ['decline']},
        )

    def test_hand_guess_picks_a_shown_card_and_declares_the_likelier_kind(self):
        # 사용자 지시(2026-12-10): AI는 상대 패 구성(공격·수비, 홀짝 비율)을 안다고 보고 확률이 높은 쪽을 찍는다.
        shown = {**attack('r-shown', 'p2', frame=5), 'hidden': False}
        obs = common_observation('hand_guess_card', '종류를 추측할 상대 패 1장을 선택하세요.')
        obs['state']['players']['p2']['zones']['hand'] = [shown, {'hidden': True, 'name': '비공개 카드'}]
        obs['pending_decision']['guess_categories'] = ['odd', 'even']
        obs['memory'] = {'rival_hand': [
            attack('h1', 'p2', frame=4), attack('h2', 'p2', frame=6), attack('h3', 'p2', frame=7),
        ]}

        self.assertEqual(
            _decision_selections(obs, decision_action(['hidden-1', 'r-shown']), role='p1'), {'selected': ['r-shown']},
        )
        # 선언할 종류가 「짝수 공격」뿐이면 홀수인 공개 카드는 틀리므로 뒷면 카드가 낫다.
        obs['pending_decision']['guess_categories'] = ['even_attack']
        self.assertEqual(
            _decision_selections(obs, decision_action(['hidden-1', 'r-shown']), role='p1'), {'selected': ['hidden-1']},
        )

        parity = common_observation('hand_guess_parity', '선택한 카드의 종류를 선언하세요.')
        parity['memory'] = obs['memory']
        parity['pending_decision']['guess_card_instance_id'] = 'hidden-1'
        self.assertEqual(
            _decision_selections(parity, decision_action(['odd', 'even']), role='p1'), {'selected': ['even']},
        )
        parity['state']['players']['p2']['zones']['hand'] = [shown]
        parity['pending_decision']['guess_card_instance_id'] = 'r-shown'
        self.assertEqual(
            _decision_selections(parity, decision_action(['odd', 'even']), role='p1'), {'selected': ['odd']},
        )

    def test_send_to_lumen_keeps_hand_cards_and_sends_the_cheapest(self):
        # 니아 오버 리밋 유지 비용: 엔진 기본(첫 선택지)은 패의 카드였다. 리스트·싼 카드부터 보낸다.
        guard = defense('h-guard', 'p1')
        strong = attack('h-strong', 'p1', frame=4, damage=600)
        weak = attack('l-weak', 'p1', frame=11, damage=200)
        other = attack('l-other', 'p1', frame=7, damage=400)
        obs = common_observation(
            'effect_choice', '루멘 존으로 보낼 카드 2장을 선택하세요.', hand=(guard, strong), lists=(weak, other),
        )
        obs['pending_decision']['default'] = ['h-guard', 'h-strong']
        action = decision_action(['h-guard', 'h-strong', 'l-weak', 'l-other'])
        action['minimum'] = action['maximum'] = 2
        for option in action['options']:
            option['ui'] = {'to_zone': 'lumen'}

        self.assertEqual(_decision_selections(obs, action, role='p1'), {'selected': ['l-weak', 'l-other']})
        off = parse_profile_text('[effects]\ncommon_off = ["send"]\n')
        self.assertEqual(_decision_selections(obs, action, role='p1', profile=off), {'selected': ['h-guard', 'h-strong']})

    def test_break_replenish_keeps_cards_that_work_from_the_side_deck(self):
        # 드리프트 컨버전처럼 사이드 덱에서 쓰는 카드는 리스트로 옮기지 않는다(울프 대전 비교).
        side = (attack('s1', 'p1', code='DRIFT', frame=3, damage=600), attack('s2', 'p1', code='PLAIN', frame=9))
        obs = common_observation('break_replenish', '보충', side=side, rival=self.RIVAL)
        obs['effect_combo_codes'] = {'side_active': ['DRIFT']}

        self.assertEqual(
            _decision_selections(obs, decision_action(['s1', 's2', 'decline']), role='p1'), {'selected': ['s2']},
        )
        only = {'side_active': ['DRIFT', 'PLAIN']}
        self.assertEqual(
            _decision_selections({**obs, 'effect_combo_codes': only}, decision_action(['s1', 's2', 'decline']), role='p1'),
            {'selected': ['decline']},
        )

    def test_deck_rule_still_decides_break_replenish(self):
        side = (attack('s1', 'p1', code='KEEP'), attack('s2', 'p1', code='OTHER'))
        obs = common_observation('break_replenish', '보충', side=side, rival=self.RIVAL)
        profile = parse_profile_text('[[effect]]\ndecision = "break_replenish"\nuse = false\n')

        self.assertEqual(
            _decision_selections(obs, decision_action(['s1', 's2', 'decline']), role='p1', profile=profile),
            {'selected': ['decline']},
        )

    def test_gain_up_to_n_takes_the_maximum(self):
        lists = (attack('l1', 'p1'), attack('l2', 'p1'), attack('l3', 'p1'))
        obs = common_observation('effect_choice', '패로 가져올 자신의 기술을 2장까지 선택하세요.', lists=lists, rival=self.RIVAL)

        selected = _decision_selections(obs, decision_action(['l1', 'l2', 'l3'], minimum=0, maximum=2), role='p1')

        self.assertEqual(len(selected['selected']), 2)

    def test_discard_keeps_the_card_that_answers_the_rival(self):
        hand = (
            attack('weak', 'p1', frame=12, damage=100, position='하단'),
            attack('strong', 'p1', frame=3, damage=600, position='상단'),
        )
        obs = common_observation('effect_choice', '버릴 패 1장을 선택하세요.', hand=hand, rival=self.RIVAL)

        self.assertEqual(
            _decision_selections(obs, decision_action(['weak', 'strong']), role='p1'),
            {'selected': ['weak']},
        )

    def test_effect_order_does_not_start_an_optional_effect_the_profile_refuses(self):
        obs = observation('effect_order')
        action = {
            'type': 'submit_decision', 'action_id': 'decide', 'minimum': 0, 'maximum': 1,
            'options': [
                {'id': 'garage', 'ability_id': 'garage-n1', 'card_code': 'GARAGE', 'effect_mode': 'optional'},
                {'id': 'other', 'ability_id': 'other-n1', 'card_code': 'OTHER', 'effect_mode': 'optional'},
            ],
        }
        profile = parse_profile_text('[[effect]]\nability = "garage-n1"\nuse = false\n')

        self.assertEqual(decide(obs, 'p1', action, profile, fallback={'selected': ['garage']}), {'selected': ['other']})
        only = {**action, 'options': action['options'][:1]}
        self.assertEqual(decide(obs, 'p1', only, profile, fallback={'selected': ['garage']}), {'selected': []})

    def test_effect_order_uses_the_effect_a_rule_wants_instead_of_declining_all(self):
        # 루트 차지(규칙 use = true)와 다른 선택적 효과가 같이 유발되면, 엔진 기본(아무것도 안 고름)
        # 대신 규칙대로 차지를 먼저 쓴다.
        obs = observation('effect_order')
        action = {
            'type': 'submit_decision', 'action_id': 'decide', 'minimum': 0, 'maximum': 1,
            'options': [
                {'id': 'ultimate', 'ability_id': 'ult-n1', 'card_code': 'ULT', 'effect_mode': 'optional'},
                {'id': 'charge', 'ability_id': 'charge-n1', 'card_code': 'CHARGE', 'effect_mode': 'optional'},
            ],
        }
        profile = parse_profile_text('[[effect]]\nability = "charge-n1"\nuse = true\n')

        self.assertEqual(decide(obs, 'p1', action, profile, fallback={'selected': []}), {'selected': ['charge']})
        declined = parse_profile_text(
            '[effects]\ndefault_use = false\n[[effect]]\nability = "charge-n1"\nuse = false\n',
        )
        self.assertEqual(decide(obs, 'p1', action, declined, fallback={'selected': []}), {'selected': []})

    def test_common_placement_rules_can_be_switched_off(self):
        obs = observation('effect_choice', ability='rfs-ps-001-n3')
        action = decision_action(['a', 'b', 'c'], minimum=0, maximum=2)

        self.assertEqual(len(decide(obs, 'p1', action, fallback={'selected': []})['selected']), 2)
        profile = parse_profile_text('[effects]\ncommon_defaults = false\n')
        self.assertEqual(decide(obs, 'p1', action, profile, fallback={'selected': []}), {'selected': []})


class PassiveEngineTests(SimpleTestCase):
    def passive_engine(self, code, text, hand, *, hp=5000, rival_hp=5000, rival_frame=None):
        passive = {
            'instance_id': f'{code.lower()}-passive', 'kind': 'card', 'owner': 'p1', 'code': code,
            'name': code, 'type': '특성', 'face_up': True,
        }
        rival = attack('rival', 'p2') if rival_frame is None else attack('rival', 'p2', frame=rival_frame)
        state = base_state(hand, [rival])
        state['players']['p1']['hp'] = hp
        state['players']['p2']['hp'] = rival_hp
        state['players']['p1']['zones']['passive'] = [passive]
        rules = ruleset(*hand, rival, passive)
        rules['cards'][code]['effect_definition'] = build_effect_draft(code, text)
        return AutomaticGameEngine.initialize(state, rules, seed=f'passive-{code}')

    def ai_answer(self, engine, *, memory=False):
        obs = engine.observe('p1', include_memory=memory)
        decision = choose_action(obs, 'p1', seed='passive')
        return obs['pending_decision'], decision

    def test_decision_names_its_source_only_for_the_owner(self):
        engine = self.passive_engine('ST2-PS1', CHARGE_TEXT, [attack('a1', 'p1')])

        mine = engine.observe('p1')['pending_decision']
        theirs = engine.observe('p2')['pending_decision']

        self.assertEqual(mine['source'], {'ability_id': 'st2-ps1-charge-enter', 'card_code': 'ST2-PS1'})
        self.assertNotIn('source', theirs)

    def test_route_charge_is_used_only_with_two_attacks(self):
        two = self.passive_engine('ST2-PS1', CHARGE_TEXT, [attack('a1', 'p1'), attack('a2', 'p1')])
        one = self.passive_engine('ST2-PS1', CHARGE_TEXT, [attack('a1', 'p1'), defense('d1', 'p1')])

        self.assertEqual(self.ai_answer(two)[1].selections, {'selected': ['accept']})
        self.assertEqual(self.ai_answer(one)[1].selections, {'selected': ['decline']})

    def test_route_charge_waits_when_slowing_down_loses_the_speed_race(self):
        hand = [attack('a1', 'p1', frame=5), attack('a2', 'p1', frame=7)]
        fast_rival = self.passive_engine('ST2-PS1', CHARGE_TEXT, hand, rival_frame=5)
        slow_rival = self.passive_engine('ST2-PS1', CHARGE_TEXT, hand, rival_frame=9)

        self.assertEqual(self.ai_answer(fast_rival, memory=True)[1].selections, {'selected': ['decline']})
        self.assertEqual(self.ai_answer(slow_rival, memory=True)[1].selections, {'selected': ['accept']})

    def test_rita_blesses_assassin_by_default_and_guardian_when_behind(self):
        hand = [attack('a1', 'p1'), attack('a2', 'p1')]
        ahead = self.passive_engine('LMI-PS-001', LEGION_TEXT, hand)
        behind = self.passive_engine('LMI-PS-001', LEGION_TEXT, hand, hp=2000, rival_hp=4000)

        pending, decision = self.ai_answer(ahead)
        self.assertEqual(pending['kind'], 'effect_branch')
        self.assertEqual(pending['source']['ability_id'], 'lmi-ps-001-bless')
        self.assertEqual(decision.selections, {'selected': ['assassin']})
        self.assertEqual(self.ai_answer(behind)[1].selections, {'selected': ['guardian']})


class RouteExampleProfileTests(SimpleTestCase):
    """docs/ROUTE_AI_EXAMPLE.toml(평문 예시를 옮긴 설정)이 계속 유효한지."""

    def profile(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parents[2] / 'docs' / 'ROUTE_AI_EXAMPLE.toml').read_text(encoding='utf-8')
        return parse_profile_text(text)

    def test_example_parses(self):
        profile = self.profile()

        self.assertEqual(len(profile['situations']), 7)
        self.assertEqual(len(profile['combos']), 2)
        self.assertEqual(profile['effects'][0]['when'], {'fp_lead_min': 4.0})

    def test_fp_lead_switches_charge_and_preferences(self):
        profile = self.profile()
        action = decision_action(['accept', 'decline'])

        def obs(my_fp, rival_fp):
            result = observation('optional_effect', ability='st2-ps1-charge-enter', card='ST2-PS1',
                                 hand=[card('a', 'A'), card('b', 'B')])
            result['state']['players']['p1']['fp'] = my_fp
            result['state']['players']['p2']['fp'] = rival_fp
            return result

        self.assertEqual(decide(obs(5, 1), 'p1', action, profile), {'selected': ['accept']})
        self.assertEqual(decide(obs(3, 1), 'p1', action, profile), {'selected': ['decline']})


class RouteAttackProfileTests(SimpleTestCase):
    """docs/ROUTE_AI_ATTACK.toml(커뮤니티 공략을 옮긴 루트 공격형 설정)이 계속 유효한지."""

    def profile(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parents[2] / 'docs' / 'ROUTE_AI_ATTACK.toml').read_text(encoding='utf-8')
        return parse_profile_text(text)

    def test_attack_profile_parses_without_the_banned_pair(self):
        profile = self.profile()
        codes = {code for situation in profile['situations'] for code in (situation.get('prefer') or {})}

        # 금지제한: 파워풀 스윕(UNC-AT-016)과 차징 배리어(ST2-010)는 함께 넣을 수 없다. 공격형은 스윕을 쓴다.
        self.assertIn('UNC-AT-016', codes)
        self.assertNotIn('ST2-010', codes)
        self.assertEqual(len(profile['combos']), 3)
        self.assertEqual(
            [rule['use'] for rule in profile['effects'] if rule.get('ability') == ['st2-ps1-charge-enter']],
            [True, False],
        )


class RouteDefenseProfileTests(SimpleTestCase):
    """docs/ROUTE_AI_DEFENSE.toml(커뮤니티 공략을 옮긴 루트 수비형 설정)이 계속 유효한지."""

    def test_defense_profile_parses_without_the_banned_pair(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parents[2] / 'docs' / 'ROUTE_AI_DEFENSE.toml').read_text(encoding='utf-8')
        profile = parse_profile_text(text)
        codes = {code for situation in profile['situations'] for code in (situation.get('prefer') or {})}

        # 금지제한: 수비형은 차징 배리어(ST2-010)를 쓰고 파워풀 스윕(UNC-AT-016)은 뺀다.
        self.assertIn('ST2-010', codes)
        self.assertNotIn('UNC-AT-016', codes)
        guard_get = next(s for s in profile['situations'] if s['when'].get('hand_defense_max') == 1)
        self.assertEqual(guard_get['when']['action'], ['get'])
