"""엔진이 결과를 바꾸지 않고 건너뛰는 일들: 버릴 사본의 기록 나눠 쓰기, 듣는 카드가 없는 이벤트, 바뀌지 않는 룰셋의 색인."""

import copy
import random
from datetime import datetime, timezone

from django.test import SimpleTestCase

from .game.engine import AutomaticGameEngine
from .game.fastcopy import APPEND_ONLY_HISTORIES, scratch_copy
from .game.spec import TIMING_ORDER
from .test_automatic_engine import attack, base_state, ruleset

NOW = datetime(2026, 8, 17, tzinfo=timezone.utc)


class Released(dict):
    """운영 룰셋처럼 바뀌지 않는다고 표시한 룰셋. 색인을 만들어 쓴다."""

    _automatic_immutable_ruleset = True


def static_rule(ability_id, zone, *rules):
    return {
        'id': ability_id, 'kind': 'effect', 'mode': 'continuous', 'timing': 'function', 'active_zones': [zone],
        'effects': [{'op': 'static_rule', 'rules': list(rules)}],
    }


class ScratchCopyTests(SimpleTestCase):
    def state(self):
        state = base_state([attack('a', 'p1')], [attack('b', 'p2')])
        state['engine'] = {
            'status': 'running', 'usage': {'turn': {'p1': {'x': 1}}},
            **{key: [{'turn': 1, 'card': {'code': key}}] for key in APPEND_ONLY_HISTORIES},
        }
        return state

    def test_only_past_records_are_shared(self):
        state = self.state()
        copied = scratch_copy(state)

        self.assertEqual(copied, state)
        for key in APPEND_ONLY_HISTORIES:
            self.assertIsNot(copied['engine'][key], state['engine'][key])
            self.assertIs(copied['engine'][key][0], state['engine'][key][0])
        self.assertIsNot(copied['players']['p1']['zones']['hand'][0], state['players']['p1']['zones']['hand'][0])
        self.assertIsNot(copied['engine']['usage']['turn'], state['engine']['usage']['turn'])

    def test_records_added_to_a_scratch_engine_stay_there(self):
        state = self.state()
        engine = AutomaticGameEngine(state, ruleset(), now=NOW, share_history=True)
        engine.engine_state['card_use_history'].append({'turn': 2})
        engine.state['players']['p1']['hp'] = 1

        self.assertEqual(len(state['engine']['card_use_history']), 1)
        self.assertEqual(state['players']['p1']['hp'], 5000)

    def test_empty_state_is_accepted(self):
        self.assertEqual(scratch_copy(None), {})


