import copy
from collections import OrderedDict
from datetime import datetime, timezone

from django.test import SimpleTestCase

from battlelog.game.fastcopy import deepcopy as fast_deepcopy


def _shape(value, seen=None):
    """값·타입·공유 관계를 비교할 수 있게 펼친다(같은 객체는 처음 본 번호로 적는다)."""
    seen = {} if seen is None else seen
    if isinstance(value, (dict, list, tuple, set, OrderedDict)):
        if id(value) in seen:
            return ('ref', seen[id(value)])
        seen[id(value)] = len(seen)
        if isinstance(value, dict):
            return (type(value).__name__, [(_shape(k, seen), _shape(v, seen)) for k, v in value.items()])
        if isinstance(value, set):
            return ('set', sorted(repr(item) for item in value))
        return (type(value).__name__, [_shape(item, seen) for item in value])
    return (type(value).__name__, value)


class FastDeepcopyTests(SimpleTestCase):
    def assert_same_as_stdlib(self, value):
        expected = copy.deepcopy(value)
        actual = fast_deepcopy(value)
        self.assertEqual(_shape(actual), _shape(expected))
        return actual

    def test_json_like_state_is_independent_copy(self):
        state = {
            'players': {'p1': {'hp': 10, 'zones': {'hand': [{'code': 'A', 'face_up': False, 'cost': 1.5}]}}},
            'engine': {'modifiers': [], 'winner': None, 'flags': [True, False]},
        }
        copied = self.assert_same_as_stdlib(state)
        copied['players']['p1']['zones']['hand'][0]['code'] = 'B'
        copied['engine']['modifiers'].append(1)
        self.assertEqual(state['players']['p1']['zones']['hand'][0]['code'], 'A')
        self.assertEqual(state['engine']['modifiers'], [])
        self.assertEqual(list(copied), ['players', 'engine'])

    def test_shared_references_and_cycles_are_preserved(self):
        shared = {'instance_id': 'c1'}
        state = {'a': shared, 'b': [shared, shared], 't': (shared, 1), 'atomic_tuple': ('x', 1)}
        state['self'] = state
        copied = self.assert_same_as_stdlib(state)
        self.assertIs(copied['a'], copied['b'][0])
        self.assertIs(copied['a'], copied['t'][0])
        self.assertIs(copied['self'], copied)
        self.assertIsNot(copied['a'], shared)
        self.assertIs(copied['atomic_tuple'], state['atomic_tuple'])

    def test_other_types_fall_back_to_stdlib_with_shared_memo(self):
        shared = [1, 2]
        state = {
            'when': datetime(2026, 1, 1, tzinfo=timezone.utc), 'tags': {'a', 'b'},
            'ordered': OrderedDict([('k', shared)]), 'plain': shared,
        }
        copied = self.assert_same_as_stdlib(state)
        self.assertIsInstance(copied['ordered'], OrderedDict)
        self.assertIs(copied['ordered']['k'], copied['plain'])
        self.assertIsNot(copied['tags'], state['tags'])

    def test_memo_argument_is_shared_between_calls(self):
        shared = {'x': 1}
        memo = {}
        first = fast_deepcopy({'a': shared}, memo)
        second = fast_deepcopy([shared], memo)
        self.assertIs(first['a'], second[0])