class ReleasedRulesetTests(SimpleTestCase):
    def limited_engine(self, released, *, with_source=True):
        source = attack('source', 'p1', code='LIMIT')
        source.update({'type': '특수', 'face_up': True})
        tokens = [attack(f'token-{index}', 'p1', code=f'TOKEN-{index}') for index in range(3)]
        for card in tokens:
            card.update({'type': '특수', 'token_key': 'mark'})
        state = base_state(tokens)
        state['players']['p1']['zones']['ultimate'] = [source] if with_source else []
        rules = ruleset(source, *tokens)
        rules['cards']['LIMIT']['effect_definition'] = {
            'schema_version': 1, 'zone_limits': [{'zone': 'lumen', 'max': 1, 'where': {'token_key': 'mark'}}],
            'abilities': [static_rule('limit', 'ultimate', 'zone_limits')],
        }
        for card in tokens:
            rules['cards'][card['code']].update({'token_key': 'mark', 'effect_definition': {'schema_version': 1, 'token_key': 'mark', 'abilities': []}})
        return AutomaticGameEngine.initialize(state, Released(rules) if released else rules, now=NOW, seed='limit')

    def test_player_zone_limits_are_the_same_with_the_index(self):
        for with_source in (True, False):
            found = []
            for released in (True, False):
                engine = self.limited_engine(released, with_source=with_source)
                found.append((
                    engine._active_player_zone_limits('p1'), engine._active_player_zone_limits('p2'),
                    [engine.move_card(f'token-{index}', 'lumen') is not None for index in range(3)],
                ))
            self.assertEqual(found[0], found[1])
            self.assertEqual(found[0][2], [True, False, False] if with_source else [True, True, True])

    def test_state_check_codes_are_counted_once_per_release(self):
        rules = Released(ruleset(attack('a', 'p1', code='CHECK')))
        rules['cards']['CHECK']['effect_definition'] = {'schema_version': 1, 'abilities': [{
            'id': 'check', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'function', 'active_zones': ['lumen'],
            'trigger': {'event': 'state_check'}, 'effects': [],
        }]}
        first, second = (AutomaticGameEngine(base_state(), rules, now=NOW) for _ in range(2))

        self.assertEqual(first._state_check_codes(), {'CHECK': {'lumen'}})
        self.assertIs(second._state_check_codes(), first._state_check_codes())

    def test_negated_traits_are_found_without_being_told_the_zone(self):
        trait = attack('trait', 'p1', code='TRAIT')
        trait.update({'type': '특성', 'face_up': True})
        plain, negator = attack('plain', 'p1', code='PLAIN'), attack('negator', 'p2', code='NEGATOR')
        rules = ruleset(trait, plain, negator)
        ability = static_rule('any', 'passive', 'nothing')
        for code in ('TRAIT', 'PLAIN'):
            rules['cards'][code]['effect_definition'] = {'schema_version': 1, 'abilities': [ability]}
        rules['cards']['NEGATOR']['effect_definition'] = {
            'schema_version': 1, 'abilities': [], 'trait_negation': {'players': 'both', 'active_zones': ['lumen']},
        }
        for negated in (True, False):
            state = base_state([plain])
            state['players']['p1']['zones']['passive'] = [trait]
            state['players']['p2']['zones']['lumen' if negated else 'hand'] = [negator]
            engine = AutomaticGameEngine(state, Released(rules), now=NOW)
            self.assertEqual(bool(engine._definition_for_card(trait)), not negated)
            self.assertEqual(bool(engine._definition_for_card(trait, 'passive')), not negated)
            self.assertTrue(engine._definition_for_card(plain))


class ResolverShortcutTests(SimpleTestCase):
    def test_an_event_nobody_listens_to_changes_nothing(self):
        card = attack('a', 'p1')
        engine = AutomaticGameEngine.initialize(base_state([card]), Released(ruleset(card)), now=NOW, seed='quiet')
        before = copy.deepcopy(engine.state)

        self.assertEqual(engine.resolver.collect('damage_after', {'source_card': card, 'source_card_instance_id': 'a'}), 0)
        self.assertEqual(engine.state, before)

    def test_order_is_timing_then_visibility_then_alternating_sides(self):
        rng, timings = random.Random(7), [*TIMING_ORDER][:4] + ['없는 타이밍', None]
        for priority in ('p1', 'p2', None):
            engine = AutomaticGameEngine(base_state(), ruleset(), now=NOW)
            engine.state['priority_player'] = priority
            for _case in range(60):
                items = [{
                    'controller': rng.choice(['p1', 'p2']), 'card_code': rng.choice(['A', 'B', None]), 'n': index,
                    'ability': {
                        'id': rng.choice(['x', 'y', None]), 'timing': rng.choice(timings),
                        **rng.choice([{}, {'visibility': 'public'}, {'visibility': 'private'}, {'visibility': 'other'}]),
                    },
                } for index in range(rng.randrange(7))]
                self.assertEqual(
                    [item['n'] for item in engine.resolver._ordered(items)], [item['n'] for item in self.by_the_book(items, priority)],
                )

    @staticmethod
    def by_the_book(items, priority):
        """규칙을 그대로 옮긴 느린 순서."""
        other, output = {'p1': 'p2', 'p2': 'p1'}.get(priority, 'p2'), []
        rank = lambda item: TIMING_ORDER.get(item['ability'].get('timing'), 999)
        for timing in sorted({rank(item) for item in items}):
            for visibility in ('public', 'private'):
                sides = [
                    sorted(
                        (item for item in items if rank(item) == timing and item['controller'] == side and item['ability'].get('visibility', 'public') == visibility),
                        key=lambda item: (str(item['card_code'] or ''), str(item['ability'].get('id') or '')),
                    )
                    for side in (priority, other)
                ]
                while any(sides):
                    output += [side.pop(0) for side in sides if side]
        return output
